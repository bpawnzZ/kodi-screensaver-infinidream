# AGENT.md — kodi-screensaver-infinidream

Kodi 21 Python screensaver add-on (`screensaver.infinidream`) that plays the user's
infinidream.ai dreams on LibreELEC / Raspberry Pi 5. Protocol ported from
`e-dream-ai/client` (read-only clone at `~/git/infinidream-client`, branch `master`).

## Layout

- `resources/lib/{api,cache,ordering,sync}.py` — stdlib-only core (no `xbmc` import); unit-tested.
- `resources/lib/kodi_{paths,screensaver,wizard}.py` — Kodi glue (xbmc/xbmcgui/xbmcaddon).
- `entrypointscreensaver.py`, `entrypointscript.py` — Kodi extension entries.
- `resources/settings.xml` — **Kodi 21 v1 schema requires child elements** (`<level>`,
  `<default>`, `<control>`). Attribute style only works in the legacy un-versioned format.
  A `type="string"` setting needs `<constraints><allowempty>true</allowempty></constraints>`
  when its default is empty.
- `repository.infinidream/` — the Kodi repository add-on (id `repository.infinidream`) whose
  `xbmc.addon.repository` dir points at GitHub Pages:
  `https://bpawnzZ.github.io/kodi-screensaver-infinidream/{addons.xml,addons.xml.md5,<id>/<zip>}`.
- `scripts/package.py` — single build entry: add-on zip, repository zip, and `dist/repo/`
  (addons.xml + md5 + per-addon zip dirs) — the workflow calls it and nothing duplicates it.
- `.github/workflows/build.yml` — tests; `scripts/package.py`; publish `dist/repo` to the
  `gh-pages` branch (peaceiris/actions-gh-pages, push to main or tags); release on `v*` tags
  with both zips attached.
- Release steps: bump `addon.xml` version, `git tag vX.Y.Z`, push tag; CI publishes Pages and
  the release. Repository add-on version (`repository.infinidream/addon.xml`) lives separately.
- `openspec/` (gitignored, local): design.md is the protocol reference.

## Verify

```bash
python3 -m unittest discover -s tests -t . -v    # 70 tests, stdlib mock backend
python3 scripts/package.py                       # dist/*.zip + dist/repo/
bash .hermes/verify.sh                           # local verifier
```

## Deploy to the Pi (ssh libreelec)

1. Stop Kodi, copy add-on tree to `/storage/.kodi/addons/screensaver.infinidream/`, start Kodi
   (`systemctl stop kodi; sleep 2; systemctl --no-block start kodi`, wait ~28 s).
2. Enable via JSON-RPC (HTTP 8080 with guisettings creds; raw 9090 is not HTTP):
   `Addons.SetAddonEnabled {"addonid":"screensaver.infinidream","enabled":true}`.
3. `/storage/idream-rpc.py` + `/storage/idream-req.jsonl` on the Pi are a generic JSON-RPC
   runner: `python3 /storage/idream-rpc.py /storage/idream-req.jsonl` (reads creds itself).
4. Cache lives in `/storage/.kodi/userdata/addon_data/screensaver.infinidream/`
   (`meta/<uuid>.json`, `videos/<uuid>.mp4` + `.md5`, `playlist.json`, `session.json`).
   Seeded test content: 3 upstream test videos, meta `status:"processed"`, md5 sidecars,
   playlist with keyframe chain A→B→C.

## Kodi 21 behaviour that the screensaver depends on (measured + source-read)

- `xbmc.PlayList(xbmc.PLAYLIST_VIDEO)` + `xbmc.Player().play(playlist, windowed=True, startpos=0)`
  — a Python list is invalid; the legacy `play(path)` form wakes the screensaver itself.
