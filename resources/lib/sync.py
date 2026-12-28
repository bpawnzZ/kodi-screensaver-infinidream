"""Best-effort sync: hello -> playlist -> metadata -> filter -> order -> prefetch -> prune."""

import os
import time

from .api import ApiError, MIN_QUOTA_TO_DOWNLOAD, _norm_uuid, is_uuid
from .ordering import order_dreams

SYNC_LOCK_NAME = "sync.lock"
SYNC_LOCK_STALE_SECONDS = 900


def _lock_path(cache):
    return os.path.join(cache.root, SYNC_LOCK_NAME)


def _acquire_lock(cache):
    """One synchroniser at a time across Kodi's interpreter threads (screensaver,
    wizard and the background service share this profile directory)."""
    path = _lock_path(cache)
    try:
        if os.path.exists(path) and time.time() - os.path.getmtime(path) < SYNC_LOCK_STALE_SECONDS:
            return None
        if os.path.exists(path):
            os.remove(path)
    except OSError:
        pass
    try:
        fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644)
        try:
            os.write(fd, str(os.getpid()).encode("ascii"))
        finally:
            os.close(fd)
        return path
    except FileExistsError:
        return None
    except OSError:
        return path


def _release_lock(path):
    try:
        os.remove(path)
    except OSError:
        pass


NSFW_PLAYLIST_UUID = "e2c1a582-d846-4ac5-845e-309b3a651d56"


def resolve_content(content):
    """Map the add-on's single SFW/NSFW switch to (allow_nsfw, playlist_uuid)."""
    if str(content or "").strip().lower() == "nsfw":
        return True, NSFW_PLAYLIST_UUID
    return False, ""


class SyncResult:
    def __init__(self, downloaded=0, failed=0, playlist_name="", message="ok", pruned=None):
        self.downloaded = downloaded
        self.failed = failed
        self.playlist_name = playlist_name or ""
        self.message = message or ""
        self.pruned = list(pruned or [])

    def __repr__(self):
        return "SyncResult(downloaded=%d, failed=%d, playlist_name=%r, message=%r, pruned=%r)" % (
            self.downloaded, self.failed, self.playlist_name, self.message, self.pruned)


def _is_playable(record, allow_nsfw, dislikes):
    if not isinstance(record, dict):
        return False
    uid = _norm_uuid(record.get("uuid"))
    if not uid:
        return False
    if record.get("status") != "processed":
        return False
    if uid in dislikes:
        return False
    if not allow_nsfw and record.get("nsfw") is True:
        return False
    return True


def playlist_ids(cache, shuffle=False, rng=None):
    """Ordered uuids of locally playable dreams (online playlist first, offline fallback)."""
    playlist = cache.load_playlist() or {}
    allow_nsfw = playlist.get("allow_nsfw") is True
    dislikes = set(cache.load_dislikes())

    def playable_uuids():
        out = set()
        for record in cache.cached_dreams():
            uid = record.get("uuid")
            if cache.has_video(uid) and not cache.md5_mismatch(record) and _is_playable(record, allow_nsfw, dislikes):
                out.add(uid)
        return out

    available = playable_uuids()
    if not available:
        return []
    entries = playlist.get("contents") if isinstance(playlist.get("contents"), list) else []
    ordered = order_dreams(entries, available, shuffle=shuffle, rng=rng)
    if ordered:
        return ordered
    offline = [{"uuid": uid, "start_keyframe": None, "end_keyframe": None} for uid in sorted(available)]
    return order_dreams(offline, available, shuffle=shuffle, rng=rng)


def sync(api, cache, max_dreams=8, max_cache_bytes=2_000_000_000, allow_nsfw=False,
         shuffle=False, playlist_uuid="", log=None, progress=None):
    log = log or (lambda _msg: None)
    lock = _acquire_lock(cache)
    if lock is None:
        log("sync skipped: another sync is running")
        return SyncResult(message="sync already running")
    try:
        return _sync(api, cache, max_dreams, max_cache_bytes, allow_nsfw, shuffle,
                     playlist_uuid, log, progress)
    finally:
        _release_lock(lock)


