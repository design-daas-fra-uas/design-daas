"""Characterization tests of the object lifecycle (start, stop, delete, limits).

They pin down what the code does TODAY, against in-memory fakes, so the structure of the object
classes (P7) can change without changing behaviour. A test that looks odd documents a bug that is
deliberately NOT fixed here; those are marked KNOWN BUG and listed in REFACTOR_PLAN.md.
"""

from unittest import mock

from app.daas.common.model import RessourceInfo
from app.daas.objects.object_instance import InstanceObject
from app.daas.testing.fakes import FakeBroker, ObjectWorldTestCase
from app.plugins.platform.phases.enums import PhasesSystemTask

POSTBOOT = PhasesSystemTask.PHASES_POSTBOOT_ACTIONS.value


class LifecycleCase(ObjectWorldTestCase):
    def setUp(self):
        super().setUp()
        # the instance is a real object; its connection to the viewer is not part of this test
        patch = mock.patch.object(
            InstanceObject, "disconnect", mock.AsyncMock(return_value=True)
        )
        self.disconnect = patch.start()
        self.addCleanup(patch.stop)

    async def running_instance(self, obj, env=None, host="172.17.0.9", container=""):
        inst = obj._create_new_instance(
            app=obj,
            env=env,
            id_owner=5,
            host=host,
            container=container,
            created_at=mock.ANY,
        )
        await self.db.create_instance(inst)
        self.db.calls.clear()
        return inst


class VerifyDemandTest(LifecycleCase):
    async def test_a_running_instance_needs_nothing_on_top(self):
        obj = self.container()
        await self.running_instance(obj)
        self.limits.allow = False
        self.assertTrue(await obj.verify_demand(5))
        self.assertEqual(self.limits.asked, [])

    async def test_a_new_container_asks_for_one_container_with_its_hardware(self):
        obj = self.container()
        self.assertTrue(await obj.verify_demand(5, new_object=True))
        user, info = self.limits.asked[0]
        self.assertEqual(user, 5)
        # (owner, vms, containers, objects, cpus, memory, disk)
        self.assertEqual(
            info, RessourceInfo(5, 0, 1, 1, obj.hw_cpus, obj.hw_memory, obj.hw_disksize)
        )

    async def test_starting_an_existing_object_adds_only_its_hardware(self):
        obj = self.container()
        await obj.verify_demand(5)
        _, info = self.limits.asked[0]
        self.assertEqual(
            info, RessourceInfo(5, 0, 0, 0, obj.hw_cpus, obj.hw_memory, obj.hw_disksize)
        )

    async def test_an_instance_of_another_user_does_not_skip_the_check(self):
        obj = self.container()
        await self.running_instance(obj)
        self.limits.allow = False
        self.assertFalse(await obj.verify_demand(6))

    async def test_a_new_machine_asks_for_one_vm(self):
        obj = self.machine()
        await obj.verify_demand(5, new_object=True)
        _, info = self.limits.asked[0]
        self.assertEqual((info.vm_max, info.container_max, info.obj_max), (1, 0, 1))

    async def test_the_limits_can_refuse(self):
        self.limits.allow = False
        self.assertFalse(await self.container().verify_demand(5))


