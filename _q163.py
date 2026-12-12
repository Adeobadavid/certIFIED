from data.database import Database
db = Database()
for r in db.query("SELECT id AS rid, message FROM logs ORDER BY id DESC LIMIT 15"):
    m = r["message"]
    if any(k in m for k in ("survey", "cloudflare", "cloud", "challenge", "verification", "sign-up", "register", "GET YOUR", "certificate", "sequential", "Certificate saved", "prerequisite")):
        print(r["rid"], "|", m[:170].replace("\n", " "))
