"""
Study sessions, semantic search, leaderboard, and study groups (with WebSocket chat).
"""

import json
import random
import string
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, WebSocket, WebSocketDisconnect, UploadFile, File, Form
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from backend import database as db
from backend import telegram_client as tg
from backend.ai import generate_embedding, cosine_similarity
from backend.auth_utils import get_current_user_id, decode_token

# ─── Sessions ────────────────────────────────────────────────────────────────

sessions_router = APIRouter(prefix="/api/sessions", tags=["sessions"])


class SessionCreate(BaseModel):
    title: str
    subject: str = ""
    description: str = ""
    scheduled_at: Optional[int] = None


@sessions_router.get("")
async def list_sessions():
    sessions = await db.list_sessions()
    return {"sessions": sessions}


@sessions_router.post("")
async def create_session(req: SessionCreate, user_id: str = Depends(get_current_user_id)):
    if not req.title.strip():
        raise HTTPException(400, "Title required")
    code = "-".join(
        "".join(random.choices(string.ascii_lowercase + string.digits, k=n))
        for n in [3, 4, 3]
    )
    meet_link = f"https://meet.google.com/{code}"
    import time
    sid = await db.insert_session({
        "user_id": user_id,
        "title": req.title.strip(),
        "subject": req.subject.strip(),
        "description": req.description.strip(),
        "meet_link": meet_link,
        "scheduled_at": req.scheduled_at or int(time.time()) + 3600,
    })
    await db.add_reputation(user_id, 5)
    return {"id": sid, "meet_link": meet_link}


# ─── Search ───────────────────────────────────────────────────────────────────

search_router = APIRouter(prefix="/api/search", tags=["search"])


@search_router.get("")
async def search(q: str = Query(..., min_length=1), subject: Optional[str] = None, mode: str = "hybrid"):
    q = q.strip()
    query_emb = generate_embedding(q)

    # Notes
    note_rows = await db.all_notes_for_search()
    scored_notes = []
    for n in note_rows:
        if subject and subject != "all" and n.get("subject") != subject:
            continue
        haystack = f"{n.get('title','')} {n.get('subject','')} {n.get('tags','')} {n.get('summary','')} {n.get('extracted_text','')[:500]}".lower()
        kw = 1.0 if q.lower() in haystack else 0.0
        emb = n.get("embedding")
        if isinstance(emb, str):
            try:
                emb = json.loads(emb)
            except Exception:
                emb = []
        sem = cosine_similarity(query_emb, emb or [])
        score = kw * 0.6 + sem * 0.4 if mode == "hybrid" else (kw if mode == "keyword" else sem)
        if score > 0.02:
            d = {k: v for k, v in n.items() if k != "embedding"}
            d["score"] = round(score, 3)
            scored_notes.append(d)
    scored_notes.sort(key=lambda x: -x["score"])
    scored_notes = scored_notes[:10]

    # Questions
    q_rows = await db.all_questions_for_search()
    scored_q = []
    for qr in q_rows:
        haystack = f"{qr.get('title','')} {qr.get('body','')} {qr.get('tags','')}".lower()
        kw = 1.0 if q.lower() in haystack else 0.0
        emb = qr.get("embedding")
        if isinstance(emb, str):
            try:
                emb = json.loads(emb)
            except Exception:
                emb = []
        sem = cosine_similarity(query_emb, emb or [])
        score = kw * 0.6 + sem * 0.4 if mode == "hybrid" else (kw if mode == "keyword" else sem)
        if score > 0.02:
            d = {k: v for k, v in qr.items() if k != "embedding"}
            d["score"] = round(score, 3)
            scored_q.append(d)
    scored_q.sort(key=lambda x: -x["score"])
    scored_q = scored_q[:10]

    return {"notes": scored_notes, "questions": scored_q, "mode": mode}


# ─── Leaderboard ─────────────────────────────────────────────────────────────

leaderboard_router = APIRouter(prefix="/api/leaderboard", tags=["leaderboard"])


@leaderboard_router.get("")
async def leaderboard(limit: int = Query(default=20, le=50)):
    users = await db.get_leaderboard(limit)
    return {"leaderboard": users}


# ─── Study Groups ─────────────────────────────────────────────────────────────

groups_router = APIRouter(prefix="/api/groups", tags=["groups"])

# WebSocket connection manager
class ConnectionManager:
    def __init__(self):
        self.connections: dict[str, list[WebSocket]] = {}  # group_id → [ws]

    async def connect(self, group_id: str, websocket: WebSocket):
        await websocket.accept()
        if group_id not in self.connections:
            self.connections[group_id] = []
        self.connections[group_id].append(websocket)

    def disconnect(self, group_id: str, websocket: WebSocket):
        if group_id in self.connections:
            self.connections[group_id] = [
                ws for ws in self.connections[group_id] if ws != websocket
            ]

    async def broadcast(self, group_id: str, message: dict):
        if group_id not in self.connections:
            return
        dead = []
        for ws in self.connections[group_id]:
            try:
                await ws.send_json(message)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self.connections[group_id].remove(ws)


manager = ConnectionManager()


class GroupCreate(BaseModel):
    name: str
    description: str = ""
    is_public: bool = True


@groups_router.get("")
async def list_groups():
    groups = await db.list_groups()
    return {"groups": groups}


