const DEFAULTS = { interceptDownloads: true, showVideoButton: true, language: "en" };
let language = "en";
let lastStatus = null;  // [kind, key, values] so a language switch re-renders it

function t(key, values) { return fidmText(language, key, values); }

function render() {
  document.documentElement.lang = language;
  for (const node of document.querySelectorAll("[data-i18n]")) node.textContent = t(node.dataset.i18n);
  if (lastStatus) showStatus(...lastStatus);
}

function showStatus(kind, key, values, raw) {
  lastStatus = [kind, key, values, raw];
  document.getElementById("status").className = `status ${kind}`;
  document.getElementById("status-text").textContent = raw || t(key, values);
}

chrome.storage.sync.get(DEFAULTS, (settings) => {
  language = settings.language;
  for (const key of ["interceptDownloads", "showVideoButton"]) {
    const box = document.getElementById(key);
    box.checked = settings[key];
    box.addEventListener("change", () => chrome.storage.sync.set({ [key]: box.checked }));
  }
  const select = document.getElementById("language");
  for (const [code, name] of Object.entries(FIDM_LANGUAGES)) select.add(new Option(name, code));
  select.value = language;
  select.addEventListener("change", () => {
    language = select.value;
    chrome.storage.sync.set({ language });
    render();
  });
  render();
  check();
});

const EXTENSION_VERSION = chrome.runtime.getManifest().version;

function check() {
  chrome.runtime.sendMessage({ type: "ping" }, (response) => {
    if (chrome.runtime.lastError || !response) {
      showStatus("err", "noWorker");
    } else if (!response.ok) {
      showStatus("err", null, null, response.error);
    } else if ([response.version, response.app_version].some((v) => v && v !== EXTENSION_VERSION)) {
      // An old FIDM, or this extension was not reloaded after an update.
      showStatus("warn", "versionMismatch", {
        extension: EXTENSION_VERSION, app: response.app_version || response.version });
    } else if (response.app_running) {
      showStatus("ok", "connected", { version: response.version });
    } else {
      showStatus("warn", "notRunning", { version: response.version });
    }
  });
}

document.getElementById("open").addEventListener("click", () => {
  showStatus("", "opening");
  chrome.runtime.sendMessage({ type: "open" }, (response) => {
    if (response && response.ok) window.close();
    else showStatus("err", null, null, (response && response.error) || t("openFailed"));
  });
});
