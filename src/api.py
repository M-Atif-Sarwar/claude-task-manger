"""Flask REST API for QuickTask.

A thin layer over the storage functions. Errors are mapped centrally with Flask
error handlers, and every response uses the {"data": ..., "error": ...} envelope.
app.run(debug=True) is for local development only.
"""

from typing import Any

from flask import Flask, Response, jsonify, request
from werkzeug.exceptions import HTTPException

from src.models import (
    DEFAULT_PRIORITY,
    FIELD_NOTES,
    FIELD_PRIORITY,
    FIELD_STATUS,
    FIELD_TITLE,
    ValidationError,
    task_to_dict,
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

HTTP_OK = 200
HTTP_CREATED = 201
HTTP_BAD_REQUEST = 400
HTTP_NOT_FOUND = 404
HTTP_METHOD_NOT_ALLOWED = 405
HTTP_INTERNAL_ERROR = 500

TASKS_ROUTE = "/tasks"
TASK_ROUTE = "/tasks/<int:task_id>"
STATUS_QUERY_PARAM = "status"
PATCH_FIELDS = frozenset({FIELD_TITLE, FIELD_PRIORITY, FIELD_STATUS, FIELD_NOTES})
STORAGE_UNAVAILABLE_MESSAGE = "Storage unavailable"

KEY_DATA = "data"
KEY_ERROR = "error"
KEY_ID = "id"
KEY_DELETED = "deleted"
DEFAULT_NOTES = ""

MSG_TITLE_REQUIRED = "title is required"
MSG_BODY_NOT_OBJECT = "Request body must be a JSON object"
MSG_UNKNOWN_FIELD = "Unknown field: {field}"
MSG_NO_UPDATABLE_FIELDS = "No updatable fields provided"
MSG_FIELD_NULL = "{field} cannot be null"
LOG_STORAGE_FAILURE = "Storage failure while handling a request"

app: Flask = Flask(__name__)


def success(data: Any, status: int = HTTP_OK) -> tuple[Response, int]:
    """Wrap data in the success envelope {"data": ..., "error": null}."""
    return jsonify({KEY_DATA: data, KEY_ERROR: None}), status


def error(message: str, status: int = HTTP_BAD_REQUEST) -> tuple[Response, int]:
    """Wrap a message in the error envelope {"data": null, "error": message}."""
    return jsonify({KEY_DATA: None, KEY_ERROR: message}), status


def read_json_object() -> dict[str, Any]:
    """Return the request body as a dict, or raise ValidationError if it is not a JSON object."""
    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        raise ValidationError(MSG_BODY_NOT_OBJECT)
    return body


def check_patch_body(body: dict[str, Any]) -> None:
    """Raise ValidationError if a PATCH body is empty, has an unknown key, or has a null value."""
    if not body:
        raise ValidationError(MSG_NO_UPDATABLE_FIELDS)
    unknown = sorted(set(body) - PATCH_FIELDS)
    if unknown:
        raise ValidationError(MSG_UNKNOWN_FIELD.format(field=unknown[0]))
    for field, value in body.items():
        if value is None:
            raise ValidationError(MSG_FIELD_NULL.format(field=field))


@app.errorhandler(ValidationError)
def handle_validation_error(exc: ValidationError) -> tuple[Response, int]:
    """Map validation failures to 400."""
    return error(str(exc), HTTP_BAD_REQUEST)


@app.errorhandler(TaskNotFoundError)
def handle_not_found(exc: TaskNotFoundError) -> tuple[Response, int]:
    """Map missing tasks to 404."""
    return error(str(exc), HTTP_NOT_FOUND)


@app.errorhandler(StorageError)
def handle_storage_error(exc: StorageError) -> tuple[Response, int]:
    """Log the storage failure and return 500 with a generic message."""
    app.logger.error(LOG_STORAGE_FAILURE, exc_info=exc)
    return error(STORAGE_UNAVAILABLE_MESSAGE, HTTP_INTERNAL_ERROR)


@app.errorhandler(HTTPException)
def handle_http_error(exc: HTTPException) -> tuple[Response, int]:
    """Return unknown-route and wrong-method errors in the JSON envelope."""
    return error(exc.description or exc.name, exc.code or HTTP_INTERNAL_ERROR)


@app.route(TASKS_ROUTE, methods=["GET"])
def list_tasks_route() -> tuple[Response, int]:
    """List tasks. Query param: status (pending|done)."""
    tasks = list_tasks(status=request.args.get(STATUS_QUERY_PARAM))
    return success([task_to_dict(task) for task in tasks])


@app.route(TASKS_ROUTE, methods=["POST"])
def create_task_route() -> tuple[Response, int]:
    """Create a task from a JSON body. Returns 201."""
    body = read_json_object()
    if body.get(FIELD_TITLE) is None:
        raise ValidationError(MSG_TITLE_REQUIRED)
    task = add_task(
        body[FIELD_TITLE],
        priority=body.get(FIELD_PRIORITY, DEFAULT_PRIORITY),
        notes=body.get(FIELD_NOTES, DEFAULT_NOTES),
    )
    return success(task_to_dict(task), HTTP_CREATED)


@app.route(TASK_ROUTE, methods=["GET"])
def get_task_route(task_id: int) -> tuple[Response, int]:
    """Return one task by id."""
    return success(task_to_dict(get_task(task_id)))


@app.route(TASK_ROUTE, methods=["PATCH"])
def update_task_route(task_id: int) -> tuple[Response, int]:
    """Update allowed fields of one task."""
    body = read_json_object()
    check_patch_body(body)
    # check_patch_body guarantees every key is in PATCH_FIELDS, so this
    # unpacking can only pass title, priority, status and notes.
    task = update_task(task_id, **body)
    return success(task_to_dict(task))


@app.route(TASK_ROUTE, methods=["DELETE"])
def delete_task_route(task_id: int) -> tuple[Response, int]:
    """Delete one task by id."""
    task = delete_task(task_id)
    return success({KEY_ID: task.id, KEY_DELETED: True})


if __name__ == "__main__":
    app.run(debug=True)
