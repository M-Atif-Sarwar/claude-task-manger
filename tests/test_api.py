"""Tests for src/api.py: routes, the JSON envelope, error mapping and status codes.

Uses the Flask test client from conftest.py. All storage is sandboxed by the
autouse ``isolated_storage`` fixture.
"""

import logging
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from flask.testing import FlaskClient
from werkzeug.test import TestResponse

from src import storage
from src.models import Task
from src.storage import StorageError, add_task, update_task

ENVELOPE_KEYS = {"data", "error"}
TASK_KEYS = {"id", "title", "priority", "status", "created_at", "notes"}
PRIORITY_MESSAGE = "Priority must be one of: high, low, normal"
STATUS_MESSAGE = "Status must be one of: done, pending"
SECRET_DETAIL = "secret internal detail C:/private/tasks.json"
STORAGE_UNAVAILABLE = "Storage unavailable"


def parse_envelope(response: TestResponse) -> dict[str, Any]:
    """Return the JSON body after checking it is an object with exactly the envelope keys."""
    body = response.get_json()
    assert isinstance(body, dict), f"expected a JSON object, got: {response.get_data(as_text=True)!r}"
    assert set(body) == ENVELOPE_KEYS
    return body


def _raise_storage_error(*, path: Path | None = None) -> list[Task]:
    """Stand-in for storage.load_tasks that always fails with internal detail."""
    raise StorageError(SECRET_DETAIL)


# ---------------------------------------------------------------------------
# Envelope
# ---------------------------------------------------------------------------


def test_success_responses_have_envelope_with_null_error(client: FlaskClient) -> None:
    """Successful responses carry data and a null error."""
    add_task("Buy milk")
    body = parse_envelope(client.get("/tasks"))
    assert body["error"] is None
    assert body["data"] is not None


@pytest.mark.parametrize(
    ("method", "url", "kwargs"),
    [
        ("get", "/tasks/99", {}),
        ("get", "/tasks/abc", {}),
        ("post", "/tasks", {"json": {}}),
        ("patch", "/tasks/99", {"json": {"title": "x"}}),
        ("delete", "/tasks/99", {}),
        ("get", "/nope", {}),
        ("put", "/tasks", {}),
    ],
)
def test_error_responses_have_envelope_with_null_data(
    client: FlaskClient, method: str, url: str, kwargs: dict[str, Any]
) -> None:
    """Error responses carry a null data and a non-empty error message."""
    response = getattr(client, method)(url, **kwargs)
    assert response.status_code >= 400
    body = parse_envelope(response)
    assert body["data"] is None
    assert isinstance(body["error"], str)
    assert body["error"]


# ---------------------------------------------------------------------------
# GET /tasks
# ---------------------------------------------------------------------------


def test_list_tasks_when_empty_returns_empty_list(client: FlaskClient) -> None:
    """With no tasks stored, GET /tasks returns 200 and an empty data list."""
    response = client.get("/tasks")
    assert response.status_code == 200
    assert parse_envelope(response) == {"data": [], "error": None}


def test_list_tasks_returns_all_tasks_sorted_by_id(client: FlaskClient) -> None:
    """Every stored task is returned, in id order, with the full set of fields."""
    add_task("First")
    add_task("Second")
    body = parse_envelope(client.get("/tasks"))
    assert [task["id"] for task in body["data"]] == [1, 2]
    assert set(body["data"][0]) == TASK_KEYS


@pytest.mark.parametrize(("status", "expected_ids"), [("pending", [1, 3]), ("done", [2])])
def test_list_tasks_with_status_filter_returns_matching_tasks(
    client: FlaskClient, status: str, expected_ids: list[int]
) -> None:
    """The status query parameter keeps only tasks with that status."""
    add_task("One")
    add_task("Two")
    add_task("Three")
    update_task(2, status="done")
    body = parse_envelope(client.get("/tasks", query_string={"status": status}))
    assert [task["id"] for task in body["data"]] == expected_ids


@pytest.mark.parametrize("status", ["bogus", "Done", ""])
def test_list_tasks_with_invalid_status_returns_400(client: FlaskClient, status: str) -> None:
    """A status outside pending and done is a 400 with a clear message."""
    response = client.get("/tasks", query_string={"status": status})
    assert response.status_code == 400
    body = parse_envelope(response)
    assert body == {"data": None, "error": STATUS_MESSAGE}


