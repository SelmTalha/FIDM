<p align="center">
  <img src="assets/fidm.svg" width="104" alt="FIDM logo">
</p>

<h1 align="center">FIDM — Free Internet Download Manager</h1>

<p align="center">
  A free, open-source download manager for Windows: multi-connection downloads,<br>
  a browser extension for Chrome, Brave, Edge and Firefox, YouTube and HLS/DASH video<br>
  in the qualities the source really offers, a scheduler and a speed limit.
</p>

<p align="center">
  <a href="https://github.com/SelmTalha/FIDM/releases/latest"><img alt="Latest release" src="https://img.shields.io/github/v/release/SelmTalha/FIDM?color=2ee66f&label=release"></a>
  <img alt="LTS" src="https://img.shields.io/badge/2.5-LTS-0f9f4f">
  <img alt="Platform" src="https://img.shields.io/badge/Windows-10%20%7C%2011-0f9f4f">
  <img alt="Python" src="https://img.shields.io/badge/python-3.11%2B-3776ab">
  <a href="LICENSE"><img alt="License" src="https://img.shields.io/badge/license-MIT-9dff3c"></a>
</p>

<p align="center">
  <a href="#-install"><b>Install</b></a> ·
  <a href="#-browser-extension"><b>Browser extension</b></a> ·
  <a href="#-using-fidm"><b>Using FIDM</b></a> ·
  <a href="#-build-from-source"><b>Build</b></a> ·
  <a href="#-türkçe"><b>Türkçe</b></a> ·
  <a href="https://selmtalha.github.io/fidm/"><b>Website</b></a>
</p>

<p align="center">
  <img src="docs/screenshots/downloads.png" width="880" alt="FIDM download list with a YouTube video and two files downloading">
</p>

## ✨ Features

