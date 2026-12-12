s = open("automation/thinkific.py", encoding="utf-8", newline="").read()
old = """        for selector in ("img", "canvas", "[class*='certificate']",
                          "[id*='certificate']", "iframe"):"""
old = old.replace("\r\n", "\n")
nl = "\r\n" if "\r\n" in s else "\n"
new = """        for selector in ("[class*='certificate']", "[id*='certificate']",
                          "img", "canvas", "iframe"):"""
new = new.replace("\r\n", "\n").replace("\n", nl)
o = old.replace("\n", nl)
if o in s:
    s = s.replace(o, new, 1)
    # also skip video-player iframes when shooting the certificate
    o2 = """            for i in range(count):
                loc = locs.nth(i)
                try:"""
    o2 = o2.replace("\r\n", "\n").replace("\n", nl)
    n2 = """            for i in range(count):
                loc = locs.nth(i)
                try:
                    src = (await loc.get_attribute("src") or "").lower()
                    if src and any(t in src for t in (
                            "wistia", "youtube", "vimeo", "video")):
                        continue  # the lesson video, not the certificate"""
    n2 = n2.replace("\r\n", "\n").replace("\n", nl)
    if o2 in s:
        s = s.replace(o2, n2, 1)
        print("BOTH PATCHED")
    else:
        print("SECOND NOT FOUND")
    open("automation/thinkific.py", "w", encoding="utf-8", newline="").write(s)
else:
    print("NOT FOUND")