# ---------------------------------------------------------------------------
# GET /tasks/<id>
# ---------------------------------------------------------------------------


def test_get_task_when_found_returns_200_with_task(client: FlaskClient) -> None:
    """An existing id returns 200 with that task's fields."""
    add_task("Buy milk", priority="high")
    response = client.get("/tasks/1")
    assert response.status_code == 200
    task = parse_envelope(response)["data"]
    assert (task["id"], task["title"], task["priority"], task["status"], task["notes"]) == (
        1,
        "Buy milk",
        "high",
        "pending",
        "",
    )


def test_get_task_when_missing_returns_404_with_message(client: FlaskClient) -> None:
    """An unknown id returns 404 with the agreed not-found message."""
    response = client.get("/tasks/99")
    assert response.status_code == 404
    assert parse_envelope(response) == {"data": None, "error": "Task #99 not found"}


@pytest.mark.parametrize("url", ["/tasks/abc", "/tasks/1.5", "/tasks/-1"])
def test_get_task_with_non_integer_id_returns_404_envelope(client: FlaskClient, url: str) -> None:
    """A path id that is not a non-negative integer is a 404 in the JSON envelope."""
    response = client.get(url)
    assert response.status_code == 404
    assert parse_envelope(response)["data"] is None


# ---------------------------------------------------------------------------
# POST /tasks
# ---------------------------------------------------------------------------


def test_create_task_with_valid_body_returns_201_and_task(client: FlaskClient) -> None:
    """A valid body creates the task, returns 201 and stores it."""
    response = client.post("/tasks", json={"title": "Buy milk", "priority": "high", "notes": "2% fat"})
    assert response.status_code == 201
    task = parse_envelope(response)["data"]
    assert task["id"] == 1
    assert task["title"] == "Buy milk"
    assert task["priority"] == "high"
    assert task["status"] == "pending"
    assert task["notes"] == "2% fat"
    assert [stored.title for stored in storage.load_tasks()] == ["Buy milk"]


def test_create_task_applies_defaults_when_priority_and_notes_omitted(client: FlaskClient) -> None:
    """Omitted priority defaults to normal and omitted notes default to an empty string."""
    task = parse_envelope(client.post("/tasks", json={"title": "Buy milk"}))["data"]
    assert task["priority"] == "normal"
    assert task["notes"] == ""


def test_create_task_strips_surrounding_whitespace_from_title(client: FlaskClient) -> None:
    """The stored title has its surrounding whitespace removed."""
    task = parse_envelope(client.post("/tasks", json={"title": "   Padded  "}))["data"]
    assert task["title"] == "Padded"


def test_create_task_with_missing_title_returns_400(client: FlaskClient, isolated_storage: Path) -> None:
    """A body without a title is rejected with 400 and nothing is stored."""
    response = client.post("/tasks", json={"priority": "high"})
    assert response.status_code == 400
    assert parse_envelope(response) == {"data": None, "error": "title is required"}
    assert not isolated_storage.exists()


def test_create_task_with_null_title_returns_400(client: FlaskClient) -> None:
    """A null title is treated the same as a missing title."""
    response = client.post("/tasks", json={"title": None})
    assert response.status_code == 400
    assert parse_envelope(response)["error"] == "title is required"


@pytest.mark.parametrize(
    ("body", "expected_error"),
    [
        ({"title": ""}, "Title cannot be empty"),
        ({"title": "   "}, "Title cannot be empty"),
        ({"title": "x" * 201}, "Title must be 200 characters or fewer"),
        ({"title": 42}, "Title must be a string"),
        ({"title": "ok", "priority": "urgent"}, PRIORITY_MESSAGE),
        ({"title": "ok", "priority": "HIGH"}, PRIORITY_MESSAGE),
        ({"title": "ok", "priority": None}, PRIORITY_MESSAGE),
        ({"title": "ok", "notes": "x" * 501}, "Notes must be 500 characters or fewer"),
        ({"title": "ok", "notes": 7}, "Notes must be a string"),
    ],
)
def test_create_task_with_invalid_body_returns_400_and_stores_nothing(
    client: FlaskClient, isolated_storage: Path, body: dict[str, Any], expected_error: str
) -> None:
    """Each invalid field returns 400 with its message, and no task is written."""
    response = client.post("/tasks", json=body)
    assert response.status_code == 400
    assert parse_envelope(response) == {"data": None, "error": expected_error}
    assert storage.load_tasks() == []


