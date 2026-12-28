"""Kodi program wizard: create account, sign in, sync now, sign out."""

import os

import xbmc
import xbmcgui

from resources.lib import kodi_paths
from resources.lib.api import ApiError, FileSessionStore, InfinidreamApi
from resources.lib.cache import DreamCache


def _context():
    profile = kodi_paths.profile_dir()
    api = InfinidreamApi(FileSessionStore(os.path.join(profile, "session.json")))
    return api, DreamCache(profile), profile


def _sign_in(dialog, api, cache):
    email = dialog.input(
        kodi_paths.translate(30014),
        defaultt=kodi_paths.get_setting_string("email"),
        type=xbmcgui.INPUT_ALPHANUM,
    )
    if not email or not email.strip():
        return
    email = email.strip()
    kodi_paths.set_setting_string("email", email)
    try:
        api.send_code(email)
    except Exception as exc:
        kodi_paths.notify(kodi_paths.translate(30020) % exc, error=True)
        return

    code = dialog.input(kodi_paths.translate(30015), type=xbmcgui.INPUT_ALPHANUM)
    if not code or not code.strip():
        return
    try:
        api.verify_code(email, code.strip())
    except Exception as exc:
        kodi_paths.notify(kodi_paths.translate(30020) % exc, error=True)
        return

    kodi_paths.notify(kodi_paths.translate(30016))
    _sync(api, cache)


def _sign_up(dialog, api, cache):
    email = dialog.input(
        kodi_paths.translate(30014),
        defaultt=kodi_paths.get_setting_string("email"),
        type=xbmcgui.INPUT_ALPHANUM,
    )
    if not email or not email.strip():
        return
    email = email.strip()
    firstname = dialog.input(kodi_paths.translate(30028), type=xbmcgui.INPUT_ALPHANUM)
    if not firstname or not firstname.strip():
        return
    lastname = dialog.input(kodi_paths.translate(30029), type=xbmcgui.INPUT_ALPHANUM)
    if not lastname or not lastname.strip():
        return
    kodi_paths.set_setting_string("email", email)
    try:
        api.signup(email, firstname.strip(), lastname.strip())
    except Exception as exc:
        kodi_paths.notify(kodi_paths.translate(30031) % exc, error=True)
        return
    kodi_paths.notify(kodi_paths.translate(30030))

    code = dialog.input(kodi_paths.translate(30015), type=xbmcgui.INPUT_ALPHANUM)
    if not code or not code.strip():
        return
    try:
        api.verify_code(email, code.strip())
    except Exception as exc:
        kodi_paths.notify(kodi_paths.translate(30020) % exc, error=True)
        return

    kodi_paths.notify(kodi_paths.translate(30016))
    _sync(api, cache)


def _sync(api, cache):
    if not api.signed_in():
        kodi_paths.notify(kodi_paths.translate(30024), error=True)
        return
    try:
        result = kodi_paths.sync_with_settings(api, cache)
    except ApiError as exc:
        kodi_paths.notify(kodi_paths.translate(30018) % exc, error=True)
        return
    except Exception as exc:
        kodi_paths.log("sync failed: {}".format(exc), xbmc.LOGERROR)
        kodi_paths.notify(kodi_paths.translate(30018) % exc, error=True)
        return
    kodi_paths.notify(kodi_paths.translate(30017) % (result.downloaded, result.failed))


def _sign_out(api, profile):
    try:
        api.request_json("GET", "/api/v2/auth/logout")
    except Exception as exc:
        kodi_paths.log("logout request failed: {}".format(exc), xbmc.LOGWARNING)
    FileSessionStore(os.path.join(profile, "session.json")).clear()
    kodi_paths.notify(kodi_paths.translate(30019))


def run():
    dialog = xbmcgui.Dialog()
    api, cache, profile = _context()
    while True:
        state = kodi_paths.translate(30027 if api.signed_in() else 30024)
        title = "{} - {}".format(kodi_paths.translate(30000), state)
        options = [
            kodi_paths.translate(30011),
            kodi_paths.translate(30012),
            kodi_paths.translate(30013),
            kodi_paths.translate(30032),
        ]
        choice = dialog.select(title, options)
        if choice < 0:
            return
        if choice == 0:
            _sign_in(dialog, api, cache)
        elif choice == 1:
            _sign_up(dialog, api, cache)
        elif choice == 2:
            _sync(api, cache)
        else:
            _sign_out(api, profile)
