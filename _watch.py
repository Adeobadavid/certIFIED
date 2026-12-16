import json
import sys
import time
import urllib.request

DB = "data/Cert_remote.sqlite3"


def api(path):
    with urllib.request.urlopen("http://127.0.0.1:8765" + path, timeout=10) as r:
        return json.loads(r.read().decode())


def tail(limit=40):
    sys.path.insert(0, ".")
    from data.database import Database
    db = Database()
    rows = db.query(
        "SELECT rowid AS rid, message, session_id FROM logs "
        "ORDER BY rowid DESC LIMIT ?", (limit,))
    for r in reversed(rows):
        print(r["rid"], "|", (r["session_id"] or "")[-18:], "|",
              (r["message"] or "")[:190].replace("\n", " "))


if __name__ == "__main__":
    tail(int(sys.argv[1]) if len(sys.argv) > 1 else 40)
