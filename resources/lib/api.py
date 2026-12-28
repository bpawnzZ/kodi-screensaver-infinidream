"""infinidream API client (stdlib only).

Protocol mirrored from e-dream-ai/client (GPL-2.0): Networking/EDreamClient.cpp,
ContentDownloader/ServerConfig.cpp and tests/mock-server/server.py.
"""

import hashlib
import json
import os
import re
import threading
import urllib.error
import urllib.parse
import urllib.request
import uuid

DEFAULT_BASE_URL = "https://api-alpha.infinidream.ai"
API_V1 = "/api/v1"
API_V2 = "/api/v2"
CLIENT_VERSION = "0.17.6"
USER_AGENT = "infinidream-screensaver/1.0.0"
MIN_QUOTA_TO_DOWNLOAD = 100 * 1024 * 1024
MAX_JSON_BYTES = 8 * 1024 * 1024
MAX_DREAMS_BATCH = 1000
SESSION_COOKIE = "wos-session"
CHUNK = 64 * 1024

_UUID_RE = re.compile(
    r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\Z"
)
_MD5_RE = re.compile(r"^[0-9a-f]{32}\Z")


def is_uuid(value):
    return isinstance(value, str) and bool(_UUID_RE.match(value))


def _norm_uuid(value):
    if not is_uuid(value):
        return None
    return value.lower()


def _clean(text, limit=200):
    if text is None:
        return ""
    text = str(text).replace("\r", " ").replace("\n", " ")
    return text[:limit]


def _as_int(value, default=0):
    if isinstance(value, bool):
        return default
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return int(value)
    if isinstance(value, str):
        try:
            return int(value.strip())
        except (TypeError, ValueError):
            return default
    return default


class ApiError(Exception):
    def __init__(self, message="", status=0, error_code=""):
        super().__init__(_clean(message, 300))
        self.message = _clean(message, 300)
        self.status = status
        self.error_code = error_code or ""


class FileSessionStore:
    """Sealed session stored as a 0600 file; written atomically."""

    def __init__(self, path):
        self.path = path

    def get(self):
        try:
            with open(self.path, "r", encoding="utf-8") as handle:
                return handle.read().strip()
        except OSError:
            return ""

    def set(self, value):
        if not isinstance(value, str) or not value:
            return
        directory = os.path.dirname(self.path)
        if directory:
            os.makedirs(directory, exist_ok=True)
        tmp = self.path + ".tmp"
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                handle.write(value)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(tmp, self.path)
            try:
                os.chmod(self.path, 0o600)
            except OSError:
                pass
        finally:
            if os.path.exists(tmp):
                try:
                    os.remove(tmp)
                except OSError:
                    pass

    def clear(self):
        try:
            os.remove(self.path)
        except OSError:
            pass


def _allowed_url(url, allow_http_local):
    try:
        parts = urllib.parse.urlsplit(url)
    except ValueError:
        return False
    if parts.scheme == "https":
        return bool(parts.hostname)
    if allow_http_local and parts.scheme == "http" and parts.hostname == "127.0.0.1":
        return True
    return False


