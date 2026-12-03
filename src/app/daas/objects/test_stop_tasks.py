"""Stopping an object ends the tasks that still work on it, BEFORE the workload is stopped."""

import asyncio
from types import SimpleNamespace
from unittest import mock

from app.daas.objects.base_object import DaasBaseObject
from app.daas.objects.test_object_lifecycle import LifecycleCase
from app.daas.services import set_services
from app.plugins.platform.phases.enums import PhasesSystemTask

# the world fakes replace the method; keep the real one for the tests of its logic
REAL_KILL = DaasBaseObject._kill_object_tasks


def scheduled(task, tasktype="other", running=True):
    return SimpleNamespace(task=task, tasktype=tasktype, running=running)


class StopOrderTest(LifecycleCase):
    async def test_container_tasks_end_before_the_container_stops(self):
        obj = self.container()
        inst = await self.running_instance(obj)
        order = []

        async def kill(self_):
            order.append("kill")

        real_stop = self.containers.stop_container

        async def stop_container(name, force):
            order.append("stop")
            return await real_stop(name, force)

        self.containers.stop_container = stop_container
        with mock.patch.object(DaasBaseObject, "_kill_object_tasks", kill):
            await obj.stop(inst, True)
        self.assertEqual(order[:2], ["kill", "stop"])

    async def test_vm_tasks_end_before_the_vm_stops(self):
        obj = self.machine()
        inst = await self.running_instance(obj)
        order = []

        async def kill(self_):
            order.append("kill")

        real_stop = self.hypervisor.stop_vm

        async def stop_vm(node, vmid):
            order.append("stop")
            return await real_stop(node, vmid)

        self.hypervisor.stop_vm = stop_vm
        with mock.patch.object(DaasBaseObject, "_kill_object_tasks", kill):
            await obj.stop(inst, True)
        self.assertEqual(order[:2], ["kill", "stop"])


class KillObjectTasksTest(LifecycleCase):
    def manager(self, *tasks):
        async def get_tasks_by_object(_id):
            return list(tasks)

        set_services(
            SimpleNamespace(
                tasks=SimpleNamespace(get_tasks_by_object=get_tasks_by_object)
            )
        )
        self.addCleanup(set_services, None)

    async def test_running_tasks_are_cancelled_and_finished_ones_are_left(self):
        running = asyncio.ensure_future(asyncio.sleep(10))
        done = asyncio.ensure_future(asyncio.sleep(10))
        self.manager(scheduled(running), scheduled(done, running=False))
        await REAL_KILL(self.container())
        await asyncio.sleep(0)
        self.assertTrue(running.cancelled())
        self.assertFalse(done.cancelled())
        done.cancel()

    async def test_the_clone_and_create_tasks_are_left_alone(self):
        clone = asyncio.ensure_future(asyncio.sleep(10))
        create = asyncio.ensure_future(asyncio.sleep(10))
        self.manager(
            scheduled(clone, PhasesSystemTask.PHASES_CLONE_FROM_APP.value),
            scheduled(create, PhasesSystemTask.PHASES_CREATE_FROM_APP.value),
        )
        await REAL_KILL(self.container())
        await asyncio.sleep(0)
        self.assertFalse(clone.cancelled() or create.cancelled())
        clone.cancel()
        create.cancel()

    async def test_the_task_that_does_the_stop_does_not_cancel_itself(self):
        me = asyncio.current_task()
        self.manager(scheduled(me))
        await REAL_KILL(self.container())
        await asyncio.sleep(0)
        self.assertFalse(me.cancelled())
