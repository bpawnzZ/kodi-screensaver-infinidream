# How to install and use Infinidream Screensaver

A step-by-step walkthrough for Kodi 21 (Omega), including LibreELEC on a Raspberry Pi.
Short version and settings table: [README.md](README.md).

## 1. Install

### A. Add the Infinidream repository (recommended — gets updates)

1. Download **`repository.infinidream-1.0.0.zip`** from
   <https://github.com/bpawnzZ/kodi-screensaver-infinidream/releases/latest>.
2. Copy it somewhere Kodi can browse:
   - **LibreELEC / Pi:** `scp repository.infinidream-1.0.0.zip root@libreelec:/storage/`
   - **Other Kodi:** any local folder or shared drive you can reach from Kodi's file browser.
3. In Kodi: **Settings → Add-ons → Install from zip file** → browse to the zip → **OK**.
   A notification says the repository was installed.
4. In Kodi: **Settings → Add-ons → Install from repository → Infinidream Repository →
   Screensavers → Infinidream Screensaver → Install**.

Kodi will offer updates for the add-on under **Settings → Add-ons → My add-ons** whenever a
new release is published.

The repository index lives at
<https://bpawnzZ.github.io/kodi-screensaver-infinidream/> (GitHub Pages). If you prefer to add
it as a plain file source: **Settings → File manager → Add source** → enter that URL → then
browse it from **Install from zip file** to grab either zip directly.

### B. Install the add-on zip directly (no repository)

1. Download **`screensaver.infinidream-1.1.0.zip`** from Releases.
2. Copy it to the box, then **Settings → Add-ons → Install from zip file** → pick the zip.
3. If it isn't enabled: **Settings → Add-ons → My add-ons → Screensaver → Infinidream
   Screensaver** → **Enable**.

To update later with this option, repeat with the newer zip (it replaces the old one).

### Manual copy (no zip install)

Unzip so that `/storage/.kodi/addons/screensaver.infinidream/addon.xml` exists, then restart
Kodi. The same works for `repository.infinidream`.

## 2. Create an account and sign in

infinidream accounts sign in with an **email code** — there is no password.

### First time: create the account

Either in Kodi or on the web:

- **In Kodi:** **Programs → Infinidream Screensaver → Create account**.
- **On the web:** open <https://alpha.infinidream.ai> → **Create account** → fill in email,
  first name, last name → **Next**.

In either case the service emails a **6-digit code** to the address you entered. If it hasn't
arrived after a minute, check the spam folder.

### Sign in (in Kodi)

1. Open **Programs → Infinidream Screensaver**
   (on some skins: **Add-ons → Program add-ons → Infinidream Screensaver**).
2. Choose **Sign in**.
3. Type the account's email address → **OK**. The code is sent right away.
4. Type the 6-digit code from the email → **OK**.
5. "Signed in. Syncing dreams..." appears, then "Sync complete: N downloaded, 0 failed".
   The first sync downloads up to **Maximum cached dreams** dreams (default 8, roughly
   200 MB) and can take a minute.

That's it — the session is stored in the add-on's private profile directory and refreshed
automatically, so you won't need to sign in again. If the code is rejected, run **Sign in**
again to request a fresh one (codes expire).

The same menu has:

- **Create account** — sign up without leaving Kodi (email, first name, last name, then code).
- **Sync now** — fetch the playlist and new dreams immediately.
- **Sign out** — revoke the session on the server (best effort) and delete the local session.

### Background sync

Once signed in, the add-on's background service starts with Kodi and re-syncs every
**Background sync interval (minutes)** while nothing is playing, so dreams are already cached
before the screensaver runs. Turn **Sync automatically** off to stop all automatic syncing;
**Programs → Infinidream Screensaver → Sync now** still syncs on demand. Log lines in
`kodi.log`: `background sync: downloaded=… failed=… message=…`.

## 3. Make it the screensaver

**Settings → Interface → Screensaver → Screensaver mode → Infinidream Screensaver**.

Set the idle wait time on the same screen. Either press **Preview** there or just leave Kodi
idle. Dreams play full-screen in a loop, ordered so keyframe-continuous dreams follow each
other; press any remote key to stop and return to Kodi.

Tuning lives under **Settings → Add-ons → My add-ons → Screensaver → Infinidream Screensaver →
Configure**:

| Setting | Default | Notes |
|---|---|---|
| Email address | empty | Pre-filled in the sign-in dialog |
| Dreams | SFW (Electric Sheep) | **SFW** = Electric Sheep generation, **NSFW** = the NSFW playlist |
| Sync automatically (background service and screensaver start) | on | A background service syncs while Kodi runs and the screensaver syncs before playing |
| Background sync interval (minutes) | 10 | How often the background service checks for new dreams |
| Maximum cached dreams | 8 | Dreams kept on disk |
| Cache size limit (MB) | 2000 | Disk budget; oldest non-playlist dreams are pruned |
| Shuffle dream order | off | Off keeps the keyframe chain |

## 3b. SFW / NSFW toggle

1. One-time: on <https://alpha.infinidream.ai> → **Profile** → turn **NSFW** on (account flag).
2. In the add-on settings → **Dreams** → pick **SFW (Electric Sheep)** or **NSFW**.
3. Start the screensaver (or **Programs → Infinidream Screensaver → Sync now**). A switch
   re-syncs automatically on the next screensaver start.

In **NSFW** mode the Electric Sheep dreams are ignored — not played and not counted against
**Maximum cached dreams** — so the toggle switches cleanly between the two playlists. The
other mode's files stay on disk unused until the cache-size budget prunes them, so toggling
back does not re-download them. If the account NSFW flag is off, NSFW mode plays nothing and
the sync notification says the account flag is off.

## 4. Troubleshooting

- **"No dreams available"** — not signed in, or nothing cached yet. Run **Programs →
  Infinidream Screensaver → Sign in** (or **Sync now**). The label disappears after a few
  seconds and Kodi returns; that is expected.
- **Sign-in failed** — wrong/expired code: request a new one with **Sign in**. No account yet:
  use **Create account** first.
- **Sync failed** — read the notification and `kodi.log` (`/storage/.kodi/temp/kodi.log` on
  LibreELEC) for `[screensaver.infinidream]` lines. Offline or rejected session: cached dreams
  still play. A rejected session means signing in again.
- **Playback starts then stops / black screen** — the box must decode the dream codec. H.264
  plays in software on a Pi; HEVC uses hardware decode. Check the log for `VideoPlayer::OpenFile`
  and errors around it.
- **Cache is full** — raise **Cache size limit (MB)** or lower **Maximum cached dreams**.
- **NSFW dreams missing** — **Allow NSFW dreams** must be on *and* the account must allow
  NSFW content.
- **Wrong order** — turn off **Shuffle dream order**.
- **Sign out / revoke** — the session file is
  `userdata/addon_data/screensaver.infinidream/session.json`; use **Sign out** or delete it.
