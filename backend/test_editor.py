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

def test_stale_save_refused_and_deleted_comment_kept():
    h = login(NISHA)
    url = f"/api/documents/{find(h, '01')}"
    blocks = client.get(url + "/draft", headers=h).json()["blocks"]
    client.post(url + "/comments", headers=h, json={"block_id": blocks[-1]["id"], "quote": "", "text": "check"})
    body = {"base_version": 1, "blocks": blocks[:-1]}
    assert client.put(url + "/draft", headers=h, json=body).status_code == 200
    assert client.put(url + "/draft", headers=h, json=body).status_code == 409
    assert client.get(url + "/draft", headers=h).json()["comments"][0]["state"] == "location unresolved"

def test_review_table_conflicts_and_unknown():
    rows = client.get(M + "/review", headers=login(MAYA)).json()
    for r in rows:
        print(r["field"], r["status"], [(v["doc"][:2], v["value"]) for v in r["values"]])
    status = {r["field"]: r["status"] for r in rows}
    assert status["Effective date"].startswith("Different")
    assert status["Liability cap"].startswith("Different")
    assert status["Notice period"] == "Unknown"
