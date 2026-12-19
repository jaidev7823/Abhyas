from typing import Any, Dict

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse

from app.routers.auth import get_current_user, get_current_user_media
from app.services import session_store

router = APIRouter()


def _require_owner(session_id: str, user_id: str) -> None:
    try:
        owner = session_store.get_session_owner(session_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid session ID")
    if owner != user_id:
        raise HTTPException(status_code=404, detail="Session not found")


@router.get("")
async def list_sessions(user: Dict[str, Any] = Depends(get_current_user)):
    return {"sessions": session_store.list_sessions(owner_id=user["id"])}


@router.get("/{session_id}")
async def get_session(
    session_id: str,
    user: Dict[str, Any] = Depends(get_current_user),
):
    _require_owner(session_id, user["id"])
    session = session_store.get_session(session_id)
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")
    return session


@router.get("/{session_id}/media")
async def get_session_media(
    session_id: str,
    user: Dict[str, Any] = Depends(get_current_user_media),
):
    _require_owner(session_id, user["id"])
    result = session_store.get_master_media_path(session_id)
    if not result:
        raise HTTPException(status_code=404, detail="Session media not found")
    path, media_type, filename = result
    return FileResponse(
        path=str(path),
        media_type=media_type,
        filename=filename,
        content_disposition_type="inline",
    )


@router.get("/{session_id}/attempts/{attempt_id}/audio")
async def get_attempt_audio(
    session_id: str,
    attempt_id: str,
    user: Dict[str, Any] = Depends(get_current_user_media),
):
    _require_owner(session_id, user["id"])
    try:
        result = session_store.get_attempt_audio_path(session_id, attempt_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid ID")
    if not result:
        raise HTTPException(status_code=404, detail="Attempt audio not found")
    path, media_type, filename = result
    return FileResponse(
        path=str(path),
        media_type=media_type,
        filename=filename,
        content_disposition_type="inline",
    )


@router.delete("/{session_id}")
async def delete_session(
    session_id: str,
    user: Dict[str, Any] = Depends(get_current_user),
):
    _require_owner(session_id, user["id"])
    deleted = session_store.delete_session(session_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Session not found")
    return {"status": "deleted", "id": session_id}
