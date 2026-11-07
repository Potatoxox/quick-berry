import io
import os
import wave

import numpy as np
from groq import Groq

_client = None
GROQ_STT_MODEL = "whisper-large-v3-turbo"   # better for Urdu; "whisper-large-v3-turbo" is faster/cheaper


def _get_client():
    global _client
    if _client is None:
        key = os.environ.get("GROQ_API_KEY")
        if not key:
            raise RuntimeError("GROQ_API_KEY not set")
        _client = Groq(api_key=key, timeout=15, max_retries=0)  # fail fast, we have a fallback
    return _client


def _to_wav_bytes(audio, sample_rate=16000):
    """audio: numpy array, float32 in [-1,1] or int16, 16 kHz mono."""
    if audio.dtype != np.int16:
        audio = (np.clip(audio, -1.0, 1.0) * 32767).astype(np.int16)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sample_rate)
        w.writeframes(audio.tobytes())
    return buf.getvalue()


def groq_transcribe(audio, language):
    """language: 'en' or 'ur'. Returns text. Raises on any failure."""
    wav = _to_wav_bytes(audio)
    result = _get_client().audio.transcriptions.create(
        file=("chunk.wav", wav),
        model=GROQ_STT_MODEL,
        language=language,
        response_format="json",
        temperature=0,
    )
    return result.text.strip()