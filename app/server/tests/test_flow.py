"""End-to-end API flow: first admin, students, a TTS lesson, practice, highlights,
feedback, reports. Uses a fake speech recogniser unless REAL_MODELS=1 is set."""
import io
import json
import uuid

import numpy as np
import soundfile as sf

from englishlab import db, engine
from conftest import FAKE_WORDS, hw


def setup_admin(c):
    r = c.post("/api/setup/admin", json={"display_name": "Admin", "pin": "123456"})
    assert r.status_code == 200, r.text
    return r.json()["id"]


def login_staff(c, sid, pin="123456"):
    c.cookies.clear()
    r = c.post("/api/login/staff", json={"id": sid, "pin": pin})
    assert r.status_code == 200, r.text


def login_student(c, name, dob):
    c.cookies.clear()
    hits = c.get("/api/login/students", params={"q": name[:3]}).json()
    me = next(h for h in hits if h["full_name"] == name)
    r = c.post("/api/login/student", json={"id": me["id"], "dob": dob})
    assert r.status_code == 200, r.text
    return me["id"]


def wav_bytes(seconds=1.0):
    buf = io.BytesIO()
    sf.write(buf, (np.sin(np.arange(int(16000 * seconds)) / 5) * 0.2).astype("float32"), 16000, format="WAV")
    return buf.getvalue()


def make_lesson(c, source="tts", typ="practice", sentences=None):
    sentences = sentences or [{"text": "Welcome to our madrasah."}, {"text": "My name is {NAME}."}]
    r = c.post("/api/staff/lessons", json={
        "title": "Meeting a guest", "category": "Madrasah life", "type": typ, "difficulty": "Beginner",
        "audio_source": source, "guidance_md": "**Madrasah** is said ma-DRA-sah.\n- Say it slowly",
        "sentences": sentences, "vocabulary": [{"word": "welcome", "arabic": "أَهْلًا", "urdu": "خوش آمدید"}]})
    assert r.status_code == 200, r.text
    return r.json()


def test_first_run_and_pin_lockout(app_client):
    c = app_client
    assert c.get("/api/setup/status").json()["needs_setup"]
    sid = setup_admin(c)
    assert c.post("/api/setup/admin", json={"display_name": "X", "pin": "123456"}).status_code == 409
    c.cookies.clear()
    for i in range(4):
        assert c.post("/api/login/staff", json={"id": sid, "pin": "000000"}).status_code == 401
    assert c.post("/api/login/staff", json={"id": sid, "pin": "000000"}).status_code == 423
    # locked even with the right PIN
    assert c.post("/api/login/staff", json={"id": sid, "pin": "123456"}).status_code == 423


def test_students_csv_and_login(app_client):
    c = app_client
    setup_admin(c)
    csv = ("name,dob,father_name,madrasa,student_id,help_language,email,phone\n"
           "Mohammed Faiz,14-03-2008,,Jamia Example,JE-2025-001,ur,,\n"
           "Abdul Rahman,02-11-2007,Abdul Kareem,Jamia Example,JE-2025-002,ta,,9876543210\n"
           "Abdul Rahman,02-11-2007,Syed Ismail,Jamia Example,,te,,\n"
           "Mohd Faiz,14-03-2008,,Jamia Example,,,,\n")
    r = c.post("/api/staff/students/import/check", files={"file": ("s.csv", csv.encode("utf-8"))}).json()
    assert r["ok"] == 4 and not r["errors"]
    assert any(l["name"] == "Mohd Faiz" for l in r["lookalikes"])
    r = c.post("/api/staff/students/import/commit", files={"file": ("s.csv", csv.encode("utf-8"))},
               params={"skip_rows": "5"})
    assert r.json()["imported"] == 3, r.text
    bad = "name,dob,madrasa\nX,31-02-2008,J\n"
    r = c.post("/api/staff/students/import/check", files={"file": ("b.csv", bad.encode())}).json()
    assert r["errors"]
    hits = c.get("/api/login/students", params={"q": "abd"}).json()
    assert len(hits) == 2 and all(h["father_name"] for h in hits)   # look-alikes show father's name
    c.cookies.clear()
    sid = hits[0]["id"]
    assert c.post("/api/login/student", json={"id": sid, "dob": "01-01-2007"}).status_code == 401
    assert c.post("/api/login/student", json={"id": sid, "dob": "2007-11-02"}).status_code == 200
    assert c.get("/api/me").json()["kind"] == "student"
    # a student cannot reach staff endpoints
    assert c.get("/api/staff/students").status_code == 401


