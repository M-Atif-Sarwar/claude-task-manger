"""JSON persistence and load-modify-save operations for QuickTask.

Every public function takes a keyword-only ``path`` argument. When it is None,
the module-level ``TASKS_FILE`` is read at call time, so tests can redirect it
with monkeypatch. Stdlib imports plus the models module only.
"""

import json
import logging
import os
from pathlib import Path
from typing import Any

from src.models import (
    DEFAULT_PRIORITY,
    Task,
    ValidationError,
    apply_updates,
    create_task,
    task_from_dict,
    task_to_dict,
    validate_status,
)

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = PROJECT_ROOT / "data"
TASKS_FILE = DATA_DIR / "tasks.json"
ENCODING = "utf-8"
JSON_INDENT = 2
TEMP_SUFFIX = ".tmp"
FILE_TRAILING_NEWLINE = "\n"
EMPTY_ID_DEFAULT = 0
FIRST_TASK_ID = 1

MSG_READ_FAILED = "Cannot read tasks file: {error}"
MSG_WRITE_FAILED = "Cannot write tasks file: {error}"
MSG_CORRUPT_JSON = "Corrupt data file: {error}"
MSG_TOP_LEVEL_NOT_LIST = "Corrupt data file: top-level value must be a JSON array"
MSG_INVALID_RECORD = "Invalid task record at index {index}: {error}"
MSG_DUPLICATE_ID = "Duplicate task id {task_id} in tasks data"
MSG_TASK_NOT_FOUND = "Task #{task_id} not found"
MSG_TEMP_CLEANUP_FAILED = "Could not remove temporary file %s: %s"

logger = logging.getLogger(__name__)


class StorageError(Exception):
    """Raised when the tasks file cannot be read, parsed, or written."""


class TaskNotFoundError(LookupError):
    """Raised when no task with the requested id exists."""


def _resolve_path(path: Path | None) -> Path:
    """Return path if given, otherwise the current value of TASKS_FILE."""
    return path if path is not None else TASKS_FILE


def _normalise_tasks(tasks: list[Task]) -> list[Task]:
    """Return tasks sorted by ascending id after checking that ids are unique.

    Raises StorageError if two tasks share an id.
    """
    seen: set[int] = set()
    for task in tasks:
        if task.id in seen:
            raise StorageError(MSG_DUPLICATE_ID.format(task_id=task.id))
        seen.add(task.id)
    return sorted(tasks, key=lambda task: task.id)


def _parse_tasks(text: str) -> list[Task]:
    """Parse JSON text holding a top-level array of task records.

    Raises StorageError for invalid JSON, a non-list top level, an invalid
    record (naming its index) or duplicate ids.
    """
    try:
        payload: Any = json.loads(text)
    except json.JSONDecodeError as exc:
        raise StorageError(MSG_CORRUPT_JSON.format(error=exc)) from exc
    if not isinstance(payload, list):
        raise StorageError(MSG_TOP_LEVEL_NOT_LIST)
    tasks: list[Task] = []
    for index, record in enumerate(payload):
        try:
            tasks.append(task_from_dict(record))
        except ValidationError as exc:
            raise StorageError(MSG_INVALID_RECORD.format(index=index, error=exc)) from exc
    return _normalise_tasks(tasks)


def _remove_temp_file(temp: Path) -> None:
    """Delete a leftover temp file after a failed write, logging any cleanup failure."""
    try:
        temp.unlink(missing_ok=True)
    except OSError as exc:
        logger.warning(MSG_TEMP_CLEANUP_FAILED, temp, exc)


def get_next_id(tasks: list[Task]) -> int:
    """Return the largest existing task id plus one, or 1 when the list is empty."""
    return max((task.id for task in tasks), default=EMPTY_ID_DEFAULT) + FIRST_TASK_ID


