"""Configuration for objects"""

from dataclasses import dataclass
from typing import Optional

from app.daas.objects.config_shared import SharedConfigMixin
from app.daas.common.model import Environment, File
from app.daas.objects.env_machine import MachineEnvironmentBase


@dataclass(kw_only=True)
class MachineConfigBase(SharedConfigMixin, MachineEnvironmentBase):
    """Configuration for objects"""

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