| | |
| --- | --- |
| ⚡ **Fast downloads** | Up to 32 connections per file, pause and resume, automatic retries, integrity checks. |
| 🧩 **Browser extension** | A **Download with FIDM** button on videos, a right-click menu and optional takeover of browser downloads — Chrome, Brave, Edge and Firefox. |
| ▶️ **YouTube** | The real list of qualities (4K, 1440p, 1080p … audio only) read with [yt-dlp](https://github.com/yt-dlp/yt-dlp); picture and sound joined into one MP4. Update yt-dlp from Options with one click. |
| 🎞️ **HLS and DASH streams** | Exactly the qualities the stream offers (for example 2160p, 1080p, 816p, 720p), with approximate sizes. |
| 🗓️ **Scheduler** | Start and stop a queue at set times on chosen weekdays. |
| 🚦 **Speed limit** | One total limit for all downloads, changeable while they run. |
| 🗂️ **Organised** | Queues, priorities, categories (Video, Music, Programs …), dashboard with history, disk space card. |
| 🌙 **Runs in the background** | Closing the window keeps FIDM in the notification area; optional start with Windows. |
| 🌍 **English and Turkish** | App and extension; English by default. |
| 🔒 **Private** | No account, no telemetry, no open network port. Nothing leaves your computer except the downloads themselves. |

<p align="center">
  <img src="docs/screenshots/extension-menu.png" width="640" alt="The Download with FIDM button on a video, listing 2160p to 144p and audio only with sizes">
</p>

## 📦 Install

Three ways — pick one. All of them are on the
[**Releases**](https://github.com/SelmTalha/FIDM/releases/latest) page.

| Method | File | Best for |
| --- | --- | --- |
| **1. Setup wizard** | `FIDM-Setup-<version>.exe` | most people |
| **2. Batch installer** | `Install-FIDM.bat` or `FIDM-Portable.zip` | a quick, scriptable install; no wizard |
| **3. From source** | this repository | developers, other Python setups |

> FIDM needs 64-bit Windows 10 or 11. For YouTube in 1080p and above and for most
> streams, install **FFmpeg** too: `winget install Gyan.FFmpeg` (FIDM finds it
> automatically; see Options → Advanced).

### 1. Setup wizard (recommended)

1. Download **`FIDM-Setup-<version>.exe`** from [Releases](https://github.com/SelmTalha/FIDM/releases/latest) and run it.
2. Choose **Install for all users** (Program Files, asks for administrator rights)
   or **Install for me only** (no administrator rights).
3. Accept the MIT license, keep or change the folder, and pick the extras:
   desktop shortcut, connecting FIDM to your browsers, starting with Windows.
4. Click **Install**, then **Finish** — FIDM opens.

<p align="center">
  <img src="docs/screenshots/setup-welcome.png" width="420" alt="Dark FIDM setup wizard, welcome page">
  &nbsp;
  <img src="docs/screenshots/setup-tasks.png" width="420" alt="Setup wizard: desktop shortcut, browser connection and start with Windows">
</p>

**Uninstall** from **Settings → Apps → FIDM**, Start menu → FIDM → *Uninstall FIDM*,
or *Uninstall FIDM* in the install folder. It first tells you what goes, then
removes FIDM completely: program files, shortcuts, settings, the download
list and history, schedules, logs, the browser connection, the startup entry
and update files. **Your downloaded files are never deleted.**

### 2. Batch installer (`.bat`)

**Option A — just the `.bat` file:** download **`Install-FIDM.bat`** from
[Releases](https://github.com/SelmTalha/FIDM/releases/latest) and double-click it. It downloads
`FIDM-Portable.zip` from the latest release, checks it against the release's
`SHA256SUMS.txt`, installs it and creates the shortcuts.

**Option B — the zip:** download **`FIDM-Portable.zip`**, extract it, and
double-click **`Install-FIDM.bat`** inside. Nothing is downloaded.

```powershell
Install-FIDM.bat            # Program Files (Windows asks for administrator rights)
Install-FIDM.bat /user      # %LOCALAPPDATA%\Programs\FIDM, no administrator rights
Install-FIDM.bat /nostart   # do not open FIDM at the end
```

What it does: copies FIDM, creates a desktop and Start menu shortcut, adds
FIDM to **Settings → Apps**, and connects it to Chrome, Brave, Edge and
Firefox. To remove it, use Settings → Apps or `Uninstall-FIDM.bat` in the
install folder: like the setup's uninstaller, it removes FIDM and all of its
data but keeps your downloaded files.

You can also run FIDM without installing: extract the zip and start
`FIDM\FIDM.exe`.

### 3. From source

Requirements: Windows 10/11 and [Python 3.11+](https://www.python.org/downloads/)
(tick *Add python.exe to PATH*).

```powershell
git clone https://github.com/SelmTalha/FIDM.git
cd FIDM
.\FIDM.bat
```

`FIDM.bat` installs the Python packages the first time (PySide6, httpx,
yt-dlp) and opens FIDM without a console window. Or by hand:

```powershell
python -m pip install -r requirements.txt
python -m desktop.main
```

## 🧩 Browser extension

The extension is not in the browser stores yet, so it is loaded from FIDM's
folder. FIDM's **Browser** page has buttons that copy the paths you need.

<p align="center">
  <img src="docs/screenshots/browser.png" width="880" alt="FIDM Browser page with the setup steps and copy buttons">
</p>

**Chrome, Brave, Edge**

1. In FIDM open **Browser** and click **Install / Repair** (the installers already did this).
2. Click **Copy extension folder path**.
3. Open `chrome://extensions` (`brave://extensions`, `edge://extensions`) and turn on **Developer mode**.
4. Click **Load unpacked**, paste the path into the folder window's address bar, press Enter and click **Select Folder**.
5. Restart the browser once.

**Firefox**

1. Click **Copy Firefox folder path** in FIDM.
2. Open `about:debugging#/runtime/this-firefox` and click **Load Temporary Add-on…**.
3. Paste the path, open the folder and choose **`manifest.json`**.

Firefox removes add-ons loaded this way when it closes (until FIDM is
published on addons.mozilla.org), so repeat these steps after restarting Firefox.

After updating FIDM, press ↻ on FIDM at `chrome://extensions` and refresh
open video pages; the extension's popup warns when the versions differ.

## 🖱️ Using FIDM

- **From the browser:** move the mouse over a video and click **Download with FIDM**,
  then pick a quality. Files you download in the browser open in FIDM's Add dialog;
  right-click a link → **Download with FIDM**.
- **Add a link yourself:** paste it into **Add Url** (or press **Ctrl+N**, or drop it on
  the window). YouTube, `.m3u8` and `.mpd` addresses get a **Quality** list:

<p align="center">
  <img src="docs/screenshots/add-youtube.png" width="560" alt="Add download dialog for a YouTube video with 2160p (4K) selected, about 2.1 GB">
</p>

- **Scheduler:** choose a queue, a start time, an optional stop time and the weekdays.
  FIDM must be running at that time (it can wait in the notification area).

<p align="center">
  <img src="docs/screenshots/scheduler.png" width="880" alt="Scheduler page: Main Queue starts at 02:00 and stops at 07:30 on weekdays">
</p>

- **Options:** download folder, connections, simultaneous downloads, **speed limit**,
  language, background running, FFmpeg location and **Update yt-dlp**.

<p align="center">
  <img src="docs/screenshots/settings.png" width="880" alt="Options page with download folder, connections and speed limit">
</p>

<p align="center">
  <img src="docs/screenshots/dashboard.png" width="880" alt="Dashboard with speed chart, history and totals">
</p>

### Updating FIDM

FIDM looks for a new version on GitHub when it starts. If there is one, an
**Update to x.y.z** button appears at the top of the window. **Help → Check for
Updates** (or **Options → Advanced → Updates**) shows the installed and the
latest version with the release notes. **Update Now** downloads the setup
from this repository's Releases (GitHub addresses only, over HTTPS), checks
it against the release's `SHA256SUMS.txt`, and installs it over your copy;
FIDM closes and starts again. Downloads and settings are kept. The automatic
check can be turned off in **Options → Advanced → Updates**. Copies installed
with the batch installer or the portable zip get a link to the release page
instead.

### If YouTube stops working

YouTube changes often. Open **Options → Advanced → Update yt-dlp**: FIDM downloads
the newest official yt-dlp from PyPI, checks its SHA-256, and uses it after a restart.

### What FIDM does not download

- **DRM-protected video** (Netflix, Disney+, Amazon Prime Video, paid YouTube
  films …). FIDM never decrypts protected media or bypasses access controls.
- **Live streams** (not supported yet).

Download only what you have the right to download, and respect the terms of
the sites you use. You are responsible for how you use FIDM.

## 🛠️ Build from source

| Command | Result |
| --- | --- |
| `python -m pytest` | runs the test suite (no internet needed; stream tests use FFmpeg if installed) |
| `packaging\build_release.bat` | builds **everything** below into `release\` (double-click works; the window stays open) |
| `packaging\build.bat` | only `dist\FIDM\` and `FIDM-Portable.zip`, without the setup wizard |

`build_release.bat` → `packaging\build_release.py`:

1. installs missing packages (PySide6, httpx, yt-dlp, PyInstaller),
2. syncs `browser/firefox` with `browser/chrome`,
3. draws the icons and the dark installer artwork,
4. builds `dist\FIDM` with PyInstaller (always fresh),
5. writes `release\FIDM-Setup-<version>.exe` (needs [Inno Setup 6.6+](https://jrsoftware.org/isinfo.php):
   `winget install JRSoftware.InnoSetup`), `FIDM-Portable.zip`, `Install-FIDM.bat`
   and `SHA256SUMS.txt`.

Data (configuration, database, logs) is stored in `%APPDATA%\FIDM`. Set
`FIDM_DATA_DIR` to use another folder (portable copy or test run).

## ⚙️ How it works

### Downloads

1. **Probe.** FIDM requests byte 0 (`Range: bytes=0-0`). A `206` with
   `Content-Range` gives the exact size and proves range support. A `200`
   means no range support. `ETag`, `Last-Modified`, `Content-Type` and
   `Content-Disposition` are read too.
2. **Name.** If FIDM picked the name from the URL, the server's
   `Content-Disposition` name or MIME type can improve it (`download?id=7` →
   `Report.pdf`, moved to Documents). A name you typed is never changed.
3. **Transfer.** Data goes to `<name>.fidm-part`. The file starts as one
   segment; each extra connection takes the second half of the largest
   unfinished segment (down to 512 KiB), so fast connections help slow ones.
   Every response is checked: status code, and `Content-Range` must start
   exactly where FIDM asked. Requests carry `If-Range`, so a changed file
   cannot be mixed with old data.
4. **Server limits.** If a server answers `429`/`503` to an extra
   connection, FIDM lowers that server's connection budget for the session
   and carries on with fewer connections. More connections are never
   assumed to be faster.
5. **Pause / resume.** Segment progress and validators are saved to
   `<name>.fidm-part.json` every 2 s and on stop. On resume FIDM probes
   again and continues only if size and ETag/Last-Modified still match;
   otherwise it starts from zero.
6. **Errors.** Network errors, timeouts and 5xx are retried 5 times with
   exponential backoff (or the server's `Retry-After`); progress resets the
   counter. 401/403/404/410 fail at once with a readable message.
7. **Finish.** The size on disk must equal the expected size and the bytes
   received. Then the part file is renamed to its final name; if that name
   was taken meanwhile, FIDM uses `name (1).ext` and never overwrites.

Servers without range support, or with unknown size, use one connection;
pausing such a download means it starts over on resume.

### YouTube

FIDM asks [yt-dlp](https://github.com/yt-dlp/yt-dlp) for the video's formats (without
your browser's YouTube cookies: they stay in the browser) and
lists one entry per height that really exists, with the size YouTube reports.
For the chosen height it prefers H.264 (plays everywhere), then VP9, then AV1,
and the AAC sound track; FFmpeg joins them into an MP4. Pause and resume work;
the parts wait in `<name>.fidm-stream\`. yt-dlp can be updated without
reinstalling FIDM (see *If YouTube stops working*).

### Streamed video (HLS and DASH)

1. **Qualities.** FIDM reads the stream's manifest (HLS master playlist or
   DASH MPD) with the page's cookies, user agent and Referer, and offers one
   entry per video height the source lists: nothing is invented or
   upscaled. For a height listed several times, the most widely playable
   version wins (H.264 with AAC sound). An "Audio only" entry appears when
   the sound is a separate track. Each size is **measured**: FIDM asks the
   server for the size of a few real segments of every quality (headers
   only), because some sites write wildly wrong bitrates in their playlists.
   A size that cannot be measured and is not believable is not shown.
   After you pick a quality, a **Save as** panel shows the file name (taken
   from the tab's title, without "Full HD izle | Site" noise); edit it and
   press Download or Enter.
2. **Download.** The chosen video and sound tracks are fetched segment by
   segment, several at once (the "Connections per download" setting), into
   `<name>.fidm-stream\`. Each segment is renamed from `.tmp` when it is
   complete, so pause / resume and retries only fetch what is missing. If
   the source has changed when you resume, the closest quality not above
   your choice is used.
3. **Join.** FFmpeg joins the tracks into one MP4 without re-encoding
   (Matroska `.mkv` if the codecs do not fit in MP4; `.m4a` for audio only).
   HLS AES-128 transport encryption, whose key every player receives, is
   handled by FFmpeg while joining.
4. **Refused:** DRM (Widevine, PlayReady, FairPlay; HLS SAMPLE-AES or a
   non-standard key format; DASH ContentProtection), live streams, and
   YouTube (its terms do not allow downloading).

FFmpeg is found automatically (FIDM's folder, PATH, `C:\ffmpeg\bin`,
Program Files, WinGet) or chosen in Options → Advanced → FFmpeg. Without
it, streams whose picture and sound are one track are still saved (as
`.ts` or `.mp4`); separate picture and sound need FFmpeg.

### Browser connection and privacy

Browser → `fidm-host` (started by the browser only for FIDM's extension IDs,
which it checks again) → a Windows named pipe protected by a random
per-user key → FIDM. No network port is opened. Every request is validated
twice (host and app): http/https only, known fields only, size limits.

The extension sends FIDM only what you click or download: the address, the
page address (as Referer), the browser's user agent and that site's
cookies, so links that need your login work. For streams it notes the
addresses of stream playlists a page loads, and sends them only when you
click the video button. Cookies are kept in memory for that download only
and never written to disk. Nothing is sent anywhere except FIDM on your
computer. The only request FIDM itself makes on its own is the update check:
it asks GitHub for this repository's latest release (no data about you or
your downloads is sent); turn it off in **Options → Advanced → Updates**.

Full privacy policy: [PRIVACY.md](PRIVACY.md).

### Architecture

```
┌──────────────────────────────── desktop (PySide6, GUI thread) ───────────────────┐
│ MainWindow: header (menus, search) · NavPanel + DiskCard · toolbar · pages      │
│        ▲ Qt signals                                                               │
│  ManagerBridge ◄── listener callbacks (from any thread)                           │
└────────┬──────────────────────────────────────────────────────────────────────────┘
         │ plain Python calls
┌────────▼──────────────────────────────── core (no Qt) ────────────────────────────┐
│ DownloadManager — the single entry point for every download operation            │
│   ├─ security (URLs, names, paths) · file_naming · categories                     │
│   ├─ QueueManager (state machine, priorities, per-queue limits)                   │
│   ├─ HistoryStore (events, per-day bytes and seconds)                             │
│   └─ HttpEngine (asyncio loop on its own thread)                                  │
│        ├─ ConnectionManager (shared httpx client, per-server budgets)             │
│        ├─ SegmentedTransfer (probe, byte ranges, dynamic splitting)               │
│        └─ resume_manager (.fidm-part + .fidm-part.json)                           │
│ ConfigManager (config.json) · Database (SQLite, versioned schema)                 │
└───────────────────────────────────────────────────────────────────────────────────┘
  Chrome/Brave/Edge/Firefox extension ──Native Messaging──► fidm-host ──named pipe──► BrowserLink ──► Add dialog ──► DownloadManager
```

- `core/` never imports Qt.
- All download operations go through `DownloadManager`; the UI never changes
  a download's state or the database directly.
- Network I/O runs on the engine's asyncio thread. The engine reports
  progress twice a second through `DownloadManager.report_*`; the bridge
  turns those into Qt signals, so the GUI thread only paints.

### Directory structure

```
FIDM/
├─ desktop/
│  ├─ main.py, application.py   entry point, bootstrap (engine start and clean shutdown)
│  ├─ bridge.py                 core callbacks → Qt signals
│  ├─ browser_link.py           browser requests (local channel) → Qt signals
│  ├─ i18n.py, i18n_tr.py       interface language (English default, Turkish)
│  ├─ ui/                       main window, dashboard, list, queues, theme, icons
│  ├─ components/               nav panel, disk card, toolbar, table model, row painting
│  ├─ dialogs/                  Add URL dialog
│  └─ settings/                 Options page
├─ core/
│  ├─ config.py, paths.py, logging_setup.py, models.py, categories.py
│  ├─ downloader/
│  │  ├─ download_manager.py    central manager, DownloadEngine protocol
│  │  ├─ queue_manager.py       state machine, scheduling order, queues
│  │  ├─ http_engine.py         engine thread, retries, finishing
│  │  ├─ segment_engine.py      probe, multi-connection transfer, errors, speed
│  │  ├─ connection_manager.py  shared HTTP client, per-server limits
│  │  ├─ resume_manager.py      part/state files, resume compatibility
│  │  └─ file_naming.py         URL / Content-Disposition names, duplicates
│  ├─ ipc/                      named-pipe channel, browser request validation
│  ├─ storage/                  SQLite (schema v3) and history
│  ├─ security/                 URL and path validation
│  ├─ detection/                stream analysis for the browser (quality list)
│  ├─ streaming/                HLS / DASH, YouTube (yt-dlp) and its updater, FFmpeg
│  └─ scheduler.py              start / stop queues at set times
├─ native_host/                 host program, stdio framing, Chrome/Brave registration
├─ browser/chrome/              the MV3 extension (Chrome, Brave, Edge)
├─ browser/firefox/             the same extension with Firefox's manifest
├─ packaging/                   build_release.bat, PyInstaller spec, Inno Setup, batch installer
├─ FIDM.bat                     double-click launcher (runs from source)
├─ assets/                      icons
├─ tests/                       pytest suite + local test HTTP server
└─ LICENSE                      MIT
```

## Known limitations

- Integrity is checked by size, `Content-Range` and ETag/Last-Modified;
  file checksums are not verified because servers rarely send them.
- No proxy settings and no login prompts. Links that need a browser session
  work when they come from the browser extension (it passes the cookies in).
- HTTP/1.1 only.
- The extension is loaded unpacked; Firefox forgets it when it closes.
- Taken-over browser downloads are fetched again by FIDM with a GET
  request; downloads that need a form POST or a one-time link may fail.
  Switch off "Take over browser downloads" for such sites.
- DRM-protected video and live streams are not downloaded. Sites with their
  own non-HLS/DASH streaming (not supported by yt-dlp in FIDM) cannot be either.
- Subtitles are not downloaded yet. DASH manifests with several periods
  download the longest one.
- The scheduler acts only while FIDM is running.
- The size of stream and YouTube downloads is an estimate until the end.

## 🗺️ Roadmap

1. Foundation — done
2. Download engine — done
3. Chrome/Brave extension, native messaging, video button — done
4. HLS/DASH streams, FFmpeg joining, installer — done (v0.4)
5. YouTube (yt-dlp), Edge and Firefox, scheduler, speed limit, dark setup — done (v0.5)
6. In-app updates from GitHub, measured stream sizes, Save as panel — done (**v2.5 LTS**)
7. Subtitles, live streams, browser store releases

## 🇹🇷 Türkçe

FIDM, Windows için ücretsiz ve açık kaynaklı bir indirme yöneticisidir: çok
bağlantılı indirme, duraklatma ve devam ettirme, Chrome, Brave, Edge ve Firefox
eklentisi, YouTube ve HLS/DASH videoları (kaynağın gerçekten sunduğu
kalitelerle, 4K'ya kadar), zamanlayıcı ve hız sınırı. Arayüz Türkçe
kullanılabilir: **Seçenekler → Arayüz → Dil**; eklentide popup'taki **Dil** menüsü.

Türkçe tanıtım ve indirme sayfası: **[selmtalha.github.io/fidm](https://selmtalha.github.io/fidm/)**

**Güncelleme:** FIDM açılırken GitHub'da yeni sürüm arar; varsa üstte **güncelleştir** düğmesi çıkar. **Yardım → Güncelleştirmeleri Denetle** yüklü ve en son sürümü, sürüm notlarıyla gösterir; **Şimdi Güncelleştir** yeni kurulumu indirir, SHA-256 ile doğrular ve kurar. İndirmeler ve ayarlar korunur.

**Kurulum — üç yol** ([Releases](https://github.com/SelmTalha/FIDM/releases/latest) sayfasından):

1. **Kurulum sihirbazı:** `FIDM-Setup-<sürüm>.exe` dosyasını indirip çalıştırın.
   *Tüm kullanıcılar için* (Program Files, yönetici izni ister) ya da *yalnızca
   benim için* seçin; masaüstü kısayolu, tarayıcı bağlantısı ve Windows ile
   başlatma seçenekleri sihirbazda.
2. **Bat ile kurulum:** `Install-FIDM.bat` dosyasını indirip çift tıklayın; en
   son sürümü GitHub'dan indirir, SHA-256 ile doğrular ve kurar. Ya da
   `FIDM-Portable.zip` dosyasını açıp içindeki `Install-FIDM.bat`'ı çalıştırın.
   Yönetici izni olmadan kurmak için: `Install-FIDM.bat /user`.
3. **Kaynak koddan:** `git clone https://github.com/SelmTalha/FIDM.git`, ardından `FIDM.bat`
   (Python 3.11+ gerekir; paketleri ilk seferde kendisi kurar).

**Eklenti:** FIDM'de **Tarayıcı → Kur / Onar**, sonra **Eklenti klasörünün yolunu
kopyala**; `chrome://extensions` sayfasında **Geliştirici modu** → **Paketlenmemiş
öğe yükle** ile açılan pencerenin adres çubuğuna yapıştırın. Firefox için
**Firefox klasörünün yolunu kopyala** ve `about:debugging` → **Geçici Eklenti Yükle**.

YouTube'da 1080p ve üstü ile çoğu akış için [FFmpeg](https://ffmpeg.org) gerekir
(`winget install Gyan.FFmpeg`). YouTube videoları çalışmazsa **Seçenekler →
Gelişmiş → yt-dlp'yi güncelle**. DRM korumalı videolar ve canlı yayınlar
indirilmez; yalnızca indirme hakkınız olan içerikleri indirin.

## Third-party software

FIDM uses [PySide6 / Qt](https://www.qt.io/qt-for-python) (LGPL-3.0),
[httpx](https://www.python-httpx.org/) (BSD-3-Clause) and
[yt-dlp](https://github.com/yt-dlp/yt-dlp) (Unlicense); the Windows builds
include them as separate, replaceable libraries. [FFmpeg](https://ffmpeg.org)
is not included; FIDM uses the copy you install.

## License

[MIT](LICENSE) © 2026 Selim Talha Çağlar

Developed by [Selim Talha Çağlar](https://selmtalha.github.io/) with Claude.
