import json
import os
import time
from groq import Groq, RateLimitError, APIConnectionError, APIError

MODEL = "openai/gpt-oss-120b"   # if slow or rate-limited, try "openai/gpt-oss-20b"
MAX_CHARS = 8000                # only the latest part of a very long transcript is sent

SYSTEM_PROMPT = """You are a note-taking assistant for a university student.
You receive a transcript of a lecture or talk. It comes from speech recognition, so it may contain mistakes. It may be in English or Urdu.

Write in the same language as the transcript.
Reply ONLY with a JSON object in exactly this format:
{"summary": "3-5 sentence summary", "key_points": ["point 1", "point 2"]}
Give 4 to 8 key points. Do not invent facts that are not in the transcript."""


def _extract_json(text):
    # Take everything from the first { to the last }, in case the model adds extra words
    start = text.find("{")
    end = text.rfind("}")
    if start == -1 or end == -1:
        raise ValueError("The model did not return JSON")
    return json.loads(text[start:end + 1])


def generate_notes(transcript, language):
    api_key = os.environ.get("GROQ_API_KEY")
    if not api_key:
        raise RuntimeError("GROQ_API_KEY is not set in this terminal")

    client = Groq(api_key=api_key)
    lang_name = "Urdu" if language == "ur" else "English"
    text = transcript[-MAX_CHARS:]

    response = client.chat.completions.create(
        model=MODEL,
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": f"Transcript language: {lang_name}\n\nTranscript:\n{text}"},
        ],
        temperature=0.3,
        extra_body={"reasoning_effort": "low", "max_completion_tokens": 2500},
    )
    data = _extract_json(response.choices[0].message.content)
    return {
        "summary": str(data.get("summary", "")),
        "key_points": [str(p) for p in data.get("key_points", [])],
    }
def safe_generate_notes(transcript, language, retries=3):
    """Returns {"summary", "key_points"} or {"error": "..."}; never raises."""
    if not transcript.strip():
        return {"error": "No transcript yet."}
    for attempt in range(retries):
        try:
            return generate_notes(transcript, language)
        except RateLimitError:
            time.sleep(3 * 2 ** attempt)          # 3s, 6s, 12s
        except APIConnectionError:
            return {"error": "No internet connection to the AI service."}
        except (APIError, ValueError, RuntimeError) as e:
            return {"error": str(e)}
    return {"error": "Rate limit reached. Wait a minute and try again."}