class ContainerStartTest(LifecycleCase):
    async def test_start_runs_the_container_and_records_a_booting_instance(self):
        obj = self.container()
        inst = await obj.start(5, object_mode="run-app")
        self.assertIsNotNone(inst)
        tag = "daas.contx11"
        start = [c for c in self.containers.calls if c[0] == "start_container"][0]
        # the memory handed to docker is the size of the object, in bytes (4 GiB)
        self.assertEqual(
            start,
            (
                "start_container",
                obj.id_docker,
                tag,
                obj.hw_cpus,
                obj.hw_memory,
                False,
                [],
                [],
            ),
        )
        self.assertEqual(
            (inst.id_app, inst.host, inst.id_owner), (obj.id, "172.17.0.9", 5)
        )
        self.assertEqual(inst.container, tag)
        self.assertEqual(
            (obj.object_mode, obj.object_mode_extended), ("run-app", "booting")
        )
        self.assertEqual(self.system_tasks, [(POSTBOOT, 5, obj.id, inst.id)])
        self.assertIn(
            ("update_daas_object", obj.id, "run-app", "booting"), self.db.calls
        )

    async def test_start_is_refused_without_changing_anything(self):
        self.limits.allow = False
        obj = self.container()
        self.assertIsNone(await obj.start(5))
        self.assertEqual(self.containers.calls, [])
        self.assertEqual(self.db.instances, {})

    async def test_a_container_that_does_not_start_leaves_no_instance(self):
        self.containers.start_code = 1
        obj = self.container()
        self.assertIsNone(await obj.start(5))
        self.assertEqual(self.db.instances, {})
        self.assertEqual(self.system_tasks, [])

    async def test_starting_again_stops_the_running_instance_first(self):
        obj = self.container()
        old = await self.running_instance(obj, container="daas.contx11")
        inst = await obj.start(5)
        self.assertIsNotNone(inst)
        self.disconnect.assert_awaited_once_with(True)
        names = [c[0] for c in self.containers.calls]
        self.assertLess(names.index("stop_container"), names.index("start_container"))
        self.assertNotIn(old.id, self.db.instances)

    async def test_keep_connections_does_not_stop_the_old_instance(self):
        obj = self.container()
        await self.running_instance(obj)
        await obj.start(5, keep_connections=True)
        self.disconnect.assert_not_awaited()


class ContainerStopTest(LifecycleCase):
    async def test_stop_disconnects_stops_the_container_and_forgets_the_instance(self):
        obj = self.container()
        inst = await self.running_instance(obj)
        self.assertTrue(await obj.stop(inst, True))
        self.disconnect.assert_awaited_once_with(True)
        self.assertIn(("stop_container", "daas.contx11", True), self.containers.calls)
        self.assertEqual(self.db.instances, {})
        self.assertEqual(
            (obj.object_mode, obj.object_mode_extended), ("stopped", "stopped")
        )

    async def test_an_instance_of_an_environment_stops_the_environment_container(self):
        obj = self.container()
        env = obj._create_new_environment(obj, "work", "", mock.ANY)
        await self.db.create_environment(env)
        inst = await self.running_instance(obj, env=env)
        await obj.stop(inst, False)
        self.assertIn(
            ("stop_container", "daas.contx11.work", False), self.containers.calls
        )


class ContainerImageTest(LifecycleCase):
    async def test_build_maps_the_result(self):
        result = await self.container().image_build()
        self.assertEqual(
            (result.response_code, result.sys_exitcode, result.sys_log),
            (200, 0, "built"),
        )
        self.assertEqual(
            self.containers.calls[-1][0:3:2], ("build_image", "daas.contx11")
        )

    async def test_status_returns_the_image_attributes(self):
        result = await self.container().status_container()
        self.assertEqual(
            (result.response_code, result.response_data), (200, {"Id": "daas.contx11"})
        )

    async def test_delete_maps_success_and_failure(self):
        obj = self.container()
        self.assertEqual((await obj.image_delete()).response_code, 200)
        self.containers.delete_image_result = type(self.containers.delete_image_result)(
            1, "", "boom"
        )
        failed = await obj.image_delete()
        self.assertEqual(
            (failed.response_code, failed.sys_exitcode, failed.sys_log),
            (400, 1, "boom"),
        )


class ContainerDeleteTest(LifecycleCase):
    async def test_delete_stops_the_container_then_removes_image_and_row(self):
        obj = self.container()
        self.assertTrue(await obj.delete())
        self.assertEqual(
            [c[0] for c in self.containers.calls], ["stop_container", "delete_image"]
        )
        self.assertNotIn(obj.id, self.db.objects)

    async def test_an_image_that_is_already_gone_still_removes_the_row(self):
        obj = self.container()
        self.containers.delete_image_result = type(self.containers.delete_image_result)(
            1, "", "Image not found"
        )
        self.assertTrue(await obj.delete())
        self.assertNotIn(obj.id, self.db.objects)

    async def test_a_failed_image_delete_keeps_the_row(self):
        obj = self.container()
        self.containers.delete_image_result = type(self.containers.delete_image_result)(
            1, "", "in use"
        )
        self.assertFalse(await obj.delete())
        self.assertIn(obj.id, self.db.objects)

    async def test_baseimage_delete_stops_a_running_instance_first(self):
        obj = self.container()
        await self.running_instance(obj)
        result = await obj.baseimage_delete()
        self.assertEqual(result.response_code, 200)
        self.disconnect.assert_awaited_once_with(True)


