"""UDS pole head service: upload page, job queue and worker in one process.

  python service.py                 run the service (reads config.json)
  python service.py start           the same, and open the service Civil 3D if it is closed
                                    (what "Start UDSBot.cmd" runs)
  python service.py freeze [ref]    copy tools/polehead at a git ref (default main)
                                    into UDS/_service/tools/polehead for the worker
"""

from __future__ import annotations

import html
import io
import json
import os
import secrets
import shutil
import subprocess
import sys
import tarfile
import tempfile
from email.parser import BytesParser
from email.policy import HTTP
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import quote

import civil3d_rpc
from intake import create_job, safe_filename
from jobs import JobStore
from smartsuite import Bridge
from worker import Worker

HERE = Path(__file__).resolve().parent


def load_config() -> dict:
    path = Path(os.environ.get("POLEHEAD_SERVICE_CONFIG") or HERE / "config.json")
    if not path.exists():
        sys.exit(f"Missing {path}. Copy config.example.json to config.json and edit it.")
    return json.loads(path.read_text(encoding="utf-8"))


# ---------------------------------------------------------------------- freeze
def freeze(cfg: dict, ref: str) -> None:
    dest = Path(cfg["uds_root"]) / "_service" / "tools" / "polehead"
    repo = cfg["fork_repo"]
    commit = subprocess.run(["git", "-C", repo, "rev-parse", "--short", ref],
                            capture_output=True, text=True, check=True).stdout.strip()
    tar_bytes = subprocess.run(["git", "-C", repo, "archive", "--format=tar", ref, "tools/polehead"],
                               capture_output=True, check=True).stdout
    with tempfile.TemporaryDirectory() as tmp:
        with tarfile.open(fileobj=io.BytesIO(tar_bytes)) as tar:
            tar.extractall(tmp, filter="data")
        if dest.exists():
            shutil.rmtree(dest)
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copytree(Path(tmp) / "tools" / "polehead", dest)
    (dest / "FROZEN_FROM.txt").write_text(f"{ref} {commit}\n", encoding="utf-8")
    print(f"Froze tools/polehead at {ref} ({commit}) into {dest}")


# ---------------------------------------------------------------------- pages
CSS = """
body{font-family:Segoe UI,Arial,sans-serif;max-width:900px;margin:32px auto;padding:0 16px;color:#1d2433}
h1{font-size:22px;margin-bottom:4px} .sub{color:#5b6474;margin-top:0}
form{border:1px solid #d6dae1;border-radius:8px;padding:20px;display:grid;gap:12px}
label{font-weight:600;font-size:14px;display:grid;gap:4px}
input,select,textarea{font:inherit;padding:8px;border:1px solid #c3c9d3;border-radius:6px}
button{font:inherit;font-weight:600;padding:10px;border:0;border-radius:6px;background:#1f5fbf;color:#fff;cursor:pointer}
table{border-collapse:collapse;width:100%;margin-top:24px;font-size:14px}
th,td{text-align:left;padding:6px 8px;border-bottom:1px solid #e3e6eb}
.s-done{color:#16723a;font-weight:600}.s-failed{color:#b42318;font-weight:600}
.s-running,.s-queued,.s-waiting{color:#9a6700;font-weight:600}
.box{border:1px solid #d6dae1;border-radius:8px;padding:16px 20px} .err{color:#b42318}
"""


def page(title: str, body: str, refresh: int = 0) -> bytes:
    meta = f'<meta http-equiv="refresh" content="{refresh}">' if refresh else ""
    return (f"<!DOCTYPE html><html><head><meta charset='utf-8'>{meta}<title>{html.escape(title)}</title>"
            f"<style>{CSS}</style></head><body>{body}</body></html>").encode("utf-8")


def status_cell(job: dict) -> str:
    s = job["status"]
    return f'<span class="s-{s}">{html.escape(s)}</span>'


