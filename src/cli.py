"""Command-line interface for QuickTask.

A thin wrapper: parses arguments, calls the storage layer and formats output.
It holds no business logic and never touches the JSON file directly.
"""

import argparse
import sys
from collections.abc import Callable, Sequence

from src.models import (
    DEFAULT_PRIORITY,
    MIN_TASK_ID,
    VALID_PRIORITIES,
    VALID_STATUSES,
    Task,
    ValidationError,
)
from src.storage import (
    StorageError,
    TaskNotFoundError,
    add_task,
    delete_task,
    get_task,
    list_tasks,
    update_task,
)

PROG_NAME = "quicktask"
PARSER_DESCRIPTION = "QuickTask - manage your tasks"
PRIORITY_CHOICES = sorted(VALID_PRIORITIES)
STATUS_CHOICES = sorted(VALID_STATUSES)
STATUS_DONE = "done"
EXIT_OK = 0
EXIT_ERROR = 1
ERROR_PREFIX = "Error: "
SUCCESS_MARK = "OK"
EMPTY_LIST_MESSAGE = "No tasks found."
TABLE_HEADERS = ("ID", "Title", "Priority", "Status")
TABLE_COLUMN_SEPARATOR = " | "
TABLE_RULE_JOINER = "-+-"
TABLE_RULE_CHAR = "-"
TITLE_DISPLAY_WIDTH = 50
ELLIPSIS = "..."
NOTES_EMPTY_DISPLAY = "-"
DETAIL_LABELS = ("ID", "Title", "Priority", "Status", "Created", "Notes")
DETAIL_LABEL_WIDTH = 10
DETAIL_LABEL_SUFFIX = ":"

CMD_ADD = "add"
CMD_LIST = "list"
CMD_COMPLETE = "complete"
CMD_DELETE = "delete"
CMD_SHOW = "show"
DEST_COMMAND = "command"
DEST_TASK_ID = "task_id"
ARG_TITLE = "title"
ARG_PRIORITY = "--priority"
ARG_NOTES = "--notes"
ARG_STATUS = "--status"
METAVAR_ID = "ID"

HELP_ADD = "add a new task"
HELP_LIST = "list tasks"
HELP_COMPLETE = "mark a task as done"
HELP_DELETE = "delete a task"
HELP_SHOW = "show all fields of a task"
HELP_TITLE = "task title (1-200 characters)"
HELP_PRIORITY = "task priority (default: %(default)s)"
HELP_NOTES = "optional notes (max 500 characters)"
HELP_STATUS = "only show tasks with this status"
HELP_ID = "task id"

MSG_ADD_SUCCESS = "{mark} Task #{id} created: {title} [{priority}]"
MSG_COMPLETE_SUCCESS = "{mark} Task #{id} marked done: {title}"
MSG_DELETE_SUCCESS = "{mark} Task #{id} deleted"
MSG_ID_NOT_INTEGER = "task id must be an integer, got '{value}'"
MSG_ID_NOT_POSITIVE = "task id must be {minimum} or greater, got '{value}'"


def _positive_int(value: str) -> int:
    """argparse type: accept integers of MIN_TASK_ID or greater only."""
    try:
        number = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(MSG_ID_NOT_INTEGER.format(value=value)) from exc
    if number < MIN_TASK_ID:
        raise argparse.ArgumentTypeError(MSG_ID_NOT_POSITIVE.format(minimum=MIN_TASK_ID, value=value))
    return number


def build_parser() -> argparse.ArgumentParser:
    """Build the argparse parser with all five subcommands."""
    parser = argparse.ArgumentParser(prog=PROG_NAME, description=PARSER_DESCRIPTION)
    subparsers = parser.add_subparsers(dest=DEST_COMMAND, required=True)

    add_parser = subparsers.add_parser(CMD_ADD, help=HELP_ADD)
    add_parser.add_argument(ARG_TITLE, help=HELP_TITLE)
    add_parser.add_argument(ARG_PRIORITY, choices=PRIORITY_CHOICES, default=DEFAULT_PRIORITY, help=HELP_PRIORITY)
    add_parser.add_argument(ARG_NOTES, default="", help=HELP_NOTES)
    add_parser.set_defaults(handler=cmd_add)

    list_parser = subparsers.add_parser(CMD_LIST, help=HELP_LIST)
    list_parser.add_argument(ARG_STATUS, choices=STATUS_CHOICES, default=None, help=HELP_STATUS)
    list_parser.set_defaults(handler=cmd_list)

    id_commands: tuple[tuple[str, str, Callable[[argparse.Namespace], None]], ...] = (
        (CMD_COMPLETE, HELP_COMPLETE, cmd_complete),
        (CMD_DELETE, HELP_DELETE, cmd_delete),
        (CMD_SHOW, HELP_SHOW, cmd_show),
    )
    for name, help_text, handler in id_commands:
        id_parser = subparsers.add_parser(name, help=help_text)
        id_parser.add_argument(DEST_TASK_ID, type=_positive_int, metavar=METAVAR_ID, help=HELP_ID)
        id_parser.set_defaults(handler=handler)
    return parser


