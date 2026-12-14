# Implementation Plan — QuickTask

Source of truth: `e:\Projects\Task-manager\.claude\CLAUDE.md`. Where an agent definition file in `.claude\agents\` contains an example that conflicts with this plan, this plan wins (see "Resolved Decisions" under Risks and Watch Points).

All commands run from the project root `e:\Projects\Task-manager`. Python 3.10+, Flask 3.x and pytest are the only dependencies (already listed in `requirements.txt`).

---

## Phase 1: Core Logic (code-writer agent)

### Files to create:
- `src/__init__.py` — package marker. Single comment line: `# QuickTask package`.
- `src/models.py` — the `Task` dataclass, validation constants, validators, and pure functions for creating, updating and (de)serialising tasks. No file I/O. Stdlib imports only (`dataclasses`, `datetime`, `typing`).
  - Constants at top of file:
    - `VALID_PRIORITIES = frozenset({"low", "normal", "high"})`
    - `VALID_STATUSES = frozenset({"pending", "done"})`
    - `DEFAULT_PRIORITY = "normal"`
    - `DEFAULT_STATUS = "pending"`
    - `MAX_TITLE_LENGTH = 200`
    - `MAX_NOTES_LENGTH = 500`
    - `REQUIRED_TASK_KEYS = frozenset({"id", "title", "priority", "status", "created_at"})`
  - `ValidationError(ValueError)` — all field and record validation failures raise this. Subclassing `ValueError` keeps any `except ValueError` working.
  - `Task` dataclass with exactly the fields in CLAUDE.md: `id: int`, `title: str`, `priority: str`, `status: str`, `created_at: str`, `notes: str = ""`.
  - Validators. Each returns the cleaned value or raises `ValidationError`. Each must reject non-`str` input (the API can receive JSON numbers, lists, etc.):
    - `validate_title`: strip surrounding whitespace, reject if empty after stripping, reject if longer than 200 characters after stripping. Returns the stripped title.
    - `validate_priority`: value must be exactly one of `VALID_PRIORITIES` (case-sensitive, so `"HIGH"` is rejected).
    - `validate_status`: value must be exactly one of `VALID_STATUSES`.
    - `validate_notes`: must be `str`, at most 500 characters. Empty string is valid.
    - Task id validation (inside `create_task` and `task_from_dict`): must be `int`, not `bool`, and `>= 1`.
  - `utc_now_iso()` returns `datetime.now(timezone.utc).isoformat(timespec="seconds")`.
  - `create_task` builds a new Task with status `DEFAULT_STATUS` and `created_at` from `utc_now_iso()`. It does NOT pick the id itself (the caller supplies it, see Phase 1 storage).
  - `apply_updates` validates every non-`None` argument first, and only then mutates the task. A failed update must leave the task unchanged.
  - `task_to_dict` / `task_from_dict` round-trip losslessly. `task_from_dict` raises `ValidationError` for missing keys, wrong types, or invalid values.

- `src/storage.py` — JSON persistence plus the load-modify-save operations that the CLI and API call. Stdlib imports only (`json`, `os`, `pathlib`, plus `models`).
  - Constants at top of file:
    - `PROJECT_ROOT = Path(__file__).resolve().parent.parent`
    - `DATA_DIR = PROJECT_ROOT / "data"`
    - `TASKS_FILE = DATA_DIR / "tasks.json"`
    - `ENCODING = "utf-8"`
    - `JSON_INDENT = 2`
    - `TEMP_SUFFIX = ".tmp"`
  - The data path is anchored to the project root, not the current working directory, so `python -m src.cli` behaves the same from any folder inside the project.
  - File format: a top-level JSON array of task objects, sorted by ascending id.
  - Path rule (important for testability): every public function takes a keyword-only `path: Path | None = None` argument and resolves it INSIDE the function body as `path if path is not None else TASKS_FILE`. Do NOT use `TASKS_FILE` as a default argument value, because then tests cannot redirect it with `monkeypatch`.
  - Exceptions:
    - `StorageError(Exception)` — file missing-permission, OS errors, corrupt JSON, invalid records.
    - `TaskNotFoundError(LookupError)` — raised by `require_task`, `get_task`, `update_task`, `delete_task`. Message format: `Task #<id> not found`.
  - Behaviour:
    - `load_tasks`: missing file returns `[]`. Zero-byte or whitespace-only file returns `[]`. Invalid JSON, a top-level value that is not a list, or a record that fails `task_from_dict` raises `StorageError` (the message names the index of the bad record). `OSError` is wrapped in `StorageError`.
    - `save_tasks`: creates the parent directory if needed, writes to `<target>.tmp` first, then `os.replace` onto the target (atomic write). On failure, removes the temp file if it exists and raises `StorageError`. Always writes with `ENCODING`.
    - `list_tasks`: optional status filter validated with `validate_status` before use.

