import base64
import json
import logging
import os
import re
import subprocess
import tempfile

import httpx

from app.core import config as cfg

logger = logging.getLogger("stt")


class STTError(RuntimeError):
    """Raised when every speech-to-text provider in the chain fails."""


class _ProviderSkipped(Exception):
    """Provider is not configured, so it is not an error."""


# --- Audio helpers ----------------------------------------------------------

def _normalized_wav(audio_path: str) -> str:
    """Convert to 16 kHz mono wav so every provider accepts the upload."""
    fd, out_path = tempfile.mkstemp(suffix=".wav")
    os.close(fd)
    try:
        subprocess.run(
            ["ffmpeg", "-y", "-loglevel", "error", "-i", audio_path,
             "-ar", "16000", "-ac", "1", out_path],
            check=True,
        )
        return out_path
    except Exception as exc:  # ffmpeg missing or unreadable file
        logger.warning("Could not normalize audio, sending original: %s", exc)
        os.unlink(out_path)
        return audio_path


# --- Response parsing -------------------------------------------------------

def _clean_word(item) -> dict | None:
    if not isinstance(item, dict):
        return None
    text = (item.get("word") or item.get("text") or "").strip()
    if not text:
        return None
    start, end = item.get("start"), item.get("end")
    if start is None or end is None:
        return None
    start, end = float(start), float(end)
    if end < start:
        end = start
    return {"word": text, "start": start, "end": end}


def _approximate_words(segment: dict) -> list[dict]:
    """Split a segment's text and spread its timestamps across the tokens."""
    text = (segment.get("text") or "").strip()
    start, end = segment.get("start"), segment.get("end")
    if not text or start is None or end is None:
        return []
    tokens = text.split()
    weights = [len(token) + 1 for token in tokens]
    total = float(sum(weights))
    span = float(end) - float(start)
    words, cursor = [], float(start)
    for token, weight in zip(tokens, weights):
        duration = span * weight / total
        words.append({"word": token, "start": cursor, "end": cursor + duration})
        cursor += duration
    return words


def _words_from_payload(payload: dict) -> list[dict]:
    words = [w for w in (_clean_word(i) for i in payload.get("words") or []) if w]
    if words:
        return words

    for segment in payload.get("segments") or []:
        words.extend(w for w in (_clean_word(i) for i in segment.get("words") or []) if w)
    if words:
        return words

    for segment in payload.get("segments") or []:
        words.extend(_approximate_words(segment))
    return words


# --- Providers --------------------------------------------------------------

def _openai_compatible(name, url, api_key, model, audio_path, require_key=True):
    if not url:
        raise _ProviderSkipped(f"{name}: no URL configured")
    if require_key and not api_key:
        raise _ProviderSkipped(f"{name}: no API key configured")
    if not model:
        raise _ProviderSkipped(f"{name}: no model configured")

    headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
    data = {
        "model": model,
        "response_format": "verbose_json",
        "timestamp_granularities[]": "word",
    }
    if cfg.WHISPER_LANGUAGE:
        data["language"] = cfg.WHISPER_LANGUAGE

    timeout = httpx.Timeout(
        connect=cfg.STT_CONNECT_TIMEOUT,
        read=cfg.STT_READ_TIMEOUT,
        write=60.0,
        pool=cfg.STT_CONNECT_TIMEOUT,
    )
    with open(audio_path, "rb") as fh:
        response = httpx.post(
            url,
            headers=headers,
            files={"file": (os.path.basename(audio_path), fh, "audio/wav")},
            data=data,
            timeout=timeout,
        )
    if response.is_error:
        raise RuntimeError(f"{name} HTTP {response.status_code}: {response.text[:500]}")
    return _words_from_payload(response.json())


def _freemodel(audio_path):
    return _openai_compatible(
        "freemodel", cfg.FREEMODEL_URL, cfg.FREEMODEL_API_KEY,
        cfg.FREEMODEL_MODEL, audio_path,
    )


def _deepinfra(audio_path):
    return _openai_compatible(
        "deepinfra", cfg.DEEPINFRA_URL, cfg.DEEPINFRA_API_KEY,
        cfg.DEEPINFRA_MODEL, audio_path,
    )


def _groq(audio_path):
    return _openai_compatible(
        "groq", cfg.GROQ_URL, cfg.GROQ_API_KEY, cfg.GROQ_MODEL, audio_path,
    )


def _local(audio_path):
    return _openai_compatible(
        "local", cfg.WHISPER_URL, cfg.WHISPER_API_KEY, cfg.WHISPER_MODEL,
        audio_path, require_key=False,
    )


def _openai(audio_path):
    return _openai_compatible(
        "openai", cfg.OPENAI_URL, cfg.OPENAI_API_KEY, cfg.OPENAI_MODEL, audio_path,
    )


