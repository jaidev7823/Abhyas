import json
import os
import shutil
import uuid
import subprocess
from typing import Any, Dict, List, Optional
import logging
import traceback
from fastapi import APIRouter, Depends, UploadFile, File, Form, HTTPException


from app.routers.auth import get_optional_user
from app.services.feature_service import extract_features
from app.services.whisper_service import transcribe_audio
from app.services.scoring_service import calculate_score
from app.services import session_store

router = APIRouter()

TEMP_DIR = os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(__file__))), "temp"
)
os.makedirs(TEMP_DIR, exist_ok=True)

VIDEO_EXTENSIONS = {".mp4", ".webm", ".mov", ".avi", ".mkv", ".m4v", ".flv", ".wmv"}
AUDIO_CONVERT_EXTENSIONS = {".webm", ".ogg", ".mp3", ".m4a", ".aac", ".opus", ".mp4", ".mov"}


def save_upload(file: UploadFile) -> str:
    ext = os.path.splitext(file.filename or "audio.wav")[1] or ".wav"
    filename = f"{uuid.uuid4()}{ext}"
    filepath = os.path.join(TEMP_DIR, filename)
    with open(filepath, "wb") as f:
        shutil.copyfileobj(file.file, f)
    return filepath


def cleanup(path: str):
    try:
        if os.path.exists(path):
            os.remove(path)
    except Exception:
        pass


def is_video_file(filename: str) -> bool:
    ext = os.path.splitext(filename or "")[1].lower()
    return ext in VIDEO_EXTENSIONS


def convert_audio_to_wav(source_path: str) -> str:
    audio_path = os.path.join(TEMP_DIR, f"{uuid.uuid4()}.wav")
    try:
        subprocess.run(
            [
                "ffmpeg", "-y",
                "-i", source_path,
                "-vn",
                "-acodec", "pcm_s16le",
                "-ar", "16000",
                "-ac", "1",
                audio_path,
            ],
            check=True,
            capture_output=True,
            timeout=120,
        )
        return audio_path
    except subprocess.CalledProcessError as e:
        cleanup(audio_path)
        raise HTTPException(status_code=500, detail=f"Failed to convert audio: {e.stderr.decode()[:500]}")
    except subprocess.TimeoutExpired:
        cleanup(audio_path)
        raise HTTPException(status_code=500, detail="Audio conversion timed out")


def should_convert_upload(filename: str) -> bool:
    ext = os.path.splitext(filename or "")[1].lower()
    return ext in AUDIO_CONVERT_EXTENSIONS or ext in VIDEO_EXTENSIONS


def _parse_sentence_ids(raw: Optional[str]) -> List[int]:
    if not raw:
        return []
    try:
        parsed = json.loads(raw)
        if isinstance(parsed, list):
            return [int(x) for x in parsed]
    except Exception:
        pass
    return []


@router.post("/analyze-master")
async def analyze_master(
    audio: UploadFile = File(...),
    user: Optional[Dict[str, Any]] = Depends(get_optional_user),
):
    path = save_upload(audio)
    audio_path = path
    try:
        if should_convert_upload(audio.filename):
            audio_path = convert_audio_to_wav(path)

        features = extract_features(audio_path)
        transcription = transcribe_audio(audio_path)
        reference = {
            "words": transcription["words"],
            "sentences": transcription["sentences"],
            "stt_provider": transcription.get("provider"),
            "stt_model": transcription.get("model"),
            "times": features["times"],
            "rms": features["rms"],
            "pitch": features["pitch"],
            "pause_mask": features["pause_mask"],
            "pause_regions": features["pause_regions"],
            "cps": features["cps"],
            "duration": features["duration"],
            "sample_rate": features["sample_rate"],
        }
        if user:
            try:
                summary = session_store.create_session(
                    filename=audio.filename or "audio.wav",
                    source_path=path,
                    reference=reference,
                    is_video=is_video_file(audio.filename or ""),
                    owner_id=user["id"],
                )
                return {
                    **reference,
                    "session_id": summary["id"],
                    "filename": summary["filename"],
                    "is_video": summary["is_video"],
                    "media_url": summary["media_url"],
                    "created_at": summary["created_at"],
                }
            except Exception as persist_err:
                logger.warning(f"Failed to persist session: {persist_err}")
        return reference
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        cleanup(path)
        if audio_path != path:
            cleanup(audio_path)

# Configure logger
logger = logging.getLogger("compare_attempt")
logging.basicConfig(level=logging.INFO)


