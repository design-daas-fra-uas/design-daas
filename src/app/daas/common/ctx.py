"""CTX helpers"""

import functools
from typing import Optional, Type, TypeVar

from app.daas.ports.hypervisor import HypervisorResponse
from app.qweb.auth.auth_qweb import QwebUser
from app.qweb.blueprints.blueprint_info import BlueprintInfo
from app.kernel.logging import LogTarget, Loggable
from app.qweb.processing.processor import ObjectNotFoundError, ProcessorRequest
from app.kernel.results import QwebResult
from app.qweb.service.service_context import QwebProcessorContexts
from app.kernel.results import bad_request, ok, server_error
from app.daas.services import get_services

T = TypeVar("T")
log = Loggable(LogTarget.ANY)


def get_backend_component(
    ctx: QwebProcessorContexts, name: str, ret_type: Type[T]
) -> T:
    backend = ctx.backends.get(name)
    if backend is not None and backend.component is not None:
        if isinstance(backend.component, ret_type):
            return backend.component
    raise TypeError(f"Backend has invalid type: {name} -> {ret_type}")


def get_request_object(ctx: QwebProcessorContexts, name: str, ret_type: Type[T]) -> T:
    req_objects = ctx.objects.objects
    if name in req_objects:
        entity = req_objects[name]
        if isinstance(entity, ret_type):
            return entity
        raise TypeError(f"LayerObject has invalid type: {name} {type(entity)}")
    raise ObjectNotFoundError(f"{ret_type.__name__} '{name}' not found")


def get_request_object_optional(
    ctx: QwebProcessorContexts, name: str, ret_type: Type[T]
) -> Optional[T]:
    req_objects = ctx.objects.objects
    if name in req_objects:
        entity = req_objects[name]
        if isinstance(entity, ret_type):
            return entity
        raise TypeError(f"LayerObject has invalid type: {name} {type(entity)}")
    return None


async def create_response_by_data_attribute(
    data: dict, response: Optional[HypervisorResponse], include_data: bool = True
) -> QwebResult:
    if response is not None:
        if response.status != 200:
            return await create_response_by_http(response, data, include_data)
    if "data" in data:
        if include_data:
            return ok(data)
        return ok()
    return server_error("No data in api response")


async def create_response_by_data_length(
    data: dict, include_data: bool = True
) -> QwebResult:
    if len(data) > 0:
        if include_data:
            return ok(data)
        return ok()
    return server_error("No data elements in api response")


async def create_response_by_exitstatus(
    data: dict, response: Optional[HypervisorResponse], include_data: bool = True
) -> QwebResult:
    if response is not None:
        if response.status != 200:
            return await create_response_by_http(response, data, include_data)
    if "exitstatus" in data:
        if data["exitstatus"] == "OK":
            if include_data:
                return ok(data)
            return ok({})
        return bad_request(data["exitstatus"])
    return server_error("No exitstatus in api response")


async def create_response_by_http(
    response: HypervisorResponse, data: dict, include_data: bool = True
) -> QwebResult:
    if response.status == 200:
        if include_data:
            return ok(data)
        return ok({})
    return QwebResult(response.status, {}, 2, f"{response.reason}")


async def create_response_url_stop(stopped: bool) -> QwebResult:
    if stopped:
        return ok(response_url="-")
    return bad_request("Not stopped")


async def create_response_url_start(connect: bool, id_instance: str) -> QwebResult:

    dbase = await get_services().database()
    inst = await dbase.get_instance_by_id(id_instance)
    if connect:
        if inst is not None and inst.id_con is not None:
            con = await dbase.get_guacamole_connection(inst.id_con)
            if con is not None:
                return ok(response_url=con.viewer_url, id_instance=inst.id)
        return bad_request("instance or connection missing")
    # Without a viewer the instance id is the only handle to stop it later.
    return ok(id_instance=id_instance)


async def remove_args(args: dict, exclude_params: list[str]) -> dict:
    for param in exclude_params:
        if param in args:
            args.pop(param)
    return args


def log_task_arguments(
    ctx: QwebProcessorContexts,
    req: ProcessorRequest,
    info: BlueprintInfo,
    user: QwebUser,
):
    msg = f"TaskArgs({ctx}, {req}, {info}, {user})"
    log._log_debug(msg)


def logged_task(task):
    """Decorator of a task function: logs its arguments (at debug level) before it runs"""

    @functools.wraps(task)
    async def wrapper(args):
        log_task_arguments(args.ctx, args.req, args.info, args.user)
        return await task(args)

    return wrapper
