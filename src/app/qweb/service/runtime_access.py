"""Access to the running QwebServiceRuntime without importing its module.

The runtime module imports the handlers, the task manager and the logging, and
they in turn need the runtime: asking for it by importing `service_runtime`
inside functions was the workaround. They ask here instead; this module imports
nothing heavy. It forwards to the one `get_qweb_runtime` function of the runtime
module, so the answer (including the lazy creation of the singleton) is the same.
"""

from typing import TYPE_CHECKING, Callable, Optional

if TYPE_CHECKING:
    from app.qweb.service.service_runtime import QwebServiceRuntime

_provider: Optional[Callable[[], "QwebServiceRuntime"]] = None


def register_runtime_provider(provider: Callable[[], "QwebServiceRuntime"]) -> None:
    """Called by the runtime module when it is loaded"""
    global _provider
    _provider = provider


def current_runtime() -> "QwebServiceRuntime":
    """The running runtime"""
    if _provider is None:
        # Loading the runtime module registers its provider. This is the one
        # deliberate late import: nothing else needs to know that module.
        import app.qweb.service.service_runtime  # noqa: F401  pylint: disable=import-outside-toplevel,unused-import
    assert _provider is not None
    return _provider()
