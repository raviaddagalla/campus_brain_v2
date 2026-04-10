"""
MongoDB metadata layer for Campus Brain.

Collections:
  users         — student profiles & reputation
  notes         — uploaded study materials (files in Telegram)
  questions     — Q&A questions
  answers       — answers + AI answers
  votes         — upvotes/downvotes on answers
  ai_chats      — private AI tutor chat history per user per question
  study_sessions— scheduled Google Meet sessions
  groups        — study groups
  group_members — group membership
  group_messages— group chat messages (text or file)
"""

from datetime import datetime, UTC
from typing import Optional

from bson import ObjectId
from motor.motor_asyncio import AsyncIOMotorClient, AsyncIOMotorDatabase

from backend.config import get_settings

_client: Optional[AsyncIOMotorClient] = None


def get_db() -> AsyncIOMotorDatabase:
    return _client[get_settings().mongo_db_name]


async def connect_db():
    global _client
    cfg = get_settings()
    _client = AsyncIOMotorClient(cfg.mongo_uri)
    db = _client[cfg.mongo_db_name]

    # Indexes
    await db.users.create_index("roll_number", unique=True)
    await db.notes.create_index("subject")
    await db.notes.create_index("user_id")
    await db.notes.create_index([("created_at", -1)])
    await db.questions.create_index("subject")
    await db.questions.create_index([("created_at", -1)])
    await db.answers.create_index("question_id")
    await db.votes.create_index([("user_id", 1), ("answer_id", 1)], unique=True)
    await db.ai_chats.create_index([("user_id", 1), ("question_id", 1)])
    await db.study_sessions.create_index([("scheduled_at", 1)])
    await db.groups.create_index("name")
    await db.group_members.create_index([("group_id", 1), ("user_id", 1)], unique=True)
    await db.group_messages.create_index([("group_id", 1), ("created_at", 1)])
    print("✅  MongoDB connected & indexes ensured")


async def disconnect_db():
    if _client:
        _client.close()


def _serialize(doc: dict) -> dict:
    """Convert ObjectId fields to strings."""
    if doc is None:
        return None
    doc["id"] = str(doc.pop("_id"))
    return doc


def _oid(id_str: str) -> ObjectId:
    return ObjectId(id_str)


def now_ts() -> int:
    return int(datetime.now(UTC).timestamp())


# ─── Users ────────────────────────────────────────────────────────────────────

async def get_or_create_user(roll_number: str, name: str, branch: str) -> dict:
    db = get_db()
    roll = roll_number.upper()
    doc = await db.users.find_one({"roll_number": roll})
    if doc:
        return _serialize(doc)
    result = await db.users.insert_one({
        "roll_number": roll,
        "name": name or roll,
        "branch": branch or "CSE",
        "reputation": 0,
        "created_at": now_ts(),
    })
    doc = await db.users.find_one({"_id": result.inserted_id})
    return _serialize(doc)


async def get_user_by_id(user_id: str) -> Optional[dict]:
    try:
        doc = await get_db().users.find_one({"_id": _oid(user_id)})
        return _serialize(doc) if doc else None
    except Exception:
        return None


async def add_reputation(user_id: str, delta: int):
    await get_db().users.update_one(
        {"_id": _oid(user_id)},
        {"$inc": {"reputation": delta}}
    )


# ─── Notes ────────────────────────────────────────────────────────────────────

async def insert_note(meta: dict) -> dict:
    meta["created_at"] = now_ts()
    result = await get_db().notes.insert_one(meta)
    doc = await get_db().notes.find_one({"_id": result.inserted_id})
    return _serialize(doc)


async def list_notes(subject: Optional[str] = None) -> list[dict]:
    db = get_db()
    filt = {}
    if subject and subject != "all":
        filt["subject"] = subject
    cursor = db.notes.find(filt).sort("created_at", -1)
    docs = []
    async for doc in cursor:
        docs.append(_serialize(doc))
    # Attach author info
    for d in docs:
        user = await get_user_by_id(d.get("user_id", ""))
        d["author_name"] = user["name"] if user else "Unknown"
        d["roll_number"] = user["roll_number"] if user else ""
    return docs


async def get_note(note_id: str) -> Optional[dict]:
    doc = await get_db().notes.find_one({"_id": _oid(note_id)})
    return _serialize(doc) if doc else None


