from data.database import Database
db = Database()
rows = db.query("SELECT rowid AS rid, message FROM logs WHERE session_id LIKE '%BAF04B%' AND (message LIKE '%survey%' OR message LIKE '%quiz%' OR message LIKE '%complete_lessons%' OR message LIKE '%certificate%' OR message LIKE '%requeued%') ORDER BY rowid ASC LIMIT 30")
for r in rows:
    print(r["rid"], "|", r["message"][:170].replace("\n", " "))
