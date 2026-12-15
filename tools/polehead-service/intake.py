"""Turns one request (from the upload page or SmartSuite) into a job folder and a queued job."""

from __future__ import annotations

import io
import re
import shutil
import zipfile
from pathlib import Path

from jobs import JobStore


class DuplicateJob(ValueError):
    """The project already has a job queued or running."""


def safe_filename(name: str) -> str:
    name = Path(name.replace("\\", "/")).name
    name = re.sub(r"[^A-Za-z0-9 ._()#&+-]", "_", name).strip(" .")
    return name or "upload"


def unique_folder(input_dir: Path, project: str) -> str:
    name, n = project, 1
    while (input_dir / name).exists():
        n += 1
        name = f"{project}_r{n}"
    return name


def clean_project(cfg: dict, raw: str) -> str:
    project = re.sub(r"\s+", "", raw or "").upper()
    if not re.fullmatch(cfg.get("project_pattern", r"^TD\d{6,8}$"), project):
        raise ValueError("Project must be a TD number, like TD2564437.")
    return project


def check_files(cfg: dict, names: list[str]) -> None:
    if not names:
        raise ValueError("Attach at least one file.")
    allowed = {e.lower() for e in cfg["allowed_extensions"]}
    for name in names:
        if Path(name).suffix.lower() not in allowed:
            raise ValueError(f"{name}: file type not accepted ({', '.join(sorted(allowed))}).")


def unpack_zips(cfg: dict, uploads: list[tuple[str, bytes]]) -> tuple[list[tuple[str, bytes]], list[str]]:
    """Replace each zip by the usable files in it. Returns the files and the names left out."""
    allowed = {e.lower() for e in cfg["allowed_extensions"]} - {".zip"}
    room = cfg.get("max_unzipped_mb", 500) * 1024 * 1024
    files, skipped = [], []
    for name, data in uploads:
        if Path(name).suffix.lower() != ".zip":
            files.append((name, data))
            continue
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                for item in z.infolist():
                    inner = item.filename.replace("\\", "/")
                    base = inner.rsplit("/", 1)[-1]
                    if item.is_dir() or inner.startswith("__MACOSX/") or base.startswith((".", "~$")):
                        continue
                    if Path(base).suffix.lower() not in allowed:
                        skipped.append(base)
                        continue
                    with z.open(item) as f:
                        content = f.read(room + 1)  # counts real bytes, whatever size the zip claims
                    room -= len(content)
                    if room < 0:
                        raise ValueError(f"{name} unpacks to more than {cfg.get('max_unzipped_mb', 500)} MB.")
                    files.append((base, content))
        except (zipfile.BadZipFile, RuntimeError, NotImplementedError, EOFError, OSError):
            raise ValueError(f"{name} could not be opened. It may be damaged or have a password.") from None
    if not files:
        raise ValueError(f"The zip has no files that can be used ({', '.join(sorted(allowed))}).")
    return files, skipped


def create_job(cfg: dict, store: JobStore, *, project: str, planner: str, email: str, notes: str,
               uploads: list[tuple[str, bytes]], job_type: str = "poleheads", **extra) -> dict:
    """Validate, write the job folder and queue the job. Raises ValueError with a planner-readable reason."""
    project = clean_project(cfg, project)
    email = (email or "").strip()
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        raise ValueError("Enter a valid email address.")
    planner = (planner or "").strip()[:80]
    if not planner:
        raise ValueError("Enter your name.")
    check_files(cfg, [name for name, _ in uploads])
    uploads, skipped = unpack_zips(cfg, uploads)
    if store.active_for(project):
        raise DuplicateJob(f"{project} is already in the queue. Wait for it to finish, then resubmit.")

    input_dir = Path(cfg["uds_root"]) / "Input"
    folder_name = unique_folder(input_dir, project)
    folder = input_dir / folder_name
    folder.mkdir(parents=True)
    dwg_name = f"{project}{cfg.get('drawing_suffix', ' Poleheads.dwg')}"

    written: list[str] = []
    taken = {dwg_name.lower()}
    for raw_name, data in uploads:
        name = safe_filename(raw_name)
        stem, suffix, n = Path(name).stem, Path(name).suffix, 1
        while name.lower() in taken:  # two uploads with one name, or one named like the job drawing
            n += 1
            name = f"{stem} ({n}){suffix}"
        taken.add(name.lower())
        (folder / name).write_bytes(data)
        written.append(name)
    shutil.copyfile(cfg["template_dwg"], folder / dwg_name)

    return store.create(
        project=project, folder_name=folder_name, job_folder=str(folder), dwg_name=dwg_name,
        job_type=job_type, planner=planner, email=email, notes=(notes or "")[:2000], files=written, skipped=skipped, **extra,
    )
