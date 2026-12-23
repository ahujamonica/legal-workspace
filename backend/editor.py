"""Drafts, comments and the review table. Uploaded originals are never modified."""
import json, re
from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel
from auth import current_user, get_db, require_access
from db import cipher
from merge import merge
from word import STYLES, export_docx, import_docx
from workspace import fail, get_item, log, read, require_role, text_of

router = APIRouter(prefix="/api")
seal = lambda value: cipher().encrypt(json.dumps(value).encode())
unseal = lambda blob: json.loads(cipher().decrypt(blob))

def doc_key(db, doc, branch):
    """Drafts, revisions and comments are stored under the document ID (main) or a branch ID."""
    if not branch:
        return doc["id"]
    if not db.execute("SELECT 1 FROM branches WHERE id=? AND doc_id=?", (branch, doc["id"])).fetchone():
        fail("Branch not found", 404)
    return branch

def write_version(db, key, version, sealed, user_id, note, parents):
    db.execute("INSERT OR REPLACE INTO drafts VALUES(?,?,?)", (key, version, sealed))
    db.execute("INSERT INTO revisions(doc_id, version, body, user_id, note, parents) VALUES(?,?,?,?,?,?)",
               (key, version, sealed, user_id, note, json.dumps(parents)))

def create_first_version(db, doc):
    """Safe to call twice: two requests can open a new document at the same moment."""
    body = seal(import_docx(read(doc)))
    db.execute("INSERT OR IGNORE INTO drafts VALUES(?,1,?)", (doc["id"], body))
    db.execute("INSERT OR IGNORE INTO revisions(doc_id, version, body, note, parents) VALUES(?,1,?,'imported original','[]')", (doc["id"], body))

def load_draft(db, doc, key=None):
    if not doc["name"].lower().endswith(".docx"):
        fail("Only Word documents can be edited")
    key = key or doc["id"]
    row = db.execute("SELECT * FROM drafts WHERE doc_id=?", (key,)).fetchone()
    if not row:  # first open of main: version 1 comes from the original
        with db:
            create_first_version(db, doc)
        return load_draft(db, doc)
    return row["version"], unseal(row["body"])

@router.get("/documents/{doc_id}/draft")
def get_draft(doc_id: str, branch: str = "", user=Depends(current_user), db=Depends(get_db)):
    doc = get_item(db, user, "documents", doc_id)
    key = doc_key(db, doc, branch)
    version, blocks = load_draft(db, doc, key)
    by_id = {b["id"]: b for b in blocks}
    comments = []
    for c in db.execute("SELECT c.*, u.name FROM comments c JOIN users u ON u.id=c.user_id WHERE doc_id=?", (key,)):
        note, block = unseal(c["body"]), by_id.get(c["block_id"])
        # Attached by paragraph ID, never by position, so it cannot jump to other text.
        state = "location unresolved" if not block else "text changed, check again" if note["quote"] not in block["text"] else "attached"
        comments.append({"id": c["id"], "block_id": c["block_id"], "version": c["version"], "by": c["name"],
                         "resolved": bool(c["resolved"]), "state": state, **note})
    return {"version": version, "blocks": blocks, "comments": comments}

class Block(BaseModel):
    id: str
    type: str
    text: str

class Save(BaseModel):
    save_id: str            # the same ID is sent again on a retry
    base_ref: str           # "v:3" (saved version) or "s:ID" (my earlier save)
    note: str = ""
    blocks: list[Block]

@router.put("/documents/{doc_id}/draft")
def save_draft(doc_id: str, body: Save, branch: str = "", user=Depends(current_user), db=Depends(get_db)):
    doc = get_item(db, user, "documents", doc_id)
    require_role(db, user, doc["matter_id"], "partner", "editor")  # checked on every retry too
    load_draft(db, doc)
    key = doc_key(db, doc, branch)
    mine = [b.model_dump() for b in body.blocks]
    if len({b["id"] for b in mine}) != len(mine) or any(b["type"] not in STYLES for b in mine):
        fail("Invalid document")
    with db:
        db.execute("BEGIN IMMEDIATE")  # one writer at a time; all writes succeed or none
        version, current = load_draft(db, doc, key)
        reply = {"version": version, "blocks": current, "current": current, "conflicts": []}
        if db.execute("SELECT 1 FROM saves WHERE save_id=? AND user_id=? AND doc_id=?", (body.save_id, user["id"], key)).fetchone():
            return reply  # already saved: do not apply twice
        # The starting copy is read from the server, never taken from the browser.
        kind, ref = body.base_ref.split(":", 1)
        if kind == "v":
            base = db.execute("SELECT body FROM revisions WHERE doc_id=? AND version=?", (key, ref)).fetchone()
        else:
            base = db.execute("SELECT body FROM saves WHERE save_id=? AND user_id=? AND doc_id=?", (ref, user["id"], key)).fetchone()
        if not base:
            fail("Unknown starting version. Reopen the document.", 409)
        merged, conflicts = merge(unseal(base["body"]), mine, current)
        if conflicts:
            return {**reply, "blocks": merged, "conflicts": conflicts}
        db.execute("INSERT INTO saves VALUES(?,?,?,?)", (body.save_id, user["id"], key, seal(mine)))
        if merged != current:
            version += 1
            write_version(db, key, version, seal(merged), user["id"], body.note or "autosave", [f"{key}:{version - 1}"])
            log(db, user, doc["matter_id"], f"saved {doc_id[:6]} version {version}")
    return {"version": version, "blocks": merged, "current": merged, "conflicts": []}

