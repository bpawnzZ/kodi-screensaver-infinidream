# Infinidream Screensaver for Kodi

[![Build](https://github.com/bpawnzZ/kodi-screensaver-infinidream/actions/workflows/build.yml/badge.svg)](https://github.com/bpawnzZ/kodi-screensaver-infinidream/actions/workflows/build.yml)
[![License: GPL-2.0-or-later](https://img.shields.io/badge/license-GPL--2.0--or--later-blue.svg)](LICENSE)

Play your [infinidream.ai](https://infinidream.ai) dreams full-screen as a Kodi screensaver —
the Kodi answer to the [e-dream-ai/client](https://github.com/e-dream-ai/client) desktop
screensaver (the successor to Electric Sheep) for Kodi 21 (Omega) on LibreELEC, Raspberry Pi,
and anything else Kodi runs on.

- Uses Kodi's own player — no GPU/Vulkan stack, no compiling, works on a Raspberry Pi 5.
- Syncs your account's dream playlist to a local cache, so playback works offline.
- Orders dreams by their keyframe chain so continuous dreams run back-to-back.
- Any remote key stops playback and returns to Kodi.
- Pure Python, stdlib only — installs from a zip.

<p align="center">
  <img src="site/img/dream-1.jpg" width="49%" alt="Infinidream dream: amber glass sphere">
  <img src="site/img/dream-2.jpg" width="49%" alt="Infinidream dream: violet neon orb">
  <img src="site/img/dream-3.jpg" width="49%" alt="Infinidream dream: eclipse over teal haze">
  <img src="site/img/dream-4.jpg" width="49%" alt="Infinidream dream: radial glass pinwheel">
</p>

<p align="center"><sub>Frames from a synced playlist (“Generation 248: Wanderlust”, Electric Sheep)</sub></p>

> **Full walkthrough:** [HOWTO.md](HOWTO.md) — install, sign in, settings, troubleshooting.

## Installation

### Option A — add the Infinidream repository (recommended, auto-updates)

1. Download **[`repository.infinidream-1.0.0.zip`](https://github.com/bpawnzZ/kodi-screensaver-infinidream/releases/latest)**
   from the Releases page and copy it somewhere Kodi can see (on LibreELEC: `/storage/`).
2. In Kodi: **Settings → Add-ons → Install from zip file** → pick `repository.infinidream-1.0.0.zip`.
3. In Kodi: **Settings → Add-ons → Install from repository → Infinidream Repository →
   Screensavers → Infinidream Screensaver → Install**.

You now get updates under **My add-ons** automatically. The repository itself is served from
[GitHub Pages](https://bpawnzZ.github.io/kodi-screensaver-infinidream/) — the same URL can be
added as a Kodi file source if you prefer browsing the zips directly
(**Settings → File manager → Add source** → `https://bpawnzZ.github.io/kodi-screensaver-infinidream/`).

### Option B — install the add-on zip directly

1. Download **[`screensaver.infinidream-1.1.0.zip`](https://github.com/bpawnzZ/kodi-screensaver-infinidream/releases/latest)**
   from Releases.
2. In Kodi: **Settings → Add-ons → Install from zip file** → pick the zip.
3. Enable it if asked: **Settings → Add-ons → My add-ons → Screensaver → Infinidream Screensaver**.

Updates with Option B are manual: download the new zip and install it over the old one.

## Signing in

You need an infinidream account. Accounts use **email codes** — there is no password to type.

**Create an account (first time only)** — either:

- in Kodi: **Programs → Infinidream Screensaver → Create account**, enter your email, first
  name and last name; or
- on the web: <https://alpha.infinidream.ai> → **Create account** with the same details.

A 6-digit verification code is emailed to you. Check your spam folder if it doesn't arrive.

**Sign in:**

1. In Kodi: **Programs → Infinidream Screensaver → Sign in**.
2. Type the email address of your infinidream account → **OK**. The code is sent immediately.
3. Type the 6-digit code from the email → **OK**.
4. The add-on stores your session, syncs the playlist and downloads the first dreams
   ("Sync complete: N downloaded, 0 failed"). This can take a minute on the first run.

Your session is kept in the add-on's private profile directory and refreshed automatically,
so you only sign in once. **Sign out** in the same menu revokes the session; **Sync now**
fetches new dreams without waiting for the next screensaver run.

### SFW / NSFW toggle

The add-on setting **Dreams** switches content:

- **SFW (Electric Sheep)** — the account default playlist (“Generation 248: Wanderlust”,
  Electric Sheep). NSFW dreams are filtered out and never cached.
- **NSFW** — the public NSFW playlist (`e2c1a582-d846-4ac5-845e-309b3a651d56`, 80 dreams).
  Electric Sheep dreams from the other mode are **not played** and do not count against
  **Maximum cached dreams**; their files just stay in the cache folder unused until the
  cache-size budget prunes them, so toggling back costs no re-download.

NSFW also requires the **NSFW flag on your infinidream account** (<https://alpha.infinidream.ai>
→ **Profile → NSFW**). If the account flag is off, the NSFW mode plays nothing and the sync
notification says so.

Switching the toggle triggers a sync automatically on the next screensaver start (even with
*Sync dreams when the screensaver starts* off), so the new playlist is fetched and the old
mode's dreams are left out.

## Set it as your screensaver

**Settings → Interface → Screensaver → Screensaver mode → Infinidream Screensaver**. Set the
idle wait time there too. When Kodi is idle the dreams play full-screen; press any remote key
to stop and return to Kodi.

## Settings

**Settings → Add-ons → My add-ons → Screensaver → Infinidream Screensaver → Configure**

| Setting | Default | Meaning |
|---|---|---|
| Email address | empty | Remembered email used by the sign-in dialogs |
| Dreams | SFW (Electric Sheep) | **SFW** plays the Electric Sheep generation; **NSFW** plays the NSFW playlist (needs the account NSFW flag) |
| Sync automatically (background service and screensaver start) | on | Background service keeps dreams refreshed while Kodi runs, and the screensaver syncs before playing |
| Background sync interval (minutes) | 10 | How often the background service checks for new dreams |
| Maximum cached dreams | 8 | Cap on dreams kept in the local cache |
| Cache size limit (MB) | 2000 | Disk budget for cached dream videos |
| Shuffle dream order | off | Randomise playback instead of keyframe-chain order |

## Troubleshooting

- **"No dreams available"** — you aren't signed in, or nothing is cached yet. Run
  **Programs → Infinidream Screensaver → Sign in** (or **Sync now**). The message disappears
  after a few seconds and Kodi returns; that's expected.
- **"Sign-in failed"** — the code is wrong or expired. Run **Sign in** again for a fresh code.
  If the account doesn't exist yet, use **Create account** first.
- **Sync failed** — check the notification and `kodi.log`
  (`/storage/.kodi/temp/kodi.log` on LibreELEC, look for `[screensaver.infinidream]`). A
  rejected session means signing in again; cached dreams keep playing offline.
- **Playback starts and stops / black screen** — the box needs to decode the dream codec.
  H.264 plays in software, HEVC uses hardware decode on a Pi. Check the log for
  `VideoPlayer::OpenFile` and any errors.
- **Cache is full** — raise **Cache size limit (MB)** or lower **Maximum cached dreams**;
  dreams outside the current playlist are pruned first.
- **NSFW dreams missing** — **Allow NSFW dreams** must be on *and* your account must allow
  NSFW content.

The session file lives only in the add-on's private profile directory
(`userdata/addon_data/screensaver.infinidream/session.json`); **Sign out** or delete that file
to revoke locally.

## How it works

The add-on speaks the same backend protocol as [e-dream-ai/client](https://github.com/e-dream-ai/client)
(read from its source; see `resources/lib/api.py`): email magic-code sign-in with a rotating
`wos-session` cookie, `hello` / playlist / dream metadata / download-link endpoints, the
`Edream-Client-Mode: screensaver` header, server download quota and account NSFW rules. Media
is md5-verified and cached under the add-on profile directory. A Kodi service
(`service.py`, `xbmc.service`) runs for as long as Kodi is up and syncs every
**Background sync interval** minutes whenever nothing is playing — so new dreams are already
cached when the screensaver starts. One sync runs at a time across the service, the wizard
and the screensaver (a stale lock is ignored after 15 minutes). Kodi's player decodes the mp4
dreams and plays them from a video playlist ordered by the playlist's `start_keyframe` /
`end_keyframe` chain, with repeat-all so the cycle loops.

Not implemented (the desktop client has these): cross-fades between dreams (Kodi cuts between
playlist items), likes/dislikes submission, HUD/F-keys, remote-control websocket, wallpaper
mode, and the Vulkan renderer.

## Development

Core modules (`resources/lib/api.py`, `cache.py`, `ordering.py`, `sync.py`) are stdlib-only and
unit-tested against a mock backend; Kodi glue lives in `resources/lib/kodi_*.py`.

```bash
python3 -m unittest discover -s tests -t . -v   # unit tests
python3 scripts/package.py                      # builds dist/ zips + dist/repo/ Kodi repo
```

Pushing to `main` runs the tests, builds the add-on and repository zips and publishes the Kodi
repository to GitHub Pages; pushing a `v*` tag also creates a GitHub Release with both zips
attached. Releases are automated: bump `version` in `addon.xml`, tag `vX.Y.Z`, push the tag.

See [AGENT.md](AGENT.md) for the maintenance runbook and Kodi-specific traps.

## Credits & license

Built as a compatible Kodi port of the [infinidream client](https://github.com/e-dream-ai/client)
by e-dream.ai. Not affiliated with e-dream.ai. GPL-2.0-or-later — see [LICENSE](LICENSE).
