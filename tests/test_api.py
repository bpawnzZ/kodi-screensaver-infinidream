import hashlib
import json
import os
import tempfile
import unittest

from resources.lib.api import (ApiError, FileSessionStore, InfinidreamApi, is_uuid,
                               MIN_QUOTA_TO_DOWNLOAD)
from tests.mock_backend import MockBackend

UUID1 = "11111111-1111-4111-8111-111111111111"
UUID2 = "22222222-2222-4222-8222-222222222222"
UUID3 = "33333333-3333-4333-8333-333333333333"


class ApiTestCase(unittest.TestCase):
    def setUp(self):
        self.backend = MockBackend().start()
        self.tmp = tempfile.TemporaryDirectory()
        self.session_path = os.path.join(self.tmp.name, "session.json")
        self.store = FileSessionStore(self.session_path)
        self.api = InfinidreamApi(self.store, base_url=self.backend.url, allow_http_local=True)

    def tearDown(self):
        self.backend.stop()
        self.tmp.cleanup()

    def sign_in(self):
        self.api.send_code("a@example.com")
        self.api.verify_code("a@example.com", "123456")


class UuidAndStoreTests(unittest.TestCase):
    def test_is_uuid(self):
        self.assertTrue(is_uuid(UUID1))
        self.assertTrue(is_uuid(UUID1.upper()))
        for bad in ("../x", "{%s}" % UUID1, UUID1.replace("-", ""), UUID1 + "x", 123, None,
                    UUID1 + "\n"):
            self.assertFalse(is_uuid(bad))

    def test_file_session_store(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "s.json")
            store = FileSessionStore(path)
            self.assertEqual(store.get(), "")
            store.set("abc")
            self.assertEqual(store.get(), "abc")
            self.assertEqual(oct(os.stat(path).st_mode & 0o777), "0o600")
            store.set("def")
            self.assertEqual(store.get(), "def")
            self.assertFalse(os.path.exists(path + ".tmp"))
            store.clear()
            self.assertEqual(store.get(), "")
            store.clear()
            with open(path, "w") as handle:
                handle.write("")
            self.assertEqual(store.get(), "")


class AuthTests(ApiTestCase):
    def test_verify_success_rotates_session(self):
        self.api.send_code("a@example.com")
        self.api.verify_code("a@example.com", "123456")
        self.assertTrue(self.api.signed_in())
        first = self.store.get()
        # verify_code stores the magic token then refreshes, so the stored session is the rotated one
        self.assertNotEqual(first, "")
        self.assertTrue(self.backend.state.valid_session(first))
        self.assertEqual(self.api.hello()["quota"], self.backend.state.quota)

    def test_signup_then_verify(self):
        self.api.signup("new@example.com", "New", "User")
        self.assertEqual(self.api.send_code("new@example.com"), None)
        self.api.verify_code("new@example.com", "123456")
        self.assertTrue(self.api.signed_in())
        with self.assertRaises(ApiError) as ctx:
            self.api.signup("new@example.com", "New", "User")
        self.assertIn("exists", ctx.exception.message)

    def test_signup_requires_fields(self):
        with self.assertRaises(ApiError):
            self.api.signup("x@example.com", "", "Y")

    def test_send_code_tolerates_missing_data(self):
        self.api.send_code("a@example.com")
        last = [r for r in self.backend.state.requests if r["path"] == "/api/v2/auth/magic"][-1]
        self.assertEqual(last["body"], {"email": "a@example.com"})

    def test_wrong_code(self):
        self.api.send_code("a@example.com")
        with self.assertRaises(ApiError) as ctx:
            self.api.verify_code("a@example.com", "000000")
        self.assertEqual(ctx.exception.status, 400)
        self.assertFalse(self.store.get())

    def test_refresh_on_401_and_retry_once(self):
        self.sign_in()
        token = self.store.get()
        self.backend.state.refreshable.add(token)  # server rejects it, refresh still accepts it
        self.assertEqual(self.api.hello()["quota"], self.backend.state.quota)
        rotated = self.store.get()
        self.assertNotEqual(rotated, token)
        self.assertTrue(self.backend.state.valid_session(rotated))
        refresh_calls = [r for r in self.backend.state.requests if r["path"] == "/api/v2/auth/refresh"]
        self.assertEqual(len(refresh_calls), 2)  # one from verify, one from the 401 retry

    def test_invalid_session_raises_after_one_refresh(self):
        self.sign_in()
        token = self.store.get()
        self.backend.state.sessions[token] = True
        # give the refresh a valid session to rotate? No: refresh uses the stored (dead) token → 400
        with self.assertRaises(ApiError) as ctx:
            self.api.hello()
        self.assertEqual(ctx.exception.status, 400)
        # refresh was attempted once, and no infinite loop happened
        refresh_calls = [r for r in self.backend.state.requests if r["path"] == "/api/v2/auth/refresh"]
        self.assertEqual(len(refresh_calls), 2)  # one from verify, one from the retry

    def test_500_is_not_refreshed(self):
        self.sign_in()
        self.backend.state.fail_next.add(("GET", "/api/v1/client/playlist/default"))
        with self.assertRaises(ApiError) as ctx:
            self.api.playlist("")
        self.assertEqual(ctx.exception.status, 500)
        refresh_calls = [r for r in self.backend.state.requests if r["path"] == "/api/v2/auth/refresh"]
        self.assertEqual(len(refresh_calls), 1)


