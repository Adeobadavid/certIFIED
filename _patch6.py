s = open("automation/thinkific.py", encoding="utf-8", newline="").read()
i = s.find("for selector in")
line = s[i:s.find("\n", i)]
print("LINE:", repr(line))
probe = 'for selector in ("img", "canvas", "[class*=\'certificate\']",'
print("probe in s:", probe in s)
# patch by index splice
j = s.find('"[id*=\'certificate\']", "iframe"):')
print("j:", j)
if i >= 0 and j >= 0:
    end = s.find("\n", j) + 1
    new = ('        for selector in ("[class*=\'certificate\']",'
           ' "[id*=\'certificate\']",\n'
           '                          "img", "canvas", "iframe"):\n')
    s = s[:i - 8] + new + s[end:]
    open("automation/thinkific.py", "w", encoding="utf-8", newline="").write(s)
    print("PATCHED selector order")
