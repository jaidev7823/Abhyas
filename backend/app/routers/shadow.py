import os
import shutil
import uuid
import subprocess
from typing import Optional
import logging
import traceback
from fastapi import APIRouter, UploadFile, File, Form, HTTPException


from app.services.feature_service import extract_features
from app.services.whisper_service import transcribe_audio
from app.services.scoring_service import calculate_score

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
    audio_path = source_path.rsplit(".", 1)[0] + ".wav"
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
        raise HTTPException(status_code=500, detail=f"Failed to convert audio: {e.stderr.decode()[:500]}")
    except subprocess.TimeoutExpired:
        raise HTTPException(status_code=500, detail="Audio conversion timed out")


def should_convert_upload(filename: str) -> bool:
    ext = os.path.splitext(filename or "")[1].lower()
    return ext in AUDIO_CONVERT_EXTENSIONS or ext in VIDEO_EXTENSIONS


@router.post("/analyze-master")
async def analyze_master(audio: UploadFile = File(...)):
    path = save_upload(audio)
    audio_path = path
    try:
        if should_convert_upload(audio.filename):
            audio_path = convert_audio_to_wav(path)
            if audio_path != path:
                cleanup(path)

        features = extract_features(audio_path)
        transcription = transcribe_audio(audio_path)
        return {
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
    master_audio: UploadFile = File(...),
    user_audio: UploadFile = File(...),
    master_start: float = Form(0.0),
    master_end: Optional[float] = Form(None),
):
    logger.info("===== /compare-attempt called =====")

    logger.info(f"Master audio filename: {master_audio.filename}")
    logger.info(f"User audio filename: {user_audio.filename}")
    logger.info(f"Master start: {master_start}")
    logger.info(f"Master end: {master_end}")

    master_path = None
    master_audio_path = None
    user_path = None
    user_audio_path = None

    try:
        # Save uploads
        logger.info("Saving uploaded files...")
        master_path = save_upload(master_audio)
        user_path = save_upload(user_audio)

        # Extract audio from video if needed
        master_audio_path = master_path
        if should_convert_upload(master_audio.filename):
            logger.info("Converting master upload to wav...")
            master_audio_path = convert_audio_to_wav(master_path)
            if master_audio_path != master_path:
                cleanup(master_path)
                master_path = None

        user_audio_path = user_path
        if should_convert_upload(user_audio.filename):
            logger.info("Converting user upload to wav...")
            user_audio_path = convert_audio_to_wav(user_path)
            if user_audio_path != user_path:
                cleanup(user_path)
                user_path = None

        logger.info(f"Master saved at: {master_path}")
        logger.info(f"Master audio path: {master_audio_path}")
        logger.info(f"User saved at: {user_path}")
        logger.info(f"User audio path: {user_audio_path}")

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

        logger.info("Master features extracted successfully")
        logger.info(f"Master duration: {m_feat.get('duration')}")
        logger.info(f"Master sample rate: {m_feat.get('sample_rate')}")

        logger.info("Extracting user features...")
        u_feat = extract_features(user_audio_path)

        logger.info("User features extracted successfully")
        logger.info(f"User duration: {u_feat.get('duration')}")
        logger.info(f"User sample rate: {u_feat.get('sample_rate')}")

        # Debug feature lengths
        logger.info(f"User RMS length: {len(u_feat.get('rms', []))}")
        logger.info(f"User pitch length: {len(u_feat.get('pitch', []))}")
        logger.info(f"User times length: {len(u_feat.get('times', []))}")

        # Calculate score
        logger.info("Calculating comparison score...")
        score = calculate_score(m_feat, u_feat)

        logger.info("Score calculated successfully")
        logger.info(f"Score output: {score}")

        response = {
            **score,
            "attempt": {
                "words": [],
                "times": u_feat["times"],
                "rms": u_feat["rms"],
                "pitch": u_feat["pitch"],
                "pause_mask": u_feat["pause_mask"],
                "pause_regions": u_feat["pause_regions"],
                "cps": u_feat["cps"],
                "duration": u_feat["duration"],
                "sample_rate": u_feat["sample_rate"],
            },
        }

        logger.info("Returning response successfully")
        return response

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

        if master_path:
            cleanup(master_path)
            logger.info(f"Deleted master file: {master_path}")

        if master_audio_path and master_audio_path != master_path:
            cleanup(master_audio_path)
            logger.info(f"Deleted extracted audio: {master_audio_path}")

        if user_path:
            cleanup(user_path)
            logger.info(f"Deleted user file: {user_path}")

        if user_audio_path and user_audio_path != user_path:
            cleanup(user_audio_path)
            logger.info(f"Deleted converted user audio: {user_audio_path}")

        logger.info("===== /compare-attempt finished =====")
