"""Runs queued jobs one at a time: open drawing, run Claude headless, save, zip, notify."""

from __future__ import annotations

import glob
import json
import os
import secrets
import shutil
import subprocess
import threading
import time
import zipfile
from pathlib import Path

import civil3d_rpc
import notify
from jobs import JobStore, now

HERE = Path(__file__).resolve().parent
WAIT_FOR_CIVIL3D_SECONDS = 60


def find_claude(cfg: dict) -> str:
    if cfg.get("claude_exe"):
        return cfg["claude_exe"]
    # The desktop app keeps the CLI under %APPDATA%\Claude\claude-code\<version>\<build>\claude.exe.
    found = glob.glob(os.path.join(os.environ.get("APPDATA", ""), "Claude", "claude-code", "*", "*", "claude.exe"))
    if found:
        return max(found, key=os.path.getmtime)
    on_path = shutil.which("claude")
    if on_path:
        return on_path
    raise RuntimeError("Claude CLI not found. Set claude_exe in config.json.")


def report_status(report: Path) -> str:
    if not report.exists():
        return "FAILED"
    first = report.read_text(encoding="utf-8", errors="replace").lstrip().splitlines()[:1]
    line = first[0].upper() if first else ""
    for status in ("COMPLETE", "NEEDS REVIEW", "FAILED"):
        if status in line:
            return status
    return "NEEDS REVIEW"