@pytest.mark.parametrize(
    "request_kwargs",
    [
        {"data": "not json", "content_type": "application/json"},
        {"json": [{"title": "x"}]},
        {},
    ],
    ids=["malformed-json", "json-array", "no-body"],
)
def test_create_task_with_non_object_body_returns_400(
    client: FlaskClient, request_kwargs: dict[str, Any]
) -> None:
    """A body that is missing, malformed or not a JSON object returns 400."""
    response = client.post("/tasks", **request_kwargs)
    assert response.status_code == 400
    assert parse_envelope(response)["error"] == "Request body must be a JSON object"


# ---------------------------------------------------------------------------
# PATCH /tasks/<id>
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "body",
    [{"title": "New title"}, {"priority": "high"}, {"status": "done"}, {"notes": "Remember"}],
)
def test_update_task_accepts_each_patchable_field(client: FlaskClient, isolated_storage: Path, body: dict[str, Any]) -> None:
    """Each allowed field can be updated, and the change is persisted."""
    add_task("Buy milk")
    response = client.patch("/tasks/1", json=body)
    assert response.status_code == 200
    field, value = next(iter(body.items()))
    assert parse_envelope(response)["data"][field] == value
    assert getattr(storage.get_task(1), field) == value


def test_update_task_with_several_fields_returns_200_and_persists(client: FlaskClient) -> None:
    """Several fields can be updated in one request."""
    add_task("Buy milk")
    response = client.patch("/tasks/1", json={"title": "Buy oat milk", "priority": "low"})
    assert response.status_code == 200
    task = parse_envelope(response)["data"]
    assert (task["title"], task["priority"]) == ("Buy oat milk", "low")
    stored = storage.get_task(1)
    assert (stored.title, stored.priority) == ("Buy oat milk", "low")


@pytest.mark.parametrize("key", ["id", "created_at", "bogus"])
def test_update_task_with_unknown_field_returns_400(client: FlaskClient, key: str) -> None:
    """Fields outside the patchable set are rejected and the task is left alone."""
    add_task("Buy milk")
    before = storage.get_task(1)
    response = client.patch("/tasks/1", json={key: "x"})
    assert response.status_code == 400
    assert parse_envelope(response)["error"] == f"Unknown field: {key}"
    assert storage.get_task(1) == before


def test_update_task_with_empty_body_returns_400(client: FlaskClient) -> None:
    """An empty object has nothing to update, so it is a 400."""
    add_task("Buy milk")
    response = client.patch("/tasks/1", json={})
    assert response.status_code == 400
    assert parse_envelope(response)["error"] == "No updatable fields provided"


@pytest.mark.parametrize(
    ("body", "expected_error"),
    [
        ({"priority": "urgent"}, PRIORITY_MESSAGE),
        ({"status": "archived"}, STATUS_MESSAGE),
        ({"title": ""}, "Title cannot be empty"),
        ({"title": 5}, "Title must be a string"),
        ({"notes": "x" * 501}, "Notes must be 500 characters or fewer"),
        ({"title": None}, "title cannot be null"),
    ],
)
def test_update_task_with_invalid_value_returns_400_and_leaves_task_unchanged(
    client: FlaskClient, body: dict[str, Any], expected_error: str
) -> None:
    """Invalid values return 400 with their message, and the stored task does not change."""
    add_task("Original", priority="low")
    before = storage.get_task(1)
    response = client.patch("/tasks/1", json=body)
    assert response.status_code == 400
    assert parse_envelope(response) == {"data": None, "error": expected_error}
    assert storage.get_task(1) == before


def test_update_task_with_non_object_body_returns_400(client: FlaskClient) -> None:
    """A PATCH body that is a JSON array is rejected."""
    add_task("Buy milk")
    response = client.patch("/tasks/1", json=["title"])
    assert response.status_code == 400
    assert parse_envelope(response)["error"] == "Request body must be a JSON object"


