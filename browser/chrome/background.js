// FIDM extension service worker.
// Talks to FIDM through the native messaging host "com.fidm.native_host".
// Only what the user clicks or downloads is sent; nothing is sent elsewhere.

const HOST = "com.fidm.native_host";
const DEFAULTS = { interceptDownloads: true, showVideoButton: true, language: "en" };
const MAX_COOKIE_HEADER = 16000;
const YOUTUBE_PAGE = /^https?:\/\/([^/]*\.)?(youtube\.com|youtube-nocookie\.com|youtu\.be)(\/|$)/i;

if (typeof importScripts === "function") importScripts("i18n.js");

let language = "en";
chrome.storage.sync.get({ language: "en" }, (v) => { language = v.language; });
chrome.storage.onChanged.addListener((changes) => {
  if (changes.language) {
    language = changes.language.newValue || "en";
    chrome.contextMenus.update("fidm-download", { title: fidmText(language, "menuTitle") }, () => void chrome.runtime.lastError);
  }
});

function friendlyError(message) {
  if (!message) return fidmText(language, "noAnswer");
  if (message.includes("not found")) return fidmText(language, "notInstalled");
  if (message.includes("forbidden")) return fidmText(language, "forbidden");
  if (message.includes("exited")) return fidmText(language, "exited");
  return message;
}

function localize(response) {
  if (response && !response.ok && response.code === "app_not_running") {
    return { ...response, error: fidmText(language, "appNotRunning") };
  }
  return response;
}

function native(message) {
  return new Promise((resolve) => {
    chrome.runtime.sendNativeMessage(HOST, message, (response) => {
      if (chrome.runtime.lastError) {
        resolve({ ok: false, error: friendlyError(chrome.runtime.lastError.message) });
      } else {
        resolve(localize(response) || { ok: false, error: fidmText(language, "noAnswer") });
      }
    });
  });
}

// Cookies and the browser's user agent let FIDM fetch links that need the
// user's own session (they only go to FIDM on this computer).
async function withBrowserDetails(message) {
  const result = { ...message, user_agent: navigator.userAgent };
  // YouTube is read by yt-dlp, which needs no browser session: the user's
  // YouTube sign-in cookies stay in the browser.
  if (YOUTUBE_PAGE.test(message.url || "") || YOUTUBE_PAGE.test(message.page_url || "")) return result;
  try {
    const cookies = await chrome.cookies.getAll({ url: message.url });
    const header = cookies.map((c) => `${c.name}=${c.value}`).join("; ");
    if (header && header.length <= MAX_COOKIE_HEADER) result.cookies = header;
  } catch (e) {
    // No cookie access for this URL: send without cookies.
  }
  return result;
}

async function sendDownload(message) {
  const response = await native(await withBrowserDetails(message));
  await showResult(response);
  return response;
}

async function showResult(response) {
  if (response.ok) {
    await chrome.action.setBadgeText({ text: "" });
    await chrome.action.setTitle({ title: "FIDM" });
  } else {
    await chrome.action.setBadgeBackgroundColor({ color: "#ff6b6b" });
    await chrome.action.setBadgeText({ text: "!" });
    await chrome.action.setTitle({ title: `FIDM: ${response.error}` });
  }
}

// -- context menu ---------------------------------------------------------

chrome.runtime.onInstalled.addListener(async () => {
  ({ language } = await chrome.storage.sync.get({ language: "en" }));
  chrome.contextMenus.removeAll(() => {
    chrome.contextMenus.create({
      id: "fidm-download",
      title: fidmText(language, "menuTitle"),
      contexts: ["link", "video", "audio", "image"],
    });
  });
});

chrome.contextMenus.onClicked.addListener((info) => {
  const url = info.linkUrl || info.srcUrl;
  if (!url || !/^https?:/i.test(url)) return;
  sendDownload({ type: "download", source: "link", url, page_url: info.frameUrl || info.pageUrl });
});

// -- messages from the video button and the popup ----------------------------

// A short file name from the tab's title: "Movie (2010) Full HD izle | SiteName"
// becomes "Movie (2010)". The tab title is used because players usually sit in
// an iframe whose own title is empty.
const TITLE_NOISE = new RegExp("(?<![\\p{L}\\p{N}])(full\\s*hd|ultra\\s*hd|hd|4k|2160p|1080p|720p|480p|" +
  "full\\s*izle|tek\\s*parça\\s*izle|tek\\s*parça|hd\\s*izle|izle|türkçe\\s*dublaj|türkçe\\s*altyazılı|" +
  "altyazılı|altyazili|dublaj|watch\\s*online|watch|online|free|streaming)(?![\\p{L}\\p{N}])", "giu");
const SITE_LIKE = /^(www\.)?[\w-]+(\.[a-z]{2,10}){1,2}$/i;

