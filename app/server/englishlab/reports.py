"""Reports (§5.6, §7.1 My report, §7.2 Reports) and Excel files.

Every number comes from the same SQL, so screens, report exports and each student's
Activity.xlsx agree. There is no score or proficiency ranking anywhere; the activity
ranking orders students by practice time only.
"""
from __future__ import annotations

import datetime as dt
import io
import logging
import threading
import time

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter

from . import db, files, security
from .security import Who

router = APIRouter()
log = logging.getLogger("englishlab.reports")
TZ = "+330 minutes"          # India; local dates for daily/weekly/monthly grouping


def _range(frm: str | None, to: str | None) -> tuple[str, str]:
    """Local dates (YYYY-MM-DD) to a UTC text range for WHERE ts >= :a AND ts < :b."""
    def utc(d: str, add_days: int = 0) -> str:
        x = dt.datetime.fromisoformat(d) + dt.timedelta(days=add_days) - dt.timedelta(minutes=330)
        return x.strftime("%Y-%m-%dT%H:%M:%S.000Z")
    a = utc(frm) if frm else "0000"
    b = utc(to, 1) if to else "9999"
    return a, b


def totals(student_id: int | None = None, frm: str | None = None, to: str | None = None) -> list[dict]:
    a, b = _range(frm, to)
    where = "WHERE s.id = :sid" if student_id else "WHERE s.active = 1"
    return db.rows(f"""
      SELECT s.id AS student_id, s.student_id AS code, s.full_name, s.madrasa,
        (SELECT COUNT(*) FROM playback p WHERE p.student_id = s.id AND p.media_kind='lesson' AND p.started_at >= :a AND p.started_at < :b) AS listen_count,
        (SELECT COUNT(*) FROM playback p WHERE p.student_id = s.id AND p.media_kind='lesson' AND p.completed = 1 AND p.started_at >= :a AND p.started_at < :b) AS listen_completed,
        (SELECT IFNULL(SUM(played_ms),0) FROM playback p WHERE p.student_id = s.id AND p.media_kind='lesson' AND p.started_at >= :a AND p.started_at < :b) AS listen_ms,
        (SELECT COUNT(*) FROM recording r WHERE r.student_id = s.id AND r.outcome='success' AND r.part!='mic_test' AND r.started_at >= :a AND r.started_at < :b) AS rec_count,
        (SELECT IFNULL(SUM(duration_ms),0) FROM recording r WHERE r.student_id = s.id AND r.outcome='success' AND r.part!='mic_test' AND r.started_at >= :a AND r.started_at < :b) AS rec_ms,
        (SELECT COUNT(*) FROM recording r WHERE r.student_id = s.id AND r.outcome='cancelled' AND r.started_at >= :a AND r.started_at < :b) AS rec_cancelled,
        (SELECT COUNT(*) FROM recording r WHERE r.student_id = s.id AND r.outcome='failed' AND r.started_at >= :a AND r.started_at < :b) AS rec_failed,
        (SELECT COUNT(DISTINCT lv.lesson_id) FROM lesson_session ls JOIN lesson_version lv ON lv.id = ls.version_id
           WHERE ls.student_id = s.id AND ls.opened_at >= :a AND ls.opened_at < :b) AS lessons_practised,
        (SELECT COUNT(*) FROM lesson_session ls WHERE ls.student_id = s.id AND ls.opened_at >= :a AND ls.opened_at < :b) AS sessions,
        (SELECT IFNULL(SUM(active_ms + idle_ms),0) FROM lesson_session ls WHERE ls.student_id = s.id AND ls.opened_at >= :a AND ls.opened_at < :b) AS session_ms,
        (SELECT MAX(x) FROM (SELECT MAX(last_beat_at) AS x FROM lesson_session WHERE student_id = s.id
                              UNION SELECT MAX(started_at) FROM recording WHERE student_id = s.id)) AS last_active,
        (SELECT COUNT(*) FROM video_review vr WHERE vr.student_id = s.id AND vr.submitted_at IS NOT NULL) AS video_reviews
      FROM s_placeholder s {where} ORDER BY s.full_name""".replace("s_placeholder", "student"),
        a=a, b=b, sid=student_id)


