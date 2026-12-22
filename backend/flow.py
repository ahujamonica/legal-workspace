"""Branches, history, review, approval and merge."""
import hashlib, json, os, uuid
from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel
from auth import current_user, get_db
from editor import doc_key, load_draft, seal, unseal, write_version
from merge import merge
from word import export_docx
from workspace import clean, fail, get_item, log, require_role

router = APIRouter(prefix="/api")

def revision(db, rev_id):
    """A revision ID is "branch-key:version". Saved revisions are never updated."""
    key, version = rev_id.rsplit(":", 1)
    row = db.execute("SELECT * FROM revisions WHERE doc_id=? AND version=?", (key, version)).fetchone()
    if not row:
        fail("Version not found", 404)
    return row

def ancestors(db, rev_id):
    seen, todo = set(), [rev_id]
    while todo:
        current = todo.pop()
        if current not in seen:
            seen.add(current)
            todo += json.loads(revision(db, current)["parents"])
    return seen

def common_start(db, a, b):
    """The newest revision that both branches contain."""
    shared = ancestors(db, a) & ancestors(db, b)
    newest = [r for r in shared if not any(r != other and r in ancestors(db, other) for other in shared)]
    if len(newest) != 1:
        fail("There is no single clear starting version, so this cannot be merged safely", 409)
    return newest[0]

@router.get("/documents/{doc_id}/branches")
def branches(doc_id: str, branch: str = "", user=Depends(current_user), db=Depends(get_db)):
    doc = get_item(db, user, "documents", doc_id)
    load_draft(db, doc)
    key = doc_key(db, doc, branch)
    rows = lambda sql, arg: [dict(r) for r in db.execute(sql, (arg,))]
    return {
        "branches": rows("SELECT id, name FROM branches WHERE doc_id=?", doc_id),
        "history": rows("SELECT r.version, r.note, r.at, r.parents, u.name FROM revisions r LEFT JOIN users u ON u.id=r.user_id WHERE r.doc_id=? ORDER BY r.version DESC", key),
        "reviews": rows("SELECT id, source, target, state FROM reviews WHERE doc_id=?", doc_id),
    }

@router.get("/documents/{doc_id}/versions/{version}")
def old_version(doc_id: str, version: int, branch: str = "", user=Depends(current_user), db=Depends(get_db)):
    doc = get_item(db, user, "documents", doc_id)
    return unseal(revision(db, f"{doc_key(db, doc, branch)}:{version}")["body"])

class From(BaseModel):
    branch: str = ""   # "" is the main branch
    version: int
    name: str = ""

@router.post("/documents/{doc_id}/branches")
def new_branch(doc_id: str, body: From, user=Depends(current_user), db=Depends(get_db)):
    doc = get_item(db, user, "documents", doc_id)
    require_role(db, user, doc["matter_id"], "partner", "editor")
    start = f"{doc_key(db, doc, body.branch)}:{body.version}"
    old, key = revision(db, start), uuid.uuid4().hex
    with db:
        db.execute("INSERT INTO branches VALUES(?,?,?)", (key, doc_id, clean(body.name)))
        write_version(db, key, 1, old["body"], user["id"], "branch created", [start])
        log(db, user, doc["matter_id"], f"created a branch of {doc_id[:6]}")
    return {"id": key}

@router.post("/documents/{doc_id}/restore")
def restore(doc_id: str, body: From, user=Depends(current_user), db=Depends(get_db)):
    doc = get_item(db, user, "documents", doc_id)
    require_role(db, user, doc["matter_id"], "partner", "editor")
    key = doc_key(db, doc, body.branch)
    with db:
        db.execute("BEGIN IMMEDIATE")
        head, _ = load_draft(db, doc, key)
        old = revision(db, f"{key}:{body.version}")
        write_version(db, key, head + 1, old["body"], user["id"], f"restored version {body.version}", [f"{key}:{head}"])
        log(db, user, doc["matter_id"], f"restored {doc_id[:6]} version {body.version}")
    return {"ok": True}

