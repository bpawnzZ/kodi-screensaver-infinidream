"""Kodi screensaver window: plays cached dreams full-screen, exits on input.

Kodi treats video playback as user activity and deactivates the screensaver as soon
as the player starts, arming a 15 s StopScript alarm for python screensavers
(ApplicationPowerHandling.cpp). The window therefore keeps playing regardless of
that deactivation, cancels the alarm, and exits on any window action or when
playback stops.
"""

import os
import threading
import time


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
# Window(10000) property holding the newest instance's token: only the newest
# screensaver instance plays. A plain window-close on wake used to leave the script
# running (Kodi's StopScript alarm is cancelled), and Kodi can start a second
# instance while the first is still up — two loops then fight over the player and a
# single back press only closed one of them.
OWNER_PROP = "screensaver.infinidream.owner"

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
        self._external = False
        self._dream_paths = set()
        self._monitor = None
        self._worker = None
        self._sync_on_start = False
        self._token = str(time.time_ns())
        self._started = False

    # -- ownership ----------------------------------------------------------

    def _owns(self):
        """True while this is the newest screensaver instance."""
        try:
            return xbmcgui.Window(10000).getProperty(OWNER_PROP) == self._token
        except Exception:
            return True

    # -- Kodi window callbacks ------------------------------------------------

    def onInit(self):
        if self._started:
            return
        self._started = True
        try:
            xbmcgui.Window(10000).setProperty(OWNER_PROP, self._token)
        except Exception:
            pass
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
        if not self._owns():
            # A newer screensaver instance owns the player now: close quietly.
            self._external = True
            self.finish()
            return True
        if self._external_playback(xbmc.Player()):
            # A video started externally; a keypress must not stop it.
            self._external = True
        self.finish()
        return True

    def _on_deactivated(self):
        if not self._owns():
            self._external = True
            self.finish()
            return
        if self._playing:
            if self._external_playback(xbmc.Player()):
                kodi_paths.log("screensaver deactivated by external playback")
                self._external = True
                self.finish()
                return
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

    def _external_playback(self, player):
        """True when the player is playing something that is not one of our dreams.

        A remote or add-on starting a video while the screensaver is up must win:
        without this check our loop sees isPlaying() drop as the dream is replaced
        and immediately calls play() for the next dream, killing the new video.
        """
        try:
            if not player.isPlaying():
                return False
            playing = player.getPlayingFile()
        except Exception:
            return False
        return bool(playing) and os.path.normpath(playing) not in self._dream_paths

    def _play(self, paths):
        # One dream at a time in our own loop: Kodi's playlist RepeatAll wrap was
        # landing back on the last item (7,6,7,6...) instead of item 0.
        player = xbmc.Player()
        self._dream_paths = set(os.path.normpath(p) for p in paths)
        self._playing = True
        kodi_paths.log("playing {} dream(s)".format(len(paths)))
        if player.isPlaying():
            # Screensaver takes over the player: stop whatever is playing first,
            # then let it settle, or the first dream fails to open.
            kodi_paths.log("stopping current playback before playing dreams")
            try:
                player.stop()
            except Exception:
                pass
            for _ in range(15):
                if not player.isPlaying():
                    break
                xbmc.sleep(100)
            xbmc.sleep(500)
        index = 0
        while not self._exit.is_set():
            if not self._owns():
                kodi_paths.log("superseded by a newer screensaver instance")
                self._external = True
                self.finish()
                return
            if self._external_playback(player):
                kodi_paths.log("external playback took over; closing screensaver")
                self._external = True
                self.finish()
                return
            path = paths[index % len(paths)]
            try:
                player.play(path, windowed=True)
            except Exception as exc:
                kodi_paths.log("play failed: {}".format(exc), xbmc.LOGERROR)
                index += 1
                continue
            for _ in range(30):
                if self._exit.is_set() or player.isPlaying():
                    break
                xbmc.sleep(100)
            if self._exit.is_set():
                return
            if not player.isPlaying():
                index += 1
                continue
            if self._external_playback(player):
                kodi_paths.log("external playback took over; closing screensaver")
                self._external = True
                self.finish()
                return
            # Kodi's busy dialog (opened while the player starts) can sit on top of this
            # window's videowindow, hiding the first frame and stalling AV start.
            try:
                xbmc.executebuiltin("Dialog.Close(busydialog)")
            except Exception:
                pass
            while not self._exit.is_set() and player.isPlaying():
                if not self._owns():
                    kodi_paths.log("superseded by a newer screensaver instance")
                    self._external = True
                    self.finish()
                    return
                if self._external_playback(player):
                    kodi_paths.log("external playback took over; closing screensaver")
                    self._external = True
                    self.finish()
                    return
                self._exit.wait(0.25)
            index += 1
        kodi_paths.log("playback loop ended")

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
        if not self._external:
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