async def all_notes_for_search() -> list[dict]:
    cursor = get_db().notes.find({}).limit(200)
    docs = []
    async for doc in cursor:
        docs.append(_serialize(doc))
    return docs


# ─── Questions ────────────────────────────────────────────────────────────────

async def insert_question(meta: dict) -> str:
    meta["created_at"] = now_ts()
    result = await get_db().questions.insert_one(meta)
    return str(result.inserted_id)


async def list_questions() -> list[dict]:
    db = get_db()
    cursor = db.questions.find({}).sort("created_at", -1)
    docs = []
    async for doc in cursor:
        d = _serialize(doc)
        count = await db.answers.count_documents({"question_id": d["id"]})
        d["answer_count"] = count
        user = await get_user_by_id(d.get("user_id", ""))
        d["author_name"] = user["name"] if user else "Anonymous"
        d["roll_number"] = user["roll_number"] if user else ""
        docs.append(d)
    return docs


async def get_question(question_id: str) -> Optional[dict]:
    doc = await get_db().questions.find_one({"_id": _oid(question_id)})
    if not doc:
        return None
    d = _serialize(doc)
    user = await get_user_by_id(d.get("user_id", ""))
    d["author_name"] = user["name"] if user else "Anonymous"
    d["roll_number"] = user["roll_number"] if user else ""
    return d


async def all_questions_for_search() -> list[dict]:
    db = get_db()
    cursor = db.questions.find({})
    docs = []
    async for doc in cursor:
        d = _serialize(doc)
        count = await db.answers.count_documents({"question_id": d["id"]})
        d["answer_count"] = count
        docs.append(d)
    return docs


# ─── Answers ─────────────────────────────────────────────────────────────────

async def insert_answer(meta: dict) -> str:
    meta["created_at"] = now_ts()
    result = await get_db().answers.insert_one(meta)
    return str(result.inserted_id)


async def get_answers_for_question(question_id: str) -> list[dict]:
    db = get_db()
    cursor = db.answers.find({"question_id": question_id})
    docs = []
    async for doc in cursor:
        d = _serialize(doc)
        if d.get("user_id"):
            user = await get_user_by_id(d["user_id"])
            d["author_name"] = user["name"] if user else "Unknown"
            d["reputation"] = user["reputation"] if user else 0
        else:
            d["author_name"] = "AI"
            d["reputation"] = None
        docs.append(d)
    return docs


async def get_answer(answer_id: str) -> Optional[dict]:
    doc = await get_db().answers.find_one({"_id": _oid(answer_id)})
    return _serialize(doc) if doc else None


async def update_answer_votes(answer_id: str, delta: int):
    await get_db().answers.update_one(
        {"_id": _oid(answer_id)},
        {"$inc": {"votes": delta}}
    )


# ─── Votes ────────────────────────────────────────────────────────────────────

async def get_vote(user_id: str, answer_id: str) -> Optional[dict]:
    doc = await get_db().votes.find_one({"user_id": user_id, "answer_id": answer_id})
    return _serialize(doc) if doc else None


async def upsert_vote(user_id: str, answer_id: str, value: int):
    await get_db().votes.update_one(
        {"user_id": user_id, "answer_id": answer_id},
        {"$set": {"value": value}},
        upsert=True,
    )


async def delete_vote(user_id: str, answer_id: str):
    await get_db().votes.delete_one({"user_id": user_id, "answer_id": answer_id})


# ─── AI Chat ─────────────────────────────────────────────────────────────────

async def get_chat_history(user_id: str, question_id: str) -> list[dict]:
    cursor = get_db().ai_chats.find(
        {"user_id": user_id, "question_id": question_id}
    ).sort("created_at", 1)
    docs = []
    async for doc in cursor:
        docs.append(_serialize(doc))
    return docs


async def insert_chat_message(user_id: str, question_id: str, role: str, content: str):
    await get_db().ai_chats.insert_one({
        "user_id": user_id,
        "question_id": question_id,
        "role": role,
        "content": content,
        "created_at": now_ts(),
    })


async def delete_chat_history(user_id: str, question_id: str):
    await get_db().ai_chats.delete_many({"user_id": user_id, "question_id": question_id})


# ─── Study Sessions ───────────────────────────────────────────────────────────

async def insert_session(meta: dict) -> str:
    meta["created_at"] = now_ts()
    result = await get_db().study_sessions.insert_one(meta)
    return str(result.inserted_id)


