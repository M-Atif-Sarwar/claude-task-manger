"""Tests for src/cli.py: argparse wiring, output formatting and exit codes.

Each test calls main([...]) directly and asserts on captured stdout and stderr
and on the returned exit code. Argparse usage errors raise SystemExit(2) instead.
All file access goes through the ``isolated_storage`` sandbox.
"""

from collections.abc import Callable
from pathlib import Path

import pytest

from src import storage
from src.cli import main

TITLE_DISPLAY_WIDTH = 50
ELLIPSIS = "..."
DETAIL_LABEL_ORDER = ["ID", "Title", "Priority", "Status", "Created", "Notes"]


def run(argv: list[str], capsys: pytest.CaptureFixture[str]) -> tuple[int, str, str]:
    """Run the CLI with argv and return (exit code, stdout, stderr)."""
    exit_code = main(argv)
    captured = capsys.readouterr()
    return exit_code, captured.out, captured.err


def assert_usage_error(argv: list[str], capsys: pytest.CaptureFixture[str]) -> str:
    """Assert argparse rejects argv with exit code 2 and return its stderr text."""
    with pytest.raises(SystemExit) as exc_info:
        main(argv)
    assert exc_info.value.code == 2
    return capsys.readouterr().err


def table_cells(line: str) -> list[str]:
    """Split one table line on the column separator and strip each cell."""
    return [cell.strip() for cell in line.split("|")]


def detail_fields(text: str) -> dict[str, str]:
    """Parse 'Label: value' lines from show output into a label-to-value dict."""
    fields: dict[str, str] = {}
    for line in text.splitlines():
        label, _, value = line.partition(":")
        fields[label.strip()] = value.strip()
    return fields


# ---------------------------------------------------------------------------
# add
# ---------------------------------------------------------------------------


def test_add_success_prints_confirmation_and_returns_zero(capsys: pytest.CaptureFixture[str]) -> None:
    """A valid add prints the OK line with the default priority and returns 0."""
    exit_code, out, err = run(["add", "Buy milk"], capsys)
    assert exit_code == 0
    assert out == "OK Task #1 created: Buy milk [normal]\n"
    assert err == ""


def test_add_with_priority_prints_that_priority(capsys: pytest.CaptureFixture[str]) -> None:
    """The --priority option is reflected in the confirmation line."""
    _, out, _ = run(["add", "Buy milk", "--priority", "high"], capsys)
    assert out == "OK Task #1 created: Buy milk [high]\n"


def test_add_second_task_reports_next_id(capsys: pytest.CaptureFixture[str]) -> None:
    """Each new task is reported with the next free id."""
    main(["add", "First"])
    capsys.readouterr()
    _, out, _ = run(["add", "Second"], capsys)
    assert out == "OK Task #2 created: Second [normal]\n"


