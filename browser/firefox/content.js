// FIDM video button: shows "Download with FIDM" at the top right of a video
// while the mouse is over it. Runs in every frame (players are often iframes).
// It reads only the video's own source addresses and the page title, and only
// sends them when the user clicks.

(() => {
  if (window.__fidmVideoButton) return;
  window.__fidmVideoButton = true;

  const MIN_WIDTH = 200;
  const MIN_HEIGHT = 120;
  const HIDE_DELAY = 1500;
  const VIDEO_EXT = /\.(mp4|m4v|webm|mkv|mov|ogv|ogg|avi|flv|3gp|ts)$/i;
  const STREAM_URL = /\.(m3u8|mpd)(\?|#|$)/i;
  const YOUTUBE = /(^|\.)(youtube\.com|youtube-nocookie\.com|youtu\.be)$/i;
  const MIME_EXT = { "video/mp4": ".mp4", "video/webm": ".webm", "video/ogg": ".ogv",
                     "video/quicktime": ".mov", "video/x-matroska": ".mkv" };

  let enabled = true;
  let language = "en";
  const t = (key, values) => fidmText(language, key, values);
  let active = null;       // the video the button belongs to
  let hideTimer = 0;
  let pointerOverButton = false;
  let framePending = false;
  let asking = false;       // the file name panel is open

  try {
    chrome.storage.sync.get({ showVideoButton: true, language: "en" }, (v) => {
      enabled = v.showVideoButton;
      language = v.language;
      applyLanguage();
      if (!enabled) hide();
    });
    chrome.storage.onChanged.addListener((changes) => {
      if (changes.showVideoButton) { enabled = changes.showVideoButton.newValue; if (!enabled) hide(); }
      if (changes.language) { language = changes.language.newValue || "en"; applyLanguage(); }
    });
  } catch (e) { /* extension context gone */ }

  // ---- UI (closed shadow root so page styles cannot reach it) ----
  const host = document.createElement("fidm-video-button");
  host.style.cssText = "all: initial; position: fixed; z-index: 2147483647; top: 0; left: 0; display: none;";
  const root = host.attachShadow({ mode: "closed" });
  // Built with DOM calls, not innerHTML, so pages with Trusted Types still work.
  const style = document.createElement("style");
  style.textContent = `
      :host { all: initial; }
      .wrap { font: 600 13px/1 "Segoe UI", system-ui, sans-serif; color: #e4efe7; display: flex;
              flex-direction: column; align-items: flex-end; gap: 6px; }
      button.main { all: unset; cursor: pointer; display: flex; align-items: center; gap: 8px;
              padding: 8px 13px 8px 9px; border-radius: 11px; color: #d9ffe6;
              background: rgba(9, 14, 11, .92); border: 1px solid rgba(46, 230, 111, .45);
              box-shadow: 0 6px 20px rgba(0,0,0,.5), 0 0 14px rgba(46, 230, 111, .22);
              white-space: nowrap; transition: border-color .15s, box-shadow .15s, color .15s; }
      button.main:hover { border-color: #2ee66f; color: #fff;
              box-shadow: 0 6px 20px rgba(0,0,0,.5), 0 0 22px rgba(46, 230, 111, .45); }
      button.main:active { background: rgba(16, 38, 26, .95); }
      .logo { width: 18px; height: 18px; }
      .menu, .toast { background: rgba(12, 18, 14, .97); border: 1px solid #29362d; border-radius: 11px;
              box-shadow: 0 10px 28px rgba(0,0,0,.55), 0 0 12px rgba(46, 230, 111, .10);
              min-width: 220px; max-width: 320px; }
      .menu { padding: 6px; }
      .menu .head { color: #869489; font-weight: 500; font-size: 11px; padding: 4px 8px 6px; }
      .menu button { all: unset; cursor: pointer; display: flex; justify-content: space-between; gap: 12px;
              width: calc(100% - 16px); padding: 8px; border-radius: 7px; color: #e4efe7; font-weight: 500; }
      .menu button:hover { background: #10261a; color: #5cff92; }
      .menu .fmt { color: #869489; font-size: 11px; }
      .toast { padding: 10px 12px; font-weight: 500; line-height: 1.4; color: #e4efe7; }
      .toast.ok { border-color: #2ee66f; box-shadow: 0 10px 28px rgba(0,0,0,.55), 0 0 16px rgba(46, 230, 111, .3); }
      .toast.err { border-color: #ff6b6b; }
      .menu .name { display: flex; align-items: center; gap: 6px; padding: 0 8px 8px; }
      .menu input { all: unset; flex: 1; min-width: 0; padding: 7px 9px; border-radius: 7px;
              background: #0a110d; border: 1px solid #2c3b31; color: #e4efe7; font: 500 13px "Segoe UI", system-ui, sans-serif;
              cursor: text; user-select: text; }
      .menu input:focus { border-color: #2ee66f; box-shadow: 0 0 0 2px rgba(46, 230, 111, .18); }
      .menu .ext { color: #869489; font-size: 12px; }
      .menu .info { color: #869489; font-weight: 500; font-size: 11px; padding: 0 8px 8px; }
      .menu .actions { display: flex; gap: 6px; padding: 0 8px 4px; justify-content: flex-end; }
      .menu .actions button { width: auto; justify-content: center; padding: 7px 14px; border: 1px solid #2c3b31; }
      .menu .actions button.go { background: #12301f; border-color: #2ee66f; color: #d9ffe6; }
      .menu .actions button.go:hover { background: #17402a; color: #fff; }
      .menu.ask { min-width: 300px; max-width: 360px; }
      [hidden] { display: none !important; }
    `;
  const SVG = "http://www.w3.org/2000/svg";
  function svgEl(tag, attrs) {
    const el = document.createElementNS(SVG, tag);
    for (const [k, v] of Object.entries(attrs)) el.setAttribute(k, v);
    return el;
  }
  function el(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text) node.textContent = text;
    return node;
  }
  const wrap = el("div", "wrap");
  const mainButton = el("button", "main");
  const buttonLabel = el("span", "", "");
  const logo = svgEl("svg", { class: "logo", viewBox: "0 0 64 64" });
  const defs = svgEl("defs", {});
  const neon = svgEl("linearGradient", { id: "fidm-neon", x1: "0", y1: "0", x2: "1", y2: "1" });
  neon.append(svgEl("stop", { offset: "0", "stop-color": "#9dff3c" }),
              svgEl("stop", { offset: "1", "stop-color": "#0f9f4f" }));
  defs.append(neon);
  logo.append(defs,
              svgEl("rect", { x: "3.5", y: "3.5", width: "57", height: "57", rx: "14.5", fill: "#0b130e",
                              stroke: "url(#fidm-neon)", "stroke-width": "4" }),
              svgEl("path", { d: "M27 12h10v17h8.5L32 43.5 18.5 29H27z", fill: "url(#fidm-neon)" }),
              svgEl("rect", { x: "17", y: "47", width: "30", height: "5", rx: "2.5", fill: "url(#fidm-neon)" }));
  mainButton.append(logo, buttonLabel);
  function applyLanguage() {
    mainButton.title = t("videoButtonTitle");
    buttonLabel.textContent = t("videoButton");
  }
  applyLanguage();
  const menu = el("div", "menu");
  menu.hidden = true;
  const toast = el("div", "toast");
  toast.hidden = true;
  wrap.append(mainButton, menu, toast);
  root.append(style, wrap);


  host.addEventListener("mouseenter", () => { pointerOverButton = true; clearTimeout(hideTimer); });
  host.addEventListener("mouseleave", () => { pointerOverButton = false; scheduleHide(); });

  function container() {
    const fs = document.fullscreenElement;
    return fs && fs.tagName !== "VIDEO" ? fs : document.documentElement;
  }

  function show(video) {
    if (!enabled) return;
    clearTimeout(hideTimer);
    if (active !== video) { menu.hidden = true; toast.hidden = true; }
    active = video;
    const parent = container();
    if (host.parentNode !== parent) parent.appendChild(host);
    host.style.display = "block";
    place();
  }

  function hide() {
    asking = false;
    menu.classList.remove("ask");
    host.style.display = "none";
    menu.hidden = true;
    toast.hidden = true;
    active = null;
  }

  function scheduleHide() {
    clearTimeout(hideTimer);
    hideTimer = setTimeout(() => { if (!pointerOverButton && !asking) hide(); }, HIDE_DELAY);
  }

  function place() {
    if (!active || !active.isConnected) { hide(); return; }
    const r = active.getBoundingClientRect();
    const width = host.getBoundingClientRect().width || 190;
    const right = Math.min(r.right, window.innerWidth);
    host.style.top = `${Math.max(r.top, 0) + 10}px`;
    host.style.left = `${Math.max(right - width - 10, 0)}px`;
  }

  // ---- finding the video under the pointer ----
  function videoAt(x, y) {
    for (const video of document.querySelectorAll("video")) {
      const r = video.getBoundingClientRect();
      if (r.width < MIN_WIDTH || r.height < MIN_HEIGHT) continue;
      if (x >= r.left && x <= r.right && y >= r.top && y <= r.bottom) return video;
    }
    return null;
  }

  document.addEventListener("mousemove", (event) => {
    if (framePending || !enabled) return;
    framePending = true;
    const { clientX, clientY } = event;
    requestAnimationFrame(() => {
      framePending = false;
      const video = videoAt(clientX, clientY);
      if (video) show(video);
      else if (active && !pointerOverButton) scheduleHide();
    });
  }, { capture: true, passive: true });

  window.addEventListener("scroll", () => { if (active) place(); }, { capture: true, passive: true });
  window.addEventListener("resize", () => { if (active) place(); }, { passive: true });
  document.addEventListener("fullscreenchange", () => { if (active) show(active); });

  // ---- sources ----
  function isHttp(url) { return /^https?:/i.test(url || ""); }

  function qualityLabel(el) {
    for (const attr of ["label", "size", "res", "data-res", "data-quality", "title"]) {
      const value = el.getAttribute && el.getAttribute(attr);
      if (value) return /^\d+$/.test(value) ? `${value}p` : value;
    }
    return "";
  }

  function collectSources(video) {
    const found = new Map();
    for (const source of video.querySelectorAll("source")) {
      const url = source.src;
      if (!isHttp(url) || found.has(url)) continue;
      const label = qualityLabel(source);
      found.set(url, { url, mime: source.type || "", label: label || t("otherSource"),
        height: parseInt(label, 10) || 0 });
    }
    const current = video.currentSrc || video.src;
    if (isHttp(current)) {
      const known = found.get(current);
      const height = video.videoHeight || (known && known.height) || 0;
      const base = known && known.label !== t("otherSource") ? known.label : (height ? `${height}p` : "");
      found.set(current, { url: current, mime: (known && known.mime) || "", height,
        label: base ? `${base} · ${t("playingNowSuffix")}` : t("playingNow") });
    }
    return [...found.values()].sort((a, b) => b.height - a.height);
  }

  function cleanName(text) {
    return String(text || "").replace(/[\\/:*?"<>|\u0000-\u001f]+/g, " ").replace(/\s+/g, " ")
      .replace(/^[\s.]+|[\s.]+$/g, "").slice(0, 150);
  }

  function fileName(source, title) {
    const name = cleanName(title || document.title) || "video";
    let ext = "";
    try {
      const path = new URL(source.url).pathname;
      const match = path.match(VIDEO_EXT);
      if (match) ext = match[0].toLowerCase();
    } catch (e) { /* keep no extension */ }
    if (!ext && source.mime) ext = MIME_EXT[source.mime.split(";")[0].trim()] || "";
    return name + ext;
  }

  function showToast(text, ok) {
    menu.hidden = true;
    toast.textContent = text;
    toast.className = `toast ${ok ? "ok" : "err"}`;
    toast.hidden = false;
    place();
    setTimeout(() => { toast.hidden = true; }, ok ? 2500 : 7000);
  }

  function send(source, name) {
    menu.hidden = true;
    const message = { type: "download", url: source.url, page_url: location.href,
                      file_name: name || (source.stream ? streamName(source.title, source.quality) : fileName(source)),
                      mime: source.mime || undefined, stream: source.stream, quality: source.quality };
    try {
      chrome.runtime.sendMessage(message, (response) => {
        if (chrome.runtime.lastError) {
          showToast(t("reload"), false);
        } else if (response && response.ok) {
          showToast(t("sent"), true);
        } else {
          showToast((response && response.error) || t("noAnswer"), false);
        }
      });
    } catch (e) {
      showToast(t("reload"), false);
    }
  }

  function streamName(preferredTitle, quality) {
    const title = cleanName(preferredTitle || (document.title || "").replace(/\s*-\s*YouTube\s*$/i, ""));
    const ext = quality === "audio" ? ".m4a" : ".mp4";
    return (title || "video") + ext;
  }

  // The tab's title, cleaned by the background (a player iframe has no title of its own).
  function pageTitle() {
    return new Promise((resolve) => {
      try {
        chrome.runtime.sendMessage({ type: "pageTitle" }, (reply) => {
          resolve(chrome.runtime.lastError ? "" : ((reply && reply.title) || ""));
        });
      } catch (e) { resolve(""); }
    });
  }

  // Before anything is sent: the file name, editable, with the chosen quality.
  async function askName(source) {
    const title = source.title || await pageTitle();
    const full = source.stream ? streamName(title, source.quality) : fileName(source, title);
    const dot = full.lastIndexOf(".");
    const ext = dot > 0 ? full.slice(dot) : "";
    const stem = dot > 0 ? full.slice(0, dot) : full;

    asking = true;
    menu.classList.add("ask");
    menu.replaceChildren(el("div", "head", t("fileNameHead")));
    const row = el("div", "name");
    const input = el("input");
    input.type = "text";
    input.value = stem;
    input.spellcheck = false;
    row.append(input, el("span", "ext", ext));
    const info = el("div", "info", [source.label, source.detail].filter(Boolean).join(" · "));
    const actions = el("div", "actions");
    const back = el("button", "", t("cancel"));
    const go = el("button", "go", t("download"));
    actions.append(back, go);
    menu.append(row, info, actions);
    menu.hidden = false;
    toast.hidden = true;
    place();

    const submit = () => {
      const name = cleanName(input.value) || stem || "video";
      asking = false;
      menu.classList.remove("ask");
      send(source, name + ext);
    };
    const cancel = () => { asking = false; menu.classList.remove("ask"); menu.hidden = true; scheduleHide(); };
    go.addEventListener("click", (e) => { e.stopPropagation(); submit(); });
    back.addEventListener("click", (e) => { e.stopPropagation(); cancel(); });
    // Keys typed here are not the page's (players use letters and space as shortcuts).
    for (const type of ["keydown", "keypress", "keyup"]) {
      input.addEventListener(type, (e) => {
        e.stopPropagation();
        if (type === "keydown" && e.key === "Enter") { e.preventDefault(); submit(); }
        if (type === "keydown" && e.key === "Escape") { e.preventDefault(); cancel(); }
      });
    }
    input.focus();
    input.select();
  }

  function humanSize(bytes) {
    if (!bytes) return "";
    const units = ["B", "KB", "MB", "GB", "TB"];
    let value = bytes;
    let unit = 0;
    while (value >= 1024 && unit < units.length - 1) { value /= 1024; unit += 1; }
    return `~${value >= 100 || unit === 0 ? Math.round(value) : value.toFixed(1)} ${units[unit]}`;
  }

  function showMenu(sources) {
    menu.replaceChildren(el("div", "head", t("chooseVersion")));
    for (const source of sources) {
      const item = el("button");
      const label = el("span", "", source.label);
      const fmt = el("span", "fmt", source.detail ||
        (fileName(source).match(/\.\w+$/) || [""])[0].slice(1).toUpperCase());
      item.append(label, fmt);
      item.addEventListener("click", (e) => { e.stopPropagation(); askName(source); });
      menu.appendChild(item);
    }
    toast.hidden = true;
    menu.hidden = false;
    place();
  }

  function streamLabel(quality) {
    if (quality.id === "audio") return t("audioOnly");
    if (quality.id === "source") return t("original");
    return quality.label;  // e.g. "1080p", "816p", "2160p (4K)": exactly what the source has
  }

  // Players that stream (HLS / DASH, "blob:" addresses): ask FIDM which
  // qualities the stream really has, then offer exactly those.
  // Stream playlists this frame's page already requested (also those from
  // before the extension was loaded or reloaded), newest first.
  function pageStreamUrls() {
    try {
      const names = performance.getEntriesByType("resource").map((e) => e.name)
        .filter((name) => /^https?:/i.test(name) && STREAM_URL.test(name));
      return [...new Set(names.reverse())].slice(0, 8);
    } catch (e) {
      return [];
    }
  }

  function shortReason(error) {
    const text = String(error || "").replace(/^.*?ERROR:\s*(\[[^\]]*\]\s*[\w-]+:\s*)?/, "").split(". Use --")[0];
    return text.length > 160 ? text.slice(0, 157) + "…" : text;
  }

  function offerStreamQualities(overrideUrls) {
    menu.replaceChildren(el("div", "head", t("loadingQualities")));
    menu.hidden = false;
    toast.hidden = true;
    place();
    const urls = Array.isArray(overrideUrls) && overrideUrls.length ? overrideUrls : pageStreamUrls();
    try {
      chrome.runtime.sendMessage({ type: "analyze", page_url: location.href, urls }, (response) => {
        if (chrome.runtime.lastError) { showToast(t("reload"), false); return; }
        if (!response || !response.ok) {
          const code = response && response.code;
          if (code === "youtube_failed") {
            showToast(t("youtubeFailed").replace("{reason}", shortReason(response.error)), false);
            return;
          }
          const key = { drm: "protected", live: "live", no_stream: "noStreamYet" }[code];
          showToast(key ? t(key) : ((response && response.error) || t("noAnswer")), false);
          return;
        }
        const sources = response.qualities.map((q) => ({
          url: response.url, stream: response.stream, quality: q.id, label: streamLabel(q),
          title: response.title || "",
          detail: [humanSize(q.size), q.id === "audio" ? "M4A" : "MP4"].filter(Boolean).join(" · "),
        }));
        if (sources.length === 0) { showToast(t("noAddress"), false); return; }
        showMenu(sources);
      });
    } catch (e) {
      showToast(t("reload"), false);
    }
  }

  mainButton.addEventListener("click", (event) => {
    event.preventDefault();
    event.stopPropagation();
    if (!active) return;
    if (!menu.hidden) { menu.hidden = true; asking = false; menu.classList.remove("ask"); return; }
    if (YOUTUBE.test(location.hostname)) { offerStreamQualities([location.href]); return; }
    if (active.mediaKeys) { showToast(t("protected"), false); return; }  // EME: DRM in use
    const sources = collectSources(active);
    if (sources.length === 0) { offerStreamQualities(); return; }
    if (sources.length === 1) { askName(sources[0]); return; }
    showMenu(sources);
  }, true);
})();