class BaseimageApiTest(LifecycleCase):
    async def test_baseimage_start_and_stop(self):
        obj = self.container()
        inst = await obj.baseimage_start(5, connect=False, object_mode="run-app")
        self.assertIsNotNone(inst)
        result = await obj.baseimage_stop(inst, False)
        self.assertEqual(result.response_code, 200)

    async def test_status_hides_the_excluded_properties(self):
        status = await self.container().status()
        self.assertNotIn("os_password", status)
        self.assertIn("id", status)


class MachineLifecycleTest(LifecycleCase):
    async def test_start_boots_the_vm_and_records_an_instance_at_its_address(self):
        obj = self.machine()
        inst = await obj.start(5, object_mode="run-app")
        self.assertIsNotNone(inst)
        self.assertIn(("start_vm", "pve", obj.id_proxmox), self.hypervisor.calls)
        self.assertEqual(inst.host, f"192.168.223.{obj.id_proxmox}")
        self.assertEqual(inst.container, "")
        self.assertEqual(self.system_tasks, [(POSTBOOT, 5, obj.id, inst.id)])
        self.assertEqual(obj.object_mode_extended, "booting")

    async def test_a_vm_that_does_not_start_leaves_no_instance(self):
        self.hypervisor.start_status = 500
        obj = self.machine()
        self.assertIsNone(await obj.start(5))
        self.assertEqual(self.db.instances, {})

    async def test_start_is_refused_by_the_limits(self):
        self.limits.allow = False
        self.assertIsNone(await self.machine().start(5))
        self.assertEqual(self.hypervisor.calls, [])

    async def test_stop_stops_the_vm_of_the_instance(self):
        obj = self.machine()
        inst = await self.running_instance(obj, host=f"192.168.223.{obj.id_proxmox}")
        self.assertTrue(await obj.stop(inst, True))
        self.assertIn(("stop_vm", "pve", obj.id_proxmox), self.hypervisor.calls)
        self.assertEqual(self.db.instances, {})
        self.assertEqual(obj.object_mode, "stopped")

    async def test_delete_removes_the_vm_and_the_row(self):
        obj = self.machine()
        self.assertTrue(await obj.delete())
        self.assertIn(("delete_vm", "pve", obj.id_proxmox), self.hypervisor.calls)
        self.assertNotIn(obj.id, self.db.objects)

    async def test_a_vm_that_is_already_gone_still_removes_the_row(self):
        from app.daas.ports.hypervisor import HypervisorResponse

        obj = self.machine()
        self.hypervisor.delete_reply = (HypervisorResponse(500), {})
        self.hypervisor.vms = [{"vmid": 999}]
        self.assertTrue(await obj.delete())
        self.assertNotIn(obj.id, self.db.objects)

    async def test_a_vm_that_cannot_be_deleted_keeps_the_row(self):
        from app.daas.ports.hypervisor import HypervisorResponse

        obj = self.machine()
        self.hypervisor.delete_reply = (HypervisorResponse(500), {})
        self.hypervisor.vms = [{"vmid": obj.id_proxmox}]
        self.assertFalse(await obj.delete())
        self.assertIn(obj.id, self.db.objects)


