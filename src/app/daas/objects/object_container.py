"""Object for a containerized app (one class: start/stop, phases, environments, configuration)."""

import os
import asyncio
from dataclasses import dataclass
from app.daas.common.ctx import create_response_by_data_length
from app.daas.objects.base_object import DaasBaseObject
from app.daas.objects.object_instance import InstanceObject
from app.kernel.results import QwebResult, bad_request, ok
from app.daas.common.units import kib_to_bytes
from app.daas.services import get_services
from app.daas.common.model import DaasObject, Environment, File
from app.daas.objects.shared import SharedObjectMixin
from datetime import datetime
from typing import Optional
from app.kernel.logging import LogTarget, Loggable
from app.daas.objects.config_shared import SharedConfigMixin
from app.daas.db.db_mappings import ORMMappingType, ORMModelDomain
from app.daas.objects.config_factory import get_empty_object_dict
from app.daas.objects.object_api import ObjectApiMixin


@ORMModelDomain(ORMMappingType.Container)
@dataclass(kw_only=True)
class ContainerObject(
    ObjectApiMixin, SharedConfigMixin, DaasBaseObject, SharedObjectMixin
):
    """Object for a containerized app (one class: start/stop, phases, environments, configuration)."""

    async def _start_workload(self) -> bool:
        api = get_services().containers
        tag = await self.get_container_tag()
        try:
            login = await self._broker_login(tag)
        except Exception as exe:  # pylint: disable=broad-exception-caught
            self._log_error(f"No broker login for {tag}, container not started: {exe}")
            return False
        code, _, _ = await api.start_container(
            self.id_docker,
            tag,
            self.hw_cpus,
            self.hw_memory,
            False,
            [],
            [],
            login,
        )
        await self._broker_started(tag, code == 0)
        return code == 0

    async def _stop_workload(self, instance: InstanceObject, force: bool) -> None:
        dbase = await get_services().database()
        api = get_services().containers
        tag = await self.get_container_tag()
        if instance.id_env is not None and instance.id_env != "":
            env = await dbase.get_environment(instance.id_env)
            if env is not None:
                tag = await self.get_environment_tag(env.name)
        await api.stop_container(tag, force)
        await self._broker_release(tag, instance.host)

    async def _broker_login(self, tag: str) -> Optional[dict]:
        """The login of the container on the message broker, as environment variables for
        the agent; None when instances use the broker's default login. Raises when the
        broker cannot be reached: an instance without its login would not get requests.
        """
        broker = get_services().broker
        return None if broker is None else await broker.prepare(tag)

    async def _broker_started(self, tag: str, started: bool) -> None:
        """After the start: requests for the container's address go to its own queue"""
        broker = get_services().broker
        if broker is None:
            return
        if started:
            broker.bind(await get_services().containers.container_ip(tag), tag)
        else:
            await broker.release(tag)

    async def _broker_release(self, tag: str, address: str = "") -> None:
        broker = get_services().broker
        if broker is not None:
            await broker.release(tag, address)

    async def status_container(self) -> QwebResult:
        """Returns status information"""
        api = get_services().containers
        tag = await self.get_container_tag()
        data = await api.inspect_image(tag)
        return await create_response_by_data_length(data, True)

    async def image_build(self) -> QwebResult:
        """Builds specified docker image"""
        api = get_services().containers
        tag = await self.get_container_tag()
        code, str_out, str_err = await api.build_image(self.os_installer, tag)
        status = 200 if code == 0 else 400
        return QwebResult(status, {}, code, f"{str_out}{str_err}")

    async def image_delete(self) -> QwebResult:
        """Deletes specified docker image"""
        api = get_services().containers
        tag = await self.get_container_tag()
        code, str_out, str_err = await api.delete_image(tag)
        status = 200 if code == 0 else 400
        return QwebResult(status, {}, code, f"{str_out}{str_err}")

    async def create(self, args: dict) -> tuple[int, str, str]:
        if await self._phase_new_check_args(args):
            if await self._phase_new_consume_args(args):
                if await self._check_resource_limit():
                    if await self._phase_new_create_files(args):
                        error = await self._init_object_after_creation()
                        if not error:
                            return 0, "", ""
                        return 1, "", error
                    return 2, "", "Local container files not created"
                return 3, "", "Insufficient ressource limits"
            return 4, "", "Error on argument consumption"
        return 5, "", "Required arguments missing"

    async def clone(self, oldid: str, args: dict) -> tuple[int, str, str]:
        if await self._phase_clone_check_args(args):
            old = await self._get_db_object(oldid)
            if old is not None:
                if await self._phase_clone_consume_args(old, args):
                    if await self._check_resource_limit():
                        if await self._phase_clone_create_files(old):
                            error = await self._init_object_after_creation()
                            if not error:
                                return 0, "", ""
                            return 1, "", error
                        return 2, "", "Local container files not created"
                    return 3, "", "Insufficient ressource limits"
                return 4, "", "Error on argument consumption"
            return 5, "", "No object to cllone from"
        return 6, "", "Required arguments missing"

    def requested_size(self, args: dict) -> tuple[int, int, int]:
        """CPUs, memory and disk (bytes) asked for a new container"""
        return (
            int(args["cores"]),
            kib_to_bytes(args["memsize"]),
            kib_to_bytes(args["disksize"]),
        )

    async def _phase_new_consume_args(self, args: dict) -> bool:
        self.os_type = "l26"
        self.id_user = args["name"]
        self.id_owner = args["id_owner"]
        self.hw_cpus, self.hw_memory, self.hw_disksize = self.requested_size(args)
        self.id_docker = await self.get_container_tag()
        return True

    async def _phase_clone_consume_args(self, old: DaasObject, args: dict) -> bool:
        self.inherit_object_properties(old)
        self.id = args["newid"]
        self.id_user = args["name"]
        self.id_owner = args["id_owner"]
        self.hw_cpus = old.hw_cpus
        self.hw_memory = old.hw_memory
        self.hw_disksize = old.hw_disksize
        self.id_docker = await self.get_container_tag()
        return True

    async def _init_object_after_creation(self, keep_connections: bool = False) -> str:
        """Builds the image and stores the object; the reason when that failed, else """ ""

        dbase = await get_services().database()
        if await self.start_prepare(keep_connections) is False:
            self._log_error("start_prepare was not successful")
        api = get_services().containers
        code, _, error = await api.build_image(self.os_installer, self.id_docker)
        if code != 0:
            self._log_error(f"Image of {self.id} not built: {error}")
            return f"The object was not created, its image failed: {error.strip()}"
        if not await dbase.create_daas_object(self):
            return "The object was not saved"
        return ""

    async def _phase_clone_create_files(self, old: DaasObject) -> bool:
        api = get_services().files
        self.os_installer = await api.copy_user_dockerfile(
            old.os_installer, self.id_owner, self.id
        )
        return self.os_installer != ""

    async def _phase_new_create_files(self, args: dict) -> bool:
        api = get_services().files
        if "dockerfile" in args:
            dockerfile = args["dockerfile"]
            if dockerfile is not None and dockerfile != "":
                await api.upload_user_file_docker(
                    args["dockerfile"], "Dockerfile", self.id, self.id_owner
                )
                self.os_installer = await api.get_user_file_docker(
                    self.id, self.id_owner
                )
                if os.path.exists(self.os_installer):
                    return True
                self._log_error("No valid os_installer file", 1)
        if "rootimage" in args:
            rootimage = args["rootimage"]
            if rootimage is not None and rootimage != "":
                if rootimage == "wine":
                    self.os_wine = True
                self.os_installer = await api.copy_root_dockerfile(
                    rootimage, self.id_owner, self.id
                )
                return True
        return False

    async def _phase_new_check_args(self, args: dict) -> bool:
        required = ["id", "id_owner", "name", "cores", "memsize", "disksize"]
        for k in required:
            if k not in args:
                self._log_error(f"Required argument missing: {k}", 1)
                return False
        if await self._phase_new_check_id(args):
            return await self._phase_new_check_dockerfile(args)
        return False

    async def _phase_new_check_dockerfile(self, args: dict) -> bool:
        if "rootimage" not in args and "dockerfile" not in args:
            self._log_error("No Dockerfile", 1)
            return False
        return True

    async def _phase_new_check_id(self, args: dict) -> bool:
        if "id" not in args:
            self._log_error(f"Invalid argument: id='{args['id']}'", 1)
            return False
        return True

    async def env_create(
        self, files=None, installers=None, args=None
    ) -> Optional[Environment]:
        """Derives new environment"""
        if args is None:
            args = {}
        if installers is None:
            installers = []
        if files is None:
            files = []

        dbase = await get_services().database()
        api = get_services().containers
        store = get_services().files
        userid = args["id_owner"]

        # Check env
        if "name" not in args:
            return None
        name = args["name"]
        old = await self.env_get(name, args)

        if old is not None:
            return None

        self._log_info(f"Syncing files to env {name}")
        for file in files:
            await store.upload_to_docker_folder(
                file.localpath, file.name, self.id, self.id_owner
            )
        if "file" in args and args["file"] is not None and args["file"].filename != "":
            dockerfile = await store.upload_user_envfile_docker(
                args["file"], name, self.id, self.id_owner, files, installers
            )
        else:
            dockerfile = await store.create_docker_envfile(
                self.id, userid, self.id, name, files, installers
            )
        self._log_info(f"Files synced to env {name}")

        id_backend = await self.get_environment_tag(name)
        code, _, _ = await api.build_image(dockerfile, id_backend)
        if code != 0:
            self._log_error(f"Container was not build: {id_backend}", code)
            return None
        self._log_info(f"Container build success: {id_backend}", 0)
        env = self._create_new_environment(self, name, name, datetime.now())
        env.env_tasks = self.object_tasks
        env.env_apps = self.object_apps
        env.env_target = self.object_target
        await dbase.create_environment(env)
        if env is None:
            self._log_error(f"Database environment was None: {id_backend}", code)
            return None
        self._log_info(f"Environment created: {id_backend}", 0)
        return await self.env_get(name, args)

    async def env_finalize(self, env: Environment, args: dict) -> bool:

        dbase = await get_services().database()
        env.state = "environment-final"
        return await dbase.update_environment(env)

    async def env_delete(self, env: Environment, args: Optional[dict] = None) -> bool:
        """Deletesspecified environment"""
        args = args if args is not None else {}

        dbase = await get_services().database()
        api = get_services().containers
        store = get_services().files
        userid = args["id_owner"]
        old = await self.env_get(env.name, args)
        if old is not None:
            await self.env_stop(env, True, args)
            await store.delete_docker_envfile(self.id, userid, self.id, env.name)
            id_backend = await self.get_environment_tag(env.name)
            await api.delete_image(id_backend)
            deleted = await dbase.delete_environment(env)
            if deleted:
                self._log_info(f"Deleted environment {self.id_docker} ({env.name})")
                return True
        self._log_info(f"Environment {self.id_docker} ({env.name}) nopt deleted")
        return False

    async def env_start_prepare(
        self, env: Environment, userid: int, keep_connections: bool = False
    ) -> bool:
        """Prepares object for a subsequent call to 'run'"""

        dbase = await get_services().database()
        api = get_services().containers
        store = get_services().files
        instance_env = await dbase.get_instance_by_envid(env.id)
        if instance_env is not None and keep_connections is False:
            await self.stop(instance_env, True)
        dockerfile = await store.get_docker_envfile(userid, self.id, env.name)
        id_backend = await self.get_environment_tag(env.name)
        code, _, _ = await api.build_image(dockerfile, id_backend)
        return code == 0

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
        api = get_services().containers
        if await self.env_start_prepare(env, userid, keep_connections):
            environment_tag = await self.get_environment_tag(env.name)
            instance_env = await dbase.get_instance_by_envid(env.id)
            if instance_env is not None:
                if keep_connections is True:
                    oldtag = await self.get_container_tag()
                    await api.stop_container(oldtag, True)
                    await self._broker_release(oldtag, instance_env.host)
            try:
                login = await self._broker_login(environment_tag)
            except Exception as exe:  # pylint: disable=broad-exception-caught
                self._log_error(f"No broker login for {environment_tag}: {exe}")
                return None
            code, container_id, _ = await api.start_container(
                environment_tag,
                environment_tag,
                self.hw_cpus,
                self.hw_memory,
                env=login,
            )
            await self._broker_started(environment_tag, code == 0)
            if code == 0 and container_id != "":
                if await self.env_start_finalize(
                    instance_env, env, userid, object_mode, keep_connections
                ):
                    instance_env = await dbase.get_instance_by_envid(env.id)
                    if instance_env is not None:
                        if instance_env.id_env is None:
                            instance_env.id_env = env.id
                            await instance_env.update()
                        return await self._return_connected_instance(connect)

        self._log_error("Environment not build correctly")
        return None

    async def env_start_finalize(
        self,
        instance_env: Optional[InstanceObject],
        env: Environment,
        userid: int,
        object_mode: str = "",
        keep_connections: bool = False,
    ) -> bool:
        """Finalizes object after prior call to 'run'"""
        if instance_env is None or keep_connections is False:
            instance = await self.insert_pending_instance(userid, env)
            await self.run_system_task_postboot(instance)
        else:
            if instance_env is not None:
                api = get_services().containers
                environment_tag = await self.get_environment_tag(env.name)
                instance_env.host = await api.container_ip(environment_tag)
                await instance_env.update()
        if object_mode != "":
            self.object_mode = object_mode
        await self.set_extended_mode("done")
        self._log_info(f"Started environment {self.id_docker}")
        return True

    APPEND_TO_OBJECT_LISTS = True
    TASK_STATUS = "Installing {cmd}"

    async def copy_installers(
        self,
        files: list[File],
        installers: list[str],
        userid: int,
        env: Optional[Environment],
        args: Optional[dict] = None,
    ) -> bool:
        store = get_services().files
        instance = await self._get_inst_by_env(env)
        self._log_info("Copy installers:")

        name = ""
        if env is not None:
            name = env.name
        for file in files:
            self._log_info(f"Upload to folder: {file.localpath} {self.id}")
            await store.upload_to_docker_folder(
                file.localpath, file.name, self.id, self.id_owner
            )
            self._log_info(f"Upload env file: {files} {installers}")
            await store.create_docker_envfile(
                self.id, userid, self.id, name, files, installers
            )
        await self.set_extended_mode("Upload installers")
        if len(files) > 0 and instance is not None:
            for file in files:
                self._log_info(f"Filecopy: {file.id}")
                await instance.inst_vminvoke_upload(file.localpath, False)
        await self.set_extended_mode("Installers uploaded")
        return True

    # explicit: @dataclass would replace an inherited __repr__ with a field dump
    __repr__ = ObjectApiMixin.describe

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        Loggable.__init__(self, LogTarget.OBJECT)

    async def baseimage_finalize(self) -> QwebResult:
        self.object_state = "baseimage-final"
        if await self.update():
            return ok()
        return bad_request("Error during db update")

    async def environment_start(
        self,
        env: Environment,
        userid: int,
        connect: bool,
        object_mode: str = "",
        args=None,
    ) -> Optional[InstanceObject]:
        """Starts environment instance"""
        if args is None:
            args = {}
        if not await self.verify_demand(userid):
            return None
        inst = await self.env_start(env, userid, connect, object_mode, args, True)
        if inst is not None:
            return await self._return_connected_instance(connect)
        return None

    async def environment_run(
        self,
        env: Environment,
        userid: int,
        connect: bool,
        object_mode: str = "",
        args=None,
    ) -> Optional[InstanceObject]:
        """Runs environment instance"""
        if args is None:
            args = {}
        if not await self.verify_demand(userid):
            return None
        inst = await self.env_start(env, userid, connect, object_mode, args, True)
        if inst is not None:
            if object_mode != "":
                self.object_mode = "run-app"
                await self.update()
                await asyncio.sleep(3)
            if await self.execute_task(inst, env.env_target, args):
                await self.set_extended_mode("done")
            return await self._return_connected_instance(connect)
        return None


async def get_empty_container_object(userid: int, **kwargs) -> ContainerObject:
    """Creates empty Container object"""
    dict_args = await get_empty_object_dict(
        object_type="container", userid=userid, **kwargs
    )
    return ContainerObject(**dict_args)
