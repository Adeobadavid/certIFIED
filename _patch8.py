s = open("automation/thinkific.py", encoding="utf-8", newline="").read()
i = s.find("for selector in")
j = s.find('if not await loc.is_visible():', i)
k = s.find('tag = (await loc.evaluate("e => e.tagName")', j)
print("anchors:", i, j, k)
if i >= 0 and j >= 0 and k >= 0:
    # keep everything up to the selector LINE (incl. its indent), then
    # rewrite selector+skip
    i = s.rfind("\n", 0, i) + 1
    end = s.find("\n", k) + 1
    new = (
        "        for selector in (\"[class*='certificate']\","
        " \"[id*='certificate']\",\n"
        "                          \"img\", \"canvas\", \"iframe\"):\n"
        "            try:\n"
        "                locs = page.locator(selector)\n"
        "                count = min(await locs.count(), 30)\n"
        "            except Exception:\n"
        "                continue\n"
        "            for i in range(count):\n"
        "                loc = locs.nth(i)\n"
        "                try:\n"
        "                    if not await loc.is_visible():\n"
        "                        continue\n"
        "                    if selector == \"iframe\":\n"
        "                        src = ((await loc.get_attribute(\"src\"))"
        " or \"\").lower()\n"
        "                        if any(t in src for t in (\"wistia\","
        " \"youtube\", \"vimeo\", \"video\", \"player\")):\n"
        "                            continue  # lesson video, not the cert\n"
        "                    tag = (await loc.evaluate(\"e => e.tagName\")"
        " or \"\").upper()\n")
    s = s[:i] + new + s[end:]
    open("automation/thinkific.py", "w", encoding="utf-8", newline="").write(s)
    print("PATCHED")
