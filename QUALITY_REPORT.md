# Quality Report — QuickTask

## Summary
- Files reviewed: 11
- Issues found: 13 (7 fixed, 6 deliberately left; see "Issues Found but NOT Fixed")
- Issues fixed: 7
- Test status after fixes: 319 passed, 0 failed

Baseline before any change was 318 passed. The added test below is the only increase.

## Issues Found and Fixed

### src/models.py
| Line | Issue | Fix Applied |
|------|-------|-------------|
| 10-15, 22 | Field names `"id"`, `"title"`, `"priority"`, `"status"`, `"created_at"`, `"notes"` written as literals in three places (`REQUIRED_TASK_KEYS`, `apply_updates`, `task_from_dict`). Magic values. | Added `FIELD_ID`, `FIELD_TITLE`, `FIELD_PRIORITY`, `FIELD_STATUS`, `FIELD_CREATED_AT`, `FIELD_NOTES` constants at the top. `REQUIRED_TASK_KEYS` and all three uses now reference them. Values unchanged. |
| 173-179, 202-207 | Literal keys used in `apply_updates` and `task_from_dict`. | Replaced with the `FIELD_*` constants (see above). |

### src/api.py
| Line | Issue | Fix Applied |
|------|-------|-------------|
| 13-21 | `FIELD_TITLE`, `FIELD_PRIORITY` and `FIELD_NOTES` were redefined locally, duplicating the names in `models.py`. | Imported from `src.models`, together with `FIELD_STATUS`. One definition per name. |
| 42 | `PATCH_FIELDS` built from string literals. | Built from `FIELD_*` constants. Same set of values. |
| 39-40, 116, 123, 137, 143, 154 | Route paths `"/tasks"` (2 uses) and `"/tasks/<int:task_id>"` (3 uses) repeated as literals. | Added `TASKS_ROUTE` and `TASK_ROUTE` constants and used them in every `@app.route` decorator. |

### src/cli.py
No changes required. Annotations, docstrings, error mapping, and constants checked.

### src/storage.py
No changes required. Error handling checked. `OSError` on read and write is wrapped in `StorageError`. The temp file is removed on every failure path, and a failed removal is logged. The cleanup-failure branch was untested, so a test was added (see `tests/test_storage.py` below).

### tests/test_cli.py
| Line | Issue | Fix Applied |
|------|-------|-------------|
| 8 | `from typing import Callable`, a deprecated alias. Other test modules use `collections.abc`. | Changed to `from collections.abc import Callable`, with imports reordered. |

### tests/conftest.py and tests/test_storage.py
| File / Line | Issue | Fix Applied |
|-------------|-------|-------------|
| conftest.py 36 | `encoding="utf-8"` written as a literal. This is the same contract as `storage.ENCODING`. | Uses `storage.ENCODING`. |
| test_storage.py 20, 58-189 | `encoding="utf-8"` repeated 9 times. | Imports `ENCODING` from `src.storage` and uses it in each call. |
| test_storage.py 225-246 (new) | Coverage gap: the cleanup-failure branch in `_remove_temp_file` (`src/storage.py` lines 98-99) never ran. PLAN.md requires temp-file cleanup on failure to be tested. | Added `test_save_tasks_logs_warning_when_temp_cleanup_also_fails`. It forces both `os.replace` and `Path.unlink` to fail, then asserts `StorageError` is raised and a warning is logged. |

### tests/__init__.py, tests/test_models.py, tests/test_api.py
No changes required.

## Issues Found but NOT Fixed
1. **`src/api.py:36` `HTTP_METHOD_NOT_ALLOWED` is never referenced.** Kept because PLAN.md lists it in the API constants block. The 405 status actually comes from `HTTPException.code`. Removing it would also be acceptable; neither choice changes behaviour.
2. **Validator annotations.** `validate_title`, `validate_priority`, `validate_status` and `validate_notes` are annotated `str`, but they are designed to accept arbitrary JSON and reject non-`str` input. The annotation is misleading for callers. PLAN.md fixes these signatures and forbids changing them, so this is left for the user to decide.
3. **Unhandled non-storage exceptions in the API.** Any bug that escapes a route produces Flask's default HTML 500 page, which breaks the "every response is the JSON envelope" rule at the edge. The fix is a catch-all `errorhandler(Exception)`. That changes observable output and is a broad exception handler, so it needs a decision first.
4. **CLI console encoding on Windows.** A title containing characters the console code page cannot encode (for example an emoji, with stdout redirected under cp1252) makes `print` raise `UnicodeEncodeError`. `main` does not handle this. Fixing it means choosing a policy (replace characters, or reconfigure stdout), so it was not changed.
5. **Repeated literals in tests.** Values such as `"Buy milk"` and the exact messages such as `"Task #9 not found"` are repeated across test files. They are intentionally inline: they are test data, and the exact message strings are the contract under test. Extracting them would hide what each test asserts.
6. **Test-local copies of CLI display constants.** `tests/test_cli.py` repeats `TITLE_DISPLAY_WIDTH` and `ELLIPSIS` from `src/cli.py`. This is deliberate, so the tests pin the display contract independently of the implementation.

## Verification
- **AST audit over all 11 files:** zero missing parameter or return annotations, zero missing docstrings, zero bare or broad `except` clauses, and zero functions over 30 lines. The longest function is `build_parser` at 25 lines.
- **Imports:** no unused imports. Each file is grouped stdlib, then third-party, then local, with one blank line between groups.
- **Line coverage of `src/`:** `pytest-cov` is not installed and is not approved (PLAN.md open decision), so coverage was measured with the stdlib `trace` module. Result: about 99.6% of executable lines, roughly 480 of 482. The 2 lines not executed are the `if __name__ == "__main__"` entry points (`src/api.py` `app.run`, `src/cli.py` `sys.exit(main())`). Nine multi-line signature continuation lines are also reported as unexecuted; that is a trace artifact, not a real gap. Before the added test, `src/storage.py` lines 98-99 were the only real uncovered lines.
- **Workspace:** no `__pycache__`, `.pytest_cache` or runtime `data/` directory was left in the project.

## Recommendations for Future Improvement
1. **Concurrent writes.** `save_tasks` is a whole-file load-modify-save with no lock. A CLI command and an API request running at the same time can overwrite each other's change. Add a file lock, or move to SQLite, before the CLI and API are used together in earnest.
2. **Tooling.** Ask the user to approve `pytest-cov` as a dev-only dependency (PLAN.md open decision), so the 80% target is measured by a tool rather than by trace. Add `ruff` and `mypy` checks so the audits run here by hand run automatically.
3. **Error-surface decisions.** Items 3 and 4 above each need one explicit decision: a JSON catch-all 500 handler for the API, and a console-encoding policy for the CLI.
