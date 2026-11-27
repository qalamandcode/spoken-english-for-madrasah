"""Background work: speech checks for recordings (§8.2), lesson audio and word timings
(§8.3, §8.4). Nothing here ever makes a student wait on TTS.

- Speech checks: a pool of 2 Whisper worker processes. A check is queued the moment a
  recording is saved; the browser polls for the result.
- Content jobs (table `job`): Kokoro clips, MP3 sentence timings, vocabulary clips, and
  (only when switched on) SILMA clips. One background thread runs them in order;
  SILMA jobs always go last and run in a separate low-priority process.
"""
from __future__ import annotations

import hashlib
import json
import logging
import re
import subprocess
import threading
import time
from concurrent.futures import Future, ProcessPoolExecutor
from pathlib import Path

from . import config, db, files
from .speech import aligner, asr

log = logging.getLogger("englishlab.engine")

_pool: ProcessPoolExecutor | None = None
_pool_ready = threading.Event()
_pending: list[int] = []           # recording ids waiting for a speech check, in order
_pending_lock = threading.Lock()
_stop = threading.Event()
_content_thread: threading.Thread | None = None
_kokoro = None

# Tests replace this with a fake: (path, hotwords, start_ms, end_ms) -> asr result dict
TRANSCRIBE = None


# ---------------- speech pool ----------------

def start(load_models: bool = True) -> None:
    global _content_thread
    _stop.clear()
    if load_models and TRANSCRIBE is None:
        threading.Thread(target=_start_pool, daemon=True, name="asr-start").start()
    else:
        _pool_ready.set()
    _content_thread = threading.Thread(target=_content_loop, daemon=True, name="content")
    _content_thread.start()
    # Recordings left queued by a power cut are checked again.
    for r in db.rows("SELECT recording_id FROM recognition WHERE status = 'queued'"):
        queue_check(r["recording_id"])
    db.run("UPDATE job SET status = 'queued' WHERE status = 'running'")


def stop() -> None:
    _stop.set()
    if _pool:
        _pool.shutdown(wait=False, cancel_futures=True)
    _silma_stop()


def _start_pool() -> None:
    global _pool
    try:
        _pool = asr.make_pool(str(config.CFG.models_dir), db.setting("asr_model", "base.en"),
                              db.setting_int("asr_workers"))
        log.info("speech workers ready")
    except Exception:
        log.exception("speech workers failed to start")
    finally:
        _pool_ready.set()


def ready() -> bool:
    return _pool_ready.is_set() and (TRANSCRIBE is not None or _pool is not None)


def _transcribe_async(path: str, hotwords: str | None = None, start_ms: int | None = None,
                      end_ms: int | None = None, vad: bool = True) -> Future:
    if TRANSCRIBE is not None:
        f: Future = Future()
        try:
            f.set_result(TRANSCRIBE(path, hotwords, start_ms, end_ms))
        except Exception as e:
            f.set_exception(e)
        return f
    _pool_ready.wait()
    if _pool is None:
        raise RuntimeError("Speech recognition is not available on this server.")
    return _pool.submit(asr.transcribe, path, hotwords, start_ms, end_ms, vad)


def transcribe(path: str, hotwords: str | None = None, start_ms: int | None = None,
               end_ms: int | None = None, vad: bool = True) -> dict:
    return _transcribe_async(path, hotwords, start_ms, end_ms, vad).result()


# ---------------- aliases / terms ----------------

def aliases() -> aligner.Aliases:
    extra: dict[str, list[str]] = {}
    for r in db.rows("SELECT canonical, variant FROM alias"):
        extra.setdefault(r["canonical"], []).append(r["variant"])
    return aligner.Aliases(extra)


def hotwords_for(text: str) -> str | None:
    terms = [r["term"] for r in db.rows("SELECT term FROM arabic_term")
             if re.search(r"\b" + re.escape(r["term"]) + r"\b", text, re.I)]
    return " ".join(terms) or None


