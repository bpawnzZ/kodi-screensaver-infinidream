import hashlib
import os
import tempfile
import unittest

import resources.lib.sync as sync_mod
from resources.lib.api import FileSessionStore, InfinidreamApi
from resources.lib.cache import DreamCache
from resources.lib.sync import playlist_ids, sync
from tests.mock_backend import MockBackend

PID = "00000000-0000-4000-8000-000000000001"
U = ["%08d-1111-4111-8111-111111111111" % i for i in range(8)]


class SyncTestCase(unittest.TestCase):
    def setUp(self):
        self._min_quota = sync_mod.MIN_QUOTA_TO_DOWNLOAD
        sync_mod.MIN_QUOTA_TO_DOWNLOAD = 100
        self.backend = MockBackend().start()
        self.tmp = tempfile.TemporaryDirectory()
        self.cache = DreamCache(self.tmp.name)
        self.store = FileSessionStore(os.path.join(self.tmp.name, "session.json"))
        self.api = InfinidreamApi(self.store, base_url=self.backend.url, allow_http_local=True)
        self.api.send_code("a@example.com")
        self.api.verify_code("a@example.com", "123456")

    def tearDown(self):
        sync_mod.MIN_QUOTA_TO_DOWNLOAD = self._min_quota
        self.backend.stop()
        self.tmp.cleanup()

    def set_playlist(self, entries, name="Test playlist"):
        self.backend.state.playlists[PID] = {
            "name": name, "artist": "mock", "nsfw": False, "timestamp": 1, "loops": 0,
            "transitionTime": 2, "contents": entries,
        }

    def add_dream(self, uid, size=64, **kwargs):
        self.backend.state.add_dream(uid, bytes([len(uid) % 251]) * size, **kwargs)
        return self.backend.state.dreams[uid]

    def entry(self, uid, ts=10, start=None, end=None):
        return {"uuid": uid, "timestamp": ts, "start_keyframe": start, "end_keyframe": end}


class SyncLockTests(SyncTestCase):
    def test_a_second_sync_is_refused_while_the_lock_is_fresh(self):
        import time
        self.add_dream(U[0])
        self.set_playlist([self.entry(U[0], ts=200)])
        lock = os.path.join(self.cache.root, "sync.lock")
        with open(lock, "w") as fh:
            fh.write("1")
        os.utime(lock, (time.time(), time.time()))
        result = sync(self.api, self.cache, max_dreams=5)
        self.assertEqual(result.message, "sync already running")
        self.assertEqual(result.downloaded, 0)
        self.assertFalse(self.cache.has_video(U[0]))

    def test_a_stale_lock_is_taken_over_and_removed(self):
        import time
        self.add_dream(U[0])
        self.set_playlist([self.entry(U[0], ts=200)])
        lock = os.path.join(self.cache.root, "sync.lock")
        with open(lock, "w") as fh:
            fh.write("1")
        old = time.time() - 3600
        os.utime(lock, (old, old))
        result = sync(self.api, self.cache, max_dreams=5)
        self.assertEqual(result.downloaded, 1)
        self.assertFalse(os.path.exists(lock))


class ContentSwitchTests(SyncTestCase):
    def test_content_mapping(self):
        from resources.lib.sync import NSFW_PLAYLIST_UUID, resolve_content
        self.assertEqual(resolve_content("sfw"), (False, ""))
        self.assertEqual(resolve_content(""), (False, ""))
        self.assertEqual(resolve_content("NSFW"), (True, NSFW_PLAYLIST_UUID))

    def test_cached_dreams_from_other_playlist_do_not_count(self):
        other = "00000000-0000-4000-8000-000000000009"
        self.add_dream(U[0])
        self.add_dream(U[1])
        self.set_playlist([self.entry(U[0], ts=200)])
        # U[1] is cached from a previously selected playlist
        os.makedirs(os.path.dirname(self.cache.video_path(U[1])), exist_ok=True)
        with open(self.cache.video_path(U[1]), "wb") as fh:
            fh.write(b"x" * 64)
        result = sync(self.api, self.cache, max_dreams=1)
        self.assertEqual(result.downloaded, 1)
        self.assertTrue(self.cache.has_video(U[0]))
        self.assertTrue(self.cache.has_video(U[1]))

    def test_nsfw_mode_refused_when_account_flag_off(self):
        self.add_dream(U[0], nsfw=True)
        self.backend.state.playlists["00000000-0000-4000-8000-000000000002"] = {
            "name": "NSFW", "artist": "mock", "nsfw": True, "timestamp": 1, "loops": 0,
            "transitionTime": 2, "contents": [self.entry(U[0], ts=200)],
        }
        result = sync(self.api, self.cache, max_dreams=5, allow_nsfw=True,
                      playlist_uuid="00000000-0000-4000-8000-000000000002")
        self.assertIn("account", result.message.lower())
        self.assertFalse(self.cache.has_video(U[0]))


