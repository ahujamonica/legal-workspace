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

def load_draft(db, doc):
    if not doc["name"].lower().endswith(".docx"):
        fail("Only Word documents can be edited")
    row = db.execute("SELECT * FROM drafts WHERE doc_id=?", (doc["id"],)).fetchone()
    if not row:  # first open: make version 1 from the original
        body = seal(import_docx(read(doc)))
        with db:
            db.execute("INSERT OR IGNORE INTO drafts VALUES(?,1,?)", (doc["id"], body))
            db.execute("INSERT OR IGNORE INTO revisions(doc_id, version, body) VALUES(?,1,?)", (doc["id"], body))
        return load_draft(db, doc)
    return row["version"], unseal(row["body"])

@router.get("/documents/{doc_id}/draft")
def get_draft(doc_id: str, user=Depends(current_user), db=Depends(get_db)):
    doc = get_item(db, user, "documents", doc_id)
    version, blocks = load_draft(db, doc)
    by_id = {b["id"]: b for b in blocks}
    comments = []
    for c in db.execute("SELECT c.*, u.name FROM comments c JOIN users u ON u.id=c.user_id WHERE doc_id=?", (doc_id,)):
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
    base_blocks: list[Block]  # what the editor started from
    blocks: list[Block]

@router.put("/documents/{doc_id}/draft")
def save_draft(doc_id: str, body: Save, user=Depends(current_user), db=Depends(get_db)):
    doc = get_item(db, user, "documents", doc_id)
    require_role(db, user, doc["matter_id"], "partner", "editor")  # checked on every retry too
    load_draft(db, doc)
    mine = [b.model_dump() for b in body.blocks]
    if len({b["id"] for b in mine}) != len(mine) or any(b["type"] not in STYLES for b in mine):
        fail("Invalid document")
    with db:
        db.execute("BEGIN IMMEDIATE")  # one writer at a time; all writes succeed or none
        version, current = load_draft(db, doc)
        reply = {"version": version, "blocks": current, "current": current, "conflicts": []}
        if db.execute("SELECT 1 FROM saves WHERE save_id=? AND user_id=? AND doc_id=?", (body.save_id, user["id"], doc_id)).fetchone():
            return reply  # already saved: do not apply twice
        merged, conflicts = merge([b.model_dump() for b in body.base_blocks], mine, current)
        if conflicts:
            return {**reply, "blocks": merged, "conflicts": conflicts}
        db.execute("INSERT INTO saves VALUES(?,?,?)", (body.save_id, user["id"], doc_id))
        if merged != current:
            version, sealed = version + 1, seal(merged)
            db.execute("UPDATE drafts SET version=?, body=? WHERE doc_id=?", (version, sealed, doc_id))
            db.execute("INSERT INTO revisions(doc_id, version, body, user_id) VALUES(?,?,?,?)", (doc_id, version, sealed, user["id"]))
            log(db, user, doc["matter_id"], f"saved {doc_id[:6]} version {version}")
    return {"version": version, "blocks": merged, "current": merged, "conflicts": []}

@router.get("/documents/{doc_id}/export")
def export(doc_id: str, user=Depends(current_user), db=Depends(get_db)):
    version, blocks = load_draft(db, get_item(db, user, "documents", doc_id))
    return Response(export_docx(blocks), media_type="application/octet-stream", headers={"Cache-Control": "no-store"})

class Comment(BaseModel):
    block_id: str
    quote: str
    text: str

@router.post("/documents/{doc_id}/comments")
def add_comment(doc_id: str, body: Comment, user=Depends(current_user), db=Depends(get_db)):
    doc = get_item(db, user, "documents", doc_id)
    version, blocks = load_draft(db, doc)
    if not any(b["id"] == body.block_id and body.quote in b["text"] for b in blocks):
        fail("That text is not in the saved paragraph")
    with db:
        db.execute("INSERT INTO comments(doc_id, block_id, version, body, user_id) VALUES(?,?,?,?,?)",
                   (doc_id, body.block_id, version, seal({"quote": body.quote, "text": body.text}), user["id"]))
        log(db, user, doc["matter_id"], f"commented on {doc_id[:6]} version {version}")
    return {"ok": True}

@router.post("/comments/{comment_id}/toggle")
def toggle(comment_id: int, user=Depends(current_user), db=Depends(get_db)):
    row = db.execute("SELECT doc_id FROM comments WHERE id=?", (comment_id,)).fetchone()
    if not row:
        fail("Not found", 404)
    doc = get_item(db, user, "documents", row["doc_id"])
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