@groups_router.post("")
async def create_group(req: GroupCreate, user_id: str = Depends(get_current_user_id)):
    if not req.name.strip():
        raise HTTPException(400, "Group name required")
    group = await db.insert_group({
        "name": req.name.strip(),
        "description": req.description.strip(),
        "created_by": user_id,
        "is_public": req.is_public,
    })
    # Creator auto-joins
    await db.join_group(group["id"], user_id)
    return {"group": group}


@groups_router.get("/{group_id}")
async def get_group(group_id: str):
    group = await db.get_group(group_id)
    if not group:
        raise HTTPException(404, "Group not found")
    members = await db.get_group_members(group_id)
    group["members"] = members
    return {"group": group}


@groups_router.post("/{group_id}/join")
async def join_group(group_id: str, user_id: str = Depends(get_current_user_id)):
    group = await db.get_group(group_id)
    if not group:
        raise HTTPException(404, "Group not found")
    await db.join_group(group_id, user_id)
    return {"ok": True, "group_id": group_id}


@groups_router.post("/{group_id}/leave")
async def leave_group(group_id: str, user_id: str = Depends(get_current_user_id)):
    await db.leave_group(group_id, user_id)
    return {"ok": True}


@groups_router.get("/{group_id}/messages")
async def get_messages(group_id: str, limit: int = 50, user_id: str = Depends(get_current_user_id)):
    if not await db.is_member(group_id, user_id):
        raise HTTPException(403, "You are not a member of this group")
    messages = await db.get_group_messages(group_id, limit)
    return {"messages": messages}


@groups_router.post("/{group_id}/messages")
async def send_text_message(
    group_id: str,
    content: str = Form(...),
    user_id: str = Depends(get_current_user_id),
):
    if not await db.is_member(group_id, user_id):
        raise HTTPException(403, "Join the group first")
    msg = await db.insert_group_message({
        "group_id": group_id,
        "user_id": user_id,
        "content": content.strip(),
        "message_type": "text",
    })
    await manager.broadcast(group_id, {"type": "message", "data": msg})
    return {"message": msg}


@groups_router.post("/{group_id}/files")
async def share_file(
    group_id: str,
    file: UploadFile = File(...),
    user_id: str = Depends(get_current_user_id),
):
    if not await db.is_member(group_id, user_id):
        raise HTTPException(403, "Join the group first")
    if not tg.is_available():
        raise HTTPException(503, "File storage not configured")

    data = await file.read()
    tg_meta = await tg.upload_bytes(data, file.filename or "file", caption=f"Group file: {file.filename}")

    msg = await db.insert_group_message({
        "group_id": group_id,
        "user_id": user_id,
        "content": file.filename or "file",
        "message_type": "file",
        "tg_message_id": tg_meta.get("tg_message_id"),
        "mime_type": tg_meta.get("mime_type"),
        "file_size": len(data),
    })
    await manager.broadcast(group_id, {"type": "message", "data": msg})
    return {"message": msg}


@groups_router.get("/{group_id}/files/{message_id}/download")
async def download_group_file(
    group_id: str,
    message_id: str,
    user_id: str = Depends(get_current_user_id),
):
    if not await db.is_member(group_id, user_id):
        raise HTTPException(403, "Join the group first")
    if not tg.is_available():
        raise HTTPException(503, "File storage not configured")

    messages = await db.get_group_messages(group_id, 500)
    msg = next((m for m in messages if m["id"] == message_id), None)
    if not msg or not msg.get("tg_message_id"):
        raise HTTPException(404, "File not found")

    mime = msg.get("mime_type") or "application/octet-stream"
    filename = msg.get("content") or "file"

    async def _gen():
        async for chunk in tg.download_stream(msg["tg_message_id"]):
            yield chunk

    return StreamingResponse(
        _gen(), media_type=mime,
        headers={"Content-Disposition": f'inline; filename="{filename}"'}
    )


@groups_router.websocket("/{group_id}/ws")
async def group_websocket(websocket: WebSocket, group_id: str, token: Optional[str] = None):
    # Auth via query param token
    user_id = decode_token(token or "")
    if not user_id:
        await websocket.close(code=4001)
        return

    is_mem = await db.is_member(group_id, user_id)
    if not is_mem:
        await websocket.close(code=4003)
        return

    user = await db.get_user_by_id(user_id)
    username = user["name"] if user else "Unknown"

    await manager.connect(group_id, websocket)
    await manager.broadcast(group_id, {
        "type": "system",
        "data": {"content": f"{username} joined the chat", "group_id": group_id}
    })

    try:
        while True:
            data = await websocket.receive_json()
            if data.get("type") == "message" and data.get("content", "").strip():
                msg = await db.insert_group_message({
                    "group_id": group_id,
                    "user_id": user_id,
                    "content": data["content"].strip(),
                    "message_type": "text",
                })
                await manager.broadcast(group_id, {"type": "message", "data": msg})
    except WebSocketDisconnect:
        manager.disconnect(group_id, websocket)
        await manager.broadcast(group_id, {
            "type": "system",
            "data": {"content": f"{username} left the chat", "group_id": group_id}
        })


@groups_router.get("/my/groups")
async def my_groups(user_id: str = Depends(get_current_user_id)):
    group_ids = await db.get_user_groups(user_id)
    groups = []
    for gid in group_ids:
        g = await db.get_group(gid)
        if g:
            groups.append(g)
    return {"groups": groups}
