"""Configuration for a containerized app using Guacamole."""

import asyncio
from dataclasses import dataclass
from typing import Optional
from app.daas.common.model import Environment
from app.daas.db.db_mappings import ORMMappingType, ORMModelDomain
from app.daas.objects.config_factory import get_empty_object_dict
from app.daas.objects.config_container import ContainerConfigBase
from app.daas.objects.object_api import ObjectApiMixin
from app.daas.objects.object_instance import InstanceObject
from app.kernel.logging import LogTarget, Loggable
from app.kernel.results import QwebResult
from app.kernel.results import bad_request, ok


@ORMModelDomain(ORMMappingType.Container)
@dataclass(kw_only=True)
class ContainerObject(ObjectApiMixin, ContainerConfigBase):
    """Configuration for a containerized app using Guacamole."""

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
