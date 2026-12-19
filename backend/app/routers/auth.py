from typing import Any, Dict, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from pydantic import BaseModel

from app.services import db

router = APIRouter()


class CredentialsRequest(BaseModel):
    username: str
    password: str


def _extract_bearer(authorization: Optional[str]) -> Optional[str]:
    if not authorization:
        return None
    parts = authorization.split(" ", 1)
    if len(parts) == 2 and parts[0].lower() == "bearer":
        return parts[1].strip() or None
    return None


def get_optional_user(
    authorization: Optional[str] = Header(None),
) -> Optional[Dict[str, Any]]:
    token = _extract_bearer(authorization)
    if not token:
        return None
    return db.get_user_by_token(token)


def get_current_user(
    authorization: Optional[str] = Header(None),
) -> Dict[str, Any]:
    token = _extract_bearer(authorization)
    user = db.get_user_by_token(token) if token else None
    if not user:
        raise HTTPException(status_code=401, detail="Authentication required")
    return user


def get_current_user_media(
    authorization: Optional[str] = Header(None),
    token: Optional[str] = Query(None),
) -> Dict[str, Any]:
    resolved = _extract_bearer(authorization) or (token.strip() if token else None)
    user = db.get_user_by_token(resolved) if resolved else None
    if not user:
        raise HTTPException(status_code=401, detail="Authentication required")
    return user


@router.post("/register")
async def register(payload: CredentialsRequest):
    try:
        user = db.create_user(payload.username, payload.password)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    token = db.issue_token(user["id"])
    return {"token": token, "user": user}


@router.post("/login")
async def login(payload: CredentialsRequest):
    user = db.authenticate_user(payload.username, payload.password)
    if not user:
        raise HTTPException(status_code=401, detail="Invalid username or password")
    token = db.issue_token(user["id"])
    return {"token": token, "user": user}


@router.post("/logout")
async def logout(authorization: Optional[str] = Header(None)):
    token = _extract_bearer(authorization)
    if token:
        db.revoke_token(token)
    return {"status": "ok"}


@router.get("/me")
async def me(user: Dict[str, Any] = Depends(get_current_user)):
    return {"user": user}
