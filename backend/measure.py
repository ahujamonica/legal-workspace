"""Time from Arjun's save to Nisha being told. Start the server first; run seed.py afterwards."""
import json, time, uuid, httpx
from websockets.sync.client import connect

API = "http://127.0.0.1:8000/api"

def login(email):
    r = httpx.post(API + "/login", json={"email": email, "password": "Demo@1234"}).json()
    return r["token"], {"Authorization": "Bearer " + r["token"]}

_, arjun = login("arjun@mehtarao.example")
token, nisha = login("nisha@mehtarao.example")
docs = httpx.get(API + "/matters/A-ACQ-001", headers=arjun).json()["documents"]
doc = next(d["id"] for d in docs if d["name"].startswith("01"))
url = f"{API}/documents/{doc}/draft"
start = httpx.get(url, headers=arjun).json()

with connect(f"ws://127.0.0.1:8000/api/ws/{doc}") as ws:
    ws.send(token)
    ws.recv()
    blocks = [dict(b) for b in start["blocks"]]
    blocks[0]["text"] += " ."
    began = time.perf_counter()
    httpx.put(url, headers=arjun, json={"save_id": str(uuid.uuid4()), "base_ref": f"v:{start['version']}", "blocks": blocks})
    while json.loads(ws.recv())["version"] == start["version"]:
        pass
    print(f"Save to other user: {(time.perf_counter() - began) * 1000:.0f} ms (autosave adds 800 ms of waiting after typing stops)")
