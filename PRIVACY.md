# FIDM Privacy Policy

_Last updated: 17 December 2026_

FIDM (the "Free Internet Download Manager" desktop app and its browser extension)
is free, open-source software: <https://github.com/SelmTalha/FIDM>.

## What the browser extension handles

The extension works only together with the FIDM app installed on your own
computer. When you click "Download with FIDM", use the right-click menu, or
start a download that FIDM takes over, the extension passes to the FIDM app:

- the address of the file or video, and the address of the page it is on;
- your browser's user agent;
- the cookies of that site, so downloads that need your login work.

For streamed video, the extension notes the addresses of stream playlists
(`.m3u8`, `.mpd`) the page loads, in the browser's session memory for that tab.
They are passed to FIDM only when you click the video button.

## Where it goes

Only to the FIDM app on your computer, through the browser's native messaging
and a local Windows named pipe. The extension sends nothing to the internet,
and has no analytics, tracking or advertising. Cookies are kept in memory for
the download that needs them and are never written to disk.

The extension stores only its own settings (language, video button, download
takeover) in the browser's extension storage.

## The FIDM app

The app downloads what you ask it to, directly from the site. On its own it
contacts only GitHub, to check for a new FIDM version (this can be turned off in
Options → Advanced → Updates). No personal data is sent.

## Selling and sharing

No data is sold, shared with or transferred to anyone.

## Contact

Questions: open an issue at <https://github.com/SelmTalha/FIDM/issues>.