@router.get("/documents/{doc_id}/export")
def export(doc_id: str, branch: str = "", user=Depends(current_user), db=Depends(get_db)):
    doc = get_item(db, user, "documents", doc_id)
    version, blocks = load_draft(db, doc, doc_key(db, doc, branch))
    return Response(export_docx(blocks), media_type="application/octet-stream", headers={"Cache-Control": "no-store"})

class Comment(BaseModel):
    block_id: str
    quote: str
    text: str

@router.post("/documents/{doc_id}/comments")
def add_comment(doc_id: str, body: Comment, branch: str = "", user=Depends(current_user), db=Depends(get_db)):
    doc = get_item(db, user, "documents", doc_id)
    key = doc_key(db, doc, branch)
    version, blocks = load_draft(db, doc, key)
    if not any(b["id"] == body.block_id and body.quote in b["text"] for b in blocks):
        fail("That text is not in the saved paragraph")
    with db:
        db.execute("INSERT INTO comments(doc_id, block_id, version, body, user_id) VALUES(?,?,?,?,?)",
                   (key, body.block_id, version, seal({"quote": body.quote, "text": body.text}), user["id"]))
        log(db, user, doc["matter_id"], f"commented on {doc_id[:6]} version {version}")
    return {"ok": True}

@router.post("/comments/{comment_id}/toggle")
def toggle(comment_id: int, user=Depends(current_user), db=Depends(get_db)):
    row = db.execute("SELECT doc_id FROM comments WHERE id=?", (comment_id,)).fetchone()
    if not row:
        fail("Not found", 404)
    branch = db.execute("SELECT doc_id FROM branches WHERE id=?", (row["doc_id"],)).fetchone()
    doc = get_item(db, user, "documents", branch["doc_id"] if branch else row["doc_id"])
    with db:
        db.execute("UPDATE comments SET resolved=1-resolved WHERE id=?", (comment_id,))
        log(db, user, doc["matter_id"], f"resolved or reopened a comment on {doc['id'][:6]}")
    return {"ok": True}

DATE = r"\d{1,2} (?:January|February|March|April|May|June|July|August|September|October|November|December) \d{4}"
FIELDS = {  # field: (words the sentence must contain, value to pick out)
    "Effective date": (r"effective date|takes effect", DATE),
    "Liability cap": (r"liability", r"INR [\d,]*\d"),
    "Notice period": (r"notice", r"\d+(?= (?:calendar )?days)"),
}

@router.get("/matters/{matter_id}/review")
def review(matter_id: str, user=Depends(current_user), db=Depends(get_db)):
    require_access(db, user, matter_id)
    docs = db.execute("SELECT * FROM documents WHERE matter_id=? ORDER BY name", (matter_id,)).fetchall()
    old = {d["replaces"] for d in docs if d["replaces"]}
    found = {field: [] for field in FIELDS}
    for doc in docs:
        try:
            text = text_of(doc["name"], read(doc))
        except OSError:
            continue
        for sentence in re.split(r"(?<=[.!?])\s+", " ".join(text.split())):
            for field, (words, value) in FIELDS.items():
                if re.search(words, sentence, re.I):
                    for match in re.findall(value, sentence):
                        found[field].append({"value": match, "doc_id": doc["id"], "doc": doc["name"], "sentence": sentence,
                                             "older": doc["id"] in old, "proposed": "propos" in sentence.lower()})
    rows = []
    for field, values in found.items():
        current = {v["value"] for v in values if not v["older"]}
        status = "Unknown" if not current else "Different values, needs review" if len(current) > 1 else "One value found, please confirm"
        fixes = [dict(r) for r in db.execute("SELECT c.value, u.name, c.at FROM corrections c JOIN users u ON u.id=c.user_id WHERE matter_id=? AND field=? ORDER BY c.rowid", (matter_id, field))]
        rows.append({"field": field, "status": status, "values": values, "corrections": fixes})
    return rows

class Correction(BaseModel):
    field: str
    value: str

@router.post("/matters/{matter_id}/corrections")
def correct(matter_id: str, body: Correction, user=Depends(current_user), db=Depends(get_db)):
    require_role(db, user, matter_id, "partner", "editor")
    if body.field not in FIELDS or not body.value.strip():
        fail("Enter a value")
    with db:
        db.execute("INSERT INTO corrections(matter_id, field, value, user_id) VALUES(?,?,?,?)", (matter_id, body.field, body.value.strip(), user["id"]))
        log(db, user, matter_id, f"corrected {body.field}")
    return {"ok": True}
