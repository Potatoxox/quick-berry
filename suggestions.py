import os
import time
from groq import Groq, RateLimitError, APIConnectionError, APIError
from notes import _extract_json, MODEL, MAX_CHARS

SYSTEM_PROMPT = """You are a study coach for a university student.
You receive a transcript of a lecture or talk. It comes from speech recognition, so it may contain mistakes.

Reply ONLY with a JSON object in exactly this format:
{"revise": [{"topic": "short topic name", "why": "one sentence on what to revise and why it matters"}],
 "questions": ["a question the student could ask the professor"]}

Give 3 to 5 items in "revise": topics that are hard, easy to confuse, or likely to be tested.
Give 4 to 6 items in "questions": thoughtful, specific questions that deepen understanding, not yes/no questions.
Base everything on the transcript. Do not invent facts that are not in it."""


def generate_suggestions(transcript):
    api_key = os.environ.get("GROQ_API_KEY")
    if not api_key:
        raise RuntimeError("GROQ_API_KEY is not set in this terminal")

    client = Groq(api_key=api_key)
    response = client.chat.completions.create(
        model=MODEL,
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": "Transcript:\n" + transcript[-MAX_CHARS:]},
        ],
        temperature=0.4,
        extra_body={"reasoning_effort": "low", "max_completion_tokens": 2500},
    )
    data = _extract_json(response.choices[0].message.content)
    revise = []
    for r in data.get("revise", []):
        if isinstance(r, dict):
            revise.append({"topic": str(r.get("topic", "")), "why": str(r.get("why", ""))})
        else:
            revise.append({"topic": str(r), "why": ""})
    return {"revise": revise, "questions": [str(q) for q in data.get("questions", [])]}


def safe_generate_suggestions(transcript, retries=3):
    """Returns {"revise", "questions"} or {"error": "..."}; never raises."""
    if not transcript.strip():
        return {"error": "No transcript yet."}
    for attempt in range(retries):
        try:
            return generate_suggestions(transcript)
        except RateLimitError:
            time.sleep(3 * 2 ** attempt)
        except APIConnectionError:
            return {"error": "No internet connection to the AI service."}
        except (APIError, ValueError, RuntimeError) as e:
            return {"error": str(e)}
    return {"error": "Rate limit reached. Wait a minute and try again."}