class NewReview(BaseModel):
    source: str
    target: str = ""

@router.post("/documents/{doc_id}/reviews")
def new_review(doc_id: str, body: NewReview, user=Depends(current_user), db=Depends(get_db)):
    doc = get_item(db, user, "documents", doc_id)
    require_role(db, user, doc["matter_id"], "partner", "editor")
    if doc_key(db, doc, body.source) == doc_key(db, doc, body.target):
        fail("Choose two different branches")
    with db:
        db.execute("INSERT INTO reviews(doc_id, source, target, state, choices) VALUES(?,?,?,'Draft',?)", (doc_id, body.source, body.target, seal({})))
        log(db, user, doc["matter_id"], f"opened a review on {doc_id[:6]}")
    return {"ok": True}

def open_review(db, user, review_id):
    review = db.execute("SELECT * FROM reviews WHERE id=?", (review_id,)).fetchone()
    if not review:
        fail("Not found", 404)
    return review, get_item(db, user, "documents", review["doc_id"])

def build_preview(db, review, doc):
    """Three-way merge of the two branch heads, then apply the lawyer's choices."""
    keys = [doc_key(db, doc, review[side]) for side in ("source", "target")]
    source, target = [f"{key}:{load_draft(db, doc, key)[0]}" for key in keys]
    start = common_start(db, source, target)
    base, mine, theirs = [unseal(revision(db, r)["body"]) for r in (start, source, target)]
    result, conflicts = merge(base, mine, theirs)
    choices, unresolved = unseal(review["choices"]), 0
    for c in conflicts:
        choice = choices.get(c["id"])
        if not choice:
            unresolved += 1
        elif c["id"] == "order":
            if choice["pick"] == "source":
                place = {b["id"]: i for i, b in enumerate(mine)}
                result.sort(key=lambda b: place.get(b["id"], len(place)))
        else:
            at = next(i for i, b in enumerate(result) if b["id"] == c["id"])
            if choice["pick"] == "custom":
                result[at] = {**result[at], "text": choice["text"]}
            elif choice["pick"] == "source":
                result[at:at + 1] = [c["mine"]] if c["mine"] else []
            elif not c["theirs"]:
                del result[at]
    fingerprint = hashlib.sha256(json.dumps([source, target, result, choices], sort_keys=True).encode()).hexdigest()
    ids = {b["id"] for blocks in (base, mine, theirs) for b in blocks}
    text = lambda blocks: {b["id"]: b["text"] for b in blocks}
    B, M, T = text(base), text(mine), text(theirs)
    changes = [{"id": i, "start": B.get(i), "source": M.get(i), "target": T.get(i)} for i in ids if not B.get(i) == M.get(i) == T.get(i)]
    comments = [unseal(r["body"])["text"] for r in db.execute("SELECT body FROM comments WHERE resolved=0 AND doc_id IN (?,?)", keys)]
    return {"start": start, "source_rev": source, "target_rev": target, "blocks": result, "conflicts": conflicts, "choices": choices,
            "unresolved": unresolved, "hash": fingerprint, "changes": changes, "comments": comments}

@router.get("/reviews/{review_id}")
def get_review(review_id: int, user=Depends(current_user), db=Depends(get_db)):
    review, doc = open_review(db, user, review_id)
    approvals = [dict(r) for r in db.execute("SELECT a.hash, a.at, a.source_rev, a.target_rev, u.name FROM approvals a JOIN users u ON u.id=a.user_id WHERE review_id=?", (review_id,))]
    notes = [unseal(r["body"]) for r in db.execute("SELECT body FROM review_notes WHERE review_id=?", (review_id,))]
    state, preview = review["state"], None
    if state != "Merged":
        preview = build_preview(db, review, doc)
        if state == "Approved" and approvals[-1]["hash"] != preview["hash"]:
            state = "In Review"  # the approved content no longer exists
    return {"state": state, "preview": preview, "approvals": approvals, "notes": notes}