### Key function signatures:
```python
# src/models.py
from dataclasses import dataclass
from typing import Any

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

def utc_now_iso() -> str: ...
    # Current UTC time as ISO 8601 string, seconds precision.

def validate_title(title: str) -> str: ...
    # Strip whitespace, enforce 1-200 chars, return cleaned title.

def validate_priority(priority: str) -> str: ...
    # Enforce membership in VALID_PRIORITIES, return value.

def validate_status(status: str) -> str: ...
    # Enforce membership in VALID_STATUSES, return value.

def validate_notes(notes: str) -> str: ...
    # Enforce str and at most 500 chars, return value.

def create_task(title: str, task_id: int, priority: str = DEFAULT_PRIORITY, notes: str = "") -> Task: ...
    # Build a new validated Task: status "pending", created_at = utc_now_iso().

def apply_updates(task: Task, *, title: str | None = None, priority: str | None = None, status: str | None = None, notes: str | None = None) -> Task: ...
    # Validate all provided fields first, then mutate and return the task. All-or-nothing.

def task_to_dict(task: Task) -> dict[str, Any]: ...
    # Serialise a Task to a JSON-compatible dict keyed by field name.

def task_from_dict(data: dict[str, Any]) -> Task: ...
    # Rebuild and validate a Task. Raises ValidationError on missing keys, wrong types, invalid values.
```
```python
# src/storage.py
from pathlib import Path

class StorageError(Exception):
    """Raised when the tasks file cannot be read, parsed, or written."""

class TaskNotFoundError(LookupError):
    """Raised when no task with the requested id exists."""

def get_next_id(tasks: list[Task]) -> int: ...
    # Return max existing id + 1, or 1 when the list is empty.

def find_task(tasks: list[Task], task_id: int) -> Task | None: ...
    # Return the matching task or None.

def require_task(tasks: list[Task], task_id: int) -> Task: ...
    # Return the matching task or raise TaskNotFoundError.

def load_tasks(*, path: Path | None = None) -> list[Task]: ...
    # Read and validate all tasks. Missing or empty file returns [].

def save_tasks(tasks: list[Task], *, path: Path | None = None) -> None: ...
    # Atomically write the full task list as a JSON array, creating the directory if needed.

def list_tasks(*, status: str | None = None, path: Path | None = None) -> list[Task]: ...
    # Load tasks, optionally filter by status (validated), return sorted by id.

def get_task(task_id: int, *, path: Path | None = None) -> Task: ...
    # Load and return one task. Raises TaskNotFoundError.

def add_task(title: str, *, priority: str = DEFAULT_PRIORITY, notes: str = "", path: Path | None = None) -> Task: ...
    # Load, assign id via get_next_id, create_task, append, save. Returns the new task.

def update_task(task_id: int, *, path: Path | None = None, title: str | None = None, priority: str | None = None, status: str | None = None, notes: str | None = None) -> Task: ...
    # Load, require_task, apply_updates, save. Returns the updated task.

def delete_task(task_id: int, *, path: Path | None = None) -> Task: ...
    # Load, require_task, remove, save. Returns the removed task.
```

---

## Phase 2: Service Layer (service-writer agent)

