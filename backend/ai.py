"""AI rewrite in demo mode. The reply is prepared; every check around it is real.
States: queued -> running -> waiting for review -> completed, or failed / cancelled."""
import hashlib, json, os, time
from fastapi import APIRouter, BackgroundTasks, Depends
from pydantic import BaseModel
from auth import current_user, get_db, require_access
from db import connect
from editor import doc_key, load_draft, seal, unseal, write_version
from workspace import fail, get_item, log, require_role

router = APIRouter(prefix="/api")
SERVICES = ("demo", "external")  # "external" is only a placeholder; nothing is ever sent out
PHRASES = [("shall not exceed", "is limited to"), ("aggregate", "total"), ("shall", "will"),
           ("prior to", "before"), ("in the event that", "if")]

def prepared_reply(selection):
    text = selection
    for old, new in PHRASES:
        text = text.replace(old, new)
    return text if text != selection else "In plain words: " + selection

def instructions(db, matter_id):
    rows = db.execute("SELECT id, body FROM context WHERE matter_id=? ORDER BY id", (matter_id,))
    return [{"id": r["id"], **unseal(r["body"])} for r in rows]

def fingerprint(items):
    return hashlib.sha256(json.dumps(items, sort_keys=True).encode()).hexdigest()

def allowed(db, matter_id, service):
    row = db.execute("SELECT enabled FROM ai_services WHERE matter_id=? AND service=?", (matter_id, service)).fetchone()
    return bool(row["enabled"]) if row else service == "demo"

def stale_reason(db, row):
    """Why a proposal no longer matches the case, or "" if it still does."""
    data = unseal(row["body"])
    version, _ = load_draft(db, {"id": row["doc_id"], "name": "x.docx"}, row["key"])
    if version != row["version"]:
        return "The document changed after this was requested. Retry for a fresh proposal."
    if fingerprint(instructions(db, row["matter_id"])) != data["context_hash"]:
        return "The case instructions changed. Retry for a fresh proposal."
    return ""

def receive(db, request_id, attempt, error=""):
    """The only way a reply enters the system. Old, late or repeated replies are ignored."""
    with db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT * FROM ai_requests WHERE id=?", (request_id,)).fetchone()
        if row["status"] == "cancelled":
            return "Ignored: the request was cancelled"
        if attempt != row["attempt"]:
            return f"Ignored: reply belongs to old attempt {attempt}"
        if row["status"] not in ("queued", "running"):
            return "Ignored: a reply was already received"
        member = db.execute("SELECT role FROM memberships WHERE user_id=? AND matter_id=?", (row["user_id"], row["matter_id"])).fetchone()
        data = unseal(row["body"])
        if not member or member["role"] == "invited_reviewer":
            error = "Access was removed, so the reply was discarded"
        elif not error:
            data["proposal"] = prepared_reply(data["selection"])
        db.execute("UPDATE ai_requests SET status=?, error=?, body=? WHERE id=?",
                   ("failed" if error else "waiting for review", error, seal(data), request_id))
    return "Reply received"

def demo_service(request_id, attempt, behaviour):
    db, delay = connect(), float(os.getenv("AI_DELAY", "1.5"))
    try:
        time.sleep(delay)
        with db:
            db.execute("UPDATE ai_requests SET status='running' WHERE id=? AND attempt=? AND status='queued'", (request_id, attempt))
        time.sleep(delay)
        if behaviour != "hold":
            receive(db, request_id, attempt, "The AI service returned an error" if behaviour == "fail" else "")
    finally:
        db.close()

class Ask(BaseModel):
    block_id: str
    start: int
    end: int
    instruction: str = "Make this clearer without changing any amount."
    behaviour: str = "normal"   # normal, hold (delay until delivered), fail
    service: str = "demo"

@router.post("/documents/{doc_id}/ai")
def ask(doc_id: str, body: Ask, tasks: BackgroundTasks, branch: str = "", user=Depends(current_user), db=Depends(get_db)):
    doc = get_item(db, user, "documents", doc_id)
    require_role(db, user, doc["matter_id"], "partner", "editor")
    if body.service not in SERVICES or not allowed(db, doc["matter_id"], body.service):
        fail("This service is not allowed to receive this case's information", 403)
    if body.service != "demo":
        fail("No external service is connected")
    key = doc_key(db, doc, branch)
    version, blocks = load_draft(db, doc, key)
    text = next((b["text"] for b in blocks if b["id"] == body.block_id), "")
    if not 0 <= body.start < body.end <= len(text):
        fail("Select some saved text first")
    items = instructions(db, doc["matter_id"])  # only this case's instructions
    data = {"selection": text[body.start:body.end], "start": body.start, "end": body.end, "block_id": body.block_id,
            "instruction": body.instruction, "sources": items, "context_hash": fingerprint(items), "proposal": ""}
    with db:
        new_id = db.execute("INSERT INTO ai_requests(doc_id, key, matter_id, user_id, version, attempt, status, body) VALUES(?,?,?,?,?,1,'queued',?)",
                            (doc_id, key, doc["matter_id"], user["id"], version, seal(data))).lastrowid
        log(db, user, doc["matter_id"], f"asked AI (request {new_id}, version {version})")
    tasks.add_task(demo_service, new_id, 1, body.behaviour)
    return {"id": new_id}

