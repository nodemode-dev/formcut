import contextlib
import json
import re
import threading
import time
from pathlib import Path

from .durable import read_json, set_aside, write_json
from .paths import DATA_DIR

PROJECTS_FILE = DATA_DIR / "projects.json"
# Every project also as a file of its own (v2.2.3): projects.json held them all, and a damaged one failed every
# project. It is now durable (durable.py: written whole, the previous version kept, a damaged file set aside and its
# backup read), and when it and its backup are both gone it is rebuilt from these.
RECORDS_DIR = DATA_DIR / "project-records"
_lock = threading.Lock()
_record_texts: dict[str, str] = {}


_PLAIN_ID = re.compile(r"[A-Za-z0-9_-]{1,64}")
_DEVICE_NAMES = re.compile(r"(?i)(con|prn|aux|nul|com[0-9]|lpt[0-9])")


def safe_id(project_id) -> bool:
    """An id of the kind formcut issues (letters, digits, - and _, as a uuid's hex is), so it names one file of its own
    inside formcut's folders on every system: no separator, drive, dot or device name."""
    return type(project_id) is str and bool(_PLAIN_ID.fullmatch(project_id)) and not _DEVICE_NAMES.fullmatch(project_id)


def id_path(folder: Path, project_id, suffix: str) -> Path | None:
    """The file kept for a project id in folder, or None when the id is not a plain one or the file is not in folder."""
    if not safe_id(project_id):
        return None
    path = Path(folder) / f"{project_id}{suffix}"
    try:
        return path if path.resolve().parent == Path(folder).resolve() else None
    except (OSError, RuntimeError):
        return None


def _read() -> list[dict]:
    """projects.json; when it is missing or damaged, the projects' own records (the latest word on each, a deleted
    project's gone with it), else its backup (one save behind), else none."""
    try:
        projects = json.loads(PROJECTS_FILE.read_text(encoding="utf-8"))
        if isinstance(projects, list):
            return projects
        raise ValueError("not a list of projects")
    except FileNotFoundError:
        pass
    except (OSError, ValueError) as exc:
        set_aside(PROJECTS_FILE, exc)
    rebuilt = []
    for path in sorted(RECORDS_DIR.glob("*.json")) if RECORDS_DIR.is_dir() else []:
        with contextlib.suppress(OSError, ValueError):
            project = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(project, dict) and project.get("id"):
                rebuilt.append(project)
    if rebuilt:
        write_json(PROJECTS_FILE, rebuilt, keep_backup=False)
        return rebuilt
    return read_json(PROJECTS_FILE, [])


def _write(projects: list[dict]) -> None:
    write_json(PROJECTS_FILE, projects)
    RECORDS_DIR.mkdir(parents=True, exist_ok=True)
    for project in projects:
        project_id = project.get("id")
        record = id_path(RECORDS_DIR, project_id, ".json")
        if record is None:
            continue
        text = json.dumps(project)
        if _record_texts.get(project_id) != text:
            write_json(record, project, indent=None, keep_backup=False)
            _record_texts[project_id] = text


def list_projects() -> list[dict]:
    with _lock:
        return _read()


def get_project(project_id: str) -> dict | None:
    with _lock:
        found = next((p for p in _read() if p["id"] == project_id), None)
    # a project saved before the RPC wrote one (or from elsewhere without one) reads back with its first timeline active
    if found is None:
        return None
    active = found.get("activeTimeline")
    timelines = found.get("timelines") or []
    if isinstance(active, bool) or not isinstance(active, int) or not 0 <= active < max(1, len(timelines)):
        return {**found, "activeTimeline": 0}  # an index past the timelines (one was removed elsewhere) is the first
    return found


def save_project(project: dict, expected_revision: int | None = None) -> dict:
    project = {key: value for key, value in project.items() if key != "fileError"}
    saved = _save_project(project, expected_revision)
    # Opt-in sync: the package follows the save into the project's own sync folder, when it names one.
    document = saved.get("document") or saved
    if document.get("syncFolder"):
        from .project_packages import sync_after_save

        # a folder that vanished or a full disk does not fail the save; the next save tries again
        with contextlib.suppress(OSError, ValueError):
            sync_after_save(saved)
    # a project kept in a .fmc file: the file follows the save (project_files.py)
    from .project_files import after_save

    error = after_save(saved)
    return {**saved, "fileError": error} if error else saved


def _save_project(project: dict, expected_revision: int | None = None) -> dict:
    # When it was last written, so the home screen can say more than a title.
    project = {**project, "updated": time.time()}
    with _lock:
        projects = _read()
        current = next((p for p in projects if p["id"] == project["id"]), None)
        version = int(current.get("revision", 0)) if current else 0
        if expected_revision is not None and expected_revision != version:
            raise ValueError("Project changed; reload before saving")
        project["revision"] = version + 1
        projects = [p for p in projects if p["id"] != project["id"]]
        projects.append(project)
        _write(projects)
        return project


def delete_project(project_id: str) -> bool:
    with _lock:
        projects = _read()
        remaining = [p for p in projects if p["id"] != project_id]
        if len(remaining) == len(projects):
            return False
        _write(remaining)
        record = id_path(RECORDS_DIR, project_id, ".json")
        if record is not None:
            record.unlink(missing_ok=True)  # deleted: not to be rebuilt
        _record_texts.pop(project_id, None)
        return True