def test_update_task_when_missing_returns_404(client: FlaskClient) -> None:
    """Patching an unknown id returns 404 with the not-found message."""
    response = client.patch("/tasks/42", json={"title": "x"})
    assert response.status_code == 404
    assert parse_envelope(response) == {"data": None, "error": "Task #42 not found"}


# ---------------------------------------------------------------------------
# DELETE /tasks/<id>
# ---------------------------------------------------------------------------


def test_delete_task_returns_200_and_removes_task(client: FlaskClient) -> None:
    """Deleting an existing task returns 200 with id and deleted flag, then the task is gone."""
    add_task("Buy milk")
    response = client.delete("/tasks/1")
    assert response.status_code == 200
    assert parse_envelope(response) == {"data": {"id": 1, "deleted": True}, "error": None}
    assert storage.load_tasks() == []
    assert client.get("/tasks/1").status_code == 404


def test_delete_task_when_missing_returns_404(client: FlaskClient) -> None:
    """Deleting an unknown id returns 404 with the not-found message."""
    add_task("Keep me")
    response = client.delete("/tasks/7")
    assert response.status_code == 404
    assert parse_envelope(response) == {"data": None, "error": "Task #7 not found"}
    assert [task.title for task in storage.load_tasks()] == ["Keep me"]


# ---------------------------------------------------------------------------
# Unknown routes and wrong methods
# ---------------------------------------------------------------------------


def test_unknown_route_returns_404_json_envelope(client: FlaskClient) -> None:
    """An unknown path returns 404 as JSON, not Flask's default HTML page."""
    response = client.get("/nope")
    assert response.status_code == 404
    assert response.mimetype == "application/json"
    assert parse_envelope(response)["data"] is None


@pytest.mark.parametrize(("method", "url"), [("put", "/tasks"), ("delete", "/tasks"), ("post", "/tasks/1")])
def test_wrong_method_returns_405_json_envelope(client: FlaskClient, method: str, url: str) -> None:
    """A method the route does not allow returns 405 in the JSON envelope."""
    response = getattr(client, method)(url)
    assert response.status_code == 405
    assert response.mimetype == "application/json"
    assert parse_envelope(response)["data"] is None


# ---------------------------------------------------------------------------
# Storage failures
# ---------------------------------------------------------------------------


def test_storage_error_returns_500_with_generic_message_only(
    client: FlaskClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A storage failure returns 500 with a fixed message and no internal detail."""
    monkeypatch.setattr(storage, "load_tasks", _raise_storage_error)
    response = client.get("/tasks")
    assert response.status_code == 500
    assert parse_envelope(response) == {"data": None, "error": STORAGE_UNAVAILABLE}
    assert "secret" not in response.get_data(as_text=True)


@pytest.mark.parametrize(
    ("method", "url", "kwargs"),
    [
        ("get", "/tasks", {}),
        ("post", "/tasks", {"json": {"title": "x"}}),
        ("get", "/tasks/1", {}),
        ("patch", "/tasks/1", {"json": {"title": "x"}}),
        ("delete", "/tasks/1", {}),
    ],
)
def test_storage_error_maps_to_500_on_every_task_route(
    client: FlaskClient, monkeypatch: pytest.MonkeyPatch, method: str, url: str, kwargs: dict[str, Any]
) -> None:
    """Every task route maps a StorageError to 500 with the generic message."""
    monkeypatch.setattr(storage, "load_tasks", _raise_storage_error)
    response = getattr(client, method)(url, **kwargs)
    assert response.status_code == 500
    assert parse_envelope(response)["error"] == STORAGE_UNAVAILABLE


def test_corrupt_tasks_file_returns_500(client: FlaskClient, write_raw_tasks: Callable[[str], None]) -> None:
    """A real corrupt file, with no mocking, produces the 500 storage response."""
    write_raw_tasks("{not json")
    response = client.get("/tasks")
    assert response.status_code == 500
    assert parse_envelope(response)["error"] == STORAGE_UNAVAILABLE


def test_storage_error_is_logged_with_its_traceback(
    client: FlaskClient, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """The real exception is logged server-side even though the client never sees it."""
    monkeypatch.setattr(storage, "load_tasks", _raise_storage_error)
    with caplog.at_level(logging.ERROR):
        client.get("/tasks")
    assert any(
        record.exc_info is not None and str(record.exc_info[1]) == SECRET_DETAIL for record in caplog.records
    )