class InfinidreamApi:
    def __init__(self, session_store, base_url=DEFAULT_BASE_URL, client_version=CLIENT_VERSION,
                 client_id=None, timeout=30, allow_http_local=False, opener=None):
        base = (base_url or DEFAULT_BASE_URL).rstrip("/")
        self.session_store = session_store
        self.base_url = base
        self.client_version = client_version
        self.client_id = client_id or uuid.uuid4().hex[:32]
        self.timeout = timeout
        self.allow_http_local = bool(allow_http_local)
        self._lock = threading.RLock()
        self._local = threading.local()
        self._opener = opener

    # ---- transport -------------------------------------------------------

    def _get_opener(self):
        if self._opener is not None:
            return self._opener
        if not hasattr(self._local, "opener"):
            self._local.opener = urllib.request.build_opener(_ValidatingRedirectHandler(self.allow_http_local))
        return self._local.opener

    def _standard_headers(self):
        return {
            "Edream-Client-Type": "Linux aarch64 libreelec",
            "Edream-Client-Version": self.client_version,
            "Edream-Client-Id": self.client_id,
            "Edream-Client-Mode": "screensaver",
            "Accept": "application/json",
        }

    def _save_set_cookie(self, headers):
        if headers is None:
            return
        try:
            cookies = headers.get_all("Set-Cookie") or []
        except AttributeError:
            return
        for raw in cookies:
            if "=" not in raw:
                continue
            name, _, rest = raw.partition("=")
            if name.strip() != SESSION_COOKIE:
                continue
            value = rest.split(";", 1)[0].strip()
            if value:
                self.session_store.set(value)

    def _perform(self, method, url, body=None, cookie=None, auth_headers=True, max_bytes=MAX_JSON_BYTES,
                 own_headers=None):
        if not _allowed_url(url, self.allow_http_local):
            raise ApiError("refusing non-https url", 0, "bad_url")
        headers = {}
        data = None
        if own_headers is not None:
            headers.update(own_headers)
        else:
            headers["Content-Type"] = "application/json"
            headers["User-Agent"] = USER_AGENT
            if auth_headers:
                headers.update(self._standard_headers())
            if cookie:
                headers["Cookie"] = "%s=%s" % (SESSION_COOKIE, cookie)
        if body is not None:
            data = json.dumps(body).encode("utf-8")
        request = urllib.request.Request(url, data=data, method=method, headers=headers)
        opener = self._get_opener()
        try:
            response = opener.open(request, timeout=self.timeout)
        except urllib.error.HTTPError as err:
            message = ""
            try:
                raw = err.read(4096)
                message = _error_message_from_body(raw) or _clean(err.reason)
            except Exception:
                message = _clean(getattr(err, "reason", "http error"))
            finally:
                try:
                    err.close()
                except Exception:
                    pass
            raise ApiError(message or "HTTP %s" % err.code, err.code, "") from None
        except (urllib.error.URLError, OSError, TimeoutError) as err:
            raise ApiError("network error: %s" % _clean(err), 0, "network") from None
        try:
            self._save_set_cookie(response.headers)
            raw = response.read(max_bytes + 1)
        except (OSError, ValueError) as err:
            raise ApiError("network error: %s" % _clean(err), 0, "network") from None
        finally:
            try:
                response.close()
            except Exception:
                pass
        if len(raw) > max_bytes:
            raise ApiError("response too large", 0, "bad_response")
        return raw

    def _request_json(self, method, path, body=None, auth=True, cookie=None, require_data=True):
        url = path if path.startswith("http") else self.base_url + path
        raw = self._perform(method, url, body=body, cookie=cookie, auth_headers=auth)
        if not raw:
            raise ApiError("empty response", 0, "bad_response")
        try:
            payload = json.loads(raw.decode("utf-8", "replace"))
        except (ValueError, UnicodeDecodeError):
            raise ApiError("invalid JSON response", 0, "bad_response") from None
        if not isinstance(payload, dict):
            raise ApiError("invalid response shape", 0, "bad_response")
        if payload.get("success") is not True:
            raise ApiError(_clean(payload.get("message") or "request failed"),
                           int(payload.get("status") or 0),
                           _clean(payload.get("errorCode") or ""))
        data = payload.get("data")
        if data is None and not require_data:
            return {}
        if not isinstance(data, dict):
            raise ApiError("response missing data", 0, "bad_response")
        return data

    # ---- auth ------------------------------------------------------------

    def signed_in(self):
        return bool(self.session_store.get())

    def signup(self, email, firstname, lastname):
        email = (email or "").strip()
        firstname = (firstname or "").strip()
        lastname = (lastname or "").strip()
        if not email or not firstname or not lastname:
            raise ApiError("email, first name and last name required", 0, "bad_request")
        self._request_json("POST", API_V2 + "/auth/signup",
                           body={"email": email, "firstname": firstname, "lastname": lastname},
                           auth=False, require_data=False)

    def send_code(self, email):
        email = (email or "").strip()
        if not email:
            raise ApiError("email required", 0, "bad_request")
        self._request_json("POST", API_V2 + "/auth/magic", body={"email": email}, auth=False,
                           require_data=False)

    def verify_code(self, email, code):
        email = (email or "").strip()
        code = (code or "").strip()
        if not email or not code:
            raise ApiError("email and code required", 0, "bad_request")
        data = self._request_json("POST", API_V2 + "/auth/magic",
                                  body={"email": email, "code": code}, auth=False)
        sealed = data.get("sealedSession")
        if not isinstance(sealed, str) or not sealed:
            raise ApiError("no session token returned by backend", 0, "bad_response")
        self.session_store.set(sealed)
        self.refresh()

    def refresh(self):
        with self._lock:
            current = self.session_store.get()
            if not current:
                raise ApiError("not signed in", 401, "invalid_session")
            data = self._request_json("POST", API_V2 + "/auth/refresh", body={}, cookie=current,
                                      auth=True)
            sealed = data.get("sealedSession")
            if not isinstance(sealed, str) or not sealed:
                raise ApiError("no session token returned by refresh", 0, "bad_response")
            self.session_store.set(sealed)

    def logout(self):
        try:
            if self.signed_in():
                self._request_json("GET", API_V2 + "/auth/logout")
        except ApiError:
            pass
        self.session_store.clear()

    # ---- authenticated data endpoints ------------------------------------

    def request_json(self, method, path, body=None):
        last = None
        for attempt in range(3):
            cookie = self.session_store.get()
            if not cookie:
                raise ApiError("not signed in", 401, "invalid_session")
            try:
                return self._request_json(method, path, body=body, cookie=cookie)
            except ApiError as err:
                last = err
                if err.status not in (400, 401):
                    raise
                if attempt > 0:
                    raise
                self.refresh()
        raise last

    def hello(self):
        try:
            data = self.request_json("POST", API_V1 + "/client/hello", body={"reason": "start"})
        except ApiError as err:
            if err.status not in (404, 405):
                raise
            data = self.request_json("GET", API_V1 + "/client/hello")
        out = {
            "quota": max(0, _as_int(data.get("quota"), 0)),
            "quotaExpiresAt": data.get("quotaExpiresAt") if isinstance(data.get("quotaExpiresAt"), str) else None,
            "currentPlaylistUUID": _norm_uuid(data.get("currentPlaylistUUID")),
            "nsfw": data.get("nsfw") is True,
            "dislikesUpdatedAt": data.get("dislikesUpdatedAt") if isinstance(data.get("dislikesUpdatedAt"), str) else None,
        }
        return out

    def playlist(self, uuid_value=""):
        if uuid_value:
            uid = _norm_uuid(uuid_value)
            if not uid:
                raise ApiError("invalid playlist id", 0, "bad_request")
            data = self.request_json("GET", API_V1 + "/client/playlist/" + uid)
            return _normalise_playlist(data.get("playlist"), uid)
        data = self.request_json("GET", API_V1 + "/client/playlist/default")
        return _normalise_playlist(data.get("playlist"), "")

    def dreams(self, uuids):
        wanted = []
        seen = set()
        for value in uuids or []:
            uid = _norm_uuid(value)
            if uid and uid not in seen:
                seen.add(uid)
                wanted.append(uid)
        if not wanted:
            return []
        records = []
        for offset in range(0, len(wanted), MAX_DREAMS_BATCH):
            batch = wanted[offset:offset + MAX_DREAMS_BATCH]
            data = self.request_json("POST", API_V1 + "/client/dream", body={"uuids": batch})
            items = data.get("dreams")
            if not isinstance(items, list):
                raise ApiError("response missing dreams", 0, "bad_response")
            allowed = set(batch)
            for item in items:
                record = _normalise_dream(item)
                if record and record["uuid"] in allowed:
                    records.append(record)
        return records

    def dislikes(self):
        data = self.request_json("GET", API_V1 + "/client/user/dislikes")
        items = data.get("dislikes")
        if not isinstance(items, list):
            return []
        out = []
        for item in items:
            uid = _norm_uuid(item)
            if uid:
                out.append(uid)
        return out

    def download_url(self, uuid_value):
        uid = _norm_uuid(uuid_value)
        if not uid:
            raise ApiError("invalid dream id", 0, "bad_request")
        data = self.request_json("GET", API_V1 + "/client/dream/" + uid + "/url")
        url = data.get("url")
        if not isinstance(url, str) or not _allowed_url(url, self.allow_http_local):
            raise ApiError("refusing invalid download link", 0, "bad_url")
        return url

    def download_to(self, url, dest, expected_md5=""):
        if not isinstance(url, str) or not _allowed_url(url, self.allow_http_local):
            raise ApiError("refusing invalid download link", 0, "bad_url")
        expected = (expected_md5 or "").lower()
        if expected and not _MD5_RE.match(expected):
            raise ApiError("invalid expected md5", 0, "bad_request")
        request = urllib.request.Request(
            url, method="GET",
            headers={"Accept": "video/mp4,*/*", "User-Agent": USER_AGENT})
        part = dest + ".part"
        directory = os.path.dirname(dest)
        if directory:
            os.makedirs(directory, exist_ok=True)
        digest = hashlib.md5()
        written = 0
        try:
            try:
                response = self._get_opener().open(request, timeout=self.timeout)
            except urllib.error.HTTPError as err:
                raise ApiError("download failed: HTTP %s" % err.code, err.code, "") from None
            except (urllib.error.URLError, OSError, TimeoutError) as err:
                raise ApiError("download failed: %s" % _clean(err), 0, "network") from None
            try:
                final_url = response.geturl()
                if not _allowed_url(final_url, self.allow_http_local):
                    raise ApiError("refusing redirected link", 0, "bad_url")
                with open(part, "wb") as handle:
                    while True:
                        chunk = response.read(CHUNK)
                        if not chunk:
                            break
                        written += len(chunk)
                        digest.update(chunk)
                        handle.write(chunk)
                    handle.flush()
                    os.fsync(handle.fileno())
            except ApiError:
                raise
            except (OSError, ValueError) as err:
                raise ApiError("download failed: %s" % _clean(err), 0, "network") from None
            finally:
                try:
                    response.close()
                except Exception:
                    pass
            if written == 0:
                raise ApiError("empty download", 0, "network")
            if expected and digest.hexdigest() != expected:
                raise ApiError("md5 mismatch", 0, "bad_md5")
            os.replace(part, dest)
            return written
        finally:
            if os.path.exists(part):
                try:
                    os.remove(part)
                except OSError:
                    pass


