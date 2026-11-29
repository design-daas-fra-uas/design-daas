"""Configuration steps that container and machine objects share, written once.

Two small differences are kept on purpose and are set per class:
  APPEND_TO_OBJECT_LISTS  containers add new apps/tasks to the object's list, machines replace it
  TASK_STATUS             text shown while a task runs
"""

import json
from typing import Optional

from app.daas.common.model import Environment
from app.daas.objects.object_instance import InstanceObject
from app.daas.services import get_services


class SharedConfigMixin:
    """configure_*, execute_* of the configuration phase"""

    APPEND_TO_OBJECT_LISTS = False
    TASK_STATUS = "Execute Task: {cmd}"

    @staticmethod
    def _parse_list(obj: Optional[str]) -> list:
        if obj is not None and obj != "":
            return json.loads(obj)
        return []

    @staticmethod
    def _merged(current: list, new: list) -> list:
        if len(current) == 0:
            return new
        current.extend(new)
        return current

    async def configure_applist(
        self, obj: str, env: Optional[Environment], args: dict
    ) -> bool:
        """Configures applist"""
        dbase = await get_services().database()
        new = self._parse_list(obj)
        if env is None:
            if self.APPEND_TO_OBJECT_LISTS:
                self.object_apps = self._merged(self.object_apps, new)
            else:
                self.object_apps = new
            return await dbase.update_daas_object(self)
        env.env_apps = self._merged(env.env_apps, new)
        return await dbase.update_environment(env)

    async def configure_tasklist(
        self, obj: str, env: Optional[Environment], args: dict
    ) -> bool:
        dbase = await get_services().database()
        new = self._parse_list(obj)
        if env is None:
            if self.APPEND_TO_OBJECT_LISTS:
                self.object_tasks = self._merged(self.object_tasks, new)
            else:
                self.object_tasks = new
            return await dbase.update_daas_object(self)
        env.env_tasks = self._merged(env.env_tasks, new)
        return await dbase.update_environment(env)

    async def configure_target(
        self, obj: str, env: Optional[Environment], args: Optional[dict] = None
    ) -> bool:
        dbase = await get_services().database()
        jsonargs = {}
        if obj is not None and obj != "":
            data = json.loads(obj)
            if "name" in data and data["name"] != "":
                jsonargs = data
        if env is None:
            self.object_target = jsonargs
            return await dbase.update_daas_object(self)
        env.env_target = jsonargs
        return await dbase.update_environment(env)

    async def execute_tasks(
        self, installers: list[str], env: Optional[Environment], args: dict
    ) -> bool:
        tasks = self.object_tasks
        instance = await self._get_inst_by_env(env)
        if env is not None and env.env_tasks != []:
            tasks = env.env_tasks
        if instance is None:
            self._log_warn("Skipping task execution (instance=None)")
            return True
        for task in tasks:
            ttype = task["type"]
            executed = await self.execute_task(instance, task, task["args"])
            self._log_info(
                f"Task executed! Type: '{ttype}' CMD: '{task['cmd']}'", executed
            )
            await self.set_extended_mode(f"Task executed: {ttype}")
        await self.set_extended_mode("Installation finished")
        return True

    async def execute_task(
        self, instance: InstanceObject, task: dict, reqargs: dict
    ) -> bool:
        ret = None
        ttype = task.get("type", "exec_app")
        cmd = task["cmd"]
        args = task["args"]
        if cmd != "":
            await self.set_extended_mode(self.TASK_STATUS.format(cmd=cmd))
        if ttype == "exec_ssh":
            ret = await instance.inst_vminvoke_ssh(cmd, args)
        elif ttype == "exec_app":
            ret = await instance.inst_vminvoke_app(cmd, args)
        elif ttype == "exec_cmd":
            ret = await instance.inst_vminvoke_cmd(cmd, args)
        elif ttype == "os_install":
            ret = await instance.inst_vminvoke_ospackage("install", f"{cmd}")
        elif ttype == "os_uninstall":
            ret = await instance.inst_vminvoke_ospackage("uninstall", f"{cmd}")
        if ret is not None and ret.response_code == 200:
            return True
        self._log_error(f"Task {ttype} failed: {ret}", 1)
        return False
