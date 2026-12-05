"""A create whose image cannot be built fails and says why"""

from app.daas.objects.object_container import get_empty_container_object
from app.daas.testing.fakes import ObjectWorldTestCase
from app.kernel.results import CommandResult

KIB_PER_GIB = 1024**2


class FailedBuildTest(ObjectWorldTestCase):
    async def created(self, build):
        saved = []

        async def build_image(dockerfile, tag):
            return build

        async def save(obj):
            saved.append(obj.id)
            return True

        self.containers.build_image = build_image
        self.db.create_daas_object = save
        args = {"id": "new", "cores": "1", "memsize": str(KIB_PER_GIB)}
        args["disksize"] = str(5 * KIB_PER_GIB)
        obj = await get_empty_container_object(5, **args)
        obj.start_prepare = self.ready
        error = await obj._init_object_after_creation()
        return error, saved

    async def ready(self, keep_connections=False):
        return True

    async def test_a_failed_build_creates_nothing_and_gives_the_reason(self):
        error, saved = await self.created(CommandResult(3, "", "Build failed: boom"))
        self.assertIn("boom", error)
        self.assertEqual(saved, [])

    async def test_a_built_image_saves_the_object(self):
        error, saved = await self.created(CommandResult(0, "built", ""))
        self.assertEqual((error, len(saved)), ("", 1))
