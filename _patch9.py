s = open("automation/workflow.py", encoding="utf-8", newline="").read()
n = s.count("self.driver.capture_certificate()")
s = s.replace(
    "self.driver.capture_certificate()",
    'self.driver.capture_certificate('
    '(self.participant or {}).get("full_name") or "")')
open("automation/workflow.py", "w", encoding="utf-8", newline="").write(s)
print("replaced", n)
