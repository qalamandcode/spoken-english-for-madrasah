"""Import, access control, video review, backup/restore, settings, disk-full block."""
import io
import json
import uuid
import zipfile
from pathlib import Path

from openpyxl import Workbook

from englishlab import config, db, engine, recordings
from conftest import FAKE_WORDS, hw
from test_flow import login_staff, login_student, make_lesson, setup_admin, wav_bytes

TEMPLATES = Path(__file__).resolve().parents[3] / "import-templates"


def _book(lessons, sentences, vocab=()):
    wb = Workbook()
    ws = wb.active
    ws.title = "Lessons"
    ws.append(["lesson_key", "title", "category", "type", "difficulty", "audio_source", "audio_file", "accent", "description", "guidance"])
    for r in lessons:
        ws.append(r)
    ws = wb.create_sheet("Sentences")
    ws.append(["lesson_key", "order", "text", "speaker", "start", "end"])
    for r in sentences:
        ws.append(r)
    ws = wb.create_sheet("Vocabulary")
    ws.append(["lesson_key", "word", "arabic", "urdu", "example"])
    for r in vocab:
        ws.append(r)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def test_lesson_import_template_and_zip(app_client):
    c = app_client
    setup_admin(c)
    tpl = TEMPLATES / "lessons.xlsx"
    if tpl.exists():
        r = c.post("/api/staff/lessons/import/check", files={"file": ("lessons.xlsx", tpl.read_bytes())}).json()
        # the template's MP3 rows need their audio files, so a bare xlsx reports them missing
        assert r["lessons"], r
    book = _book(
        [["L1", "Greeting", "Madrasah life", "conversation", "Beginner", "tts", None, None, "d", "**bold**"],
         ["L2", "Airport", "Travel", "practice", "Beginner", "mp3", "air.mp3", "Indian", None, None]],
        [["L1", 1, "Assalamu alaikum.", "A", None, None], ["L1", 2, "Wa alaikum assalam.", "B", None, None],
         ["L2", 1, "Where is the gate?", None, 0, 0.9], ["L2", 2, "Thank you.", None, 1.0, 1.8]],
        [["L1", "welcome", "أَهْلًا", "خوش آمدید", "Welcome!"]])
    zbuf = io.BytesIO()
    with zipfile.ZipFile(zbuf, "w") as z:
        z.writestr("lessons_import/lessons.xlsx", book)
        z.writestr("lessons_import/audio/air.mp3", wav_bytes(2))
        z.writestr("../../evil/audio/x.mp3", b"nope")           # never written anywhere
    raw = zbuf.getvalue()
    r = c.post("/api/staff/lessons/import/check", files={"file": ("l.zip", raw)}).json()
    assert not r["errors"], r["errors"]
    assert [l["sentences"] for l in r["lessons"]] == [2, 2]
    r = c.post("/api/staff/lessons/import/commit", files={"file": ("l.zip", raw)}, data={"duplicates": "skip"})
    assert r.status_code == 200, r.text
    assert len(r.json()["imported"]) == 2
    lst = c.get("/api/staff/lessons").json()
    assert all(l["status"] == "unpublished" for l in lst)
    # importing again: duplicates are found and skipped
    r = c.post("/api/staff/lessons/import/check", files={"file": ("l.zip", raw)}).json()
    assert len(r["duplicates"]) == 2
    r = c.post("/api/staff/lessons/import/commit", files={"file": ("l.zip", raw)}, data={"duplicates": "skip"}).json()
    assert r["imported"] == [] and r["skipped"] == 2
    # errors stop everything
    bad = _book([["X", "T", "C", "conversation", "Beginner", "tts", None, None, None, None]], [["X", 1, "Hi.", None, None, None], ["Y", 1, "Hi.", None, None, None]])
    r = c.post("/api/staff/lessons/import/check", files={"file": ("lessons.xlsx", bad)}).json()
    assert len(r["errors"]) == 2
    assert c.post("/api/staff/lessons/import/commit", files={"file": ("lessons.xlsx", bad)}).status_code == 400


def _publish_one(c):
    L = make_lesson(c, source="none")
    assert c.post(f"/api/staff/lessons/{L['lesson_id']}/publish").status_code == 200
    return L


