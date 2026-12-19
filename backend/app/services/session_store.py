import json
import mimetypes
import os
import re
import shutil
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from app.core.config import BACKEND_DIR
from app.services import db

SESSIONS_DIR = BACKEND_DIR / "data" / "sessions"
SESSIONS_DIR.mkdir(parents=True, exist_ok=True)

_ID_RE = re.compile(r"^[a-zA-Z0-9_-]{1,64}$")
_lock = threading.Lock()

MEDIA_MIME_OVERRIDES = {
    ".mp4": "video/mp4",
    ".webm": "video/webm",
    ".mov": "video/quicktime",
    ".mkv": "video/x-matroska",
    ".avi": "video/x-msvideo",
    ".m4a": "audio/mp4",
    ".mp3": "audio/mpeg",
    ".wav": "audio/wav",
    ".ogg": "audio/ogg",
    ".opus": "audio/ogg",
    ".flac": "audio/flac",
    ".aac": "audio/aac",
}


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _validate_id(value: str, label: str = "id") -> str:
    if not value or not _ID_RE.match(value):
        raise ValueError(f"Invalid {label}")
    return value


def _session_dir(session_id: str) -> Path:
    sid = _validate_id(session_id, "session_id")
    path = (SESSIONS_DIR / sid).resolve()
    if SESSIONS_DIR.resolve() not in path.parents:
        raise ValueError("Invalid session path")
    return path


def _guess_mime(path: Path, is_video: bool = False) -> str:
    ext = path.suffix.lower()
    if ext == ".webm" and not is_video:
        return "audio/webm"
    if ext == ".mp4" and not is_video:
        return "audio/mp4"
    if ext in MEDIA_MIME_OVERRIDES:
        return MEDIA_MIME_OVERRIDES[ext]
    guessed, _ = mimetypes.guess_type(str(path))
    return guessed or ("video/mp4" if is_video else "application/octet-stream")


def _write_json_atomic(path: Path, data: Dict[str, Any]) -> None:
    tmp_path = path.with_suffix(".json.tmp")
    with open(tmp_path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)
    os.replace(tmp_path, path)


def _read_session_raw(session_id: str) -> Optional[Dict[str, Any]]:
    sdir = _session_dir(session_id)
    meta_path = sdir / "session.json"
    if not meta_path.is_file():
        return None
    with open(meta_path, "r", encoding="utf-8") as f:
        return json.load(f)


def _attempt_to_public(session_id: str, attempt: Dict[str, Any]) -> Dict[str, Any]:
    audio_file = attempt.get("audio_file")
    return {
        "id": attempt["id"],
        "created_at": attempt["created_at"],
        "sentence_ids": attempt.get("sentence_ids", []),
        "master_start": attempt.get("master_start", 0.0),
        "master_end": attempt.get("master_end"),
        "score": attempt["score"],
        "attempt_reference": attempt.get("attempt_reference"),
        "audio_url": (
            f"/sessions/{session_id}/attempts/{attempt['id']}/audio"
            if audio_file
            else None
        ),
    }


def _build_summary(data: Dict[str, Any]) -> Dict[str, Any]:
    attempts = data.get("attempts", [])
    scores = [
        float(a["score"]["overall"])
        for a in attempts
        if isinstance(a.get("score"), dict) and "overall" in a["score"]
    ]
    ref = data.get("reference") or {}
    return {
        "id": data["id"],
        "filename": data.get("filename", "Untitled Session"),
        "is_video": bool(data.get("is_video", False)),
        "duration": float(ref.get("duration", 0.0)),
        "sentence_count": len(ref.get("sentences") or []),
        "word_count": len(ref.get("words") or []),
        "attempt_count": len(attempts),
        "best_score": max(scores) if scores else None,
        "latest_score": scores[-1] if scores else None,
        "created_at": data.get("created_at"),
        "updated_at": data.get("updated_at") or data.get("created_at"),
        "media_url": f"/sessions/{data['id']}/media",
    }


def create_session(
    filename: str,
    source_path: str,
    reference: Dict[str, Any],
    is_video: bool,
    owner_id: Optional[str] = None,
) -> Dict[str, Any]:
    session_id = uuid.uuid4().hex
    now = _now_iso()
    safe_name = os.path.basename(filename or "audio.wav") or "audio.wav"
    ext = Path(safe_name).suffix.lower() or Path(source_path).suffix.lower() or ".wav"
    master_file = f"master{ext}"

    sdir = _session_dir(session_id)
    with _lock:
        sdir.mkdir(parents=True, exist_ok=True)
        (sdir / "attempts").mkdir(exist_ok=True)
        shutil.copy2(source_path, sdir / master_file)

        data: Dict[str, Any] = {
            "id": session_id,
            "owner_id": owner_id,
            "filename": safe_name,
            "is_video": bool(is_video),
            "master_file": master_file,
            "created_at": now,
            "updated_at": now,
            "reference": reference,
            "attempts": [],
        }
        _write_json_atomic(sdir / "session.json", data)

    if owner_id:
        db.set_session_owner(session_id, owner_id)

    return _build_summary(data)


