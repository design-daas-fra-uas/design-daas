"""Manages ressource limits"""

from dataclasses import dataclass, fields
from typing import Optional
from app.daas.common.model import RessourceInfo
from app.daas.db.database import Database
from app.daas.resources.info.hostinfo import Hostinfo
from app.daas.resources.info.objectinfo import Objectinfo
from app.daas.services import ServiceUnavailable, get_services
from app.kernel.logging import LogTarget, Loggable

UNLIMITED = -1

# What a user may use when nobody set a limit for them: a share of the server
USER_MAX_VMS = 2
USER_MAX_IMAGES = 5
USER_MAX_OBJECTS = 10
USER_CPU_DIVISOR = 4  # a quarter of the CPUs (at least 2)
USER_MEMORY_DIVISOR = (
    2  # half of the memory: one 4 GiB demo desktop must fit on a small host
)
USER_DISK_DIVISOR = 10  # a tenth of the disk


@dataclass
class RessourceLimitsConfig:
    """Overrides of the limits. A value that is not set comes from the server:
    the system limit is what the server has, a user without an own limit gets a
    share of it, an admin has no limit of their own. -1 means no limit.
    Memory and disk are in bytes."""

    sys_max_vms: Optional[int] = None
    sys_max_img: Optional[int] = None
    sys_max_obj: Optional[int] = None
    sys_cpu_max: Optional[int] = None
    sys_mem_max: Optional[int] = None
    sys_dsk_max: Optional[int] = None
    flb_max_vms: Optional[int] = None
    flb_max_img: Optional[int] = None
    flb_max_obj: Optional[int] = None
    flb_cpu_max: Optional[int] = None
    flb_mem_max: Optional[int] = None
    flb_dsk_max: Optional[int] = None
    log_verification: bool = False


# Keys of the earlier limits.toml: both are always on now
RETIRED_LIMIT_KEYS = ("enable_overcommit", "enable_fallback_userlimit")


def _pick(override: Optional[int], derived: int) -> int:
    return derived if override is None else override


def system_limit(host, cfg: RessourceLimitsConfig) -> RessourceInfo:
    """What the whole system may use: the server's CPUs, memory and disk"""
    cpus, memory, disk = _host_values(host)
    return RessourceInfo(
        -1,
        _pick(cfg.sys_max_vms, UNLIMITED),
        _pick(cfg.sys_max_img, UNLIMITED),
        _pick(cfg.sys_max_obj, UNLIMITED),
        _pick(cfg.sys_cpu_max, cpus),
        _pick(cfg.sys_mem_max, memory),
        _pick(cfg.sys_dsk_max, disk),
    )


