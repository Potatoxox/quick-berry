print("MAIN LOADED:", __file__, "| has run_final")
from fastapi import FastAPI, WebSocket, WebSocketDisconnect, Request
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from faster_whisper import WhisperModel
from datetime import datetime
from pathlib import Path
from pydantic import BaseModel
from typing import Optional
import auth
import webrtcvad
import numpy as np
import asyncio
import json
import db
import notes
import quiz
import suggestions
import time
from groq_stt import groq_transcribe
app = FastAPI()
db.init_db()
auth.init(app)
model = WhisperModel("small.en", device="cpu", compute_type="int8")

SAMPLE_RATE = 16000
FRAME_MS = 30
FRAME_BYTES = int(SAMPLE_RATE * FRAME_MS / 1000) * 2

# ---- Tuning knobs -------------------------------------------------------
SILENCE_TIMEOUT_FRAMES = 15   # ~0.45 s of silence ends an utterance
MAX_UTTERANCE_FRAMES = 333    # ~10 s: force-confirm long continuous speech
LIVE_INTERVAL_FRAMES = 50     # ~1.5 s: how often the "live" text refreshes
MIN_SPEECH_FRAMES = 8         # ignore blips shorter than ~0.25 s
# -------------------------------------------------------------------------

TRANSCRIPT_DIR = Path("transcripts")
TRANSCRIPT_DIR.mkdir(exist_ok=True)

vad = webrtcvad.Vad(2)
HALLUCINATIONS = {"you", "thank you", "thanks", "bye", "thanks for watching",
                  "thank you for watching"}

class NotesRequest(BaseModel):
    transcript: str
    language: str = "en"
    session_id: Optional[int] = None


@app.post("/api/notes")
async def make_notes(req: NotesRequest, request: Request):
    uid = auth.uid(request)
    if len(req.transcript.strip()) < 20:
        return {"error": "Not enough transcript yet."}
    result = await asyncio.to_thread(notes.safe_generate_notes, req.transcript, req.language)
    if "error" in result:
        return result

    session_id = req.session_id
    if session_id is None:
        session_id = await asyncio.to_thread(db.save_session, req.language, req.transcript)
        auth.claim(session_id, uid)
    elif not auth.owns(session_id, uid):
        return {"error": "Session not found."}
    else:
        await asyncio.to_thread(db.update_session_transcript, session_id, req.transcript)

    await asyncio.to_thread(db.save_notes, session_id, result["summary"], result["key_points"])
    result["session_id"] = session_id
    return result

class SuggestionsRequest(BaseModel):
    transcript: str
    session_id: Optional[int] = None


@app.post("/api/suggestions")
async def make_suggestions(req: SuggestionsRequest):
    if len(req.transcript.strip()) < 50:
        return {"error": "Not enough transcript yet. Speak a bit more first."}
    result = await asyncio.to_thread(suggestions.safe_generate_suggestions, req.transcript)
    if "error" in result:
        return result
    if req.session_id:
        await asyncio.to_thread(db.save_suggestions, req.session_id, result)
    return result

class QuizRequest(BaseModel):
    transcript: str
    n_mcq: int = 5
    n_short: int = 2
    difficulty: str = "medium"
    language: str = "en"
    session_id: Optional[int] = None


@app.post("/api/quiz")
async def make_quiz(req: QuizRequest):
    if len(req.transcript.strip()) < 50:
        return {"error": "Not enough transcript yet. Speak a bit more first."}
    result = await asyncio.to_thread(
        quiz.safe_generate_quiz, req.transcript, req.n_mcq, req.n_short, req.difficulty
    )
    if req.session_id and isinstance(result, dict) and "error" not in result:
        await asyncio.to_thread(db.save_quiz, req.session_id, result)
        result["session_id"] = req.session_id
    return result

class CheckRequest(BaseModel):
    question: str
    model_answer: str
    student_answer: str

@app.post("/api/quiz/check")
async def check_quiz_answer(req: CheckRequest):
    return await asyncio.to_thread(
        quiz.safe_check_answer, req.question, req.model_answer, req.student_answer
    )
class SessionRequest(BaseModel):
    transcript: str
    language: str = "en"


@app.post("/api/sessions")
@app.post("/api/sessions")
async def create_session(req: SessionRequest, request: Request):
    uid = auth.uid(request)
    sid = await asyncio.to_thread(db.save_session, req.language, req.transcript)
    auth.claim(sid, uid)
    return {"session_id": sid}