def _with_active(rows: list[dict]) -> list[dict]:
    lim = db.setting_int("low_practice_minutes_per_week")
    week = totals_map(frm=(dt.date.today() - dt.timedelta(days=6)).isoformat())
    for r in rows:
        r["active_ms"] = r["listen_ms"] + r["rec_ms"]
        w = week.get(r["student_id"])
        r["active_ms_7d"] = (w["listen_ms"] + w["rec_ms"]) if w else 0
        r["low_practice"] = r["active_ms_7d"] < lim * 60_000
        r["video_review"] = "done" if r["video_reviews"] else "not done"
    return rows


def totals_map(frm: str | None = None, to: str | None = None) -> dict[int, dict]:
    return {r["student_id"]: r for r in totals(None, frm, to)}


def lesson_history(student_id: int) -> list[dict]:
    return db.rows("""
      SELECT l.id AS lesson_id, cv.title, c.name AS category, cv.type,
        MIN(ls.opened_at) AS first_opened, MAX(ls.last_beat_at) AS last_opened, COUNT(DISTINCT ls.event_uuid) AS sessions,
        IFNULL(SUM(ls.active_ms + ls.idle_ms),0) AS session_ms,
        (SELECT COUNT(*) FROM playback p JOIN lesson_version v ON v.id = p.version_id WHERE v.lesson_id = l.id
           AND p.student_id = :s AND p.media_kind = 'lesson') AS listens,
        (SELECT IFNULL(SUM(p.played_ms),0) FROM playback p JOIN lesson_version v ON v.id = p.version_id WHERE v.lesson_id = l.id
           AND p.student_id = :s AND p.media_kind = 'lesson') AS listen_ms,
        (SELECT COUNT(*) FROM recording r JOIN lesson_version v ON v.id = r.version_id WHERE v.lesson_id = l.id
           AND r.student_id = :s AND r.outcome = 'success') AS recordings,
        (SELECT IFNULL(SUM(r.duration_ms),0) FROM recording r JOIN lesson_version v ON v.id = r.version_id WHERE v.lesson_id = l.id
           AND r.student_id = :s AND r.outcome = 'success') AS rec_ms,
        (SELECT COUNT(DISTINCT r.sentence_id) FROM recording r JOIN lesson_version v ON v.id = r.version_id
           WHERE v.lesson_id = l.id AND r.student_id = :s AND r.outcome = 'success' AND r.sentence_id IS NOT NULL) AS sentences_recorded,
        (SELECT COUNT(*) FROM sentence se WHERE se.version_id = l.current_version) AS sentences_total,
        (SELECT GROUP_CONCAT(DISTINCT json_extract(e.payload, '$.part')) FROM event e JOIN lesson_version v ON v.id = e.version_id
           WHERE v.lesson_id = l.id AND e.student_id = :s AND e.type = 'part_complete') AS parts_completed
      FROM lesson_session ls JOIN lesson_version lv ON lv.id = ls.version_id JOIN lesson l ON l.id = lv.lesson_id
      JOIN lesson_version cv ON cv.id = COALESCE(l.current_version, lv.id) JOIN category c ON c.id = l.category_id
      WHERE ls.student_id = :s GROUP BY l.id ORDER BY last_opened DESC""", s=student_id)


def sentence_activity(student_id: int, lesson_id: int) -> list[dict]:
    return db.rows("""
      SELECT v.version_no, se.ord, se.text,
        (SELECT COUNT(*) FROM playback p WHERE p.sentence_id = se.id AND p.student_id = :s AND p.media_kind='lesson') AS listens,
        (SELECT COUNT(*) FROM recording r WHERE r.sentence_id = se.id AND r.student_id = :s AND r.outcome='success') AS recordings,
        (SELECT COUNT(*) FROM recording r WHERE r.sentence_id = se.id AND r.student_id = :s AND r.outcome!='success') AS failed_or_cancelled
      FROM sentence se JOIN lesson_version v ON v.id = se.version_id
      WHERE v.lesson_id = :l AND (EXISTS (SELECT 1 FROM playback p WHERE p.sentence_id = se.id AND p.student_id = :s)
         OR EXISTS (SELECT 1 FROM recording r WHERE r.sentence_id = se.id AND r.student_id = :s)
         OR v.id = (SELECT current_version FROM lesson WHERE id = :l))
      ORDER BY v.version_no, se.ord""", s=student_id, l=lesson_id)


