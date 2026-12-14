"""Tests for src/storage.py: JSON persistence and the load-modify-save operations.

Every file-backed test uses the ``isolated_storage`` sandbox from conftest.py,
so the project's real data/tasks.json is never read or written.
"""

import json
import logging
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from src import storage
from src.models import Task, ValidationError, create_task
from src.storage import (
    ENCODING,
    StorageError,
    TaskNotFoundError,
    add_task,
    delete_task,
    find_task,
    get_next_id,
    get_task,
    list_tasks,
    load_tasks,
    require_task,
    save_tasks,
    update_task,
)

def _tasks(*ids: int) -> list[Task]:
    """Build one valid pending task per id, titled 'Task <id>'."""
    return [create_task(f"Task {task_id}", task_id) for task_id in ids]


def _ids(tasks: list[Task]) -> list[int]:
    """Return the ids of tasks in list order."""
    return [task.id for task in tasks]


# ---------------------------------------------------------------------------
# load_tasks
# ---------------------------------------------------------------------------


def test_load_tasks_with_missing_file_returns_empty_list(isolated_storage: Path) -> None:
    """A file that does not exist yet is treated as an empty task list."""
    assert not isolated_storage.exists()
    assert load_tasks(path=isolated_storage) == []


def test_load_tasks_with_empty_file_returns_empty_list(isolated_storage: Path) -> None:
    """A zero-byte file is treated as an empty task list."""
    isolated_storage.write_text("", encoding=ENCODING)
    assert load_tasks(path=isolated_storage) == []


@pytest.mark.parametrize("text", [" ", "\n", " \t\r\n "])
def test_load_tasks_with_whitespace_only_file_returns_empty_list(isolated_storage: Path, text: str) -> None:
    """A file containing only whitespace is treated as an empty task list."""
    isolated_storage.write_text(text, encoding=ENCODING)
    assert load_tasks(path=isolated_storage) == []


def test_load_tasks_with_valid_file_returns_task(
    isolated_storage: Path, valid_record: dict[str, Any]
) -> None:
    """A file holding one valid record loads as one equal Task."""
    isolated_storage.write_text(json.dumps([valid_record]), encoding=ENCODING)
    assert load_tasks(path=isolated_storage) == [
        Task(
            id=1,
            title="Buy milk",
            priority="normal",
            status="pending",
            created_at="2026-01-01T09:00:00+00:00",
            notes="",
        )
    ]


def test_load_tasks_returns_tasks_sorted_by_id(
    isolated_storage: Path, valid_record: dict[str, Any]
) -> None:
    """Records stored out of order are returned in ascending id order."""
    records = [{**valid_record, "id": task_id, "title": f"Task {task_id}"} for task_id in (3, 1, 2)]
    isolated_storage.write_text(json.dumps(records), encoding=ENCODING)
    assert _ids(load_tasks(path=isolated_storage)) == [1, 2, 3]


@pytest.mark.parametrize("text", ['[{"id": 1,', "not json", "[1, 2,]"])
def test_load_tasks_with_invalid_json_raises_storage_error(
    write_raw_tasks: Callable[[str], None], isolated_storage: Path, text: str
) -> None:
    """Syntactically invalid JSON raises StorageError."""
    write_raw_tasks(text)
    with pytest.raises(StorageError, match="Corrupt data file"):
        load_tasks(path=isolated_storage)


@pytest.mark.parametrize("text", ['{"id": 1}', "null", '"text"', "42", "true"])
def test_load_tasks_with_non_list_top_level_raises_storage_error(
    write_raw_tasks: Callable[[str], None], isolated_storage: Path, text: str
) -> None:
    """A top-level JSON value that is not an array raises StorageError."""
    write_raw_tasks(text)
    with pytest.raises(StorageError, match="must be a JSON array"):
        load_tasks(path=isolated_storage)


def test_load_tasks_with_bad_record_names_the_index(
    isolated_storage: Path, valid_record: dict[str, Any]
) -> None:
    """When one record is invalid, the StorageError message names its position."""
    bad_record = {**valid_record, "id": 2, "priority": "urgent"}
    isolated_storage.write_text(json.dumps([valid_record, bad_record]), encoding=ENCODING)
    with pytest.raises(StorageError, match="index 1"):
        load_tasks(path=isolated_storage)


