import secrets, time
from fastapi import Depends, FastAPI, HTTPException
from pydantic import BaseModel
from auth import current_user, get_db, hash_password, token_hash
import ai
import editor
import firms
import flow
import live
import workspace

app = FastAPI()
app.include_router(editor.router)
app.include_router(live.router)
app.include_router(flow.router)
app.include_router(ai.router)
app.include_router(firms.router)
app.include_router(workspace.router)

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
        "SELECT c.id, c.name, m.role, k.name AS client FROM memberships m JOIN matters c ON c.id=m.matter_id JOIN clients k ON k.id=c.client_id "
        "WHERE m.user_id=? AND c.firm_id=?", (user["id"], user["firm_id"]))
    return [dict(r) for r in rows]