def test_students_cannot_see_each_other(app_client):
    c = app_client
    admin = setup_admin(c)
    for n, d in (("Yusuf Ali", "2008-05-01"), ("Bilal Khan", "2009-01-02")):
        c.post("/api/staff/students", json={"full_name": n, "dob": d, "madrasa": "J"})
    L = _publish_one(c)
    login_student(c, "Yusuf Ali", "2008-05-01")
    view = c.get(f"/api/lessons/{L['lesson_id']}").json()
    FAKE_WORDS["words"] = hw("Welcome to our madrasah")
    meta = {"client_uuid": str(uuid.uuid4()), "version_id": view["version_id"], "sentence_id": view["sentences"][0]["id"], "part": "practice", "duration_ms": 900}
    rid = c.post("/api/recordings", data={"meta": json.dumps(meta)}, files={"file": ("a.webm", wav_bytes())}).json()["id"]
    login_student(c, "Bilal Khan", "2009-01-02")
    assert c.get(f"/api/recordings/{rid}").status_code == 404
    assert c.get(f"/api/media/recording/{rid}").status_code == 404
    assert c.get("/api/my/recordings").json() == []
    # the same upload id from another student is refused
    assert c.post("/api/recordings", data={"meta": json.dumps(meta)}, files={"file": ("a.webm", wav_bytes())}).status_code == 409
    c.cookies.clear()
    assert c.get(f"/api/media/recording/{rid}").status_code == 401
    # teachers cannot use admin-only actions
    login_staff(c, admin)
    c.post("/api/admin/staff", json={"display_name": "Ustadh Ahmed", "role": "teacher", "pin": "2468"})
    t = next(s for s in c.get("/api/login/staff").json() if s["display_name"] == "Ustadh Ahmed")
    login_staff(c, t["id"], "2468")
    assert c.delete(f"/api/admin/recordings/{rid}").status_code == 403
    assert c.put("/api/admin/settings", json={"values": {"max_recording_s": "60"}}).status_code == 403
    assert c.get(f"/api/staff/recordings/{rid}").status_code == 200


def test_video_review_steps(app_client):
    c = app_client
    setup_admin(c)
    c.post("/api/staff/students", json={"full_name": "Yusuf Ali", "dob": "2008-05-01", "madrasa": "J"})
    r = c.post("/api/staff/lessons", json={"title": "Final review", "category": "Final review", "type": "video_review",
                                           "difficulty": "Beginner", "audio_source": "none", "video_prompt": "Introduce yourself."})
    lid = r.json()["lesson_id"]
    assert c.post(f"/api/staff/lessons/{lid}/publish").status_code == 200
    login_student(c, "Yusuf Ali", "2008-05-01")
    st = c.get(f"/api/video/{lid}").json()
    rv = c.post(f"/api/video/{lid}/start").json()
    assert c.put(f"/api/video/review/{rv['id']}", json={"step_done": 2}).status_code == 400   # in order
    meta = {"client_uuid": str(uuid.uuid4()), "version_id": st["version_id"], "part": "video", "kind": "video", "duration_ms": 120000}
    vid = c.post("/api/recordings", data={"meta": json.dumps(meta)}, files={"file": ("v.webm", wav_bytes())}).json()["id"]
    for s in range(1, 6):
        body = {"step_done": s}
        if s == 1:
            body["video_id"] = vid
        if s == 3:
            body["notes_body"] = "Look up."
        assert c.put(f"/api/video/review/{rv['id']}", json=body).status_code == 200
    assert c.post(f"/api/video/review/{rv['id']}/submit").status_code == 200
    assert c.get(f"/api/video/{lid}").json()["submitted"]
    t = c.get("/api/my/summary").json()["totals"]
    assert t["video_review"] == "done"


def test_disk_full_blocks_new_recordings(app_client, monkeypatch):
    c = app_client
    setup_admin(c)
    c.post("/api/staff/students", json={"full_name": "Yusuf Ali", "dob": "2008-05-01", "madrasa": "J"})
    L = _publish_one(c)
    login_student(c, "Yusuf Ali", "2008-05-01")
    view = c.get(f"/api/lessons/{L['lesson_id']}").json()
    monkeypatch.setattr(recordings, "disk_status", lambda: {"level": "critical", "used_pct": 97})
    meta = {"client_uuid": str(uuid.uuid4()), "version_id": view["version_id"], "sentence_id": view["sentences"][0]["id"], "part": "practice"}
    r = c.post("/api/recordings", data={"meta": json.dumps(meta)}, files={"file": ("a.webm", wav_bytes())})
    assert r.status_code == 507 and "disk" in r.json()["error"]


