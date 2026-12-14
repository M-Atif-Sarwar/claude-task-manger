"""Task data model, validators and pure (de)serialisation helpers for QuickTask.

This module performs no file I/O and uses only the standard library.
"""

from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from typing import Any

FIELD_ID = "id"
FIELD_TITLE = "title"
FIELD_PRIORITY = "priority"
FIELD_STATUS = "status"
FIELD_CREATED_AT = "created_at"
FIELD_NOTES = "notes"
VALID_PRIORITIES = frozenset({"low", "normal", "high"})
VALID_STATUSES = frozenset({"pending", "done"})
DEFAULT_PRIORITY = "normal"
DEFAULT_STATUS = "pending"
MAX_TITLE_LENGTH = 200
MAX_NOTES_LENGTH = 500
REQUIRED_TASK_KEYS = frozenset({FIELD_ID, FIELD_TITLE, FIELD_PRIORITY, FIELD_STATUS, FIELD_CREATED_AT})

TIMESTAMP_PRECISION = "seconds"
UTC_Z_SUFFIX = "Z"
UTC_OFFSET_SUFFIX = "+00:00"
MIN_TASK_ID = 1

MSG_TITLE_NOT_STRING = "Title must be a string"
MSG_TITLE_EMPTY = "Title cannot be empty"
MSG_TITLE_TOO_LONG = f"Title must be {MAX_TITLE_LENGTH} characters or fewer"
MSG_NOTES_NOT_STRING = "Notes must be a string"
MSG_NOTES_TOO_LONG = f"Notes must be {MAX_NOTES_LENGTH} characters or fewer"
MSG_PRIORITY_INVALID = "Priority must be one of: {choices}"
MSG_STATUS_INVALID = "Status must be one of: {choices}"
MSG_ID_INVALID = f"Task id must be an integer of {MIN_TASK_ID} or greater"
MSG_RECORD_NOT_OBJECT = "Task record must be a JSON object"
MSG_RECORD_MISSING_KEYS = "Task record is missing required keys: {keys}"
MSG_CREATED_AT_INVALID = "created_at must be an ISO 8601 datetime string"


class ValidationError(ValueError):
    """Raised when a task field or task record fails validation."""


@dataclass
class Task:
    """A single task. Fields mirror the CLAUDE.md data model."""

    id: int
    title: str
    priority: str
    status: str
    created_at: str
    notes: str = ""


def utc_now_iso() -> str:
    """Return the current UTC time as an ISO 8601 string with seconds precision."""
    return datetime.now(timezone.utc).isoformat(timespec=TIMESTAMP_PRECISION)


def validate_title(title: str) -> str:
    """Strip surrounding whitespace from title and enforce 1 to MAX_TITLE_LENGTH characters.

    Returns the stripped title. Raises ValidationError for non-str, empty or too-long input.
    """
    if not isinstance(title, str):
        raise ValidationError(MSG_TITLE_NOT_STRING)
    cleaned = title.strip()
    if not cleaned:
        raise ValidationError(MSG_TITLE_EMPTY)
    if len(cleaned) > MAX_TITLE_LENGTH:
        raise ValidationError(MSG_TITLE_TOO_LONG)
    return cleaned


def validate_priority(priority: str) -> str:
    """Return priority if it is exactly one of VALID_PRIORITIES (case-sensitive).

    Raises ValidationError otherwise, including for non-str input.
    """
    if not isinstance(priority, str) or priority not in VALID_PRIORITIES:
        raise ValidationError(MSG_PRIORITY_INVALID.format(choices=", ".join(sorted(VALID_PRIORITIES))))
    return priority


def validate_status(status: str) -> str:
    """Return status if it is exactly one of VALID_STATUSES (case-sensitive).

    Raises ValidationError otherwise, including for non-str input.
    """
    if not isinstance(status, str) or status not in VALID_STATUSES:
        raise ValidationError(MSG_STATUS_INVALID.format(choices=", ".join(sorted(VALID_STATUSES))))
    return status


