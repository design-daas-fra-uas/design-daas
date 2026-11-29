"""Limit Tasks"""

from dataclasses import asdict
from enum import Enum
from app.daas.common.model import RessourceInfo
from app.qweb.common.common import TaskArgs
from app.kernel.results import QwebResult
from app.daas.common.ctx import get_request_object_optional, logged_task
from app.kernel.results import bad_request, ok
from app.daas.services import get_services


class LimitTask(Enum):
    """Limit tasktype"""

    LIMIT_GET = "LIMIT_GET"
    LIMIT_PUT = "LIMIT_PUT"
    LIMIT_REMOVE = "LIMIT_REMOVE"
    LIMIT_LIST = "LIMIT_LIST"


@logged_task
async def limit_get(args: TaskArgs) -> QwebResult:
    """Returns specified limit"""
    entity = get_request_object_optional(args.ctx, "entity", RessourceInfo)
    if entity is not None:
        return ok(asdict(entity))
    return bad_request("No limit found")


@logged_task
async def limit_put(args: TaskArgs) -> QwebResult:
    """Stores limit for user"""
    reqargs = args.req.request_context.request_args
    entity = RessourceInfo(
        reqargs["id_owner"],
        reqargs["vm_max"],
        reqargs["container_max"],
        reqargs["obj_max"],
        reqargs["cpu_max"],
        reqargs["mem_max"],
        reqargs["dsk_max"],
    )
    limiter = get_services().limits
    await limiter.put_user_limit(reqargs["id_owner"], entity)
    return ok()


@logged_task
async def limit_remove(args: TaskArgs) -> QwebResult:
    """Removes limit for user"""
    entity = get_request_object_optional(args.ctx, "entity", RessourceInfo)
    limiter = get_services().limits
    if entity is not None:
        await limiter.remove_user_limit(entity.id_owner)
    return ok()


@logged_task
async def limit_list(args: TaskArgs) -> QwebResult:
    """Lists limits for user"""
    entity = get_request_object_optional(args.ctx, "entity", list)
    if isinstance(entity, list):
        return ok(entity)
    return bad_request("Result has invalid type (list)")