def lesson_report(lesson_id: int, frm: str | None = None, to: str | None = None) -> dict:
    a, b = _range(frm, to)
    students = db.rows("""
      SELECT s.id AS student_id, s.student_id AS code, s.full_name,
        COUNT(DISTINCT ls.event_uuid) AS sessions, IFNULL(SUM(ls.active_ms + ls.idle_ms),0) AS session_ms,
        (SELECT COUNT(*) FROM playback p JOIN lesson_version v ON v.id = p.version_id WHERE v.lesson_id = :l
           AND p.student_id = s.id AND p.media_kind='lesson' AND p.started_at >= :a AND p.started_at < :b) AS listens,
        (SELECT COUNT(*) FROM recording r JOIN lesson_version v ON v.id = r.version_id WHERE v.lesson_id = :l
           AND r.student_id = s.id AND r.outcome='success' AND r.started_at >= :a AND r.started_at < :b) AS recordings
      FROM lesson_session ls JOIN lesson_version lv ON lv.id = ls.version_id JOIN student s ON s.id = ls.student_id
      WHERE lv.lesson_id = :l AND ls.opened_at >= :a AND ls.opened_at < :b GROUP BY s.id ORDER BY s.full_name""",
                       l=lesson_id, a=a, b=b)
    sentences = db.rows("""
      SELECT v.version_no, se.ord, se.text,
        (SELECT COUNT(*) FROM playback p WHERE p.sentence_id = se.id AND p.media_kind='lesson' AND p.started_at >= :a AND p.started_at < :b) AS listens,
        (SELECT COUNT(*) FROM recording r WHERE r.sentence_id = se.id AND r.outcome='success' AND r.started_at >= :a AND r.started_at < :b) AS recordings,
        (SELECT COUNT(DISTINCT r.student_id) FROM recording r WHERE r.sentence_id = se.id AND r.outcome='success' AND r.started_at >= :a AND r.started_at < :b) AS students
      FROM sentence se JOIN lesson_version v ON v.id = se.version_id
      WHERE v.lesson_id = :l AND v.published_at IS NOT NULL ORDER BY v.version_no, se.ord""", l=lesson_id, a=a, b=b)
    title = db.scalar("""SELECT v.title FROM lesson l JOIN lesson_version v ON v.id = COALESCE(l.current_version, l.draft_version)
                         WHERE l.id = :l""", l=lesson_id)
    return {"lesson_id": lesson_id, "title": title, "students": students, "sentences": sentences}


def trends(granularity: str = "day", student_id: int | None = None, frm: str | None = None, to: str | None = None) -> list[dict]:
    fmt = {"day": "%Y-%m-%d", "week": "%Y-W%W", "month": "%Y-%m"}.get(granularity)
    if not fmt:
        raise HTTPException(400, "Use day, week or month.")
    if not frm:
        frm = (dt.date.today() - dt.timedelta(days={"day": 29, "week": 7 * 11, "month": 365}[granularity])).isoformat()
    a, b = _range(frm, to)
    st = "AND student_id = :s" if student_id else ""
    q = f"""
      SELECT period, SUM(listens) AS listens, SUM(listen_ms) AS listen_ms, SUM(recs) AS recordings, SUM(rec_ms) AS rec_ms,
             COUNT(DISTINCT sid) AS active_students FROM (
        SELECT strftime('{fmt}', started_at, '{TZ}') AS period, student_id AS sid, 1 AS listens, played_ms AS listen_ms, 0 AS recs, 0 AS rec_ms
          FROM playback WHERE media_kind='lesson' AND started_at >= :a AND started_at < :b {st}
        UNION ALL
        SELECT strftime('{fmt}', started_at, '{TZ}'), student_id, 0, 0, 1, duration_ms
          FROM recording WHERE outcome='success' AND part != 'mic_test' AND started_at >= :a AND started_at < :b {st}
      ) GROUP BY period ORDER BY period"""
    rows = db.rows(q, a=a, b=b, s=student_id)
    for r in rows:
        r["active_ms"] = r["listen_ms"] + r["rec_ms"]
    return rows


# ---------------- endpoints ----------------

def _xlsx_or_json(data, name: str, sheets_fn):
    return data if name is None else xlsx_response(sheets_fn(), name)


