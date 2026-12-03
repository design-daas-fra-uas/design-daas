"""Auth tasks"""

from enum import Enum

from app.kernel.results import QwebResult, ok
from app.qweb.common.common import TaskArgs


class AuthTask(Enum):
    """Auth tasktype"""

    WHOAMI = "AUTH_WHOAMI"


async def whoami(args: TaskArgs) -> QwebResult:
    """The logged-in user, as the backend knows them. It does nothing else, so what it costs is
    the cost of checking the login (tools/bench.py measures it)."""
    return ok({"user_id": args.user.id_user, "role": args.user.role})
