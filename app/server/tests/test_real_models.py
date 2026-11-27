"""Real Kokoro + Whisper end to end. Slow; run with REAL_MODELS=1."""
import json
import os
import time
import uuid

import pytest

from englishlab import db, engine, files
from test_flow import login_student, make_lesson, setup_admin

pytestmark = pytest.mark.skipif(not os.environ.get("REAL_MODELS"), reason="set REAL_MODELS=1")


def test_real_pipeline(app_client):
    c = app_client
    setup_admin(c)
    c.post("/api/staff/students", json={"full_name": "Yusuf Ali", "dob": "2008-05-01", "madrasa": "Jamia"})
    L = make_lesson(c, sentences=[{"text": "I study the Quran, Hadith and Arabic."},
                                  {"text": "Welcome to our madrasah."}])
    lid = L["lesson_id"]
    c.post(f"/api/staff/lessons/{lid}/make-audio")
    t = time.time()
    for _ in range(600):
        st = c.get(f"/api/staff/lessons/{lid}/audio").json()
        if st["busy"] == 0:
            break
        time.sleep(0.5)
    print(st)
    print("audio jobs", round(time.time() - t, 1), "s")
    r = c.post(f"/api/staff/lessons/{lid}/publish")
    assert r.status_code == 200, r.text
    login_student(c, "Yusuf Ali", "2008-05-01")
    view = c.get(f"/api/lessons/{lid}").json()
    for s in view["sentences"]:
        print(s["text"], s["word_times"])
        starts = [w[1] for w in s["word_times"]]
        assert starts == sorted(starts) and s["word_times"][-1][2] <= s["audio_ms"] + 50
        # the instructor's own clip, uploaded as if the student said it, should come back clear
        clip = files.abs_path(db.scalar("SELECT audio_path FROM sentence_audio WHERE sentence_id=:i AND voice='kokoro'", i=s["id"]))
        meta = {"client_uuid": str(uuid.uuid4()), "version_id": view["version_id"], "sentence_id": s["id"],
                "part": "practice", "duration_ms": s["audio_ms"]}
        r = c.post("/api/recordings", data={"meta": json.dumps(meta)}, files={"file": ("a.webm", clip.read_bytes())}).json()
        for _ in range(120):
            chk = c.get(f"/api/recordings/{r['id']}").json()["check"]
            if chk["status"] != "queued":
                break
            time.sleep(0.5)
        print(chk)
        assert chk["status"] == "done"
        clear = sum(w["status"] == "clear" for w in chk["words"])
        assert clear >= len(chk["words"]) - 1
