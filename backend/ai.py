"""
AI module — Gemini integration + local hash-based embeddings.
Falls back gracefully when GEMINI_API_KEY is not set.
"""

import json
import logging
import math
import re
from typing import Optional

from backend.config import get_settings

logger = logging.getLogger("campus_brain.ai")

_genai = None


def _get_genai():
    global _genai
    if _genai is not None:
        return _genai
    cfg = get_settings()
    if not cfg.gemini_api_key:
        return None
    try:
        import google.generativeai as genai
        genai.configure(api_key=cfg.gemini_api_key)
        _genai = genai
        logger.info("✅  Gemini AI initialised")
    except Exception as e:
        logger.error(f"Gemini init failed: {e}")
        _genai = None
    return _genai


def _clean_json(raw: str) -> str:
    raw = raw.strip()
    raw = re.sub(r"^\uFEFF", "", raw)
    raw = re.sub(r"^```json\s*", "", raw, flags=re.IGNORECASE)
    raw = re.sub(r"^```\s*", "", raw, flags=re.IGNORECASE)
    raw = re.sub(r"```\s*$", "", raw, flags=re.IGNORECASE)
    return raw.strip()


async def _call_gemini(prompt: str) -> Optional[str]:
    genai = _get_genai()
    if not genai:
        return None
    try:
        import asyncio
        model = genai.GenerativeModel("gemini-2.5-flash")
        loop = asyncio.get_event_loop()
        result = await loop.run_in_executor(None, lambda: model.generate_content(prompt))
        return result.text.strip()
    except Exception as e:
        logger.error(f"Gemini call failed: {e}")
        return None


# ─── Fallback helpers ─────────────────────────────────────────────────────────

_STOP_WORDS = {
    "which", "where", "there", "their", "about", "these", "those", "would",
    "could", "should", "being", "because", "through", "during", "between",
    "before", "after", "while", "within", "without", "other", "another",
    "first", "second", "third", "the", "and", "for", "are", "but", "not",
    "you", "all", "any", "can", "its", "was", "has", "had", "him", "his",
    "her", "they", "this", "that", "with", "from", "have", "been", "were",
    "will", "when", "then", "than", "into", "also", "each", "more", "most",
    "some", "such", "over", "just", "very", "much", "many", "well", "even",
    "both", "here", "does", "our", "who", "now", "new", "way", "use", "used",
    "may",
}


def _fallback_summary(text: str) -> dict:
    if not text or len(text) < 50:
        return {"summary": text or "No content to summarize.", "topics": [], "questions": []}

    text_clean = re.sub(r"\s+", " ", text)
    sentences = re.split(r"(?<=[.!?])\s+", text_clean)
    sentences = [s for s in sentences if len(s) > 20]
    summary = " ".join(sentences[:4])

    words = re.findall(r"\b[a-z]{5,}\b", text.lower())
    freq: dict[str, int] = {}
    for w in words:
        if w not in _STOP_WORDS:
            freq[w] = freq.get(w, 0) + 1
    topics = [w for w, _ in sorted(freq.items(), key=lambda x: -x[1])[:6]]

    t0 = topics[0] if topics else "these concepts"
    t1 = topics[1] if len(topics) > 1 else "Y"
    return {
        "summary": summary,
        "topics": topics,
        "questions": [
            "Explain the key concepts discussed in this material.",
            f"What are the main applications of {t0}?",
            f"Compare and contrast {t0} and {t1}.",
            "What are the limitations of the approach described?",
        ],
    }


# ─── Public AI functions ──────────────────────────────────────────────────────

async def generate_note_intelligence(text: str) -> dict:
    truncated = (text or "")[:14000]
    prompt = (
        "You are an academic assistant. Analyze the following study material.\n"
        "Respond ONLY with a single valid JSON object, no markdown, no code fences.\n"
        "Use exactly this structure:\n"
        '{"summary":"4-6 sentence summary","topics":["t1","t2","t3","t4","t5"],'
        '"questions":["q1","q2","q3","q4","q5"]}\n\n'
        f'Study material:\n"""\n{truncated}\n"""'
    )
    raw = await _call_gemini(prompt)
    if not raw:
        return _fallback_summary(truncated)
    try:
        parsed = json.loads(_clean_json(raw))
        return {
            "summary": parsed.get("summary", ""),
            "topics": parsed.get("topics", [])[:8],
            "questions": parsed.get("questions", [])[:6],
        }
    except Exception as e:
        logger.error(f"Note intelligence parse failed: {e}")
        return _fallback_summary(truncated)


