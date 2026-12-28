"""Playback loop: our dreams play, but an external video must take over."""

import os
import sys
import types
import unittest

_SAVED = {}


class _FakePlayer:
    def __init__(self):
        self.playing = None
        self.playing_file = ""
        self.play_calls = []
        self.stopped = 0
        self.on_play = None

    def isPlaying(self):
        return self.playing is not None

    def getPlayingFile(self):
        if self.playing is None:
            raise RuntimeError("nothing playing")
        return self.playing_file

    def play(self, path, windowed=False):
        self.play_calls.append(path)
        self.playing = path
        self.playing_file = path
        if self.on_play:
            self.on_play(self)

    def stop(self):
        self.stopped += 1
        self.playing = None
        self.playing_file = ""


PLAYER = _FakePlayer()


class _FakeHome:
    """xbmcgui.Window(10000): the shared property bag between instances."""

    def __init__(self):
        self.props = {}

    def setProperty(self, key, value):
        self.props[key] = str(value)

    def getProperty(self, key, default=""):
        return self.props.get(key, default)


HOME = _FakeHome()


class _FakeWindowXML:
    def __init__(self, *args, **kwargs):
        self.closed = False

    def close(self):
        self.closed = True

    def getControl(self, control_id):
        class _Ctl:
            def setLabel(self, text):
                pass

        return _Ctl()


def _install_fakes():
    xbmc = types.ModuleType("xbmc")
    xbmc.LOGINFO = 1
    xbmc.LOGERROR = 4
    xbmc.Player = lambda: PLAYER
    xbmc.sleep = lambda ms: None
    xbmc.log = lambda *a, **k: None
    xbmc.executebuiltin = lambda *a, **k: None
    xbmc.PlayList = lambda *a, **k: types.SimpleNamespace(clear=lambda: None)
    xbmc.PLAYLIST_VIDEO = 0
    xbmc.Monitor = object

    xbmcgui = types.ModuleType("xbmcgui")
    xbmcgui.WindowXML = _FakeWindowXML
    xbmcgui.Window = lambda *a, **k: HOME

    xbmcaddon = types.ModuleType("xbmcaddon")
    xbmcaddon.Addon = lambda *a, **k: None

    xbmcvfs = types.ModuleType("xbmcvfs")
    xbmcvfs.translatePath = lambda p: p

    mods = {
        "xbmc": xbmc,
        "xbmcgui": xbmcgui,
        "xbmcaddon": xbmcaddon,
        "xbmcvfs": xbmcvfs,
    }
    for name, mod in mods.items():
        _SAVED[name] = sys.modules.get(name)
        sys.modules[name] = mod


def _remove_fakes():
    for name in ("xbmc", "xbmcgui", "xbmcaddon", "xbmcvfs", "resources.lib.kodi_screensaver"):
        if name in _SAVED:
            if _SAVED[name] is None:
                sys.modules.pop(name, None)
            else:
                sys.modules[name] = _SAVED[name]
        else:
            sys.modules.pop(name, None)


class ScreensaverPlaybackTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        _install_fakes()
        from resources.lib import kodi_screensaver as mod

        cls.mod = mod
        cls.window_cls = mod.ScreensaverWindow

    @classmethod
    def tearDownClass(cls):
        _remove_fakes()

    def setUp(self):
        PLAYER.playing = None
        PLAYER.playing_file = ""
        PLAYER.play_calls = []
        PLAYER.stopped = 0
        PLAYER.on_play = None
        HOME.props.clear()
        self.window = self.window_cls()
        # onInit claims ownership; tests calling _play directly do it here.
        HOME.setProperty(self.mod.OWNER_PROP, self.window._token)

    def test_normal_end_plays_next_dream(self):
        dreams = ["/cache/a.mp4", "/cache/b.mp4"]
        window = self.window

        def finish_each(player):
            # Each dream ends as soon as it starts; stop the loop after both.
            player.playing = None
            player.playing_file = ""
            if len(player.play_calls) == len(dreams):
                window._exit.set()

        PLAYER.on_play = finish_each
        self.window._play(dreams)
        self.assertEqual(PLAYER.play_calls, dreams)
        self.assertFalse(self.window._external)

    def test_external_video_takes_over_and_is_not_stopped(self):
        def external_after_start(player):
            # Remote starts a movie right after our dream starts: the dream is
            # replaced by the movie, so isPlaying() stays True but the file changes.
            player.playing = "movie"
            player.playing_file = "/storage/videos/movie.mkv"

        PLAYER.on_play = external_after_start
        self.window._play(["/cache/a.mp4", "/cache/b.mp4"])
        self.assertEqual(len(PLAYER.play_calls), 1)
        self.assertTrue(self.window._external)
        self.assertTrue(self.window.closed)
        self.assertEqual(PLAYER.stopped, 0)

    def test_stops_current_playback_before_first_dream(self):
        window = self.window
        PLAYER.playing = "movie"
        PLAYER.playing_file = "/storage/videos/movie.mkv"

        def finish(player):
            player.playing = None
            player.playing_file = ""
            window._exit.set()

        PLAYER.on_play = finish
        window._play(["/cache/a.mp4"])
        self.assertGreaterEqual(PLAYER.stopped, 1)
        self.assertEqual(PLAYER.play_calls, ["/cache/a.mp4"])
        self.assertFalse(window._external)

    def test_a_newer_instance_supersedes_and_leaves_the_player_alone(self):
        window = self.window

        def newer_instance_starts(player):
            # Kodi started a second screensaver instance while ours plays: it takes
            # ownership, so our loop must exit without stopping its playback.
            HOME.setProperty(self.mod.OWNER_PROP, "newer")

        PLAYER.on_play = newer_instance_starts
        window._play(["/cache/a.mp4", "/cache/b.mp4"])
        self.assertEqual(len(PLAYER.play_calls), 1)
        self.assertTrue(window._external)
        self.assertTrue(window.closed)
        self.assertEqual(PLAYER.stopped, 0)

    def test_stale_instance_action_does_not_stop_the_newer_playback(self):
        HOME.setProperty(self.mod.OWNER_PROP, "newer")
        PLAYER.playing = "dream"
        PLAYER.playing_file = "/cache/a.mp4"
        self.window.onAction(None)
        self.assertTrue(self.window.closed)
        self.assertEqual(PLAYER.stopped, 0)

    def test_normal_end_and_no_external_stops_playback_on_finish(self):
        self.window.finish()
        self.assertEqual(PLAYER.stopped, 1)
        self.assertTrue(self.window.closed)


if __name__ == "__main__":
    unittest.main()
