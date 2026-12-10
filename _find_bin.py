import os
roots = [os.path.expanduser("~"), os.environ.get("LOCALAPPDATA",""), os.environ.get("APPDATA","")]
found = []
for r in roots:
    if not r or not os.path.isdir(r):
        continue
    for dp, dn, fn in os.walk(r):
        # prune heavy dirs
        dn[:] = [d for d in dn if d not in ("node_modules", "site-packages", "Programs", "Windows", "AppData\\Local\\Google\\Chrome")]
        for f in fn:
            if f in ("chrome", "chromium", "chrome.exe") or f.startswith("chromium"):
                found.append(os.path.join(dp, f))
        if len(found) > 8:
            break
    if found:
        break
for f in found[:8]:
    print(f)