class PlaylistOverrideTests(SyncTestCase):
    def test_explicit_playlist_uuid_overrides_hello(self):
        other = "00000000-0000-4000-8000-000000000002"
        self.add_dream(U[0])
        self.add_dream(U[1])
        self.set_playlist([self.entry(U[0], ts=200)])
        self.backend.state.playlists[other] = {
            "name": "NSFW", "artist": "mock", "nsfw": True, "timestamp": 1, "loops": 0,
            "transitionTime": 2, "contents": [self.entry(U[1], ts=200)],
        }
        self.backend.state.dreams[U[1]]["nsfw"] = True
        self.backend.state.account_nsfw = True
        result = sync(self.api, self.cache, max_dreams=5, allow_nsfw=True, playlist_uuid=other)
        self.assertEqual(result.playlist_name, "NSFW")
        self.assertEqual(result.downloaded, 1)
        self.assertTrue(self.cache.has_video(U[1]))
        self.assertFalse(self.cache.has_video(U[0]))

    def test_nsfw_playlist_still_filtered_when_setting_off(self):
        other = "00000000-0000-4000-8000-000000000002"
        self.add_dream(U[0], nsfw=True)
        self.backend.state.playlists[other] = {
            "name": "NSFW", "artist": "mock", "nsfw": True, "timestamp": 1, "loops": 0,
            "transitionTime": 2, "contents": [self.entry(U[0], ts=200)],
        }
        result = sync(self.api, self.cache, max_dreams=5, allow_nsfw=False, playlist_uuid=other)
        self.assertEqual(result.downloaded, 0)
        self.assertFalse(self.cache.has_video(U[0]))

    def test_bad_playlist_uuid_falls_back_to_default(self):
        self.add_dream(U[0])
        self.set_playlist([self.entry(U[0], ts=200)])
        result = sync(self.api, self.cache, max_dreams=5, playlist_uuid="not-a-uuid")
        self.assertEqual(result.playlist_name, "Test playlist")
        self.assertEqual(result.downloaded, 1)


