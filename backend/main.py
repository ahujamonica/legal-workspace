import secrets, time
from fastapi import Depends, FastAPI, HTTPException, Response
from pydantic import BaseModel
from auth import current_user, get_db, hash_password, require_access, token_hash
from db import cipher

app = FastAPI()

class Login(BaseModel):
    email: str
    password: str

@app.post("/api/login")
def login(body: Login, db=Depends(get_db)):
    user = db.execute("SELECT * FROM users WHERE email=?", (body.email,)).fetchone()
    if not user or not secrets.compare_digest(user["pw"], hash_password(body.password, user["salt"])):
        raise HTTPException(401, "Wrong email or password")
    token = secrets.token_urlsafe(32)
    with db:
        db.execute("INSERT INTO sessions VALUES(?,?,?)", (token_hash(token), user["id"], time.time() + 8 * 3600))
    return {"token": token, "name": user["name"]}

@app.get("/api/matters")
def matters(user=Depends(current_user), db=Depends(get_db)):
    rows = db.execute(
        "SELECT c.id, c.name, m.role FROM memberships m JOIN matters c ON c.id=m.matter_id "
        "WHERE m.user_id=? AND c.firm_id=?", (user["id"], user["firm_id"]))
    return [dict(r) for r in rows]

@app.get("/api/matters/{matter_id}")
def matter(matter_id: str, q: str = "", user=Depends(current_user), db=Depends(get_db)):
    role = require_access(db, user, matter_id)
    docs = db.execute("SELECT id, name FROM documents WHERE matter_id=? AND instr(lower(name), lower(?))>0 OR (matter_id=? AND ?='') ORDER BY name",
                      (matter_id, q, matter_id, q))
    team = db.execute("SELECT u.id, u.name, m.role FROM memberships m JOIN users u ON u.id=m.user_id WHERE m.matter_id=?", (matter_id,))
    return {"role": role, "documents": [dict(r) for r in docs], "team": [dict(r) for r in team]}

@app.get("/api/documents/{doc_id}/download")
def download(doc_id: str, user=Depends(current_user), db=Depends(get_db)):
    doc = db.execute("SELECT * FROM documents WHERE id=?", (doc_id,)).fetchone()
    if not doc:
        raise HTTPException(404, "Not found")
    require_access(db, user, doc["matter_id"])
    data = cipher().decrypt((cipher_path(doc["blob"])).read_bytes())
    return Response(data, media_type="application/octet-stream", headers={
        "Content-Disposition": f'attachment; filename="{doc["name"]}"', "Cache-Control": "no-store"})

def cipher_path(blob):
    from db import DATA
    return DATA / blob

@app.delete("/api/matters/{matter_id}/members/{user_id}")
def remove_member(matter_id: str, user_id: str, user=Depends(current_user), db=Depends(get_db)):
    if require_access(db, user, matter_id) != "partner":
        raise HTTPException(403, "Only a partner can remove members")
    if user_id == user["id"]:
        raise HTTPException(400, "You cannot remove yourself")
    with db:
        db.execute("DELETE FROM memberships WHERE user_id=? AND matter_id=?", (user_id, matter_id))
        db.execute("INSERT INTO activity(user_id, matter_id, action) VALUES(?,?,?)",
                   (user["id"], matter_id, f"removed {user_id}"))
    return {"ok": True}
