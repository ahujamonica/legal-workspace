"""Register a new firm, and let a partner open a case for a client."""
import secrets, uuid
from fastapi import APIRouter, Depends
from pydantic import BaseModel
from auth import current_user, get_db, hash_password
from workspace import clean, fail, log

router = APIRouter(prefix="/api")

class Firm(BaseModel):
    firm: str
    name: str
    email: str
    password: str

@router.post("/firms")
def register(body: Firm, db=Depends(get_db)):
    email = body.email.strip().lower()
    if len(body.password) < 8 or "@" not in email:
        fail("Use a valid email and a password of at least 8 characters")
    firm_id, salt = uuid.uuid4().hex, secrets.token_bytes(16)
    with db:
        db.execute("BEGIN IMMEDIATE")
        if db.execute("SELECT 1 FROM users WHERE email=?", (email,)).fetchone():
            fail("This email is already registered")
        db.execute("INSERT INTO firms VALUES(?,?)", (firm_id, clean(body.firm)))
        db.execute("INSERT INTO users VALUES(?,?,?,?,?,?)",
                   (uuid.uuid4().hex, firm_id, clean(body.name), email, salt, hash_password(body.password, salt)))
    return {"ok": True}

class Case(BaseModel):
    client: str
    name: str

@router.post("/matters")
def new_case(body: Case, user=Depends(current_user), db=Depends(get_db)):
    # A partner of some case, or the first person of a brand new firm
    partner = db.execute("SELECT 1 FROM memberships WHERE user_id=? AND role='partner'", (user["id"],)).fetchone()
    has_cases = db.execute("SELECT 1 FROM matters WHERE firm_id=?", (user["firm_id"],)).fetchone()
    if has_cases and not partner:
        fail("Only a partner can open a case", 403)
    matter_id, client = uuid.uuid4().hex, clean(body.client)
    with db:
        row = db.execute("SELECT id FROM clients WHERE firm_id=? AND name=?", (user["firm_id"], client)).fetchone()
        client_id = row["id"] if row else uuid.uuid4().hex
        if not row:
            db.execute("INSERT INTO clients VALUES(?,?,?)", (client_id, user["firm_id"], client))
        db.execute("INSERT INTO matters VALUES(?,?,?,?)", (matter_id, user["firm_id"], clean(body.name), client_id))
        db.execute("INSERT INTO memberships VALUES(?,?,'partner')", (user["id"], matter_id))
        log(db, user, matter_id, "opened the case")
    return {"id": matter_id}