def default_user_limit(host, cfg: RessourceLimitsConfig) -> RessourceInfo:
    """What a user without an own limit may use: a share of the server"""
    cpus, memory, disk = _host_values(host)
    share = lambda total, divisor: total if total == UNLIMITED else total // divisor
    return RessourceInfo(
        -1,
        _pick(cfg.flb_max_vms, USER_MAX_VMS),
        _pick(cfg.flb_max_img, USER_MAX_IMAGES),
        _pick(cfg.flb_max_obj, USER_MAX_OBJECTS),
        _pick(
            cfg.flb_cpu_max,
            cpus if cpus == UNLIMITED else max(2, cpus // USER_CPU_DIVISOR),
        ),
        _pick(cfg.flb_mem_max, share(memory, USER_MEMORY_DIVISOR)),
        _pick(cfg.flb_dsk_max, share(disk, USER_DISK_DIVISOR)),
    )


def _host_values(host) -> tuple[int, int, int]:
    """CPUs, memory and data disk of the server; no limit when it is not known"""
    if host is None:
        return UNLIMITED, UNLIMITED, UNLIMITED
    return host.max_cpus, host.max_memory, host.max_disk_space_data


class RessourceLimits(Loggable):
    """Manages ressource limits"""

    def __init__(self, config: RessourceLimitsConfig):
        Loggable.__init__(self, LogTarget.LIMIT)
        self.initialized = False
        self.overcommitted = False
        self.config = config
        self.limit_fallback: Optional[RessourceInfo] = None
        self.limit_system: Optional[RessourceInfo] = None
        self.limits_user: dict[int, RessourceInfo] = {}
        self.hosttool = Hostinfo()
        self.objtool = Objectinfo()
        self.dbase = Database()

    async def initialize(self):
        """Initializes system"""
        await self.objtool.initialize()
        await self.dbase.connect()
        host = await self.hosttool.read_host_ressources()
        if host is None:
            self._log_warn("Server resources not available: no system limit")
        self.limit_fallback = default_user_limit(host, self.config)
        self.limit_system = system_limit(host, self.config)
        self.overcommitted = await self.__exceeds_host(host)
        self.initialized = True
        self._log_info(
            f"Initialized: system {self.limit_system}, "
            f"user default {self.limit_fallback}, Overcommit={self.overcommitted}"
        )

    async def __exceeds_host(self, host) -> bool:
        """A configured system limit above what the server has"""
        if host is None or self.limit_system is None:
            return False
        server = RessourceInfo(
            -1,
            UNLIMITED,
            UNLIMITED,
            UNLIMITED,
            host.max_cpus,
            host.max_memory,
            host.max_disk_space_data,
        )
        return not await self.__verify_limits(self.limit_system, server)

    async def get_user_limit(self, userid: int) -> Optional[RessourceInfo]:
        """The limit of a user: their own entry, else none for an admin, else the default"""
        limit, _ = await self.get_user_limit_with_source(userid)
        return limit

    async def get_user_limit_with_source(
        self, userid: int
    ) -> tuple[Optional[RessourceInfo], str]:
        """The limit of a user and where it comes from: "user", "admin" or "fallback" (the default)"""
        limit = await self.dbase.get_limit(userid)
        if limit is not None:
            self._log_info(f"Userlimit found for {userid}")
            return limit, "user"
        if await self.__is_admin(userid):
            return RessourceInfo(userid, *([UNLIMITED] * 6)), "admin"
        self._log_info(f"No own limit for {userid}: using the default")
        return self.limit_fallback, "fallback"

    async def __is_admin(self, userid: int) -> bool:
        try:
            return await get_services().auth.is_admin(userid)
        except ServiceUnavailable:
            return False

    async def remove_user_limit(self, userid: int) -> Optional[RessourceInfo]:
        """Removes specified user limits if available"""
        self._log_info(f"Removing userlimit for {userid}")
        await self.dbase.delete_limit(userid)

    async def put_user_limit(
        self, userid: int, limit: RessourceInfo
    ) -> Optional[RessourceInfo]:
        """Removes specified user limits if available"""
        self._log_info(f"Put userlimit for {userid}")
        await self.dbase.create_limit(limit)

    async def list_user_limits(self) -> list[RessourceInfo]:
        """Removes specified user limits if available"""
        return await self.dbase.get_all_limits()

    async def verify_demand(self, userid: int, demand: RessourceInfo) -> bool:
        """Verfies demand against system and user limits"""
        self.__log_verification("Verify system ressources:")
        check_sys = await self.verify_demand_against_system(demand)
        self.__log_verification("Verify user ressources:")
        check_usr = await self.verify_demand_against_user(userid, demand)
        return check_sys and check_usr

    async def verify_demand_against_user(
        self, userid: int, demand: RessourceInfo
    ) -> bool:
        """Verfies demand against user limits"""
        userlimit = await self.get_user_limit(userid)
        if userlimit is None:
            self.__log_verification(f"No limit configured for user {userid}")
            return True
        objres = await self.objtool.get_objectinfo_user(userid)
        if objres is None:
            self.__log_verification(f"Objectinfo not available for user {userid}")
            return False
        sys_res = RessourceInfo(
            userid,
            objres.object_vms,
            objres.object_images,
            objres.objects,
            objres.utilized_cpus,
            objres.utilized_memory,
            objres.utilized_diskspace,
        )
        sys_res.add(demand)
        return await self.__verify_limits(sys_res, userlimit)

    async def verify_demand_against_system(self, demand: RessourceInfo) -> bool:
        """Verfies demand against system limits"""
        if self.limit_system is None:
            if self.config.log_verification:
                self._log_warn("Systemlimit not available")
            return False

        objres = await self.objtool.get_objectinfo_system()
        sys_res = RessourceInfo(
            -1,
            objres.object_vms,
            objres.object_images,
            objres.objects,
            objres.utilized_cpus,
            objres.utilized_memory,
            objres.utilized_diskspace,
        )
        sys_res.add(demand)
        self._log_debug(f"Verify objres: {objres}")
        self._log_debug(f"Verify sysres: {sys_res}")
        self._log_debug(f"Verify demand: {demand}")
        return await self.__verify_limits(sys_res, self.limit_system)

    async def __verify_limits(
        self, demand: RessourceInfo, limit: RessourceInfo
    ) -> bool:
        result = True
        failed = ""
        for field in fields(limit):
            fieldname = field.name
            if fieldname == "id_owner":
                continue

            limit_value = getattr(limit, fieldname)
            demand_value = getattr(demand, fieldname)
            checked = await self.__verify_limit(demand_value, limit_value)
            if checked is False:
                self.__log_verification(
                    f"Limit {fieldname} exceeded: {demand_value} > {limit_value}"
                )
                failed = fieldname
                result = False
        if result is True:
            self.__log_verification("Check OK")
        else:
            self.__log_verification(f"Check Failed : {failed}")

        return result

    async def __verify_limit(self, demand: int, limit: int):
        result = False
        if limit == -1:
            result = True
        elif limit >= demand:
            result = True
        return result

    def __log_verification(self, msg: str):
        if self.config.log_verification:
            self._log_info(msg)