def test_load_tasks_with_non_object_record_raises_storage_error(
    write_raw_tasks: Callable[[str], None], isolated_storage: Path
) -> None:
    """A record that is not a JSON object raises StorageError."""
    write_raw_tasks('["not a record"]')
    with pytest.raises(StorageError, match="index 0"):
        load_tasks(path=isolated_storage)


def test_load_tasks_with_duplicate_ids_raises_storage_error(
    isolated_storage: Path, valid_record: dict[str, Any]
) -> None:
    """Two records sharing an id raise StorageError rather than loading silently."""
    isolated_storage.write_text(json.dumps([valid_record, valid_record]), encoding=ENCODING)
    with pytest.raises(StorageError, match="Duplicate task id 1"):
        load_tasks(path=isolated_storage)


def test_load_tasks_with_undecodable_bytes_raises_storage_error(isolated_storage: Path) -> None:
    """Bytes that are not valid UTF-8 raise StorageError."""
    isolated_storage.write_bytes(b"\xff\xfe\x00[")
    with pytest.raises(StorageError):
        load_tasks(path=isolated_storage)


def test_load_tasks_when_path_is_a_directory_raises_storage_error(tmp_path: Path) -> None:
    """An OS-level read failure is wrapped in StorageError."""
    directory = tmp_path / "not_a_file"
    directory.mkdir()
    with pytest.raises(StorageError):
        load_tasks(path=directory)


# ---------------------------------------------------------------------------
# save_tasks
# ---------------------------------------------------------------------------


def test_save_tasks_creates_missing_parent_directory(tmp_path: Path) -> None:
    """Saving into a directory that does not exist creates it first."""
    target = tmp_path / "nested" / "deeper" / "tasks.json"
    save_tasks(_tasks(1), path=target)
    assert target.is_file()


def test_save_tasks_writes_a_json_array_of_task_dicts(isolated_storage: Path) -> None:
    """The file holds a JSON array with one object per task."""
    save_tasks(_tasks(1, 2), path=isolated_storage)
    payload = json.loads(isolated_storage.read_text(encoding=ENCODING))
    assert isinstance(payload, list)
    assert [record["id"] for record in payload] == [1, 2]
    assert payload[0]["title"] == "Task 1"


def test_save_tasks_writes_tasks_sorted_by_id(isolated_storage: Path) -> None:
    """Tasks passed in out of order are written in ascending id order."""
    save_tasks(_tasks(3, 1, 2), path=isolated_storage)
    payload = json.loads(isolated_storage.read_text(encoding=ENCODING))
    assert [record["id"] for record in payload] == [1, 2, 3]


def test_save_tasks_with_empty_list_writes_empty_array(isolated_storage: Path) -> None:
    """Saving no tasks writes an empty JSON array that loads back as []."""
    save_tasks([], path=isolated_storage)
    assert json.loads(isolated_storage.read_text(encoding=ENCODING)) == []
    assert load_tasks(path=isolated_storage) == []


def test_save_tasks_leaves_no_temp_file_after_success(isolated_storage: Path) -> None:
    """Only the target file remains in the directory after a successful save."""
    save_tasks(_tasks(1), path=isolated_storage)
    assert list(isolated_storage.parent.iterdir()) == [isolated_storage]


def test_save_tasks_replaces_existing_contents(isolated_storage: Path) -> None:
    """A second save fully replaces the first."""
    save_tasks(_tasks(1, 2), path=isolated_storage)
    save_tasks(_tasks(5), path=isolated_storage)
    assert _ids(load_tasks(path=isolated_storage)) == [5]


@pytest.mark.parametrize(
    "error",
    [OSError("disk full"), PermissionError("file is locked by another program")],
)
def test_save_tasks_when_replace_fails_raises_storage_error_and_removes_temp_file(
    isolated_storage: Path, monkeypatch: pytest.MonkeyPatch, error: OSError
) -> None:
    """A failed atomic replace raises StorageError, leaves no target and no temp file."""

    def _failing_replace(source: Any, destination: Any) -> None:
        """Stand-in for os.replace that always fails."""
        raise error

    monkeypatch.setattr(storage, "os", SimpleNamespace(replace=_failing_replace))
    with pytest.raises(StorageError, match="Cannot write tasks file"):
        save_tasks(_tasks(1), path=isolated_storage)
    assert list(isolated_storage.parent.iterdir()) == []