class _ValidatingRedirectHandler(urllib.request.HTTPRedirectHandler):
    def __init__(self, allow_http_local):
        self.allow_http_local = allow_http_local

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not _allowed_url(newurl, self.allow_http_local):
            raise urllib.error.HTTPError(req.full_url, 403, "refusing redirect", headers, fp)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _error_message_from_body(raw):
    try:
        payload = json.loads(raw.decode("utf-8", "replace"))
    except (ValueError, UnicodeDecodeError):
        return _clean(raw.decode("utf-8", "replace"))
    if isinstance(payload, dict):
        for key in ("message", "error"):
            value = payload.get(key)
            if isinstance(value, str) and value:
                return _clean(value)
    return ""


def _normalise_playlist(playlist, uuid_value):
    if isinstance(playlist, list):
        contents = playlist
        name, artist = "Popular dreams", "Various artists"
        nsfw, timestamp, loops, transition = False, 0, 0, None
    elif isinstance(playlist, dict):
        contents = playlist.get("contents")
        if not isinstance(contents, list):
            contents = []
        name = _clean(playlist.get("name"), 80) or "Popular dreams"
        artist = _clean(playlist.get("artist"), 80) or "Various artists"
        nsfw = playlist.get("nsfw") is True
        timestamp = _as_int(playlist.get("timestamp"), 0)
        loops = _as_int(playlist.get("loops"), 0)
        transition = playlist.get("transitionTime")
        if isinstance(transition, bool) or not isinstance(transition, (int, float)):
            transition = None
        else:
            transition = float(transition)
    else:
        raise ApiError("invalid playlist shape", 0, "bad_response")
    entries = []
    seen = set()
    for item in contents:
        if not isinstance(item, dict):
            continue
        uid = _norm_uuid(item.get("uuid"))
        if not uid or uid in seen:
            continue
        seen.add(uid)
        start = item.get("start_keyframe")
        end = item.get("end_keyframe")
        start = start if isinstance(start, str) and start else None
        end = end if isinstance(end, str) and end else None
        entries.append({
            "uuid": uid,
            "start_keyframe": start,
            "end_keyframe": end,
            "timestamp": _as_int(item.get("timestamp"), 0),
        })
    return {
        "uuid": uuid_value or "",
        "name": name,
        "artist": artist,
        "nsfw": nsfw,
        "timestamp": timestamp,
        "loops": loops,
        "transitionTime": transition,
        "contents": entries,
    }


