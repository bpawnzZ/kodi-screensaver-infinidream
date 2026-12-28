"""Kodi glue: addon info, profile dir, settings, localization and logging."""

import os

import xbmc
import xbmcaddon
import xbmcgui
import xbmcvfs

ADDON_ID = "screensaver.infinidream"


def addon():
    return xbmcaddon.Addon(ADDON_ID)


def addon_path():
    return xbmcvfs.translatePath(addon().getAddonInfo("path"))


def profile_dir():
    path = xbmcvfs.translatePath(addon().getAddonInfo("profile"))
    if not os.path.isdir(path):
        os.makedirs(path, exist_ok=True)
    return path


def translate(string_id):
    return addon().getLocalizedString(string_id)


def log(message, level=xbmc.LOGINFO):
    xbmc.log("[{}] {}".format(ADDON_ID, str(message)[:500]), level)


def get_setting_bool(key, default=False):
    try:
        return bool(addon().getSettingBool(key))
    except Exception:
        return default


def get_setting_int(key, default=0):
    try:
        return int(addon().getSettingInt(key))
    except Exception:
        try:
            return int(addon().getSetting(key) or default)
        except Exception:
            return default


def get_setting_string(key, default=""):
    try:
        return addon().getSettingString(key)
    except Exception:
        return default


def set_setting_string(key, value):
    try:
        addon().setSettingString(key, value)
    except Exception:
        pass


def sync_options():
    """Settings needed by sync/playlist, with safe lower bounds."""
    from resources.lib.sync import resolve_content

    allow_nsfw, playlist_uuid = resolve_content(get_setting_string("content", "sfw"))
    return {
        "sync_on_start": get_setting_bool("sync_on_start", True),
        "sync_minutes": max(1, get_setting_int("sync_minutes", 10)),
        "content": get_setting_string("content", "sfw"),
        "allow_nsfw": allow_nsfw,
        "playlist_uuid": playlist_uuid,
        "shuffle": get_setting_bool("shuffle", False),
        "max_dreams": max(1, get_setting_int("max_dreams", 8)),
        "max_cache_bytes": max(1, get_setting_int("max_cache_mb", 2000)) * 1024 * 1024,
    }


def sync_with_settings(api, cache):
    from resources.lib.sync import sync

    opts = sync_options()
    return sync(
        api,
        cache,
        max_dreams=opts["max_dreams"],
        max_cache_bytes=opts["max_cache_bytes"],
        allow_nsfw=opts["allow_nsfw"],
        shuffle=opts["shuffle"],
        playlist_uuid=opts["playlist_uuid"],
        log=log,
    )


def notify(message, error=False):
    icon = addon().getAddonInfo("icon")
    xbmcgui.Dialog().notification(
        translate(30000),
        message,
        icon or "",
        xbmcgui.NOTIFICATION_ERROR if error else xbmcgui.NOTIFICATION_INFO,
        5000,
    )
