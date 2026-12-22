from test_access import client, login, fresh, MAYA, NISHA
from test_editor import find, M

ARJUN = "arjun@mehtarao.example"

def open_doc():
    a, n = login(ARJUN), login(NISHA)
    url = f"/api/documents/{find(a, '01')}/draft"
    return a, n, url, client.get(url, headers=a).json()["blocks"]

def edit(blocks, i, text):
    return [{**b, "text": text} if j == i else b for j, b in enumerate(blocks)]

def save(h, url, base, blocks, save_id):
    return client.put(url, headers=h, json={"save_id": save_id, "base_blocks": base, "blocks": blocks})

def test_different_paragraphs_merge_same_paragraph_conflicts():
    a, n, url, start = open_doc()
    save(a, url, start, edit(start, 0, "Arjun"), "1")
    merged = save(n, url, start, edit(start, 1, "Nisha"), "2").json()
    assert [b["text"] for b in merged["blocks"][:2]] == ["Arjun", "Nisha"]
    clash = save(n, url, start, edit(start, 0, "Nisha too"), "3").json()
    assert clash["conflicts"][0]["mine"]["text"] == "Nisha too"
    assert clash["conflicts"][0]["theirs"]["text"] == "Arjun"

def test_retry_is_applied_once():
    a, _, url, start = open_doc()
    first = save(a, url, start, edit(start, 0, "once"), "x").json()
    again = save(a, url, start, edit(start, 0, "once"), "x").json()
    assert first["version"] == again["version"] == 2

def test_removed_user_cannot_save():
    _, n, url, start = open_doc()
    client.delete(M + "/members/A-EDITOR-2", headers=login(MAYA))
    assert save(n, url, start, edit(start, 0, "late"), "z").status_code == 404
