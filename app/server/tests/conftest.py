import os
import tempfile
from pathlib import Path

import pytest

_TMP = tempfile.mkdtemp(prefix="englishlab-test-")
os.environ["ENGLISHLAB_DATA"] = _TMP

from englishlab import config, db, engine  # noqa: E402

FAKE_WORDS: dict = {"words": None}


def fake_transcribe(path, hotwords, start_ms, end_ms):
    words = FAKE_WORDS["words"]
    if words is None:
        words = []
    return {"words": words, "text": " ".join(w["word"] for w in words), "audio_ms": 1000,
            "model": "fake", "latency_ms": 5}


@pytest.fixture()
def app_client(tmp_path):
    from fastapi.testclient import TestClient
    config.reload(tmp_path / "data")
    db.reset()
    engine.TRANSCRIBE = None if os.environ.get("REAL_MODELS") else fake_transcribe
    from englishlab.main import create_app
    app = create_app(load_models=bool(os.environ.get("REAL_MODELS")))
    with TestClient(app, base_url="https://testserver") as c:
        yield c
    db.reset()


def hw(text, prob=0.95):
    return [{"word": w, "prob": prob, "start": i * 0.4, "end": i * 0.4 + 0.35} for i, w in enumerate(text.split())]
