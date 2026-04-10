"""
Telegram MTProto engine using Telethon.
Stores files as messages in a private channel — unlimited free BLOB storage.
"""

import asyncio
import io
import logging
import mimetypes
from typing import AsyncIterator, Optional

from telethon import TelegramClient
from telethon.sessions import StringSession
from telethon.tl.types import Message

from backend.config import get_settings

logger = logging.getLogger("campus_brain.telegram")

DOWNLOAD_CHUNK = 1 * 1024 * 1024  # 1 MB

_client: Optional[TelegramClient] = None


# ─── Lifecycle ────────────────────────────────────────────────────────────────

async def start_client():
    global _client
    cfg = get_settings()
    if not cfg.telegram_string_session:
        logger.warning("⚠️  TELEGRAM_STRING_SESSION not set — file upload/download disabled")
        return
    _client = TelegramClient(
        StringSession(cfg.telegram_string_session),
        cfg.telegram_api_id,
        cfg.telegram_api_hash,
    )
    await _client.start()
    me = await _client.get_me()
    logger.info(f"✅  Telegram connected as {me.first_name} (@{me.username})")


async def stop_client():
    if _client:
        await _client.disconnect()


def get_client() -> TelegramClient:
    if not _client:
        raise RuntimeError("Telegram client not initialised. Check TELEGRAM_STRING_SESSION in .env")
    return _client


def is_available() -> bool:
    return _client is not None


# ─── Upload ───────────────────────────────────────────────────────────────────

async def upload_bytes(
    data: bytes,
    filename: str,
    caption: str = "",
) -> dict:
    """
    Upload raw bytes to the Telegram storage channel.
    Returns: {tg_message_id, tg_file_id, tg_access_hash, tg_dc_id, mime_type}
    """
    client = get_client()
    cfg = get_settings()

    buf = io.BytesIO(data)
    buf.name = filename
    buf.seek(0)

    tg_file = await client.upload_file(
        buf,
        file_name=filename,
        part_size_kb=512,
    )

    channel = await client.get_entity(cfg.telegram_storage_channel)
    message: Message = await client.send_file(
        channel,
        tg_file,
        caption=f"📦 {caption or filename}",
        silent=True,
    )

    media = message.media
    doc = getattr(media, "document", None) or getattr(media, "photo", None)

    return {
        "tg_message_id": message.id,
        "tg_file_id": str(getattr(doc, "id", "")),
        "tg_access_hash": str(getattr(doc, "access_hash", "")),
        "tg_dc_id": getattr(doc, "dc_id", 0),
        "mime_type": getattr(doc, "mime_type", None) or _guess_mime(filename),
    }


# ─── Download ─────────────────────────────────────────────────────────────────

async def download_stream(tg_message_id: int) -> AsyncIterator[bytes]:
    """Yield chunks from Telegram for a StreamingResponse — never touches disk."""
    client = get_client()
    cfg = get_settings()

    channel = await client.get_entity(cfg.telegram_storage_channel)
    messages = await client.get_messages(channel, ids=tg_message_id)

    if not messages:
        raise FileNotFoundError(f"Message {tg_message_id} not found in storage channel")

    message = messages if isinstance(messages, Message) else messages[0]

    async for chunk in client.iter_download(message.media, chunk_size=DOWNLOAD_CHUNK):
        yield bytes(chunk)


# ─── Delete ───────────────────────────────────────────────────────────────────

async def delete_message(tg_message_id: int):
    client = get_client()
    cfg = get_settings()
    channel = await client.get_entity(cfg.telegram_storage_channel)
    await client.delete_messages(channel, [tg_message_id])


# ─── Helpers ──────────────────────────────────────────────────────────────────

def _guess_mime(filename: str) -> str:
    mime, _ = mimetypes.guess_type(filename)
    return mime or "application/octet-stream"
