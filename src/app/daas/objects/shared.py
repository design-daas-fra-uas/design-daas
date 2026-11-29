"""Behaviour that container and machine objects share, written once.

These methods used to be copied word for word into both class chains.
"""

from typing import Optional

from app.daas.common.model import Environment
from app.daas.objects.object_instance import InstanceObject
from app.daas.services import get_services


class SharedObjectMixin:
    """Environment lookups and the argument check of a clone, the same for every kind of object"""

    async def _phase_clone_check_args(self, args: dict) -> bool:
        required = ["id", "newid", "name"]
        for k in required:
            if k not in args:
                self._log_error(f"Required argument missing: {k}", 1)
                return False
        return await self._phase_new_check_id(args)

    async def env_get(
        self, name: str, args: Optional[dict] = None
    ) -> Optional[Environment]:
        """Returns specified environment"""
        args = args if args is not None else {}

        dbase = await get_services().database()
        return await dbase.get_environment_by_name(self.id, name)

    async def envs_get(self, args: dict) -> list[Environment]:

        dbase = await get_services().database()
        return await dbase.get_environments_by_object(self.id)

    async def env_stop(
        self, env: Environment, force: bool, args: Optional[dict] = None
    ) -> bool:
        """Stops environment instance"""
        args = args if args is not None else {}

        dbase = await get_services().database()
        instance_env = await dbase.get_instance_by_envid(env.id)
        await self._kill_object_tasks()
        if instance_env is not None:
            return await self.stop(instance_env, force)
        return True

    async def _get_inst_by_env(
        self, env: Optional[Environment]
    ) -> Optional[InstanceObject]:

        dbase = await get_services().database()
        if env is None:
            return await dbase.get_instance_by_objid(self.id)
        else:
            return await dbase.get_instance_by_envid(env.id)