@router.get("/api/my/summary")
def my_summary(w: Who = Depends(security.student)):
    t = _with_active(totals(w.id))[0]
    recent = db.rows("""SELECT ls.opened_at, v.title, v.lesson_id, (ls.active_ms + ls.idle_ms) AS session_ms,
                          (SELECT COUNT(*) FROM recording r WHERE r.student_id = ls.student_id AND r.version_id = ls.version_id
                             AND r.outcome='success' AND r.started_at >= ls.opened_at AND r.started_at <= ls.last_beat_at) AS recordings
                        FROM lesson_session ls JOIN lesson_version v ON v.id = ls.version_id
                        WHERE ls.student_id = :s ORDER BY ls.opened_at DESC LIMIT 10""", s=w.id)
    unread = db.scalar("""SELECT COUNT(*) FROM feedback f JOIN recording r ON r.id = f.recording_id
                          WHERE r.student_id = :s AND f.author_staff IS NOT NULL AND f.seen_by_student_at IS NULL""", s=w.id)
    return {"totals": t, "recent": recent, "unread_feedback": unread}


@router.get("/api/my/report")
def my_report(w: Who = Depends(security.student)):
    return student_report(w.id)


def student_report(sid: int) -> dict:
    s = db.row("SELECT id, student_id, full_name, madrasa, dob, father_name FROM student WHERE id = :i", i=sid)
    if not s:
        raise HTTPException(404, "Student not found.")
    fb = db.row("""SELECT COUNT(*) AS comments, SUM(f.author_student IS NOT NULL) AS replies,
                     SUM(f.follow_up) AS follow_ups FROM feedback f JOIN recording r ON r.id = f.recording_id
                   WHERE r.student_id = :s""", s=sid)
    return {"student": s, "totals": _with_active(totals(sid))[0], "lessons": lesson_history(sid),
            "feedback": {k: v or 0 for k, v in fb.items()}}


@router.get("/api/staff/reports/student/{sid}")
def staff_student_report(sid: int, format: str | None = None, w: Who = Depends(security.staff)):
    r = student_report(sid)
    if format == "xlsx":
        return xlsx_response(student_sheets(sid, r), f"{r['student']['student_id']}_report.xlsx")
    return r


@router.get("/api/staff/reports/student/{sid}/lesson/{lid}")
def staff_student_lesson(sid: int, lid: int, w: Who = Depends(security.staff)):
    return sentence_activity(sid, lid)


@router.get("/api/my/report/lesson/{lid}")
def my_lesson_sentences(lid: int, w: Who = Depends(security.student)):
    return sentence_activity(w.id, lid)


@router.get("/api/staff/reports/students")
def all_students(frm: str | None = None, to: str | None = None, format: str | None = None,
                 w: Who = Depends(security.staff)):
    rows = _with_active(totals(None, frm, to))
    if format == "xlsx":
        return xlsx_response([("All students", STUDENT_COLS, rows)], "all_students.xlsx")
    return rows


@router.get("/api/staff/reports/ranking")
def ranking(frm: str | None = None, to: str | None = None, format: str | None = None, w: Who = Depends(security.staff)):
    rows = sorted(_with_active(totals(None, frm, to)), key=lambda r: -r["active_ms"])
    for i, r in enumerate(rows, 1):
        r["rank"] = i
    if format == "xlsx":
        return xlsx_response([("Activity ranking", [("rank", "Rank")] + STUDENT_COLS, rows)], "activity_ranking.xlsx")
    return rows


@router.get("/api/staff/reports/low-practice")
def low_practice(format: str | None = None, w: Who = Depends(security.staff)):
    rows = [r for r in _with_active(totals(None)) if r["low_practice"]]
    if format == "xlsx":
        return xlsx_response([("Low practice (7 days)", STUDENT_COLS, rows)], "low_practice.xlsx")
    return {"threshold_minutes": db.setting_int("low_practice_minutes_per_week"), "students": rows}