# ---------------- speech checks ----------------

def queue_check(recording_id: int) -> None:
    rec = db.row("""SELECT r.id, r.path, s.text FROM recording r LEFT JOIN sentence s ON s.id = r.sentence_id
                    WHERE r.id = :i""", i=recording_id)
    if not rec or not rec["path"]:
        return
    db.run("""INSERT INTO recognition(recording_id, status) VALUES (:i, 'queued')
              ON CONFLICT(recording_id) DO UPDATE SET status='queued'""", i=recording_id)
    with _pending_lock:
        if recording_id not in _pending:
            _pending.append(recording_id)
    threading.Thread(target=_run_check, args=(rec,), daemon=True).start()


def position(recording_id: int) -> int:
    """How many checks are ahead of this one."""
    with _pending_lock:
        return _pending.index(recording_id) if recording_id in _pending else 0


def _run_check(rec: dict) -> None:
    rid = rec["id"]
    try:
        path = str(files.abs_path(rec["path"]))
        expected = rec["text"] or ""
        res = transcribe(path, hotwords_for(expected))
        if expected:
            chk = aligner.check(expected, res["words"], aliases(), db.setting_float("prob_ok"))
            words, no_speech, transcript = chk.words, chk.no_speech, chk.transcript
        else:  # mic test: only "did we hear you"
            words, no_speech, transcript = [], not res["words"], res.get("text", "")
        with db.tx() as c:
            db.run("DELETE FROM recognition_word WHERE recording_id = :i", c, i=rid)
            for i, w in enumerate(words):
                db.run("""INSERT INTO recognition_word(recording_id, idx, expected, heard, status)
                          VALUES (:r,:i,:e,:h,:s)""", c, r=rid, i=i, e=w.word, h=w.heard, s=w.status)
            db.run("""UPDATE recognition SET status='done', transcript=:t, no_speech=:n, asr_model=:m,
                      aligner_ver=:a, latency_ms=:l, error=NULL WHERE recording_id=:i""", c,
                   t=transcript, n=int(no_speech), m=res.get("model") or "test",
                   a=aligner.ALIGNER_VERSION, l=res.get("latency_ms"), i=rid)
    except Exception as e:
        log.exception("speech check failed for recording %s", rid)
        db.run("UPDATE recognition SET status='error', error=:e WHERE recording_id=:i", e=str(e)[:300], i=rid)
    finally:
        with _pending_lock:
            if rid in _pending:
                _pending.remove(rid)


# ---------------- content jobs ----------------

def add_job(kind: str, target_id: int, conn=None) -> None:
    if db.scalar("SELECT 1 FROM job WHERE kind=:k AND target_id=:t AND status IN ('queued','running')",
                 conn, k=kind, t=target_id):
        return
    db.run("INSERT INTO job(kind, target_id, created_at) VALUES (:k,:t,:n)", conn, k=kind, t=target_id, n=db.now())


def text_hash(text: str, voice: str) -> str:
    return hashlib.sha1(f"{voice}|{text}|{db.setting('tts_speed')}".encode()).hexdigest()[:16]


ORDER = "CASE kind WHEN 'tts_kokoro' THEN 0 WHEN 'mp3_timings' THEN 1 WHEN 'vocab_audio' THEN 2 ELSE 9 END"