def _sync(api, cache, max_dreams, max_cache_bytes, allow_nsfw, shuffle, playlist_uuid,
          log, progress):
    try:
        cache._clean_stale_parts()
    except Exception:
        pass
    if not api.signed_in():
        return SyncResult(message="not signed in")
    try:
        hello = api.hello()
    except ApiError as err:
        log("hello failed: %s" % err.message)
        return SyncResult(message="offline: %s" % err.message)

    quota = hello.get("quota") or 0
    account_nsfw_off = bool(allow_nsfw) and not hello.get("nsfw")
    if account_nsfw_off:
        log("NSFW mode selected but the account profile flag is off")
    effective_nsfw = bool(allow_nsfw) and bool(hello.get("nsfw"))
    wanted = _norm_uuid(playlist_uuid) if isinstance(playlist_uuid, str) else ""
    playlist_uuid = wanted or hello.get("currentPlaylistUUID") or ""
    try:
        playlist = api.playlist(playlist_uuid)
    except ApiError as err:
        log("playlist failed: %s" % err.message)
        return SyncResult(message="offline: %s" % err.message)

    try:
        dislikes = api.dislikes()
        cache.save_dislikes(dislikes)
    except ApiError as err:
        log("dislikes failed: %s" % err.message)
        dislikes = cache.load_dislikes()
    dislike_set = set(dislikes)

    entries = playlist.get("contents") or []
    meta_needed = []
    records = {}
    seen = set()
    for entry in entries:
        uid = entry["uuid"]
        seen.add(uid)
        record = cache.get_metadata(uid)
        if record is not None:
            records[uid] = record
        stale = record is None or int(record.get("timestamp") or 0) < int(entry.get("timestamp") or 0)
        if stale:
            meta_needed.append(uid)
    if meta_needed:
        try:
            fetched = api.dreams(meta_needed)
        except ApiError as err:
            log("metadata failed: %s" % err.message)
            fetched = []
        for record in fetched:
            cache.save_metadata(record)
            records[record["uuid"]] = record
            if cache.has_video(record["uuid"]) and cache.md5_mismatch(record):
                log("md5 changed for %s, dropping cached video" % record["uuid"])
                cache.invalidate_video(record["uuid"])

    playable_entries = []
    playable_records = {}
    for entry in entries:
        uid = entry["uuid"]
        record = records.get(uid)
        if record and _is_playable(record, effective_nsfw, dislike_set):
            playable_entries.append(entry)
            playable_records[uid] = record

    stored = dict(playlist)
    stored["contents"] = playable_entries
    stored["allow_nsfw"] = effective_nsfw
    stored["content"] = "nsfw" if effective_nsfw else "sfw"
    cache.save_playlist(stored)

    ordered = order_dreams(playable_entries, set(playable_records), shuffle=False)
    downloaded = 0
    failed = 0
    pruned = []
    message = "ok"
    if not ordered:
        message = "NSFW is off in your infinidream account" if account_nsfw_off else "no dreams"
    cached_count = sum(1 for uid in playable_records if cache.has_video(uid))
    keep = list(ordered)
    for uid in ordered:
        if cache.has_video(uid):
            if cache.md5_mismatch(playable_records[uid]):
                cache.invalidate_video(uid)
            else:
                continue
        if cached_count >= max_dreams:
            message = "max dreams cached"
            break
        if quota < MIN_QUOTA_TO_DOWNLOAD:
            message = "quota below 100 MiB"
            break
        record = playable_records[uid]
        expected = int(record.get("size") or 0)
        if cache.total_bytes() + expected > max_cache_bytes:
            pruned += cache.prune(keep=keep, max_bytes=max(0, max_cache_bytes - expected),
                                  protect=keep)
            if cache.total_bytes() + expected > max_cache_bytes or cache.total_bytes() >= max_cache_bytes:
                message = "cache budget reached"
                break
        try:
            url = api.download_url(uid)
            written = api.download_to(url, cache.video_path(uid), expected_md5=record.get("md5", ""))
        except ApiError as err:
            failed += 1
            log("download %s failed: %s" % (uid, err.message))
            continue
        cache.record_downloaded_md5(uid, record.get("md5", ""))
        quota = max(0, quota - written)
        cached_count += 1
        downloaded += 1
        if progress:
            try:
                progress(downloaded)
            except Exception:
                pass

    pruned += cache.prune(keep=keep, max_bytes=max_cache_bytes)
    log("sync done: downloaded=%d failed=%d message=%s" % (downloaded, failed, message))
    return SyncResult(downloaded=downloaded, failed=failed, playlist_name=playlist.get("name", ""),
                      message=message, pruned=pruned)
