# Changelog

## 2.5.0 LTS - 2026-12-17

First long-term support release. The version jumps from 0.5.1 to 2.5.0.

### Added
- In-app updates: FIDM checks GitHub for a newer release when it starts and
  shows an "Update to x.y.z" button. Help → Check for Updates shows the
  installed and latest version with the release notes; Update Now downloads
  the setup (GitHub over HTTPS only, redirects included), verifies it against
  the release's SHA256SUMS.txt (and GitHub's own digest), installs it
  silently and starts FIDM again. If GitHub's API limit is reached, the
  release page is read instead. The startup check can be turned off in
  Options → Advanced → Updates.
- The installer accepts /RELAUNCH=1 to start FIDM after a silent update.
- Version shown as "2.5.0 LTS" in the window header and About.

- Complete uninstall: the uninstaller (Settings → Apps, the Start menu, or
  "Uninstall FIDM" now also in the install folder) first lists what it
  removes, then deletes the program, shortcuts, FIDM's data folder
  (settings, download list and history, schedules, logs, yt-dlp updates),
  the browser connection, the startup entry and update downloads. Downloaded
  files are never deleted. Uninstall-FIDM.bat does the same.

### Changed
- About no longer shows the data folder path (it is still in Options →
  Advanced and File → Open Data Folder).

## 0.5.1 - 2026-12-17

### Fixed
- YouTube: when you were signed in to YouTube in the browser, the quality list
  failed with "FIDM has not found this video's stream". The extension sent the
  browser's YouTube cookies, yt-dlp then used a signed-in session for which
  YouTube returned no formats. YouTube is now read without the browser session
  (your YouTube cookies no longer leave the browser).
- A YouTube error now shows its real reason and points to "Update yt-dlp"
  instead of asking you to refresh the page.
- Quality sizes: some sites write wildly wrong BANDWIDTH values in their
  playlists, which showed sizes such as "~471 GB" for a film. FIDM now asks
  the server for the size of a few real segments of each quality and shows
  the measured size; a figure that cannot be measured and is not believable
  is left out instead of shown wrong.
- Downloads from embedded players were all called "video": the name now comes
  from the tab's title, shortened ("Film (2010) Full HD izle | Site" becomes
  "Film (2010)").

### Added
- "Save as" panel in the video menu: after picking a quality you see the file
  name, can edit it, and start with Download (Enter) or Cancel (Esc).

## 0.5.0 — Phase 5

### Added
- **YouTube downloads** with [yt-dlp](https://github.com/yt-dlp/yt-dlp): the
  video button and the Add dialog list the qualities YouTube really offers
  (4K, 1440p, 1080p … audio only) with sizes. The exact height is used,
  H.264 preferred, then VP9 and AV1; FFmpeg joins picture and sound into MP4.
  Pause and resume work.
- **Update yt-dlp** in Options → Advanced: downloads the newest official
  wheel from PyPI, checks its SHA-256 and uses it after a restart, so YouTube
  keeps working without a new FIDM release.
- **Microsoft Edge and Firefox** support (Firefox as a temporary add-on);
  `packaging/sync_extensions.py` keeps both extensions identical.
- **Scheduler**: start and stop a queue at set times on chosen weekdays.
- **Speed limit**: one total limit for all downloads, applied immediately.
- **Dark setup wizard** with FIDM's neon artwork, Edge/Firefox extension
  folders, Start-menu uninstall entry.
- **Batch installer** `Install-FIDM.bat`: installs from `FIDM-Portable.zip`
  or downloads it from the latest GitHub release and checks its SHA-256;
  `/user` installs without administrator rights; `Uninstall-FIDM.bat`.
- `packaging\build_release.bat` builds all release files in one go, always
  from a fresh build, and keeps its window open with the result.
- **Copy Firefox folder path** on the Browser page.

### Fixed
- The installer build printed nothing and closed its window; it also could
  package an old `dist` folder.
- The installer's publisher name lost its Turkish letters (script saved as
  UTF-8 with BOM now).
- A FIDM started with its own data folder (`FIDM_DATA_DIR`, tests, portable
  copies) no longer takes over the normal FIDM's browser registration.
- Pausing a YouTube download now waits for yt-dlp to stop before a resume.

## 0.4.1 — first public release (v0.4)

### Added
- **HLS and MPEG-DASH stream downloads.** The quality list shows exactly
  what the source offers (for example 2160p (4K), 1080p, 816p, 720p, audio
  only) with approximate sizes. Segments download in parallel and resume
  after a pause; FFmpeg joins picture and sound into one MP4.
- The browser extension detects stream playlists and offers the stream's
  qualities on the video button. DRM-protected videos, live streams and
  YouTube are refused with a clear message.
- Quality selector in the Add dialog for `.m3u8` / `.mpd` addresses.
- Resolution and codec columns filled for stream downloads.
- FFmpeg location in Options (found automatically when installed).
- Notification-area icon: closing the window keeps FIDM running; optional
  start with Windows.
- Windows installer (Inno Setup): Program Files or per-user install,
  Start-menu and desktop shortcuts, browser registration, uninstaller.
- **Copy extension folder path** button on the Browser page.
- The extension popup warns when the extension and FIDM versions differ.
- English and Turkish interface for the app and the extension.
- Dark neon-green theme and new icon.

### Changed
- Highlighted rows and selected text use a deep green with white text for
  readability.

## 0.3.0
- Chrome/Brave extension with native messaging, video button, context menu
  and download takeover. `FIDM.bat` launcher and `FIDM.exe` build.

## 0.2.0
- Multi-connection HTTP/HTTPS download engine with pause, resume, retries
  and integrity checks. New interface.

## 0.1.0
- Foundation: core architecture, queues, SQLite storage, configuration.