@router.get("/api/staff/reports/lesson/{lid}")
def staff_lesson_report(lid: int, frm: str | None = None, to: str | None = None, format: str | None = None,
                        w: Who = Depends(security.staff)):
    r = lesson_report(lid, frm, to)
    if format == "xlsx":
        return xlsx_response([
            ("Students", [("code", "Student ID"), ("full_name", "Name"), ("sessions", "Visits"),
                          ("session_ms", "Session time (min)"), ("listens", "Listens"), ("recordings", "Recordings")],
             r["students"]),
            ("Sentences", [("version_no", "Version"), ("ord", "No."), ("text", "Sentence"), ("listens", "Listens"),
                           ("recordings", "Recordings"), ("students", "Students recorded")], r["sentences"])],
            f"lesson_{lid}_report.xlsx")
    return r


@router.get("/api/staff/reports/lessons")
def lessons_overview(frm: str | None = None, to: str | None = None, format: str | None = None,
                     w: Who = Depends(security.staff)):
    a, b = _range(frm, to)
    rows = db.rows("""
      SELECT l.id AS lesson_id, c.name AS category, v.title, v.type, l.status,
        (SELECT COUNT(DISTINCT ls.student_id) FROM lesson_session ls JOIN lesson_version lv ON lv.id = ls.version_id
           WHERE lv.lesson_id = l.id AND ls.opened_at >= :a AND ls.opened_at < :b) AS students,
        (SELECT COUNT(*) FROM playback p JOIN lesson_version lv ON lv.id = p.version_id
           WHERE lv.lesson_id = l.id AND p.media_kind='lesson' AND p.started_at >= :a AND p.started_at < :b) AS listens,
        (SELECT COUNT(*) FROM recording r JOIN lesson_version lv ON lv.id = r.version_id
           WHERE lv.lesson_id = l.id AND r.outcome='success' AND r.started_at >= :a AND r.started_at < :b) AS recordings
      FROM lesson l JOIN lesson_version v ON v.id = COALESCE(l.current_version, l.draft_version)
      JOIN category c ON c.id = l.category_id ORDER BY c.ord, l.ord""", a=a, b=b)
    if format == "xlsx":
        return xlsx_response([("Lessons", [("lesson_id", "Lesson ID"), ("category", "Category"), ("title", "Title"),
                                           ("type", "Type"), ("status", "Status"), ("students", "Students"),
                                           ("listens", "Listens"), ("recordings", "Recordings")], rows)], "lessons.xlsx")
    return rows


@router.get("/api/staff/reports/trends")
def staff_trends(granularity: str = "day", student_id: int | None = None, frm: str | None = None,
                 to: str | None = None, format: str | None = None, w: Who = Depends(security.staff)):
    rows = trends(granularity, student_id, frm, to)
    if format == "xlsx":
        return xlsx_response([(f"Trends by {granularity}", TREND_COLS, rows)], f"trends_{granularity}.xlsx")
    return rows


@router.get("/api/my/trends")
def my_trends(granularity: str = "day", w: Who = Depends(security.student)):
    return trends(granularity, w.id)


@router.get("/api/staff/dashboard")
def staff_dashboard(w: Who = Depends(security.staff)):
    from .recordings import disk_status
    last = db.row("SELECT finished_at FROM backup_log WHERE outcome = 'ok' ORDER BY id DESC LIMIT 1")
    days = None
    if last and last["finished_at"]:
        days = (dt.datetime.now(dt.timezone.utc) - dt.datetime.fromisoformat(last["finished_at"].replace("Z", "+00:00"))).days
    today = dt.date.today().isoformat()
    a, b = _range(today, today)
    return {
        "students": db.scalar("SELECT COUNT(*) FROM student WHERE active = 1"),
        "lessons_published": db.scalar("SELECT COUNT(*) FROM lesson WHERE status = 'published'"),
        "recordings_today": db.scalar("SELECT COUNT(*) FROM recording WHERE outcome='success' AND started_at >= :a AND started_at < :b", a=a, b=b),
        "students_today": db.scalar("SELECT COUNT(DISTINCT student_id) FROM lesson_session WHERE opened_at >= :a AND opened_at < :b", a=a, b=b),
        "new_replies": db.scalar("SELECT COUNT(*) FROM feedback WHERE author_student IS NOT NULL AND seen_by_staff_at IS NULL"),
        "video_reviews_waiting": db.scalar("""SELECT COUNT(*) FROM video_review vr WHERE vr.submitted_at IS NOT NULL AND NOT EXISTS
                                              (SELECT 1 FROM feedback f WHERE f.recording_id = vr.video_id AND f.author_staff IS NOT NULL)"""),
        "low_practice": sum(1 for r in _with_active(totals(None)) if r["low_practice"]),
        "last_backup_days": days, "disk": disk_status(),
        "audio_jobs": {r["kind"]: r["n"] for r in db.rows(
            "SELECT kind, COUNT(*) AS n FROM job WHERE status IN ('queued','running') GROUP BY kind")
            if r["kind"] != "tts_silma" or db.setting("silma_enabled") == "1"},
    }


