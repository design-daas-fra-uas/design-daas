"""Configuration for objects"""

from dataclasses import dataclass
from typing import Optional
from app.daas.common.enums import BackendName
from app.daas.objects.config_shared import SharedConfigMixin
from app.daas.common.model import Environment, File
from app.daas.objects.env_container import ContainerEnvironmentBase
from app.daas.storage.filestore import Filestore
from app.qweb.common.qweb_tools import get_backend_component


@dataclass(kw_only=True)
class ContainerConfigBase(SharedConfigMixin, ContainerEnvironmentBase):
    """Configuration for objects"""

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
        store = await get_backend_component(BackendName.FILE, Filestore)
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
