"""Reset to the starting state:  python seed.py   (stop the server first)"""
import json, secrets, shutil, uuid
from pathlib import Path
from auth import hash_password
from db import DATA, SCHEMA, cipher, connect

SAMPLE = Path(__file__).parent.parent / "sample_data"
PASSWORD = "Demo@1234"   # local demo accounts only

def seed():
    shutil.rmtree(DATA, ignore_errors=True)
    seed_data = json.loads((SAMPLE / "seed_data.json").read_text(encoding="utf-8"))
    manifest = json.loads((SAMPLE / "source_manifest.json").read_text(encoding="utf-8"))
    db = connect()
    db.executescript(SCHEMA)
    with db:
        for u in seed_data["users"]:
            salt = secrets.token_bytes(16)
            db.execute("INSERT INTO users VALUES(?,?,?,?,?,?)",
                       (u["id"], u["firm_id"], u["name"], u["email"], salt, hash_password(PASSWORD, salt)))
        for f in seed_data["firms"]:
            db.execute("INSERT INTO firms VALUES(?,?)", (f["id"], f["name"]))
        for c in seed_data["clients"]:
            db.execute("INSERT INTO clients VALUES(?,?,?)", (c["id"], c["firm_id"], c["name"]))
        for m in seed_data["matters"]:
            db.execute("INSERT INTO matters VALUES(?,?,?,?)", (m["id"], m["firm_id"], m["name"], m["client_id"]))
        for m in seed_data["matter_memberships"]:
            db.execute("INSERT INTO memberships VALUES(?,?,?)", (m["user_id"], m["matter_id"], m["role"]))
        for s in manifest["logical_source_revisions"]:
            if s["source_revision"] != 1:
                continue   # the later agreement is imported later, on purpose
            path = SAMPLE / s["files"][0]["path"]
            doc_id = uuid.uuid4().hex
            (DATA / doc_id).write_bytes(cipher().encrypt(path.read_bytes()))
            db.execute("INSERT INTO documents VALUES(?,?,?,?,NULL,NULL)", (doc_id, s["matter_id"], path.name, doc_id))
    db.close()

if __name__ == "__main__":
    seed()
    print("Reset done. All passwords:", PASSWORD)