def find_task(tasks: list[Task], task_id: int) -> Task | None:
    """Return the task with the given id, or None if no task matches."""
    for task in tasks:
        if task.id == task_id:
            return task
    return None


def require_task(tasks: list[Task], task_id: int) -> Task:
    """Return the task with the given id, or raise TaskNotFoundError if absent."""
    task = find_task(tasks, task_id)
    if task is None:
        raise TaskNotFoundError(MSG_TASK_NOT_FOUND.format(task_id=task_id))
    return task


def load_tasks(*, path: Path | None = None) -> list[Task]:
    """Read and validate all tasks, sorted by id.

    A missing, empty or whitespace-only file returns an empty list. Raises
    StorageError on OS errors, undecodable bytes or invalid content.
    """
    target = _resolve_path(path)
    try:
        text = target.read_text(encoding=ENCODING)
    except FileNotFoundError:
        return []
    except (OSError, UnicodeDecodeError) as exc:
        raise StorageError(MSG_READ_FAILED.format(error=exc)) from exc
    if not text.strip():
        return []
    return _parse_tasks(text)


def save_tasks(tasks: list[Task], *, path: Path | None = None) -> None:
    """Atomically write the full task list as a JSON array sorted by id.

    Creates the parent directory if needed. Writes to a temp file first and then
    replaces the target. On failure the temp file is removed and StorageError is
    raised.
    """
    target = _resolve_path(path)
    ordered = _normalise_tasks(tasks)
    text = json.dumps([task_to_dict(task) for task in ordered], indent=JSON_INDENT)
    temp = target.with_name(target.name + TEMP_SUFFIX)
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        temp.write_text(text + FILE_TRAILING_NEWLINE, encoding=ENCODING)
        os.replace(temp, target)
    except OSError as exc:
        _remove_temp_file(temp)
        raise StorageError(MSG_WRITE_FAILED.format(error=exc)) from exc


def list_tasks(*, status: str | None = None, path: Path | None = None) -> list[Task]:
    """Load tasks sorted by id, optionally keeping only those with the given status.

    The status filter is validated with validate_status before use.
    """
    if status is not None:
        status = validate_status(status)
    tasks = load_tasks(path=path)
    if status is None:
        return tasks
    return [task for task in tasks if task.status == status]


def get_task(task_id: int, *, path: Path | None = None) -> Task:
    """Load and return the task with the given id. Raises TaskNotFoundError if absent."""
    return require_task(load_tasks(path=path), task_id)


def add_task(
    title: str,
    *,
    priority: str = DEFAULT_PRIORITY,
    notes: str = "",
    path: Path | None = None,
) -> Task:
    """Create and persist a new task with the next free id. Returns the new task.

    Validation runs before anything is written, so an invalid task leaves the
    file unchanged.
    """
    tasks = load_tasks(path=path)
    new_task = create_task(title, get_next_id(tasks), priority=priority, notes=notes)
    tasks.append(new_task)
    save_tasks(tasks, path=path)
    return new_task


def update_task(
    task_id: int,
    *,
    path: Path | None = None,
    title: str | None = None,
    priority: str | None = None,
    status: str | None = None,
    notes: str | None = None,
) -> Task:
    """Apply the given field updates to one task and persist the change.

    Raises TaskNotFoundError for an unknown id and ValidationError for an invalid
    field. In both cases the file is not written.
    """
    tasks = load_tasks(path=path)
    task = require_task(tasks, task_id)
    apply_updates(task, title=title, priority=priority, status=status, notes=notes)
    save_tasks(tasks, path=path)
    return task


def delete_task(task_id: int, *, path: Path | None = None) -> Task:
    """Remove one task and persist the change. Returns the removed task.

    Raises TaskNotFoundError if no task has the given id.
    """
    tasks = load_tasks(path=path)
    removed = require_task(tasks, task_id)
    remaining = [task for task in tasks if task.id != task_id]
    save_tasks(remaining, path=path)
    return removed