@router.post("/compare-attempt")
async def compare_attempt(
    user_audio: UploadFile = File(...),
    master_audio: Optional[UploadFile] = File(None),
    session_id: Optional[str] = Form(None),
    sentence_ids: Optional[str] = Form(None),
    master_start: float = Form(0.0),
    master_end: Optional[float] = Form(None),
    user: Optional[Dict[str, Any]] = Depends(get_optional_user),
):
    logger.info("===== /compare-attempt called =====")

    logger.info(f"Session ID: {session_id}")
    logger.info(f"Master audio filename: {master_audio.filename if master_audio else None}")
    logger.info(f"User audio filename: {user_audio.filename}")
    logger.info(f"Master start: {master_start}")
    logger.info(f"Master end: {master_end}")

    master_path = None
    delete_master_path = False
    master_filename = ""
    master_audio_path = None
    user_path = None
    user_audio_path = None

    try:
        # Resolve master source: prefer stored session media when session_id is provided
        if session_id:
            if not user:
                raise HTTPException(status_code=401, detail="Login required to access saved sessions")
            try:
                owner = session_store.get_session_owner(session_id)
            except ValueError:
                raise HTTPException(status_code=400, detail="Invalid session ID")
            if owner != user["id"]:
                raise HTTPException(status_code=404, detail="Session not found")
            stored = session_store.get_master_media_path(session_id)
            if stored:
                stored_path, _mime, stored_name = stored
                master_path = str(stored_path)
                master_filename = stored_name
                delete_master_path = False
            elif master_audio is None:
                raise HTTPException(status_code=404, detail="Session not found")

        if master_path is None:
            if master_audio is None:
                raise HTTPException(
                    status_code=400,
                    detail="Either session_id or master_audio must be provided",
                )
            logger.info("Saving uploaded master file...")
            master_path = save_upload(master_audio)
            master_filename = master_audio.filename or "audio.wav"
            delete_master_path = True

        logger.info("Saving uploaded user file...")
        user_path = save_upload(user_audio)

        # Extract audio from video/compressed formats into temp WAV if needed
        master_audio_path = master_path
        if should_convert_upload(master_filename) or should_convert_upload(master_path):
            logger.info("Converting master upload to wav...")
            master_audio_path = convert_audio_to_wav(master_path)

        user_audio_path = user_path
        if should_convert_upload(user_audio.filename):
            logger.info("Converting user upload to wav...")
            user_audio_path = convert_audio_to_wav(user_path)

        # Duration logic
        master_duration = None
        if master_end is not None and master_end > master_start:
            master_duration = master_end - master_start

        logger.info(f"Calculated master duration: {master_duration}")

        # Extract features
        logger.info("Extracting master features...")
        m_feat = extract_features(
            master_audio_path,
            offset=master_start,
            duration=master_duration
        )

        logger.info("Extracting user features...")
        u_feat = extract_features(user_audio_path)

        # Calculate score
        logger.info("Calculating comparison score...")
        score = calculate_score(m_feat, u_feat)

        attempt_ref = {
            "words": [],
            "times": u_feat["times"],
            "rms": u_feat["rms"],
            "pitch": u_feat["pitch"],
            "pause_mask": u_feat["pause_mask"],
            "pause_regions": u_feat["pause_regions"],
            "cps": u_feat["cps"],
            "duration": u_feat["duration"],
            "sample_rate": u_feat["sample_rate"],
        }

        response = {
            **score,
            "attempt": attempt_ref,
        }

        if session_id:
            try:
                save_audio_path = user_audio_path if (user_audio_path and os.path.isfile(user_audio_path)) else user_path
                save_audio_name = (
                    "attempt.wav"
                    if save_audio_path == user_audio_path and user_audio_path.lower().endswith(".wav")
                    else user_audio.filename
                )
                saved = session_store.add_attempt(
                    session_id=session_id,
                    score=score,
                    attempt_reference=attempt_ref,
                    master_start=master_start,
                    master_end=master_end,
                    sentence_ids=_parse_sentence_ids(sentence_ids),
                    user_audio_path=save_audio_path,
                    user_audio_filename=save_audio_name,
                )
                if saved:
                    response["attempt_id"] = saved["id"]
                    response["attempt_url"] = saved["audio_url"]
                    response["attempt_record"] = saved
            except Exception as persist_err:
                logger.warning(f"Failed to persist attempt: {persist_err}")

        logger.info("Returning response successfully")
        return response

    except HTTPException:
        raise
    except Exception as e:
        logger.error("===== ERROR IN /compare-attempt =====")
        logger.error(str(e))
        logger.error(traceback.format_exc())

        raise HTTPException(
            status_code=500,
            detail={
                "error": str(e),
                "trace": traceback.format_exc(),
            },
        )

    finally:
        logger.info("Cleaning up uploaded files...")

        if master_path and delete_master_path:
            cleanup(master_path)

        if master_audio_path and master_audio_path != master_path:
            cleanup(master_audio_path)

        if user_path:
            cleanup(user_path)

        if user_audio_path and user_audio_path != user_path:
            cleanup(user_audio_path)

        logger.info("===== /compare-attempt finished =====")
