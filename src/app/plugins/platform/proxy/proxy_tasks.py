"""Proxy Tasks"""

from dataclasses import asdict, dataclass
from datetime import timedelta
from enum import Enum
from app.daas.common.model import GuacamoleConnection
from quart import render_template, websocket
from app.daas.common.ctx import (
    create_response_url_start,
    get_request_object,
    get_request_object_optional,
)
from app.daas.objects.config_factory import generate_viewer_page_url
from app.daas.objects.object_instance import InstanceObject
from app.daas.objects.object_container import ContainerObject
from app.daas.objects.object_machine import MachineObject
from app.daas.proxy.guacamole_proxy import (
    ResizeHandler,
    proxy_guacamole_ws,
)
from app.daas.proxy.viewer_tickets import ViewerTickets
from app.qweb.processing.processor import ObjectNotFoundError
from app.daas.proxy.jinja_params import (
    get_jinja_params_instance,
    get_jinja_params_viewer,
)
from app.qweb.common.common import TaskArgs
from app.kernel.logging import LogTarget, Loggable
from app.kernel.results import QwebResult
from app.kernel.results import bad_request, forbidden, not_found, ok
from app.daas.services import get_services


class ProxyTask(Enum):
    """Proxy processor tasktype"""

    VIEWER_TEMPLATE = "VIEWER_TEMPLATE"
    VIEWER_PAGE = "VIEWER_PAGE"
    VIEWER_SET_SCREEN = "VIEWER_SET_SCREEN"
    VIEWER_CHECK = "VIEWER_CHECK"
    VIEWER_INFO = "VIEWER_INFO"
    VIEWER_PROXY_WS = "VIEWER_PROXY_WS"
    VIEWER_CONNECT = "VIEWER_CONNECT"
    VIEWER_DISCONNECT = "VIEWER_DISCONNECT"


@dataclass
class ViewerCheckInfo:
    """Info object for check_instance"""

    available: bool
    connection: bool
    booted: bool

    def tojson(self) -> dict:
        """Convert to json"""
        return asdict(self)


# One per process: a ticket lives for a minute, so it does not need to survive a restart
VIEWER_TICKETS = ViewerTickets()


async def viewer_template(args: TaskArgs) -> QwebResult:
    """Gives the address of the viewer page of an instance, for one use. The page itself is
    served by `viewer_page`; the caller's login token only gets the ticket, the page (and the
    connection token in it) never goes through the app that asked."""

    entity = get_request_object(args.ctx, "entity", InstanceObject)
    if entity is None or entity.id_con is None:
        return not_found("No connection for the instance")
    ticket = VIEWER_TICKETS.issue(entity.id)
    return ok(
        response_url=await generate_viewer_page_url(ticket), id_instance=entity.id
    )


async def viewer_page(args: TaskArgs) -> str:
    """The viewer page for a ticket from `viewer_template`"""

    dbase = await get_services().database()
    req = args.req.request_context.request_quart
    assert req is not None
    id_instance = VIEWER_TICKETS.redeem(
        args.req.request_context.request_args.get("ticket", "")
    )
    if id_instance is None:
        raise ObjectNotFoundError("The viewer link is not valid any more")
    entity = await dbase.get_instance_by_id(id_instance)
    if entity is None or entity.id_con is None:
        raise ObjectNotFoundError("The instance is gone")
    con = await dbase.get_guacamole_connection(entity.id_con)
    assert con is not None
    params_viewer = await get_jinja_params_viewer()
    params_inst = await get_jinja_params_instance(
        entity, con.viewer_token, req.referrer
    )
    return await render_template(
        "layout-viewer.html",
        params_host=params_inst.backend_url,
        params_inst=params_inst,
        params_viewer=params_viewer,
    )


async def viewer_connect(args: TaskArgs) -> QwebResult:
    inst = get_request_object(args.ctx, "entity", InstanceObject)
    reqargs = args.req.request_context.request_args
    if isinstance(inst.app, MachineObject | ContainerObject):
        await inst.app.set_contype(reqargs["contype"])
        if await inst.connect(inst.app.viewer_contype) is not None:
            if inst is not None:
                return await create_response_url_start(True, inst.id)
            return bad_request("No instance")
        return bad_request("Not connected", 2)
    return bad_request("Invalid object type", 3)