class SharedEnvironmentAndConfigTest(LifecycleCase):
    """The methods that container and machine objects implement identically today.

    Every test runs for both kinds, so a later merge of the two classes keeps both behaviours.
    """

    def kinds(self):
        return {"container": self.container(), "machine": self.machine()}

    def environment(self, obj, name="work"):
        return obj._create_new_environment(obj, name, "", mock.ANY)

    async def test_env_get_finds_an_environment_by_name_of_this_object(self):
        for kind, obj in self.kinds().items():
            with self.subTest(kind):
                env = self.environment(obj)
                await self.db.create_environment(env)
                self.assertIs(await obj.env_get("work"), env)
                self.assertIsNone(await obj.env_get("other"))
                await self.db.delete_environment(env)

    async def test_envs_get_lists_the_environments_of_this_object_only(self):
        a, b = self.container(), self.machine()
        env_a, env_b = self.environment(a, "a"), self.environment(b, "b")
        await self.db.create_environment(env_a)
        await self.db.create_environment(env_b)
        self.assertEqual(await a.envs_get({}), [env_a])
        self.assertEqual(await b.envs_get({}), [env_b])

    async def test_env_finalize_marks_the_environment_final(self):
        for kind, obj in self.kinds().items():
            with self.subTest(kind):
                env = self.environment(obj)
                self.assertTrue(await obj.env_finalize(env, {}))
                self.assertEqual(env.state, "environment-final")
                self.assertIn(
                    ("update_environment", env.id, "environment-final"), self.db.calls
                )

    async def test_DIFFERENCE_a_machine_takes_a_snapshot_first_and_needs_it_to_work(
        self,
    ):
        from app.daas.ports.hypervisor import HypervisorResponse

        obj = self.machine()
        env = self.environment(obj)
        await obj.env_finalize(env, {})
        self.assertIn(
            ("create_snapshot", "pve", obj.id_proxmox, "work", ""),
            self.hypervisor.calls,
        )
        self.hypervisor.snapshot_reply = (HypervisorResponse(500), {})
        env2 = self.environment(obj, "second")
        self.assertFalse(await obj.env_finalize(env2, {}))
        self.assertNotEqual(env2.state, "environment-final")

    async def test_DIFFERENCE_a_container_does_not_use_the_hypervisor_to_finalize(self):
        obj = self.container()
        await obj.env_finalize(self.environment(obj), {})
        self.assertEqual(self.hypervisor.calls, [])

    async def test_configure_target_args_are_optional_for_both(self):
        import inspect

        for kind, obj in self.kinds().items():
            with self.subTest(kind):
                param = inspect.signature(obj.configure_target).parameters["args"]
                self.assertIsNone(param.default)

    async def test_env_stop_stops_the_instance_of_the_environment(self):
        for kind, obj in self.kinds().items():
            with self.subTest(kind):
                env = self.environment(obj)
                await self.db.create_environment(env)
                inst = await self.running_instance(
                    obj, env=env, container="daas.x.work"
                )
                self.assertTrue(await obj.env_stop(env, True))
                self.assertNotIn(inst.id, self.db.instances)
                self.disconnect.assert_awaited_with(True)

    async def test_env_stop_without_an_instance_is_fine(self):
        for kind, obj in self.kinds().items():
            with self.subTest(kind):
                self.assertTrue(await obj.env_stop(self.environment(obj), True))

    async def test_configure_target_for_the_object_or_an_environment(self):
        for kind, obj in self.kinds().items():
            with self.subTest(kind):
                self.assertTrue(
                    await obj.configure_target(
                        '{"name": "calc", "cmd": "c", "args": ""}', None, {}
                    )
                )
                self.assertEqual(
                    obj.object_target, {"name": "calc", "cmd": "c", "args": ""}
                )
                # no name, an empty string and None all clear the target
                await obj.configure_target('{"cmd": "c"}', None, {})
                self.assertEqual(obj.object_target, {})
                await obj.configure_target("", None, {})
                self.assertEqual(obj.object_target, {})
                env = self.environment(obj)
                await obj.configure_target('{"name": "n"}', env, {})
                self.assertEqual(env.env_target, {"name": "n"})
                self.assertIn(("update_environment", env.id, env.state), self.db.calls)

    async def test_the_instance_of_an_object_or_of_an_environment(self):
        for kind, obj in self.kinds().items():
            with self.subTest(kind):
                self.assertIsNone(await obj._get_inst_by_env(None))
                inst = await self.running_instance(obj)
                self.assertIs(await obj._get_inst_by_env(None), inst)
                env = self.environment(obj)
                env_inst = await self.running_instance(obj, env=env)
                self.assertIs(await obj._get_inst_by_env(env), env_inst)
                self.db.instances.clear()

    async def test_the_environment_answers_map_to_results(self):
        for kind, obj in self.kinds().items():
            with self.subTest(kind):
                env = self.environment(obj)
                await self.db.create_environment(env)
                got = await obj.environment_get("work", {})
                self.assertEqual(
                    (got.response_code, got.response_data["name"]), (200, "work")
                )
                self.assertEqual(
                    (await obj.environment_get("nope", {})).response_code, 400
                )
                listed = await obj.environments_get({})
                self.assertEqual([e["name"] for e in listed.response_data], ["work"])
                fin = await obj.environment_finalize(env, {})
                self.assertEqual(fin.response_code, 200)
                await self.db.delete_environment(env)

    async def test_repr_names_the_class_and_the_object(self):
        container, machine = self.container(), self.machine()
        self.assertTrue(
            repr(container).startswith(
                "ContainerObject(id=contx11,name=x11container,obj_type=container"
            )
        )
        self.assertTrue(repr(machine).startswith("MachineObject(id="))