def index_page(store: JobStore, error: str = "") -> bytes:
    rows = "".join(
        f"<tr><td><a href='/job/{j['id']}'>{html.escape(j['project'])}</a></td>"
        f"<td>{html.escape(j['planner'])}</td><td>{html.escape(j['created'])}</td><td>{status_cell(j)}</td></tr>"
        for j in reversed(store.all()[-25:]))
    err = f"<p class='err'>{html.escape(error)}</p>" if error else ""
    return page("Pole head service", f"""
<h1>UDS pole head service</h1>
<p class="sub">Upload a job. The AI drafts the pole heads in Civil 3D and emails you a download link.
Jobs run one at a time.</p>{err}
<form method="post" action="/submit" enctype="multipart/form-data">
  <label>Project (TD number)<input name="project" placeholder="TD2564437" required></label>
  <label>Job type<select name="job_type"><option value="poleheads">Pole heads</option></select></label>
  <label>Your name<input name="planner" required></label>
  <label>Your email<input name="email" type="email" required></label>
  <label>Files (pole head PDF, Station Builder / stationing xlsx, TLM xlsx)
    <input name="files" type="file" multiple required></label>
  <label>Notes for the drafter (optional)<textarea name="notes" rows="3"></textarea></label>
  <label>Passcode<input name="passcode" type="password" required></label>
  <button type="submit">Submit job</button>
</form>
<table><tr><th>Project</th><th>Planner</th><th>Submitted</th><th>Status</th></tr>{rows}</table>""")


def job_page(job: dict, cfg: dict) -> bytes:
    link = ""
    if job.get("download_token"):
        url = f"/download/{job['download_token']}"
        link = f"<p><a href='{url}'><b>Download {html.escape(job['zip_name'])}</b></a></p>"
    files = ", ".join(html.escape(f) for f in job.get("files", []))
    refresh = 15 if job["status"] in ("queued", "waiting", "running") else 0
    return page(f"{job['project']} - {job['status']}", f"""
<p><a href="/">&larr; All jobs</a></p>
<h1>{html.escape(job['project'])}</h1>
<div class="box">
<p>Status: {status_cell(job)}<br>{html.escape(job.get('message') or '')}</p>
{link}
<p>Submitted {html.escape(job['created'])} by {html.escape(job['planner'])}<br>
Started {html.escape(job.get('started') or '-')} &middot; Finished {html.escape(job.get('finished') or '-')}<br>
Files: {files}</p>
<p>This is an AI draft. Review it before it goes out.</p>
</div>""", refresh)


# ---------------------------------------------------------------------- intake
class Handler(BaseHTTPRequestHandler):
    cfg: dict = {}
    store: JobStore

    def send(self, code: int, body: bytes, ctype: str = "text/html; charset=utf-8", headers: dict | None = None):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def redirect(self, location: str):
        self.send(303, b"", headers={"Location": location})

    def do_GET(self):
        path = self.path.split("?")[0]
        if path == "/":
            return self.send(200, index_page(self.store))
        if path.startswith("/job/"):
            job = self.store.get(path[5:])
            return self.send(200, job_page(job, self.cfg)) if job else self.send(404, page("Not found", "<p>No such job.</p>"))
        if path.startswith("/download/"):
            job = self.store.by_token(path[10:])
            if not job or not job.get("zip_name"):
                return self.send(404, page("Not found", "<p>That download link is not valid.</p>"))
            zip_path = Path(self.cfg["uds_root"]) / "Output" / job["zip_name"]
            if not zip_path.exists():
                return self.send(410, page("Gone", "<p>That zip is no longer in the Output folder.</p>"))
            data = zip_path.read_bytes()
            return self.send(200, data, "application/zip",
                             {"Content-Disposition": f"attachment; filename*=UTF-8''{quote(job['zip_name'])}"})
        self.send(404, page("Not found", "<p>Not found.</p>"))

    def do_POST(self):
        if self.path != "/submit":
            return self.send(404, page("Not found", "<p>Not found.</p>"))
        try:
            job = self.intake()
        except ValueError as exc:
            return self.send(400, index_page(self.store, str(exc)))
        self.redirect(f"/job/{job['id']}")

    def intake(self) -> dict:
        cfg = self.cfg
        length = int(self.headers.get("Content-Length") or 0)
        if length <= 0 or length > cfg.get("max_upload_mb", 200) * 1024 * 1024:
            raise ValueError(f"Upload is empty or over {cfg.get('max_upload_mb', 200)} MB.")
        ctype = self.headers.get("Content-Type", "")
        if not ctype.startswith("multipart/form-data"):
            raise ValueError("Bad form submission.")
        raw = self.rfile.read(length)
        msg = BytesParser(policy=HTTP).parsebytes(b"Content-Type: " + ctype.encode() + b"\r\n\r\n" + raw)

        fields: dict[str, str] = {}
        uploads: list[tuple[str, bytes]] = []
        for part in msg.iter_parts():
            name = part.get_param("name", header="content-disposition")
            filename = part.get_filename()
            payload = part.get_payload(decode=True) or b""
            if filename:
                if payload:
                    uploads.append((safe_filename(filename), payload))
            elif name:
                fields[name] = payload.decode("utf-8", errors="replace").strip()

        if not secrets.compare_digest(fields.get("passcode", ""), cfg["passcode"]):
            raise ValueError("Wrong passcode.")
        return create_job(
            cfg, self.store, project=fields.get("project", ""), planner=fields.get("planner", ""),
            email=fields.get("email", ""), notes=fields.get("notes", ""), uploads=uploads,
            job_type=fields.get("job_type", "poleheads"),
        )

    def log_message(self, fmt, *args):
        sys.stderr.write("%s - %s\n" % (self.address_string(), fmt % args))