_GEMINI_PROMPT = (
    "Transcribe the speech in this audio exactly as spoken, verbatim. "
    "The speaker may mix Hindi and English (Hinglish): do NOT translate. "
    "Write Hindi words in Devanagari and English words as spoken. "
    "Return ONLY a JSON object, no markdown, "
    'with the shape {"words": [{"word": "...", "start": 0.0, "end": 0.0}]} '
    "where start and end are seconds from the beginning of the audio. "
    "One entry per spoken word, in order. Do not invent words."
)


def _parse_gemini_json(content: str) -> list[dict]:
    content = (content or "").strip()
    content = re.sub(r"^```(?:json)?\s*|\s*```$", "", content, flags=re.MULTILINE)
    try:
        payload = json.loads(content)
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", content, re.DOTALL)
        if not match:
            return []
        payload = json.loads(match.group(0))
    return [w for w in (_clean_word(i) for i in payload.get("words") or []) if w]


def _gemini(audio_path):
    if not cfg.GEMINI_API_KEY:
        raise _ProviderSkipped("gemini: no API key configured")

    with open(audio_path, "rb") as fh:
        audio_b64 = base64.b64encode(fh.read()).decode()

    body = {
        "model": cfg.GEMINI_MODEL,
        "temperature": 0,
        "messages": [{
            "role": "user",
            "content": [
                {"type": "text", "text": _GEMINI_PROMPT},
                {"type": "input_audio",
                 "input_audio": {"data": audio_b64, "format": "wav"}},
            ],
        }],
    }
    timeout = httpx.Timeout(
        connect=cfg.GEMINI_TIMEOUT,
        read=cfg.STT_READ_TIMEOUT,
        write=60.0,
        pool=cfg.GEMINI_TIMEOUT,
    )
    response = httpx.post(
        cfg.GEMINI_URL,
        headers={"Authorization": f"Bearer {cfg.GEMINI_API_KEY}"},
        json=body,
        timeout=timeout,
    )
    response.raise_for_status()
    content = response.json()["choices"][0]["message"]["content"]
    return _parse_gemini_json(content)


_PROVIDERS = {
    "freemodel": _freemodel,
    "deepinfra": _deepinfra,
    "groq": _groq,
    "gemini": _gemini,
    "local": _local,
    "openai": _openai,
}


# --- Public API -------------------------------------------------------------

def _provider_model(name: str) -> str:
    return {
        "freemodel": cfg.FREEMODEL_MODEL,
        "deepinfra": cfg.DEEPINFRA_MODEL,
        "groq": cfg.GROQ_MODEL,
        "gemini": cfg.GEMINI_MODEL,
        "local": cfg.WHISPER_MODEL,
        "openai": cfg.OPENAI_MODEL,
    }.get(name) or "-"


def _transcribe_with_fallback(audio_path: str) -> tuple[str, str, list[dict]]:
    errors = []
    for name in cfg.STT_PROVIDER_ORDER:
        provider = _PROVIDERS.get(name)
        if provider is None:
            logger.warning("Unknown STT provider %r, skipping", name)
            continue
        try:
            words = provider(audio_path)
        except _ProviderSkipped as exc:
            logger.info("STT provider skipped: %s", exc)
            continue
        except Exception as exc:
            logger.warning("STT provider %s failed: %s", name, exc)
            errors.append(f"{name}: {exc}")
            continue

        if not words:
            logger.warning("STT provider %s returned no words", name)
            errors.append(f"{name}: no words")
            continue

        model = _provider_model(name)
        logger.info("STT provider %s (%s) succeeded: %d words", name, model, len(words))
        return name, model, words

    raise STTError("all speech-to-text providers failed: " + "; ".join(errors))


def _make_sentence(words: list[dict], index: int) -> dict:
    return {
        "id": index,
        "index": index,
        "text": " ".join(word["word"] for word in words).strip(),
        "start": words[0]["start"],
        "end": words[-1]["end"],
    }


def _group_sentences(words: list[dict]) -> list[dict]:
    sentences, sentence_words, index, previous_end = [], [], 0, None

    for item in words:
        gap = item["start"] - previous_end if previous_end is not None else 0
        if sentence_words and gap >= 0.9:
            sentences.append(_make_sentence(sentence_words, index))
            index += 1
            sentence_words = []

        sentence_words.append(item)
        previous_end = item["end"]

        duration = sentence_words[-1]["end"] - sentence_words[0]["start"]
        if item["word"].endswith((".", "?", "!")) or duration >= 14:
            sentences.append(_make_sentence(sentence_words, index))
            index += 1
            sentence_words = []

    if sentence_words:
        sentences.append(_make_sentence(sentence_words, index))
    return sentences


def transcribe_audio(audio_path: str) -> dict:
    wav_path = _normalized_wav(audio_path)
    try:
        provider, model, words = _transcribe_with_fallback(wav_path)
    finally:
        if wav_path != audio_path:
            os.unlink(wav_path)
    return {
        "words": words,
        "sentences": _group_sentences(words),
        "provider": provider,
        "model": model,
    }


def transcribe_words(audio_path: str) -> list[dict]:
    return transcribe_audio(audio_path)["words"]
