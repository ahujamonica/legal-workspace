from test_access import client, login, doc_id, fresh, MAYA, NISHA, LEENA

M = "/api/matters/A-ACQ-001"
KABIR = "kabir@reviewer.example"

def test_invitation_works_once_and_expires():
    maya = login(MAYA)
    token = client.post(M + "/invitations", headers=maya, json={"email": "new@x.example"}).json()["token"]
    body = {"token": token, "name": "New", "password": "Secret@123"}
    assert client.post("/api/invitations/accept", json=body).status_code == 200
    assert client.post("/api/invitations/accept", json=body).status_code == 400
    old = client.post(M + "/invitations", headers=maya, json={"email": "b@x.example", "hours": 1e-9}).json()["token"]
    assert client.post("/api/invitations/accept", json={**body, "token": old}).status_code == 400

def test_upload_rules():
    bad = {"file": ("a.pdf", b"not a pdf")}
    assert client.post(M + "/upload", headers=login(NISHA), files=bad).status_code == 400
    assert client.post(M + "/upload", headers=login(KABIR), files=bad).status_code == 403

def test_search_hindi_and_private_preview():
    maya = login(MAYA)
    found = client.get(M, headers=maya, params={"q": "सूचना"}).json()["documents"]
    assert [d["name"] for d in found] == ["03_bilingual_client_note.docx"]
    assert client.get(f"/api/documents/{found[0]['id']}/preview", headers=login(LEENA)).status_code == 404

def test_folder_cannot_contain_itself():
    h = login(NISHA)
    client.post(M + "/folders", headers=h, json={"name": "A"})
    a = client.get(M, headers=h).json()["folders"][0]["id"]
    assert client.patch(f"/api/folders/{a}", headers=h, json={"parent_id": a}).status_code == 400

def test_role_change_applies_to_old_login():
    nisha = login(NISHA)
    client.patch(M + "/members/A-EDITOR-2", headers=login(MAYA), json={"role": "invited_reviewer"})
    assert client.post(M + "/folders", headers=nisha, json={"name": "A"}).status_code == 403
