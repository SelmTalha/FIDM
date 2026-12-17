# Browser extensions

- `chrome/`: the Manifest V3 extension for Chrome and Brave (Phase 3). Load it
  with "Load unpacked". Its fixed ID comes from the `key` in manifest.json;
  FIDM's native host only accepts that ID.
  - `background.js`: context menu, download take-over, native messaging
  - `content.js`: the "FIDM ile indir" button on videos
  - `popup.html` / `popup.js`: status and switches
- `edge/`, `firefox/`, `shared/`: Phase 5.