def _content_loop() -> None:
    while not _stop.is_set():
        job = db.row(f"""SELECT * FROM job WHERE status='queued' AND kind != 'tts_silma'
                         ORDER BY {ORDER}, id LIMIT 1""")
        if job is None and db.setting("silma_enabled") == "1" and silma_available():
            job = db.row("SELECT * FROM job WHERE status='queued' AND kind='tts_silma' ORDER BY id LIMIT 1")
        if job is None:
            _silma_idle()
            _stop.wait(1.0)
            continue
        db.run("UPDATE job SET status='running' WHERE id=:i", i=job["id"])
        try:
            {"tts_kokoro": _job_kokoro, "mp3_timings": _job_mp3, "vocab_audio": _job_vocab,
             "tts_silma": _job_silma}[job["kind"]](job["target_id"])
            db.run("UPDATE job SET status='done', finished_at=:n WHERE id=:i", n=db.now(), i=job["id"])
        except Exception as e:
            log.exception("job %s failed", job)
            db.run("UPDATE job SET status='error', error=:e, finished_at=:n WHERE id=:i",
                   e=str(e)[:300], n=db.now(), i=job["id"])


def run_jobs_now(max_seconds: float = 120) -> None:
    """Used by tests and the CLI: process queued non-SILMA jobs synchronously."""
    t0 = time.time()
    while time.time() - t0 < max_seconds:
        job = db.row(f"SELECT * FROM job WHERE status='queued' AND kind!='tts_silma' ORDER BY {ORDER}, id LIMIT 1")
        if not job:
            # wait for a job the background thread may be running
            if not db.scalar("SELECT COUNT(*) FROM job WHERE status='running' AND kind!='tts_silma'"):
                return
            time.sleep(0.1)
            continue
        db.run("UPDATE job SET status='running' WHERE id=:i", i=job["id"])
        try:
            {"tts_kokoro": _job_kokoro, "mp3_timings": _job_mp3, "vocab_audio": _job_vocab}[job["kind"]](job["target_id"])
            db.run("UPDATE job SET status='done', finished_at=:n WHERE id=:i", n=db.now(), i=job["id"])
        except Exception as e:
            db.run("UPDATE job SET status='error', error=:e WHERE id=:i", e=str(e)[:300], i=job["id"])
            raise


def _kokoro_model():
    global _kokoro
    if _kokoro is None:
        from kokoro_onnx import Kokoro
        m = config.CFG.models_dir
        _kokoro = Kokoro(str(m / "kokoro-v1.0.int8.onnx"), str(m / "voices-v1.0.bin"))
    return _kokoro


SAMPLE_NAME = "Yusuf"     # what the instructor says for {NAME}


def speakable(text: str) -> str:
    return re.sub(r"\{\s*name\s*\}", SAMPLE_NAME, text, flags=re.I)


def kokoro_say(text: str, voice: str) -> tuple:
    """English voice. Terms in tts_lexicon are spoken from their phoneme spelling."""
    k = _kokoro_model()
    speed = db.setting_float("tts_speed")
    text = speakable(text)
    lex = {r["word"].lower(): r["respell"] for r in db.rows("SELECT word, respell FROM tts_lexicon")}
    if lex:
        pat = re.compile(r"\b(" + "|".join(re.escape(w) for w in sorted(lex, key=len, reverse=True)) + r")\b", re.I)
        parts = pat.split(text)
        if len(parts) > 1:
            ph = []
            for i, p in enumerate(parts):
                if i % 2:
                    ph.append(lex[p.lower()])
                elif p.strip():
                    ph.append(k.tokenizer.phonemize(p, "en-gb"))
            audio, sr = k.create(" ".join(x for x in ph if x), voice=voice, speed=speed, lang="en-gb",
                                 is_phonemes=True)
            return audio, sr
    return k.create(text, voice=voice, speed=speed, lang="en-gb")


def _save_clip(audio, sr: int, path: Path) -> int:
    import soundfile as sf
    sf.write(str(path), audio, sr, format="OGG", subtype="OPUS")
    return int(len(audio) * 1000 / sr)


