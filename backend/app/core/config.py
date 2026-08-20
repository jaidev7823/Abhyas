from pathlib import Path

TARGET_SR = 16000

BACKEND_DIR = Path(__file__).resolve().parent.parent.parent
# WHISPER_MODEL_PATH = str(BACKEND_DIR / "models" / "faster-whisper-large-v3")
WHISPER_MODEL_PATH = "/home/jaidev/.cache/huggingface/hub/models--mobiuslabsgmbh--faster-whisper-large-v3-turbo/snapshots/0a363e9161cbc7ed1431c9597a8ceaf0c4f78fcf"
WHISPER_DEVICE = "cuda"
WHISPER_COMPUTE_TYPE = "float16"
