"""Background dream sync: runs as a Kodi service for as long as Kodi is running."""

import os

import xbmc

from resources.lib import kodi_paths
from resources.lib.api import FileSessionStore, InfinidreamApi
from resources.lib.cache import DreamCache

STARTUP_DELAY_SECONDS = 20
DEFAULT_INTERVAL_MINUTES = 10


def sync_once():
    profile = kodi_paths.profile_dir()
    api = InfinidreamApi(FileSessionStore(os.path.join(profile, "session.json")))
    if not api.signed_in():
        return None
    result = kodi_paths.sync_with_settings(api, DreamCache(profile))
    kodi_paths.log("background sync: downloaded={} failed={} message={}".format(
        result.downloaded, result.failed, result.message))
    return result


def run():
    monitor = xbmc.Monitor()
    if monitor.waitForAbort(STARTUP_DELAY_SECONDS):
        return
    player = xbmc.Player()
    while not monitor.abortRequested():
        try:
            opts = kodi_paths.sync_options()
            minutes = max(1, int(opts.get("sync_minutes") or DEFAULT_INTERVAL_MINUTES))
            # Never compete with whatever is playing; the next cycle picks it up.
            if opts.get("sync_on_start") and not player.isPlaying():
                sync_once()
        except Exception as exc:
            kodi_paths.log("background sync failed: {}".format(exc), xbmc.LOGERROR)
        try:
            minutes = max(1, int(kodi_paths.sync_options().get("sync_minutes") or DEFAULT_INTERVAL_MINUTES))
        except Exception:
            minutes = DEFAULT_INTERVAL_MINUTES
        if monitor.waitForAbort(max(60, minutes * 60)):
            break
