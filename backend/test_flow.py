import pytest, flow
from test_access import client, login, fresh, MAYA
from test_editor import find
from test_live import edit, save, ARJUN

def setup():
    a, maya = login(ARJUN), login(MAYA)
    doc = f"/api/documents/{find(a, '01')}"
    start = client.get(doc + "/draft", headers=a).json()["blocks"]
    b = client.post(doc + "/branches", headers=a, json={"version": 1, "name": "arjun"}).json()["id"]
    save(a, f"{doc}/draft?branch={b}", start, edit(start, 0, "branch wording"), "1")
    save(a, doc + "/draft", start, edit(start, 0, "main wording"), "2")
    client.post(doc + "/reviews", headers=a, json={"source": b})
    client.post("/api/reviews/1", headers=a, json={"action": "submit"})
    client.post("/api/reviews/1", headers=a, json={"action": "resolve", "conflict": start[0]["id"], "pick": "source", "note": "agreed"})
    return a, maya, doc, b

def preview(h):
    return client.get("/api/reviews/1", headers=h).json()["preview"]

def do(h, action, hash):
    return client.post("/api/reviews/1", headers=h, json={"action": action, "hash": hash}).status_code

def test_only_partner_approves_and_changes_cancel_approval():
    a, maya, doc, b = setup()
    old = preview(maya)["hash"]
    assert do(a, "approve", old) == 403
    assert do(maya, "approve", old) == 200
    now = client.get(doc + "/draft", headers=a).json()
    client.put(doc + "/draft", headers=a, json={"save_id": "3", "base_ref": f"v:{now['version']}", "blocks": edit(now["blocks"], 1, "later edit")})
    assert do(maya, "merge", old) == 409

def test_merge_once_then_new_start_version():
    a, maya, doc, b = setup()
    h = preview(maya)["hash"]
    assert [do(maya, x, h) for x in ("approve", "approve", "merge", "merge")] == [200] * 4
    assert client.get(doc + "/draft", headers=a).json()["version"] == 3
    client.post(doc + "/reviews", headers=a, json={"source": b})
    again = client.get("/api/reviews/2", headers=a).json()["preview"]
    assert again["start"] == f"{b}:2" and not again["conflicts"]

def test_interrupted_merge_saves_nothing(monkeypatch):
    a, maya, doc, _ = setup()
    h = preview(maya)["hash"]
    do(maya, "approve", h)
    def crash(name):
        raise RuntimeError("stopped")
    monkeypatch.setattr(flow.os, "getenv", crash)
    with pytest.raises(RuntimeError):
        do(maya, "merge", h)
    monkeypatch.undo()
    assert client.get(doc + "/draft", headers=a).json()["version"] == 2
    assert client.get("/api/reviews/1", headers=a).json()["state"] == "Approved"
