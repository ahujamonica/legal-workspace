import os, tempfile
os.environ["DATA_DIR"] = tempfile.mkdtemp() + "/data"
import pytest
from fastapi.testclient import TestClient
from main import app
from seed import seed, PASSWORD

client = TestClient(app)

@pytest.fixture(autouse=True)
def fresh():
    seed()

def login(email):
    r = client.post("/api/login", json={"email": email, "password": PASSWORD})
    return {"Authorization": "Bearer " + r.json()["token"]}

MAYA, NISHA = "maya@mehtarao.example", "nisha@mehtarao.example"
LEENA = "leena@iyermenon.example"

def doc_id(headers, matter):
    return client.get(f"/api/matters/{matter}", headers=headers).json()["documents"][0]["id"]

@pytest.mark.parametrize("owner,outsider,matter", [
    (MAYA, NISHA, "A-RESTRICTED-002"),
    (LEENA, MAYA, "B-MATTER-001"),
    (MAYA, LEENA, "A-ACQ-001"),
])
def test_allowed_and_blocked(owner, outsider, matter):
    good, bad = login(owner), login(outsider)
    d = doc_id(good, matter)
    assert client.get(f"/api/documents/{d}/download", headers=good).status_code == 200
    assert client.get(f"/api/documents/{d}/download", headers=bad).status_code == 404
    assert client.get(f"/api/matters/{matter}?q=a", headers=bad).status_code == 404

def test_removal_blocks_old_login():
    maya, nisha = login(MAYA), login(NISHA)
    assert client.get("/api/matters/A-ACQ-001", headers=nisha).status_code == 200
    assert client.delete("/api/matters/A-ACQ-001/members/A-EDITOR-2", headers=maya).status_code == 200
    assert client.get("/api/matters/A-ACQ-001", headers=nisha).status_code == 404

def test_editor_cannot_remove():
    r = client.delete("/api/matters/A-ACQ-001/members/A-REVIEWER", headers=login(NISHA))
    assert r.status_code == 403