def test_tts_lesson_practice_feedback_reports(app_client):
    c = app_client
    admin = setup_admin(c)
    c.post("/api/staff/students", json={"full_name": "Yusuf Ali", "dob": "2008-05-01", "madrasa": "Jamia"})
    L = make_lesson(c)
    lid = L["lesson_id"]
    assert c.post(f"/api/staff/lessons/{lid}/publish").status_code == 400      # audio not made yet
    c.post(f"/api/staff/lessons/{lid}/make-audio")
    engine.run_jobs_now()
    st = c.get(f"/api/staff/lessons/{lid}/audio").json()
    assert st["english_ready"] == 2, st
    r = c.post(f"/api/staff/lessons/{lid}/publish")
    assert r.status_code == 200, r.text
    assert c.get(f"/api/media/sentence/{L['sentences'][0]['id']}").status_code in (200, 404)

    stu = login_student(c, "Yusuf Ali", "01-05-2008")
    cats = c.get("/api/categories").json()
    assert cats[0]["lessons"][0]["id"] == lid
    view = c.get(f"/api/lessons/{lid}").json()
    s0 = view["sentences"][0]
    assert s0["audio"] and s0["word_times"] and len(s0["word_times"]) == 4
    assert "<strong>Madrasah</strong>" in view["guidance_html"] and "<li>" in view["guidance_html"]
    assert c.get(s0["audio"]).status_code == 200
    # activity
    sess = str(uuid.uuid4())
    c.post("/api/activity/session", json={"event_uuid": sess, "version_id": view["version_id"]})
    c.post("/api/activity/beat", json={"event_uuid": sess, "active_ms": 15000, "idle_ms": 0})
    c.post("/api/activity/beat", json={"event_uuid": sess, "active_ms": 999999, "idle_ms": 0})  # clamped
    pb = str(uuid.uuid4())
    for _ in range(2):                                                                         # idempotent
        c.post("/api/activity/playback", json={"event_uuid": pb, "version_id": view["version_id"],
                                               "sentence_id": s0["id"], "part": "practice", "played_ms": 2000,
                                               "completed": True})
    # record: the fake recogniser "hears" one wrong word
    FAKE_WORDS["words"] = hw("Welcome to our school")
    meta = {"client_uuid": str(uuid.uuid4()), "version_id": view["version_id"], "sentence_id": s0["id"],
            "part": "practice", "duration_ms": 1500}
    for _ in range(2):                                                                         # retry = same row
        r = c.post("/api/recordings", data={"meta": json.dumps(meta)}, files={"file": ("a.webm", wav_bytes())})
        assert r.status_code == 200, r.text
    rid = r.json()["id"]
    assert db.scalar("SELECT COUNT(*) FROM recording WHERE student_id = :s", s=stu) == 1
    for _ in range(50):
        chk = c.get(f"/api/recordings/{rid}").json()["check"]
        if chk["status"] == "done":
            break
    assert chk["status"] == "done"
    statuses = {w["word"]: w["status"] for w in chk["words"]}
    assert statuses["Welcome"] == "clear" and statuses["madrasah."] == "not_heard"
    assert "score" not in json.dumps(chk)
    # second attempt never overwrites the first
    meta2 = {**meta, "client_uuid": str(uuid.uuid4())}
    r2 = c.post("/api/recordings", data={"meta": json.dumps(meta2)}, files={"file": ("a.webm", wav_bytes())}).json()
    assert r2["attempt_no"] == 2
    mine = c.get("/api/my/recordings", params={"sentence_id": s0["id"]}).json()
    assert len(mine) == 2
    # summary numbers
    t = c.get("/api/my/summary").json()["totals"]
    assert t["rec_count"] == 2 and t["listen_count"] == 1 and t["listen_ms"] == 2000 and t["session_ms"] == 35000

    # teacher feedback, student reply
    login_staff(c, admin)
    lst = c.get("/api/staff/review", params={"show": "unreviewed"}).json()
    assert len(lst) == 2
    det = c.get(f"/api/staff/recordings/{rid}").json()
    assert det["lesson_sentence"]["audio"] and len(det["other_attempts"]) == 1
    c.post(f"/api/staff/recordings/{rid}/feedback", json={"body": "Say madrasah slowly.", "follow_up": True})
    login_student(c, "Yusuf Ali", "2008-05-01")
    assert c.get("/api/my/feedback/unread").json()["unread"] == 1
    fb = c.get("/api/my/feedback").json()
    assert fb[0]["follow_up"] and fb[0]["thread"][0]["body"] == "Say madrasah slowly."
    c.post(f"/api/my/feedback/{rid}/seen")
    c.post(f"/api/my/feedback/{rid}/reply", json={"body": "I will try again."})
    assert c.get("/api/my/feedback/unread").json()["unread"] == 0
    # students cannot delete; a recording archived by an older version can still be restored
    assert c.post(f"/api/my/recordings/{rid}/archive").status_code in (404, 405)
    assert len(c.get("/api/my/recordings", params={"sentence_id": s0["id"]}).json()) == 2
    db.run("UPDATE recording SET archived_at = :n WHERE id = :i", n=db.now(), i=rid)
    assert len(c.get("/api/my/recordings", params={"sentence_id": s0["id"]}).json()) == 1
    login_staff(c, admin)
    assert c.get("/api/staff/review", params={"show": "new_reply"}).json()
    c.post(f"/api/staff/recordings/{rid}/restore")
    rep = c.get(f"/api/staff/reports/student/{stu}").json()
    assert rep["totals"]["rec_count"] == 2 and rep["lessons"][0]["recordings"] == 2
    x = c.get(f"/api/staff/reports/student/{stu}", params={"format": "xlsx"})
    assert x.status_code == 200 and x.content[:2] == b"PK"
    for url in ("/api/staff/reports/students", "/api/staff/reports/ranking", "/api/staff/reports/low-practice",
                f"/api/staff/reports/lesson/{lid}", "/api/staff/reports/trends", "/api/staff/reports/lessons",
                "/api/staff/dashboard"):
        assert c.get(url).status_code == 200, url
        if "dashboard" not in url:
            assert c.get(url, params={"format": "xlsx"}).content[:2] == b"PK", url

    # editing a published lesson makes version 2; old recordings stay on version 1
    p = c.get(f"/api/staff/lessons/{lid}").json()
    body = {k: p[k] for k in ("title", "category", "type", "difficulty", "audio_source", "accent", "description",
                              "guidance_md", "video_prompt")}
    body["sentences"] = [{"text": "Welcome to our madrasah."}, {"text": "This is new."}]
    body["vocabulary"] = p["vocabulary"]
    e = c.put(f"/api/staff/lessons/{lid}", json=body).json()
    assert e["version_no"] == 2 and e["has_unpublished_changes"]
    assert e["audio"]["english_ready"] == 1          # unchanged sentence keeps its clip
    c.post(f"/api/staff/lessons/{lid}/make-audio")
    engine.run_jobs_now()
    assert c.post(f"/api/staff/lessons/{lid}/publish").status_code == 200
    v1 = db.scalar("SELECT version_id FROM recording WHERE id = :i", i=rid)
    assert db.scalar("SELECT version_no FROM lesson_version WHERE id = :v", v=v1) == 1


