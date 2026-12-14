"""Shared fixtures for the QuickTask test suite.

Every test is sandboxed: the autouse ``isolated_storage`` fixture points
``src.storage.TASKS_FILE`` at a file inside pytest's ``tmp_path``, so no test
can read or write the project's real ``data/tasks.json``.
"""

from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest
from flask.testing import FlaskClient

from src import storage
from src.api import app
from src.models import Task, create_task

TEST_TASKS_FILENAME = "tasks.json"


@pytest.fixture(autouse=True)
def isolated_storage(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Redirect storage.TASKS_FILE to a temp file for this test and return that path."""
    tasks_file = tmp_path / TEST_TASKS_FILENAME
    monkeypatch.setattr(storage, "TASKS_FILE", tasks_file)
    return tasks_file


@pytest.fixture
def write_raw_tasks(isolated_storage: Path) -> Callable[[str], None]:
    """Return a helper that overwrites the sandboxed tasks file with raw text."""

    def _write(text: str) -> None:
        """Write text to the sandboxed tasks file as UTF-8."""
        isolated_storage.write_text(text, encoding=storage.ENCODING)

    return _write


@pytest.fixture
def client() -> Iterator[FlaskClient]:
    """Flask test client with TESTING enabled. Storage is already sandboxed."""
    app.config["TESTING"] = True
    with app.test_client() as test_client:
        yield test_client


@pytest.fixture
def sample_task() -> Task:
    """A valid pending task with id 1 and default priority."""
    return create_task("Sample task", 1)


@pytest.fixture
def valid_record() -> dict[str, Any]:
    """A valid raw task record, as it would appear in tasks.json."""
    return {
        "id": 1,
        "title": "Buy milk",
        "priority": "normal",
        "status": "pending",
        "created_at": "2026-01-01T09:00:00+00:00",
        "notes": "",
    }