def _normalise_dream(item):
    if not isinstance(item, dict):
        return None
    uid = _norm_uuid(item.get("uuid"))
    if not uid:
        return None
    md5 = item.get("md5")
    md5 = md5.lower() if isinstance(md5, str) and _MD5_RE.match(md5.lower()) else ""
    fps = item.get("fps")
    size = _as_int(item.get("size"), 0)
    return {
        "uuid": uid,
        "name": _clean(item.get("name"), 120),
        "artist": _clean(item.get("artist"), 120),
        "size": size,
        "status": _clean(item.get("status"), 40),
        "fps": fps if isinstance(fps, str) else (str(fps) if isinstance(fps, (int, float)) and not isinstance(fps, bool) else ""),
        "frames": _as_int(item.get("frames"), 0),
        "thumbnail": _clean(item.get("thumbnail"), 200),
        "upvotes": _as_int(item.get("upvotes"), 0),
        "downvotes": _as_int(item.get("downvotes"), 0),
        "nsfw": item.get("nsfw") is True,
        "frontendUrl": _clean(item.get("frontendUrl"), 200),
        "video_timestamp": _as_int(item.get("video_timestamp"), 0),
        "timestamp": _as_int(item.get("timestamp"), 0),
        "activityLevel": item.get("activityLevel") if isinstance(item.get("activityLevel"), (int, float)) and not isinstance(item.get("activityLevel"), bool) else 1.0,
        "md5": md5,
    }
