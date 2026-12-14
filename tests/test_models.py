"""Tests for src/models.py: validators, task creation, updates and (de)serialisation.

Pure logic only. No file I/O happens in this module.
"""

import json
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from typing import Any

import pytest

from src.models import (
    REQUIRED_TASK_KEYS,
    Task,
    ValidationError,
    apply_updates,
    create_task,
    task_from_dict,
    task_to_dict,
    utc_now_iso,
    validate_notes,
    validate_priority,
    validate_status,
    validate_title,
)

TASK_FIELDS = frozenset({"id", "title", "priority", "status", "created_at", "notes"})
VALID_PRIORITY_VALUES = ["low", "normal", "high"]
VALID_STATUS_VALUES = ["pending", "done"]
INVALID_PRIORITIES: list[Any] = ["urgent", "", "HIGH", "High", " high", "high ", None, 5]
INVALID_STATUSES: list[Any] = ["archived", "Done", "DONE", "", None, 1]
NON_STRING_VALUES: list[Any] = [None, 0, 1, 1.5, True, ["title"], {"title": "x"}]
INVALID_TASK_IDS: list[Any] = [0, -1, True, False, "1", 1.0, None]


# ---------------------------------------------------------------------------
# create_task
# ---------------------------------------------------------------------------


def test_create_task_with_valid_input_returns_task() -> None:
    """Valid inputs produce a Task instance holding every supplied field."""
    task = create_task("Buy milk", 1, priority="high", notes="2% fat")
    assert isinstance(task, Task)
    assert task.id == 1
    assert task.title == "Buy milk"
    assert task.priority == "high"
    assert task.status == "pending"
    assert task.notes == "2% fat"


@pytest.mark.parametrize("priority", VALID_PRIORITY_VALUES)
def test_create_task_accepts_all_valid_priorities(priority: str) -> None:
    """Each of the three valid priorities is stored unchanged."""
    task = create_task("Test", 1, priority=priority)
    assert task.priority == priority


def test_create_task_default_priority_is_normal() -> None:
    """Omitting priority gives the default of normal."""
    assert create_task("Buy milk", 1).priority == "normal"


def test_create_task_default_notes_is_empty_string() -> None:
    """Omitting notes gives an empty string."""
    assert create_task("Buy milk", 1).notes == ""


def test_create_task_status_is_pending() -> None:
    """A newly created task always starts as pending."""
    assert create_task("Buy milk", 1).status == "pending"


@pytest.mark.parametrize("task_id", [1, 2, 999])
def test_create_task_assigns_the_supplied_id(task_id: int) -> None:
    """The id passed by the caller is used as-is."""
    assert create_task("Buy milk", task_id).id == task_id


def test_create_task_strips_surrounding_whitespace_from_title() -> None:
    """Leading and trailing whitespace is removed from the stored title."""
    assert create_task("   Buy milk \t\n", 1).title == "Buy milk"


@pytest.mark.parametrize("title", ["", " ", "   ", "\t\n"])
def test_create_task_with_empty_title_raises_validation_error(title: str) -> None:
    """Empty or whitespace-only titles are rejected."""
    with pytest.raises(ValidationError):
        create_task(title, 1)


def test_create_task_with_200_char_title_is_accepted() -> None:
    """A title of exactly 200 characters is the longest allowed."""
    assert len(create_task("x" * 200, 1).title) == 200


def test_create_task_with_201_char_title_raises_validation_error() -> None:
    """A title of 201 characters is one too many."""
    with pytest.raises(ValidationError):
        create_task("x" * 201, 1)


def test_create_task_measures_title_length_after_stripping() -> None:
    """Padding that is stripped away does not count towards the 200 character limit."""
    assert create_task("  " + "x" * 200 + "  ", 1).title == "x" * 200


@pytest.mark.parametrize("priority", INVALID_PRIORITIES)
def test_create_task_with_invalid_priority_raises_validation_error(priority: Any) -> None:
    """Priorities outside the valid set, including wrong case and non-strings, are rejected."""
    with pytest.raises(ValidationError):
        create_task("Buy milk", 1, priority=priority)


@pytest.mark.parametrize("value", NON_STRING_VALUES)
def test_create_task_with_non_string_title_raises_validation_error(value: Any) -> None:
    """A title that is not a str is rejected."""
    with pytest.raises(ValidationError):
        create_task(value, 1)


def test_create_task_with_500_char_notes_is_accepted() -> None:
    """Notes of exactly 500 characters are the longest allowed."""
    assert len(create_task("Buy milk", 1, notes="n" * 500).notes) == 500


def test_create_task_with_501_char_notes_raises_validation_error() -> None:
    """Notes of 501 characters are one too many."""
    with pytest.raises(ValidationError):
        create_task("Buy milk", 1, notes="n" * 501)