class SyncTests(SyncTestCase):
    def test_happy_path_and_ordering(self):
        self.add_dream(U[0])
        self.add_dream(U[1])
        self.add_dream(U[2])
        self.set_playlist([
            self.entry(U[0], end="k1"), self.entry(U[1], start="k1", end="k2"),
            self.entry(U[2], start="k2"),
        ])
        result = sync(self.api, self.cache, max_dreams=5)
        self.assertEqual(result.downloaded, 3)
        self.assertEqual(result.failed, 0)
        self.assertEqual(result.message, "ok")
        self.assertEqual(result.playlist_name, "Test playlist")
        self.assertEqual(playlist_ids(self.cache), [U[0], U[1], U[2]])
        self.assertEqual(len(self.cache.cached_dreams()), 3)
        for uid in U[:3]:
            self.assertEqual(self.cache.stored_md5(uid), self.backend.state.dreams[uid]["md5"])

    def test_not_signed_in_makes_no_requests(self):
        self.store.clear()
        before = len(self.backend.state.requests)
        result = sync(self.api, self.cache)
        self.assertEqual(result.message, "not signed in")
        self.assertEqual(len(self.backend.state.requests), before)

    def test_offline_keeps_cache(self):
        self.add_dream(U[0])
        self.set_playlist([self.entry(U[0])])
        sync(self.api, self.cache, max_dreams=5)
        self.backend.state.fail_next.add(("POST", "/api/v1/client/hello"))
        result = sync(self.api, self.cache, max_dreams=5)
        self.assertTrue(result.message.startswith("offline"))
        self.assertEqual(result.downloaded, 0)
        self.assertEqual(playlist_ids(self.cache), [U[0]])
        self.assertTrue(self.cache.has_video(U[0]))

    def test_quota_floor_and_local_decrement(self):
        self.backend.state.quota = 50
        self.add_dream(U[0])
        self.set_playlist([self.entry(U[0])])
        result = sync(self.api, self.cache)
        self.assertEqual(result.downloaded, 0)
        self.assertEqual(result.message, "quota below 100 MiB")

        # 64-byte file with 150 byte quota: after one download 86 < 100, so a second is refused
        self.backend.state.quota = 150
        self.add_dream(U[1])
        self.set_playlist([self.entry(U[0]), self.entry(U[1])])
        result = sync(self.api, self.cache)
        self.assertEqual(result.downloaded, 1)
        self.assertEqual(result.message, "quota below 100 MiB")

    def test_max_dreams_counts_total_cached(self):
        for uid in U[:3]:
            self.add_dream(uid)
        self.set_playlist([self.entry(uid) for uid in U[:3]])
        sync(self.api, self.cache, max_dreams=2)
        self.assertEqual(len(self.cache.cached_dreams()), 2)
        result = sync(self.api, self.cache, max_dreams=3)
        self.assertEqual(result.downloaded, 1)
        self.assertEqual(len(self.cache.cached_dreams()), 3)

    def test_cache_budget(self):
        for uid in U[:2]:
            self.add_dream(uid, size=64)
        self.set_playlist([self.entry(U[0]), self.entry(U[1])])
        result = sync(self.api, self.cache, max_dreams=5, max_cache_bytes=80)
        self.assertEqual(result.downloaded, 1)
        self.assertEqual(result.message, "cache budget reached")

    def test_nsfw_filter_and_account_flag(self):
        self.add_dream(U[0], nsfw=True)
        self.add_dream(U[1], nsfw=False)
        self.set_playlist([self.entry(U[0]), self.entry(U[1])])
        result = sync(self.api, self.cache, allow_nsfw=True)
        self.assertEqual(result.downloaded, 1)  # account nsfw is false
        self.assertEqual(playlist_ids(self.cache), [U[1]])

        self.backend.state.account_nsfw = True
        result = sync(self.api, self.cache, allow_nsfw=True)
        self.assertEqual(result.downloaded, 1)
        self.assertEqual(sorted(playlist_ids(self.cache)), [U[0], U[1]])

        # local setting off wins over account allowing
        result = sync(self.api, self.cache, allow_nsfw=False)
        self.assertEqual(playlist_ids(self.cache), [U[1]])

    def test_unprocessed_and_missing_metadata_excluded(self):
        self.add_dream(U[0], status="pending")
        self.set_playlist([self.entry(U[0]), self.entry(U[1])])
        result = sync(self.api, self.cache)
        self.assertEqual(result.downloaded, 0)
        self.assertEqual(playlist_ids(self.cache), [])

    def test_metadata_refetched_when_entry_newer(self):
        self.add_dream(U[0])
        self.set_playlist([self.entry(U[0], ts=10)])
        sync(self.api, self.cache)
        meta_calls = len([r for r in self.backend.state.requests if r["path"] == "/api/v1/client/dream"])
        sync(self.api, self.cache)
        after_same = len([r for r in self.backend.state.requests if r["path"] == "/api/v1/client/dream"])
        self.assertEqual(after_same, meta_calls)
        self.set_playlist([self.entry(U[0], ts=200)])
        sync(self.api, self.cache)
        after_new = len([r for r in self.backend.state.requests if r["path"] == "/api/v1/client/dream"])
        self.assertEqual(after_new, meta_calls + 1)

    def test_md5_change_replaces_video(self):
        self.add_dream(U[0], size=32)
        self.set_playlist([self.entry(U[0])])
        sync(self.api, self.cache)
        old_md5 = self.cache.stored_md5(U[0])
        self.backend.state.add_dream(U[0], b"NEW" * 20, timestamp=200)
        self.set_playlist([self.entry(U[0], ts=200)])
        result = sync(self.api, self.cache)
        self.assertEqual(result.downloaded, 1)
        self.assertNotEqual(self.cache.stored_md5(U[0]), old_md5)
        self.assertEqual(self.cache.stored_md5(U[0]), self.backend.state.dreams[U[0]]["md5"])

    def test_dislikes_excluded(self):
        self.add_dream(U[0])
        self.add_dream(U[1])
        self.backend.state.dislikes = [U[0]]
        self.backend.state.dislikes_updated_at = "2026-01-01T00:00:00.000Z"
        self.set_playlist([self.entry(U[0]), self.entry(U[1])])
        sync(self.api, self.cache)
        self.assertEqual(playlist_ids(self.cache), [U[1]])

    def test_hostile_link_counts_failed(self):
        self.add_dream(U[0])
        self.backend.state.hostile_links[U[0]] = "file:///etc/passwd"
        self.set_playlist([self.entry(U[0])])
        result = sync(self.api, self.cache)
        self.assertEqual(result.downloaded, 0)
        self.assertEqual(result.failed, 1)
        self.assertFalse(self.cache.has_video(U[0]))

    def test_empty_playlist_falls_back_to_cached(self):
        self.add_dream(U[0])
        self.set_playlist([self.entry(U[0])])
        sync(self.api, self.cache)
        self.set_playlist([])
        sync(self.api, self.cache)
        self.assertEqual(playlist_ids(self.cache), [U[0]])

    def test_corrupt_playlist_falls_back(self):
        self.add_dream(U[0])
        self.set_playlist([self.entry(U[0])])
        sync(self.api, self.cache)
        with open(self.cache.playlist_path, "w") as handle:
            handle.write("{bad")
        self.assertEqual(playlist_ids(self.cache), [U[0]])

    def test_playlist_ids_shuffle(self):
        for uid in U[:4]:
            self.add_dream(uid)
        self.set_playlist([self.entry(uid) for uid in U[:4]])
        sync(self.api, self.cache)
        a = playlist_ids(self.cache, shuffle=True)
        self.assertEqual(sorted(a), U[:4])


if __name__ == "__main__":
    unittest.main()
