"""Common Blueprint definitions"""

from dataclasses import dataclass, field
from enum import Enum
from typing import Callable, Optional

from app.qweb.processing.processor import (
    ApiProcessorAction,
    FileProcessorAction,
    ProcessorType,
    TemplateProcessorAction,
    WebsocketProcessorAction,
)

# Every type a permission_type function can return (see BlueprintInfo)
PERMISSION_TYPES = ("vm", "container")


class ConcurrencyMode(Enum):
    """File action"""

    NONE = 1
    CTX_AND_AUTH = 2
    AUTH_AND_PROC = 3


class AuthenticationMode(Enum):
    """File action"""

    NONE = 0
    TOKEN = 1
    USER = 2
    ALL = 3


@dataclass
class BlueprintInfo:
    """Blueprint info"""

    endpoint_id: int
    # Endpoint name of the route (unique per blueprint, used by url_for)
    name: str
    url: str
    methods: list[str]
    auth_params: AuthenticationMode
    conc_params: ConcurrencyMode
    processor_action: (
        FileProcessorAction
        | TemplateProcessorAction
        | ApiProcessorAction
        | WebsocketProcessorAction
    )
    processor: ProcessorType
    processor_task: str = ""
    content_type: str = "text/html"
    # What the route does (the docstring of the route)
    description: str = ""
    override_target: str = ""
    websocket_request: bool = False
    static_args: dict = field(default_factory=lambda: {})
    request_args_mandatory: list = field(default_factory=lambda: [])
    request_args_optional: list = field(default_factory=lambda: [])
    request_args_common: list = field(default_factory=lambda: [])
    request_args_query: list = field(default_factory=lambda: [])
    request_args_file: list = field(default_factory=lambda: [])
    backends: list = field(default_factory=lambda: [])
    objects: list = field(default_factory=lambda: [])
    # Only users with the role "admin" (from the auth service) may call it
    admin_only: bool = False
    # Changes or deletes the objects it loads: on system objects (owner 0,
    # shared by all users, e.g. templates) only admins may call it
    protect_system_objects: bool = False
    # Returns the type of object the request creates ("vm", "container") from
    # its request args and loaded objects. If set, the endpoint permission is
    # also checked for "<name>_<type>", so rules can tell VMs and containers
    # apart although both use the same route.
    permission_type: Optional[Callable[[dict, dict], str]] = None

    def __repr__(self):
        return (
            f"{self.__class__.__qualname__}" f"(id={self.endpoint_id},name={self.name})"
        )

    def permission_names(self) -> list[tuple[str, str]]:
        """
        The names (with a description) the auth service may be asked for
        about this route: none if the route has no endpoint check, else its
        name and, with permission_type, "<name>_<type>" for every type.
        """
        if self.auth_params != AuthenticationMode.ALL:
            return []
        result = [(self.name, self.description)]
        if self.permission_type is not None:
            for obj_type in PERMISSION_TYPES:
                result.append(
                    (f"{self.name}_{obj_type}", f"{self.description} ({obj_type})")
                )
        return result


def api_route(**fields) -> BlueprintInfo:
    """A JSON api route: the settings nearly all of them share are the defaults.

    Defaults (give a field to change it): POST, every check on (`AuthenticationMode.ALL`),
    `ConcurrencyMode.CTX_AND_AUTH`, processor API with JSON answer, content type
    application/json, and the request args `counter` and `timestamp`.
    Everything else is a field of `BlueprintInfo`, under the same name.
    """
    settings = {
        "methods": ["POST"],
        "auth_params": AuthenticationMode.ALL,
        "conc_params": ConcurrencyMode.CTX_AND_AUTH,
        "processor": ProcessorType.API,
        "processor_action": ApiProcessorAction.JSON,
        "content_type": "application/json",
        "request_args_common": ["counter", "timestamp"],
    }
    settings.update(fields)
    return BlueprintInfo(**settings)
