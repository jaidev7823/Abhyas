import os
from pathlib import Path

from dotenv import load_dotenv

BACKEND_DIR = Path(__file__).resolve().parent.parent.parent
load_dotenv(BACKEND_DIR / ".env")

TARGET_SR = 16000

APP_ENV = os.getenv("APP_ENV", "dev").strip().lower()
IS_PROD = APP_ENV in {"prod", "production"}


def _float(name: str, default: float) -> float:
    try:
        return float(os.getenv(name, default))
    except ValueError:
        return float(default)


# --- Shared speech-to-text settings -----------------------------------------
# Empty = auto-detect the language. Do NOT set this to "en" for mixed
# Hindi/English audio: Whisper then decodes everything as English.
WHISPER_LANGUAGE = os.getenv("WHISPER_LANGUAGE", "").strip() or None
# Timeout used for connecting (and for the short Gemini prompt request).
STT_CONNECT_TIMEOUT = _float("WHISPER_TIMEOUT", 5.0)
# Reading a transcription can take a while, so it gets its own budget.
STT_READ_TIMEOUT = _float("STT_READ_TIMEOUT", 300.0)

# --- Local Whisper server (hwdsl2/whisper-server, OpenAI compatible) --------
WHISPER_URL = os.getenv("WHISPER_URL", "http://127.0.0.1:9000/v1/audio/transcriptions")
WHISPER_MODEL = os.getenv("WHISPER_MODEL", "whisper-1")
WHISPER_API_KEY = os.getenv("WHISPER_API_KEY", "")

# --- FreeModel (only used when a URL and model are configured) --------------
FREEMODEL_URL = os.getenv("FREEMODEL_URL", "")
FREEMODEL_MODEL = os.getenv("FREEMODEL_MODEL", "")
FREEMODEL_API_KEY = os.getenv("FREEMODEL_API_KEY", "")

# --- DeepInfra --------------------------------------------------------------
DEEPINFRA_URL = os.getenv(
    "DEEPINFRA_URL", "https://api.deepinfra.com/v1/openai/audio/transcriptions"
)
DEEPINFRA_MODEL = os.getenv("DEEPINFRA_MODEL", "openai/whisper-large-v3")
DEEPINFRA_API_KEY = os.getenv("DEEPINFRA_API_KEY", "")

# --- Groq -------------------------------------------------------------------
GROQ_URL = os.getenv("GROQ_URL", "https://api.groq.com/openai/v1/audio/transcriptions")
GROQ_MODEL = os.getenv("GROQ_MODEL", "whisper-large-v3")
GROQ_API_KEY = os.getenv("GROQ_API_KEY", "")

# --- Gemini (OpenAI-compatible chat completions endpoint) --------------------
GEMINI_URL = os.getenv(
    "GEMINI_URL",
    "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions",
)
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
GEMINI_TIMEOUT = _float("GEMINI_TIMEOUT", 8.0)

# --- OpenAI (production fallback) --------------------------------------------
OPENAI_URL = os.getenv(
    "OPENAI_URL", "https://api.openai.com/v1/audio/transcriptions"
)
OPENAI_MODEL = os.getenv("OPENAI_MODEL", "whisper-1")
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "")

# --- Provider order ---------------------------------------------------------
# In dev the local Whisper server is the last resort; in prod there is no local
# server, so OpenAI takes that slot instead. Override with STT_PROVIDER_ORDER.
_DEFAULT_CHAIN_DEV = ["freemodel", "deepinfra", "groq", "gemini", "local"]
_DEFAULT_CHAIN_PROD = ["freemodel", "deepinfra", "groq", "gemini", "openai"]

STT_PROVIDER_ORDER = [
    provider.strip().lower()
    for provider in os.getenv("STT_PROVIDER_ORDER", "").split(",")
    if provider.strip()
] or (_DEFAULT_CHAIN_PROD if IS_PROD else _DEFAULT_CHAIN_DEV)
