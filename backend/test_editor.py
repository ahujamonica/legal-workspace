from test_access import client, login, fresh, MAYA, NISHA
from word import import_docx

M = "/api/matters/A-ACQ-001"

def find(h, start):
    return next(d["id"] for d in client.get(M, headers=h).json()["documents"] if d["name"].startswith(start))

def test_word_round_trip_keeps_structure_and_hindi():
    h = login(NISHA)
    url = f"/api/documents/{find(h, '03')}"
    before = client.get(url + "/draft", headers=h).json()["blocks"]
    after = import_docx(client.get(url + "/export", headers=h).content)
    strip = lambda blocks: [(b["type"], b["text"]) for b in blocks]
    assert strip(before) == strip(after)
    assert {"bullet", "number", "h2"} <= {b["type"] for b in after}

def test_deleted_paragraph_keeps_comment():
    h = login(NISHA)
    url = f"/api/documents/{find(h, '01')}"
    blocks = client.get(url + "/draft", headers=h).json()["blocks"]
    client.post(url + "/comments", headers=h, json={"block_id": blocks[-1]["id"], "quote": "", "text": "check"})
    body = {"save_id": "s1", "base_ref": "v:1", "blocks": blocks[:-1]}
    assert client.put(url + "/draft", headers=h, json=body).status_code == 200
    assert client.get(url + "/draft", headers=h).json()["comments"][0]["state"] == "location unresolved"

def test_review_table_conflicts_and_unknown():
    rows = client.get(M + "/review", headers=login(MAYA)).json()
    for r in rows:
        print(r["field"], r["status"], [(v["doc"][:2], v["value"]) for v in r["values"]])
    status = {r["field"]: r["status"] for r in rows}
    assert status["Effective date"].startswith("Different")
    assert status["Liability cap"].startswith("Different")
    assert status["Notice period"] == "Unknown"

def test_first_version_can_be_created_twice():
    from db import connect
    from editor import create_first_version
    h = login(NISHA)
    doc_id = find(h, "01")
    db = connect()
    doc = db.execute("SELECT * FROM documents WHERE id=?", (doc_id,)).fetchone()
    with db:
        create_first_version(db, doc)
        create_first_version(db, doc)
    assert db.execute("SELECT COUNT(*) FROM revisions WHERE doc_id=?", (doc_id,)).fetchone()[0] == 1
    db.close()
