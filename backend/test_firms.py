from test_access import client, fresh, PASSWORD

def test_new_firm_is_isolated():
    who = {"firm": "New LLP", "name": "Asha", "email": "asha@new.example", "password": PASSWORD}
    assert client.post("/api/firms", json=who).status_code == 200
    token = client.post("/api/login", json=who).json()["token"]
    h = {"Authorization": "Bearer " + token}
    assert client.post("/api/matters", headers=h, json={"client": "Acme", "name": "Lease"}).status_code == 200
    assert [m["client"] for m in client.get("/api/matters", headers=h).json()] == ["Acme"]
    assert client.get("/api/matters/A-ACQ-001", headers=h).status_code == 404
