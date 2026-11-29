"""Logging shared by every layer: the log targets and the Loggable mixin.

Nothing in here depends on the web framework or the domain. The one thing it
needs from the outside, whether error logs carry the traceback, is a setting
(`set_error_traces`) that the runtime sets at start.
"""

import logging
import traceback
from enum import Enum
from typing import Optional

_ERROR_TRACES = False


def set_error_traces(enabled: bool) -> None:
    """Whether an error logged with an exception also logs its traceback"""
    global _ERROR_TRACES
    _ERROR_TRACES = enabled


class LogTarget(Enum):
    DB = "db"
    NODE = "node"
    ANY = "any"
    SYS = "sys"
    QWEB = "qweb"
    LAYERS = "layers"
    RUNTIME = "runtime"
    PROC = "proc"
    PLUGIN = "plugin"
    AUTH = "auth"
    WEBSOCKET = "websocket"
    PROXY = "proxy"
    INST = "inst"
    TASK = "task"
    FILES_LOCAL = "file"
    FILES_CEPH = "ceph"
    CONTAINER = "container"
    FRONTEND = "frontend"
    BACKEND = "backend"
    OBJECT = "object"
    AUTOMATION = "auto"
    LIMIT = "limit"
    HTTP = "http"
    QMSG = "qmsg"
    SSH = "ssh"
    VM = "vm"


class Loggable:
    def __init__(self, target: LogTarget):
        self.log_target = target
        self.logger = logging.getLogger(self.log_target.value)

    def _get_logger(self) -> logging.Logger:
        # Objects loaded from the database are built without __init__, so they
        # may have no logger yet
        if getattr(self, "logger", None) is None:
            self.logger = logging.getLogger("default")
        return self.logger

    def _log_info(self, msg: str, code: Optional[int | bool] = None) -> None:
        """Logs info message"""
        self._get_logger().info(self._prefix_code(msg, code))

    def _log_debug(self, msg: str, code: Optional[int | bool] = None) -> None:
        """Logs debug message"""
        self._get_logger().debug(self._prefix_code(msg, code))

    def _log_warn(self, msg: str, code: Optional[int | bool] = None) -> None:
        """Logs warning message"""
        self._get_logger().warning(self._prefix_code(msg, code))

    def _log_error(
        self,
        msg: str,
        code: Optional[int | bool] = None,
        exception: Optional[Exception] = None,
    ) -> None:
        """Logs error message"""

        msg = self._prefix_code(msg, code)
        error_msg = ""
        error_trace = ""
        if exception is not None:
            error_msg = f" {type(exception).__qualname__}! {exception}"
            if _ERROR_TRACES:
                # The exception's own traceback: format_exc() only works
                # inside the except block
                error_trace = "\n" + "".join(traceback.format_exception(exception))
        self._get_logger().error(f"{msg}{error_msg}{error_trace}")

    def _prefix_code(self, msg: str, code: Optional[int | bool] = None) -> str:
        code = self._convert_code(code)
        if code != -1:
            return f"{code:3} -> {msg}"
        return msg

    def _convert_code(self, code: Optional[int | bool] = None) -> int:
        exitcode = -1
        if isinstance(code, bool):
            exitcode = 0 if code is True else 1
        elif isinstance(code, int):
            exitcode = code
        return exitcode
