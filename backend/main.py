"""
Campus Brain — Collaborative Campus Intelligence Platform
FastAPI + Telethon (Telegram storage) + MongoDB + Gemini AI
"""

import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from backend.config import get_settings
from backend.database import connect_db, disconnect_db
from backend.telegram_client import start_client, stop_client
from backend.routes.auth import router as auth_router
from backend.routes.notes import router as notes_router
from backend.routes.questions import router as questions_router
from backend.routes.other import (
    sessions_router, search_router, leaderboard_router, groups_router
)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)-8s  %(name)s — %(message)s",
)

cfg = get_settings()


@asynccontextmanager
async def lifespan(app: FastAPI):
    await connect_db()
    await start_client()
    yield
    await stop_client()
    await disconnect_db()


app = FastAPI(
    title="Campus Brain",
    description="Collaborative Campus Intelligence — Decentralized Peer-to-Peer Learning Ecosystem with Telegram Storage",
    version="2.0.0",
    lifespan=lifespan,
)

# ─── CORS ─────────────────────────────────────────────────────────────────────
app.add_middleware(
    CORSMiddleware,
    allow_origins=cfg.origins_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ─── API Routes ───────────────────────────────────────────────────────────────
app.include_router(auth_router)
app.include_router(notes_router)
app.include_router(questions_router)
app.include_router(sessions_router)
app.include_router(search_router)
app.include_router(leaderboard_router)
app.include_router(groups_router)


@app.get("/health")
async def health():
    return {"status": "ok", "service": "Campus Brain v2"}


# ─── Serve Frontend SPA ───────────────────────────────────────────────────────
frontend_dir = Path(__file__).parent.parent / "frontend"

if frontend_dir.exists():
    app.mount("/static", StaticFiles(directory=str(frontend_dir)), name="static")

    @app.get("/{full_path:path}", include_in_schema=False)
    async def serve_spa(full_path: str):
        # Don't intercept API routes
        if full_path.startswith("api/") or full_path == "health":
            raise HTTPException(404)
        index = frontend_dir / "index.html"
        if index.exists():
            return FileResponse(str(index))
        raise HTTPException(404, "Frontend not found")