class Action(BaseModel):
    action: str            # submit, comment, changes, resolve, approve, merge
    hash: str = ""         # the preview the user was looking at
    note: str = ""
    conflict: str = ""
    pick: str = ""         # source, target or custom
    text: str = ""

ALLOWED = {"submit": ("partner", "editor"), "resolve": ("partner", "editor"), "comment": ("partner", "editor", "invited_reviewer"),
           "changes": ("partner", "invited_reviewer"), "approve": ("partner",), "merge": ("partner",)}

@router.post("/reviews/{review_id}")
def act(review_id: int, body: Action, user=Depends(current_user), db=Depends(get_db)):
    if body.action not in ALLOWED:
        fail("Unknown action")
    with db:  # everything below is saved together, or nothing is
        db.execute("BEGIN IMMEDIATE")
        review, doc = open_review(db, user, review_id)
        require_role(db, user, doc["matter_id"], *ALLOWED[body.action])
        state = review["state"]
        if state == "Merged":
            if body.action == "merge":
                return {"ok": True}  # a repeated request does nothing
            fail("This review is already merged", 409)
        if body.note:
            db.execute("INSERT INTO review_notes VALUES(?,?)", (review_id, seal(f"{user['name']}: {body.note}")))
        new_state = {"submit": "In Review", "changes": "Changes Requested"}.get(body.action, state)
        if body.action == "resolve":
            if not body.note or body.pick not in ("source", "target", "custom"):
                fail("Choose a wording and give a reason")
            choices = unseal(review["choices"])
            choices[body.conflict] = {"pick": body.pick, "text": body.text, "reason": body.note, "by": user["name"]}
            db.execute("UPDATE reviews SET choices=? WHERE id=?", (seal(choices), review_id))
            new_state = "In Review" if state == "Approved" else state
        if body.action in ("approve", "merge"):
            preview = build_preview(db, review, doc)
            if body.hash != preview["hash"] or preview["unresolved"]:
                fail("The preview changed or has open conflicts. Refresh and review it again.", 409)
            approved = db.execute("SELECT 1 FROM approvals WHERE review_id=? AND hash=?", (review_id, body.hash)).fetchone()
            if body.action == "approve":
                if state == "Draft" or state == "Changes Requested":
                    fail("Submit it for review first", 409)
                if not approved:
                    db.execute("INSERT INTO approvals(review_id, hash, source_rev, target_rev, user_id) VALUES(?,?,?,?,?)",
                               (review_id, body.hash, preview["source_rev"], preview["target_rev"], user["id"]))
                new_state = "Approved"
            else:
                if state != "Approved" or not approved:
                    fail("A partner must approve this exact preview first", 409)
                target = doc_key(db, doc, review["target"])
                version = load_draft(db, doc, target)[0] + 1
                write_version(db, target, version, seal(preview["blocks"]), user["id"], f"merge of review {review_id}", [preview["target_rev"], preview["source_rev"]])
                if os.getenv("CRASH_MERGE"):
                    os._exit(1)  # demo: the server dies halfway through a merge
                db.execute("INSERT INTO comments(doc_id, block_id, version, body, user_id, resolved) SELECT ?, block_id, ?, body, user_id, resolved FROM comments WHERE doc_id=?",
                           (target, version, doc_key(db, doc, review["source"])))
                db.execute("UPDATE reviews SET merged=? WHERE id=?", (f"{target}:{version}", review_id))
                new_state = "Merged"
        db.execute("UPDATE reviews SET state=? WHERE id=?", (new_state, review_id))
        log(db, user, doc["matter_id"], f"review {review_id}: {body.action}")
    return {"ok": True}

@router.get("/reviews/{review_id}/export")
def export_approved(review_id: int, user=Depends(current_user), db=Depends(get_db)):
    review, _ = open_review(db, user, review_id)
    if not review["merged"]:
        fail("Not merged yet", 409)
    return Response(export_docx(unseal(revision(db, review["merged"])["body"])), media_type="application/octet-stream")
