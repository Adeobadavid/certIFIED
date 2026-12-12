import subprocess
g = r"C:\Program Files\Git\cmd\git.exe"
raw = subprocess.run([g, "show", "a781214:automation/thinkific.py"], capture_output=True).stdout
s = raw.decode("utf-16", errors="ignore") if raw[:2]==b'\xff\xfe' else raw.decode("utf-8", errors="ignore")
i = s.find("async def _complete_survey")
j = s.find("def _quiz_choice")
print(s[i:j])