@pytest.mark.parametrize("notes", [None, 5, ["note"]])
def test_create_task_with_non_string_notes_raises_validation_error(notes: Any) -> None:
    """Notes that are not a str are rejected."""
    with pytest.raises(ValidationError):
        create_task("Buy milk", 1, notes=notes)


@pytest.mark.parametrize("task_id", INVALID_TASK_IDS)
def test_create_task_with_invalid_id_raises_validation_error(task_id: Any) -> None:
    """Ids must be ints of at least 1. Booleans, strings, floats and None are rejected."""
    with pytest.raises(ValidationError):
        create_task("Buy milk", task_id)


def test_utc_now_iso_has_no_fractional_seconds() -> None:
    """The timestamp uses seconds precision only."""
    assert "." not in utc_now_iso()


def test_utc_now_iso_is_a_utc_timestamp() -> None:
    """The timestamp parses as ISO 8601 with a zero UTC offset."""
    parsed = datetime.fromisoformat(utc_now_iso())
    assert parsed.utcoffset() == timedelta(0)


def test_create_task_sets_created_at_to_current_utc_time() -> None:
    """created_at is a UTC timestamp that falls between the call's start and end times."""
    before = datetime.now(timezone.utc)
    task = create_task("Buy milk", 1)
    after = datetime.now(timezone.utc)
    created = datetime.fromisoformat(task.created_at)
    assert created.utcoffset() == timedelta(0)
    assert before.replace(microsecond=0) <= created <= after


# ---------------------------------------------------------------------------
# Validators
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("title", ["a", "x" * 200])
def test_validate_title_accepts_boundary_lengths(title: str) -> None:
    """One character and 200 characters are both valid titles."""
    assert validate_title(title) == title


def test_validate_title_returns_stripped_value() -> None:
    """validate_title returns the stripped title."""
    assert validate_title("  hi  ") == "hi"


@pytest.mark.parametrize("value", NON_STRING_VALUES)
def test_validate_title_rejects_non_string(value: Any) -> None:
    """validate_title rejects any non-str input."""
    with pytest.raises(ValidationError):
        validate_title(value)


@pytest.mark.parametrize("priority", VALID_PRIORITY_VALUES)
def test_validate_priority_returns_valid_value(priority: str) -> None:
    """Each valid priority is returned unchanged."""
    assert validate_priority(priority) == priority


@pytest.mark.parametrize("priority", INVALID_PRIORITIES)
def test_validate_priority_rejects_invalid_value(priority: Any) -> None:
    """Invalid priorities raise ValidationError."""
    with pytest.raises(ValidationError):
        validate_priority(priority)


@pytest.mark.parametrize("status", VALID_STATUS_VALUES)
def test_validate_status_returns_valid_value(status: str) -> None:
    """Each valid status is returned unchanged."""
    assert validate_status(status) == status


@pytest.mark.parametrize("status", INVALID_STATUSES)
def test_validate_status_rejects_invalid_value(status: Any) -> None:
    """Invalid statuses raise ValidationError."""
    with pytest.raises(ValidationError):
        validate_status(status)


@pytest.mark.parametrize("notes", ["", "x", "x" * 500])
def test_validate_notes_accepts_boundary_lengths(notes: str) -> None:
    """Empty notes and notes of 500 characters are both valid."""
    assert validate_notes(notes) == notes


def test_validate_notes_rejects_501_characters() -> None:
    """Notes longer than 500 characters are rejected."""
    with pytest.raises(ValidationError):
        validate_notes("x" * 501)


@pytest.mark.parametrize("value", [None, 5, ["note"]])
def test_validate_notes_rejects_non_string(value: Any) -> None:
    """validate_notes rejects any non-str input."""
    with pytest.raises(ValidationError):
        validate_notes(value)


# ---------------------------------------------------------------------------
# apply_updates
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("field", "value"),
    [("title", "New title"), ("priority", "high"), ("status", "done"), ("notes", "Remember")],
)
def test_apply_updates_sets_each_field(sample_task: Task, field: str, value: str) -> None:
    """Each updatable field takes the new value."""
    apply_updates(sample_task, **{field: value})
    assert getattr(sample_task, field) == value


def test_apply_updates_returns_the_same_task_instance(sample_task: Task) -> None:
    """apply_updates mutates and returns the task it was given."""
    assert apply_updates(sample_task, status="done") is sample_task


def test_apply_updates_strips_title(sample_task: Task) -> None:
    """A title update is stored stripped."""
    apply_updates(sample_task, title="   Renamed  ")
    assert sample_task.title == "Renamed"


def test_apply_updates_with_no_arguments_leaves_task_unchanged(sample_task: Task) -> None:
    """Calling apply_updates with no fields changes nothing."""
    before = replace(sample_task)
    apply_updates(sample_task)
    assert sample_task == before


