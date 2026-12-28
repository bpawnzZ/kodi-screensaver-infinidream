"""Kodi screensaver window: plays cached dreams full-screen, exits on input.

Kodi treats video playback as user activity and deactivates the screensaver as soon
as the player starts, arming a 15 s StopScript alarm for python screensavers
(ApplicationPowerHandling.cpp). The window therefore keeps playing regardless of
that deactivation, cancels the alarm, and exits on any window action or when
playback stops.
"""

import os
import threading


import xbmc
import xbmcgui

from resources.lib import kodi_paths
from resources.lib.api import FileSessionStore, InfinidreamApi
from resources.lib.cache import DreamCache
from resources.lib.sync import playlist_ids

STATUS_CONTROL = 30001
LOADING_LABEL = 30009
SYNCING_LABEL = 30025
NO_DREAMS_LABEL = 30010
SCRIPT_ALARM = "sssssscreensaver"

# Kodi arms StopScript 15 s after wake; stay comfortably below it.
NO_DREAMS_WAIT_SECONDS = 8.0
STOP_GRACE_POLLS = 4


class _WakeMonitor(xbmc.Monitor):
    def __init__(self, on_deactivated):
        super().__init__()
        self._on_deactivated = on_deactivated

    def onScreensaverDeactivated(self):
        self._on_deactivated()


class ScreensaverWindow(xbmcgui.WindowXML):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._lock = threading.Lock()
        self._exit = threading.Event()
        self._closing = False
        self._playing = False
        self._monitor = None
        self._worker = None
        self._sync_on_start = False

    # -- Kodi window callbacks ------------------------------------------------

    def onInit(self):
        try:
            profile = kodi_paths.profile_dir()
            signed_in = InfinidreamApi(
                FileSessionStore(os.path.join(profile, "session.json"))).signed_in()
            opts = kodi_paths.sync_options()
            stored = DreamCache(profile).load_playlist() or {}
            mode_changed = stored.get("content") != opts.get("content")
        except Exception:
            signed_in, opts, mode_changed = False, {"sync_on_start": False}, False
        # A SFW <-> NSFW switch always re-syncs so the toggle takes effect at once.
        self._sync_on_start = signed_in and (bool(opts.get("sync_on_start")) or mode_changed)
        self._set_status(kodi_paths.translate(SYNCING_LABEL if self._sync_on_start else LOADING_LABEL))
        self._monitor = _WakeMonitor(self._on_deactivated)
        self._worker = threading.Thread(target=self._run, name="infinidream-screensaver", daemon=True)
        self._worker.start()

    def onAction(self, action):
        try:
            action_id = action.getId() if action else ""
        except Exception:
            action_id = ""
        kodi_paths.log("wake on action {!r}".format(action_id))
        self.finish()
        return True

    def _on_deactivated(self):
        if self._playing:
            # Our own playback start wakes the screensaver; cancel the StopScript alarm
            # and keep playing until the user actually sends an action.
            try:
                xbmc.executebuiltin("CancelAlarm(%s)" % SCRIPT_ALARM)
            except Exception:
                pass
            kodi_paths.log("screensaver deactivated by playback; alarm cancelled")
            return
        kodi_paths.log("screensaver deactivated by user before playback")
        self.finish()

    # -- worker ---------------------------------------------------------------

    def _run(self):
        paths = []
        try:
            profile = kodi_paths.profile_dir()
            cache = DreamCache(profile)
            api = InfinidreamApi(FileSessionStore(os.path.join(profile, "session.json")))
            opts = kodi_paths.sync_options()
            if self._sync_on_start and not self._exit.is_set():
                result = kodi_paths.sync_with_settings(api, cache)
                kodi_paths.log("sync: downloaded={} failed={} message={}".format(
                    result.downloaded, result.failed, result.message))
            if not self._exit.is_set():
                ids = playlist_ids(cache, shuffle=opts["shuffle"])
                paths = [cache.video_path(u) for u in ids if cache.has_video(u)]
        except Exception as exc:
            kodi_paths.log("screensaver prep failed: {}".format(exc), xbmc.LOGERROR)
            paths = []

        if self._exit.is_set():
            return
        if paths:
            self._play(paths)
        else:
            self._no_dreams()

    def _play(self, paths):
        playlist = xbmc.PlayList(xbmc.PLAYLIST_VIDEO)
        playlist.clear()
        for index, path in enumerate(paths):
            playlist.add(path, xbmcgui.ListItem(), index)
        if self._exit.is_set():
            return
        player = xbmc.Player()
        self._playing = True
        player.play(playlist, windowed=True, startpos=0)
        for _ in range(50):
            if self._exit.is_set() or player.isPlaying():
                break
            xbmc.sleep(100)
        if not self._exit.is_set():
            xbmc.executebuiltin("PlayerControl(RepeatAll)")
            # Kodi's busy dialog (opened while the player starts) can sit on top of this
            # window's videowindow, hiding the first frame and stalling AV start.
            xbmc.executebuiltin("Dialog.Close(busydialog)")
        kodi_paths.log("playing {} dream(s)".format(len(paths)))
        started = player.isPlaying()
        stopped_polls = 0
        while not self._exit.is_set():
            self._exit.wait(0.25)
            try:
                playing = player.isPlaying()
            except Exception:
                playing = False
            if playing:
                started = True
                stopped_polls = 0
                continue
            if started or stopped_polls >= 20:
                stopped_polls += 1
                if stopped_polls >= STOP_GRACE_POLLS:
                    break
        if not self._exit.is_set():
            kodi_paths.log("playback ended")
            try:
                xbmc.executebuiltin("Action(Back)")
            except Exception:
                self.finish()

    def _no_dreams(self):
        self._set_status(kodi_paths.translate(NO_DREAMS_LABEL))
        kodi_paths.log("no cached dreams to play")
        self._exit.wait(NO_DREAMS_WAIT_SECONDS)
        try:
            xbmc.executebuiltin("Action(Back)")
        except Exception:
            self.finish()

    # -- shutdown -------------------------------------------------------------

    def finish(self):
        with self._lock:
            if self._closing:
                return
            self._closing = True
        kodi_paths.log("finish")
        self._exit.set()
        try:
            xbmc.executebuiltin("PlayerControl(RepeatOff)")
        except Exception:
            pass
        try:
            xbmc.Player().stop()
        except Exception:
            pass
        try:
            xbmc.PlayList(xbmc.PLAYLIST_VIDEO).clear()
        except Exception:
            pass
        try:
            self.close()
        except Exception:
            pass

    def _set_status(self, text):
        try:
            self.getControl(STATUS_CONTROL).setLabel(text)
        except Exception:
            pass


def run():
    window = ScreensaverWindow(
        "screensaver-infinidream.xml", kodi_paths.addon_path(), "default", ""
    )
    try:
        window.doModal()
    finally:
        window.finish()
        del window
