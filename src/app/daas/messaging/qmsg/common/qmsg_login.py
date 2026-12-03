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
from dataclasses import dataclass
from typing import Mapping, Optional

ENV_USER = "DAAS_BROKER_USER"
ENV_PASSWORD = "DAAS_BROKER_PASSWORD"
ENV_QUEUE = "DAAS_BROKER_QUEUE"

HEARTBEAT_EXCHANGE = "heartbeat"
# Replies of the agents go through this exchange and not through the default exchange: the default
# exchange reaches every queue by name, so write access to it would allow commands to any desktop.
REPLIES_EXCHANGE = "replies"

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
