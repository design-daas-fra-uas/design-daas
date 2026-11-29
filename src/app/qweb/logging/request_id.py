"""Request id: the neutral part lives in app.kernel.request_id; the Quart hooks are here."""

from app.kernel.request_id import (  # noqa: F401  (re-exported)
    HEADER,
    NO_REQUEST,
    RequestIdLogFilter,
    get_request_id,
    resolve_request_id,
    set_request_id,
)


def install_request_id(app) -> None:
    """Registers the request id hooks on a Quart app"""

    @app.before_request
    async def _before_request():
        from quart import request

        set_request_id(resolve_request_id(request.headers.get(HEADER)))

    @app.before_websocket
    async def _before_websocket():
        from quart import websocket

        set_request_id(resolve_request_id(websocket.headers.get(HEADER)))

    @app.after_request
    async def _after_request(response):
        response.headers[HEADER] = get_request_id()
        return response
