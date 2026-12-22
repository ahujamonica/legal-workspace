"""WebSocket per open document: who is online, and when something was saved."""
import asyncio, time
from fastapi import APIRouter, HTTPException, WebSocket, WebSocketDisconnect
from auth import require_access, token_hash
from db import connect

router = APIRouter()
rooms = {}  # doc_id -> {socket: user name}

@router.websocket("/api/ws/{doc_id}")
async def live(ws: WebSocket, doc_id: str, branch: str = ""):
    key = branch or doc_id
    await ws.accept()
    db = connect()
    try:
        token = token_hash(await ws.receive_text())  # not in the URL, so it is not logged
        last = None
        while True:
            # Checked again on every round, so removed users are cut off.
            user = db.execute("SELECT u.* FROM sessions s JOIN users u ON u.id=s.user_id WHERE token_hash=? AND expires>?", (token, time.time())).fetchone()
            doc = db.execute("SELECT matter_id FROM documents WHERE id=?", (doc_id,)).fetchone()
            if not user or not doc:
                raise HTTPException(404)
            require_access(db, user, doc["matter_id"])
            if branch and not db.execute("SELECT 1 FROM branches WHERE id=? AND doc_id=?", (branch, doc_id)).fetchone():
                raise HTTPException(404)
            rooms.setdefault(key, {})[ws] = user["name"]
            row = db.execute("SELECT version FROM drafts WHERE doc_id=?", (key,)).fetchone()
            notes = db.execute("SELECT COUNT(*) || '-' || TOTAL(resolved) FROM comments WHERE doc_id=?", (key,)).fetchone()[0]
            state = {"version": row[0] if row else 1, "notes": notes, "online": sorted(set(rooms[key].values()))}
            if state != last:
                await ws.send_json(state)
                last = state
            try:
                await asyncio.wait_for(ws.receive_text(), 0.2)
            except asyncio.TimeoutError:
                pass
    except HTTPException:
        await ws.close(code=4003)
    except WebSocketDisconnect:
        pass
    finally:
        rooms.get(key, {}).pop(ws, None)
        db.close()
