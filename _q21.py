from data.database import Database
db = Database()
rows = db.query("SELECT rowid AS rid, message FROM logs WHERE session_id LIKE '%BAF04B%' AND (message LIKE '%72130357%' OR message LIKE '%complete_lessons]%') ORDER BY rowid ASC LIMIT 12")
for r in rows:
    print(r["rid"], "|", r["message"][:220].replace("\n", " "))
