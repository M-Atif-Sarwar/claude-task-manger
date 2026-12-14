# QuickTask

A small task manager written in Python. It has one core (a task model and JSON file storage) with two front ends on top of it: a command-line interface and a REST API.

- **CLI** built with `argparse`
- **REST API** built with Flask 3.x
- **Storage** in a single JSON file, written atomically
- **Tests** with pytest

## Requirements

- Python 3.10 or newer
- Flask 3.x and pytest (see `requirements.txt`)

## Installation

```bash
git clone https://github.com/M-Atif-Sarwar/claude-task-manger.git
cd claude-task-manger

python -m venv .venv
source .venv/bin/activate        # Windows PowerShell: .venv\Scripts\Activate.ps1

pip install -r requirements.txt
```

Run all commands below from the project root.

## Command-line usage

```bash
python -m src.cli add "Buy milk" --priority high
python -m src.cli add "Write report" --notes "Due Friday"
python -m src.cli list
python -m src.cli list --status pending
python -m src.cli show 2
python -m src.cli complete 1
python -m src.cli delete 1
python -m src.cli --help
```

| Command | Arguments | What it does |
|---------|-----------|--------------|
| `add` | `TITLE`, `--priority low\|normal\|high` (default `normal`), `--notes TEXT` | Create a task |
| `list` | `--status pending\|done` | Show tasks in a table |
| `show` | `ID` | Show every field of one task |
| `complete` | `ID` | Mark a task as done |
| `delete` | `ID` | Delete a task |

Example output of `list`:

```
ID | Title        | Priority | Status
---+--------------+----------+--------
1  | Buy milk     | high     | pending
2  | Write report | normal   | pending
```

Exit codes: `0` for success, `1` for a task or storage error (for example `Error: Task #9 not found`), and `2` for invalid arguments.

## REST API

Start the development server:

```bash
python -m src.api
```

It listens on `http://127.0.0.1:5000`. Use `python -m src.api`, not `python src/api.py`: running the file directly fails with `ModuleNotFoundError: No module named 'src'`.

The server runs with Flask's debug mode on, so it is for local development only.

### Endpoints

| Method | Path | Description | Success |
|--------|------|-------------|---------|
| `GET` | `/tasks` | List tasks. Optional `?status=pending` or `?status=done` | `200` |
| `POST` | `/tasks` | Create a task | `201` |
| `GET` | `/tasks/<id>` | Get one task | `200` |
| `PATCH` | `/tasks/<id>` | Update `title`, `priority`, `status` or `notes` | `200` |
| `DELETE` | `/tasks/<id>` | Delete a task | `200` |

`POST` requires `title`; `priority` and `notes` are optional, and other fields are ignored. `PATCH` rejects unknown fields, `null` values and an empty body. Both need a JSON body sent with `Content-Type: application/json`.

### Response format

Responses use the same JSON envelope:

```json
{"data": {"id": 3, "title": "Call mom", "priority": "low", "status": "pending", "created_at": "2026-12-14T08:17:28+00:00", "notes": ""}, "error": null}
```

```json
{"data": null, "error": "Task #99 not found"}
```

| Status | Meaning |
|--------|---------|
| `400` | Invalid input |
| `404` | Task or route not found |
| `405` | Method not allowed |
| `500` | Storage could not be read or written |

### Examples

With `curl` (bash):

```bash
curl -X POST http://127.0.0.1:5000/tasks \
  -H "Content-Type: application/json" \
  -d '{"title": "Call mom", "priority": "low"}'

curl "http://127.0.0.1:5000/tasks?status=pending"

curl -X PATCH http://127.0.0.1:5000/tasks/1 \
  -H "Content-Type: application/json" \
  -d '{"status": "done"}'

curl -X DELETE http://127.0.0.1:5000/tasks/1
```

With PowerShell:

```powershell
Invoke-RestMethod -Method Post -Uri http://127.0.0.1:5000/tasks `
  -ContentType "application/json" -Body '{"title": "Call mom"}'

Invoke-RestMethod http://127.0.0.1:5000/tasks
```

## Task fields

| Field | Type | Rules |
|-------|------|-------|
| `id` | integer | Assigned automatically |
| `title` | string | Required, 1 to 200 characters after trimming spaces |
| `priority` | string | `low`, `normal` (default) or `high` |
| `status` | string | `pending` (default) or `done` |
| `created_at` | string | ISO 8601 timestamp in UTC |
| `notes` | string | Optional, up to 500 characters |

## Data storage

Tasks are saved in `data/tasks.json`, which is created the first time you add a task. The CLI and the API share this file.

A new task gets the highest existing id plus one, so deleting the newest task frees its id for reuse.

## Running the tests

```bash
python -m pytest tests/
```

The tests use temporary files and never touch `data/tasks.json`.

## Project structure

```
.
├── src/
│   ├── models.py      # Task dataclass and validation
│   ├── storage.py     # JSON persistence and task operations
│   ├── cli.py         # Command-line interface
│   └── api.py         # Flask REST API
├── tests/             # pytest suite for all four modules
├── .claude/           # Claude Code agents, skill and hooks
├── PLAN.md            # Implementation plan
├── QUALITY_REPORT.md  # Results of the final quality review
└── requirements.txt
```

## How it was built

The project was built with [Claude Code](https://claude.com/claude-code). The `build-APP` skill in `.claude/skills/` runs five agents from `.claude/agents/` in order:

1. `planner` writes `PLAN.md`
2. `code-writer` builds the model and storage layers
3. `service-writer` builds the CLI and API
4. `test-writer` writes and runs the tests
5. `quality-improver` reviews the code and writes `QUALITY_REPORT.md`

A sixth agent, `security-auditor`, is available but is not part of the build.

Hooks in `.claude/settings.json` log session activity to `.claude/logs/activity.log` and format edited Python files with `black` if it is installed.

## Known limitations

- There is no file locking. Writing from the CLI and the API at the same time can lose a change.
- The API has no authentication.
- An unexpected server error returns Flask's HTML error page instead of the JSON envelope.
- On Windows, printing a title with characters the console cannot encode (such as some emoji) can raise `UnicodeEncodeError`.
