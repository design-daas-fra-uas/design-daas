"""Named constructors for the JSON response envelope.

Tasks answer with a `QwebResult`. Writing `QwebResult(400, {}, 1, "message")`
everywhere hides what the numbers mean (HTTP status, empty data, exit code,
message). These helpers give the common answers a name and produce exactly the
same object, so the JSON a client receives does not change.

    ok()                                  == QwebResult(200, {})
    ok(data)                              == QwebResult(200, data)
    ok(response_url="-")                  == QwebResult(200, {}, response_url="-")
    bad_request("why")                    == QwebResult(400, {}, 1, "why")
    forbidden("why", 3)                   == QwebResult(403, {}, 3, "why")
    not_found("why", 4)                   == QwebResult(404, {}, 4, "why")
    server_error("why")                   == QwebResult(500, {}, 1, "why")
    failed(status, "why", exitcode)       == QwebResult(status, {}, exitcode, "why")
"""

from typing import Optional

from app.qweb.processing.processor import QwebResult

# Exit code used by the existing error answers when none is given
DEFAULT_EXITCODE = 1


def ok(
    data: Optional[dict | list | str] = None,
    *,
    response_url: str = "",
    id_instance: str = "",
) -> QwebResult:
    """Successful answer (HTTP 200) with optional data, viewer url or instance id"""
    return QwebResult(
        200,
        {} if data is None else data,
        response_url=response_url,
        id_instance=id_instance,
    )


def failed(status: int, message: str, exitcode: int = DEFAULT_EXITCODE) -> QwebResult:
    """Error answer with an HTTP status, a message and a system exit code"""
    return QwebResult(status, {}, exitcode, message)


def bad_request(message: str, exitcode: int = DEFAULT_EXITCODE) -> QwebResult:
    """The request cannot be carried out (HTTP 400)"""
    return failed(400, message, exitcode)


def forbidden(message: str, exitcode: int = DEFAULT_EXITCODE) -> QwebResult:
    """The user may not do this (HTTP 403)"""
    return failed(403, message, exitcode)


def not_found(message: str, exitcode: int = DEFAULT_EXITCODE) -> QwebResult:
    """The object does not exist (HTTP 404)"""
    return failed(404, message, exitcode)


def server_error(message: str, exitcode: int = DEFAULT_EXITCODE) -> QwebResult:
    """Something failed on the server side (HTTP 500)"""
    return failed(500, message, exitcode)