### Files to create:
- `src/cli.py` — argparse CLI. Thin wrapper: parses arguments, calls the storage functions, formats output. No business logic and no direct JSON access.
  - Constants at top of file:
    - `PROG_NAME = "quicktask"`
    - `PRIORITY_CHOICES = sorted(VALID_PRIORITIES)`, `STATUS_CHOICES = sorted(VALID_STATUSES)`
    - `EXIT_OK = 0`, `EXIT_ERROR = 1`
    - `ERROR_PREFIX = "Error: "`
    - `SUCCESS_MARK = "OK"` (plain ASCII, see Watch Points)
    - `EMPTY_LIST_MESSAGE = "No tasks found."`
    - `TABLE_HEADERS = ("ID", "Title", "Priority", "Status")`
    - `TITLE_DISPLAY_WIDTH = 50` (table only; `show` prints the full title)
  - `main` catches `ValidationError`, `TaskNotFoundError` and `StorageError` in one place, prints `Error: <message>` to stderr, and returns `EXIT_ERROR`. No handler needs its own try/except.
  - argparse usage errors (missing args, bad `--priority` choice, non-integer id) are handled by argparse, which exits with code 2. `main` does not need to catch these.
  - Runnable as `python -m src.cli <command>`. The module ends with `if __name__ == "__main__": sys.exit(main())`.
  - Commands:
    - `add TITLE [--priority {low,normal,high}] [--notes TEXT]` — `--priority` defaults to `normal`, `--notes` defaults to empty. Success: `OK Task #3 created: Buy milk [high]`
    - `list [--status {pending,done}]` — table with columns ID | Title | Priority | Status. Empty result prints `No tasks found.` (exit 0).
    - `complete ID` — sets status to `done`. Completing an already-done task succeeds with the same message (idempotent). Success: `OK Task #3 marked done: Buy milk`
    - `delete ID` — success: `OK Task #3 deleted`
    - `show ID` — prints labelled lines: `ID`, `Title`, `Priority`, `Status`, `Created`, `Notes` (`Notes` shows `-` when empty).
  - All user-facing messages are plain ASCII.

- `src/api.py` — Flask REST API. Thin layer over the storage functions. Error mapping is done centrally with Flask error handlers, so route functions stay short.
  - Constants at top of file:
    - `HTTP_OK = 200`, `HTTP_CREATED = 201`, `HTTP_BAD_REQUEST = 400`, `HTTP_NOT_FOUND = 404`, `HTTP_METHOD_NOT_ALLOWED = 405`, `HTTP_INTERNAL_ERROR = 500`
    - `STATUS_QUERY_PARAM = "status"`
    - `PATCH_FIELDS = frozenset({"title", "priority", "status", "notes"})`
    - `STORAGE_UNAVAILABLE_MESSAGE = "Storage unavailable"`
  - `app = Flask(__name__)` at module level.
  - Every response uses the envelope `{"data": ..., "error": null}` on success and `{"data": null, "error": "<message>"}` on failure. This includes unknown routes and wrong methods (405), which Flask would otherwise answer with HTML.
  - Error mapping:
    - `ValidationError` → 400 with the validation message
    - `TaskNotFoundError` → 404 with `Task #<id> not found`
    - `StorageError` → 500 with `Storage unavailable`. The real exception is written to `app.logger`, never returned to the client.
    - `HTTPException` (unknown route, wrong method, bad converter) → its own status code with the envelope
  - Request body handling: `request.get_json(silent=True)` is used so malformed JSON gives a clean 400. A body that is not a JSON object is a 400.
  - Routes (all five endpoints from CLAUDE.md):
    - `GET /tasks` — optional `?status=pending|done`. Invalid status → 400. Returns list of task dicts.
    - `POST /tasks` — body `{"title": str (required), "priority": str (optional, default normal), "notes": str (optional, default "")}`. Missing title → 400 `title is required`. Returns 201 with the created task.
    - `GET /tasks/<int:task_id>` — returns one task, or 404.
    - `PATCH /tasks/<int:task_id>` — body may contain only `PATCH_FIELDS`. Unknown key → 400 `Unknown field: <key>`. Empty object → 400 `No updatable fields provided`. Returns 200 with the updated task.
    - `DELETE /tasks/<int:task_id>` — returns 200 with data `{"id": <id>, "deleted": true}`. A 200 with envelope is used instead of 204 so every response keeps the same shape.
  - Route function names end in `_route` (for example `create_task_route`) so they do not shadow `models.create_task`.
  - `if __name__ == "__main__": app.run(debug=True)` at the bottom. Local development only.