class HelloAndPlaylistTests(ApiTestCase):
    def setUp(self):
        super().setUp()
        self.sign_in()

    def test_hello_post(self):
        data = self.api.hello()
        self.assertEqual(data["quota"], self.backend.state.quota)
        last = [r for r in self.backend.state.requests if r["path"] == "/api/v1/client/hello"][-1]
        self.assertEqual(last["method"], "POST")
        self.assertEqual(last["body"], {"reason": "start"})
        self.assertEqual(last["headers"].get("edream-client-mode"), "screensaver")
        self.assertTrue(last["headers"].get("cookie", "").startswith("wos-session="))

    def test_hello_legacy_get(self):
        self.backend.state.legacy_hello = True
        data = self.api.hello()
        self.assertFalse(data["nsfw"])
        self.assertEqual(data["currentPlaylistUUID"], self.backend.state.default_playlist_uuid)
        methods = [r["method"] for r in self.backend.state.requests if r["path"] == "/api/v1/client/hello"]
        self.assertEqual(methods[-2:], ["POST", "GET"])

    def test_playlist_named_and_default(self):
        pid = self.backend.state.default_playlist_uuid
        self.backend.state.playlists[pid] = {
            "name": "Mine", "artist": "me", "nsfw": False, "timestamp": 5, "loops": 0,
            "transitionTime": 2.5,
            "contents": [
                {"uuid": UUID1, "timestamp": 10, "start_keyframe": "k0", "end_keyframe": "k1"},
                {"uuid": UUID1, "timestamp": 11},
                {"uuid": "not-a-uuid", "timestamp": 1},
                "junk",
                {"uuid": UUID2.upper(), "timestamp": "bad", "start_keyframe": ""},
            ],
        }
        pl = self.api.playlist(pid)
        self.assertEqual(pl["name"], "Mine")
        self.assertEqual(pl["transitionTime"], 2.5)
        self.assertEqual([e["uuid"] for e in pl["contents"]], [UUID1, UUID2])
        self.assertEqual(pl["contents"][0]["start_keyframe"], "k0")
        self.assertEqual(pl["contents"][1]["start_keyframe"], None)
        self.assertEqual(pl["contents"][1]["timestamp"], 0)

        self.backend.state.default_playlist = [{"uuid": UUID3, "timestamp": 1}]
        default = self.api.playlist("")
        self.assertEqual(default["name"], "Popular dreams")
        self.assertEqual([e["uuid"] for e in default["contents"]], [UUID3])

    def test_playlist_bad_uuid_refused_before_request(self):
        before = len(self.backend.state.requests)
        with self.assertRaises(ApiError):
            self.api.playlist("../../etc")
        self.assertEqual(len(self.backend.state.requests), before)

    def test_malformed_and_oversized(self):
        self.backend.state.malformed_paths.add("/api/v1/client/user/dislikes")
        with self.assertRaises(ApiError):
            self.api.dislikes()

    def test_dreams_batching_and_filtering(self):
        uuids = []
        for i in range(1001):
            uid = "%08d-1111-4111-8111-111111111111" % i
            uuids.append(uid)
        self.backend.state.add_dream(uuids[0], b"x")
        self.backend.state.add_dream(uuids[1000], b"y")
        records = self.api.dreams(uuids)
        self.assertEqual([r["uuid"] for r in records], [uuids[0], uuids[1000]])
        batch_calls = [r for r in self.backend.state.requests if r["path"] == "/api/v1/client/dream"]
        self.assertEqual([len(r["body"]["uuids"]) for r in batch_calls], [1000, 1])
        self.assertEqual(self.api.dreams([]), [])

    def test_dream_record_normalisation(self):
        self.backend.state.add_dream(UUID1, b"abc", nsfw=True)
        self.backend.state.dreams[UUID1]["size"] = 3
        rec = self.api.dreams([UUID1])[0]
        self.assertTrue(rec["nsfw"])
        self.assertEqual(rec["size"], 3)
        self.assertEqual(rec["md5"], hashlib.md5(b"abc").hexdigest())

    def test_dislikes(self):
        self.backend.state.dislikes = [UUID1, "junk"]
        self.assertEqual(self.api.dislikes(), [UUID1])


