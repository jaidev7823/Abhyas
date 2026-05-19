import os
import shutil
import uuid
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


@router.post("/analyze-master")
async def analyze_master(audio: UploadFile = File(...)):
    path = save_upload(audio)
    try:
        features = extract_features(path)
        transcription = transcribe_audio(path)
        return {
            "words": transcription["words"],
            "sentences": transcription["sentences"],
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
    user_path = None

    try:
        # Save uploads
        logger.info("Saving uploaded files...")
        master_path = save_upload(master_audio)
        user_path = save_upload(user_audio)

        logger.info(f"Master saved at: {master_path}")
        logger.info(f"User saved at: {user_path}")

        # Duration logic
        master_duration = None
        if master_end is not None and master_end > master_start:
            master_duration = master_end - master_start

        logger.info(f"Calculated master duration: {master_duration}")

        # Extract features
        logger.info("Extracting master features...")
        m_feat = extract_features(
            master_path,
            offset=master_start,
            duration=master_duration
        )

        logger.info("Master features extracted successfully")
        logger.info(f"Master duration: {m_feat.get('duration')}")
        logger.info(f"Master sample rate: {m_feat.get('sample_rate')}")

        logger.info("Extracting user features...")
        u_feat = extract_features(user_path)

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

        if user_path:
            cleanup(user_path)
            logger.info(f"Deleted user file: {user_path}")

        logger.info("===== /compare-attempt finished =====")