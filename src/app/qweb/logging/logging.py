"""Manages loggers"""

import os
import logging
import logging.config
from dataclasses import dataclass, field
from typing import Optional
from app.kernel.logging import LogTarget, Loggable  # noqa: F401  (re-exported)

# Filter that adds the request id to every record (request_id.py)
REQUEST_ID_FILTER = "request_id"

# logging.toml switch -> log target (file data/logs/<target>.log)
LOG_SWITCHES = {
    "log_any": LogTarget.ANY,
    "log_node": LogTarget.NODE,
    "log_db": LogTarget.DB,
    "log_qweb": LogTarget.QWEB,
    "log_runtime": LogTarget.RUNTIME,
    "log_proc": LogTarget.PROC,
    "log_layers": LogTarget.LAYERS,
    "log_sys": LogTarget.SYS,
    "log_plugin": LogTarget.PLUGIN,
    "log_auth": LogTarget.AUTH,
    "log_proxy": LogTarget.PROXY,
    "log_websocket": LogTarget.WEBSOCKET,
    "log_inst": LogTarget.INST,
    "log_tasks": LogTarget.TASK,
    "log_files_local": LogTarget.FILES_LOCAL,
    "log_files_ceph": LogTarget.FILES_CEPH,
    "log_frontend": LogTarget.FRONTEND,
    "log_backend": LogTarget.BACKEND,
    "log_container": LogTarget.CONTAINER,
    "log_vm": LogTarget.VM,
    "log_automation": LogTarget.AUTOMATION,
    "log_objects": LogTarget.OBJECT,
    "log_limits": LogTarget.LIMIT,
    "log_adapter_qmsg": LogTarget.QMSG,
    "log_adapter_http": LogTarget.HTTP,
    "log_adapter_ssh": LogTarget.SSH,
}


# Every log that can have a file of its own: data/logs/<name>.log
ALL_TARGETS = [target.value for target in LOG_SWITCHES.values()]


@dataclass(kw_only=True)
class LoggerConfig:
    """Config for logging. A key that is not set uses the value shown here."""

    enabled: bool = True
    # Minimum level for every log file and the console, debug.log included
    log_level: str = "INFO"
    # Relative to the data folder
    log_dir: str = "logs"
    # The logs that get a file of their own (names in ALL_TARGETS); None = all of them
    log_targets: Optional[list] = None
    # debug.log and error.log collect the lines of every log
    log_debug: bool = True
    log_error: bool = True
    # Also print to the console (journalctl -u daas), except these logs
    log_console: bool = True
    log_console_exclude: list = field(default_factory=lambda: ["db"])
    log_hypercorn: bool = False
    # What the viewer page in the browser logs (sent to its JavaScript)
    log_web_enabled: bool = True
    log_web_resize: bool = False
    log_web_tunnel: bool = False
    log_web_client: bool = True
    log_web_watcher: bool = True
    log_web_switcher: bool = False
    log_web_summary: bool = True
    # The format of a line
    log_prefix: str = "%(asctime)s-%(levelname)1.1s-%(name)-9.9s [%(request_id)s]:"
    log_message: str = "%(message)s"
    log_details: str = ""
    log_date: str = "%H:%M:%S"
    log_encode: str = "utf-8"
    console_target: str = "console"
    debug_target: str = "debug"
    error_target: str = "error"


def logger_config_from_section(section: dict) -> LoggerConfig:
    """The LoggerConfig of the [log] table of logging.toml.

    An older logging.toml switched every log on or off with its own key
    (log_db = true, ...): those keys become the list of logs."""
    values = dict(section)
    flags = [key for key in LOG_SWITCHES if key in values]
    if flags and "log_targets" not in values:
        values["log_targets"] = [
            LOG_SWITCHES[key].value for key in LOG_SWITCHES if values.get(key, False)
        ]
    for key in flags:
        values.pop(key)
    return LoggerConfig(**values)