class DownloadTests(ApiTestCase):
    def setUp(self):
        super().setUp()
        self.sign_in()

    def test_happy_download(self):
        data = b"video-bytes" * 100
        self.backend.state.add_dream(UUID1, data)
        url = self.api.download_url(UUID1)
        dest = os.path.join(self.tmp.name, "v", UUID1 + ".mp4")
        written = self.api.download_to(url, dest, self.backend.state.dreams[UUID1]["md5"])
        self.assertEqual(written, len(data))
        with open(dest, "rb") as handle:
            self.assertEqual(handle.read(), data)
        self.assertFalse(os.path.exists(dest + ".part"))
        media = [r for r in self.backend.state.requests if r["path"].startswith("/media/")]
        self.assertNotIn("cookie", media[-1]["headers"])
        self.assertNotIn("edream-client-mode", media[-1]["headers"])
        # Cloudflare 403s Python-urllib's default UA on the media host
        self.assertFalse(media[-1]["headers"].get("user-agent", "").startswith("Python-urllib"))
        api_req = [r for r in self.backend.state.requests if r["path"].endswith("/url")][-1]
        self.assertFalse(api_req["headers"].get("user-agent", "").startswith("Python-urllib"))

    def test_md5_mismatch_leaves_nothing(self):
        self.backend.state.add_dream(UUID1, b"video")
        url = self.api.download_url(UUID1)
        dest = os.path.join(self.tmp.name, "v", UUID1 + ".mp4")
        with self.assertRaises(ApiError):
            self.api.download_to(url, dest, "0" * 32)
        self.assertFalse(os.path.exists(dest))
        self.assertFalse(os.path.exists(dest + ".part"))

    def test_malformed_expected_md5_fails_closed(self):
        self.backend.state.add_dream(UUID1, b"video")
        url = self.api.download_url(UUID1)
        with self.assertRaises(ApiError):
            self.api.download_to(url, os.path.join(self.tmp.name, "x.mp4"), "not-md5")

    def test_hostile_links_refused(self):
        for link in ("file:///etc/passwd", "http://example.com/x", "javascript:alert(1)", ""):
            self.backend.state.hostile_links[UUID1] = link
            with self.assertRaises(ApiError):
                self.api.download_url(UUID1)

    def test_http_only_for_local_mock(self):
        self.backend.state.add_dream(UUID1, b"video")
        self.backend.state.hostile_links[UUID1] = "http://127.0.0.1.evil/x.mp4"
        with self.assertRaises(ApiError):
            self.api.download_url(UUID1)
        strict = InfinidreamApi(self.store, base_url=self.backend.url, allow_http_local=False)
        self.backend.state.hostile_links.pop(UUID1)
        with self.assertRaises(ApiError):
            strict.download_url(UUID1)

    def test_download_url_bad_uuid(self):
        with self.assertRaises(ApiError):
            self.api.download_url("../x")
        with self.assertRaises(ApiError):
            self.api.download_url(UUID1.upper().replace(UUID1.upper()[0], ".", 1))

    def test_signout(self):
        self.api.logout()
        self.assertFalse(self.backend.state.valid_session(self.store.get()))


if __name__ == "__main__":
    unittest.main()