async def list_sessions() -> list[dict]:
    cursor = get_db().study_sessions.find({}).sort("scheduled_at", 1)
    docs = []
    async for doc in cursor:
        d = _serialize(doc)
        user = await get_user_by_id(d.get("user_id", ""))
        d["author_name"] = user["name"] if user else "Unknown"
        docs.append(d)
    return docs


# ─── Groups ───────────────────────────────────────────────────────────────────

async def insert_group(meta: dict) -> dict:
    meta["created_at"] = now_ts()
    result = await get_db().groups.insert_one(meta)
    doc = await get_db().groups.find_one({"_id": result.inserted_id})
    return _serialize(doc)


async def list_groups() -> list[dict]:
    cursor = get_db().groups.find({}).sort("created_at", -1)
    docs = []
    async for doc in cursor:
        d = _serialize(doc)
        count = await get_db().group_members.count_documents({"group_id": d["id"]})
        d["member_count"] = count
        user = await get_user_by_id(d.get("created_by", ""))
        d["creator_name"] = user["name"] if user else "Unknown"
        docs.append(d)
    return docs


async def get_group(group_id: str) -> Optional[dict]:
    doc = await get_db().groups.find_one({"_id": _oid(group_id)})
    if not doc:
        return None
    d = _serialize(doc)
    count = await get_db().group_members.count_documents({"group_id": d["id"]})
    d["member_count"] = count
    return d


async def join_group(group_id: str, user_id: str):
    try:
        await get_db().group_members.insert_one({
            "group_id": group_id,
            "user_id": user_id,
            "joined_at": now_ts(),
        })
    except Exception:
        pass  # Already a member


async def leave_group(group_id: str, user_id: str):
    await get_db().group_members.delete_one({"group_id": group_id, "user_id": user_id})


async def is_member(group_id: str, user_id: str) -> bool:
    doc = await get_db().group_members.find_one({"group_id": group_id, "user_id": user_id})
    return doc is not None


async def get_group_members(group_id: str) -> list[dict]:
    cursor = get_db().group_members.find({"group_id": group_id})
    members = []
    async for doc in cursor:
        user = await get_user_by_id(doc["user_id"])
        if user:
            members.append({
                "user_id": doc["user_id"],
                "name": user["name"],
                "roll_number": user["roll_number"],
                "reputation": user["reputation"],
                "joined_at": doc["joined_at"],
            })
    return members


async def get_user_groups(user_id: str) -> list[str]:
    cursor = get_db().group_members.find({"user_id": user_id})
    ids = []
    async for doc in cursor:
        ids.append(doc["group_id"])
    return ids


async def insert_group_message(meta: dict) -> dict:
    meta["created_at"] = now_ts()
    result = await get_db().group_messages.insert_one(meta)
    doc = await get_db().group_messages.find_one({"_id": result.inserted_id})
    d = _serialize(doc)
    user = await get_user_by_id(d.get("user_id", ""))
    d["author_name"] = user["name"] if user else "Unknown"
    d["roll_number"] = user["roll_number"] if user else ""
    return d


async def get_group_messages(group_id: str, limit: int = 50) -> list[dict]:
    cursor = get_db().group_messages.find(
        {"group_id": group_id}
    ).sort("created_at", -1).limit(limit)
    docs = []
    async for doc in cursor:
        d = _serialize(doc)
        user = await get_user_by_id(d.get("user_id", ""))
        d["author_name"] = user["name"] if user else "Unknown"
        d["roll_number"] = user["roll_number"] if user else ""
        docs.append(d)
    docs.reverse()
    return docs


# ─── Leaderboard ─────────────────────────────────────────────────────────────

async def get_leaderboard(limit: int = 20) -> list[dict]:
    cursor = get_db().users.find({}).sort("reputation", -1).limit(limit)
    docs = []
    rank = 1
    async for doc in cursor:
        d = _serialize(doc)
        d["rank"] = rank
        # Count contributions
        note_count = await get_db().notes.count_documents({"user_id": d["id"]})
        q_count = await get_db().questions.count_documents({"user_id": d["id"]})
        a_count = await get_db().answers.count_documents({"user_id": d["id"], "is_ai": False})
        d["notes_count"] = note_count
        d["questions_count"] = q_count
        d["answers_count"] = a_count
        docs.append(d)
        rank += 1
    return docs