def validate_notes(notes: str) -> str:
    """Return notes if it is a str of at most MAX_NOTES_LENGTH characters. Empty is valid.

    Raises ValidationError for non-str input or input that is too long.
    """
    if not isinstance(notes, str):
        raise ValidationError(MSG_NOTES_NOT_STRING)
    if len(notes) > MAX_NOTES_LENGTH:
        raise ValidationError(MSG_NOTES_TOO_LONG)
    return notes


def _validate_task_id(task_id: Any) -> int:
    """Return task_id if it is an int (not bool) and at least MIN_TASK_ID.

    Raises ValidationError otherwise.
    """
    if isinstance(task_id, bool) or not isinstance(task_id, int) or task_id < MIN_TASK_ID:
        raise ValidationError(MSG_ID_INVALID)
    return task_id


def _validate_created_at(created_at: Any) -> str:
    """Return created_at if it is a str that parses as an ISO 8601 datetime.

    A trailing 'Z' is accepted as UTC. Raises ValidationError otherwise.
    """
    if not isinstance(created_at, str):
        raise ValidationError(MSG_CREATED_AT_INVALID)
    candidate = created_at
    if candidate.endswith(UTC_Z_SUFFIX):
        candidate = candidate[: -len(UTC_Z_SUFFIX)] + UTC_OFFSET_SUFFIX
    try:
        datetime.fromisoformat(candidate)
    except ValueError as exc:
        raise ValidationError(MSG_CREATED_AT_INVALID) from exc
    return created_at


def create_task(
    title: str,
    task_id: int,
    priority: str = DEFAULT_PRIORITY,
    notes: str = "",
) -> Task:
    """Create a new Task instance with validation applied.

    The caller supplies task_id. Status is DEFAULT_STATUS and created_at is the
    current UTC time. Raises ValidationError if any argument is invalid.
    """
    return Task(
        id=_validate_task_id(task_id),
        title=validate_title(title),
        priority=validate_priority(priority),
        status=DEFAULT_STATUS,
        created_at=utc_now_iso(),
        notes=validate_notes(notes),
    )


def apply_updates(
    task: Task,
    *,
    title: str | None = None,
    priority: str | None = None,
    status: str | None = None,
    notes: str | None = None,
) -> Task:
    """Apply every non-None argument to task, validating all of them first.

    The update is all-or-nothing: if any value is invalid, ValidationError is
    raised and the task is left unchanged. Returns the same task instance.
    """
    validated: dict[str, str] = {}
    if title is not None:
        validated[FIELD_TITLE] = validate_title(title)
    if priority is not None:
        validated[FIELD_PRIORITY] = validate_priority(priority)
    if status is not None:
        validated[FIELD_STATUS] = validate_status(status)
    if notes is not None:
        validated[FIELD_NOTES] = validate_notes(notes)
    for field_name, value in validated.items():
        setattr(task, field_name, value)
    return task


def task_to_dict(task: Task) -> dict[str, Any]:
    """Serialise a Task to a JSON-compatible dict keyed by field name."""
    return asdict(task)


def task_from_dict(data: dict[str, Any]) -> Task:
    """Rebuild and validate a Task from a dict produced by task_to_dict.

    Raises ValidationError for a non-dict value, missing required keys, wrong
    types or invalid values. A missing 'notes' key defaults to an empty string.
    """
    if not isinstance(data, dict):
        raise ValidationError(MSG_RECORD_NOT_OBJECT)
    missing = REQUIRED_TASK_KEYS - set(data.keys())
    if missing:
        raise ValidationError(MSG_RECORD_MISSING_KEYS.format(keys=", ".join(sorted(missing))))
    return Task(
        id=_validate_task_id(data[FIELD_ID]),
        title=validate_title(data[FIELD_TITLE]),
        priority=validate_priority(data[FIELD_PRIORITY]),
        status=validate_status(data[FIELD_STATUS]),
        created_at=_validate_created_at(data[FIELD_CREATED_AT]),
        notes=validate_notes(data.get(FIELD_NOTES, "")),
    )
