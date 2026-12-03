"""Limits: the server's resources are the system limit, users get a share, admins have none of their own"""

import unittest
from types import SimpleNamespace

from app.daas.common.model import RessourceInfo
from app.daas.resources.limits.ressource_limits import (
    RessourceLimits,
    RessourceLimitsConfig,
    default_user_limit,
    system_limit,
)
from app.daas.services import Services, set_services

GIB = 1024**3
HOST = SimpleNamespace(max_cpus=16, max_memory=16 * GIB, max_disk_space_data=1000 * GIB)


class FakeDb:
    def __init__(self, own=None):
        self.own = own or {}

    async def connect(self):
        pass

    async def get_limit(self, userid):
        return self.own.get(userid)

    async def get_all_limits(self):
        return list(self.own.values())


class FakeHost:
    def __init__(self, host=HOST):
        self.host = host

    async def read_host_ressources(self):
        return self.host


class FakeObjects:
    async def initialize(self):
        pass


class FakeAuth:
    def __init__(self, admins=()):
        self.admins = set(admins)

    async def is_admin(self, user_id):
        return user_id in self.admins


class DerivedLimitsTest(unittest.TestCase):
    def test_the_system_limit_is_what_the_server_has(self):
        limit = system_limit(HOST, RessourceLimitsConfig())
        self.assertEqual(
            (limit.cpu_max, limit.mem_max, limit.dsk_max), (16, 16 * GIB, 1000 * GIB)
        )
        self.assertEqual(
            (limit.vm_max, limit.container_max, limit.obj_max), (-1, -1, -1)
        )

    def test_a_user_gets_a_share_of_the_server(self):
        limit = default_user_limit(HOST, RessourceLimitsConfig())
        self.assertEqual((limit.vm_max, limit.container_max, limit.obj_max), (2, 5, 10))
        self.assertEqual(limit.cpu_max, 4)
        self.assertEqual(limit.mem_max, 8 * GIB)
        self.assertEqual(limit.dsk_max, 100 * GIB)

    def test_a_user_on_a_small_host_still_fits_one_demo_desktop(self):
        host = SimpleNamespace(
            max_cpus=16, max_memory=15_525_384_192, max_disk_space_data=900 * GIB
        )
        limit = default_user_limit(host, RessourceLimitsConfig())
        self.assertGreaterEqual(limit.mem_max, 4 * GIB)

    def test_a_small_server_still_gives_a_user_two_cpus(self):
        small = SimpleNamespace(max_cpus=4, max_memory=8 * GIB, max_disk_space_data=GIB)
        self.assertEqual(default_user_limit(small, RessourceLimitsConfig()).cpu_max, 2)

    def test_a_value_in_the_config_wins(self):
        cfg = RessourceLimitsConfig(sys_cpu_max=8, flb_max_vms=1, flb_mem_max=-1)
        self.assertEqual(system_limit(HOST, cfg).cpu_max, 8)
        user = default_user_limit(HOST, cfg)
        self.assertEqual((user.vm_max, user.mem_max), (1, -1))

    def test_without_host_numbers_nothing_is_limited(self):
        self.assertEqual(system_limit(None, RessourceLimitsConfig()).cpu_max, -1)
        self.assertEqual(default_user_limit(None, RessourceLimitsConfig()).mem_max, -1)


class UserLimitTest(unittest.IsolatedAsyncioTestCase):
    async def make(self, own=None, admins=(), config=None, host=HOST):
        limits = RessourceLimits(config or RessourceLimitsConfig())
        limits.dbase = FakeDb(own)
        limits.hosttool = FakeHost(host)
        limits.objtool = FakeObjects()
        set_services(Services(auth=FakeAuth(admins)))
        self.addCleanup(set_services, None)
        await limits.initialize()
        return limits

    async def test_an_own_entry_is_used_first_even_for_an_admin(self):
        mine = RessourceInfo(7, 1, 1, 1, 1, 1, 1)
        limits = await self.make(own={7: mine}, admins={7})
        self.assertEqual(await limits.get_user_limit_with_source(7), (mine, "user"))

    async def test_an_admin_without_an_entry_has_no_limit(self):
        limits = await self.make(admins={1})
        limit, source = await limits.get_user_limit_with_source(1)
        self.assertEqual(source, "admin")
        self.assertEqual(
            (limit.vm_max, limit.cpu_max, limit.mem_max, limit.dsk_max),
            (-1, -1, -1, -1),
        )

    async def test_any_other_user_gets_the_default_share(self):
        limits = await self.make(admins={1})
        limit, source = await limits.get_user_limit_with_source(7)
        self.assertEqual(source, "fallback")
        self.assertEqual(limit.cpu_max, 4)

    async def test_an_unreachable_auth_service_means_a_normal_user(self):
        limits = await self.make()
        set_services(Services())  # no auth service configured
        self.assertEqual((await limits.get_user_limit_with_source(1))[1], "fallback")

    async def test_the_demand_of_an_admin_is_checked_against_the_system_only(self):
        limits = await self.make(admins={1})
        info = SimpleNamespace(
            object_vms=0,
            object_images=0,
            objects=0,
            utilized_cpus=0,
            utilized_memory=0,
            utilized_diskspace=0,
        )

        async def usage(userid=None):
            return info

        limits.objtool.get_objectinfo_user = usage
        limits.objtool.get_objectinfo_system = usage
        big = RessourceInfo(
            1, 1, 0, 1, 12, 8 * GIB, 50 * GIB
        )  # more than a normal user may use
        self.assertTrue(await limits.verify_demand(1, big))
        self.assertFalse(await limits.verify_demand(7, big))

    async def test_a_system_limit_above_the_server_is_called_overcommit(self):
        limits = await self.make(config=RessourceLimitsConfig(sys_cpu_max=60))
        self.assertTrue(limits.overcommitted)
        self.assertFalse((await self.make()).overcommitted)


if __name__ == "__main__":
    unittest.main()
