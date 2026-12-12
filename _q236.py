from data.database import Database
db = Database()
cols = db.query("SELECT name FROM pragma_table_info('logs')")
print("log cols:", [c["name"] for c in cols])
rows = db.query("SELECT * FROM logs WHERE message LIKE '%Session %started%' OR message LIKE '%evidence saved%' OR message LIKE '%Certificate saved%' ORDER BY id DESC LIMIT 8")
for r in rows:
    print(r)
