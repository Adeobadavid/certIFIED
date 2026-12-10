from data.database import Database
db = Database()
for needle in ("interactive-checkbox--correct", "interactive-checkbox--incorrect", "explanation", "Correct answer"):
    rows = db.query("SELECT url, html FROM page_cache WHERE html LIKE ? LIMIT 3", (f"%{needle}%",))
    print("NEEDLE", needle, "COUNT", len(rows))
    for r in rows:
        print(" ", r["url"])
        if needle != "explanation":
            with open("data/inspect_feedback.html", "w", encoding="utf-8") as f:
                f.write(r["html"])
