"""A cleanup only touches images without a tag that no container uses"""

import unittest
from types import SimpleNamespace

from app.daas.container.docker.test_docker_request import FakeDocker, make_request


def image(ident, size):
    return SimpleNamespace(id=ident, attrs={"Size": size, "Created": "2026-01-01"})


class ImageCleanupTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.asked = []
        self.fake = FakeDocker()
        used = SimpleNamespace(attrs={"Image": "sha256:used"})
        self.fake.containers.list = lambda all=False: [used] if all else []

        def listed(filters=None):
            self.asked.append(("list", filters))
            return [image("sha256:used", 5), image("sha256:old", 7)]

        def prune(filters=None):
            self.asked.append(("prune", filters))
            deleted = [{"Untagged": "x"}, {"Deleted": "sha256:old"}]
            deleted.append({"Deleted": "sha256:layer"})
            return {"ImagesDeleted": deleted, "SpaceReclaimed": 7}

        usage = [
            {"Id": "sha256:old", "Size": 7, "SharedSize": 4},
            {"Id": "sha256:used", "Size": 5, "SharedSize": 0},
        ]
        self.fake.df = lambda: {"Images": usage}
        self.fake.images.list = listed
        self.fake.images.prune = prune

    async def test_the_preview_leaves_out_images_in_use(self):
        found = await make_request(self.fake).unused_images()
        self.assertEqual([(i.id, i.size) for i in found], [("sha256:old", 3)])
        self.assertEqual(self.asked, [("list", {"dangling": True})])

    async def test_the_cleanup_removes_untagged_images_only(self):
        # docker also reports a hidden layer: it is not counted as an image
        result = await make_request(self.fake).prune_unused_images()
        self.assertEqual((result.removed, result.freed), (1, 7))
        self.assertEqual(
            self.asked, [("list", {"dangling": True}), ("prune", {"dangling": True})]
        )

    async def test_nothing_to_remove(self):
        self.fake.images.prune = lambda filters=None: {"ImagesDeleted": None}
        result = await make_request(self.fake).prune_unused_images()
        self.assertEqual((result.removed, result.freed), (0, 0))