class CloneArgumentCheckTest(LifecycleCase):
    async def test_the_clone_arguments_must_all_be_there(self):
        for kind, obj in {
            "container": self.container(),
            "machine": self.machine(),
        }.items():
            with self.subTest(kind):
                self.assertTrue(
                    await obj._phase_clone_check_args(
                        {"id": "a", "newid": "b", "name": "n"}
                    )
                )
                for missing in ("id", "newid", "name"):
                    args = {"id": "a", "newid": "b", "name": "n"}
                    del args[missing]
                    self.assertFalse(await obj._phase_clone_check_args(args), missing)

    async def test_DIFFERENCE_an_empty_id_is_only_refused_for_machines(self):
        args = {"id": "", "newid": "b", "name": "n"}
        self.assertTrue(await self.container()._phase_clone_check_args(args))
        self.assertFalse(await self.machine()._phase_clone_check_args(args))


class ContainerBrokerLoginTest(LifecycleCase):
    """A container instance gets its own login on the message broker."""

    broker_factory = FakeBroker

    async def test_start_prepares_the_login_gives_it_to_the_container_and_binds_the_address(
        self,
    ):
        obj = self.container()
        await obj.start(5)
        tag = "daas.contx11"
        self.assertEqual(
            self.containers.last_env, {"DAAS_BROKER_USER": f"user-of-{tag}"}
        )
        self.assertEqual(
            [c for c in self.broker.calls if c[0] != "release"],
            [("prepare", tag), ("bind", "172.17.0.9", tag)],
        )

    async def test_the_container_is_not_started_when_the_broker_cannot_give_a_login(
        self,
    ):
        self.broker.fail = True
        obj = self.container()
        self.assertIsNone(await obj.start(5))
        self.assertEqual(
            [c for c in self.containers.calls if c[0] == "start_container"], []
        )

    async def test_a_container_that_does_not_start_gives_its_login_back(self):
        self.containers.start_code = 1
        await self.container().start(5)
        self.assertIn(("release", "daas.contx11", ""), self.broker.calls)

    async def test_stop_removes_the_login(self):
        obj = self.container()
        inst = await self.running_instance(
            obj, host="172.17.0.9", container="daas.contx11"
        )
        await obj.stop(inst, True)
        self.assertIn(("release", "daas.contx11", "172.17.0.9"), self.broker.calls)


class ContainerWithoutBrokerLoginTest(LifecycleCase):
    async def test_without_a_broker_the_container_gets_no_login(self):
        await self.container().start(5)
        self.assertIsNone(self.containers.last_env)


class MachineBrokerLoginTest(LifecycleCase):
    """A virtual machine gets its own login on the message broker when VM logins are on."""

    def broker_factory(self):
        broker = FakeBroker()
        broker.machines = True
        return broker

    async def test_start_prepares_the_login_and_binds_the_address(self):
        obj = self.machine()
        await obj.start(5)
        name = f"vm.{obj.id_proxmox}"
        self.assertEqual(self.broker.calls[0], ("prepare", name))
        self.assertEqual(
            self.broker.calls[1],
            ("bind", self.hypervisor.vm_address(obj.id_proxmox), name),
        )

    async def test_the_machine_is_not_started_when_the_broker_cannot_give_a_login(self):
        self.broker.fail = True
        obj = self.machine()
        self.assertIsNone(await obj.start(5))
        self.assertNotIn("start_vm", [c[0] for c in self.hypervisor.calls])

    async def test_stop_removes_the_login(self):
        obj = self.machine()
        inst = await self.running_instance(obj, host="192.168.223.110")
        await obj.stop(inst, True)
        self.assertIn(
            ("release", f"vm.{obj.id_proxmox}", "192.168.223.110"), self.broker.calls
        )


class MachineWithoutBrokerLoginTest(LifecycleCase):
    broker_factory = FakeBroker  # logins for containers, not for machines

    async def test_a_machine_gets_no_login_while_vm_logins_are_off(self):
        await self.machine().start(5)
        self.assertEqual(self.broker.calls, [])