### Key function signatures:
```python
# src/cli.py
import argparse
from collections.abc import Sequence

def _positive_int(value: str) -> int:
    """argparse type: accept integers >= 1 only."""

def build_parser() -> argparse.ArgumentParser:
    """Build the argparse parser with all five subcommands."""

def main(argv: Sequence[str] | None = None) -> int:
    """Parse args, run the chosen command, map domain errors to stderr and exit code 1."""

def cmd_add(args: argparse.Namespace) -> None:
    """Handle 'add': create a task via storage.add_task and print confirmation."""

def cmd_list(args: argparse.Namespace) -> None:
    """Handle 'list': print a table of tasks, optionally filtered by status."""

def cmd_complete(args: argparse.Namespace) -> None:
    """Handle 'complete': set the task status to done."""

def cmd_delete(args: argparse.Namespace) -> None:
    """Handle 'delete': remove a task by id."""

def cmd_show(args: argparse.Namespace) -> None:
    """Handle 'show': print every field of one task."""

def format_table(tasks: list[Task]) -> str:
    """Render tasks as a fixed-width ID | Title | Priority | Status table."""

def format_task_detail(task: Task) -> str:
    """Render one task as labelled lines."""
```
```python
# src/api.py
from typing import Any
from flask import Flask, Response, request
from werkzeug.exceptions import HTTPException

app: Flask = Flask(__name__)

def success(data: Any, status: int = HTTP_OK) -> tuple[Response, int]:
    """Wrap data in the success envelope {"data": ..., "error": null}."""

def error(message: str, status: int = HTTP_BAD_REQUEST) -> tuple[Response, int]:
    """Wrap a message in the error envelope {"data": null, "error": message}."""

def read_json_object() -> dict[str, Any]:
    """Return the request body as a dict, or raise ValidationError if it is not a JSON object."""

@app.errorhandler(ValidationError)
def handle_validation_error(exc: ValidationError) -> tuple[Response, int]:
    """Map validation failures to 400."""

@app.errorhandler(TaskNotFoundError)
def handle_not_found(exc: TaskNotFoundError) -> tuple[Response, int]:
    """Map missing tasks to 404."""

@app.errorhandler(StorageError)
def handle_storage_error(exc: StorageError) -> tuple[Response, int]:
    """Log the storage failure and return 500 with a generic message."""

@app.errorhandler(HTTPException)
def handle_http_error(exc: HTTPException) -> tuple[Response, int]:
    """Return unknown-route and wrong-method errors in the JSON envelope."""

@app.route("/tasks", methods=["GET"])
def list_tasks_route() -> tuple[Response, int]:
    """List tasks. Query param: status (pending|done)."""

@app.route("/tasks", methods=["POST"])
def create_task_route() -> tuple[Response, int]:
    """Create a task from a JSON body. Returns 201."""

@app.route("/tasks/<int:task_id>", methods=["GET"])
def get_task_route(task_id: int) -> tuple[Response, int]:
    """Return one task by id."""

@app.route("/tasks/<int:task_id>", methods=["PATCH"])
def update_task_route(task_id: int) -> tuple[Response, int]:
    """Update allowed fields of one task."""

@app.route("/tasks/<int:task_id>", methods=["DELETE"])
def delete_task_route(task_id: int) -> tuple[Response, int]:
    """Delete one task by id."""
```
```python
# CLI commands (interface as typed by the user)
# python -m src.cli add "Buy milk" [--priority low|normal|high] [--notes "..."]
# python -m src.cli list [--status pending|done]
# python -m src.cli complete <id>
# python -m src.cli delete <id>
# python -m src.cli show <id>
```

---

## Phase 3: Tests (test-writer agent)

### Files to create:
- `tests/__init__.py` — empty package marker.
- `tests/conftest.py` — shared fixtures. This file is an addition to the CLAUDE.md structure, because the CLI and API tests both need storage isolation.
  - `isolated_storage` fixture, `autouse=True`: uses `tmp_path` and `monkeypatch` to set `src.storage.TASKS_FILE` to `tmp_path / "tasks.json"`. Every test is sandboxed, so no test can touch the real `data/tasks.json`.
  - `client` fixture: `app.test_client()` with `app.config["TESTING"] = True`.
  - `sample_task` fixture: a valid `Task` built with `create_task`.