def test_add_persists_the_task_to_storage(isolated_storage: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """The added task is written to the tasks file."""
    run(["add", "Buy milk"], capsys)
    assert [task.title for task in storage.load_tasks()] == ["Buy milk"]


def test_add_stores_notes_given_with_notes_option(capsys: pytest.CaptureFixture[str]) -> None:
    """The --notes option is stored on the task."""
    run(["add", "Buy milk", "--notes", "2% fat"], capsys)
    assert storage.get_task(1).notes == "2% fat"


@pytest.mark.parametrize("title", ["", "   "])
def test_add_with_empty_title_returns_error(
    isolated_storage: Path, capsys: pytest.CaptureFixture[str], title: str
) -> None:
    """An empty or whitespace title returns 1, prints an error to stderr and writes nothing."""
    exit_code, out, err = run(["add", title], capsys)
    assert exit_code == 1
    assert out == ""
    assert err == "Error: Title cannot be empty\n"
    assert not isolated_storage.exists()


def test_add_with_title_over_200_characters_returns_error(capsys: pytest.CaptureFixture[str]) -> None:
    """A title longer than 200 characters is reported as an error."""
    exit_code, _, err = run(["add", "x" * 201], capsys)
    assert exit_code == 1
    assert err == "Error: Title must be 200 characters or fewer\n"


def test_add_with_notes_over_500_characters_returns_error(capsys: pytest.CaptureFixture[str]) -> None:
    """Notes longer than 500 characters are reported as an error."""
    exit_code, _, err = run(["add", "Buy milk", "--notes", "n" * 501], capsys)
    assert exit_code == 1
    assert err == "Error: Notes must be 500 characters or fewer\n"


def test_add_with_invalid_priority_is_rejected_by_argparse(capsys: pytest.CaptureFixture[str]) -> None:
    """An unknown --priority value is a usage error (exit 2)."""
    err = assert_usage_error(["add", "Buy milk", "--priority", "urgent"], capsys)
    assert "invalid choice" in err


def test_add_without_title_is_usage_error(capsys: pytest.CaptureFixture[str]) -> None:
    """Omitting the title is a usage error (exit 2)."""
    assert_usage_error(["add"], capsys)


# ---------------------------------------------------------------------------
# list
# ---------------------------------------------------------------------------


def test_list_with_no_tasks_prints_no_tasks_message(capsys: pytest.CaptureFixture[str]) -> None:
    """An empty store prints the empty-list message and returns 0."""
    exit_code, out, err = run(["list"], capsys)
    assert exit_code == 0
    assert out == "No tasks found.\n"
    assert err == ""


def test_list_with_tasks_prints_header_rule_and_rows(capsys: pytest.CaptureFixture[str]) -> None:
    """A populated store prints a header, a rule line and one row per task."""
    main(["add", "Buy milk", "--priority", "high"])
    main(["add", "Walk dog"])
    capsys.readouterr()
    exit_code, out, _ = run(["list"], capsys)
    lines = out.splitlines()
    assert exit_code == 0
    assert table_cells(lines[0]) == ["ID", "Title", "Priority", "Status"]
    assert set(lines[1]) <= set("-+")
    assert table_cells(lines[2]) == ["1", "Buy milk", "high", "pending"]
    assert table_cells(lines[3]) == ["2", "Walk dog", "normal", "pending"]
    assert len(lines) == 4


@pytest.mark.parametrize(
    ("status", "expected_titles"),
    [("pending", ["Pending one"]), ("done", ["Done one"])],
)
def test_list_status_filter_shows_only_matching_tasks(
    capsys: pytest.CaptureFixture[str], status: str, expected_titles: list[str]
) -> None:
    """The --status option keeps only tasks with that status."""
    main(["add", "Pending one"])
    main(["add", "Done one"])
    main(["complete", "2"])
    capsys.readouterr()
    exit_code, out, _ = run(["list", "--status", status], capsys)
    titles = [table_cells(line)[1] for line in out.splitlines()[2:]]
    assert exit_code == 0
    assert titles == expected_titles


def test_list_status_filter_with_no_matches_prints_no_tasks_message(capsys: pytest.CaptureFixture[str]) -> None:
    """A status filter that matches nothing prints the empty-list message."""
    main(["add", "Pending one"])
    capsys.readouterr()
    exit_code, out, _ = run(["list", "--status", "done"], capsys)
    assert exit_code == 0
    assert out == "No tasks found.\n"


def test_list_with_invalid_status_is_usage_error(capsys: pytest.CaptureFixture[str]) -> None:
    """A --status value outside pending and done is a usage error (exit 2)."""
    assert_usage_error(["list", "--status", "archived"], capsys)


def test_list_shows_multiline_title_on_one_row(capsys: pytest.CaptureFixture[str]) -> None:
    """Newlines in a title are collapsed so each task stays on a single table row."""
    storage.add_task("Line one\nLine two")
    _, out, _ = run(["list"], capsys)
    lines = out.splitlines()
    assert len(lines) == 3
    assert table_cells(lines[2])[1] == "Line one Line two"


def test_list_truncates_long_titles_to_display_width(capsys: pytest.CaptureFixture[str]) -> None:
    """Titles wider than the display width are cut and end with an ellipsis."""
    storage.add_task("x" * 120)
    _, out, _ = run(["list"], capsys)
    title = table_cells(out.splitlines()[2])[1]
    assert len(title) == TITLE_DISPLAY_WIDTH
    assert title == "x" * (TITLE_DISPLAY_WIDTH - len(ELLIPSIS)) + ELLIPSIS


def test_list_with_corrupt_file_returns_error(
    write_raw_tasks: Callable[[str], None], capsys: pytest.CaptureFixture[str]
) -> None:
    """A corrupt tasks file is reported on stderr with exit code 1."""
    write_raw_tasks("{not json")
    exit_code, out, err = run(["list"], capsys)
    assert exit_code == 1
    assert out == ""
    assert err.startswith("Error: Corrupt data file")


# ---------------------------------------------------------------------------
# complete
# ---------------------------------------------------------------------------


def test_complete_success_prints_confirmation_and_marks_task_done(capsys: pytest.CaptureFixture[str]) -> None:
    """Completing a pending task prints the OK line, returns 0 and stores status done."""
    main(["add", "Buy milk"])
    capsys.readouterr()
    exit_code, out, err = run(["complete", "1"], capsys)
    assert exit_code == 0
    assert out == "OK Task #1 marked done: Buy milk\n"
    assert err == ""
    assert storage.get_task(1).status == "done"


def test_complete_already_done_task_still_succeeds(capsys: pytest.CaptureFixture[str]) -> None:
    """Completing a task that is already done is an idempotent success."""
    main(["add", "Buy milk"])
    main(["complete", "1"])
    capsys.readouterr()
    exit_code, out, _ = run(["complete", "1"], capsys)
    assert exit_code == 0
    assert out == "OK Task #1 marked done: Buy milk\n"


def test_complete_unknown_id_returns_error(capsys: pytest.CaptureFixture[str]) -> None:
    """An unknown id prints the not-found error to stderr and returns 1."""
    exit_code, out, err = run(["complete", "99"], capsys)
    assert exit_code == 1
    assert out == ""
    assert err == "Error: Task #99 not found\n"


@pytest.mark.parametrize("bad_id", ["0", "-1", "abc", "1.5"])
def test_complete_with_invalid_id_is_usage_error(capsys: pytest.CaptureFixture[str], bad_id: str) -> None:
    """A non-integer or non-positive id is a usage error (exit 2)."""
    assert_usage_error(["complete", bad_id], capsys)


def test_complete_without_id_is_usage_error(capsys: pytest.CaptureFixture[str]) -> None:
    """Omitting the id is a usage error (exit 2)."""
    assert_usage_error(["complete"], capsys)


# ---------------------------------------------------------------------------
# delete
# ---------------------------------------------------------------------------


def test_delete_success_prints_confirmation_and_removes_task(capsys: pytest.CaptureFixture[str]) -> None:
    """Deleting prints the OK line, returns 0 and removes the task from storage."""
    main(["add", "Buy milk"])
    capsys.readouterr()
    exit_code, out, err = run(["delete", "1"], capsys)
    assert exit_code == 0
    assert out == "OK Task #1 deleted\n"
    assert err == ""
    assert storage.load_tasks() == []


def test_delete_keeps_other_tasks(capsys: pytest.CaptureFixture[str]) -> None:
    """Deleting one task leaves the others in place."""
    main(["add", "First"])
    main(["add", "Second"])
    capsys.readouterr()
    run(["delete", "1"], capsys)
    assert [task.id for task in storage.load_tasks()] == [2]


def test_delete_unknown_id_returns_error(capsys: pytest.CaptureFixture[str]) -> None:
    """Deleting an unknown id prints the not-found error and returns 1."""
    exit_code, out, err = run(["delete", "5"], capsys)
    assert exit_code == 1
    assert out == ""
    assert err == "Error: Task #5 not found\n"


@pytest.mark.parametrize("bad_id", ["0", "abc"])
def test_delete_with_invalid_id_is_usage_error(capsys: pytest.CaptureFixture[str], bad_id: str) -> None:
    """A non-integer or zero id is a usage error (exit 2)."""
    assert_usage_error(["delete", bad_id], capsys)


# ---------------------------------------------------------------------------
# show
# ---------------------------------------------------------------------------


def test_show_prints_every_labelled_field(capsys: pytest.CaptureFixture[str]) -> None:
    """Show prints each field on a labelled line with the stored values."""
    main(["add", "Buy milk", "--priority", "high", "--notes", "2% fat"])
    created_at = storage.get_task(1).created_at
    capsys.readouterr()
    exit_code, out, _ = run(["show", "1"], capsys)
    assert exit_code == 0
    assert detail_fields(out) == {
        "ID": "1",
        "Title": "Buy milk",
        "Priority": "high",
        "Status": "pending",
        "Created": created_at,
        "Notes": "2% fat",
    }


def test_show_prints_labels_in_order(capsys: pytest.CaptureFixture[str]) -> None:
    """The labelled lines appear in the documented order."""
    main(["add", "Buy milk"])
    capsys.readouterr()
    _, out, _ = run(["show", "1"], capsys)
    assert [line.split(":")[0].strip() for line in out.splitlines()] == DETAIL_LABEL_ORDER


def test_show_with_empty_notes_displays_dash(capsys: pytest.CaptureFixture[str]) -> None:
    """A task without notes shows a dash in the Notes line."""
    main(["add", "Buy milk"])
    capsys.readouterr()
    _, out, _ = run(["show", "1"], capsys)
    assert detail_fields(out)["Notes"] == "-"


def test_show_unknown_id_returns_error(capsys: pytest.CaptureFixture[str]) -> None:
    """Showing an unknown id prints the not-found error and returns 1."""
    exit_code, out, err = run(["show", "7"], capsys)
    assert exit_code == 1
    assert out == ""
    assert err == "Error: Task #7 not found\n"


@pytest.mark.parametrize("bad_id", ["0", "abc", "-2"])
def test_show_with_invalid_id_is_usage_error(capsys: pytest.CaptureFixture[str], bad_id: str) -> None:
    """A non-integer or non-positive id is a usage error (exit 2)."""
    assert_usage_error(["show", bad_id], capsys)


# ---------------------------------------------------------------------------
# Parser-level behaviour
# ---------------------------------------------------------------------------


def test_no_command_is_usage_error(capsys: pytest.CaptureFixture[str]) -> None:
    """Running with no subcommand is a usage error because the subcommand is required."""
    assert_usage_error([], capsys)


def test_unknown_command_is_usage_error(capsys: pytest.CaptureFixture[str]) -> None:
    """An unrecognised subcommand is a usage error (exit 2)."""
    assert_usage_error(["explode"], capsys)
