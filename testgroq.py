import time
import numpy as np
from groq_stt import groq_transcribe

# 3 seconds of silence, just to check the connection, key and model
audio = np.zeros(16000 * 3, dtype=np.float32)
t0 = time.perf_counter()
try:
    text = groq_transcribe(audio, "en")
    print(f"OK in {time.perf_counter()-t0:.2f}s, text={text!r}")
except Exception as e:
    print(f"FAILED: {type(e).__name__}: {e}")