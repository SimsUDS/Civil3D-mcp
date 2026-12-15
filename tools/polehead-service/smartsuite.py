"""Connects the service to the UDSBot table in SmartSuite.

A UDSBot automation pings a relay (ntfy) when a request is submitted. Listener keeps one outbound
connection open to that relay and wakes the bridge, so SmartSuite is only asked when there is
something to fetch. The ping says "new job" and nothing else; a slow backup check (poll_seconds)
covers pings missed while the laptop was asleep or offline.

The bridge thread makes outbound calls only:
  1. Status = Submitted records become local jobs (files downloaded into UDS/Input/<TD>).
  2. Local job status is copied back to the record; a finished job also gets its zip and report.

The worker never talks to SmartSuite, so a network drop cannot hurt a running job: what could not
be sent is kept in _service/smartsuite_sync.json and sent on a later pass.

Every call counts toward the workspace's monthly API allowance, so keep poll_seconds reasonable.
"""

from __future__ import annotations

import json
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from datetime import datetime, timezone
from pathlib import Path

import intake
from jobs import JobStore, now

STATUS = {"submitted": "backlog", "queued": "queued", "running": "in_progress",
          "done": "complete", "review": "ready_for_review", "failed": "failed"}
MIN_POLL_SECONDS = 60
MAX_UPLOAD_TRIES = 5
RETRY_SECONDS = 180        # after an error, or a download that has to be tried again
MAX_QUICK_RETRIES = 5      # then leave it to the backup check
MIN_PULL_GAP_SECONDS = 15  # however many pings arrive


class SmartSuiteError(RuntimeError):
    def __init__(self, code: int, message: str):
        super().__init__(f"SmartSuite answered {code}: {message}")
        self.code = code


class _DropAuthOnRedirect(urllib.request.HTTPRedirectHandler):
    """A download may redirect to a storage host; never hand it the API key."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        new = super().redirect_request(req, fp, code, msg, headers, newurl)
        if new and urllib.parse.urlsplit(newurl).netloc != urllib.parse.urlsplit(req.full_url).netloc:
            for name in ("Authorization", "Account-id"):
                new.remove_header(name)
        return new


class Client:
    def __init__(self, ss: dict):
        self.base = ss.get("base_url", "https://app.smartsuite.com/api/v1").rstrip("/")
        self.table = ss["table_id"]
        self.auth = {"Authorization": f"Token {ss['api_key']}", "Account-Id": ss["workspace_id"]}
        self.opener = urllib.request.build_opener(_DropAuthOnRedirect)

    def _send(self, method: str, path: str, body: bytes | None = None, ctype: str = "application/json",
              timeout: int = 60) -> bytes:
        req = urllib.request.Request(f"{self.base}{path}", data=body, method=method,
                                     headers={**self.auth, **({"Content-Type": ctype} if body else {})})
        try:
            with self.opener.open(req, timeout=timeout) as resp:
                return resp.read()
        except urllib.error.HTTPError as exc:
            detail = exc.read(500).decode("utf-8", errors="replace")
            raise SmartSuiteError(exc.code, detail) from None

    def submitted(self) -> list[dict]:
        body = {"filter": {"operator": "and", "fields": [
                    {"field": "status", "comparison": "is", "value": STATUS["submitted"]}]},
                "sort": [{"field": "first_created", "direction": "asc"}]}
        raw = self._send("POST", f"/applications/{self.table}/records/list/?offset=0&limit=50",
                         json.dumps(body).encode())
        # Checked again here: a filter the API ignored must never restart finished jobs.
        return [r for r in json.loads(raw)["items"]
                if (r.get("status") or {}).get("value") == STATUS["submitted"]]

    def update(self, record_id: str, values: dict) -> None:
        self._send("PATCH", f"/applications/{self.table}/records/{record_id}/", json.dumps(values).encode())

    def download(self, handle: str) -> bytes:
        return self._send("GET", f"/shared-files/{urllib.parse.quote(handle, safe='')}/get_url/", timeout=300)

    def upload(self, record_id: str, field: str, path: Path) -> None:
        boundary = uuid.uuid4().hex
        body = (f'--{boundary}\r\nContent-Disposition: form-data; name="filename"\r\n\r\n{path.name}\r\n'
                f'--{boundary}\r\nContent-Disposition: form-data; name="files"; filename="{path.name}"\r\n'
                f"Content-Type: application/zip\r\n\r\n").encode() + path.read_bytes() + \
            f"\r\n--{boundary}--\r\n".encode()
        self._send("POST", f"/recordfiles/{self.table}/{record_id}/{field}/", body,
                   f"multipart/form-data; boundary={boundary}", timeout=600)


def rich_text(text: str) -> dict:
    """Plain paragraphs in SmartSuite's document format; markdown marks are dropped, lists keep a bullet."""
    content = []
    for line in text.splitlines():
        line = line.rstrip()
        if not line.strip():
            continue
        indent = " " * (len(line) - len(line.lstrip()))
        line = re.sub(r"^#+\s*", "", line.strip())
        line = re.sub(r"^[-*]\s+", "• ", line)
        line = line.replace("**", "").replace("`", "")
        if line:
            content.append({"type": "paragraph", "content": [{"type": "text", "text": indent + line}]})
    return {"data": {"type": "doc", "content": content}}