async def generate_answer_for_question(title: str, body: str) -> str:
    fallback = (
        "Start by revisiting the core definitions in your notes, then look at "
        "worked examples. Break the problem into smaller parts and combine results."
    )
    prompt = (
        "You are a knowledgeable academic tutor helping an engineering student. "
        "Give a clear, accurate, educational answer (6-10 sentences). "
        "Be specific with definitions, examples, and steps. Do not use generic advice.\n\n"
        f"Question: {title}\nDetails: {body or 'no additional details'}\n\nAnswer:"
    )
    raw = await _call_gemini(prompt)
    return raw or fallback


async def generate_chatbot_reply(
    question_title: str,
    question_body: str,
    history: list[dict],
    user_message: str,
    note_context: Optional[str] = None,
) -> str:
    fallback = "I could not generate a response. Please try again."
    parts = []
    if note_context and len(note_context.strip()) > 50:
        parts.append("STUDENT UPLOADED NOTES — Base your answer STRICTLY on these. Do not invent anything not present.\n")
        parts.append(f"=== NOTES START ===\n{note_context}\n=== NOTES END ===\n")
    parts.append(f"Question: {question_title}\n")
    if question_body:
        parts.append(f"Details: {question_body}\n")
    if history:
        parts.append("\nPrevious conversation:\n")
        for h in history[-6:]:
            prefix = "Student: " if h["role"] == "user" else "Tutor: "
            parts.append(prefix + h["content"] + "\n")
    parts.append(f"\nStudent asks: {user_message}\n\n")
    parts.append("Answer as a concise, accurate tutor. Reference notes if provided.")
    raw = await _call_gemini("".join(parts))
    return raw or fallback


# ─── PDF + Image text extraction ─────────────────────────────────────────────

async def extract_pdf_text(data: bytes) -> str:
    try:
        import pdfplumber
        import io
        text_parts = []
        with pdfplumber.open(io.BytesIO(data)) as pdf:
            for page in pdf.pages:
                t = page.extract_text()
                if t:
                    text_parts.append(t)
        result = "\n".join(text_parts).strip()
        if len(result) > 50:
            return result
    except ImportError:
        pass
    except Exception as e:
        logger.error(f"pdfplumber failed: {e}")

    # Fallback: try pypdf
    try:
        import pypdf
        import io
        reader = pypdf.PdfReader(io.BytesIO(data))
        texts = []
        for page in reader.pages:
            t = page.extract_text()
            if t:
                texts.append(t)
        result = "\n".join(texts).strip()
        if len(result) > 50:
            return result
    except Exception as e:
        logger.error(f"pypdf failed: {e}")

    return ""


async def extract_image_text(data: bytes, mime_type: str) -> str:
    genai = _get_genai()
    if not genai:
        return ""
    try:
        import base64
        import asyncio
        b64 = base64.b64encode(data).decode()
        model = genai.GenerativeModel("gemini-1.5-flash")
        loop = asyncio.get_event_loop()
        result = await loop.run_in_executor(
            None,
            lambda: model.generate_content([
                {"inline_data": {"data": b64, "mime_type": mime_type}},
                "Extract ALL text from this image exactly as written. Include headings, bullet points, equations. Output plain text only.",
            ])
        )
        return result.text.strip()
    except Exception as e:
        logger.error(f"Image OCR failed: {e}")
        return ""


# ─── Embeddings (local hash-based, no external API needed) ──────────────────

def generate_embedding(text: str) -> list[float]:
    dim = 256
    vec = [0.0] * dim

    if not text:
        return vec

    tokens = re.findall(r"\b[a-z]{2,}\b", text.lower())

    for tok in tokens:
        if tok in _STOP_WORDS:
            continue
        # Hash 1 — polynomial
        h1 = 0
        for ch in tok:
            h1 = (31 * h1 + ord(ch)) & 0xFFFFFFFF
        vec[h1 % dim] += 1.0
        # Hash 2 — FNV-1a
        h2 = 0x811C9DC5
        for ch in tok:
            h2 ^= ord(ch)
            h2 = (h2 * 0x01000193) & 0xFFFFFFFF
        vec[h2 % dim] += 0.7

    # Bigrams
    for i in range(len(tokens) - 1):
        if tokens[i] in _STOP_WORDS or tokens[i + 1] in _STOP_WORDS:
            continue
        bigram = tokens[i] + "_" + tokens[i + 1]
        h = 0
        for ch in bigram:
            h = (31 * h + ord(ch)) & 0xFFFFFFFF
        vec[h % dim] += 1.5

    norm = math.sqrt(sum(v * v for v in vec)) or 1.0
    return [v / norm for v in vec]


def cosine_similarity(a: list[float], b: list[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    return max(0.0, min(1.0, dot))