def _single_line(text: str) -> str:
    """Collapse all whitespace runs (including newlines) to single spaces for table display."""
    return " ".join(text.split())


def _truncate(text: str, width: int) -> str:
    """Shorten text to at most width characters, ending with an ellipsis when cut."""
    if len(text) <= width:
        return text
    return text[: width - len(ELLIPSIS)] + ELLIPSIS


def _format_row(cells: Sequence[str], widths: Sequence[int]) -> str:
    """Pad each cell to its column width and join the cells with the column separator."""
    return TABLE_COLUMN_SEPARATOR.join(cell.ljust(width) for cell, width in zip(cells, widths)).rstrip()


def format_table(tasks: list[Task]) -> str:
    """Render tasks as a fixed-width ID | Title | Priority | Status table."""
    rows = [
        (str(task.id), _truncate(_single_line(task.title), TITLE_DISPLAY_WIDTH), task.priority, task.status)
        for task in tasks
    ]
    all_rows = [TABLE_HEADERS, *rows]
    widths = [max(len(row[column]) for row in all_rows) for column in range(len(TABLE_HEADERS))]
    rule = TABLE_RULE_JOINER.join(TABLE_RULE_CHAR * width for width in widths)
    lines = [_format_row(TABLE_HEADERS, widths), rule]
    lines.extend(_format_row(row, widths) for row in rows)
    return "\n".join(lines)


def format_task_detail(task: Task) -> str:
    """Render one task as labelled lines, showing '-' when notes are empty."""
    values = (
        str(task.id),
        task.title,
        task.priority,
        task.status,
        task.created_at,
        task.notes or NOTES_EMPTY_DISPLAY,
    )
    return "\n".join(
        f"{label}{DETAIL_LABEL_SUFFIX}".ljust(DETAIL_LABEL_WIDTH) + value
        for label, value in zip(DETAIL_LABELS, values)
    )


def cmd_add(args: argparse.Namespace) -> None:
    """Handle 'add': create a task via storage.add_task and print confirmation."""
    task = add_task(args.title, priority=args.priority, notes=args.notes)
    print(
        MSG_ADD_SUCCESS.format(
            mark=SUCCESS_MARK, id=task.id, title=task.title, priority=task.priority
        )
    )


def cmd_list(args: argparse.Namespace) -> None:
    """Handle 'list': print a table of tasks, optionally filtered by status."""
    tasks = list_tasks(status=args.status)
    if not tasks:
        print(EMPTY_LIST_MESSAGE)
        return
    print(format_table(tasks))


def cmd_complete(args: argparse.Namespace) -> None:
    """Handle 'complete': set the task status to done. Completing a done task is a no-op success."""
    task = update_task(args.task_id, status=STATUS_DONE)
    print(MSG_COMPLETE_SUCCESS.format(mark=SUCCESS_MARK, id=task.id, title=task.title))


def cmd_delete(args: argparse.Namespace) -> None:
    """Handle 'delete': remove a task by id."""
    task = delete_task(args.task_id)
    print(MSG_DELETE_SUCCESS.format(mark=SUCCESS_MARK, id=task.id))


def cmd_show(args: argparse.Namespace) -> None:
    """Handle 'show': print every field of one task."""
    task = get_task(args.task_id)
    print(format_task_detail(task))


def main(argv: Sequence[str] | None = None) -> int:
    """Parse args, run the chosen command, map domain errors to stderr and exit code 1."""
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        args.handler(args)
    except (ValidationError, TaskNotFoundError, StorageError) as exc:
        print(f"{ERROR_PREFIX}{exc}", file=sys.stderr)
        return EXIT_ERROR
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