def timestamp(local: str | None) -> dict:
    when = datetime.strptime(local, "%Y-%m-%d %H:%M:%S") if local else datetime.now()
    return {"date": when.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "include_time": True}


def target_status(job: dict) -> str:
    if job["status"] in ("queued", "waiting"):
        return STATUS["queued"]
    if job["status"] == "running":
        return STATUS["running"]
    if job["status"] == "failed":
        return STATUS["failed"]
    return STATUS["done"] if job.get("result") == "COMPLETE" else STATUS["review"]


class Listener(threading.Thread):
    """Waits on the relay's JSON stream (one event per line) and calls on_ping for each message."""

    def __init__(self, url: str, on_ping, log):
        super().__init__(daemon=True, name="smartsuite-listener")
        self.url, self.on_ping, self.log = url.rstrip("/"), on_ping, log
        self.last_seen: int | None = None  # relay time of the last event, to replay what a dropout hid

    def listen_once(self) -> None:
        since = f"?since={self.last_seen + 1}" if self.last_seen else ""
        # The relay sends a keepalive about every 45 seconds; two minutes of silence means a dead line.
        with urllib.request.urlopen(f"{self.url}/json{since}", timeout=120) as stream:
            for line in stream:
                if not line.strip():
                    continue
                event = json.loads(line)
                self.last_seen = max(self.last_seen or 0, int(event.get("time") or 0)) or None
                if event.get("event") == "message":  # the text is ignored: a ping can only cause a check
                    self.on_ping()

    def run(self) -> None:
        wait, down = 5, False
        while True:
            started = time.monotonic()
            try:
                self.listen_once()
            except Exception as exc:
                if not down:
                    self.log(f"Ping connection lost ({type(exc).__name__}); reconnecting. The backup check still runs.")
                down = True
            if time.monotonic() - started > 60:
                wait, down = 5, False
            time.sleep(wait)
            wait = min(wait * 2, 300)


