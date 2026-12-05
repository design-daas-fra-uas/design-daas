"""Object for a virtualized app (one class: start/stop, phases, environments, configuration)."""

from dataclasses import dataclass
from app.daas.common.ctx import (
    create_response_by_data_attribute,
    create_response_by_exitstatus,
)
from app.daas.objects.base_object import DaasBaseObject
from app.daas.objects.object_instance import InstanceObject
from app.daas.objects.config_factory import (
    create_args_config,
    create_args_post_install,
    create_args_pre_install,
    get_empty_object_dict,
)
from app.kernel.results import QwebResult, bad_request
from app.daas.common.units import mib_to_bytes, vm_memory_mib, vm_disk_bytes
from app.daas.services import get_services
from app.daas.common.model import DaasObject, Environment, File
from app.daas.objects.shared import SharedObjectMixin
from datetime import datetime
from typing import Optional
from app.kernel.logging import LogTarget, Loggable
from app.daas.objects.config_shared import SharedConfigMixin
from app.daas.db.db_mappings import ORMMappingType, ORMModelDomain
from app.daas.objects.object_api import ObjectApiMixin


async def choose_template_root(ostype: str) -> str:
    """Choose isofile for specified operating system"""
    result = ""
    if ostype == "win10":
        result = "win10-daas.iso"
    elif ostype == "win11":
        result = "win11-daas.iso"
    elif ostype == "l26" or ostype == "l26vm":
        result = "debian12-daas.iso"
    return result


DEFAULT_KEYBOARD_LAYOUT = "de"