class QwebLogManager:
    """Manages loggers"""

    def __init__(self, cfg: LoggerConfig):
        self.cfg = cfg
        self.console_target = self.cfg.console_target
        self.debug_target = self.cfg.debug_target
        self.error_target = self.cfg.error_target
        self.default_formatter = "defaultFormatter"
        self.version: int = 1
        self.formatters: dict = {}
        self.handlers: dict = {}
        self.loggers: dict = {}
        self.root_loggers: dict = {}
        self.all_loggers: dict = {}
        self.dict_conf: dict = {}

    def __repr__(self) -> str:
        result = (
            f"{self.__class__.__qualname__}("
            f"loggers={len(self.loggers)},"
            f"handlers={len(self.handlers)},"
            f"formatters={len(self.formatters)}"
            ")"
        )
        return result

    def initialize_logging(self) -> bool:
        """Initialize logging"""
        self._ensure_folders()
        self._configure_hypercorn()
        self._create_logger_config(
            self._create_formatter_list(), self._create_target_list()
        )
        ret = self._apply_config()
        self.logger = logging.getLogger(LogTarget.SYS.value)
        self._log_info("Initialized logging")
        return ret

    def _create_formatter_list(self) -> list[str]:
        result = [self.default_formatter]
        return result

    def _create_target_list(self) -> list[str]:
        if self.cfg.log_targets is None:
            return list(ALL_TARGETS)
        unknown = [name for name in self.cfg.log_targets if name not in ALL_TARGETS]
        if unknown:
            raise ValueError(f"Unknown log names in log_targets: {unknown}")
        return list(self.cfg.log_targets)

    def _ensure_folders(self):
        if os.path.exists(self.cfg.log_dir) is False:
            os.makedirs(self.cfg.log_dir)

    def _configure_hypercorn(self):
        if self.cfg.log_hypercorn is False:
            logging.getLogger("hypercorn.access").disabled = True

    def _create_logger_config(
        self,
        formatters: list[str],
        targets: list[str],
    ) -> dict:
        result = {}
        stream_targets = [self.console_target]
        file_targets = [self.debug_target, self.error_target]
        file_targets.extend(targets)
        self.formatters = self._initialize_formatters(formatters)
        self.handlers = self._initialize_handlers(
            self.default_formatter, stream_targets, file_targets
        )
        self.loggers = self._initialize_loggers(targets)
        result["version"] = self.version
        result["filters"] = {
            REQUEST_ID_FILTER: {"()": "app.qweb.logging.request_id.RequestIdLogFilter"}
        }
        result["formatters"] = self.formatters
        result["handlers"] = self.handlers
        result["loggers"] = self.loggers
        self.root_loggers = self._configure_root_handlers(result, targets)
        self.all_loggers = self._configure_log_handlers(result, targets)
        self.dict_conf = result
        return self.dict_conf

    def _apply_config(self) -> bool:
        logging.config.dictConfig(self.dict_conf)
        self.logger = logging.getLogger(self.console_target)
        return True

    def _log_info(self, msg: str):
        self.logger.info(msg)

    def _initialize_handlers(
        self, formatter: str, stream_targets: list[str], file_targets: list[str]
    ) -> dict:
        handlers = {}
        for handler in stream_targets:
            name, conf = self._create_handler(handler, formatter, False)
            handlers[name] = conf
        for handler in file_targets:
            name, conf = self._create_handler(handler, formatter, True)
            handlers[name] = conf
        return handlers

    def _initialize_formatters(self, formatter_names: list[str]):
        log_format = self._create_logformat()
        formatter = self._create_formatter(log_format)
        formatters = {}
        for name in formatter_names:
            formatters[name] = formatter
        return formatters

    def _initialize_loggers(self, config_targets: list[str]) -> dict:
        rootname, rootlog = self._create_logger("")
        loggers = {rootname: rootlog}

        for target in config_targets:
            name, conf = self._create_logger(target)
            loggers[name] = conf
        return loggers

    def _configure_root_handlers(self, result: dict, config_targets: list[str]) -> dict:
        root_handlers = result["loggers"][""]["handlers"]
        if self.cfg.log_debug:
            root_handlers.append(f"{self.debug_target}.file")
        if self.cfg.log_error:
            root_handlers.append(f"{self.error_target}.file")
        if self.cfg.log_console:
            root_handlers.append(self.console_target)
            for target in config_targets:
                if target not in self.cfg.log_console_exclude:
                    target_handlers = result["loggers"][target]["handlers"]
                    target_handlers.append(self.console_target)
                    result["loggers"][target]["handlers"] = target_handlers
        result["loggers"][""]["handlers"] = root_handlers
        return root_handlers

    def _configure_log_handlers(self, result: dict, config_targets: list[str]) -> dict:
        for target in config_targets:
            target_handlers = result["loggers"][target]["handlers"]
            target_handlers.append(f"{target}.file")
            if self.cfg.log_debug:
                target_handlers.append(f"{self.debug_target}.file")
            if self.cfg.log_error:
                target_handlers.append(f"{self.error_target}.file")
            result["loggers"][target]["handlers"] = target_handlers
        return result["loggers"]

    def _create_handler(self, name: str, formatter: str, is_file: bool):
        outname = name
        handler_cls = "logging.StreamHandler"
        level = self.cfg.log_level
        if name == self.error_target:
            level = "ERROR"
        elif name == self.debug_target:
            level = "DEBUG"
        if is_file:
            handler_cls = "logging.FileHandler"
            outname = f"{name}.file"
        obj = {
            "level": level,
            "class": handler_cls,
            "formatter": formatter,
            # Sets %(request_id)s for the log format
            "filters": [REQUEST_ID_FILTER],
        }
        if is_file:
            obj["filename"] = f"{self.cfg.log_dir}/{name}.log"
            obj["encoding"] = self.cfg.log_encode
        return outname, obj

    def _create_logger(self, name: str):
        outname = name
        propagate = False
        if name == "":
            propagate = True
        obj = {
            "handlers": [],
            "level": self.cfg.log_level,
            "propagate": propagate,
        }
        return outname, obj

    def _create_formatter(self, log_format: str):
        return {
            "format": log_format,
            "datefmt": self.cfg.log_date,
        }

    def _create_logformat(self):
        return f"{self.cfg.log_prefix} {self.cfg.log_message} {self.cfg.log_details}"
