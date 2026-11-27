"""Speech recognition worker pool (§8.2). Each worker process loads Whisper once.

Proven in Phase 0. Decoding is done here with PyAV because faster-whisper 1.2.1 passes an
argument that PyAV 15+ no longer accepts.
"""
from __future__ import annotations

import os
import time
from concurrent.futures import ProcessPoolExecutor

os.environ.setdefault("HF_HUB_OFFLINE", "1")

_model = None
_model_name = None


def _init(models_dir: str, model_name: str, threads: int) -> None:
    global _model, _model_name
    os.environ["HF_HUB_OFFLINE"] = "1"
    from faster_whisper import WhisperModel
    _model = WhisperModel(os.path.join(models_dir, f"whisper-{model_name}"), device="cpu",
                          compute_type="int8", cpu_threads=threads, local_files_only=True)
    _model_name = model_name


def decode(path: str, sr: int = 16000):
    """Any audio/video file (WebM/Opus, MP3, WAV) to 16 kHz mono float32."""
    import av
    import numpy as np
    chunks = []
    with av.open(path) as c:
        stream = next(s for s in c.streams if s.type == "audio")
        rs = av.AudioResampler(format="s16", layout="mono", rate=sr)
        for frame in c.decode(stream):
            for f in rs.resample(frame):
                chunks.append(f.to_ndarray().reshape(-1))
        for f in rs.resample(None):
            chunks.append(f.to_ndarray().reshape(-1))
    if not chunks:
        return np.zeros(0, dtype=np.float32)
    return np.concatenate(chunks).astype(np.float32) / 32768.0


def duration_ms(path: str) -> int:
    a = decode(path)
    return int(a.size / 16)


def transcribe(audio_path: str, hotwords: str | None = None, start_ms: int | None = None,
               end_ms: int | None = None, vad: bool = True) -> dict:
    """Runs in a worker. Returns words with probability and timing (seconds, relative to
    start_ms when a slice is given)."""
    t0 = time.perf_counter()
    audio = decode(audio_path)
    if start_ms is not None or end_ms is not None:
        a = int((start_ms or 0) * 16)
        b = int(end_ms * 16) if end_ms is not None else audio.size
        audio = audio[a:b]
    base = {"audio_ms": int(audio.size / 16), "model": _model_name}
    if audio.size < 1600:
        return {**base, "words": [], "text": "", "latency_ms": int((time.perf_counter() - t0) * 1000)}
    segments, _info = _model.transcribe(
        audio, language="en", beam_size=5, temperature=0.0, word_timestamps=True,
        vad_filter=vad, vad_parameters={"min_silence_duration_ms": 500},
        condition_on_previous_text=False, hotwords=hotwords or None,
    )
    words = []
    for seg in segments:
        for w in seg.words or []:
            words.append({"word": w.word.strip(), "prob": round(w.probability, 3),
                          "start": round(w.start, 3), "end": round(w.end, 3)})
    return {**base, "words": words, "text": " ".join(w["word"] for w in words),
            "latency_ms": int((time.perf_counter() - t0) * 1000)}


def _warm(_):
    return _model_name


def make_pool(models_dir: str, model_name: str = "base.en", workers: int = 2) -> ProcessPoolExecutor:
    threads = max(1, (os.cpu_count() or 4) // workers)
    pool = ProcessPoolExecutor(max_workers=workers, initializer=_init,
                               initargs=(models_dir, model_name, threads))
    list(pool.map(_warm, range(workers)))
    return pool