@app.get("/api/sessions")
async def list_sessions(request: Request):
    return await asyncio.to_thread(auth.list_for, auth.uid(request))

@app.get("/api/sessions/{sid}")
async def one_session(sid: int, request: Request):
    if not auth.owns(sid, auth.uid(request)):
        return {"error": "Session not found."}
    return await asyncio.to_thread(db.get_session, sid)

class RenameRequest(BaseModel):
    title: str

@app.patch("/api/sessions/{sid}")
async def rename_session(sid: int, req: RenameRequest, request: Request):
    if auth.owns(sid, auth.uid(request)):
        await asyncio.to_thread(db.rename_session, sid, req.title.strip()[:120])
    return {"ok": True}

@app.delete("/api/sessions/{sid}")
async def delete_session(sid: int, request: Request):
    if auth.owns(sid, auth.uid(request)):
        await asyncio.to_thread(db.delete_session, sid)
    return {"ok": True}

def fmt_time(seconds: float) -> str:
    m, s = divmod(int(seconds), 60)
    return f"{m:02d}:{s:02d}"


def save_transcript(transcript: list, lang: str):
    """Write the confirmed utterances of one session to transcripts/ (.json + .txt)."""
    if not transcript:
        return
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    base = TRANSCRIPT_DIR / f"session_{stamp}"

    data = {"language": lang, "utterances": transcript}
    base.with_suffix(".json").write_text(
        json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    lines = [
        f"[{fmt_time(u['start'])} - {fmt_time(u['end'])}] {u['text']}"
        for u in transcript
    ]
    base.with_suffix(".txt").write_text("\n".join(lines), encoding="utf-8")
    print(f"Saved transcript: {base}.txt")


@app.websocket("/ws/transcribe")
async def transcribe_socket(websocket: WebSocket):
    await websocket.accept()
    user = auth.ws_user(websocket)
    if not user:
        await websocket.send_text(json.dumps({"type": "auth_required"}))
        await websocket.close()
        return
    if auth.over_limit(user):
        await websocket.send_text(json.dumps({"type": "limit"}))
        await websocket.close()
        return
    lang = "en"
    print(f"Client connected (language: {lang})")

    lock = asyncio.Lock()      # Whisper runs one job at a time; waiting jobs run in order
    transcript = []            # confirmed utterances for this session
    pending = set()            # background tasks still running
    state = {"uid": 0, "live_busy": False, "next_send": 0}
    results = {}                       # finished utterances waiting for their turn
    release_lock = asyncio.Lock()      # only one task releases results at a time


    pcm_leftover = b""
    speech_buffer = b""
    silence_run = 0
    in_speech = False
    speech_frames = 0
    frame_count = 0
    utt_start_frame = 0
    frames_since_live = 0

    def spawn(coro):
        task = asyncio.create_task(coro)
        pending.add(task)
        task.add_done_callback(pending.discard)

    async def send(msg: dict):
        try:
            await websocket.send_text(json.dumps(msg, ensure_ascii=False))
        except Exception:
            pass  # client already gone

    async def run_whisper(pcm_bytes: bytes, beam_size: int) -> str:
        audio_np = np.frombuffer(pcm_bytes, dtype=np.int16).astype(np.float32) / 32768.0

        def work():
            segments, _ = model.transcribe(
                audio_np, language=lang, beam_size=beam_size,
                condition_on_previous_text=False,
                vad_filter=True,
            )
            parts = []
            for seg in segments:
                # drop segments Whisper itself thinks are probably not speech
                if seg.no_speech_prob > 0.6 and seg.avg_logprob < -1.0:
                    continue
                parts.append(seg.text)
            text = "".join(parts).strip()
            # drop the classic silence hallucinations when they are the whole result
            cleaned = text.lower().strip(" .!?,")
            if cleaned in {"you", "thank you", "thanks", "bye", "thanks for watching",
                           "thank you for watching"}:
                return ""
            return text

        async with lock:
            t0 = time.perf_counter()
            text = await asyncio.to_thread(work)
            dur = len(pcm_bytes) / 2 / SAMPLE_RATE
            print(f"[timing] beam={beam_size} audio={dur:.1f}s took={time.perf_counter()-t0:.1f}s")
            return text

    async def run_final(pcm_bytes: bytes) -> str:
        """Final pass: try Groq first, fall back to the local model."""
        print("[stt] run_final called")
        audio_np = np.frombuffer(pcm_bytes, dtype=np.int16).astype(np.float32) / 32768.0
        t0 = time.perf_counter()
        try:
            # Groq does not use the local lock, so it never waits behind the live preview
            text = await asyncio.to_thread(groq_transcribe, audio_np, lang)
            print(f"[stt] groq ok in {time.perf_counter() - t0:.2f}s")
            cleaned = text.lower().strip(" .!?,")
            if cleaned in HALLUCINATIONS:
                return ""
            return text
        except Exception as e:
            print(f"[stt] groq failed ({type(e).__name__}: {e}), using local model")
            return await run_whisper(pcm_bytes, beam_size=1)

    async def do_live(pcm_bytes: bytes, uid: int):
        try:
            text = await run_whisper(pcm_bytes, beam_size=1)  # fast, rough, local
            if text and uid == state["uid"]:  # skip if already confirmed
                await send({"type": "live", "uid": uid, "text": text})
        finally:
            state["live_busy"] = False

    async def do_final(pcm_bytes: bytes, uid: int, start_s: float, end_s: float):
        try:
            text = await run_final(pcm_bytes)  # Groq first, local fallback
        except Exception as e:
            print(f"[stt] final failed for uid {uid}: {type(e).__name__}: {e}")
            text = ""
        auth.add_usage(user["id"], end_s - start_s)
        if auth.over_limit(user) and not state.get("limit"):
            state["limit"] = True
            await send({"type": "limit"})
        # store the result, then release everything that is ready, in order
        results[uid] = {"text": text, "start": round(start_s, 2), "end": round(end_s, 2)}
        async with release_lock:
            while state["next_send"] in results:
                nxt = state["next_send"]
                r = results.pop(nxt)
                state["next_send"] += 1
                if r["text"]:
                    transcript.append(
                        {"start": r["start"], "end": r["end"], "text": r["text"]}
                    )
                    print(f"Confirmed ({lang}): {r['text']}")
                await send({
                    "type": "confirmed", "uid": nxt, "text": r["text"],
                    "start": r["start"], "end": r["end"],
                })

    try:
        while True:
            message = await websocket.receive()
            if state.get("limit"): break
            if message["type"] == "websocket.disconnect":
                print("Client disconnected")
                break
            if message.get("text") == "stop":
                print("Stop requested")
                break
            data = message.get("bytes")
            if not data:
                continue
            pcm_leftover += data

            while len(pcm_leftover) >= FRAME_BYTES:
                frame = pcm_leftover[:FRAME_BYTES]
                pcm_leftover = pcm_leftover[FRAME_BYTES:]

                is_speech = vad.is_speech(frame, SAMPLE_RATE)

                if is_speech:
                    if not in_speech:
                        utt_start_frame = frame_count
                        frames_since_live = 0
                    speech_buffer += frame
                    speech_frames += 1
                    silence_run = 0
                    in_speech = True
                elif in_speech:
                    silence_run += 1
                    speech_buffer += frame

                if in_speech:
                    frames_since_live += 1
                    utt_frames = len(speech_buffer) // FRAME_BYTES
                    end_frame = frame_count + 1

                    if silence_run >= SILENCE_TIMEOUT_FRAMES or utt_frames >= MAX_UTTERANCE_FRAMES:
                        # Utterance finished (pause detected, or too long) -> confirm it
                        if speech_frames >= MIN_SPEECH_FRAMES:
                            spawn(do_final(
                                speech_buffer, state["uid"],
                                utt_start_frame * FRAME_MS / 1000,
                                end_frame * FRAME_MS / 1000,
                            ))
                            state["uid"] += 1
                        speech_buffer = b""
                        silence_run = 0
                        speech_frames = 0
                        in_speech = False

                    elif (frames_since_live >= LIVE_INTERVAL_FRAMES
                          and not state["live_busy"]
                          and speech_frames >= MIN_SPEECH_FRAMES):
                        # Still speaking -> refresh the temporary "live" text
                        state["live_busy"] = True
                        frames_since_live = 0
                        spawn(do_live(speech_buffer, state["uid"]))

                frame_count += 1

    except WebSocketDisconnect:
        print("Client disconnected")

    finally:
        # Confirm whatever was being said when the user pressed Stop
        if in_speech and speech_frames >= MIN_SPEECH_FRAMES:
            spawn(do_final(
                speech_buffer, state["uid"],
                utt_start_frame * FRAME_MS / 1000,
                frame_count * FRAME_MS / 1000,
            ))
        if pending:
            await asyncio.wait(list(pending), timeout=35)
        save_transcript(transcript, lang)
        await send({"type": "done"})
        try:
            await websocket.close()
        except Exception:
            pass