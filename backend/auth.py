"""Login, and the ONE place where case permission is decided."""
import hashlib, secrets, time
from fastapi import Depends, Header, HTTPException
from db import connect

def hash_password(password, salt):
    return hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1)

def token_hash(token):
    return hashlib.sha256(token.encode()).hexdigest()

def get_db():
    con = connect()
    try:
        yield con
    finally:
        con.close()

def current_user(authorization: str = Header(""), db=Depends(get_db)):
    token = authorization.removeprefix("Bearer ")
    user = db.execute(
        "SELECT u.* FROM sessions s JOIN users u ON u.id=s.user_id WHERE s.token_hash=? AND s.expires>?",
        (token_hash(token), time.time())).fetchone()
    if not user:
        raise HTTPException(401, "Please log in")
    return user

def require_access(db, user, matter_id):
    """Read from the database on every request, so removal works immediately.
    404 (not 403) so outsiders cannot learn that something exists."""
    row = db.execute(
        "SELECT m.role FROM memberships m JOIN matters c ON c.id=m.matter_id "
        "WHERE m.user_id=? AND m.matter_id=? AND c.firm_id=?",
        (user["id"], matter_id, user["firm_id"])).fetchone()
    if not row:
        raise HTTPException(404, "Not found")
    return row["role"]