def test_save_tasks_logs_warning_when_temp_cleanup_also_fails(
    isolated_storage: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """If the temp file cannot be removed after a failed replace, a warning is logged and StorageError is still raised."""

    def _failing_replace(source: Any, destination: Any) -> None:
        """Stand-in for os.replace that always fails."""
        raise OSError("disk full")

    def _failing_unlink(self: Path, missing_ok: bool = False) -> None:
        """Stand-in for Path.unlink that always fails."""
        raise OSError("temp file locked")

    monkeypatch.setattr(storage, "os", SimpleNamespace(replace=_failing_replace))
    monkeypatch.setattr(Path, "unlink", _failing_unlink)
    with caplog.at_level(logging.WARNING, logger=storage.logger.name):
        with pytest.raises(StorageError, match="Cannot write tasks file"):
            save_tasks(_tasks(1), path=isolated_storage)
    assert any("Could not remove temporary file" in record.getMessage() for record in caplog.records)


def test_save_tasks_with_duplicate_ids_raises_and_leaves_file_unchanged(isolated_storage: Path) -> None:
    """Duplicate ids are refused before anything is written."""
    save_tasks(_tasks(1), path=isolated_storage)
    before = isolated_storage.read_bytes()
    duplicates = [create_task("A", 1), create_task("B", 1)]
    with pytest.raises(StorageError, match="Duplicate task id"):
        save_tasks(duplicates, path=isolated_storage)
    assert isolated_storage.read_bytes() == before


def test_save_then_load_round_trips_tasks(isolated_storage: Path) -> None:
    """Tasks written to disk load back equal to the originals, including non-ASCII titles."""
    original = [
        create_task("Buy milk", 1, priority="high", notes="2% fat"),
        replace(create_task("Café run", 2, priority="low"), status="done"),
    ]
    save_tasks(original, path=isolated_storage)
    assert load_tasks(path=isolated_storage) == original


# ---------------------------------------------------------------------------
# get_next_id
# ---------------------------------------------------------------------------


def test_get_next_id_with_empty_list_returns_one() -> None:
    """The first task in an empty store gets id 1."""
    assert get_next_id([]) == 1


@pytest.mark.parametrize(
    ("ids", "expected"),
    [((1,), 2), ((1, 2, 3), 4), ((1, 5), 6), ((7, 2), 8), ((3, 1, 2), 4)],
)
def test_get_next_id_returns_max_plus_one(ids: tuple[int, ...], expected: int) -> None:
    """The next id is one more than the largest existing id, even with gaps or unsorted input."""
    assert get_next_id(_tasks(*ids)) == expected


# ---------------------------------------------------------------------------
# find_task / require_task
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("task_id", [1, 2, 3])
def test_find_task_returns_the_matching_task_when_several_exist(task_id: int) -> None:
    """With several tasks present, the one with the requested id is returned."""
    tasks = _tasks(1, 2, 3)
    found = find_task(tasks, task_id)
    assert found is not None
    assert found.id == task_id
    assert found.title == f"Task {task_id}"


def test_find_task_with_missing_id_returns_none() -> None:
    """An unknown id gives None rather than an exception."""
    assert find_task(_tasks(1, 2), 9) is None


def test_find_task_on_empty_list_returns_none() -> None:
    """Searching an empty list gives None."""
    assert find_task([], 1) is None


def test_require_task_returns_the_matching_task() -> None:
    """require_task returns the task when it exists."""
    tasks = _tasks(1, 2)
    assert require_task(tasks, 2) is tasks[1]


def test_require_task_with_missing_id_raises_task_not_found() -> None:
    """require_task raises TaskNotFoundError with the agreed message for an unknown id."""
    with pytest.raises(TaskNotFoundError) as exc_info:
        require_task(_tasks(1), 9)
    assert str(exc_info.value) == "Task #9 not found"


def test_task_not_found_error_is_a_lookup_error() -> None:
    """TaskNotFoundError subclasses LookupError."""
    assert issubclass(TaskNotFoundError, LookupError)


# ---------------------------------------------------------------------------
# list_tasks
# ---------------------------------------------------------------------------


def test_list_tasks_without_filter_returns_all_tasks_sorted(isolated_storage: Path) -> None:
    """With no filter, every stored task is returned in id order."""
    save_tasks(_tasks(2, 1), path=isolated_storage)
    assert _ids(list_tasks(path=isolated_storage)) == [1, 2]


def test_list_tasks_on_missing_file_returns_empty_list(isolated_storage: Path) -> None:
    """Listing before anything is stored gives an empty list."""
    assert list_tasks(path=isolated_storage) == []


@pytest.mark.parametrize(("status", "expected_ids"), [("pending", [1, 3]), ("done", [2])])
def test_list_tasks_with_status_returns_only_matching_tasks(
    isolated_storage: Path, status: str, expected_ids: list[int]
) -> None:
    """A status filter keeps only tasks with that status."""
    tasks = _tasks(1, 2, 3)
    tasks[1] = replace(tasks[1], status="done")
    save_tasks(tasks, path=isolated_storage)
    assert _ids(list_tasks(status=status, path=isolated_storage)) == expected_ids


def test_list_tasks_with_status_and_no_matches_returns_empty_list(isolated_storage: Path) -> None:
    """A valid filter that matches nothing gives an empty list."""
    save_tasks(_tasks(1), path=isolated_storage)
    assert list_tasks(status="done", path=isolated_storage) == []


@pytest.mark.parametrize("status", ["archived", "Pending", ""])
def test_list_tasks_with_invalid_status_raises_validation_error(isolated_storage: Path, status: str) -> None:
    """A status filter outside the valid set is rejected before any file is read."""
    with pytest.raises(ValidationError):
        list_tasks(status=status, path=isolated_storage)


# ---------------------------------------------------------------------------
# add_task
# ---------------------------------------------------------------------------


def test_add_task_first_task_gets_id_one(isolated_storage: Path) -> None:
    """The first task added to an empty store gets id 1."""
    assert add_task("Buy milk", path=isolated_storage).id == 1


def test_add_task_second_task_gets_id_two(isolated_storage: Path) -> None:
    """Each new task takes the next free id."""
    add_task("First", path=isolated_storage)
    assert add_task("Second", path=isolated_storage).id == 2


def test_add_task_persists_the_task(isolated_storage: Path) -> None:
    """The task returned by add_task is the one written to the file."""
    created = add_task("Buy milk", priority="high", notes="2% fat", path=isolated_storage)
    assert load_tasks(path=isolated_storage) == [created]


def test_add_task_returns_pending_task_with_defaults(isolated_storage: Path) -> None:
    """Without options, a new task is pending, normal priority and has no notes."""
    task = add_task("Buy milk", path=isolated_storage)
    assert (task.status, task.priority, task.notes) == ("pending", "normal", "")


def test_add_task_after_deleting_highest_id_reuses_that_id(isolated_storage: Path) -> None:
    """Ids come from max + 1, so deleting the highest id frees it for the next task."""
    add_task("First", path=isolated_storage)
    add_task("Second", path=isolated_storage)
    delete_task(2, path=isolated_storage)
    assert add_task("Third", path=isolated_storage).id == 2


@pytest.mark.parametrize("title", ["", "   ", "x" * 201])
def test_add_task_with_invalid_title_raises_and_leaves_file_unchanged(isolated_storage: Path, title: str) -> None:
    """An invalid title raises ValidationError and the existing file is untouched."""
    add_task("Existing", path=isolated_storage)
    before = isolated_storage.read_bytes()
    with pytest.raises(ValidationError):
        add_task(title, path=isolated_storage)
    assert isolated_storage.read_bytes() == before


def test_add_task_with_invalid_priority_creates_no_file(isolated_storage: Path) -> None:
    """Validation runs before the first write, so a rejected add creates no file."""
    with pytest.raises(ValidationError):
        add_task("Buy milk", priority="urgent", path=isolated_storage)
    assert not isolated_storage.exists()


# ---------------------------------------------------------------------------
# get_task
# ---------------------------------------------------------------------------


def test_get_task_returns_the_matching_task(isolated_storage: Path) -> None:
    """get_task returns the stored task with the requested id."""
    add_task("First", path=isolated_storage)
    add_task("Second", path=isolated_storage)
    assert get_task(2, path=isolated_storage).title == "Second"


def test_get_task_with_unknown_id_raises_task_not_found(isolated_storage: Path) -> None:
    """get_task raises TaskNotFoundError for an id that is not stored."""
    add_task("First", path=isolated_storage)
    with pytest.raises(TaskNotFoundError, match="Task #9 not found"):
        get_task(9, path=isolated_storage)


# ---------------------------------------------------------------------------
# update_task
# ---------------------------------------------------------------------------


def test_update_task_persists_the_change(isolated_storage: Path) -> None:
    """An update is visible when the file is read again."""
    add_task("Buy milk", path=isolated_storage)
    update_task(1, title="Buy oat milk", path=isolated_storage)
    assert get_task(1, path=isolated_storage).title == "Buy oat milk"


def test_update_task_returns_the_updated_task(isolated_storage: Path) -> None:
    """update_task returns the task with the new value applied."""
    add_task("Buy milk", path=isolated_storage)
    updated = update_task(1, status="done", path=isolated_storage)
    assert updated.status == "done"


@pytest.mark.parametrize(
    ("field", "value"),
    [("title", "Renamed"), ("priority", "high"), ("status", "done"), ("notes", "Remember")],
)
def test_update_task_persists_each_updatable_field(isolated_storage: Path, field: str, value: str) -> None:
    """Each updatable field is saved to disk."""
    add_task("Buy milk", path=isolated_storage)
    update_task(1, path=isolated_storage, **{field: value})
    assert getattr(get_task(1, path=isolated_storage), field) == value


def test_update_task_leaves_other_tasks_unchanged(isolated_storage: Path) -> None:
    """Updating one task does not alter its neighbours."""
    add_task("First", path=isolated_storage)
    add_task("Second", path=isolated_storage)
    update_task(1, title="Changed", path=isolated_storage)
    assert get_task(2, path=isolated_storage).title == "Second"


def test_update_task_with_unknown_id_raises_and_leaves_file_unchanged(isolated_storage: Path) -> None:
    """An unknown id raises TaskNotFoundError and does not rewrite the file."""
    add_task("First", path=isolated_storage)
    before = isolated_storage.read_bytes()
    with pytest.raises(TaskNotFoundError):
        update_task(9, title="Nope", path=isolated_storage)
    assert isolated_storage.read_bytes() == before


def test_update_task_on_missing_file_raises_task_not_found(isolated_storage: Path) -> None:
    """Updating when nothing is stored raises TaskNotFoundError and creates no file."""
    with pytest.raises(TaskNotFoundError):
        update_task(1, title="Nope", path=isolated_storage)
    assert not isolated_storage.exists()


@pytest.mark.parametrize(
    ("field", "value"),
    [("priority", "urgent"), ("status", "archived"), ("title", ""), ("notes", "x" * 501)],
)
def test_update_task_with_invalid_field_raises_and_leaves_file_unchanged(
    isolated_storage: Path, field: str, value: str
) -> None:
    """An invalid field raises ValidationError and the file is not rewritten."""
    add_task("Buy milk", path=isolated_storage)
    before = isolated_storage.read_bytes()
    with pytest.raises(ValidationError):
        update_task(1, path=isolated_storage, **{field: value})
    assert isolated_storage.read_bytes() == before


# ---------------------------------------------------------------------------
# delete_task
# ---------------------------------------------------------------------------


def test_delete_task_removes_the_task_and_returns_it(isolated_storage: Path) -> None:
    """The deleted task is returned and no longer appears in the file."""
    add_task("First", path=isolated_storage)
    add_task("Second", path=isolated_storage)
    removed = delete_task(1, path=isolated_storage)
    assert removed.title == "First"
    assert _ids(load_tasks(path=isolated_storage)) == [2]


def test_delete_task_with_unknown_id_raises_and_leaves_file_unchanged(isolated_storage: Path) -> None:
    """An unknown id raises TaskNotFoundError and the file is not rewritten."""
    add_task("First", path=isolated_storage)
    before = isolated_storage.read_bytes()
    with pytest.raises(TaskNotFoundError, match="Task #9 not found"):
        delete_task(9, path=isolated_storage)
    assert isolated_storage.read_bytes() == before


def test_delete_task_on_missing_file_raises_task_not_found(isolated_storage: Path) -> None:
    """Deleting when nothing is stored raises TaskNotFoundError."""
    with pytest.raises(TaskNotFoundError):
        delete_task(1, path=isolated_storage)


# ---------------------------------------------------------------------------
# Default path resolution
# ---------------------------------------------------------------------------


def test_storage_functions_use_tasks_file_when_no_path_is_given(isolated_storage: Path) -> None:
    """Without an explicit path, storage reads and writes the (sandboxed) TASKS_FILE."""
    add_task("Default path task")
    assert isolated_storage.is_file()
    assert [task.title for task in load_tasks()] == ["Default path task"]