class OneServer(ThreadingHTTPServer):
    # With the default (True), Windows lets a second copy share the port; two workers would then run the same jobs.
    allow_reuse_address = False


def no_freeze_on_click() -> None:
    """Turn off the console's QuickEdit: a click in the window would otherwise pause the whole service."""
    try:
        import ctypes
        kernel = ctypes.windll.kernel32
        handle, mode = kernel.GetStdHandle(-10), ctypes.c_uint32()
        if kernel.GetConsoleMode(handle, ctypes.byref(mode)):
            kernel.SetConsoleMode(handle, (mode.value & ~0x40) | 0x80)
    except (AttributeError, OSError):
        pass


def open_civil3d(cfg: dict) -> None:
    if cfg.get("dry_run"):
        return
    if civil3d_rpc.is_up(cfg["civil3d_port"]):
        print("Service Civil 3D is already open.")
        return
    print("Opening the service Civil 3D. Jobs wait until it is ready, usually a minute or two.")
    subprocess.Popen(["cmd", "/c", str(HERE / "start-service-civil3d.cmd")])


def main() -> None:
    cfg = load_config()
    if len(sys.argv) > 1 and sys.argv[1] == "freeze":
        return freeze(cfg, sys.argv[2] if len(sys.argv) > 2 else "main")

    uds = Path(cfg["uds_root"])
    for sub in ("Input", "Output"):
        (uds / sub).mkdir(parents=True, exist_ok=True)
    if not Path(cfg["template_dwg"]).exists():
        sys.exit(f"Template not found: {cfg['template_dwg']}")

    ss = cfg.get("smartsuite") or {}
    if ss.get("enabled") and not ss.get("api_key"):
        sys.exit("smartsuite.enabled is true but smartsuite.api_key is empty in config.json.")
    try:  # first, so that a second copy stops here before it touches any job
        server = OneServer((cfg["host"], int(cfg["port"])), Handler)
    except OSError:
        sys.exit(f"Port {cfg['port']} is in use: UDSBot is probably already running. Nothing was started.")
    if sys.argv[1:2] == ["start"]:
        no_freeze_on_click()
        open_civil3d(cfg)

    store = JobStore(uds / "_service")
    store.recover_interrupted()
    Handler.cfg, Handler.store = cfg, store
    Worker(cfg, store).start()
    if ss.get("enabled"):
        Bridge(cfg, store).start()

    mode = "DRY RUN (no Civil 3D, no Claude)" if cfg.get("dry_run") else f"Civil 3D port {cfg['civil3d_port']}"
    print(f"Pole head service on http://{cfg['host']}:{cfg['port']}  [{mode}, email {cfg.get('email_mode', 'off')}, "
          f"SmartSuite {'on' if ss.get('enabled') else 'off'}]")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