class Worker(threading.Thread):
    def __init__(self, cfg: dict, store: JobStore):
        super().__init__(daemon=True, name="polehead-worker")
        self.cfg = cfg
        self.store = store
        self.uds = Path(cfg["uds_root"])
        self.service_dir = self.uds / "_service"
        self.tools_dir = self.service_dir / "tools" / "polehead"
        self.current: str | None = None

    # ------------------------------------------------------------------ loop
    def run(self) -> None:
        while True:
            job = self.store.next_queued()
            if job is None:
                self.store.wake.wait(timeout=30)
                self.store.wake.clear()
                continue
            if not self.cfg.get("dry_run") and not civil3d_rpc.is_up(self.cfg["civil3d_port"]):
                if job["status"] != "waiting":
                    job["status"] = "waiting"
                    job["message"] = f"Waiting for the service Civil 3D (port {self.cfg['civil3d_port']})."
                    self.store.save(job)
                self.store.wake.wait(timeout=WAIT_FOR_CIVIL3D_SECONDS)
                self.store.wake.clear()
                continue
            self.current = job["id"]
            try:
                self.process(job)
            except Exception as exc:  # keep the service alive whatever one job does
                self.fail(job, f"{type(exc).__name__}: {exc}")
            finally:
                self.current = None

    # ------------------------------------------------------------------ one job
    def log(self, job: dict, text: str) -> None:
        self.store.log(job, text)

    def process(self, job: dict) -> None:
        job["status"] = "running"
        job["started"] = now()
        job["message"] = "Drafting."
        self.store.save(job)

        folder = Path(job["job_folder"])
        dwg = folder / job["dwg_name"]
        report = folder / "POLEHEAD_REPORT.md"
        self.log(job, f"Start {job['project']} in {folder}")

        if self.cfg.get("dry_run"):
            self.log(job, "DRY RUN: skipping Civil 3D and Claude.")
            time.sleep(3)
            report.write_text(
                "STATUS: NEEDS REVIEW\n\nDRY RUN: the service copied the template and zipped the job, "
                "but did not open Civil 3D or run Claude.\n", encoding="utf-8")
        else:
            if not (self.tools_dir / "docs" / "SKILL.md").exists():
                raise RuntimeError(f"No frozen tools at {self.tools_dir}. Run: python service.py freeze")
            port = self.cfg["civil3d_port"]
            opened = civil3d_rpc.open_job_drawing(port, str(dwg))
            self.log(job, f"Opened drawing: {json.dumps(opened)}")
            closed = civil3d_rpc.close_other_drawings(port, str(dwg))
            if closed:
                self.log(job, f"Closed earlier job drawings: {closed}")
            self.run_claude(job, folder, dwg)
            saved = civil3d_rpc.save_job_drawing(port, str(dwg))
            self.log(job, f"Saved drawing: {json.dumps(saved)}")

        status = report_status(report)
        zip_path = self.make_zip(job, folder, dwg, report)
        job["zip_name"] = zip_path.name
        job["download_token"] = secrets.token_urlsafe(24)
        job["result"] = status
        job["status"] = "done" if status != "FAILED" else "failed"
        job["finished"] = now()
        job["message"] = {
            "COMPLETE": "Drafted. Ready for your review.",
            "NEEDS REVIEW": "Drafted, with items to check (see POLEHEAD_REPORT.md in the zip).",
            "FAILED": "Could not draft this job (see POLEHEAD_REPORT.md in the zip).",
        }[status]
        self.store.save(job)
        self.log(job, f"Finished: {status}, zip {zip_path}")
        self.email_planner(job)

    def run_claude(self, job: dict, folder: Path, dwg: Path) -> None:
        prompt = (HERE / "prompt.md").read_text(encoding="utf-8").format(
            project=job["project"], job_folder=str(folder).replace("\\", "/"),
            dwg_path=str(dwg).replace("\\", "/"), planner=job["planner"], email=job["email"],
            notes=job.get("notes") or "(none)", tools_dir=str(self.tools_dir).replace("\\", "/"),
        )
        mcp_config = self.service_dir / "service_mcp.json"
        mcp_config.write_text(json.dumps({"mcpServers": {"civil3d-service": {
            "command": "node",
            "args": [self.cfg["mcp_server_js"]],
            "env": {"CIVIL3D_PORT": str(self.cfg["civil3d_port"]),
                    "MCP_HTTP_PORT": str(self.cfg.get("mcp_http_port", 3090))},
        }}}, indent=2), encoding="utf-8")

        cmd = [find_claude(self.cfg), "-p", "--output-format", "json",
               "--mcp-config", str(mcp_config), "--strict-mcp-config",
               "--permission-mode", "dontAsk", "--add-dir", str(self.tools_dir)]
        if self.cfg.get("claude_model"):
            cmd += ["--model", self.cfg["claude_model"]]
        # Only Bash commands are on the allowed list. Left available, PowerShell gets picked at random and refused.
        cmd += ["--disallowedTools", *self.cfg.get("disallowed_tools", ["PowerShell"])]
        cmd += ["--allowedTools", *self.cfg["allowed_tools"]]

        self.log(job, "Running Claude headless.")
        out_file = self.store.logs / f"{job['id']}.claude.json"
        result = subprocess.run(
            cmd, input=prompt, cwd=str(folder), capture_output=True, text=True, encoding="utf-8",
            timeout=int(self.cfg.get("claude_timeout_minutes", 180)) * 60,
        )
        out_file.write_text(result.stdout or "", encoding="utf-8")
        if result.stderr:
            self.log(job, f"Claude stderr:\n{result.stderr[-4000:]}")
        self.log(job, f"Claude exit code {result.returncode}; output in {out_file.name}")
        if result.returncode != 0 and not (folder / "POLEHEAD_REPORT.md").exists():
            raise RuntimeError(f"Claude exited with code {result.returncode} and wrote no report.")

    def make_zip(self, job: dict, folder: Path, dwg: Path, report: Path) -> Path:
        out_dir = self.uds / "Output"
        out_dir.mkdir(exist_ok=True)
        zip_path = out_dir / f"{job['folder_name']}.zip"
        with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as z:
            for f in (dwg, report):
                if f.exists():
                    z.write(f, f.name)
        return zip_path

    # ------------------------------------------------------------------ outcomes
    def fail(self, job: dict, reason: str) -> None:
        self.log(job, f"FAILED: {reason}")
        job["status"] = "failed"
        job["finished"] = now()
        job["message"] = f"The service hit an error: {reason}"
        self.store.save(job)
        self.email_planner(job)
        if self.cfg.get("notify_on_failure"):
            notify.send(self.cfg, self.cfg["notify_on_failure"], f"Pole head service error: {job['project']}",
                        f"Job {job['id']} failed.\n\n{reason}\n\nLog: {self.store.logs / (job['id'] + '.log')}",
                        lambda t: self.log(job, t))

    def email_planner(self, job: dict) -> None:
        if job.get("source") == "smartsuite":
            return  # smartsuite.py returns the result and SmartSuite sends the email
        base = self.cfg["public_url"].rstrip("/")
        lines = [f"Hi {job['planner']},", "",
                 f"Pole heads for {job['project']}: {job['message']}", ""]
        if job.get("download_token"):
            lines += [f"Download: {base}/download/{job['download_token']}", ""]
        lines += [f"Status page: {base}/job/{job['id']}", "",
                  "This is an AI draft. Please review it before it goes out.", "", "UDS pole head service"]
        subject = f"Pole heads {job['project']}: {job['status'].upper()}"
        job["email"] = job.get("email") or ""
        result = notify.send(self.cfg, job["email"], subject, "\n".join(lines), lambda t: self.log(job, t))
        job["emailed"] = result
        self.store.save(job)
