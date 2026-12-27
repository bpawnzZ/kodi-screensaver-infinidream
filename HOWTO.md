# How to install and use Infinidream Screensaver

## 1. Install the zip

Get `screensaver.infinidream-<version>.zip` from the project's GitHub Releases page.

- **Kodi GUI:** Settings > Add-ons > Install from zip file > browse to the zip.
- **LibreELEC:** copy the zip to `/storage/` (e.g. `scp screensaver.infinidream-1.0.0.zip
  root@libreelec:/storage/`), then in Kodi: Settings > Add-ons > Install from zip file >
  Home folder > pick the zip.
- **Manual copy:** unzip so you have `/storage/.kodi/addons/screensaver.infinidream/addon.xml`,
  then restart Kodi.

You should see a notification that the add-on is enabled. If not, go to
Settings > Add-ons > My add-ons > Screensaver > Infinidream Screensaver and enable it.

## 2. Sign in and fetch dreams

1. Go to **Programs > Infinidream Screensaver** (Add-ons > Program add-ons on some skins).
2. Choose **Sign in**, type your email address and confirm.
3. Check your email for the verification code, then type it in the second dialog.
4. The add-on stores the session, syncs the playlist and downloads up to "Maximum cached
   dreams" dreams (bounded by "Cache size limit").

To refresh later, run the program again and choose **Sync now**. To sign out, choose
**Sign out**.

Tip: configure your settings first (Settings > Add-ons > My add-ons > Screensaver >
Infinidream Screensaver > Configure) if you want NSFW allowed, more cached dreams, a larger
cache or shuffled playback.

## 3. Set it as the screensaver

Kodi: **Settings > Interface > Screensaver > Screensaver mode > Infinidream Screensaver**.
Set the idle wait time there too.

Start it manually from that settings screen (**Preview**) or just let Kodi idle. Cached
dreams play full-screen in a loop, ordered so keyframe-continuous dreams follow each other.
Press any key on the remote to stop and return to Kodi.

## 4. Troubleshooting

- **"No dreams available"** — you are not signed in, or nothing is cached yet. Run
  Programs > Infinidream Screensaver > Sign in (or Sync now). The label disappears after a
  few seconds and Kodi returns; that is expected.
- **Playback starts then stops / black screen** — the Raspberry Pi must support the dream
  codec. H.264 plays in software, HEVC uses hardware decode. Check `kodi.log`
  (`/storage/.kodi/temp/kodi.log` on LibreELEC) for lines starting with
  `[screensaver.infinidream]`.
- **Sync failed / sign-in failed** — check the notification text and the log. A rejected
  session means signing in again. A network error is temporary; cached dreams still play
  offline.
- **Cache is full** — raise "Cache size limit (MB)" or lower "Maximum cached dreams"; older
  non-playlist dreams are pruned automatically when over budget.
- **NSFW dreams missing** — the setting "Allow NSFW dreams" must be on *and* the account must
  allow NSFW content; otherwise they are filtered out.
- **Wrong order** — turn off "Shuffle dream order"; playlist order follows keyframe chains.
- **Session storage** — the session cookie lives only in the add-on's private profile
  directory (`userdata/addon_data/screensaver.infinidream/session.json`); sign out or delete
  that file to revoke locally.