- `tests/test_models.py` — pure logic, no file I/O.
- `tests/test_storage.py` — file I/O against the `tmp_path` sandbox.
- `tests/test_cli.py` — calls `main([...])` directly and asserts on `capsys` output and return codes.
- `tests/test_api.py` — Flask test client, asserts on status codes and the JSON envelope.

### What each file tests:
- `tests/test_models.py`
  - `create_task`: valid input, all three priorities (parametrized), default priority is `normal`, default notes is `""`, status is `pending`, title is stripped, whitespace-only title rejected, 200-char title accepted, 201-char title rejected, invalid priority rejected, uppercase priority rejected, non-string title rejected, notes of 500 chars accepted, 501 rejected, id 0 / negative / bool rejected, `created_at` parses with `datetime.fromisoformat` and is UTC.
  - `apply_updates`: each field updates correctly; invalid value on one field leaves ALL fields unchanged; no arguments leaves task unchanged.
  - `task_to_dict` / `task_from_dict`: round-trip equality; missing required key raises `ValidationError`; wrong type for `id` raises; invalid status in stored record raises; `notes` missing is allowed and defaults to `""`.
  - Validators: each validator accepts boundary values and rejects non-`str` input.
- `tests/test_storage.py`
  - `load_tasks`: missing file returns `[]`; empty file returns `[]`; valid file returns tasks sorted by id; invalid JSON raises `StorageError`; top-level non-list raises `StorageError`; one bad record raises `StorageError` naming the index.
  - `save_tasks`: creates missing parent directory; writes valid JSON array; leaves no `.tmp` file after success; simulated `OSError` (monkeypatch `os.replace`) raises `StorageError` and removes the temp file.
  - Round-trip: save then load returns equal tasks.
  - `get_next_id`: empty list returns 1; returns max + 1 even when gaps exist.
  - `find_task` / `require_task`: found, not found (None vs `TaskNotFoundError`), correct task returned when several exist.
  - `list_tasks`: no filter returns all; `status="pending"` and `status="done"` filter correctly; invalid status raises `ValidationError`.
  - `add_task`: first task gets id 1; second gets id 2; persisted to file.
  - `update_task`: persists change; unknown id raises `TaskNotFoundError`; invalid field raises `ValidationError` and file is unchanged.
  - `delete_task`: removes from file and returns removed task; unknown id raises `TaskNotFoundError`.
  - `get_task`: found and not found.
- `tests/test_cli.py`
  - `add`: success prints `OK Task #1 created: ...` and returns 0; default priority is normal; `--notes` is stored; empty title returns 1 with `Error:` on stderr; bad `--priority` exits with SystemExit code 2 (argparse).
  - `list`: empty prints `No tasks found.` and returns 0; populated prints table header and rows; `--status pending` and `--status done` filter.
  - `complete`: success prints OK message and file shows status `done`; already-done task still returns 0; unknown id returns 1 with `Error: Task #N not found`.
  - `delete`: success prints OK message and task is gone; unknown id returns 1.
  - `show`: success prints all labelled fields; empty notes shows `-`; unknown id returns 1.
  - Non-integer or zero id is rejected by argparse (SystemExit code 2).
  - No command: argparse exits with code 2 (subparser `required=True`).
- `tests/test_api.py`
  - Envelope: every response (success and error) is JSON with exactly the keys `data` and `error`.
  - `GET /tasks`: empty list; populated list; `?status=pending` filter; `?status=bogus` returns 400.
  - `POST /tasks`: valid body returns 201 with task; missing title returns 400 `title is required`; invalid priority returns 400; non-JSON body returns 400; JSON array body returns 400; defaults applied when priority/notes omitted.
  - `GET /tasks/<id>`: found returns 200; not found returns 404 with `Task #N not found`; non-integer id (for example `/tasks/abc`) returns 404 JSON envelope.
  - `PATCH /tasks/<id>`: valid update returns 200 and persists; unknown field returns 400 `Unknown field: ...`; empty body `{}` returns 400; invalid priority returns 400; not found returns 404.
  - `DELETE /tasks/<id>`: success returns 200 with `{"id": N, "deleted": true}` and task is gone; not found returns 404.
  - Unknown route (for example `GET /nope`) returns 404 JSON envelope; `PUT /tasks` returns 405 JSON envelope.
  - Storage failure: monkeypatch `src.storage.load_tasks` to raise `StorageError`; response is 500 with error exactly `Storage unavailable` and no internal detail in the body.

