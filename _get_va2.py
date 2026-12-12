import subprocess

g = r"C:\Program Files\Git\cmd\git.exe"
raw = subprocess.run([g, "show", "7577ab4:automation/thinkific.py"],
                     capture_output=True).stdout
s = raw.decode("utf-8", errors="replace")
i = s.find("VERIFIED_ARTWORK = ")
j = s.find('"""', i)
k = s.find('"""', j + 3)
print("CONST:")
print(s[i:k + 3])
m = s.find("def is_issuer_record")
n = s.find("\ndef ", m + 5)
print("IS_ISSUER:")
print(s[m:n if n > 0 else m + 600])