def test_settings_validation_and_backup_restore(app_client, tmp_path):
    c = app_client
    admin = setup_admin(c)
    assert c.put("/api/admin/settings", json={"values": {"disk_low_pct": "97"}}).status_code == 400
    assert c.put("/api/admin/settings", json={"values": {"nope": "1"}}).status_code == 400
    assert c.put("/api/admin/settings", json={"values": {"prob_ok": "0.45"}}).status_code == 200
    c.post("/api/staff/students", json={"full_name": "Yusuf Ali", "dob": "2008-05-01", "madrasa": "J"})
    dest = tmp_path / "usb"
    dest.mkdir()
    r = c.post("/api/staff/backup", json={"destination": str(dest)})
    assert r.status_code == 200, r.text
    import time
    for _ in range(600):
        st = c.get("/api/staff/backup").json()
        if not st["state"]["running"]:
            break
        time.sleep(0.1)
    assert st["log"][0]["outcome"] == "ok", st
    assert (dest / "EnglishLab_Backup" / "englishlab.db").exists()
    assert (dest / "EnglishLab_Backup" / "Students").exists()
    assert c.post("/api/staff/backup", json={"destination": str(dest)}).status_code == 409   # asks first
    # a change after the backup, then restore
    c.post("/api/staff/students", json={"full_name": "Late Student", "dob": "2008-05-01", "madrasa": "J"})
    assert len(c.get("/api/staff/students").json()) == 2
    r = c.post("/api/admin/restore", json={"source": str(dest), "confirm": False}).json()
    assert r["needs_confirm"]
    r = c.post("/api/admin/restore", json={"source": str(dest), "confirm": True})
    assert r.status_code == 200, r.text
    assert (db.engine() and True)
    login_staff(c, admin)
    assert [s["full_name"] for s in c.get("/api/staff/students").json()] == ["Yusuf Ali"]


def test_idle_student_is_logged_out_despite_background_calls(app_client):
    c = app_client
    setup_admin(c)
    c.post("/api/staff/students", json={"full_name": "Yusuf Ali", "dob": "2008-05-01", "madrasa": "J"})
    L = _publish_one(c)
    login_student(c, "Yusuf Ali", "2008-05-01")
    vid = c.get(f"/api/lessons/{L['lesson_id']}").json()["version_id"]
    sess = str(uuid.uuid4())
    c.post("/api/activity/session", json={"event_uuid": sess, "version_id": vid})
    old = "2000-01-01T00:00:00.000Z"
    db.run("UPDATE session SET last_seen = :o", o=old)
    # background calls with no real use do not keep the session alive...
    assert c.post("/api/activity/beat", json={"event_uuid": sess, "active_ms": 0, "idle_ms": 15000}).status_code == 401
    assert c.get("/api/my/feedback/unread").status_code == 401
    assert c.get("/api/me").status_code == 401
    # ...but a beat with real use does
    login_student(c, "Yusuf Ali", "2008-05-01")
    c.post("/api/activity/session", json={"event_uuid": sess, "version_id": vid})
    db.run("UPDATE session SET last_seen = :n", n=db.now())
    c.post("/api/activity/beat", json={"event_uuid": sess, "active_ms": 5000, "idle_ms": 0})
    assert c.get("/api/me").status_code == 200


def test_help_fallback_is_marked(app_client):
    c = app_client
    setup_admin(c)
    c.put("/api/admin/help", json={"key": "login", "lang": "ur", "text": "اپنا نام لکھیں"})
    h = c.get("/api/help", params={"lang": "ur"}).json()
    assert h["translated"] == ["login"] and h["text"]["dashboard"].startswith("Here")


