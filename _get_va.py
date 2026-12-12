import subprocess

g = r"C:\Program Files\Git\cmd\git.exe"
raw = subprocess.run([g, "show", "7577ab4:automation/thinkific.py"],
                     capture_output=True).stdout
s = raw.decode("utf-8", errors="replace")
i = s.find("VERIFIED_ARTWORK")
j = s.find('"""', i + 20)
print("VERIFIED_ARTWORK const:")
print(s[i:j + 3])
k = s.find("async def _capture_issuer_record")
m = s.find("\n    async def ", k + 10)
print("ISSUER FN:")
print(s[k:m])