def _job_kokoro(sentence_id: int) -> None:
    s = db.row("""SELECT s.*, v.lesson_id, v.version_no, v.type FROM sentence s
                  JOIN lesson_version v ON v.id = s.version_id WHERE s.id = :i""", i=sentence_id)
    if not s:
        return
    voice = "bm_lewis" if s["type"] == "conversation" and s["speaker"] == "B" else "bm_george"
    h = text_hash(s["text"] + voice, "kokoro")
    have = db.row("SELECT * FROM sentence_audio WHERE sentence_id=:i AND voice='kokoro'", i=sentence_id)
    if have and have["text_hash"] == h and have["audio_path"] and files.abs_path(have["audio_path"]).exists():
        return
    audio, sr = kokoro_say(s["text"], voice)
    out = files.content_dir(s["lesson_id"], s["version_no"]) / f"s{s['ord']:03d}_kokoro_{h[:6]}.ogg"
    ms = _save_clip(audio, sr, out)
    times = _timings_for(str(out), s["text"], ms)
    db.run("""INSERT INTO sentence_audio(sentence_id, voice, audio_path, audio_ms, word_times, text_hash)
              VALUES (:i,'kokoro',:p,:m,:w,:h)
              ON CONFLICT(sentence_id, voice) DO UPDATE SET audio_path=:p, audio_ms=:m, word_times=:w, text_hash=:h""",
           i=sentence_id, p=files.rel(out), m=ms, w=json.dumps(times), h=h)


def _timings_for(path: str, text: str, total_ms: int, start_ms: int | None = None,
                 end_ms: int | None = None) -> list:
    try:
        res = transcribe(path, hotwords_for(text), start_ms, end_ms, vad=False)
        words = res["words"]
    except Exception:
        log.exception("timing transcription failed")
        words = []
    times, _ok = aligner.word_timings(text, words, total_ms, aliases())
    return times


def _job_mp3(sentence_id: int) -> None:
    s = db.row("""SELECT s.*, v.mp3_path FROM sentence s JOIN lesson_version v ON v.id = s.version_id
                  WHERE s.id = :i""", i=sentence_id)
    if not s or not s["mp3_path"] or s["start_ms"] is None or s["end_ms"] is None:
        return
    total = s["end_ms"] - s["start_ms"]
    times = _timings_for(str(files.abs_path(s["mp3_path"])), s["text"], total, s["start_ms"], s["end_ms"])
    db.run("UPDATE sentence SET word_times = :w WHERE id = :i", w=json.dumps(times), i=sentence_id)


def _job_vocab(vocab_id: int) -> None:
    v = db.row("""SELECT vo.*, lv.lesson_id, lv.version_no FROM vocabulary vo
                  JOIN lesson_version lv ON lv.id = vo.version_id WHERE vo.id = :i""", i=vocab_id)
    if not v:
        return
    audio, sr = kokoro_say(v["word"], "bm_george")
    out = files.content_dir(v["lesson_id"], v["version_no"]) / f"vocab_{v['ord']:03d}_{hashlib.sha1(v['word'].encode()).hexdigest()[:6]}.ogg"
    _save_clip(audio, sr, out)
    db.run("UPDATE vocabulary SET audio_path = :p WHERE id = :i", p=files.rel(out), i=vocab_id)


# ---------------- SILMA (Arabic voice) ----------------

_silma_proc: subprocess.Popen | None = None
_silma_last = 0.0


def silma_available() -> bool:
    c = config.CFG
    return bool(c.silma_python and Path(c.silma_python).exists()
                and (config.APP_DIR / "silma" / "silma_worker.py").exists())


def silma_text(text: str) -> str:
    """Arabic terms are given to SILMA in vowelled Arabic script (arabic_term table)."""
    text = speakable(text)
    terms = db.rows("SELECT term, arabic FROM arabic_term")
    terms.sort(key=lambda r: -len(r["term"]))
    for r in terms:
        text = re.sub(r"\b" + re.escape(r["term"]) + r"\b", r["arabic"], text, flags=re.I)
    return text