def get_session_owner(session_id: str) -> Optional[str]:
    owner = db.get_session_owner(session_id)
    if owner is not None:
        return owner
    with _lock:
        data = _read_session_raw(session_id)
    if not data:
        return None
    return data.get("owner_id")


def list_sessions(owner_id: Optional[str] = None) -> List[Dict[str, Any]]:
    summaries: List[Dict[str, Any]] = []
    if not SESSIONS_DIR.exists():
        return summaries

    with _lock:
        for entry in SESSIONS_DIR.iterdir():
            if not entry.is_dir() or not _ID_RE.match(entry.name):
                continue
            meta_path = entry / "session.json"
            if not meta_path.is_file():
                continue
            try:
                with open(meta_path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                session_owner = db.get_session_owner(data["id"]) or data.get("owner_id")
                if owner_id is not None and session_owner != owner_id:
                    continue
                summaries.append(_build_summary(data))
            except Exception:
                continue

    summaries.sort(key=lambda item: item.get("updated_at") or "", reverse=True)
    return summaries


def get_session(session_id: str) -> Optional[Dict[str, Any]]:
    with _lock:
        data = _read_session_raw(session_id)
    if not data:
        return None
    attempts = [
        _attempt_to_public(data["id"], a)
        for a in reversed(data.get("attempts", []))
    ]
    return {
        **_build_summary(data),
        "reference": data.get("reference"),
        "attempts": attempts,
    }


def get_master_media_path(session_id: str) -> Optional[Tuple[Path, str, str]]:
    with _lock:
        data = _read_session_raw(session_id)
    if not data:
        return None
    master_file = data.get("master_file")
    if not master_file:
        return None
    sdir = _session_dir(session_id)
    path = (sdir / master_file).resolve()
    if sdir.resolve() not in path.parents or not path.is_file():
        return None
    is_video = bool(data.get("is_video", False))
    return path, _guess_mime(path, is_video=is_video), data.get("filename", master_file)


def add_attempt(
    session_id: str,
    score: Dict[str, Any],
    attempt_reference: Dict[str, Any],
    master_start: float,
    master_end: Optional[float],
    sentence_ids: List[int],
    user_audio_path: Optional[str] = None,
    user_audio_filename: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    attempt_id = uuid.uuid4().hex
    now = _now_iso()

    with _lock:
        data = _read_session_raw(session_id)
        if not data:
            return None

        sdir = _session_dir(session_id)
        attempts_dir = sdir / "attempts"
        attempts_dir.mkdir(exist_ok=True)

        audio_file: Optional[str] = None
        if user_audio_path and os.path.isfile(user_audio_path):
            ext = (
                Path(user_audio_filename or "").suffix.lower()
                or Path(user_audio_path).suffix.lower()
                or ".webm"
            )
            audio_file = f"{attempt_id}{ext}"
            shutil.copy2(user_audio_path, attempts_dir / audio_file)

        attempt = {
            "id": attempt_id,
            "created_at": now,
            "sentence_ids": sentence_ids,
            "master_start": float(master_start),
            "master_end": float(master_end) if master_end is not None else None,
            "score": score,
            "attempt_reference": attempt_reference,
            "audio_file": audio_file,
        }
        data.setdefault("attempts", []).append(attempt)
        data["updated_at"] = now
        _write_json_atomic(sdir / "session.json", data)

    return _attempt_to_public(session_id, attempt)


def _sniff_audio_mime(path: Path, fallback_ext_mime: str) -> str:
    try:
        with open(path, "rb") as f:
            head = f.read(16)
        if head.startswith(b"\x1a\x45\xdf\xa3"):
            return "audio/webm"
        if head.startswith(b"OggS"):
            return "audio/ogg"
        if head.startswith(b"RIFF") and head[8:12] == b"WAVE":
            return "audio/wav"
        if head[4:8] == b"ftyp":
            return "audio/mp4"
        if head.startswith(b"fLaC"):
            return "audio/flac"
        if head.startswith(b"ID3") or (len(head) >= 2 and head[0] == 0xFF and (head[1] & 0xE0) == 0xE0):
            return "audio/mpeg"
    except Exception:
        pass
    return fallback_ext_mime


def get_attempt_audio_path(
    session_id: str, attempt_id: str
) -> Optional[Tuple[Path, str, str]]:
    aid = _validate_id(attempt_id, "attempt_id")
    with _lock:
        data = _read_session_raw(session_id)
    if not data:
        return None
    attempt = next(
        (a for a in data.get("attempts", []) if a.get("id") == aid),
        None,
    )
    if not attempt or not attempt.get("audio_file"):
        return None
    sdir = _session_dir(session_id)
    attempts_dir = (sdir / "attempts").resolve()
    path = (attempts_dir / attempt["audio_file"]).resolve()
    if attempts_dir not in path.parents or not path.is_file():
        return None
    fallback_mime = _guess_mime(path, is_video=False)
    return path, _sniff_audio_mime(path, fallback_mime), attempt["audio_file"]


def delete_session(session_id: str) -> bool:
    with _lock:
        sdir = _session_dir(session_id)
        if not sdir.is_dir():
            return False
        shutil.rmtree(sdir)
    db.delete_session_owner(session_id)
    return True
