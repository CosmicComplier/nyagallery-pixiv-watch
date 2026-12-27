"""Stage an external web/out from the deployed NyaGallery v1.1.0 frontend."""

import hashlib
import re
import sys
import urllib.request
from pathlib import Path

APP_SHA = "c93163a2ee93337842fce985a7542a4b4c3e6cdf928d7cb4d572de5a4cf84d20"
PUBLIC = ("manifest.webmanifest", "icon-192.png", "icon-512.png", "favicon.ico", "logo.png")


def build(base, dest):
    def fetch(name):
        with urllib.request.urlopen(base + "/" + name, timeout=15) as res:
            return res.read()

    index = fetch("").decode()
    assets = re.findall(r'(?:href|src)="/(assets/[\w.-]+)"', index)
    entry = next(p for p in assets if p.startswith("assets/index-") and p.endswith(".js"))
    original = "assets/index-C0ChYUUF.js"
    script = fetch(original)
    if hashlib.sha256(script).hexdigest() != APP_SHA:
        raise RuntimeError(
            "Expected original v1.1.0 release. Check component bindings before upgrading."
        )
    js = script.decode()
    # Insert a React child in PluginCard, adjacent to its collapsible settings.
    anchor = 'o&&m.length>0&&e.jsxs(pt,{className:"space-y-3 border-t border-border/60 pt-4"'
    if js.count(anchor) != 1:
        raise RuntimeError("Unexpected plugin card")
    child = (
        'a.id==="pixiv-watch"&&e.jsx(PixivWatchControl,{React:i,Button:X,request:te,'
        "cache:n,t:s,enabled:t.enabled,dirty:d.isPending||JSON.stringify(c)!==JSON.stringify(t.config||{})}),"
    )
    component = Path(__file__).with_name("sync-button.js").read_text(encoding="utf8")
    patched = (js.replace(anchor, child + anchor) + "\n" + component + "\n").encode()
    new_entry = "assets/index-" + hashlib.sha256(patched).hexdigest()[:12] + ".js"
    (dest / "assets").mkdir(parents=True, exist_ok=False)
    for path in (*assets, *PUBLIC):
        contents = fetch(path)
        if not contents or contents.startswith(b"<!doctype html>"):
            raise RuntimeError("Missing asset " + path)
        (dest / path).write_bytes(contents)
    (dest / original).write_bytes(script)
    (dest / new_entry).write_bytes(patched)
    (dest / "index.html").write_text(index.replace(entry, new_entry), encoding="utf8")
    print("Staged", new_entry, len(assets) + len(PUBLIC), "original assets")


if __name__ == "__main__":
    build(sys.argv[1], Path(sys.argv[2]))
