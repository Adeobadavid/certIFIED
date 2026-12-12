from data.database import Database
db = Database()
db.execute("UPDATE sessions SET status = 'pending', current_stage = NULL, completed_at = NULL WHERE session_id = ?", ("BATCH-20261212-111413755870-S001-8037FE",))
db.log("Session reset to pending for re-run", session_id="BATCH-20261212-111413755870-S001-8037FE")
print("reset ok")
