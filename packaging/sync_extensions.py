"""Copy the shared extension code from browser/chrome to browser/firefox.

The two extensions run the same scripts; only manifest.json differs (Firefox
needs a gecko ID and background scripts instead of a service worker). Run this
after editing anything in browser/chrome; tests check that both match.
"""

from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CHROME = ROOT / "browser" / "chrome"
FIREFOX = ROOT / "browser" / "firefox"
SHARED = ("background.js", "content.js", "i18n.js", "popup.html", "popup.js", "icons")


def sync() -> list[str]:
    changed = []
    for name in SHARED:
        source, target = CHROME / name, FIREFOX / name
        if source.is_dir():
            shutil.rmtree(target, ignore_errors=True)
            shutil.copytree(source, target)
        else:
            if target.exists() and target.read_bytes() == source.read_bytes():
                continue
            shutil.copy2(source, target)
        changed.append(name)
    chrome = json.loads((CHROME / "manifest.json").read_text(encoding="utf-8"))
    path = FIREFOX / "manifest.json"
    firefox = json.loads(path.read_text(encoding="utf-8"))
    for key in ("version", "name", "short_name", "description", "permissions", "host_permissions",
                "content_scripts", "action", "icons"):
        if firefox.get(key) != chrome.get(key):
            firefox[key] = chrome[key]
            changed.append(f"manifest:{key}")
    path.write_text(json.dumps(firefox, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return changed


if __name__ == "__main__":
    result = sync()
    print("Firefox extension updated: " + (", ".join(result) if result else "already in sync"))
    sys.exit(0)