# ---------------- Excel ----------------

STUDENT_COLS = [("code", "Student ID"), ("full_name", "Name"), ("madrasa", "Madrasa"),
                ("lessons_practised", "Lessons practised"), ("sessions", "Lesson visits"),
                ("session_ms", "Lesson session time (min)"), ("active_ms", "Active practice (min)"),
                ("listen_count", "Listens"), ("listen_completed", "Listens completed"), ("listen_ms", "Listening time (min)"),
                ("rec_count", "Recordings"), ("rec_ms", "Recording time (min)"), ("rec_cancelled", "Cancelled"),
                ("rec_failed", "Failed"), ("active_ms_7d", "Practice last 7 days (min)"), ("low_practice", "Low practice"),
                ("video_review", "Video review"), ("last_active", "Last active")]
TREND_COLS = [("period", "Period"), ("active_students", "Active students"), ("listens", "Listens"),
              ("listen_ms", "Listening (min)"), ("recordings", "Recordings"), ("rec_ms", "Recording (min)"),
              ("active_ms", "Active practice (min)")]


def _cell(key: str, v):
    if v is None:
        return ""
    if key.endswith("_ms") and isinstance(v, (int, float)):
        return round(v / 60000, 1)
    if isinstance(v, bool):
        return "yes" if v else "no"
    if isinstance(v, str):
        if key.endswith(("_at", "_active", "opened")) and len(v) >= 19 and v[4] == "-":
            try:
                t = dt.datetime.fromisoformat(v.replace("Z", "+00:00")) + dt.timedelta(minutes=330)
                return t.strftime("%Y-%m-%d %H:%M")
            except ValueError:
                pass
        if v[:1] in ("=", "+", "-", "@", "\t", "\r"):      # never let a cell become a formula
            return "'" + v
    return v


def workbook(sheets: list[tuple[str, list[tuple[str, str]], list[dict]]]) -> Workbook:
    wb = Workbook()
    wb.remove(wb.active)
    bold = Font(bold=True)
    fill = PatternFill("solid", fgColor="E8EFE9")
    for title, cols, rows in sheets:
        ws = wb.create_sheet(title[:31])
        ws.append([h for _, h in cols])
        for c in ws[1]:
            c.font, c.fill = bold, fill
        for r in rows:
            ws.append([_cell(k, r.get(k)) for k, _ in cols])
        for i, (k, h) in enumerate(cols, 1):
            width = max([len(str(h))] + [len(str(_cell(k, r.get(k)))) for r in rows[:200]]) + 2
            ws.column_dimensions[get_column_letter(i)].width = min(60, width)
        ws.freeze_panes = "A2"
    return wb


def xlsx_response(sheets, name: str):
    buf = io.BytesIO()
    workbook(sheets).save(buf)
    buf.seek(0)
    return StreamingResponse(buf, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                             headers={"Content-Disposition": f'attachment; filename="{name}"'})


LESSON_COLS = [("lesson_id", "Lesson ID"), ("category", "Category"), ("title", "Lesson"), ("type", "Type"),
               ("first_opened", "First opened"), ("last_opened", "Last opened"), ("sessions", "Visits"),
               ("session_ms", "Session time (min)"), ("listens", "Listens"), ("listen_ms", "Listening (min)"),
               ("recordings", "Recordings"), ("rec_ms", "Recording (min)"), ("sentences_recorded", "Sentences recorded"),
               ("sentences_total", "Sentences in lesson"), ("parts_completed", "Parts completed")]


