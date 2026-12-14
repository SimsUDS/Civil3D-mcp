"""Job records: one JSON file per job under UDS/_service/queue."""

from __future__ import annotations

import json
import secrets
import threading
from datetime import datetime
from pathlib import Path

ACTIVE = ("queued", "waiting", "running")


def now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


class JobStore:
    def __init__(self, service_dir: Path):
        self.dir = service_dir / "queue"
        self.logs = service_dir / "logs"
        self.dir.mkdir(parents=True, exist_ok=True)
        self.logs.mkdir(parents=True, exist_ok=True)
        self.lock = threading.Lock()
        self.wake = threading.Event()

    def _path(self, job_id: str) -> Path:
        return self.dir / f"{job_id}.json"

    def create(self, **fields) -> dict:
        job = {
            "id": datetime.now().strftime("%Y%m%d-%H%M%S-") + secrets.token_hex(3),
            "status": "queued",
            "created": now(),
            "started": None,
            "finished": None,
            "message": "",
            "zip_name": None,
            "download_token": None,
            **fields,
        }
        self.save(job)
        self.wake.set()
        return job

    def save(self, job: dict) -> None:
        with self.lock:
            tmp = self._path(job["id"]).with_suffix(".tmp")
            tmp.write_text(json.dumps(job, indent=2), encoding="utf-8")
            tmp.replace(self._path(job["id"]))

    def get(self, job_id: str) -> dict | None:
        if not job_id.replace("-", "").isalnum():
            return None
        p = self._path(job_id)
        return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None

    def all(self) -> list[dict]:
        jobs = [json.loads(p.read_text(encoding="utf-8")) for p in self.dir.glob("*.json")]
        return sorted(jobs, key=lambda j: j["id"])

    def next_queued(self) -> dict | None:
        for job in self.all():
            if job["status"] in ("queued", "waiting"):
                return job
        return None

    def by_token(self, token: str) -> dict | None:
        for job in self.all():
            if job.get("download_token") and secrets.compare_digest(job["download_token"], token):
                return job
        return None

    def active_for(self, project: str) -> dict | None:
        for job in self.all():
            if job["project"] == project and job["status"] in ACTIVE:
                return job
        return None

    def recover_interrupted(self) -> None:
        """A job left 'running' means the service stopped mid-job."""
        for job in self.all():
            if job["status"] == "running":
                job["status"] = "failed"
                job["finished"] = now()
                job["message"] = "The service stopped while this job was running. Check the drawing, then resubmit."
                self.save(job)

    def log(self, job: dict, text: str) -> None:
        with open(self.logs / f"{job['id']}.log", "a", encoding="utf-8") as f:
            f.write(f"[{now()}] {text}\n")