### Coverage targets:
The following paths MUST be tested:
1. Every validator rejection branch in `models.py`, and the all-or-nothing behaviour of `apply_updates`.
2. `load_tasks` error branches (missing, empty, corrupt JSON, wrong top-level type, bad record).
3. `save_tasks` atomic write and temp-file cleanup on failure.
4. Every storage operation (`add_task`, `get_task`, `list_tasks`, `update_task`, `delete_task`) on both the success and the `TaskNotFoundError` path.
5. Every CLI subcommand on success and on error, with correct exit codes.
6. Every API route on success, and each of its documented 400 / 404 cases.
7. The 500 `Storage unavailable` mapping in the API.
8. Target: 80% or more line coverage on `src/`. See the open decision under Risks regarding `pytest-cov`.

### Running and reporting:
- Run from the project root: `python -m pytest tests/ -v --tb=short`
- Coverage (only if `pytest-cov` is installed, see Risks): `python -m pytest tests/ --cov=src --cov-report=term-missing`
- Report pass count, fail count, and coverage (or "not measured").

---

## Phase 4: Quality Pass (quality-improver agent)

### What to check:
1. **Type hints completeness.** Every function in `src/` and `tests/` has full parameter and return annotations. `Any` appears only where the value is genuinely arbitrary JSON (`dict[str, Any]`). No `object` or bare `dict` / `list`.
2. **Docstring coverage.** Every function, class and route has a docstring (one line minimum). Module-level docstrings are optional.
3. **Error handling gaps.**
   - No bare `except:` and no `except Exception:` in `src/`. Catch `OSError`, `json.JSONDecodeError`, `ValueError`, `KeyError`, `TypeError`, and the project exceptions specifically.
   - Every `open()` call passes `encoding="utf-8"`.
   - No swallowed exceptions: every caught exception is re-raised as a project exception or logged.
   - The temp file in `save_tasks` is removed on every failure path.
4. **Function length.** Any function over 30 lines is reviewed. The likely candidates are `build_parser`, `format_table`, and the API routes with their validation. Split only if the function does two distinct jobs.
5. **Magic values.** Every status code, string literal used twice, and error message template is a named constant at the top of its module. Duplicate validation logic between CLI and API (none expected, since both call storage) is consolidated.
6. **Import organisation.** stdlib, then third-party (`flask`, `werkzeug`, `pytest`), then local, separated by one blank line. No unused imports.
7. **Layering.** `models.py` and `storage.py` have no Flask or argparse imports. `cli.py` and `api.py` contain no direct JSON or file access.
8. **Naming collisions.** `models.create_task`, `storage.add_task`, and the `*_route` functions do not shadow each other.
9. **Final test run.** `python -m pytest tests/ -v --tb=short` must be fully green after every change.

Output: `QUALITY_REPORT.md` at the project root, in the format the quality-improver agent definition specifies.

---

## Implementation Order

1. `src/__init__.py` and `src/models.py` — **code-writer** — depends on nothing.
2. `src/storage.py` — **code-writer** — depends on step 1.
3. Core sanity check (see Watch Points for the exact command) — **code-writer** — depends on steps 1 and 2.
4. Install dependencies with `pip install -r requirements.txt` — **orchestrator** — before any test or service run.
5. `src/cli.py` — **service-writer** — depends on steps 1 and 2.
6. `src/api.py` — **service-writer** — depends on steps 1 and 2. Does not depend on `cli.py`, so it may be written in the same agent run after step 5.
7. Service sanity checks: one CLI command and one API `test_client` GET — **service-writer** — depends on steps 5 and 6.
8. `tests/__init__.py`, `tests/conftest.py`, `tests/test_models.py` — **test-writer** — depends on step 1.
9. `tests/test_storage.py` — **test-writer** — depends on step 2.
10. `tests/test_cli.py` — **test-writer** — depends on step 5.
11. `tests/test_api.py` — **test-writer** — depends on step 6.
12. Full suite run, coverage attempt, and fixes for test-side errors — **test-writer** — depends on steps 8 to 11.
13. Quality pass over `src/` and `tests/`, producing `QUALITY_REPORT.md` — **quality-improver** — depends on step 12 being green.
14. Final `python -m pytest tests/ -v` and commit — **orchestrator** — depends on step 13.

