from data.database import Database
db = Database()
rows = db.query("SELECT url, html FROM page_cache WHERE url LIKE '%/quizzes/71890162%' ORDER BY saved_at DESC LIMIT 1")
if rows:
    print("URL:", rows[0]["url"], "HTML:", len(rows[0]["html"]))
    with open("data/inspect_quiz.html", "w", encoding="utf-8") as f:
        f.write(rows[0]["html"])
else:
    print("No cached quiz page")
print("--- answer memory sample ---")
for r in db.query("SELECT question, answer FROM answers_memory ORDER BY updated_at DESC LIMIT 12"):
    print(r["question"][:70], "=>", r["answer"][:90])
