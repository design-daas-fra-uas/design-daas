"""Base app on top of DaasObject"""

from abc import abstractmethod
import secrets
import asyncio
from dataclasses import dataclass
from datetime import datetime
from typing import Optional
from app.daas.common.model import DaasObject, Environment, RessourceInfo
from app.daas.objects.object_instance import InstanceObject
from app.plugins.platform.phases.enums import PhasesSystemTask
from app.qweb.common.qweb_tools import run_system_task
from app.kernel.results import QwebResult
from app.qweb.service.service_tasks import QwebTaskManager, ScheduledTask
from app.kernel.results import bad_request, ok
from app.daas.services import get_services

# Answer when verify_demand refuses a new object or instance
LIMIT_REACHED = "Resource limit reached"


@dataclass
class DaasBaseObject(DaasObject):
    """Acts as a baseclass for the For MachineApp and ContainerApp"""

    async def baseimage_delete(self) -> QwebResult:
        """Delete the object"""
        inst = await self._get_db_instance()
        if inst is not None:
            await self.stop(inst, True)
        if await self.delete():
            return ok()
        return bad_request("Object deletion failed")

    async def baseimage_start(
        self, userid: int, connect: bool = False, object_mode: str = ""
    ) -> Optional[InstanceObject]:
        """Starts the object"""
        return await self.start(userid, connect, object_mode)

    async def baseimage_stop(self, instance: InstanceObject, force: bool) -> QwebResult:
        """Stops the object"""
        success = await self.stop(instance, force)
        if success:
            return ok()
        return bad_request("Object was not stopped")

    async def baseimage_status(self) -> QwebResult:
        return ok(await self.status())

    async def verify_demand(self, userid: int, new_object: bool = False) -> bool:
        """True when the user's limits allow starting (or creating) this object"""

        # An object the user already runs is part of their usage: restarting it
        # or switching it to an environment needs nothing on top
        running = await self._get_db_instance()
        if running is not None and running.id_owner == userid:
            return True
        limits = get_services().limits
        # Only a new object adds to the counts: an existing one is counted already
        added = 1 if new_object else 0
        demand_vm = added if self.is_machine() else 0
        demand_cnt = 0 if self.is_machine() else added
        info = RessourceInfo(
            userid,
            demand_vm,
            demand_cnt,
            added,
            self.hw_cpus,
            self.hw_memory,
            self.hw_disksize,
        )
        if await limits.verify_demand(userid, info):
            return True
        self._log_info(f"Resource limit reached for user {userid}: {self.id}")
        return False

    async def status(self) -> dict:
        """Returns status information"""

        result = self.get_data()
        infotool = get_services().info
        for prop in infotool.config.excluded_object_properties:
            if prop in result:
                result.pop(prop)
        return result

    async def change_owner(self, owner: int) -> bool:
        """Adjusts object to new owner"""

        dbase = await get_services().database()
        await self.start_prepare(True)
        self.id_owner = owner
        await dbase.update_daas_object(self)
        return True

    async def insert_pending_instance(
        self, userid: int, env: Optional[Environment] = None
    ) -> InstanceObject:
        """Insert new instance into databse"""

        dbase = await get_services().database()
        if self.is_container():
            api = get_services().containers
            container_name = await self.get_container_tag()
            if env is not None:
                container_name = await self.get_environment_tag(env.name)
            adr = await api.container_ip(container_name)
        else:
            api = get_services().hypervisor
            container_name = ""
            adr = api.vm_address(self.id_proxmox)
        instance = self._create_new_instance(
            app=self,
            env=env,
            id_owner=userid,
            host=adr,
            container=container_name,
            created_at=datetime.now(),
        )
        await dbase.create_instance(instance)
        assert instance is not None, "Pending instance is none"
        return instance

    async def start_prepare(self, keep_connections: bool = False) -> bool:
        """Prepare instance start"""
        await self._kill_object_tasks()

        instance = await self._get_db_instance()
        if instance is not None and keep_connections is False:
            await self.stop(instance, True)
        return True

    async def start_finalize(self, userid: int, object_mode: str = "") -> bool:
        """Finalize instance start"""

        dbase = await get_services().database()
        inst = await self.insert_pending_instance(userid)
        if inst is None:
            return False
        await self.run_system_task_postboot(inst)
        self.object_mode = object_mode
        self.object_mode_extended = "booting"
        return await dbase.update_daas_object(self)

    async def run_system_task_postboot(
        self, inst: InstanceObject
    ) -> Optional[ScheduledTask]:
        tasktype = PhasesSystemTask.PHASES_POSTBOOT_ACTIONS.value
        return await run_system_task(tasktype, inst.id_owner, self.id, inst.id)

    async def stop_prepare(self, instance: InstanceObject, force: bool) -> bool:
        """Prepare instance stop: no task of the object keeps working on what is stopped"""
        await self._kill_object_tasks()
        await instance.disconnect(force)
        return True

    async def stop_finalize(self, instance: InstanceObject) -> bool:
        """Finalize instance stop"""

        await self._kill_object_tasks()
        dbase = await get_services().database()
        await dbase.delete_instance(instance)
        self.object_mode = "stopped"
        self.object_mode_extended = "stopped"
        await dbase.update_daas_object(self)
        self._log_info(f"Stopped instance {instance.id}")
        return True

    async def delete(self) -> bool:
        """delete the instance."""

        dbase = await get_services().database()
        if self.is_machine():
            deleted = await self._delete_vm()
        else:
            deleted = await self._delete_image()
        if deleted is True:
            return await dbase.delete_daas_object(self)
        return False

    async def _delete_vm(self) -> bool:
        api = get_services().hypervisor
        node = api.node
        resp, data = await api.delete_vm(node, self.id_proxmox)
        if resp is not None and resp.status == 200 and data.get("exitstatus") == "OK":
            return True
        # Already gone (removed in Proxmox, or a reset database): only the row is left
        resp_list, vms = await api.list_vms(node)
        if resp_list is not None and resp_list.status == 200:
            if all(int(vm["vmid"]) != self.id_proxmox for vm in vms.get("data", [])):
                self._log_info(
                    f"VM {self.id_proxmox} does not exist, removing {self.id}"
                )
                return True
        self._log_error(f"Deleting VM {self.id_proxmox} failed: {data}")
        return False

    async def _delete_image(self) -> bool:
        api = get_services().containers
        tag = await self.get_container_tag()
        # A container can run without an instance row (e.g. after a backend
        # restart), so baseimage_delete did not stop it; it is named after the
        # tag. Without this the forced image delete only removes the tag and
        # the container keeps running. Containers run with remove=True.
        await api.stop_container(tag, True)
        code, _, msg = await api.delete_image(tag)
        if code == 0:
            return True
        # Already gone: only the row is left
        if msg == "Image not found":
            self._log_info(f"Image {tag} does not exist, removing {self.id}")
            return True
        self._log_error(f"Deleting image {tag} failed: {msg}")
        return False

    async def set_contype(self, contype: str):
        """Sets extended object mode"""

        dbase = await get_services().database()
        self._log_debug(f"CONTYPE: {contype}")
        self.viewer_contype = contype
        await dbase.update_daas_object(self)

    async def set_extended_mode(self, extmode: str):
        """Sets extended object mode"""

        dbase = await get_services().database()
        self.object_mode_extended = extmode
        await dbase.update_daas_object(self)

    async def _get_db_instance(
        self, env: Optional[Environment] = None
    ) -> Optional[InstanceObject]:

        dbase = await get_services().database()
        if env is not None:
            return await dbase.get_instance_by_envid(env.id)
        return await dbase.get_instance_by_objid(self.id)

    async def _get_db_object(self, id: str) -> Optional[DaasObject]:

        dbase = await get_services().database()
        return await dbase.get_daas_object(id)

    async def get_container_tag(self):
        """Creates container tag from object"""
        id_lower = self.id.lower()
        return f"daas.{id_lower}"

    async def get_environment_tag(self, name: str):
        """Creates environment tag from object"""
        id_lower = self.id.lower()
        return f"daas.{id_lower}.{name}"

    def is_machine(self) -> bool:
        """Checks if current object is a virtual Machine"""
        if self.object_type == "vm":
            return True
        return False

    def is_container(self) -> bool:
        """Checks if current object is a container"""
        if self.object_type == "container":
            return True
        return False

    def is_windows(self) -> bool:
        """Checks if current object is a windows object"""
        if self.is_machine():
            if self.os_type in "win10, win11":
                return True
        return False

    def has_ceph_filesystems(self) -> bool:
        """Checks if ceph is enabled via config"""
        if self.ceph_public or self.ceph_shared or self.ceph_user:
            return True
        return False

    async def _return_connected_instance(
        self, connect: bool
    ) -> Optional[InstanceObject]:
        inst = await self._get_db_instance()
        if connect:
            if inst is not None and inst.id_con is None:
                con = await inst.connect(self.viewer_contype)
                if con is not None:
                    return inst
        return inst

    async def _check_resource_limit(self) -> bool:
        return True

    def inherit_object_properties(self, obj: DaasObject):
        """Inherits property values from given object"""
        self.id = obj.id
        self.id_user = obj.id_user
        self.id_owner = obj.id_owner
        self.id_proxmox = obj.id_proxmox
        self.id_docker = obj.id_docker
        self.object_state = obj.object_state
        self.object_type = obj.object_type
        self.object_tasks = obj.object_tasks
        self.object_apps = obj.object_apps
        self.object_target = obj.object_target
        self.object_storage = obj.object_storage
        self.os_wine = obj.os_wine
        self.os_type = obj.os_type
        self.os_username = obj.os_username
        self.os_password = obj.os_password
        self.os_installer = obj.os_installer
        self.vnc_username = obj.vnc_username
        self.vnc_password = obj.vnc_password
        self.vnc_port_system = obj.vnc_port_system
        self.vnc_port_instance = obj.vnc_port_instance
        self.extra_args = obj.extra_args

    def _create_new_instance(
        self,
        app: DaasObject,
        env: Optional[Environment],
        id_owner: int,
        host: str,
        container: str,
        created_at: datetime,
    ) -> InstanceObject:
        randid = secrets.token_urlsafe(16)
        envid = None
        if env is not None:
            envid = env.id
        return InstanceObject(
            id=randid,
            id_app=app.id,
            id_env=envid,
            id_owner=id_owner,
            app=app,
            env=env,
            host=host,
            id_con=None,
            container=container,
            created_at=created_at,
            connected_at=created_at,
            booted_at=created_at,
        )

    def _create_new_environment(
        self,
        obj: DaasObject,
        name: str,
        id_backend: str,
        created_at: datetime,
    ) -> Environment:
        randid = secrets.token_urlsafe(16)
        if id_backend == "":
            id_backend = secrets.token_urlsafe(16)
        return Environment(
            id=randid,
            id_backend=id_backend,
            id_object=obj.id,
            name=name,
            state="environment-create",
            env_tasks=[],
            env_apps=[],
            env_target={},
            created_at=created_at,
        )

    async def _kill_object_tasks(self):
        mancomp: QwebTaskManager = get_services().tasks
        insttasks = await mancomp.get_tasks_by_object(self.id)
        current = asyncio.current_task()
        for task in insttasks:
            # The task that runs this stop must not cancel itself
            if task.running and task.task is not current:
                if (
                    task.tasktype == PhasesSystemTask.PHASES_CLONE_FROM_APP.value
                    or task.tasktype == PhasesSystemTask.PHASES_CREATE_FROM_APP.value
                ):
                    self._log_info("Ommitting AUTOMATION TASKS")
                else:
                    task.task.cancel()

    async def start(
        self,
        userid: int,
        connect: bool = False,
        object_mode: str = "",
        keep_connections: bool = False,
    ) -> Optional[InstanceObject]:
        """Start the application: the steps are the same, only starting the workload differs."""
        if not await self.verify_demand(userid):
            return None
        if await self.start_prepare(keep_connections):
            if await self._start_workload():
                if await self.start_finalize(userid, object_mode=object_mode):
                    return await self._return_connected_instance(connect)
        return None

    async def stop(self, instance: InstanceObject, force: bool) -> bool:
        """Stop and delete the instance."""
        if await self.stop_prepare(instance, force):
            await self._stop_workload(instance, force)
            return await self.stop_finalize(instance)
        return True

    @abstractmethod
    async def _start_workload(self) -> bool:
        """Start the container or the VM; True when it is running"""
        raise NotImplementedError()

    @abstractmethod
    async def _stop_workload(self, instance: InstanceObject, force: bool) -> None:
        """Stop the container or the VM of the instance"""
        raise NotImplementedError()
