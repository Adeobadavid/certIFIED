from data.database import Database
db = Database()
rows = db.query("SELECT id AS rid, created_at, message FROM logs WHERE session_id LIKE '%2B041A' ORDER BY id ASC")
print("total logs:", len(rows))
for r in rows[:30]:
    print(r["rid"], r["created_at"], "|", r["message"][:150].replace("\n", " "))
print("...")
vid = [r for r in rows if "video completed" in r["message"]]
print("videos ok:", len(vid))
for r in vid[-5:]:
    print(r["rid"], r["created_at"], "|", r["message"][:120])
