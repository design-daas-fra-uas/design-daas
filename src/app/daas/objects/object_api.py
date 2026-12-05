"""
QwebResult wrappers shared by MachineObject and ContainerObject: each one
calls the object's own implementation (configure_*, copy_installers, ...)
and turns its result into an API answer.
"""

from typing import Optional
from app.daas.common.model import Environment, File
from app.daas.objects.base_object import LIMIT_REACHED
from app.kernel.results import QwebResult
from app.kernel.results import bad_request, ok
from app.daas.services import get_services


class ObjectApiMixin:
    """API answers of a DaaS object (see module docstring)"""

    # pylint: disable=no-member

    async def baseimage_create(self, args: dict) -> QwebResult:
        """Creates the base image when the owner's limits allow it"""
        # The new object still holds the numbers in the units of the API
        self.hw_cpus, self.hw_memory, self.hw_disksize = self.requested_size(args)
        if not await self.verify_demand(args["id_owner"], new_object=True):
            return bad_request(LIMIT_REACHED)
        code, str_out, str_err = await self.create(args)
        status = 200 if code == 0 else 400
        return QwebResult(status, {}, code, f"{str_out}{str_err}")

    async def baseimage_clone(self, oldid: str, args: dict) -> QwebResult:
        """Clones oldid into this object when the owner's limits allow it"""
        if not await self.verify_demand(args["id_owner"], new_object=True):
            return bad_request(LIMIT_REACHED)
        code, str_out, str_err = await self.clone(oldid, args)
        status = 200 if code == 0 else 400
        return QwebResult(status, {}, code, f"{str_out}{str_err}")

    async def environment_create(self, args: dict) -> QwebResult:
        """Creates an environment of this object"""
        env = await self.env_create([], [], args)
        if env is not None:
            return ok(vars(env))
        return bad_request("Env not created")

    async def environment_stop(
        self, env: Environment, force: bool, args: dict
    ) -> QwebResult:
        """Stops the instance of an environment"""
        if await self.env_stop(env, force, args):
            return ok(response_url="-")
        return bad_request("Env not stopped")

    async def cfg_applist(
        self, obj: str, env: Optional[Environment], args: dict
    ) -> QwebResult:
        """Sets the app list (JSON) of the object or environment"""
        if await self.configure_applist(obj, env, args):
            return ok()
        return bad_request("Error on applist config")

    async def cfg_tasklist(
        self, obj: str, env: Optional[Environment], args: dict
    ) -> QwebResult:
        """Sets the task list (JSON) of the object or environment"""
        if await self.configure_tasklist(obj, env, args):
            return ok()
        return bad_request("Error on tasklist config")

    async def cfg_set_target(
        self, obj: str, env: Optional[Environment], args: dict
    ) -> QwebResult:
        """Sets the start target (JSON) of the object or environment"""
        if await self.configure_target(obj, env, args):
            return ok()
        return bad_request("Error on target config")

    async def cfg_install(
        self,
        files: list[File],
        installers: list[str],
        userid: int,
        env: Optional[Environment],
        args: dict,
    ) -> QwebResult:
        """Copies the installers, then runs them"""
        if await self.copy_installers(files, installers, userid, env, args):
            if await self.execute_tasks(installers, env, args):
                return ok()
        return bad_request("error on installation")

    async def update(self) -> bool:
        """Writes the object to the database"""

        dbase = await get_services().database()
        return await dbase.update_daas_object(self)

    async def environment_finalize(self, env: Environment, args: dict) -> QwebResult:
        if await self.env_finalize(env, args):
            return ok()
        return bad_request("Env not finalized")

    async def environment_delete(self, env: Environment, args: dict) -> QwebResult:
        if await self.env_delete(env, args):
            return ok(vars(env))
        return bad_request("Env not deleted")

    async def environment_get(self, name: str, args: dict) -> QwebResult:
        env = await self.env_get(name, args)
        if env is not None:
            return ok(vars(env))
        return bad_request("No env")

    async def environments_get(self, args: dict) -> QwebResult:
        envs = await self.envs_get(args)
        return ok([vars(env) for env in envs])

    def describe(self) -> str:
        """Class name and identity, used by __repr__ of the object classes"""
        return (
            f"{self.__class__.__qualname__}"
            f"(id={self.id},name={self.id_user},"
            f"obj_type={self.object_type},os_type={self.os_type})"
        )
