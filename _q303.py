from data.database import Database
db = Database()
for r in db.query("SELECT id AS rid, created_at, message FROM logs ORDER BY id DESC LIMIT 50"):
    m = r["message"]
    if any(k in m.lower() for k in ("survey", "stuck", "reload", "retry", "cloudflare", "challenge", "72020029", "72130357", "context closed", "browser")):
        print(r["rid"], r["created_at"], "|", m[:180].replace("\n", " "))