def test_mp3_lesson_with_george_voices_too(app_client):
    c = app_client
    setup_admin(c)
    c.post("/api/staff/students", json={"full_name": "Yusuf Ali", "dob": "2008-05-01", "madrasa": "J"})
    L = make_lesson(c, source="mp3", sentences=[{"text": "Hello there.", "start_ms": 0, "end_ms": 900}])
    lid = L["lesson_id"]
    body = {k: L[k] for k in ("title", "category", "type", "difficulty", "audio_source", "accent", "description", "guidance_md", "video_prompt")}
    body.update(also_tts=True, sentences=[{"text": "Hello there.", "start_ms": 0, "end_ms": 900}], vocabulary=[])
    assert c.put(f"/api/staff/lessons/{lid}", json=body).json()["also_tts"] is True
    c.post(f"/api/staff/lessons/{lid}/mp3", files={"file": ("l.mp3", wav_bytes(2))})
    FAKE_WORDS["words"] = hw("Hello there")
    c.post(f"/api/staff/lessons/{lid}/make-audio")
    engine.run_jobs_now()
    assert c.post(f"/api/staff/lessons/{lid}/publish").status_code == 200
    assert db.scalar("SELECT COUNT(*) FROM job WHERE kind='tts_silma'") == 1      # Arabic voice queued too
    login_student(c, "Yusuf Ali", "2008-05-01")
    v = c.get(f"/api/lessons/{lid}").json()
    assert v["voices"] == ["mp3", "kokoro", "silma"] and v["voice"] == "mp3"
    assert v["sentences"][0]["voice_used"] == "mp3"
    c.put("/api/me/prefs", json={"teacher_audio": False, "voice_pref": "kokoro"})
    v = c.get(f"/api/lessons/{lid}").json()
    assert v["voice"] == "kokoro" and v["sentences"][0]["voice_used"] == "kokoro"
    assert c.get(v["sentences"][0]["audio"]).status_code == 200
    c.put("/api/me/prefs", json={"voice_pref": "silma"})                         # not made yet: falls back
    assert c.get(f"/api/lessons/{lid}").json()["sentences"][0]["voice_used"] == "kokoro"


def test_delete_lesson_and_category(app_client):
    c = app_client
    admin = setup_admin(c)
    c.post("/api/staff/students", json={"full_name": "Yusuf Ali", "dob": "2008-05-01", "madrasa": "J"})
    teacher = c.post("/api/admin/staff", json={"display_name": "T", "role": "teacher", "pin": "4321"}).json()["id"]
    used, unused = make_lesson(c)["lesson_id"], make_lesson(c)["lesson_id"]
    c.post(f"/api/staff/lessons/{used}/make-audio")
    engine.run_jobs_now()
    assert c.post(f"/api/staff/lessons/{used}/publish").status_code == 200
    c.post(f"/api/staff/lessons/{unused}/make-audio")
    engine.run_jobs_now()
    c.put(f"/api/staff/autosave/{unused}", json={"payload": {"title": "old"}})
    copy = c.post(f"/api/staff/lessons/{unused}/duplicate").json()["lesson_id"]
    folder = Path(config.CFG.data_root) / "Content" / f"Lesson_{unused:06d}"
    assert folder.exists()
    cat = db.scalar("SELECT category_id FROM lesson WHERE id = :i", i=used)

    login_student(c, "Yusuf Ali", "2008-05-01")
    view = c.get(f"/api/lessons/{used}").json()
    c.post("/api/activity/session", json={"event_uuid": str(uuid.uuid4()), "version_id": view["version_id"]})
    assert c.delete(f"/api/admin/lessons/{unused}").status_code in (401, 403)
    login_staff(c, teacher, "4321")
    assert c.delete(f"/api/admin/lessons/{unused}").status_code in (401, 403)
    assert c.delete(f"/api/admin/categories/{cat}").status_code in (401, 403)

    login_staff(c, admin)
    assert c.delete(f"/api/admin/lessons/{used}").status_code == 409          # a student opened it
    c.post(f"/api/staff/lessons/{used}/archive")
    assert c.delete(f"/api/admin/lessons/{used}").status_code == 409          # archived is still used
    r = c.delete(f"/api/admin/lessons/{unused}")
    assert r.status_code == 200, r.text
    assert not folder.exists()
    assert c.get(f"/api/staff/lessons/{unused}").status_code == 404
    assert db.scalar("SELECT COUNT(*) FROM lesson_autosave") == 0
    assert db.scalar("SELECT duplicated_from FROM lesson WHERE id = :i", i=copy) is None
    assert db.scalar("SELECT COUNT(*) FROM job WHERE target_id NOT IN (SELECT id FROM sentence) "
                     "AND kind != 'vocab_audio'") == 0
    assert c.delete(f"/api/admin/categories/{cat}").status_code == 409
    assert c.delete(f"/api/admin/lessons/{copy}").status_code == 200
    empty = c.post("/api/staff/categories", json={"name": "Empty"}).json()["id"]
    assert c.delete(f"/api/admin/categories/{empty}").status_code == 200
    assert c.delete(f"/api/admin/categories/{empty}").status_code == 404