@ORMModelDomain(ORMMappingType.Machine)
@dataclass(kw_only=True)
class MachineObject(
    ObjectApiMixin, SharedConfigMixin, DaasBaseObject, SharedObjectMixin
):
    """Object for a virtualized app (one class: start/stop, phases, environments, configuration)."""

    @property
    def broker_name(self) -> str:
        """The name of the machine's login on the message broker"""
        return f"vm.{self.id_proxmox}"

    async def _start_workload(self) -> bool:
        api = get_services().hypervisor
        broker = get_services().broker
        use_broker = broker is not None and broker.machines
        if use_broker:
            try:
                # The login is delivered into the machine after it boots (post-boot task)
                await broker.prepare(self.broker_name)
            except Exception as exe:  # pylint: disable=broad-exception-caught
                self._log_error(f"No broker login for {self.broker_name}: {exe}")
                return False
        response, _ = await api.start_vm(api.node, self.id_proxmox)
        started = response is not None and response.status == 200
        if use_broker:
            if started:
                broker.bind(api.vm_address(self.id_proxmox), self.broker_name)
            else:
                await broker.release(self.broker_name)
        return started

    async def _stop_workload(self, instance: InstanceObject, force: bool) -> None:
        api = get_services().hypervisor
        await api.stop_vm(api.node, instance.app.id_proxmox)
        broker = get_services().broker
        if broker is not None and broker.machines:
            await broker.release(self.broker_name, instance.host)

    async def vmtemplate_convert(self, disk: str) -> QwebResult:
        api = get_services().hypervisor
        args = await create_args_config(self.id_proxmox, disk=disk)
        response, data = await api.convert_to_template(**args)
        return await create_response_by_exitstatus(data, response, False)

    async def vmsnapshot_create(self, snapname: str, desc: str) -> QwebResult:
        api = get_services().hypervisor
        args = await create_args_config(self.id_proxmox, snapname=snapname, desc=desc)
        response, data = await api.create_snapshot(**args)
        return await create_response_by_exitstatus(data, response, False)

    async def vmsnapshot_list(self) -> QwebResult:
        api = get_services().hypervisor
        args = await create_args_config(self.id_proxmox)
        response, data = await api.list_snapshots(**args)
        return await create_response_by_data_attribute(data, response)

    async def vmsnapshot_rollback(self, snapname: str) -> QwebResult:
        api = get_services().hypervisor
        args = await create_args_config(self.id_proxmox, snapname=snapname)
        response, data = await api.rollback_snapshot(**args)
        return await create_response_by_exitstatus(data, response, False)

    async def vmconfig_get(self) -> QwebResult:
        api = get_services().hypervisor
        args = await create_args_config(self.id_proxmox)
        response, data = await api.get_vm_config(**args)
        return await create_response_by_data_attribute(data, response)

    async def vmconfig_set_pre_install(self, args: dict) -> QwebResult:
        api = get_services().hypervisor
        args = await create_args_pre_install(self.id_proxmox, args)
        response, data = await api.configure_vm_for_install(**args)
        return await create_response_by_exitstatus(data, response, False)

    async def vmconfig_set_post_install(self, args: dict) -> QwebResult:
        api = get_services().hypervisor
        args = await create_args_post_install(self.id_proxmox, args)
        response, data = await api.configure_vm_as_baseimage(**args)
        return await create_response_by_exitstatus(data, response, False)

    async def create(self, args: dict) -> tuple[int, str, str]:
        if await self._phase_new_check_args(args):
            if await self._phase_new_consume_args(args):
                if await self._phase_new_check_limit():
                    if await self._phase_new_init(args):
                        return 0, "", ""
                    return 1, "", "Error during object preparation"
                return 3, "", "Insufficient ressource limits"
            return 4, "", "Error on argument consumption"
        return 5, "", "Required arguments missing"

    async def clone(self, oldid: str, args: dict) -> tuple[int, str, str]:
        if await self._phase_clone_check_args(args):
            old = await self._get_db_object(oldid)
            if old is not None:
                if await self._phase_clone_consume_args(old, args):
                    if await self._check_resource_limit():
                        if await self._phase_clone_init(old, args):
                            return 0, "", ""
                        return 1, "", "Error during object preparation"
                    return 2, "", "Insufficient ressource limits"
                return 3, "", "Error on argument consumption"
            return 4, "", "No object to cllone from"
        return 5, "", "Required arguments missing"

    def requested_size(self, args: dict) -> tuple[int, int, int]:
        """CPUs, memory and disk (bytes) asked for a new virtual machine"""
        return (
            int(args["cores"]),
            mib_to_bytes(args["memsize"]),
            vm_disk_bytes(args["disksize"]),
        )

    async def _phase_new_consume_args(self, args: dict) -> bool:
        self.id = args["id"]
        self.hw_cpus = int(args["cores"])
        self.hw_memory = mib_to_bytes(args["memsize"])
        self.hw_disksize = int(args["disksize"])  # GiB or bytes, see _phase_new_init
        self.id_proxmox = await self._suggested_vmid_by_db()
        self._log_info(f"Suggested VMID: {self.id_proxmox}")
        if not 100 <= self.id_proxmox <= 254:
            self._log_info(f"Suggested proxmox id is out of range: {self.id_proxmox}")
            return False
        self.vnc_port_system = 5900 + self.id_proxmox
        self.id_user = args["name"]
        self.os_type = args["os_type"]
        self.os_installer = await choose_template_root(self.os_type)
        if self.os_installer == "":
            self._log_info("No os_installer")
            return False
        return True

    async def _phase_clone_consume_args(self, old: DaasObject, args: dict) -> bool:
        self.inherit_object_properties(old)
        self.object_state = "baseimage-create"
        self.id = args["newid"]
        self.id_user = args["name"]
        self.id_owner = args["id_owner"]
        self.os_type = old.os_type
        self.id_docker = ""
        self.id_proxmox = await self._suggested_vmid_by_db()
        self._log_info(f"Suggested VMID: {self.id_proxmox}")
        if not 100 <= self.id_proxmox <= 254:
            self._log_info(f"Suggested proxmox id is out of range: {self.id_proxmox}")
            return False
        self.vnc_port_system = 5900 + self.id_proxmox
        self.hw_cpus = old.hw_cpus
        self.hw_memory = old.hw_memory
        self.hw_disksize = old.hw_disksize
        self.os_installer = old.os_installer
        return True

    async def _suggested_vmid_by_db(self):

        dbase = await get_services().database()
        vmid = await dbase.suggest_vmid()
        if vmid < 100:
            return vmid
        # Proxmox may hold VMs the database does not know (created by hand,
        # or left over from a reset database): never reuse their id
        api = get_services().hypervisor
        resp, data = await api.list_vms(api.node)
        if resp is None or resp.status != 200:
            self._log_warn("Could not list Proxmox VMs for a free VMID")
            return -1
        used = {int(vm["vmid"]) for vm in data.get("data", [])}
        while vmid in used:
            vmid += 1
        return vmid if vmid <= 254 else -1

    async def _phase_new_init(self, args: dict, keep_connections: bool = False) -> bool:

        dbase = await get_services().database()
        if await self.start_prepare(keep_connections) is False:
            self._log_error("start_prepare was not successful")
        api = get_services().hypervisor
        self._log_warn(f"DISKSIZE_ARGS: {args} {self.hw_disksize}")
        # Workaround: User gives disksize in gb but automated task gives size in bytes
        # Check if size > 0 and size/1024**3 == 0
        # If that is the case. size was given in gb and must be converted.
        # Reason: later functions expect bytes
        if self.hw_disksize > 0 and int(self.hw_disksize / 1024**3) == 0:
            self.hw_disksize = self.hw_disksize * 1024**3

        resp, _ = await api.create_vm(
            api.node,
            self.id_proxmox,
            self.id_user,
            self.os_type,
            self.hw_cpus,
            vm_memory_mib(self.hw_memory),
            int(self.hw_disksize / 1024**3),
            self.has_ceph_filesystems(),
            self.os_installer,
            args["kb"],
        )
        if resp is not None and resp.status == 200:
            return await dbase.create_daas_object(self)
        self._log_error("create vm object was not successful")
        return False

    async def _phase_clone_init(
        self, obj: DaasObject, args: dict, keep_connections: bool = False
    ) -> bool:

        dbase = await get_services().database()
        if await self.start_prepare(keep_connections) is False:
            self._log_error("start_prepare was not successful")
        api = get_services().hypervisor
        snapname = ""
        if "snapname" in args:
            snapname = args["snapname"]
        self._log_info(f"Cloning from {obj.id_proxmox} to {self.id_proxmox}")
        resp, _ = await api.clone_vm(
            api.node, obj.id_proxmox, self.id_proxmox, snapname=snapname
        )
        if resp is not None and resp.status == 200:
            keyboard_layout = DEFAULT_KEYBOARD_LAYOUT
            if "kb" in args:
                keyboard_layout = args["kb"]
            response_conf, _ = await api.configure_vm_as_baseimage(
                api.node,
                self.id_proxmox,
                name=self.id_user,
                keyboard_layout=keyboard_layout,
            )
            if response_conf is not None and response_conf.status == 200:
                return await dbase.create_daas_object(self)
        self._log_error("create vm object was not successful")
        return False

    async def _phase_new_check_limit(self) -> bool:
        return True

    async def _phase_new_check_args(self, args: dict) -> bool:
        required = [
            "id",
            "id_owner",
            "name",
            "cores",
            "memsize",
            "disksize",
            "kb",
            "os_type",
        ]
        for k in required:
            if k not in args:
                self._log_error(f"Required argument missing: {k}", 1)
                return False
        return await self._phase_new_check_id(args)

    async def _phase_new_check_id(self, args: dict) -> bool:
        if "id" in args and args["id"] == "":
            self._log_error(f"Invalid argument: id='{args['id']}'", 2)
            return False
        return True

    async def env_create(
        self,
        files: Optional[list[File]] = None,
        installers: Optional[list[str]] = None,
        args: Optional[dict] = None,
    ) -> Optional[Environment]:
        """Derives new environment"""
        files = files if files is not None else []
        installers = installers if installers is not None else []
        args = args if args is not None else {}

        dbase = await get_services().database()
        name = args["name"]

        snapshots = await self.vmsnapshot_list()
        if (
            isinstance(snapshots.response_data, dict)
            and len(snapshots.response_data["data"]) > 1
        ):
            self._log_info(f"Restore VM root snapshot: {self.id_proxmox}")
            response: QwebResult = await self.vmsnapshot_rollback("root")
            if response.response_code != 200:
                self._log_error(f"VM snapshot not restored: {self.id_proxmox}", 1)
                return None
            self._log_info(f"VM root snapshot restored: {self.id_proxmox}", 0)
        env = self._create_new_environment(self, name, name, datetime.now())
        env.env_tasks = self.object_tasks
        env.env_apps = self.object_apps
        env.env_target = self.object_target
        await dbase.create_environment(env)
        if env is None:
            self._log_error(f"Database environment was None: {self.id_proxmox}", 2)
            return None
        self._log_info(f"Environment created: {self.id_proxmox}", 0)
        return await self.env_get(name, args)

    async def env_finalize(self, env: Environment, args: dict) -> bool:

        dbase = await get_services().database()
        response = await self.vmsnapshot_create(env.name, "")
        if response is not None and response.response_code == 200:
            env.state = "environment-final"
            return await dbase.update_environment(env)
        return False

    async def env_delete(self, env: Environment, args: Optional[dict] = None) -> bool:
        """Deletesspecified environment"""
        args = args if args is not None else {}

        dbase = await get_services().database()
        old = await self.env_get(env.name, args)
        if old is not None:
            await self.env_stop(env, True, args)
            deleted = await dbase.delete_environment(env)
            if deleted:
                self._log_info(f"Deleted environment {self.id_docker} ({env.name})")
                return True
        self._log_info(f"Environment {self.id_docker} ({env.name}) not deleted")
        return False

    async def env_start_prepare(
        self, env: Environment, userid: int, keep_connections: bool = False
    ) -> bool:
        """Prepares object for a subsequent call to 'run'"""

        dbase = await get_services().database()
        await self._kill_object_tasks()
        instance_env = await dbase.get_instance_by_envid(env.id)
        if instance_env is not None and keep_connections is False:
            await self.stop(instance_env, True)
        response = await self.vmsnapshot_rollback(env.name)
        if response is not None and response.response_code == 200:
            return True
        return False

    async def env_start(
        self,
        env: Environment,
        userid: int,
        connect: bool,
        object_mode: str = "",
        args: Optional[dict] = None,
        keep_connections: bool = False,
    ) -> Optional[InstanceObject]:
        """Starts environment instance"""
        args = args if args is not None else {}

        dbase = await get_services().database()
        api = get_services().hypervisor
        if await self.env_start_prepare(env, userid, keep_connections):
            await self.set_extended_mode("env prepared")
            response, _ = await api.start_vm(api.node, self.id_proxmox)
            if response is not None and response.status == 200:
                if await self.env_start_finalize(
                    env, userid, object_mode, keep_connections
                ):
                    inst = await dbase.get_instance_by_envid(env.id)
                    if inst is not None:
                        return await self._return_connected_instance(connect)
        self._log_error("Environment not started correctly")
        return None

    async def env_start_finalize(
        self,
        env: Environment,
        userid: int,
        object_mode: str = "",
        keep_connections: bool = False,
    ) -> bool:
        """Finalizes object after prior call to 'run'"""
        if keep_connections is False:
            instance = await self.insert_pending_instance(userid, env)
            await self.run_system_task_postboot(instance)
        if object_mode != "":
            self.object_mode = object_mode
        if object_mode == "run-debug":
            await self.set_extended_mode("done")

        self._log_info(f"Started environment {self.id_docker}")
        return True

    async def copy_installers(
        self,
        files: list[File],
        installers: list[str],
        userid: int,
        env: Optional[Environment],
        args: dict,
    ) -> bool:
        instance = await self._get_inst_by_env(env)
        self._log_info("Copy installers:")
        await self.set_extended_mode("Upload installers")
        if len(files) > 0 and instance is not None:
            for file in files:
                self._log_info(f"Filecopy: {file.id}")
                await instance.inst_vminvoke_upload(file.localpath, False, file.name)
        await self.set_extended_mode("Installers uploaded")
        return True

    # explicit: @dataclass would replace an inherited __repr__ with a field dump
    __repr__ = ObjectApiMixin.describe

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        Loggable.__init__(self, LogTarget.OBJECT)

    async def baseimage_finalize(self) -> QwebResult:
        ret = await self.vmsnapshot_create("root", "Initial snapshot")
        if ret is not None and ret.response_code == 200:
            self.object_state = "baseimage-final"
            if await self.update():
                return ret
            return bad_request("Error during db update")
        return ret

    async def environment_start(
        self,
        env: Environment,
        userid: int,
        connect: bool,
        object_mode: str = "",
        args: Optional[dict] = None,
    ) -> Optional[InstanceObject]:
        """Starts environment instance"""
        args = args if args is not None else {}
        if not await self.verify_demand(userid):
            return None
        inst = await self.env_start(env, userid, connect, object_mode, args)
        if inst is not None:
            return await self._return_connected_instance(connect)
        return None

    async def environment_run(
        self,
        env: Environment,
        userid: int,
        connect: bool,
        object_mode: str = "",
        args: Optional[dict] = None,
    ) -> Optional[InstanceObject]:
        """Runs environment instance"""
        args = args if args is not None else {}

        if not await self.verify_demand(userid):
            return None
        inst = await self._get_db_instance(env)
        if inst is None:
            inst = await self.env_start(env, userid, connect, object_mode, args)
        if inst is not None:
            if object_mode != "":
                self.object_mode = "run-app"
                await self.update()
            await self.execute_task(inst, env.env_target, args)
            await self.set_extended_mode("done")
            return await self._return_connected_instance(connect)
        return None


async def get_empty_machine_object(userid: int, **kwargs) -> MachineObject:
    """Creates empty Container object"""
    dict_args = await get_empty_object_dict(
        object_type="vm",
        userid=userid,
        **kwargs,
    )
    return MachineObject(**dict_args)
