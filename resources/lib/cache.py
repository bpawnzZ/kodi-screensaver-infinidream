"""On-disk dream cache: playlist, dislikes, dream metadata and verified videos (stdlib only)."""

import json
import os
import time

from .api import is_uuid, _norm_uuid


def _atomic_write_json(path, payload):
    directory = os.path.dirname(path)
    if directory:
        os.makedirs(directory, exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as handle:
        json.dump(payload, handle, separators=(",", ":"))
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(tmp, path)


def _read_json(path):
    try:
        with open(path, "r", encoding="utf-8") as handle:
            payload = json.load(handle)
    except (OSError, ValueError):
        return None
    return payload if isinstance(payload, dict) else None


class DreamCache:
    def __init__(self, root):
        self.root = root
        self.meta_dir = os.path.join(root, "meta")
        self.video_dir = os.path.join(root, "videos")
        self.playlist_path = os.path.join(root, "playlist.json")
        self.dislikes_path = os.path.join(root, "dislikes.json")
        os.makedirs(self.meta_dir, exist_ok=True)
        os.makedirs(self.video_dir, exist_ok=True)
        self._clean_stale_parts()

    def _clean_stale_parts(self):
        try:
            names = os.listdir(self.video_dir)
        except OSError:
            return
        for name in names:
            if name.endswith(".part") or name.endswith(".tmp"):
                try:
                    os.remove(os.path.join(self.video_dir, name))
                except OSError:
                    pass

    # ---- playlist / dislikes --------------------------------------------

    def save_playlist(self, playlist):
        if not isinstance(playlist, dict):
            return
        _atomic_write_json(self.playlist_path, playlist)

    def load_playlist(self):
        return _read_json(self.playlist_path)

    def save_dislikes(self, uuids):
        clean = []
        for value in uuids or []:
            uid = _norm_uuid(value)
            if uid:
                clean.append(uid)
        _atomic_write_json(self.dislikes_path, {"dislikes": clean})

    def load_dislikes(self):
        payload = _read_json(self.dislikes_path)
        if not payload or not isinstance(payload.get("dislikes"), list):
            return []
        return [u for u in (_norm_uuid(v) for v in payload["dislikes"]) if u]

    # ---- metadata --------------------------------------------------------

    def _meta_path(self, uuid_value):
        return os.path.join(self.meta_dir, uuid_value + ".json")

    def get_metadata(self, uuid_value):
        uid = _norm_uuid(uuid_value)
        if not uid:
            return None
        record = _read_json(self._meta_path(uid))
        if not record or _norm_uuid(record.get("uuid")) != uid:
            return None
        return record

    def save_metadata(self, record):
        if not isinstance(record, dict):
            return
        uid = _norm_uuid(record.get("uuid"))
        if not uid:
            return
        saved = dict(record)
        saved["uuid"] = uid
        _atomic_write_json(self._meta_path(uid), saved)

    # ---- videos ----------------------------------------------------------

    def video_path(self, uuid_value):
        uid = _norm_uuid(uuid_value)
        if not uid:
            raise ValueError("invalid dream id")
        return os.path.join(self.video_dir, uid + ".mp4")

    def _md5_path(self, uuid_value):
        return os.path.join(self.video_dir, uuid_value + ".md5")

    def has_video(self, uuid_value):
        uid = _norm_uuid(uuid_value)
        if not uid:
            return False
        return os.path.isfile(os.path.join(self.video_dir, uid + ".mp4"))

    def stored_md5(self, uuid_value):
        uid = _norm_uuid(uuid_value)
        if not uid:
            return ""
        try:
            with open(self._md5_path(uid), "r", encoding="utf-8") as handle:
                return handle.read().strip().lower()
        except OSError:
            return ""

    def record_downloaded_md5(self, uuid_value, md5):
        uid = _norm_uuid(uuid_value)
        if not uid:
            return
        try:
            with open(self._md5_path(uid), "w", encoding="utf-8") as handle:
                handle.write((md5 or "").lower())
        except OSError:
            pass

    def invalidate_video(self, uuid_value):
        uid = _norm_uuid(uuid_value)
        if not uid:
            return
        for path in (os.path.join(self.video_dir, uid + ".mp4"),
                     os.path.join(self.video_dir, uid + ".mp4.part"),
                     self._md5_path(uid)):
            try:
                os.remove(path)
            except OSError:
                pass

    delete_video = invalidate_video

    def md5_mismatch(self, record):
        """True when a cached video's recorded md5 disagrees with a record carrying an md5."""
        uid = _norm_uuid(record.get("uuid")) if isinstance(record, dict) else None
        if not uid or not self.has_video(uid):
            return False
        server_md5 = record.get("md5")
        if not isinstance(server_md5, str) or len(server_md5) != 32:
            return False
        stored = self.stored_md5(uid)
        if not stored:
            return False
        return stored.lower() != server_md5.lower()

    def cached_dreams(self):
        out = []
        try:
            names = sorted(os.listdir(self.video_dir))
        except OSError:
            return out
        for name in names:
            if not name.endswith(".mp4"):
                continue
            uid = _norm_uuid(name[:-4])
            if not uid or not self.has_video(uid):
                continue
            record = self.get_metadata(uid)
            if record:
                out.append(record)
        return out

    def total_bytes(self):
        total = 0
        try:
            names = os.listdir(self.video_dir)
        except OSError:
            return 0
        for name in names:
            if name.endswith(".mp4") or name.endswith(".part"):
                try:
                    total += os.path.getsize(os.path.join(self.video_dir, name))
                except OSError:
                    pass
        return total

    def prune(self, keep, max_bytes, protect=()):
        keep_set = set(u for u in (_norm_uuid(v) for v in keep or []) if u)
        protect_set = set(u for u in (_norm_uuid(v) for v in protect or []) if u)
        candidates = []
        for record in self.cached_dreams():
            uid = record["uuid"]
            if uid in protect_set:
                continue
            try:
                mtime = os.path.getmtime(self.video_path(uid))
            except OSError:
                mtime = 0.0
            candidates.append((uid in keep_set, mtime, uid))
        candidates.sort(key=lambda item: (item[0], item[1], item[2]))
        deleted = []
        for _in_keep, _mtime, uid in candidates:
            if self.total_bytes() <= max_bytes:
                break
            size_before = self.total_bytes()
            self.invalidate_video(uid)
            if self.total_bytes() < size_before:
                deleted.append(uid)
        return deleted


def now_seconds():
    return int(time.time())
