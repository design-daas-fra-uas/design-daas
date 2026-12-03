"""DockerRequest against a fake Docker SDK: exact behaviour, and no blocking of the event loop."""

import asyncio
import json
import time
import unittest
from types import SimpleNamespace
from unittest import mock

import docker.errors

from app.daas.container.docker import DockerRequest as module
from app.daas.container.docker.DockerRequest import (
    DockerRequest,
    DockerRequestConfig,
    DockerServicesConfig,
)

SLOW_S = 0.1


class FakeContainer:
    def __init__(self, fake, name, image="app:latest", status="running"):
        self.fake, self.name, self.status = fake, name, status
        self.id, self.short_id = f"id-{name}", name[:6]
        self.image = SimpleNamespace(tags=[image], attrs={"Id": image})

    def kill(self):
        self.fake.nap()
        self.fake.running.pop(self.name, None)
        self.fake.events.append(("kill", self.name))

    def stop(self):
        self.fake.nap()
        self.fake.running.pop(self.name, None)
        self.fake.events.append(("stop", self.name))

    def remove(self, force=False):
        self.fake.nap()
        self.fake.events.append(("remove", self.name))

    def logs(self):
        self.fake.nap()
        return b"hello\nworld"

    def stats(self, stream=False):
        self.fake.nap()
        return {"cpu_stats": {"a": 1}, "memory_stats": {"b": 2}}


class FakeContainers:
    def __init__(self, fake):
        self.fake = fake

    def run(self, **config):
        self.fake.nap()
        cont = FakeContainer(self.fake, config["name"], config["image"])
        self.fake.running[cont.name] = cont
        self.fake.events.append(("run", config))
        return cont

    def list(self, all=False, filters=None):
        self.fake.nap()
        return list(self.fake.running.values())

    def get(self, name=None, container_id=None):
        self.fake.nap()
        key = name or container_id
        if key not in self.fake.running:
            raise docker.errors.NotFound("no such container")
        return self.fake.running[key]


class FakeImages:
    def __init__(self, fake):
        self.fake = fake
        self.known = {
            "app:latest": SimpleNamespace(tags=["app:latest"], attrs={"Id": "x"})
        }

    def build(self, **kw):
        self.fake.nap(5)
        self.fake.events.append(("build", kw["tag"]))
        log = [
            json.dumps({"stream": "Step 1"}).encode(),
            json.dumps({"stream": "Done"}).encode(),
        ]
        return SimpleNamespace(tags=[kw["tag"]]), iter(log)

    def list(self):
        self.fake.nap()
        return list(self.known.values())

    def remove(self, image, force=False):
        self.fake.nap()
        if image not in self.known:
            raise docker.errors.ImageNotFound("no image")
        del self.known[image]

    def get(self, tag):
        self.fake.nap()
        if tag not in self.known:
            raise docker.errors.ImageNotFound("no image")
        return self.known[tag]


class FakeDocker:
    """The parts of the docker SDK that DockerRequest uses. Calls block like real ones."""

    def __init__(self, delay=0.0):
        self.delay, self.running, self.events = delay, {}, []
        self.containers, self.images = FakeContainers(self), FakeImages(self)
        self.api = SimpleNamespace(inspect_container=self._inspect)

    def nap(self, times=1):
        if self.delay:
            time.sleep(self.delay * times)

    def _inspect(self, name):
        self.nap()
        return {
            "NetworkSettings": {"Networks": {"bridge": {"IPAddress": "172.17.0.9"}}}
        }

    def info(self):
        self.nap()
        return {"ServerVersion": "27"}


def make_request(fake: FakeDocker, services=None) -> DockerRequest:
    with mock.patch.object(module.docker, "from_env", return_value=fake):
        req = DockerRequest(
            DockerRequestConfig(),
            DockerServicesConfig(services or []),
        )
    req._log_info = req._log_error = lambda *a, **k: None
    return req


async def max_loop_stall(coro) -> float:
    longest, running = 0.0, True

    async def ticker():
        nonlocal longest
        last = time.monotonic()
        while running:
            await asyncio.sleep(0.005)
            now = time.monotonic()
            longest, last = max(longest, now - last), now

    task = asyncio.create_task(ticker())
    await asyncio.sleep(0.02)
    try:
        await coro
    finally:
        running = False
        await task
    return longest