@router.get("/documents/{doc_id}/ai")
def list_requests(doc_id: str, branch: str = "", user=Depends(current_user), db=Depends(get_db)):
    doc = get_item(db, user, "documents", doc_id)
    rows = db.execute("SELECT * FROM ai_requests WHERE doc_id=? AND key=? ORDER BY id DESC", (doc_id, doc_key(db, doc, branch))).fetchall()
    return [{**{k: r[k] for k in ("id", "status", "attempt", "version", "error", "outcome", "feedback")}, **unseal(r["body"]),
             "stale": stale_reason(db, r) if r["status"] == "waiting for review" else ""} for r in rows]

class Action(BaseModel):
    action: str    # deliver, cancel, retry, accept, reject, undo, feedback
    attempt: int = 0
    text: str = ""

@router.post("/ai/{request_id}")
def act(request_id: int, body: Action, tasks: BackgroundTasks, user=Depends(current_user), db=Depends(get_db)):
    row = db.execute("SELECT * FROM ai_requests WHERE id=?", (request_id,)).fetchone()
    if not row:
        fail("Not found", 404)
    require_role(db, user, row["matter_id"], "partner", "editor")  # fresh check on every action
    if body.action == "deliver":  # demo control: deliver a held, old or duplicate reply
        return {"message": receive(db, request_id, body.attempt)}
    with db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT * FROM ai_requests WHERE id=?", (request_id,)).fetchone()
        data, status = unseal(row["body"]), row["status"]
        doc = get_item(db, user, "documents", row["doc_id"])
        set_row = lambda column, value: db.execute(f"UPDATE ai_requests SET {column}=? WHERE id=?", (value, request_id))
        if body.action == "feedback":
            set_row("feedback", body.text[:500])
        elif body.action == "cancel" and status in ("queued", "running", "waiting for review"):
            set_row("status", "cancelled")
        elif body.action == "retry" and status in ("failed", "cancelled", "waiting for review"):
            version, blocks = load_draft(db, doc, row["key"])
            text = next((b["text"] for b in blocks if b["id"] == data["block_id"]), "")
            if data["selection"] not in text:
                fail("The selected text no longer exists. Make a new request.", 409)
            start = text.index(data["selection"])
            items = instructions(db, row["matter_id"])
            data.update(start=start, end=start + len(data["selection"]), sources=items, context_hash=fingerprint(items), proposal="")
            db.execute("UPDATE ai_requests SET status='queued', error='', attempt=attempt+1, version=?, body=? WHERE id=?", (version, seal(data), request_id))
            tasks.add_task(demo_service, request_id, row["attempt"] + 1, "hold" if body.text == "hold" else "normal")
        elif body.action == "reject" and status == "waiting for review":
            db.execute("UPDATE ai_requests SET status='completed', outcome='rejected' WHERE id=?", (request_id,))
        elif body.action in ("accept", "undo"):
            if body.action == "accept" and row["outcome"] == "accepted":
                return {"message": "Already accepted"}
            version, blocks = load_draft(db, doc, row["key"])
            if body.action == "accept":
                if status != "waiting for review":
                    fail("This request has no proposal to accept", 409)
                if stale_reason(db, row):
                    fail(stale_reason(db, row), 409)
                old, new = data["selection"], data["proposal"]
            else:
                if row["outcome"] != "accepted" or version != row["applied"]:
                    fail("There are newer changes. Use History to restore instead.", 409)
                old, new = data["proposal"], data["selection"]
            start = data["start"]
            blocks = [{**b, "text": b["text"][:start] + new + b["text"][start + len(old):]} if b["id"] == data["block_id"] else b for b in blocks]
            write_version(db, row["key"], version + 1, seal(blocks), user["id"], f"AI request {request_id}: {body.action}", [f"{row['key']}:{version}"])
            db.execute("UPDATE ai_requests SET status='completed', outcome=?, applied=? WHERE id=?",
                       ("accepted" if body.action == "accept" else "undone", version + 1, request_id))
        else:
            fail(f"Cannot {body.action} a request that is {status}", 409)
        log(db, user, row["matter_id"], f"AI request {request_id}: {body.action}")
    return {"message": "Done"}

class Note(BaseModel):
    text: str
    source: str = ""

@router.get("/matters/{matter_id}/context")
def get_context(matter_id: str, user=Depends(current_user), db=Depends(get_db)):
    require_access(db, user, matter_id)
    services = {s: allowed(db, matter_id, s) for s in SERVICES}
    return {"items": instructions(db, matter_id), "services": services}

@router.post("/matters/{matter_id}/context")
def save_context(matter_id: str, body: Note, item: int = 0, user=Depends(current_user), db=Depends(get_db)):
    """Add (item=0), correct, or delete (empty text) a case instruction."""
    require_role(db, user, matter_id, "partner", "editor")
    value = seal({"text": body.text.strip(), "source": body.source.strip() or f"typed by {user['name']}"})
    with db:
        if not item:
            db.execute("INSERT INTO context(matter_id, body) VALUES(?,?)", (matter_id, value))
        elif body.text.strip():
            db.execute("UPDATE context SET body=? WHERE id=? AND matter_id=?", (value, item, matter_id))
        else:
            db.execute("DELETE FROM context WHERE id=? AND matter_id=?", (item, matter_id))
        log(db, user, matter_id, "changed case instructions")
    return {"ok": True}

@router.post("/matters/{matter_id}/services/{service}")
def set_service(matter_id: str, service: str, enabled: bool, user=Depends(current_user), db=Depends(get_db)):
    require_role(db, user, matter_id, "partner")
    if service not in SERVICES:
        fail("Unknown service")
    with db:
        db.execute("INSERT OR REPLACE INTO ai_services VALUES(?,?,?)", (matter_id, service, enabled))
        log(db, user, matter_id, f"set AI service {service} to {enabled}")
    return {"ok": True}
