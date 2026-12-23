"""Everything inside a case. Every route calls require_access first.
partner: everything. editor: manage files. invited_reviewer: read only."""
import io, secrets, time, uuid, zipfile
from urllib.parse import quote
import docx, pdfplumber
from fastapi import APIRouter, Depends, HTTPException, Response, UploadFile
from pydantic import BaseModel
from auth import current_user, get_db, hash_password, require_access, token_hash
from db import DATA, cipher

router = APIRouter(prefix="/api")
MAX_BYTES = 5 * 1024 * 1024

def fail(message, code=400):
    raise HTTPException(code, message)

def log(db, user, matter_id, action):
    db.execute("INSERT INTO activity(user_id, matter_id, action) VALUES(?,?,?)", (user["id"], matter_id, action))

def require_role(db, user, matter_id, *roles):
    if require_access(db, user, matter_id) not in roles:
        fail("Your role does not allow this", 403)

def get_item(db, user, table, item_id):
    """Load a document or folder, only if the user may see its case."""
    row = db.execute(f"SELECT * FROM {table} WHERE id=?", (item_id,)).fetchone()
    if not row:
        fail("Not found", 404)
    require_access(db, user, row["matter_id"])
    return row

def check_folder(db, matter_id, folder_id):
    if folder_id and not db.execute("SELECT 1 FROM folders WHERE id=? AND matter_id=?", (folder_id, matter_id)).fetchone():
        fail("Folder not found", 404)

def clean(name):
    name = "".join(c for c in name if c.isprintable() and c not in '/\\"').strip()
    return name[:120] or fail("Enter a valid name")

def read(doc):
    return cipher().decrypt((DATA / doc["blob"]).read_bytes())

def text_of(name, data):
    if name.lower().endswith(".pdf"):
        with pdfplumber.open(io.BytesIO(data)) as pdf:
            return "\n".join(page.extract_text() or "" for page in pdf.pages)
    return "\n".join(p.text for p in docx.Document(io.BytesIO(data)).paragraphs)

@router.get("/matters/{matter_id}")
def matter(matter_id: str, q: str = "", user=Depends(current_user), db=Depends(get_db)):
    role = require_access(db, user, matter_id)
    rows = lambda sql: [dict(r) for r in db.execute(sql, (matter_id,))]
    docs = rows("SELECT * FROM documents WHERE matter_id=? ORDER BY name")
    if q:  # decrypted in memory, so no readable search index is stored
        q = q.casefold()
        docs = [d for d in docs if q in d["name"].casefold() or q in text_of(d["name"], read(d)).casefold()]
    return {
        "role": role,
        "documents": [{k: d[k] for k in ("id", "name", "folder_id", "matter_id")} for d in docs],
        "folders": rows("SELECT id, parent_id, name FROM folders WHERE matter_id=? ORDER BY name"),
        "team": rows("SELECT u.id, u.name, m.role FROM memberships m JOIN users u ON u.id=m.user_id WHERE m.matter_id=?"),
        "branches": rows("SELECT b.name, d.name AS document FROM branches b JOIN documents d ON d.id=b.doc_id WHERE d.matter_id=?"),
        "reviews": rows("SELECT r.id, r.state, d.name AS document FROM reviews r JOIN documents d ON d.id=r.doc_id WHERE d.matter_id=?"),
        "activity": rows("SELECT a.at, u.name, a.action FROM activity a JOIN users u ON u.id=a.user_id WHERE a.matter_id=? ORDER BY a.rowid DESC LIMIT 8"),
    }

@router.post("/matters/{matter_id}/upload")
def upload(matter_id: str, file: UploadFile, folder_id: str = "", user=Depends(current_user), db=Depends(get_db), replaces: str = ""):
    require_role(db, user, matter_id, "partner", "editor")
    check_folder(db, matter_id, folder_id)
    if replaces and get_item(db, user, "documents", replaces)["matter_id"] != matter_id:
        fail("Not found", 404)
    name, data = clean(file.filename), file.file.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        fail("File is larger than 5 MB")
    try:  # check the content, not only the extension
        if name.lower().endswith(".pdf"):
            ok = data.startswith(b"%PDF")
        else:
            ok = name.lower().endswith(".docx") and "word/document.xml" in zipfile.ZipFile(io.BytesIO(data)).namelist()
        if ok:
            text_of(name, data)
    except Exception:
        ok = False
    if not ok:
        fail("Only valid PDF or DOCX files are allowed")
    doc_id = uuid.uuid4().hex
    (DATA / doc_id).write_bytes(cipher().encrypt(data))
    with db:
        db.execute("INSERT INTO documents VALUES(?,?,?,?,?,?)", (doc_id, matter_id, name, doc_id, folder_id or None, replaces or None))
        log(db, user, matter_id, f"uploaded document {doc_id[:6]}")
    return {"id": doc_id}

@router.get("/documents/{doc_id}/download")
def download(doc_id: str, user=Depends(current_user), db=Depends(get_db)):
    doc = get_item(db, user, "documents", doc_id)
    return Response(read(doc), media_type="application/pdf" if doc["name"].lower().endswith(".pdf") else "application/octet-stream",
                    headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(doc['name'])}", "Cache-Control": "no-store"})

@router.get("/documents/{doc_id}/preview")
def preview(doc_id: str, user=Depends(current_user), db=Depends(get_db)):
    doc = get_item(db, user, "documents", doc_id)
    return {"text": text_of(doc["name"], read(doc))}

class Folder(BaseModel):
    name: str
    parent_id: str = ""