def test_apply_updates_applies_several_fields_together(sample_task: Task) -> None:
    """Multiple valid fields are all updated in one call."""
    apply_updates(sample_task, title="Renamed", priority="low", status="done", notes="n")
    assert (sample_task.title, sample_task.priority, sample_task.status, sample_task.notes) == (
        "Renamed",
        "low",
        "done",
        "n",
    )


@pytest.mark.parametrize(
    ("bad_field", "bad_value"),
    [
        ("title", ""),
        ("title", "x" * 201),
        ("priority", "urgent"),
        ("status", "archived"),
        ("notes", "x" * 501),
    ],
)
def test_apply_updates_with_one_invalid_field_leaves_every_field_unchanged(
    bad_field: str, bad_value: Any
) -> None:
    """A single invalid value aborts the whole update, even when other fields are valid."""
    task = create_task("Original", 1, priority="low", notes="keep")
    before = replace(task)
    updates: dict[str, Any] = {
        "title": "New title",
        "priority": "high",
        "status": "done",
        "notes": "changed",
    }
    updates[bad_field] = bad_value
    with pytest.raises(ValidationError):
        apply_updates(task, **updates)
    assert task == before


# ---------------------------------------------------------------------------
# task_to_dict / task_from_dict
# ---------------------------------------------------------------------------


def test_task_round_trip_preserves_every_field() -> None:
    """Serialising then deserialising a task gives back an equal task."""
    task = create_task("Buy milk", 7, priority="high", notes="2% fat")
    assert task_from_dict(task_to_dict(task)) == task


def test_task_to_dict_has_exactly_the_model_fields(sample_task: Task) -> None:
    """The serialised dict has one key per Task field and no others."""
    assert set(task_to_dict(sample_task)) == TASK_FIELDS


def test_task_to_dict_output_is_json_serialisable(sample_task: Task) -> None:
    """The serialised dict can be written to JSON without a custom encoder."""
    assert json.loads(json.dumps(task_to_dict(sample_task))) == task_to_dict(sample_task)


def test_task_from_dict_with_valid_record_returns_task(valid_record: dict[str, Any]) -> None:
    """A valid record is rebuilt into an equal Task."""
    expected = Task(
        id=1,
        title="Buy milk",
        priority="normal",
        status="pending",
        created_at="2026-01-01T09:00:00+00:00",
        notes="",
    )
    assert task_from_dict(valid_record) == expected


@pytest.mark.parametrize("key", sorted(REQUIRED_TASK_KEYS))
def test_task_from_dict_with_missing_required_key_raises_validation_error(
    valid_record: dict[str, Any], key: str
) -> None:
    """Each required key must be present. The error names the missing key."""
    del valid_record[key]
    with pytest.raises(ValidationError, match=key):
        task_from_dict(valid_record)


def test_task_from_dict_without_notes_defaults_to_empty_string(valid_record: dict[str, Any]) -> None:
    """A record without a notes key loads with empty notes."""
    del valid_record["notes"]
    assert task_from_dict(valid_record).notes == ""


@pytest.mark.parametrize("bad_id", ["1", 1.0, True, 0, -5, None])
def test_task_from_dict_with_invalid_id_raises_validation_error(
    valid_record: dict[str, Any], bad_id: Any
) -> None:
    """A record id must be an int of at least 1, not a bool, string or float."""
    valid_record["id"] = bad_id
    with pytest.raises(ValidationError):
        task_from_dict(valid_record)


@pytest.mark.parametrize(
    ("field", "bad_value"),
    [
        ("title", ""),
        ("title", 42),
        ("priority", "urgent"),
        ("priority", None),
        ("status", "archived"),
        ("created_at", "yesterday"),
        ("created_at", 1700000000),
        ("notes", "x" * 501),
        ("notes", None),
    ],
)
def test_task_from_dict_with_invalid_field_raises_validation_error(
    valid_record: dict[str, Any], field: str, bad_value: Any
) -> None:
    """Wrong types and invalid values in any field are rejected."""
    valid_record[field] = bad_value
    with pytest.raises(ValidationError):
        task_from_dict(valid_record)


@pytest.mark.parametrize("record", [[], "task", None, 42])
def test_task_from_dict_with_non_object_raises_validation_error(record: Any) -> None:
    """A record that is not a JSON object is rejected."""
    with pytest.raises(ValidationError):
        task_from_dict(record)


def test_task_from_dict_accepts_z_suffix_timestamp(valid_record: dict[str, Any]) -> None:
    """A created_at ending in Z is accepted as UTC and kept as written."""
    valid_record["created_at"] = "2026-01-01T09:00:00Z"
    assert task_from_dict(valid_record).created_at == "2026-01-01T09:00:00Z"


def test_validation_error_is_a_value_error() -> None:
    """ValidationError subclasses ValueError so existing ValueError handlers still catch it."""
    assert issubclass(ValidationError, ValueError)
