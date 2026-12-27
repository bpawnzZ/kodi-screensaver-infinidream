import hashlib
import os
import tempfile
import time
import unittest

from resources.lib.cache import DreamCache

UUID1 = "11111111-1111-4111-8111-111111111111"
UUID2 = "22222222-2222-4222-8222-222222222222"
UUID3 = "33333333-3333-4333-8333-333333333333"


def record(uid, md5=None, **extra):
    data = {"uuid": uid, "name": "d", "status": "processed", "nsfw": False, "timestamp": 1,
            "md5": md5 or hashlib.md5(uid.encode()).hexdigest()}
    data.update(extra)
    return data


class CacheTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.cache = DreamCache(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def put_video(self, uid, data=b"x" * 100, mtime=None):
        path = self.cache.video_path(uid)
        with open(path, "wb") as handle:
            handle.write(data)
        if mtime is not None:
            os.utime(path, (mtime, mtime))
        return path

    def test_playlist_roundtrip_and_corrupt(self):
        self.assertIsNone(self.cache.load_playlist())
        self.cache.save_playlist({"name": "p", "contents": [{"uuid": UUID1}]})
        self.assertEqual(self.cache.load_playlist()["name"], "p")
        with open(self.cache.playlist_path, "w") as handle:
            handle.write("{broken")
        self.assertIsNone(self.cache.load_playlist())

    def test_dislikes(self):
        self.cache.save_dislikes([UUID1, "junk", UUID2.upper()])
        self.assertEqual(self.cache.load_dislikes(), [UUID1, UUID2])

    def test_metadata_guard(self):
        self.cache.save_metadata(record(UUID1))
        self.assertEqual(self.cache.get_metadata(UUID1)["uuid"], UUID1)
        self.assertIsNone(self.cache.get_metadata("../x"))
        self.assertIsNone(self.cache.get_metadata(UUID2))
        with open(self.cache._meta_path(UUID1), "w") as handle:
            handle.write("nope")
        self.assertIsNone(self.cache.get_metadata(UUID1))

    def test_video_and_cached_dreams(self):
        self.cache.save_metadata(record(UUID1))
        self.cache.save_metadata(record(UUID2))
        self.put_video(UUID1)
        self.put_video(UUID3)
        self.assertEqual([r["uuid"] for r in self.cache.cached_dreams()], [UUID1])
        self.assertTrue(self.cache.has_video(UUID1))
        self.assertFalse(self.cache.has_video("../x"))

    def test_stale_part_removed_on_init(self):
        self.put_video(UUID1)
        with open(self.cache.video_path(UUID1) + ".part", "wb") as handle:
            handle.write(b"partial")
        DreamCache(self.tmp.name)
        self.assertFalse(os.path.exists(self.cache.video_path(UUID1) + ".part"))

    def test_total_bytes_counts_parts(self):
        self.put_video(UUID1, b"a" * 50)
        with open(self.cache.video_path(UUID1) + ".part", "wb") as handle:
            handle.write(b"b" * 25)
        self.assertEqual(self.cache.total_bytes(), 75)

    def test_md5_invalidation(self):
        self.cache.save_metadata(record(UUID1, md5="a" * 32))
        self.put_video(UUID1)
        self.cache.record_downloaded_md5(UUID1, "b" * 32)
        self.assertTrue(self.cache.md5_mismatch(self.cache.get_metadata(UUID1)))
        self.cache.invalidate_video(UUID1)
        self.assertFalse(self.cache.has_video(UUID1))
        self.assertEqual(self.cache.stored_md5(UUID1), "")

    def test_prune_order_keep_and_protect(self):
        for i, uid in enumerate((UUID1, UUID2, UUID3)):
            self.cache.save_metadata(record(uid))
            self.put_video(uid, b"x" * 100, mtime=1000 + i)
        deleted = self.cache.prune(keep=[UUID3], max_bytes=250, protect=[UUID2])
        self.assertEqual(deleted, [UUID1])
        self.assertTrue(self.cache.has_video(UUID3))
        self.assertTrue(self.cache.has_video(UUID2))
        self.assertFalse(self.cache.has_video(UUID1))
        # protect still honoured when over budget; no loop
        deleted = self.cache.prune(keep=[], max_bytes=50, protect=[UUID2, UUID3])
        self.assertEqual(deleted, [])
        self.assertEqual(self.cache.total_bytes(), 200)


if __name__ == "__main__":
    unittest.main()
