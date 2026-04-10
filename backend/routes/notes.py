import json
import re
from typing import Optional

from fastapi import APIRouter, Depends, Form, HTTPException, UploadFile, File, Query
from fastapi.responses import StreamingResponse

from backend import database as db
from backend import telegram_client as tg
from backend.ai import (
    extract_pdf_text, extract_image_text,
    generate_note_intelligence, generate_embedding,
)
from backend.auth_utils import get_current_user_id

router = APIRouter(prefix="/api/notes", tags=["notes"])


@router.get("")
async def list_notes(subject: str = Query(default="all")):
    notes = await db.list_notes(subject if subject != "all" else None)
    # Strip embedding from response
    for n in notes:
        n.pop("embedding", None)
    return {"notes": notes}


@router.post("/upload")
async def upload_note(
    title: str = Form(...),
    subject: str = Form(...),
    unit: str = Form(default=""),
    tags: str = Form(default=""),
    text: str = Form(default=""),
    file: Optional[UploadFile] = File(default=None),
    user_id: str = Depends(get_current_user_id),
):
    if not title.strip() or not subject.strip():
        raise HTTPException(400, "Title and subject are required")

    extracted_text = text.strip()
    tg_meta = {}
    original_filename = ""
    extraction_method = "pasted text"

    if file and file.size and file.size > 0:
        data = await file.read()
        original_filename = file.filename or "file"
        name_lower = original_filename.lower()

        # Extract text from file
        if name_lower.endswith(".pdf"):
            pdf_text = await extract_pdf_text(data)
            if len(pdf_text) > 30:
                extracted_text = pdf_text + ("\n\n" + text if text else "")
                extraction_method = "pdf"
            else:
                extraction_method = "pdf-fallback"
        elif re.search(r"\.(txt|md|csv)$", name_lower):
            extracted_text = data.decode("utf-8", errors="replace") + ("\n\n" + text if text else "")
            extraction_method = "text-file"
        elif re.search(r"\.(jpg|jpeg|png|webp|gif)$", name_lower):
            mime_map = {"jpg": "image/jpeg", "jpeg": "image/jpeg", "png": "image/png",
                        "webp": "image/webp", "gif": "image/gif"}
            ext_part = name_lower.rsplit(".", 1)[-1]
            mime = mime_map.get(ext_part, "image/jpeg")
            ocr_text = await extract_image_text(data, mime)
            if len(ocr_text) > 30:
                extracted_text = ocr_text + ("\n\n" + text if text else "")
                extraction_method = "ocr"

        # Upload file to Telegram
        if tg.is_available():
            try:
                caption = f"{subject}/{title} — {original_filename}"
                tg_meta = await tg.upload_bytes(data, original_filename, caption=caption)
            except Exception as e:
                # Non-fatal: file upload failed but we still save the note
                tg_meta = {"error": str(e)}
        else:
            tg_meta = {}

    if not extracted_text or len(extracted_text.strip()) < 20:
        extracted_text = ". ".join(filter(None, [title, subject, unit, tags, text])) + \
                         ". No text content extracted — analysis based on metadata only."
        extraction_method = "metadata-only"

    # Generate AI analysis
    ai = await generate_note_intelligence(extracted_text)
    embedding = generate_embedding(" ".join(filter(None, [title, subject, unit, tags, ai["summary"], extracted_text[:2000]])))

    note = await db.insert_note({
        "user_id": user_id,
        "title": title.strip(),
        "subject": subject.strip(),
        "unit": unit.strip(),
        "tags": tags.strip(),
        "original_filename": original_filename,
        "extracted_text": extracted_text[:50000],
        "summary": ai["summary"],
        "key_topics": ai["topics"],
        "exam_questions": ai["questions"],
        "embedding": embedding,
        "tg_message_id": tg_meta.get("tg_message_id"),
        "tg_file_id": tg_meta.get("tg_file_id"),
        "mime_type": tg_meta.get("mime_type"),
        "file_size": tg_meta.get("size"),
        "extraction_method": extraction_method,
    })

    await db.add_reputation(user_id, 10)
    note.pop("embedding", None)
    note["extraction_method"] = extraction_method
    return {"note": note}


@router.get("/{note_id}/download")
async def download_note_file(note_id: str, user_id: str = Depends(get_current_user_id)):
    note = await db.get_note(note_id)
    if not note:
        raise HTTPException(404, "Note not found")
    if not note.get("tg_message_id"):
        raise HTTPException(404, "No file attached to this note")
    if not tg.is_available():
        raise HTTPException(503, "File storage not configured")

    mime = note.get("mime_type") or "application/octet-stream"
    filename = note.get("original_filename") or "file"

    async def _gen():
        async for chunk in tg.download_stream(note["tg_message_id"]):
            yield chunk

    return StreamingResponse(
        _gen(),
        media_type=mime,
        headers={
            "Content-Disposition": f'inline; filename="{filename}"',
            "Cache-Control": "private, max-age=3600",
        },
    )
