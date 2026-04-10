import time
import math
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from backend import database as db
from backend.ai import generate_answer_for_question, generate_chatbot_reply, generate_embedding, cosine_similarity
from backend.auth_utils import get_current_user_id, get_optional_user_id

router = APIRouter(tags=["qa"])


# ─── Questions ────────────────────────────────────────────────────────────────

class QuestionCreate(BaseModel):
    title: str
    body: str
    subject: str = ""
    tags: str = ""
    is_anonymous: bool = False


@router.get("/api/questions")
async def list_questions():
    questions = await db.list_questions()
    for q in questions:
        q.pop("embedding", None)
    return {"questions": questions}


@router.post("/api/questions")
async def create_question(req: QuestionCreate, user_id: str = Depends(get_current_user_id)):
    if not req.title.strip() or not req.body.strip():
        raise HTTPException(400, "Title and body required")

    embedding = generate_embedding(f"{req.title} {req.body} {req.tags}")
    qid = await db.insert_question({
        "user_id": user_id,
        "title": req.title.strip(),
        "body": req.body.strip(),
        "subject": req.subject.strip(),
        "tags": req.tags.strip(),
        "is_anonymous": req.is_anonymous,
        "embedding": embedding,
    })

    # Generate AI answer
    ai_answer = await generate_answer_for_question(req.title, req.body)
    await db.insert_answer({
        "question_id": qid,
        "user_id": None,
        "body": ai_answer,
        "is_ai": True,
        "votes": 0,
    })

    await db.add_reputation(user_id, 5)
    return {"id": qid}


@router.get("/api/questions/{question_id}")
async def get_question(question_id: str):
    question = await db.get_question(question_id)
    if not question:
        raise HTTPException(404, "Not found")
    question.pop("embedding", None)

    answers = await db.get_answers_for_question(question_id)

    def rank_score(votes: int, created_at: int) -> float:
        age_hours = (time.time() - created_at) / 3600
        return votes + 1 / math.pow(age_hours + 2, 0.5)

    answers.sort(key=lambda a: (
        -1 if a.get("is_ai") else 0,
        -rank_score(a.get("votes", 0), a.get("created_at", 0))
    ))

    return {"question": question, "answers": answers}


class AnswerCreate(BaseModel):
    body: str


@router.post("/api/questions/{question_id}/answers")
async def post_answer(question_id: str, req: AnswerCreate, user_id: str = Depends(get_current_user_id)):
    if not req.body.strip():
        raise HTTPException(400, "Answer body required")
    await db.insert_answer({
        "question_id": question_id,
        "user_id": user_id,
        "body": req.body.strip(),
        "is_ai": False,
        "votes": 0,
    })
    await db.add_reputation(user_id, 3)
    return {"ok": True}


# ─── Voting ───────────────────────────────────────────────────────────────────

class VoteRequest(BaseModel):
    answer_id: str
    value: int  # 1 or -1


@router.post("/api/questions/vote")
async def vote(req: VoteRequest, user_id: str = Depends(get_current_user_id)):
    if req.value not in (1, -1):
        raise HTTPException(400, "Value must be 1 or -1")

    existing = await db.get_vote(user_id, req.answer_id)
    answer = await db.get_answer(req.answer_id)
    if not answer:
        raise HTTPException(404, "Answer not found")

    if existing:
        if existing["value"] == req.value:
            # Toggle off
            await db.delete_vote(user_id, req.answer_id)
            await db.update_answer_votes(req.answer_id, -req.value)
            if answer.get("user_id"):
                await db.add_reputation(answer["user_id"], -req.value)
        else:
            # Change vote
            await db.upsert_vote(user_id, req.answer_id, req.value)
            await db.update_answer_votes(req.answer_id, req.value * 2)
            if answer.get("user_id"):
                await db.add_reputation(answer["user_id"], req.value * 2)
    else:
        await db.upsert_vote(user_id, req.answer_id, req.value)
        await db.update_answer_votes(req.answer_id, req.value)
        if answer.get("user_id"):
            await db.add_reputation(answer["user_id"], req.value)

    updated = await db.get_answer(req.answer_id)
    return {"votes": updated.get("votes", 0)}


# ─── AI Chat ─────────────────────────────────────────────────────────────────

class ChatMessage(BaseModel):
    question_id: str
    message: str


def _find_relevant_note_context(query: str, notes: list[dict]) -> Optional[str]:
    try:
        query_emb = generate_embedding(query)
        scored = []
        for n in notes:
            emb = n.get("embedding")
            if isinstance(emb, str):
                import json
                emb = json.loads(emb)
            score = cosine_similarity(query_emb, emb or [])
            if score > 0.05:
                text = f"{n['title']}: {n.get('summary','')}\n{(n.get('extracted_text','') or '')[:2000]}"
                scored.append((score, text))
        scored.sort(reverse=True)
        return "\n\n".join(t for _, t in scored[:3]) or None
    except Exception:
        return None


@router.get("/api/chat")
async def get_chat(question_id: str, user_id: str = Depends(get_current_user_id)):
    messages = await db.get_chat_history(user_id, question_id)
    return {"messages": [{"role": m["role"], "content": m["content"], "created_at": m["created_at"]} for m in messages]}


@router.post("/api/chat")
async def send_chat(req: ChatMessage, user_id: str = Depends(get_current_user_id)):
    if not req.message.strip():
        raise HTTPException(400, "message required")

    question = await db.get_question(req.question_id)
    if not question:
        raise HTTPException(404, "Question not found")

    # Find relevant notes for context
    notes = await db.all_notes_for_search()
    note_context = _find_relevant_note_context(
        f"{question['title']} {question['body']} {req.message}", notes
    )

    history = await db.get_chat_history(user_id, req.question_id)
    await db.insert_chat_message(user_id, req.question_id, "user", req.message.strip())

    reply = await generate_chatbot_reply(
        question["title"], question.get("body", ""),
        history, req.message.strip(), note_context
    )
    await db.insert_chat_message(user_id, req.question_id, "model", reply)
    return {"reply": reply}


@router.delete("/api/chat")
async def delete_chat(question_id: str, user_id: str = Depends(get_current_user_id)):
    await db.delete_chat_history(user_id, question_id)
    return {"ok": True}
