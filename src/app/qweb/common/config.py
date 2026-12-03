"""Qweb config"""

import os
import re
from dataclasses import dataclass, field
from typing import Any, Optional
from urllib.parse import urlsplit
from app.qweb.common.tomlfile import read_toml_with_local

# Where the backend is reached from outside (behind nginx) when qweb.toml does not say
DEFAULT_PUBLIC_URL = "https://pve.cluster.local"


def split_public_url(url: str) -> tuple[str, str, int]:
    """'https://host:8443' -> ('https', 'host', 8443); the port defaults to 443 / 80"""
    parts = urlsplit(url)
    proto = parts.scheme or "https"
    return proto, parts.hostname or "", parts.port or (443 if proto == "https" else 80)


def default_cors_origins(public_url: str) -> list:
    """Any page of the host of the public URL (the frontend is on another port)"""
    proto, host, _ = split_public_url(public_url)
    return [re.compile(rf"^{proto}://{re.escape(host)}(:\d+)?$")]


# The viewer page runs in a sandboxed iframe without its own origin; its requests come from "null".
# Every route that page calls needs the viewer token, which the page itself gets with its one-time
# ticket, so allowing this origin gives nothing to a page that does not have the token.
SANDBOX_ORIGIN = "null"


def cors_origins(allow_origin: Optional[list], public_url: str) -> list:
    """The origins that may call the backend from a browser: the configured ones (default: any
    page of the host of the public URL) and the sandboxed viewer page"""
    return [*(allow_origin or default_cors_origins(public_url)), SANDBOX_ORIGIN]


@dataclass
class BlueprintHandlerConfig:
    """Quart service config parameters"""

    # Error traces in the log (never in the answer, see exceptions_echo)
    enable_debugging: bool = False
    # Registers the TestPlugin and its /test/* routes
    enable_testing: bool = False
    enable_timings: bool = False
    # Echo exceptions / request args in API responses (needs enable_debugging)
    enable_exceptions_echo: bool = False
    enable_args_echo: bool = False
    recursion_limit: int = 10000


@dataclass
class QwebSysConfig:
    """Qweb system parameters"""

    root_path: str = field(default_factory=os.getcwd)
    # Runtime data folder, relative to src/
    data_path: str = "data"
    # Public URL of the backend (behind nginx), used in the viewer pages and links
    public_url: str = DEFAULT_PUBLIC_URL


@dataclass
class QuartConfig:
    """Quart config parameters"""

    root_path: str = field(default_factory=os.getcwd)
    config_folder: str = "config"
    webroot_folder: str = "app/webroot"
    static_folder: str = "app/webroot/static"
    template_folder: str = "app/webroot/templates"


@dataclass
class QuartRunConfig:
    """Quart run config parameters"""

    # nginx proxies to this address
    port: int = 5000
    host: str = "127.0.0.1"
    debug: bool = False


@dataclass
class QuartProcessorConfig:
    """Quart processor config parameters: the public URL as the viewer templates need it"""

    hostproto: str = "https"
    hostip: str = "pve.cluster.local"
    hostport: int = 443

    @classmethod
    def from_url(cls, url: str) -> "QuartProcessorConfig":
        proto, host, port = split_public_url(url)
        return cls(hostproto=proto, hostip=host, hostport=port)


@dataclass
class CorsConfig:
    """Cors config parameters"""

    enabled: bool = True
    # The origins (frontend URLs) that may call the backend from a browser. Not set:
    # any page of the host in sys.public_url (the frontend is on another port)
    allow_origin: Optional[list] = None
    allow_headers: list[str] = field(default_factory=lambda: ["*"])
    allow_methods: list[str] = field(default_factory=lambda: ["*"])
    allow_credentials: bool = False


@dataclass
class SslConfig:
    """Ssl config parameters"""

    enabled: bool = True
    # Relative to the data folder
    certfile: str = "keys/cert.pem"
    keyfile: str = "keys/key.pem"


@dataclass
class QwebConfig:
    """Qweb config parameters"""

    sys: QwebSysConfig = field(default_factory=QwebSysConfig)
    quart: QuartConfig = field(default_factory=QuartConfig)
    handler: BlueprintHandlerConfig = field(default_factory=BlueprintHandlerConfig)
    run: QuartRunConfig = field(default_factory=QuartRunConfig)
    cors: CorsConfig = field(default_factory=CorsConfig)
    proc: QuartProcessorConfig = field(default_factory=QuartProcessorConfig)
    ssl: SslConfig = field(default_factory=SslConfig)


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
        sys_section = dict(conf.get("sys", {}))
        # Older files gave the public URL as protocol, host and port in [template_args]
        legacy = conf.get("template_args")
        if legacy and "public_url" not in sys_section:
            sys_section["public_url"] = (
                f"{legacy['hostproto']}://{legacy['hostip']}:{legacy['hostport']}"
            )
        sys = QwebSysConfig(**sys_section)
        ssl = SslConfig(**conf.get("ssl", {}))
        if ssl.keyfile.startswith("/") is False:
            ssl.keyfile = f"{sys.data_path}/{ssl.keyfile}"
        if ssl.certfile.startswith("/") is False:
            ssl.certfile = f"{sys.data_path}/{ssl.certfile}"
        cors = CorsConfig(**conf.get("cors", {}))
        cors.allow_origin = cors.allow_origin or default_cors_origins(sys.public_url)
        return QwebConfig(
            sys=sys,
            cors=cors,
            handler=BlueprintHandlerConfig(**conf.get("handler", {})),
            run=QuartRunConfig(**conf.get("run", {})),
            quart=QuartConfig(**conf.get("quart", {})),
            proc=QuartProcessorConfig.from_url(sys.public_url),
            ssl=ssl,
        )

    def create_auth_config_toml(self, file: str):
        """Creates auth config from file"""
        return auth_config_from_section(self._read_toml(file)["auth"])

    def create_qweb_config_defaults(self):
        """Provides default config"""
        return QwebConfig()

    def create_auth_config_defaults(self):
        """Provides default auth config"""
        return QwebAuthenticatorConfig()

    def _read_toml(self, file: str) -> dict[str, Any]:
        """Creates config from file"""
        return read_toml_with_local(file)
