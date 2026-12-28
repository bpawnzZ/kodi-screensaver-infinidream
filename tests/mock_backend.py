"""Stdlib mock of the infinidream backend for tests (mirrors tests/mock-server/server.py)."""

import hashlib
import json
import threading
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

SESSION_COOKIE = "wos-session"


class BackendState:
    def __init__(self, base_url=None):
        self.base_url = base_url or ""
        self.requests = []          # dicts: method, path, headers, body
        self.dreams = {}            # uuid -> record dict
        self.media = {}             # uuid -> bytes
        self.playlists = {}         # uuid -> playlist dict
        self.default_playlist = []  # list of entry dicts
        self.quota = 10 * 1024 * 1024 * 1024
        self.quota_expires_at = "2026-12-31T00:00:00.000Z"
        self.account_nsfw = False
        self.dislikes = []
        self.dislikes_updated_at = None
        self.codes = {}
        self.users = set()
        self.sessions = {}          # token -> bool (used)
        self.refreshable = set()    # expired tokens that a refresh still accepts
        self.rotate = False
        self.refresh_unavailable = 0
        self.legacy_hello = False
        self.hostile_links = {}
        self.malformed_paths = set()
        self.fail_next = set()      # set of (method, path) -> return 500 once
        self.lock = threading.Lock()

    def add_dream(self, uuid, data, name="dream", status="processed", nsfw=False, timestamp=100, md5=None):
        self.media[uuid] = data
        self.dreams[uuid] = {
            "uuid": uuid, "name": name, "artist": "mock", "size": str(len(data)),
            "status": status, "fps": "30", "frames": 30,
            "thumbnail": "", "upvotes": 0, "downvotes": 0, "nsfw": nsfw,
            "frontendUrl": "", "video_timestamp": timestamp, "timestamp": timestamp,
            "activityLevel": 1.0, "md5": md5 if md5 is not None else hashlib.md5(data).hexdigest(),
        }

    def new_session(self, used=False):
        token = hashlib.sha1(str(len(self.sessions) + len(self.codes)).encode()).hexdigest()[:16]
        self.sessions[token] = used
        return token

    def valid_session(self, token):
        return token in self.sessions and not self.sessions[token] and token not in self.refreshable


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    state = None

    def log_message(self, fmt, *args):  # quiet
        pass

    # ---- helpers ---------------------------------------------------------

    def _read_body(self):
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length) if length else b""
        if not raw:
            return {}
        try:
            return json.loads(raw.decode("utf-8"))
        except ValueError:
            return None

    def _send(self, status, payload=None, raw=None, headers=None, content_type="application/json"):
        if raw is None:
            raw = json.dumps(payload if payload is not None else {}).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(raw)))
        for key, value in (headers or {}).items():
            self.send_header(key, value)
        self.end_headers()
        self.wfile.write(raw)

    def _ok(self, data, headers=None):
        return self._send(200, {"success": True, "data": data}, headers=headers)

    def _fail(self, status, message="error", headers=None):
        return self._send(status, {"success": False, "message": message}, headers=headers)

    def _cookie(self):
        raw = self.headers.get("Cookie", "")
        for part in raw.split(";"):
            name, _, value = part.strip().partition("=")
            if name == SESSION_COOKIE:
                return value
        return ""

    def _require_auth(self):
        state = self.state
        token = self._cookie()
        if not token or not state.valid_session(token):
            return None, {"Set-Cookie": "%s=; Path=/; HttpOnly" % SESSION_COOKIE}
        extra = {}
        if state.rotate:
            new = state.new_session()
            state.sessions[token] = True
            extra["Set-Cookie"] = "%s=%s; Path=/; HttpOnly" % (SESSION_COOKIE, new)
        return token, extra

    def _record(self, body):
        st = self.state
        with st.lock:
            st.requests.append({
                "method": self.command,
                "path": self.path,
                "headers": {k.lower(): v for k, v in self.headers.items()},
                "body": body,
            })

    # ---- routing ---------------------------------------------------------

    def do_GET(self):
        self._dispatch("GET")

    def do_POST(self):
        self._dispatch("POST")

    def _dispatch(self, method):
        state = self.state
        parsed = urllib.parse.urlsplit(self.path)
        path = parsed.path
        body = self._read_body() if method == "POST" else None
        self._record(body)
        if (method, path) in state.fail_next:
            state.fail_next.discard((method, path))
            return self._fail(500, "server error")
        if path in state.malformed_paths:
            return self._send(200, raw=b'{"success": true, "data": %n%s}', content_type="application/json")

        if method == "POST" and path == "/api/v2/auth/magic":
            return self._auth_magic(body or {})
        if method == "POST" and path == "/api/v2/auth/signup":
            return self._auth_signup(body or {})
        if method == "POST" and path == "/api/v2/auth/refresh":
            return self._auth_refresh()
        if method == "GET" and path == "/api/v2/auth/logout":
            token, extra = self._require_auth()
            if token:
                state.sessions[token] = True
            return self._ok({}, headers=extra)

        if path.startswith("/api/v1/"):
            token, extra = self._require_auth()
            if token is None:
                return self._fail(401, "Invalid credentials provided.", headers=extra)
            return self._api_v1(method, path, body, extra)
        if method == "GET" and path.startswith("/media/"):
            return self._media(path[len("/media/"):])
        return self._fail(404, "not found")

    def _auth_signup(self, body):
        state = self.state
        email = body.get("email")
        firstname = body.get("firstname")
        lastname = body.get("lastname")
        if not all(isinstance(v, str) and v for v in (email, firstname, lastname)):
            return self._fail(400, "email, firstname and lastname required")
        if email in state.users:
            return self._fail(400, "User already exists.")
        state.users.add(email)
        state.codes[email] = "123456"
        return self._send(200, {"success": True, "message": "User created successfully."})

    def _auth_magic(self, body):
        state = self.state
        email = body.get("email")
        code = body.get("code")
        if not isinstance(email, str) or not email:
            return self._fail(400, "email required")
        if code is None:
            state.codes[email] = "123456"
            # real backend sends {"success": true, "message": ...} with no data object
            return self._send(200, {"success": True, "message": "Sent an authorization code to your email."})
        if state.codes.get(email) != code:
            return self._fail(400, "no")
        token = state.new_session()
        return self._ok({"sealedSession": token, "user": {"email": email}})

    def _auth_refresh(self):
        state = self.state
        if state.refresh_unavailable > 0:
            state.refresh_unavailable -= 1
            return self._fail(503, "Service unavailable")
        token = self._cookie()
        if not token or token not in state.sessions or (state.sessions[token] and token not in state.refreshable):
            return self._fail(400, "Invalid session")
        state.sessions[token] = True
        state.refreshable.discard(token)
        new = state.new_session()
        return self._send(200, {"success": True, "data": {"sealedSession": new}},
                          headers={"Set-Cookie": "%s=%s; Path=/; HttpOnly" % (SESSION_COOKIE, new)})

    def _api_v1(self, method, path, body, extra):
        state = self.state
        if method == "POST" and path == "/api/v1/client/hello":
            if state.legacy_hello:
                return self._fail(404, "not found", headers=extra)
            return self._ok({
                "quota": state.quota, "quotaExpiresAt": state.quota_expires_at,
                "currentPlaylistUUID": state.default_playlist_uuid,
                "nsfw": state.account_nsfw, "dislikesUpdatedAt": state.dislikes_updated_at,
            }, headers=extra)
        if method == "GET" and path == "/api/v1/client/hello":
            return self._ok({
                "quota": state.quota, "dislikesCount": len(state.dislikes),
                "currentPlaylistUUID": state.default_playlist_uuid,
            }, headers=extra)
        if method == "GET" and path == "/api/v1/client/playlist/default":
            return self._ok({"playlist": state.default_playlist}, headers=extra)
        if method == "GET" and path.startswith("/api/v1/client/playlist/"):
            pid = path[len("/api/v1/client/playlist/"):]
            playlist = state.playlists.get(pid)
            if playlist is None:
                return self._fail(404, "not found", headers=extra)
            return self._ok({"playlist": playlist}, headers=extra)
        if method == "POST" and path == "/api/v1/client/dream":
            uuids = (body or {}).get("uuids") or []
            if len(uuids) > 1000:
                return self._fail(413, "too many uuids", headers=extra)
            return self._ok({"dreams": [state.dreams[u] for u in uuids if u in state.dreams]},
                            headers=extra)
        if method == "GET" and path == "/api/v1/client/user/dislikes":
            return self._ok({"dislikes": list(state.dislikes)}, headers=extra)
        if method == "GET" and path.startswith("/api/v1/client/dream/") and path.endswith("/url"):
            uid = path[len("/api/v1/client/dream/"):-len("/url")]
            if uid in state.hostile_links:
                return self._ok({"url": state.hostile_links[uid]}, headers=extra)
            if uid not in state.dreams:
                return self._fail(404, "not found", headers=extra)
            return self._ok({"url": "%s/media/%s" % (state.base_url, uid)}, headers=extra)
        return self._fail(404, "not found", headers=extra)

    def _media(self, uid):
        data = self.state.media.get(uid)
        if data is None:
            return self._fail(404, "not found")
        return self._send(200, raw=data, content_type="video/mp4")


class MockBackend:
    def __init__(self, default_playlist_uuid="00000000-0000-4000-8000-000000000001"):
        self.state = BackendState()
        self.state.default_playlist_uuid = default_playlist_uuid
        handler = type("BoundHandler", (Handler,), {"state": self.state})
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        self.state.base_url = "http://127.0.0.1:%d" % self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)

    def start(self):
        self.thread.start()
        return self

    def stop(self):
        self.server.shutdown()
        self.server.server_close()

    @property
    def url(self):
        return self.state.base_url

    def sign_in_session(self):
        token = self.state.new_session()
        return token
