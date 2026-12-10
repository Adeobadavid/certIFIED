import os
import seleniumbase

root = os.path.dirname(seleniumbase.__file__)
hits = []
for dp, dn, fn in os.walk(root):
    for f in fn:
        if f.endswith(".py"):
            p = os.path.join(dp, f)
            try:
                s = open(p, encoding="utf-8", errors="ignore").read()
            except Exception:
                continue
            if "use_chromium" in s:
                for i, line in enumerate(s.splitlines()):
                    if "use_chromium" in line:
                        hits.append(
                            f"{p.replace(root, '')}:{i+1}: "
                            f"{line.strip()[:130]}")
for h in hits[:25]:
    print(h)
