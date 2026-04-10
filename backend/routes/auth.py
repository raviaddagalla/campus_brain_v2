from fastapi import APIRouter, Cookie, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from typing import Optional

from backend import database as db
from backend.auth_utils import create_token, decode_token

router = APIRouter(prefix="/api/auth", tags=["auth"])


class LoginRequest(BaseModel):
    roll_number: str
    name: Optional[str] = ""
    branch: Optional[str] = "CSE"


@router.post("")
async def login(req: LoginRequest, response: Response):
    if not req.roll_number.strip():
        return JSONResponse({"error": "Roll number required"}, status_code=400)
    user = await db.get_or_create_user(
        req.roll_number.strip(),
        req.name.strip() or req.roll_number.strip(),
        req.branch or "CSE",
    )
    token = create_token(user["id"])
    response.set_cookie("uid", token, httponly=False, path="/", max_age=60 * 60 * 24 * 30, samesite="lax")
    return {"user": user}


@router.get("")
async def get_me(uid: Optional[str] = Cookie(default=None)):
    if not uid:
        return {"user": None}
    user_id = decode_token(uid)
    if not user_id:
        return {"user": None}
    user = await db.get_user_by_id(user_id)
    return {"user": user}


@router.delete("")
async def logout(response: Response):
    response.delete_cookie("uid")
    return {"ok": True}