def student_sheets(sid: int, rep: dict | None = None):
    rep = rep or student_report(sid)
    s, t = rep["student"], rep["totals"]
    summary = [{"k": "Student ID", "v": s["student_id"]}, {"k": "Name", "v": s["full_name"]},
               {"k": "Madrasa", "v": s["madrasa"]}] + [{"k": h, "v": _cell(k, t.get(k))} for k, h in STUDENT_COLS[3:]]
    sentences = []
    for l in rep["lessons"]:
        for r in sentence_activity(sid, l["lesson_id"]):
            sentences.append({"lesson": l["title"], **r})
    recs = db.rows("""SELECT r.started_at, v.title AS lesson, v.version_no, s.ord, r.part, r.attempt_no, r.outcome,
                        r.duration_ms, r.archived_at, (SELECT COUNT(*) FROM feedback f WHERE f.recording_id = r.id) AS feedback
                      FROM recording r LEFT JOIN lesson_version v ON v.id = r.version_id LEFT JOIN sentence s ON s.id = r.sentence_id
                      WHERE r.student_id = :s AND r.part != 'mic_test' ORDER BY r.started_at""", s=sid)
    fb = db.rows("""SELECT f.created_at, v.title AS lesson, s.ord, CASE WHEN f.author_staff IS NULL THEN 'Student' ELSE st.display_name END AS who,
                      f.body, f.follow_up FROM feedback f JOIN recording r ON r.id = f.recording_id
                    LEFT JOIN staff st ON st.id = f.author_staff LEFT JOIN lesson_version v ON v.id = r.version_id
                    LEFT JOIN sentence s ON s.id = r.sentence_id WHERE r.student_id = :s ORDER BY f.created_at""", s=sid)
    return [
        ("Summary", [("k", "Item"), ("v", "Value")], summary),
        ("Lessons", LESSON_COLS, rep["lessons"]),
        ("Sentences", [("lesson", "Lesson"), ("version_no", "Version"), ("ord", "No."), ("text", "Sentence"),
                       ("listens", "Listens"), ("recordings", "Recordings"), ("failed_or_cancelled", "Failed/cancelled")], sentences),
        ("Recordings", [("started_at", "Date"), ("lesson", "Lesson"), ("version_no", "Version"), ("ord", "Sentence"),
                        ("part", "Part"), ("attempt_no", "Attempt"), ("outcome", "Outcome"), ("duration_ms", "Length (min)"),
                        ("archived_at", "Deleted by student"), ("feedback", "Feedback")], recs),
        ("Feedback", [("created_at", "Date"), ("lesson", "Lesson"), ("ord", "Sentence"), ("who", "From"),
                      ("body", "Comment"), ("follow_up", "Follow-up")], fb),
        ("Trends", TREND_COLS, trends("week", sid, "2000-01-01")),
    ]


def write_activity_xlsx(sid: int) -> None:
    code = db.scalar("SELECT student_id FROM student WHERE id = :i", i=sid)
    if not code:
        return
    path = files.activity_xlsx(code)
    tmp = path.with_suffix(".tmp.xlsx")
    workbook(student_sheets(sid)).save(tmp)
    tmp.replace(path)


def schedule_activity_xlsx(sid: int) -> None:
    def go():
        try:
            write_activity_xlsx(sid)
        except Exception:
            log.exception("Activity.xlsx failed for %s", sid)
    threading.Thread(target=go, daemon=True).start()


def rebuild_all_activity_xlsx() -> int:
    n = 0
    for r in db.rows("SELECT id FROM student"):
        write_activity_xlsx(r["id"])
        n += 1
    return n


def _idle_loop(stop: threading.Event) -> None:
    """Rebuild Activity.xlsx for students idle for 10 minutes since their last activity."""
    done: dict[int, str] = {}
    while not stop.wait(120):
        try:
            cutoff = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(minutes=10)).strftime("%Y-%m-%dT%H:%M:%S.000Z")
            for r in db.rows("""SELECT student_id, MAX(last_beat_at) AS last FROM lesson_session GROUP BY student_id
                                HAVING last < :c""", c=cutoff):
                if done.get(r["student_id"]) != r["last"]:
                    write_activity_xlsx(r["student_id"])
                    done[r["student_id"]] = r["last"]
        except Exception:
            log.exception("idle xlsx loop")


_xlsx_stop = threading.Event()


def start_background() -> None:
    _xlsx_stop.clear()
    threading.Thread(target=_idle_loop, args=(_xlsx_stop,), daemon=True, name="xlsx").start()


def stop_background() -> None:
    _xlsx_stop.set()


_ = time