async def viewer_disconnect(args: TaskArgs) -> QwebResult:
    inst = get_request_object(args.ctx, "entity", InstanceObject)
    if isinstance(inst.app, MachineObject | ContainerObject):
        if await inst.disconnect(True):
            return ok(response_url="-")
        return bad_request("Not disconnected")
    return bad_request("Invalid object type", 2)


async def viewer_check(args: TaskArgs) -> dict:
    """Check viewer connection"""

    dbase = await get_services().database()
    entity = get_request_object_optional(args.ctx, "entity", InstanceObject)
    if entity is not None and entity.id_con is not None:
        con = await dbase.get_guacamole_connection(entity.id_con)
        flag_available = True
        flag_booted = False
        flag_connection = False
        if con is not None:
            flag_connection = True
        if entity.booted_at > entity.created_at:
            flag_booted = True
        flag_booted = True
        info = ViewerCheckInfo(flag_available, flag_connection, flag_booted)
        return info.tojson()
    return ViewerCheckInfo(False, False, False).tojson()


async def viewer_info(args: TaskArgs) -> QwebResult:
    """Return viewer info for connection"""

    dbase = await get_services().database()
    reqargs = args.req.request_context.request_args
    entity = get_request_object_optional(args.ctx, "entity", InstanceObject)
    if entity is not None and entity.id_con is not None:
        conn = await dbase.get_guacamole_connection(entity.id_con)
        reg = get_services().proxy
        store = get_services().files

        reqargs["id"] = reqargs["id_instance"]

        stats_raw = reg.get_stats_instance(reqargs["id_instance"])
        if stats_raw is None:
            stats = {}
        else:
            stats = stats_raw.tojson()

        instance = await dbase.get_instance_by_id(reqargs["id_instance"])
        if instance is None:
            return bad_request("No instance")

        env = None
        appname = "none"
        envname = "none"
        if instance.env is not None:
            env = await dbase.get_environment_by_name(
                instance.app.id, instance.env.name
            )
        if env is not None and env.env_target != "" and "cmd" in env.env_target:
            envname = env.name
            appname = env.env_target["cmd"]

        if instance.id_con is not None and isinstance(
            instance.app, (ContainerObject, MachineObject)
        ):
            conn = await dbase.get_guacamole_connection(instance.id_con)
            if conn is None:
                msg = f"Connection not found={instance.id_con}"
                return not_found(msg, 3)
            if conn.viewer_token != reqargs["token"]:
                msg = f"Token invalid={reqargs['token']}"
                return forbidden(msg, 3)
            pstools = instance.app.is_windows()

            if "resolutions" in reqargs and reqargs["resolutions"] is not None:
                cmp = instance.created_at
                if instance.app.is_windows:
                    cmp = instance.created_at + timedelta(seconds=60)
                if instance.booted_at > cmp:
                    adr = instance.host
                    ret = await instance.inst_vminvoke_resolution("list", "")
                    if ret.response_code != 200:
                        msg = f"Requesting resolutions failed for {adr}"
                        return ok(
                            {
                                "obj": instance.app.id,
                                "env": envname,
                                "app": appname,
                                "mode": instance.app.object_mode,
                                "stats": stats,
                                "mode_extended": instance.app.object_mode_extended,
                                "resolutions": "[]",
                            }
                        )
                    _, rout, _ = await store.read_inst_file_status(
                        instance.host, pstools, instance.app.os_username
                    )
                    return ok(
                        {
                            "obj": instance.app.id,
                            "env": envname,
                            "app": appname,
                            "mode": instance.app.object_mode,
                            "stats": stats,
                            "mode_extended": instance.app.object_mode_extended,
                            "resolutions": rout,
                        }
                    )
            return ok(
                {
                    "obj": instance.app.id,
                    "env": envname,
                    "app": appname,
                    "mode": instance.app.object_mode,
                    "stats": stats,
                    "mode_extended": instance.app.object_mode_extended,
                    "resolutions": "[]",
                }
            )
    return not_found("Unknown error", 4)