class Bridge(threading.Thread):
    def __init__(self, cfg: dict, store: JobStore, client: Client | None = None):
        super().__init__(daemon=True, name="smartsuite-bridge")
        self.cfg, self.store = cfg, store
        self.ss = cfg["smartsuite"]
        self.fields = self.ss["fields"]
        self.client = client or Client(self.ss)
        self.ping_url = self.ss.get("ping_url") or ""
        self.poll = max(MIN_POLL_SECONDS, int(self.ss.get("poll_seconds", 3600 if self.ping_url else 180)))
        self.wake = threading.Event()
        self.next_pull = 0.0
        self.last_pull = float("-inf")
        self.waiting = False    # a request is held back by another job for the same TD
        self.retries = 0
        service_dir = Path(cfg["uds_root"]) / "_service"
        self.state_file = service_dir / "smartsuite_sync.json"
        self.log_file = service_dir / "logs" / "smartsuite.log"
        self.state: dict = (json.loads(self.state_file.read_text(encoding="utf-8"))
                            if self.state_file.exists() else {})

    def log(self, text: str) -> None:
        line = f"[{now()}] {text}"
        print(f"SmartSuite: {text}")
        with open(self.log_file, "a", encoding="utf-8") as f:
            f.write(line + "\n")

    def save_state(self) -> None:
        tmp = self.state_file.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.state, indent=2), encoding="utf-8")
        tmp.replace(self.state_file)

    # ------------------------------------------------------------------ loop
    def run(self) -> None:
        self.log(f"Watching UDSBot: {'on every ping, and ' if self.ping_url else ''}every {self.poll} seconds.")
        if self.ping_url:
            Listener(self.ping_url, self.wake.set, self.log).start()
        while True:
            self.wake.wait(self.step())

    def step(self) -> float:
        """One pass. Returns how long to wait: local jobs are checked often (free), SmartSuite only when due."""
        pause = 10.0
        if self.wake.is_set():
            self.wake.clear()
            self.next_pull = min(self.next_pull, self.last_pull + MIN_PULL_GAP_SECONDS)
        if not self.guarded(self.push_updates):
            pause = RETRY_SECONDS
        if time.monotonic() >= self.next_pull:
            self.last_pull = time.monotonic()
            self.next_pull = self.last_pull + self.poll
            if not self.guarded(self.pull_requests):
                self.next_pull = self.last_pull + min(self.poll, RETRY_SECONDS)
            elif not self.guarded(self.push_updates):
                pause = RETRY_SECONDS
        return max(0.0, min(pause, self.next_pull - time.monotonic()))

    def guarded(self, action) -> bool:
        try:
            action()
            return True
        except SmartSuiteError as exc:
            self.log(str(exc) + (" (check api_key and its access to UDSBot)" if exc.code in (401, 403) else ""))
        except Exception as exc:  # offline, bad answer: try again later, never stop the service
            self.log(f"{type(exc).__name__}: {exc}")
        return False

    # ------------------------------------------------------------------ SmartSuite -> laptop
    def pull_requests(self) -> None:
        self.waiting = again = False
        for record in self.client.submitted():
            rid = record["id"]
            mine = [j for j in self.store.all() if j.get("record_id") == rid]
            if any(self.state.get(j["id"], {}).get("status") != target_status(j) for j in mine):
                continue  # already taken; only its status still has to reach SmartSuite
            try:
                job = self.take(record)
            except intake.DuplicateJob:
                self.waiting = True
                continue  # another request for this TD is in line: leave it Submitted until that one ends
            except ValueError as exc:
                self.reject(rid, str(exc))
                continue
            except SmartSuiteError:
                raise
            except RuntimeError as exc:  # one bad download must not hold up the other requests
                self.log(f"{record.get('title') or rid}: {exc}; trying again.")
                again = True
                continue
            self.log(f"Took request {record.get('title') or rid} as job {job['id']}")
        self.retries = self.retries + 1 if again else 0
        if again and self.retries <= MAX_QUICK_RETRIES:
            self.next_pull = min(self.next_pull, time.monotonic() + RETRY_SECONDS)

    def take(self, record: dict) -> dict:
        f = self.fields
        project = intake.clean_project(self.cfg, record.get(f["project"]) or "")
        if self.store.active_for(project):
            raise intake.DuplicateJob(project)
        email = record.get(f["email"]) or ""
        files = record.get(f["files"]) or []
        metas = [(x["handle"], x["metadata"]["filename"], int(x["metadata"].get("size") or 0)) for x in files]
        intake.check_files(self.cfg, [name for _, name, _ in metas])
        limit = self.cfg.get("max_upload_mb", 200)
        if sum(size for *_, size in metas) > limit * 1024 * 1024:
            raise ValueError(f"The files add up to more than {limit} MB.")
        uploads = [(name, self.client.download(handle)) for handle, name, _ in metas]
        for (_, name, size), (_, data) in zip(metas, uploads):
            if size and len(data) != size:  # never draft from a cut-off or wrong download
                raise RuntimeError(f"{name} downloaded as {len(data)} bytes, expected {size}")
        return intake.create_job(
            self.cfg, self.store, project=project, planner=record.get(f["planner"]) or "",
            email=email[0] if isinstance(email, list) and email else email or "",
            notes=record.get(f["notes"]) or "", uploads=uploads, source="smartsuite", record_id=record["id"])

    def reject(self, rid: str, reason: str) -> None:
        self.client.update(rid, {
            "status": {"value": STATUS["failed"]},
            self.fields["report"]: rich_text(f"This request could not be started.\n{reason}\n"
                                             "Fix it, then submit the form again."),
            self.fields["finished"]: timestamp(None)})
        self.log(f"Rejected request {rid}: {reason}")

    # ------------------------------------------------------------------ laptop -> SmartSuite
    def push_updates(self) -> None:
        problem: SmartSuiteError | None = None
        for job in self.store.all():
            if job.get("source") != "smartsuite":
                continue
            sent = self.state.setdefault(job["id"], {})
            if sent.get("status") == target_status(job):
                continue
            try:
                self.push(job, sent)
            except SmartSuiteError as exc:
                if exc.code in (401, 403, 429):
                    raise  # nothing else would get through either
                self.log(f"{job['project']}: {exc}")
                problem = exc
        if problem:
            raise problem

    def push(self, job: dict, sent: dict) -> None:
        target = target_status(job)
        values: dict = {"status": {"value": target}}
        if job.get("started"):
            values[self.fields["started"]] = timestamp(job["started"])
        if job["status"] in ("done", "failed"):
            # The zip goes first: the status change is what sets off the planner's email.
            note = self.send_zip(job, sent)
            values[self.fields["finished"]] = timestamp(job["finished"])
            values[self.fields["report"]] = rich_text(note + self.report_text(job))
        try:
            self.client.update(job["record_id"], values)
        except SmartSuiteError as exc:
            if exc.code != 404:
                raise
            self.log(f"The record for {job['project']} is gone from SmartSuite; not updating it.")
        sent["status"] = target
        self.save_state()
        self.log(f"{job['project']}: {target}")
        if self.waiting and job["status"] in ("done", "failed"):
            self.next_pull = 0.0  # the request that was waiting for this TD can go now

    def send_zip(self, job: dict, sent: dict) -> str:
        """Upload the result once. Returns a line for the report when it could not be attached."""
        if not job.get("zip_name") or sent.get("uploaded"):
            return ""
        path = Path(self.cfg["uds_root"]) / "Output" / job["zip_name"]
        missing = f"The finished zip could not be attached here. Ask for {job['zip_name']} from the UDS Output folder.\n"
        if not path.exists() or sent.get("tries", 0) >= MAX_UPLOAD_TRIES:
            return missing
        sent["tries"] = sent.get("tries", 0) + 1
        self.save_state()
        self.client.upload(job["record_id"], self.fields["result"], path)
        sent["uploaded"] = True
        self.save_state()
        return ""

    def report_text(self, job: dict) -> str:
        head = job["message"] + "\n"
        if job.get("skipped"):
            head += f"Not used from the zip (file type): {', '.join(job['skipped'])}\n"
        report = Path(job["job_folder"]) / "POLEHEAD_REPORT.md"
        if report.exists():
            return head + report.read_text(encoding="utf-8", errors="replace")
        return head
