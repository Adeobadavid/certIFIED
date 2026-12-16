from data.database import Database
db = Database()
# Check the assessment stage logic - it checks item_results for quiz items
# But quizzes might not be in item_results if they were completed before the assessments stage
for s in db.query("SELECT session_id, stage_trace FROM sessions WHERE session_id = 'BATCH-20261213-041511586583-S001-00790F'"):
    import json
    trace = json.loads(s["stage_trace"] or "[]")
    for t in trace:
        if t.get("name") == "complete_lessons":
            print(f"complete_lessons: {t.get('status')} - {str(t.get('detail'))[:150]}")
            obs = t.get('observations') or {}
            if 'completed' in str(obs):
                print(f"  obs completed: {obs.get('completed')}")
            print(f"  obs: {str(obs)[:300]}")