async def viewer_set_screen(args: TaskArgs) -> QwebResult:
    """Sets viewer screen settings"""

    dbase = await get_services().database()
    reqargs = args.req.request_context.request_args
    entity = get_request_object_optional(args.ctx, "entity", InstanceObject)
    if entity is not None and entity.id_con is not None:
        instance = await dbase.get_instance_by_id(reqargs["id_instance"])
        if instance is None:
            return bad_request("No instance")
        conn = await dbase.get_guacamole_connection(entity.id_con)
        if conn is None:
            return bad_request("No connection")
        if await _update_connection_protocol(instance, conn, reqargs):
            return ok()
    return bad_request("Unknown error on set_screen")


async def _update_connection_protocol(
    instance: InstanceObject, conn: GuacamoleConnection, args: dict
) -> bool:

    dbase = await get_services().database()
    dirty = False
    api = get_services().hypervisor

    if args["contype"] is not None:
        if args["contype"] == "instvnc":
            conn.protocol = "vnc"
            conn.port = 5900
            conn.hostname = instance.host
            conn.user = instance.app.vnc_username
            conn.password = instance.app.vnc_password
            dirty = True
        elif args["contype"] == "sysvnc":
            conn.protocol = "vnc"
            conn.port = 5900 + instance.app.id_proxmox
            conn.hostname = api.host_ip
            conn.user = instance.app.vnc_username
            conn.password = instance.app.vnc_password
            dirty = True
        elif args["contype"] == "rdp":
            conn.protocol = "rdp"
            conn.port = 3389
            conn.hostname = instance.host
            conn.user = instance.app.os_username
            conn.password = instance.app.os_password
            dirty = True
    if dirty:
        await dbase.update_connection_protocol(conn)
    return True


class ProxmoxVncHandler(ResizeHandler, Loggable):
    """Resizehandler for Proxmox-VNC"""

    def __init__(self, instance: InstanceObject, adr: str, pstools: bool):
        Loggable.__init__(self, LogTarget.INST)
        self.instance = instance
        self.adr = adr
        self.pstools = pstools

    async def on_resize(self, *, width: float, height: float) -> None:
        """Resizehandler invoke instance cmd to resize internally as well"""
        res = f"{int(width)}x{int(height)}"
        self._log_info(f"ON_RESIZE: {res} -> '{self.instance.app.viewer_resize}'")
        if self.instance.app.viewer_resize == "browser":
            await self.instance.inst_vminvoke_resolution("set", res)
        else:
            self._log_info(f"Handler ommitted for {self.adr} ({res})", -1)


async def proxy_ws(args: TaskArgs):

    dbase = await get_services().database()
    reqargs = args.req.request_context.request_args
    instance = get_request_object(args.ctx, "entity", InstanceObject)

    # Stopped or deleted while the viewer was open: it keeps reconnecting
    if instance is None or instance.id_con is None:
        return "Instance has no connection", 404

    if isinstance(instance.app, (ContainerObject, MachineObject)):
        connection_guac = await dbase.get_guacamole_connection(instance.id_con)
        if connection_guac is None:
            return "not found", 404
        if reqargs["token"] != connection_guac.viewer_token:
            return "Invalid viewer token", 403

        pstools = False
        if isinstance(instance.app, MachineObject):
            if instance.app.os_type in ("win10", "win11"):
                pstools = True

        # maybe confirm a subprotocol
        subprotocol = None
        if "guacamole" in websocket.requested_subprotocols:
            subprotocol = "guacamole"
        await websocket.accept(subprotocol=subprotocol)

        # Forward to proxy
        resize_handler = ProxmoxVncHandler(
            instance,
            instance.host,
            pstools,
        )
        return await proxy_guacamole_ws(
            instance,
            websocket,
            connection_guac,
            resize_handler=resize_handler,
        )

    raise TypeError(f"no HTTP proxy support for {type(instance.app)=}")