def _silma_ref() -> None:
    """SILMA copies the voice in silma/ref/george.wav. If it is missing (a fresh download),
    make it from George's English voice reading silma/ref/george.txt. A school may replace
    the wav and txt with its own teacher's voice (5-10 s, the txt says what is spoken)."""
    ref = config.APP_DIR / "silma" / "ref"
    wav, txt = ref / "george.wav", ref / "george.txt"
    if wav.exists() or not txt.exists():
        return
    import soundfile as sf
    audio, sr = _kokoro_model().create(txt.read_text(encoding="utf-8").strip(), voice="bm_george",
                                       speed=1.0, lang="en-gb")
    sf.write(str(wav), audio, sr, subtype="PCM_16")


def _silma_start():
    global _silma_proc
    if _silma_proc and _silma_proc.poll() is None:
        return _silma_proc
    _silma_ref()
    flags = 0x00004000 | 0x08000000 if hasattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS") else 0  # below normal, no window
    _silma_proc = subprocess.Popen(
        [config.CFG.silma_python, "-X", "utf8", "-u", str(config.APP_DIR / "silma" / "silma_worker.py")],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
        encoding="utf-8", creationflags=flags)
    while True:
        line = _silma_proc.stdout.readline()
        if not line:
            raise RuntimeError("The Arabic voice worker did not start.")
        if line.strip().startswith("{") and '"ready"' in line:
            return _silma_proc


def _silma_idle():
    # Stop the SILMA process after 2 idle minutes so its memory goes back to the lab.
    if _silma_proc and _silma_proc.poll() is None and time.time() - _silma_last > 120:
        _silma_stop()


def _silma_stop():
    global _silma_proc
    if _silma_proc and _silma_proc.poll() is None:
        try:
            _silma_proc.stdin.close()
            _silma_proc.wait(10)
        except Exception:
            _silma_proc.kill()
    _silma_proc = None


def _job_silma(sentence_id: int) -> None:
    global _silma_last
    s = db.row("""SELECT s.*, v.lesson_id, v.version_no FROM sentence s
                  JOIN lesson_version v ON v.id = s.version_id WHERE s.id = :i""", i=sentence_id)
    if not s:
        return
    h = text_hash(s["text"], "silma")
    have = db.row("SELECT * FROM sentence_audio WHERE sentence_id=:i AND voice='silma'", i=sentence_id)
    if have and have["text_hash"] == h and have["audio_path"] and files.abs_path(have["audio_path"]).exists():
        return
    wav = files.content_dir(s["lesson_id"], s["version_no"]) / f"s{s['ord']:03d}_silma_{h[:6]}.wav"
    p = _silma_start()
    p.stdin.write(json.dumps({"text": silma_text(s["text"]), "out": str(wav),
                              "speed": db.setting_float("tts_speed")}, ensure_ascii=False) + "\n")
    p.stdin.flush()
    res = None
    while res is None:
        line = p.stdout.readline()
        if not line:
            res = {"ok": False, "error": "The Arabic voice worker stopped."}
            break
        line = line.strip()
        if line.startswith("{") and ('"ok"' in line):
            try:
                res = json.loads(line)
            except ValueError:
                continue
    _silma_last = time.time()
    if not res.get("ok"):
        raise RuntimeError(res.get("error", "SILMA failed"))
    import soundfile as sf
    audio, sr = sf.read(str(wav), dtype="float32")
    out = wav.with_suffix(".ogg")
    ms = _save_clip(audio, sr, out)
    wav.unlink(missing_ok=True)
    times = _timings_for(str(out), s["text"], ms)
    db.run("""INSERT INTO sentence_audio(sentence_id, voice, audio_path, audio_ms, word_times, text_hash)
              VALUES (:i,'silma',:p,:m,:w,:h)
              ON CONFLICT(sentence_id, voice) DO UPDATE SET audio_path=:p, audio_ms=:m, word_times=:w, text_hash=:h""",
           i=sentence_id, p=files.rel(out), m=ms, w=json.dumps(times), h=h)