- **Kodi treats video playback as activity and wakes the screensaver ~130 ms after playback
  starts**, arming `StopScript` on the python screensaver after 15 s
  (`ApplicationPowerHandling.cpp`). The add-on handles `onScreensaverDeactivated` by calling
  builtin `CancelAlarm(ssssssscreensaver)` and **keeps playing**; the alarm name must match
  `SCRIPT_ALARM` in Kodi source (`ssssssscreensaver` string in the Pi's kodi.bin).
- `onAction` on the WindowXML closes and stops playback on any remote key — unless
  external playback took over (a remote/add-on video started while the screensaver was
  up): then `_external_playback()` sees a playing file that is not one of the cached
  dreams, `finish()` skips `Player().stop()`/playlist clear, and the keypress leaves that
  video alone (v1.5.1).
- Playback is our own one-dream-at-a-time loop (`player.play(path, windowed=True)` per
  file) — Kodi's PlayList + RepeatAll wrapped 7,6,7,6 on 21.3 (v1.4.0). `_play()` stops
  any active player (poll idle ≤1.5 s + 0.5 s settle) before the first dream (v1.5.2).
- **Only one screensaver instance may play (v1.5.3).** Kodi re-invokes `onInit` on the
  window after the playback wake, so an unguarded `onInit` spawns a second worker thread
  and the two loops fight over the player (same dream reopened every ~8 s; a back press
  closes one window and the other keeps playing in the background). `onInit` is guarded
  by `_started`, and the newest instance claims ownership via the `Window(10000)` property
  `screensaver.infinidream.owner` (a `time_ns` token); any instance whose token no longer
  matches sets `_external`, closes quietly and never calls `Player().stop()` (checked in
  the play loop, the wait poll, `onAction` and `_onScreensaverDeactivated`).
- The busy dialog (`DialogBusy`) opened while the player starts is closed explicitly
  (`Dialog.Close(busydialog)`); with V4L2/DRMPRIME the video renders on a DRM overlay plane.
  **A Kodi screenshot (`Input.ExecuteAction screenshot`) does NOT contain the video plane** —
  it shows the stale GUI frame (busy overlay). Prove video is on screen by the DRM plane
  being active: `/sys/kernel/debug/dri/1/state` → a plane with `format=YU12`, `fb!=0`.
- `Input.ExecuteAction {"action":"screenshot"}` is itself an action: it wakes/closes the
  screensaver via `onAction` (action id 85). `back` = 92.
- `screensaver.mode` changes via `Settings.SetSettingValue`; restore it after testing
  (original value: `screensaver.shadertoy`). Stop any playback before activating the
  screensaver — with `screensaver.usedimonpause=true`, Kodi substitutes `dim` while video plays.
- A Python screensaver window needs its skin XML under
  `resources/skins/default/{720p,1080i}/`; the label is hidden during playback via
  `<visible>!Player.HasVideo</visible>`.

## Unverified / open

- Kodi-UI wizard flows (Create account / Sign in dialogs) were fixed against the live API
  shapes but not clicked through on a TV: `send_code` and `signup` answer
  `{"success":true,"message":...}` with NO `data` object (`_request_json(require_data=False)`);
  the account on the Pi was signed in by writing the sealed session directly.
- No crossfade between playlist items (Kodi player cut); keyframe chaining gives seamless
  jumps when dream keyframes match.
- Screensaver wake during the short loading phase (before playback) closes the window via the
  Monitor callback (not exercised on the Pi; playback-phase wake was).
- Adding the repo via a file source URL vs the repository add-on: the repository add-on path
  is the tested-by-design one; the Pages URL layout is asserted by `scripts/package.py`.

## Live account notes (2026-12-27)

- Signup: `POST /api/v2/auth/signup {"email","firstname","lastname"}` (no password; emails a
  6-digit code). Verify: `POST /api/v2/auth/magic {"email","code"}` -> `sealedSession`, then
  `POST /api/v2/auth/refresh`. Password login is disabled ("Email-password authentication is
  not allowed").
- Media host `edream-worker-alpha.infinidream.ai` sits behind Cloudflare which returns **403 to
  Python-urllib's default User-Agent**. Fixed in v1.0.1: every request sends
  `User-Agent: infinidream-screensaver/1.0.0`.
- Live check on the Pi: playlist "Generation 248: Wanderlust" (2282 entries, artist Electric
  Sheep), quota ~10 GiB, 8 dreams (~185 MB) downloaded (`failed=0`), playing on the DRM plane,
  `screensaver.mode=screensaver.infinidream`. Session file is the rotated sealed session the
  host produced with the same code.
- `sync done: downloaded=8 failed=0 message=max dreams cached`.
- v1.1.0 adds `api.signup()` (wizard "Create account") and the Kodi repository / gh-pages
  publishing. Pi was still running the 1.0.1 files copied by hand when this was written.

## Background sync (v1.5.0)

- `service.py` (addon root) is the `xbmc.service` entry point → `resources.lib.kodi_service.run()`:
  waits 20 s after Kodi starts, then every `sync_minutes` (setting, default 10) calls
  `kodi_paths.sync_with_settings` unless a player is active or `sync_on_start` is off.
- `sync()` in `resources/lib/sync.py` holds `sync.lock` (O_EXCL, 900 s stale) so the service,
  the wizard and the screensaver never sync at once; a second caller gets
  `SyncResult(message="sync already running")`.
- The service extension is read from `addon.xml` at Kodi startup: a new/changed service needs a
  Kodi restart to load (updating the screensaver alone does not).
- Kodi add-on settings file stays version="2" flat (see Hindsight trap). Adding `sync_minutes`
  to an existing settings.xml is optional — the default 10 applies.

## Publishing checklist

1. `python3 -m unittest discover -s tests -t .` green.
2. Bump `addon.xml` version (+ `repository.infinidream/addon.xml` if the repo addon changed).
3. Commit, `git push origin main`, `git tag -a vX.Y.Z -m ...`, `git push origin vX.Y.Z`.
4. Check the tag run: `gh run watch <id> --exit-status` and
   `gh release view vX.Y.Z --json assets` (both zips attached).
5. GitHub Pages serves `gh-pages`; first-time setup was
   `gh api -X POST repos/bpawnzZ/kodi-screensaver-infinidream/pages -f 'source[branch]=gh-pages' -f 'source[path]=/'`.
   Verify `curl -s https://bpawnzZ.github.io/kodi-screensaver-infinidream/addons.xml`. 
