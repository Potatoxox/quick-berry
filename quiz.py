import json
import os
import re
import time

import groq
from groq import Groq

MODEL = "openai/gpt-oss-120b"
MAX_CHARS = 12000          # keep the newest part of a long transcript
_client = None


def _get_client():
    global _client
    if _client is None:
        key = os.environ.get("GROQ_API_KEY")
        if not key:
            raise RuntimeError("GROQ_API_KEY not set")
        _client = Groq(api_key=key, timeout=30, max_retries=0)
    return _client


def _extract_json(text):
    """Tolerate extra text or code fences around the JSON."""
    text = re.sub(r"```(?:json)?", "", text)
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end == -1:
        raise ValueError("no JSON found")
    return json.loads(text[start:end + 1])


def _ask(system, user, retries=3):
    last = None
    for attempt in range(retries):
        try:
            resp = _get_client().chat.completions.create(
                model=MODEL,
                messages=[{"role": "system", "content": system},
                          {"role": "user", "content": user}],
                temperature=0.3,
            )
            return resp.choices[0].message.content
        except groq.RateLimitError as e:
            last = e
            time.sleep(2 * (attempt + 1))
    raise last


def _friendly_error(e):
    if isinstance(e, RuntimeError):
        return "GROQ_API_KEY is not set."
    if isinstance(e, groq.AuthenticationError):
        return "Groq rejected the API key."
    if isinstance(e, groq.RateLimitError):
        return "Rate limit reached. Wait a minute and try again."
    if isinstance(e, groq.APIConnectionError):
        return "No internet connection."
    if isinstance(e, (ValueError, KeyError, json.JSONDecodeError)):
        return "The AI returned an invalid quiz. Please try again."
    return f"Quiz error: {type(e).__name__}"


QUIZ_SYSTEM = (
    "You are a study assistant for students. Create a quiz ONLY from the lecture "
    "transcript the user gives you. Do not use outside facts. The transcript may "
    "contain small speech-recognition mistakes; use the most sensible meaning. "
    "Reply with JSON only, no other text, in exactly this shape:\n"
    '{"questions": [\n'
    '  {"type": "mcq", "question": "...", "options": ["A","B","C","D"], '
    '"answer_index": 0, "explanation": "one short sentence"},\n'
    '  {"type": "short", "question": "...", "model_answer": "1-2 sentences"}\n'
    "]}\n"
    "MCQ rules: exactly 4 options, exactly one correct, answer_index is 0 to 3, "
    "wrong options must be plausible. Spread the correct answer across positions."
)
DIFFICULTY_HINTS = {
    "easy": "Easy: test basic recall of main ideas and definitions stated directly in the transcript.",
    "medium": "Medium: mix recall with understanding, such as why or how something works.",
    "hard": "Hard: test deeper understanding, comparisons and applying ideas. Make wrong options very plausible.",
}

def safe_generate_quiz(transcript, n_mcq=5, n_short=2, difficulty="medium"):
    try:
        n_mcq = max(0, min(int(n_mcq), 10))
        n_short = max(0, min(int(n_short), 5))
        hint = DIFFICULTY_HINTS.get(difficulty, DIFFICULTY_HINTS["medium"])
        text = transcript.strip()[-MAX_CHARS:]
        user = (f"Make {n_mcq} multiple-choice questions and {n_short} short-answer "
                f"questions from this transcript.\nDifficulty: {hint}\n\n{text}")
        data = _extract_json(_ask(QUIZ_SYSTEM, user))

        questions = []
        for q in data["questions"]:
            if q.get("type") == "mcq":
                opts = q["options"]
                idx = int(q["answer_index"])
                if len(opts) == 4 and 0 <= idx < 4 and q["question"].strip():
                    questions.append({
                        "type": "mcq", "question": q["question"].strip(),
                        "options": [str(o) for o in opts], "answer_index": idx,
                        "explanation": str(q.get("explanation", "")),
                    })
            elif q.get("type") == "short" and q["question"].strip():
                questions.append({
                    "type": "short", "question": q["question"].strip(),
                    "model_answer": str(q["model_answer"]),
                })
        if not questions:
            raise ValueError("no valid questions")
        for i, q in enumerate(questions):
            q["id"] = i
        return {"questions": questions}
    except Exception as e:
        print(f"[quiz] error: {type(e).__name__}: {e}")
        return {"error": _friendly_error(e)}


CHECK_SYSTEM = (
    "You grade a student's short answer against a model answer. Be fair: accept "
    "different wording if the meaning is right. Reply with JSON only: "
    '{"score": 0 or 0.5 or 1, "feedback": "one or two encouraging sentences '
    'saying what was right or missing"}'
)


def safe_check_answer(question, model_answer, student_answer):
    if not student_answer.strip():
        return {"score": 0, "feedback": "No answer given."}
    try:
        user = (f"Question: {question}\nModel answer: {model_answer}\n"
                f"Student answer: {student_answer}")
        data = _extract_json(_ask(CHECK_SYSTEM, user))
        score = float(data["score"])
        score = 0 if score < 0.25 else 1 if score > 0.75 else 0.5
        return {"score": score, "feedback": str(data.get("feedback", ""))}
    except Exception as e:
        print(f"[quiz] check error: {type(e).__name__}: {e}")
        return {"error": _friendly_error(e)}