@router.post("/matters/{matter_id}/folders")
def new_folder(matter_id: str, body: Folder, user=Depends(current_user), db=Depends(get_db)):
    require_role(db, user, matter_id, "partner", "editor")
    check_folder(db, matter_id, body.parent_id)
    with db:
        db.execute("INSERT INTO folders VALUES(?,?,?,?)", (uuid.uuid4().hex, matter_id, body.parent_id or None, clean(body.name)))
        log(db, user, matter_id, "created a folder")
    return {"ok": True}

class Change(BaseModel):
    name: str | None = None
    parent_id: str | None = None  # "" means the top level

@router.patch("/{kind}/{item_id}")
def change(kind: str, item_id: str, body: Change, user=Depends(current_user), db=Depends(get_db)):
    """Rename or move a document or a folder."""
    if kind not in ("documents", "folders"):
        fail("Not found", 404)
    item = get_item(db, user, kind, item_id)
    require_role(db, user, item["matter_id"], "partner", "editor")
    with db:
        if body.name is not None:
            db.execute(f"UPDATE {kind} SET name=? WHERE id=?", (clean(body.name), item_id))
            # the file type must not change on rename
            if kind == "documents" and not clean(body.name).lower().endswith(item["name"].lower().rsplit(".", 1)[1]):
                fail("Keep the same file extension")
        if body.parent_id is not None:
            check_folder(db, item["matter_id"], body.parent_id)
            parent = body.parent_id
            while kind == "folders" and parent:  # no folder inside itself
                if parent == item_id:
                    fail("A folder cannot be moved inside itself")
                parent = db.execute("SELECT parent_id FROM folders WHERE id=?", (parent,)).fetchone()[0]
            column = "folder_id" if kind == "documents" else "parent_id"
            db.execute(f"UPDATE {kind} SET {column}=? WHERE id=?", (body.parent_id or None, item_id))
        log(db, user, item["matter_id"], f"changed {kind[:-1]} {item_id[:6]}")
    return {"ok": True}

class Member(BaseModel):
    role: str

def manage_member(db, user, matter_id, user_id):
    require_role(db, user, matter_id, "partner")
    if user_id == user["id"]:
        fail("You cannot change your own access")

@router.patch("/matters/{matter_id}/members/{user_id}")
def change_role(matter_id: str, user_id: str, body: Member, user=Depends(current_user), db=Depends(get_db)):
    manage_member(db, user, matter_id, user_id)
    if body.role not in ("editor", "invited_reviewer"):
        fail("Unknown role")
    with db:
        db.execute("UPDATE memberships SET role=? WHERE user_id=? AND matter_id=?", (body.role, user_id, matter_id))
        log(db, user, matter_id, f"made {user_id} {body.role}")
    return {"ok": True}

@router.delete("/matters/{matter_id}/members/{user_id}")
def remove_member(matter_id: str, user_id: str, user=Depends(current_user), db=Depends(get_db)):
    manage_member(db, user, matter_id, user_id)
    with db:
        db.execute("DELETE FROM memberships WHERE user_id=? AND matter_id=?", (user_id, matter_id))
        db.execute("UPDATE invitations SET used=1 WHERE matter_id=? AND email=(SELECT email FROM users WHERE id=?)", (matter_id, user_id))
        log(db, user, matter_id, f"removed {user_id}")
    return {"ok": True}

class Invite(BaseModel):
    email: str
    role: str = "invited_reviewer"
    hours: float = 48

@router.post("/matters/{matter_id}/invitations")
def invite(matter_id: str, body: Invite, user=Depends(current_user), db=Depends(get_db)):
    require_role(db, user, matter_id, "partner")
    if body.role not in ("editor", "invited_reviewer") or not 0 < body.hours <= 168:
        fail("Invalid role or expiry")
    token = secrets.token_urlsafe(32)
    with db:
        db.execute("INSERT INTO invitations VALUES(?,?,?,?,?,0)",
                   (token_hash(token), matter_id, body.email.strip().lower(), body.role, time.time() + body.hours * 3600))
        log(db, user, matter_id, "created an invitation")
    return {"token": token}

class Accept(BaseModel):
    token: str
    name: str
    password: str

@router.post("/invitations/accept")
def accept(body: Accept, db=Depends(get_db)):
    h = token_hash(body.token)
    with db:  # one transaction: if anything fails, the link stays unused
        claimed = db.execute("UPDATE invitations SET used=1 WHERE token_hash=? AND used=0 AND expires>?", (h, time.time()))
        if claimed.rowcount != 1:
            fail("This invitation is invalid, used or expired")
        inv = db.execute("SELECT i.*, c.firm_id FROM invitations i JOIN matters c ON c.id=i.matter_id WHERE token_hash=?", (h,)).fetchone()
        user = db.execute("SELECT * FROM users WHERE email=?", (inv["email"],)).fetchone()
        if user:
            if user["firm_id"] != inv["firm_id"] or not secrets.compare_digest(user["pw"], hash_password(body.password, user["salt"])):
                fail("Cannot accept with these details")
            user_id = user["id"]
        else:
            if len(body.password) < 8:
                fail("Password needs at least 8 characters")
            user_id, salt = uuid.uuid4().hex, secrets.token_bytes(16)
            db.execute("INSERT INTO users VALUES(?,?,?,?,?,?)",
                       (user_id, inv["firm_id"], clean(body.name), inv["email"], salt, hash_password(body.password, salt)))
        db.execute("INSERT OR IGNORE INTO memberships VALUES(?,?,?)", (user_id, inv["matter_id"], inv["role"]))
        log(db, {"id": user_id}, inv["matter_id"], "accepted an invitation")
    return {"email": inv["email"]}