---

## Risks and Watch Points

### Resolved decisions (these override conflicting examples in the agent files)
- **`create_task` takes an explicit `task_id`.** The agent file's sanity check `create_task('Test task')` will fail. Use `python -c "from src.models import create_task; print(create_task('Test task', 1))"` instead.
- **`main()` returns an int exit code** (not `None`), and is called as `sys.exit(main())`. This lets tests call `main([...])` and check the return value.
- **Handlers are registered via `args.handler`** (set with `set_defaults`), not `args.func`. Either is fine, but the names must be consistent across `cli.py` and `test_cli.py`.
- **Test isolation uses `monkeypatch` on `src.storage.TASKS_FILE`.** The agent file's `app.config["DATA_DIR"] = "/tmp/quicktask_test"` example must NOT be used. It does nothing (storage never reads that key) and `/tmp` is not a valid path on this Windows machine. Use `tmp_path`.
- **`ValidationError` subclasses `ValueError`.** Both the agent-file wording ("raise ValueError") and the custom-exception wording are satisfied.
- **Priority and status are case-sensitive.** `"High"` is rejected everywhere.
- **Empty or whitespace-only tasks file is treated as an empty list.**
- **Titles are stored stripped.** Length limits are measured after stripping.

### Windows and environment
- **Console encoding.** The agent file's `✓` marker can raise `UnicodeEncodeError` when output is redirected or piped on Windows (for example into a log file). All output uses the ASCII `OK` marker.
- **`os.replace` can fail with `PermissionError`** if another program (an editor, antivirus) has `tasks.json` open. This is mapped to `StorageError` and surfaces as a 500 in the API or exit code 1 in the CLI. The temp file is cleaned up.
- **Python version.** Confirm `python --version` reports 3.10 or newer before starting. On Windows the launcher may be `py` rather than `python`.
- **Run from the project root.** `python -m` and pytest rely on the project root being on `sys.path`. `tests/__init__.py` makes the test package importable.
- **Dependencies must be installed** (`pip install -r requirements.txt`) before step 5, or Flask imports will fail in the sanity checks.

### Open decisions (need the user's answer)
- **Coverage tool.** The 80% coverage target needs `pytest-cov`, which is not in `requirements.txt`, and CLAUDE.md allows only Flask and pytest. Default for this plan: do NOT add `pytest-cov`. The test-writer reports coverage as "not measured" and the quality pass checks coverage by reading the tests. If the user wants a measured number, they must approve `pytest-cov` as a dev-only dependency.
- **`README.md`.** CLAUDE.md lists it in the project structure, but no phase in this plan writes it. It is not assigned to any agent. Decide whether to add a Phase 5 or leave it to the user.
- **`data/` in version control.** There is no `.gitignore`. The runtime `data/tasks.json` should probably be ignored. This is outside the four phases.
- **`tests/conftest.py`** is an addition to the CLAUDE.md structure (see Phase 3). It is included because two test modules need the same storage isolation.
- **`--notes` on the CLI `add` command** is an addition. CLAUDE.md only lists `--priority`. It mirrors the API's optional `notes` field.

### Design risks
- **ID reuse.** `get_next_id` returns max + 1, so deleting the highest-id task allows its id to be reused by the next task. This matches the specified behaviour. If it is unacceptable, the file would need a persistent `next_id` counter, which changes the file format and must be decided before Phase 1 starts.
- **Name collisions.** `models.create_task`, `storage.add_task`, `storage.update_task` and `models.apply_updates` are different functions with overlapping purposes. Keep the names exactly as listed here.
- **Error-message consistency.** `TaskNotFoundError` messages must read `Task #<id> not found` everywhere (CLI stderr and API `error` field), because tests assert on the exact text.
- **Idempotent complete.** Completing an already-done task succeeds (exit 0). Tests must assert this, so it is not changed by accident in the quality pass.
- **Debug mode.** `app.run(debug=True)` is for local development only. Do not present it as production-ready.
- **Quality pass scope.** The quality-improver must not change public function signatures listed in this plan. Only internal fixes (types, docstrings, constants, splitting long functions) are allowed.