def test_mp3_and_text_only(app_client):
    c = app_client
    setup_admin(c)
    L = make_lesson(c, source="none")
    assert c.post(f"/api/staff/lessons/{L['lesson_id']}/publish").status_code == 200
    M = make_lesson(c, source="mp3", sentences=[{"text": "Hello there.", "start_ms": 0, "end_ms": 900}])
    mid = M["lesson_id"]
    r = c.post(f"/api/staff/lessons/{mid}/mp3", files={"file": ("l.mp3", wav_bytes(2))})
    assert r.status_code == 200 and r.json()["mp3_ms"] >= 1900
    FAKE_WORDS["words"] = hw("Hello there")
    assert c.post(f"/api/staff/lessons/{mid}/publish").status_code == 400   # timings being made
    engine.run_jobs_now()
    r = c.post(f"/api/staff/lessons/{mid}/publish")
    assert r.status_code == 200, r.text
    v = c.get(f"/api/staff/lessons/{mid}/preview").json()
    assert v["sentences"][0]["word_times"][0][0] == "Hello"


def test_splitter_and_richtext(app_client):
    from englishlab.lessons import split_text
    from englishlab.richtext import render
    out = split_text("Guest: Assalamu alaikum. How are you?\nStudent: Wa alaikum assalam.", True)
    assert [s["speaker"] for s in out] == ["A", "A", "B"] and len(out) == 3
    assert render("<script>x</script> **b**") == "<p>&lt;script&gt;x&lt;/script&gt; <strong>b</strong></p>"


def test_excel_formula_guard():
    from englishlab.reports import _cell
    assert _cell("body", "=HYPERLINK(1)") == "'=HYPERLINK(1)"