function cleanTitle(title, url) {
  let site = "";
  try { site = new URL(url).hostname.replace(/^www\./, "").split(".").slice(-2, -1)[0] || ""; } catch (e) { /* none */ }
  const parts = String(title || "").split(/\s+(?:[|–—•»:]{1,2}|-)\s+/).map((p) => p.trim()).filter(Boolean);
  const meaningful = parts.filter((p) => {
    const flat = p.toLowerCase().replace(/[\s.-]/g, "");
    return !SITE_LIKE.test(p) && !(site.length > 2 && flat.includes(site.toLowerCase().replace(/-/g, "")));
  });
  const clean = (text) => text.replace(TITLE_NOISE, " ").replace(/[\\/:*?"<>|]+/g, " ")
    .replace(/\s+/g, " ").replace(/^[\s\-–—|,.:]+|[\s\-–—|,.:]+$/g, "").trim();
  const name = meaningful.map(clean).find(Boolean) || parts.map(clean).find(Boolean) || "";
  return name.slice(0, 120);
}

chrome.runtime.onMessage.addListener((message, sender, sendResponse) => {
  if (!message || typeof message !== "object") return false;
  if (message.type === "pageTitle") {
    sendResponse({ title: sender.tab ? cleanTitle(sender.tab.title, sender.tab.url) : "" });
    return false;
  }
  if (message.type === "download" && sender.tab) {
    sendDownload({
      type: "download",
      source: "video",
      url: message.url,
      page_url: message.page_url,
      file_name: message.file_name,
      mime: message.mime,
      stream: message.stream,
      quality: message.quality,
    }).then(sendResponse);
    return true;
  }
  if (message.type === "analyze" && sender.tab) {
    const pageUrls = Array.isArray(message.urls) ? message.urls.filter((u) => typeof u === "string") : [];
    analyzeTab(sender.tab.id, message.page_url, pageUrls).then(sendResponse);
    return true;
  }
  if (message.type === "ping" || message.type === "open") {
    native({ type: message.type }).then(sendResponse);
    return true;
  }
  return false;
});

// -- streams (HLS / DASH) the page's player loads -----------------------------
// Only the addresses of stream playlists are noted, per tab, in the browser's
// session memory; they go to FIDM only when the user clicks the video button.

const STREAM_URL = /\.(m3u8|mpd)(\?|#|$)/i;
const STREAM_TYPE = /mpegurl|dash\+xml/i;
const MAX_STREAMS = 12;
let streamWrites = Promise.resolve();

function streamKey(tabId) { return `streams:${tabId}`; }

function rememberStream(tabId, url) {
  streamWrites = streamWrites.then(async () => {
    const key = streamKey(tabId);
    const list = ((await chrome.storage.session.get(key))[key] || []).filter((u) => u !== url);
    list.unshift(url);
    await chrome.storage.session.set({ [key]: list.slice(0, MAX_STREAMS) });
  }).catch(() => {});
}

function forgetStreams(tabId) {
  streamWrites = streamWrites.then(() => chrome.storage.session.remove(streamKey(tabId))).catch(() => {});
}

chrome.webRequest.onResponseStarted.addListener((details) => {
  if (details.tabId < 0 || !/^https?:/i.test(details.url)) return;
  let stream = STREAM_URL.test(details.url);
  if (!stream) {
    const type = (details.responseHeaders || []).find((h) => h.name.toLowerCase() === "content-type");
    stream = !!(type && STREAM_TYPE.test(type.value || ""));
  }
  if (stream) rememberStream(details.tabId, details.url);
}, { urls: ["http://*/*", "https://*/*"], types: ["xmlhttprequest", "media", "other"] }, ["responseHeaders"]);

chrome.tabs.onRemoved.addListener(forgetStreams);
chrome.tabs.onUpdated.addListener((tabId, change) => {
  if (change.status === "loading" && change.url) forgetStreams(tabId);  // a new page
});

async function analyzeTab(tabId, pageUrl, pageUrls) {
  await streamWrites;
  const key = streamKey(tabId);
  const seen = (await chrome.storage.session.get(key))[key] || [];
  const urls = [...new Set([...seen, ...pageUrls.filter((u) => /^https?:/i.test(u))])];
  if (urls.length === 0) return { ok: false, code: "no_stream" };
  const message = await withBrowserDetails({ type: "analyze", url: urls[0], page_url: pageUrl });
  delete message.url;
  message.urls = urls.slice(0, 8);
  return native(message);
}

// -- taking over browser downloads ---------------------------------------------

chrome.downloads.onCreated.addListener(async (item) => {
  const { interceptDownloads } = await chrome.storage.sync.get(DEFAULTS);
  const url = item.finalUrl || item.url;
  if (!interceptDownloads || item.state !== "in_progress" || !/^https?:/i.test(url)) return;

  // Hold the browser's download while FIDM decides; give it back on failure.
  try { await chrome.downloads.pause(item.id); } catch (e) { /* not pausable: keep going */ }
  const size = item.totalBytes > 0 ? item.totalBytes : (item.fileSize > 0 ? item.fileSize : undefined);
  const response = await sendDownload({
    type: "download",
    source: "intercept",
    url,
    page_url: item.referrer || undefined,
    mime: item.mime || undefined,
    size,
  });
  if (response.ok) {
    try {
      await chrome.downloads.cancel(item.id);
      await chrome.downloads.erase({ id: item.id });
    } catch (e) { /* already finished or removed */ }
  } else {
    try { await chrome.downloads.resume(item.id); } catch (e) { /* it was not paused */ }
  }
});