class BehaviourTest(unittest.IsolatedAsyncioTestCase):
    """What the methods return and which SDK calls they make must not change."""

    async def test_start_runs_the_container_with_the_expected_config(self):
        fake = FakeDocker()
        req = make_request(fake)
        result = await req.start_container(
            "app:latest",
            "c1",
            2,
            512 * 1024**2,
            ports=["-p 127.0.0.1:5900:5900"],
            volumes=["-v /srv/data:/data:rw"],
        )
        self.assertEqual(tuple(result), (0, "c1", ""))
        config = [e[1] for e in fake.events if e[0] == "run"][0]
        self.assertEqual(
            config,
            {
                "environment": {},
                "name": "c1",
                "image": "app:latest",
                "detach": True,
                "remove": True,
                "privileged": False,
                "ports": {"5900": ("127.0.0.1", "5900")},
                "volumes": {"/srv/data": {"bind": "/data", "mode": "rw"}},
                "devices": ["/dev/rtc:/dev/rtc"],
                "cpuset_cpus": "0-7",
                "cpu_quota": 200000,
                "cpu_period": 100000,
                "mem_limit": "512.0m",
            },
        )

    async def test_start_gives_the_container_its_environment(self):
        fake = FakeDocker()
        await make_request(fake).start_container(
            "app:latest", "c1", 1, 1024**3, env={"DAAS_BROKER_USER": "inst-1"}
        )
        config = [e[1] for e in fake.events if e[0] == "run"][0]
        self.assertEqual(config["environment"], {"DAAS_BROKER_USER": "inst-1"})

    async def test_start_replaces_a_running_container_of_the_same_name(self):
        fake = FakeDocker()
        fake.running["c1"] = FakeContainer(fake, "c1")
        result = await make_request(fake).start_container(
            "app:latest", "c1", 1, 1024**3
        )
        self.assertEqual(result[0], 0)
        kinds = [e[0] for e in fake.events]
        self.assertLess(kinds.index("kill"), kinds.index("run"))

    async def test_stop_kills_and_waits_until_gone(self):
        fake = FakeDocker()
        fake.running["c1"] = FakeContainer(fake, "c1")
        result = await make_request(fake).stop_container("c1", True)
        self.assertEqual(tuple(result), (0, "c1", ""))
        self.assertNotIn("c1", fake.running)

    async def test_stop_without_force_uses_stop(self):
        fake = FakeDocker()
        fake.running["c1"] = FakeContainer(fake, "c1")
        await make_request(fake).stop_container("c1", False)
        self.assertIn(("stop", "c1"), fake.events)

    async def test_stop_unknown_container(self):
        result = await make_request(FakeDocker()).stop_container("nope", True)
        self.assertEqual(tuple(result), (2, "", "No container"))

    async def test_image_build_returns_the_log(self):
        result = await make_request(FakeDocker()).build_image(__file__, "tag1")
        self.assertEqual(tuple(result), (0, "Step 1\nDone", ""))

    async def test_image_build_missing_file(self):
        result = await make_request(FakeDocker()).build_image(
            "/no/such/Dockerfile", "t"
        )
        self.assertEqual(
            tuple(result), (2, "", "File is not present: '/no/such/Dockerfile'")
        )

    async def test_image_delete_known_and_unknown(self):
        req = make_request(FakeDocker())
        self.assertEqual(tuple(await req.delete_image("app:latest")), (0, "", ""))
        self.assertEqual(
            tuple(await req.delete_image("app:latest")), (1, "", "Image not found")
        )

    async def test_lists_images_and_containers(self):
        fake = FakeDocker()
        fake.running["c1"] = FakeContainer(fake, "c1")
        req = make_request(fake)
        images = await req.list_images()
        self.assertEqual([i.tag for i in images], ["app:latest"])
        plain = await req.list_containers()
        self.assertEqual([c.name for c in plain], ["c1"])
        detailed = await req.list_containers(include_stats=True)
        self.assertEqual(detailed[0].stats_cpu, {"a": 1})

    async def test_logs_ip_inspect_and_info(self):
        fake = FakeDocker()
        fake.running["c1"] = FakeContainer(fake, "c1")
        req = make_request(fake)
        self.assertEqual(tuple(await req.container_logs("c1")), (0, "hello\nworld", ""))
        self.assertEqual((await req.container_logs("zz"))[0], 1)
        self.assertEqual(await req.container_ip("c1"), "172.17.0.9")
        self.assertEqual(await req.inspect_image("app:latest"), {"Id": "x"})
        self.assertEqual(await req.inspect_image("nope"), {})
        self.assertEqual(await req.daemon_info(), {"ServerVersion": "27"})


class EventLoopTest(unittest.IsolatedAsyncioTestCase):
    """Docker SDK calls block; the loop that serves the desktop streams must not."""

    async def stall(self, make_coro, prepare=None):
        fake = FakeDocker(SLOW_S)
        if prepare:
            prepare(fake)
        req = make_request(fake)
        return await max_loop_stall(make_coro(req))

    def check(self, stall):
        self.assertLess(stall, SLOW_S / 2, f"event loop blocked for {stall:.2f} s")

    async def test_image_build(self):
        self.check(await self.stall(lambda r: r.build_image(__file__, "t")))

    async def test_container_start(self):
        self.check(
            await self.stall(
                lambda r: r.start_container("app:latest", "c1", 1, 1024**3)
            )
        )

    async def test_container_stop(self):
        def prepare(f):
            f.running["c1"] = FakeContainer(f, "c1")

        self.check(await self.stall(lambda r: r.stop_container("c1", True), prepare))

    async def test_listings_and_lookups(self):
        self.check(await self.stall(lambda r: r.list_images()))
        self.check(await self.stall(lambda r: r.list_containers()))
        self.check(await self.stall(lambda r: r.container_ip("c1")))
        self.check(await self.stall(lambda r: r.daemon_info()))


if __name__ == "__main__":
    unittest.main()
