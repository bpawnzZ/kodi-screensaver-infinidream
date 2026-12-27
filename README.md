# Infinidream Screensaver for Kodi

A Kodi screensaver add-on (`screensaver.infinidream`) that plays your
[infinidream.ai](https://infinidream.ai) dream playlist full-screen on Kodi 21 (Omega),
using Kodi's own player. Dreams are downloaded to a local cache, so playback works
offline once synced.

## Relation to e-dream-ai/client

This add-on talks to the same backend as the upstream
[e-dream-ai/client](https://github.com/e-dream-ai/client) desktop client (the successor to
Electric Sheep), using its protocol: email magic-code sign-in, `wos-session` session cookie
with rotation, `hello` / playlist / dream metadata / download-link endpoints, the
`Edream-Client-Mode: screensaver` header, download quota and NSFW rules. It does not use the
client's C++/Vulkan renderer — Kodi's player decodes the cached mp4 dreams instead, which
lets it run on a Raspberry Pi / LibreELEC box. Cross-fades between dreams, likes/dislikes
submission, HUD and streaming playback are out of scope.

## Install

1. Download `screensaver.infinidream-<version>.zip` from the GitHub releases page (or the
   workflow artifact).
2. In Kodi: **Settings > Add-ons > Install from zip file** and pick the zip.
   (On LibreELEC you can also copy it to `/storage/` and install from there.)

## Set as screensaver

**Settings > Interface > Screensaver > Screensaver mode** → choose **Infinidream Screensaver**.
Wait time / other screensaver settings can stay as you like. While it runs, any remote key
stops playback and exits the screensaver.

## Sign in and sync

The add-on's program entry is **Programs > Infinidream Screensaver** (or Add-ons > Program
add-ons > Infinidream Screensaver). It offers:

- **Sign in** — enter your email, receive a magic code by email, enter the code. The session
  is stored only in the add-on's private profile directory, then dreams sync automatically.
- **Sync now** — fetch the playlist and download new dreams, respecting quota/budget.
- **Sign out** — revoke the session on the server (best effort) and clear the local session.

The first screensaver run with no cached dreams shows a "No dreams available" label for a
few seconds and closes cleanly.

## Settings

**Settings > Add-ons > My add-ons > Screensaver > Infinidream Screensaver > Configure**:

| Setting | Default | Meaning |
|---|---|---|
| Email address | empty | Remembered email used by the wizard |
| Allow NSFW dreams | off | Also play dreams flagged NSFW (only if the account allows it) |
| Sync dreams when the screensaver starts | on | Fetch new dreams before playing when signed in |
| Maximum cached dreams | 8 | Cap on dreams kept in the local cache |
| Cache size limit (MB) | 2000 | Disk budget for cached dream videos |
| Shuffle dream order | off | Randomise playback instead of keyframe-chain order |

Playback order follows the playlist's `start_keyframe`/`end_keyframe` chains so continuous
dreams run back-to-back; shuffle breaks that chaining on purpose.

See [HOWTO.md](HOWTO.md) for install and troubleshooting steps.

## Development

Core modules (`resources/lib/api.py`, `cache.py`, `ordering.py`, `sync.py`) are stdlib-only;
Kodi glue is in `resources/lib/kodi_paths.py`, `kodi_screensaver.py` and `kodi_wizard.py`.
CI runs `python3 -m unittest discover -s tests -v` and builds the add-on zip on every push;
tags `v*` publish a GitHub release with the zip attached.

## License

GPL-2.0-or-later. See [LICENSE](LICENSE).
