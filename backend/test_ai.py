import os
os.environ["AI_DELAY"] = "0"
from test_access import client, login, fresh, MAYA
from test_editor import find, M
from test_live import edit, save, ARJUN, NISHA

def ask(behaviour="normal", h=None):
    h = h or login(ARJUN)
    doc = f"/api/documents/{find(h, '01')}"
    blocks = client.get(doc + "/draft", headers=h).json()["blocks"]
    client.post(doc + "/ai", headers=h, json={"block_id": blocks[0]["id"], "start": 0, "end": 5, "behaviour": behaviour})
    return h, doc, blocks

def act(h, action, **more):
    return client.post("/api/ai/1", headers=h, json={"action": action, **more})

def state(h, doc):
    return client.get(doc + "/ai", headers=h).json()[0]

def version(h, doc):
    return client.get(doc + "/draft", headers=h).json()["version"]

def test_accept_once_and_undo():
    h, doc, _ = ask()
    assert [act(h, "accept").status_code, act(h, "accept").status_code] == [200, 200]
    assert version(h, doc) == 2
    assert act(h, "undo").status_code == 200

def test_late_reply_cannot_overwrite_newer_text():
    h, doc, blocks = ask("hold")
    save(h, doc + "/draft", blocks, edit(blocks, 0, "newer text"), "s")
    act(h, "deliver", attempt=1)
    assert act(h, "accept").status_code == 409
    assert client.get(doc + "/draft", headers=h).json()["blocks"][0]["text"] == "newer text"

def test_cancelled_and_old_attempt_ignored():
    h, doc, _ = ask("hold")
    act(h, "cancel")
    assert "cancelled" in act(h, "deliver", attempt=1).json()["message"]
    act(h, "retry", text="hold")
    assert "old attempt" in act(h, "deliver", attempt=1).json()["message"]
    assert state(h, doc)["status"] in ("queued", "running")

def test_failure_then_retry():
    h, doc, _ = ask("fail")
    assert state(h, doc)["status"] == "failed"
    act(h, "retry")
    assert state(h, doc)["status"] == "waiting for review"

def test_changed_context_blocks_accept():
    h, doc, _ = ask()
    client.post(M + "/context", headers=h, json={"text": "Keep the amount"})
    assert state(h, doc)["stale"]
    assert act(h, "accept").status_code == 409

def test_removed_access():
    h, doc, _ = ask("hold", login(NISHA))
    maya = login(MAYA)
    client.delete(M + "/members/A-EDITOR-2", headers=maya)
    assert act(h, "deliver", attempt=1).status_code == 404
    assert version(maya, doc) == 1

def test_disabled_service_is_blocked():
    client.post(M + "/services/demo?enabled=false", headers=login(MAYA))
    h, doc, _ = ask()
    assert client.get(doc + "/ai", headers=h).json() == []
