"""Qweb config"""

import os
from dataclasses import dataclass, field
from typing import Any
from app.qweb.common.tomlfile import read_toml_with_local

DEFAULT_PORT = 5000
DEFAULT_HOST = "0.0.0.0"
DEFAULT_EXT_PORT = 443
DEFAULT_EXT_HOST = "cluster.daas-design.de"
DEFAULT_EXT_PROTO = "https"
DEFAULT_DEBUG = True
DEFAULT_TESTING = True
DEFAULT_TIMINGS = True
DEFAULT_ARGS = True
DEFAULT_EXCEPTIONS = True
DEFAULT_RECURSIONS = 3000
DEFAULT_DATA_PATH = "data"
DEFAULT_CERTFILE = "data/keys/cert.pem"
DEFAULT_KEYFILE = "data/keys/key.pem"


@dataclass
class BlueprintHandlerConfig:
    """Quart service config parameters"""

    enable_debugging: bool
    enable_testing: bool
    enable_timings: bool
    enable_exceptions_echo: bool
    enable_args_echo: bool
    recursion_limit: int


@dataclass
class QwebSysConfig:
    """Qweb system parameters"""

    root_path: str
    data_path: str


@dataclass
class QuartConfig:
    """Quart config parameters"""

    root_path: str
    config_folder: str
    webroot_folder: str
    static_folder: str
    template_folder: str


@dataclass
class QuartRunConfig:
    """Quart run config parameters"""

    port: int
    host: str
    debug: bool


@dataclass
class QuartProcessorConfig:
    """Quart processor config parameters"""

    hostproto: str
    hostip: str
    hostport: int


@dataclass
class CorsConfig:
    """Cors config parameters"""

    enabled: bool
    allow_origin: list[str]
    allow_headers: list[str]
    allow_methods: list[str]
    allow_credentials: bool


@dataclass
class SslConfig:
    """Ssl config parameters"""

    enabled: bool
    certfile: str
    keyfile: str


@dataclass
class QwebConfig:
    """Qweb config parameters"""

    sys: QwebSysConfig
    quart: QuartConfig
    handler: BlueprintHandlerConfig
    run: QuartRunConfig
    cors: CorsConfig
    proc: QuartProcessorConfig
    ssl: SslConfig


@dataclass
class QwebRemoteAuthenticatorConfig:
    """How the backend reaches the auth service (the Java backend)"""

    url: str = "http://127.0.0.1:8080"
    clientid: str = ""
    scope: str = "admin"
    username: str = ""
    password: str = ""


@dataclass
class QwebAuthenticatorConfig:
    """Qweb auth config parameters"""

    remote: QwebRemoteAuthenticatorConfig = field(
        default_factory=QwebRemoteAuthenticatorConfig
    )
    # Check the TLS certificate of the auth service (only matters for https)
    enable_verify_tls: bool = True
    # Log requests to the auth service and every ownership check
    enable_logging: bool = False


def config_from_section(cls, section: dict, retired: tuple = ()):
    """`cls(**section)` without the retired keys (written by older installers); a key
    that never existed is still an error, so a typo does not go unnoticed"""
    return cls(**{k: v for k, v in section.items() if k not in retired})


# Keys of earlier versions of auth.toml. They are ignored (a config/local/auth.toml written by an
# older installer still has some of them), and the section [auth.local] is gone with the local mode.
RETIRED_AUTH_KEYS = (
    "authenticator_type",
    "enable_auth_user",
    "enable_auth_token",
    "enable_auth_endpoint",
    "enable_entity_verification",
    "enable_log_entity_verification",
    "enable_log_requests",
    "enable_log_results",
    "local",
)


def auth_config_from_section(section: dict) -> QwebAuthenticatorConfig:
    """The auth config of the [auth] table of auth.toml; retired keys are skipped"""
    values = {k: v for k, v in section.items() if k not in RETIRED_AUTH_KEYS}
    remote = QwebRemoteAuthenticatorConfig(**values.pop("remote", {}))
    return QwebAuthenticatorConfig(remote=remote, **values)


class ConfigReader:
    """Provides config"""

    cfg_qweb: QwebConfig
    cfg_auth: QwebAuthenticatorConfig

    def __init__(self, qwebfile: str = "", authfile: str = ""):
        if qwebfile != "":
            self.cfg_qweb = self.create_qweb_config_toml(qwebfile)
        else:
            self.cfg_qweb = self.create_qweb_config_defaults()
        if authfile != "":
            self.cfg_auth = self.create_auth_config_toml(authfile)
        else:
            self.cfg_auth = self.create_auth_config_defaults()

    def create_qweb_config_toml(self, file: str):
        """Creates qweb config from file"""
        conf = self._read_toml(file)
        sys = QwebSysConfig(**conf["sys"], root_path=os.getcwd())
        ssl = SslConfig(**conf["ssl"])
        if ssl.keyfile.startswith("/") is False:
            ssl.keyfile = f"{sys.data_path}/{ssl.keyfile}"
        if ssl.certfile.startswith("/") is False:
            ssl.certfile = f"{sys.data_path}/{ssl.certfile}"
        return QwebConfig(
            sys=sys,
            cors=CorsConfig(**conf["cors"]),
            handler=BlueprintHandlerConfig(**conf["handler"]),
            run=QuartRunConfig(**conf["run"]),
            quart=QuartConfig(**conf["quart"], root_path=sys.root_path),
            proc=QuartProcessorConfig(**conf["template_args"]),
            ssl=ssl,
        )

    def create_auth_config_toml(self, file: str):
        """Creates auth config from file"""
        return auth_config_from_section(self._read_toml(file)["auth"])

    def create_qweb_config_defaults(self):
        """Provides default config"""
        return QwebConfig(
            cors=CorsConfig(
                enabled=True,
                allow_origin=["*"],
                allow_headers=["*"],
                allow_methods=["*"],
                allow_credentials=False,
            ),
            sys=QwebSysConfig(
                root_path=os.getcwd(),
                data_path=DEFAULT_DATA_PATH,
            ),
            handler=BlueprintHandlerConfig(
                enable_debugging=DEFAULT_DEBUG,
                enable_testing=DEFAULT_TESTING,
                enable_timings=DEFAULT_TIMINGS,
                enable_args_echo=DEFAULT_ARGS,
                enable_exceptions_echo=DEFAULT_EXCEPTIONS,
                recursion_limit=DEFAULT_RECURSIONS,
            ),
            run=QuartRunConfig(
                debug=DEFAULT_DEBUG,
                host=DEFAULT_HOST,
                port=DEFAULT_PORT,
            ),
            proc=QuartProcessorConfig(
                hostproto=DEFAULT_EXT_PROTO,
                hostip=DEFAULT_EXT_HOST,
                hostport=DEFAULT_EXT_PORT,
            ),
            quart=QuartConfig(
                root_path=os.getcwd(),
                config_folder="config",
                webroot_folder=f"{DEFAULT_DATA_PATH}/webroot",
                template_folder=f"{DEFAULT_DATA_PATH}/webroot/templates",
                static_folder=f"{DEFAULT_DATA_PATH}/webroot/static",
            ),
            ssl=SslConfig(
                enabled=True,
                certfile=DEFAULT_CERTFILE,
                keyfile=DEFAULT_KEYFILE,
            ),
        )

    def create_auth_config_defaults(self):
        """Provides default auth config"""
        return QwebAuthenticatorConfig()

    def _read_toml(self, file: str) -> dict[str, Any]:
        """Creates config from file"""
        return read_toml_with_local(file)
