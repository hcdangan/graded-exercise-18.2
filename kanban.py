"""Default-off Hermes-style Kanban task queue (AGENTS.md stretch 10.3).

Tasks live in ``queue/task-<id>.json``; an exclusive ``os.open(..., O_CREAT|O_EXCL)``
lock file provides atomic claiming so multiple team replicas never double-claim.
The graded evaluation path does not use this module; it exists for the multi-replica
experiment described in the assignment.
"""
from __future__ import annotations

import json
import os
import re
import time
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent
QUEUE_DIR = ROOT / "queue"
TASK_SCHEMA_VERSION = 1
_SAFE_ID_RE = re.compile(r"[^A-Za-z0-9_-]+")


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _sanitize(task_id: str) -> str:
    return _SAFE_ID_RE.sub("_", task_id.strip()).strip("_") or "task"


@dataclass
class Task:
    id: str
    topic: str
    status: str = "pending"  # pending | claimed | done
    claimer: str | None = None
    claimed_at: str | None = None
    completed_at: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _queue_dir(queue_dir: Path | None) -> Path:
    path = Path(queue_dir) if queue_dir else QUEUE_DIR
    path.mkdir(parents=True, exist_ok=True)
    return path


def _task_path(task_id: str, queue_dir: Path | None = None) -> Path:
    return _queue_dir(queue_dir) / f"task-{_sanitize(task_id)}.json"


def _lock_path(task_id: str, queue_dir: Path | None = None) -> Path:
    return _queue_dir(queue_dir) / f"task-{_sanitize(task_id)}.lock"


def _atomic_write(path: Path, payload: dict[str, Any]) -> None:
    tmp = path.with_name(path.name + ".tmp")
    with tmp.open("w", encoding="utf-8") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(tmp, path)


def _read_task(task_id: str, queue_dir: Path | None = None) -> Task:
    envelope = json.loads(_task_path(task_id, queue_dir).read_text(encoding="utf-8"))
    if envelope.get("schema_version") != TASK_SCHEMA_VERSION:
        raise ValueError(f"unknown task schema for {task_id}")
    return Task(**envelope["task"])


def enqueue(task_id: str, topic: str, queue_dir: Path | None = None) -> Task:
    task = Task(id=_sanitize(task_id), topic=topic)
    _atomic_write(_task_path(task.id, queue_dir), {"schema_version": TASK_SCHEMA_VERSION, "task": task.to_dict()})
    return task


def list_tasks(queue_dir: Path | None = None) -> list[Task]:
    tasks: list[Task] = []
    for path in sorted(_queue_dir(queue_dir).glob("task-*.json")):
        try:
            tasks.append(_read_task(path.stem[len("task-"):], queue_dir))
        except (OSError, ValueError, KeyError, TypeError):
            continue
    return tasks


def _try_lock(task_id: str, claimer: str, queue_dir: Path | None, stale_seconds: float) -> bool:
    lock = _lock_path(task_id, queue_dir)
    try:
        descriptor = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError:
        try:
            age = time.time() - lock.stat().st_mtime
        except OSError:
            return False
        if age < stale_seconds:
            return False
        # Stale lock from a crashed claimant: reclaim it.
        try:
            lock.unlink()
        except OSError:
            return False
        try:
            descriptor = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except FileExistsError:
            return False
    with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
        json.dump({"claimer": claimer, "locked_at": now_iso()}, handle)
    return True


def claim_next(claimer: str, queue_dir: Path | None = None, *, stale_seconds: float = 600.0) -> Task | None:
    """Atomically claim the oldest pending task (or a crashed claim past ``stale_seconds``)."""
    candidates: list[Task] = []
    for task in list_tasks(queue_dir):
        if task.status == "pending":
            candidates.append(task)
        elif task.status == "claimed":
            try:
                age = time.time() - _lock_path(task.id, queue_dir).stat().st_mtime
            except OSError:
                age = float("inf")
            if age >= stale_seconds:
                candidates.append(task)
    for task in sorted(candidates, key=lambda item: item.id):
        if not _try_lock(task.id, claimer, queue_dir, stale_seconds):
            continue
        updated = Task(id=task.id, topic=task.topic, status="claimed", claimer=claimer, claimed_at=now_iso())
        _atomic_write(_task_path(task.id, queue_dir), {"schema_version": TASK_SCHEMA_VERSION, "task": updated.to_dict()})
        return updated
    return None


def complete(task_id: str, claimer: str, queue_dir: Path | None = None) -> bool:
    """Mark a claimed task done; only the claim holder may complete it."""
    lock = _lock_path(task_id, queue_dir)
    try:
        owner = json.loads(lock.read_text(encoding="utf-8")).get("claimer")
    except (OSError, json.JSONDecodeError):
        return False
    if owner != claimer:
        return False
    task = _read_task(task_id, queue_dir)
    updated = Task(id=task.id, topic=task.topic, status="done", claimer=claimer,
                   claimed_at=task.claimed_at, completed_at=now_iso())
    _atomic_write(_task_path(task_id, queue_dir), {"schema_version": TASK_SCHEMA_VERSION, "task": updated.to_dict()})
    lock.unlink(missing_ok=True)
    return True


def release_task(task_id: str, claimer: str, queue_dir: Path | None = None) -> bool:
    """Return a claimed task to the pool (e.g. after a transient worker failure)."""
    lock = _lock_path(task_id, queue_dir)
    try:
        owner = json.loads(lock.read_text(encoding="utf-8")).get("claimer")
    except (OSError, json.JSONDecodeError):
        return False
    if owner != claimer:
        return False
    task = _read_task(task_id, queue_dir)
    updated = Task(id=task.id, topic=task.topic, status="pending", claimer=None,
                   claimed_at=None, completed_at=task.completed_at)
    _atomic_write(_task_path(task_id, queue_dir), {"schema_version": TASK_SCHEMA_VERSION, "task": updated.to_dict()})
    lock.unlink(missing_ok=True)
    return True
