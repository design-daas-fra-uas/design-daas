"""The broker login of one instance.

Every container instance connects to the RabbitMQ broker with a login of its own. The login can
only read ONE queue (a name nobody can guess) and publish only replies and heartbeats, so a
compromised desktop cannot read the commands of another desktop or send commands to it.

The backend and the agent both import this module; it uses only the standard library, because the
agent runs inside the instance.

The login is derived from a secret key of the backend and the name of the container, so the backend
needs no database column for it and can rebuild it after a restart.
"""

import hashlib
import hmac
import os
import re
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Mapping, Optional

ENV_USER = "DAAS_BROKER_USER"
ENV_PASSWORD = "DAAS_BROKER_PASSWORD"
ENV_QUEUE = "DAAS_BROKER_QUEUE"

HEARTBEAT_EXCHANGE = "heartbeat"
# Replies of the agents go through this exchange and not through the default exchange: the default
# exchange reaches every queue by name, so write access to it would allow commands to any desktop.
REPLIES_EXCHANGE = "replies"

# A virtual machine cannot be given environment variables: the backend writes the login into this
# file next to the agent's code once the machine is up (`<agent folder>/broker.env`, i.e.
# /root/daas/broker.env on Linux and C:/Users/root/daas/broker.env on Windows).
LOGIN_FILE_NAME = "broker.env"
AGENT_FOLDER = Path(__file__).resolve().parents[2]
# An agent that finds no login waits this long for the file before it uses the broker's default
# login (backends and machines of earlier versions work without a login)
LOGIN_WAIT_SECONDS = 15

BACKEND_USER = "daas-backend"
USER_PREFIX = "inst-"
# A queue nobody uses for this long is deleted by the broker (a stopped instance leaves nothing)
QUEUE_UNUSED_MS = 24 * 60 * 60 * 1000


@dataclass(frozen=True)
class BrokerLogin:
    """User, password and the one queue of an instance"""

    user: str
    password: str
    queue: str

    def env(self) -> dict[str, str]:
        """The environment variables that give the login to the agent"""
        return {
            ENV_USER: self.user,
            ENV_PASSWORD: self.password,
            ENV_QUEUE: self.queue,
        }

    def permissions(self) -> dict[str, str]:
        """What the broker lets this login do (regular expressions on names): nothing is
        configured, only replies and heartbeats are published, only its own queue is read
        """
        return {
            "configure": "^$",
            "write": f"^({REPLIES_EXCHANGE}|{HEARTBEAT_EXCHANGE})$",
            "read": f"^{re.escape(self.queue)}$",
        }


def login_from_env(
    environ: Optional[Mapping[str, str]] = None,
) -> Optional[BrokerLogin]:
    """The login the agent was started with, or None (then it uses the broker's default login
    and the queue named after its address, as instances of older images do)"""
    env = os.environ if environ is None else environ
    user, password, queue = (
        env.get(k, "") for k in (ENV_USER, ENV_PASSWORD, ENV_QUEUE)
    )
    if not (user and password and queue):
        return None
    return BrokerLogin(user, password, queue)


def login_file_text(login: BrokerLogin) -> str:
    """The content of the login file: one NAME=value line per variable"""
    return "".join(f"{name}={value}\n" for name, value in login.env().items())


def login_from_file(path: Optional[Path] = None) -> Optional[BrokerLogin]:
    """The login in the login file next to the agent, or None when there is none (yet)"""
    try:
        text = (path or AGENT_FOLDER / LOGIN_FILE_NAME).read_text(encoding="ascii")
    except (OSError, UnicodeDecodeError):
        return None
    values = dict(
        line.split("=", 1)
        for line in text.splitlines()
        if "=" in line and line[0] != "#"
    )
    return login_from_env(values)


def current_login() -> Optional[BrokerLogin]:
    """The login of this agent: its environment first, else the login file"""
    return login_from_env() or login_from_file()


def wait_for_login(
    seconds: float = LOGIN_WAIT_SECONDS,
    find: Callable[[], Optional[BrokerLogin]] = current_login,
    sleep: Callable[[float], None] = time.sleep,
) -> Optional[BrokerLogin]:
    """The login of this agent; waits up to `seconds` for the backend to deliver one"""
    waited = 0.0
    login = find()
    while login is None and waited < seconds:
        sleep(1.0)
        waited += 1.0
        login = find()
    return login


# After this many refused sign-ins in a row the agent stops using that login (it was removed, or
# its password is not the backend's any more, e.g. after the switches were turned off again)
MAX_REFUSALS = 3


class LoginSource:
    """The login an agent uses now: what `current_login` finds, except a login that the broker
    keeps refusing. A refused login is not tried again until the login changes; the agent then
    uses the broker's default login, as agents without a login do."""

    def __init__(self) -> None:
        self._refused: Optional[BrokerLogin] = None
        self._count = 0

    def get(self) -> Optional[BrokerLogin]:
        """The login to use now"""
        login = current_login()
        return None if login is not None and login == self._refused else login

    def wait(self) -> Optional[BrokerLogin]:
        """Same, the first time: waits a moment for the backend to deliver a login"""
        return wait_for_login(find=self.get)

    def refused(self, login: Optional[BrokerLogin]) -> None:
        """The broker refused to sign `login` in"""
        if login is None:
            return
        self._count += 1
        if self._count >= MAX_REFUSALS:
            self._refused, self._count = login, 0

    def accepted(self) -> None:
        """The sign-in worked"""
        self._count = 0


def derive_backend_login(key: bytes) -> BrokerLogin:
    """The account of the backend itself (not an instance; it has no queue). It lets the
    backend work after the broker's default login `guest` is removed."""
    digest = hmac.new(key, b"password:backend", hashlib.sha256)
    return BrokerLogin(BACKEND_USER, digest.hexdigest()[:48], "")


def derive_login(key: bytes, name: str) -> BrokerLogin:
    """The login of the container `name`, from the secret key of the backend"""

    def part(what: str, size: int) -> str:
        digest = hmac.new(key, f"{what}:{name}".encode(), hashlib.sha256)
        return digest.hexdigest()[:size]

    return BrokerLogin(
        user=USER_PREFIX + part("user", 16),
        password=part("password", 48),
        queue="q." + part("queue", 32),
    )
