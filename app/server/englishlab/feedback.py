"""Teacher review of recordings and feedback threads (§7.1 Feedback, §7.2).

Students can read, reply and record a new attempt linked to the feedback, but can never
edit or delete feedback rows.
"""
from __future__ import annotations

import json

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from . import db, recordings, security
from .security import Who

router = APIRouter()


def thread(rid: int) -> list[dict]:
    return db.rows("""SELECT f.id, f.parent_id, f.body, f.follow_up, f.created_at, f.seen_by_student_at,
                        f.seen_by_staff_at, st.display_name AS staff_name, s.full_name AS student_name,
                        (f.author_staff IS NOT NULL) AS from_staff
                      FROM feedback f LEFT JOIN staff st ON st.id = f.author_staff
                      LEFT JOIN student s ON s.id = f.author_student
                      WHERE f.recording_id = :r ORDER BY f.created_at, f.id""", r=rid)


# ---------------- staff ----------------

@router.get("/api/staff/review")
def review_list(student_id: int | None = None, lesson_id: int | None = None, show: str = "all",
                limit: int = 200, w: Who = Depends(security.staff)):
    """show: all | unreviewed | new_reply | follow_up"""
    sql = """SELECT r.id, r.attempt_no, r.part, r.kind, r.duration_ms, r.started_at, r.archived_at,
               st.id AS student_id, st.full_name, st.student_id AS code,
               v.lesson_id, v.title AS lesson_title, v.version_no, s.ord AS sentence_ord, s.text AS sentence_text,
               (SELECT COUNT(*) FROM feedback f WHERE f.recording_id = r.id AND f.author_staff IS NOT NULL) AS staff_comments,
               (SELECT COUNT(*) FROM feedback f WHERE f.recording_id = r.id AND f.author_student IS NOT NULL
                  AND f.seen_by_staff_at IS NULL) AS new_replies,
               (SELECT MAX(follow_up) FROM feedback f WHERE f.recording_id = r.id) AS follow_up
             FROM recording r JOIN student st ON st.id = r.student_id
             LEFT JOIN lesson_version v ON v.id = r.version_id LEFT JOIN sentence s ON s.id = r.sentence_id
             WHERE r.outcome = 'success' AND r.deleted_at IS NULL AND r.part NOT IN ('mic_test')"""
    if student_id:
        sql += " AND r.student_id = :st"
    if lesson_id:
        sql += " AND v.lesson_id = :l"
    if show == "unreviewed":
        sql += " AND NOT EXISTS (SELECT 1 FROM feedback f WHERE f.recording_id = r.id AND f.author_staff IS NOT NULL)"
    elif show == "new_reply":
        sql += """ AND (EXISTS (SELECT 1 FROM feedback f WHERE f.recording_id = r.id AND f.author_student IS NOT NULL
                   AND f.seen_by_staff_at IS NULL) OR r.reply_to_feedback IS NOT NULL AND NOT EXISTS
                   (SELECT 1 FROM feedback f WHERE f.recording_id = r.id))"""
    elif show == "follow_up":
        sql += " AND EXISTS (SELECT 1 FROM feedback f WHERE f.recording_id = r.id AND f.follow_up = 1)"
    sql += " ORDER BY r.started_at DESC LIMIT :lim"
    return db.rows(sql, st=student_id, l=lesson_id, lim=min(limit, 1000))


@router.get("/api/staff/recordings/{rid}")
def review_detail(rid: int, w: Who = Depends(security.staff)):
    r = db.row("""SELECT r.*, st.full_name, st.student_id AS code, v.lesson_id, v.title AS lesson_title, v.version_no,
                    v.audio_source, s.text AS sentence_text, s.ord AS sentence_ord
                  FROM recording r JOIN student st ON st.id = r.student_id
                  LEFT JOIN lesson_version v ON v.id = r.version_id LEFT JOIN sentence s ON s.id = r.sentence_id
                  WHERE r.id = :i""", i=rid)
    if not r:
        raise HTTPException(404, "Recording not found.")
    lesson_audio = None
    if r["sentence_id"]:
        from .lessons import lesson_view
        view = lesson_view(r["version_id"], "kokoro", None)
        lesson_audio = next((s for s in view["sentences"] if s["id"] == r["sentence_id"]), None)
    others = db.rows("""SELECT id, attempt_no, started_at, duration_ms FROM recording WHERE student_id = :s
                        AND sentence_id IS :se AND version_id IS :v AND part = :p AND outcome = 'success'
                        AND deleted_at IS NULL AND id != :i ORDER BY attempt_no""",
                     s=r["student_id"], se=r["sentence_id"], v=r["version_id"], p=r["part"], i=rid)
    db.run("""UPDATE feedback SET seen_by_staff_at = :n WHERE recording_id = :r AND author_student IS NOT NULL
              AND seen_by_staff_at IS NULL""", n=db.now(), r=rid)
    vr = db.row("SELECT * FROM video_review WHERE video_id = :i OR rerecord_id = :i", i=rid)
    return {"recording": {k: r[k] for k in ("id", "attempt_no", "part", "kind", "duration_ms", "started_at",
                                            "archived_at", "full_name", "code", "lesson_id", "lesson_title",
                                            "version_no", "sentence_text", "sentence_ord", "student_id",
                                            "reply_to_feedback")},
            "audio": f"/api/media/recording/{rid}" if r["path"] else None,
            "check": recordings.highlights(rid), "lesson_sentence": lesson_audio,
            "other_attempts": [{**o, "audio": f"/api/media/recording/{o['id']}"} for o in others],
            "thread": thread(rid), "video_review": vr}


class FeedbackIn(BaseModel):
    body: str
    follow_up: bool = False
    parent_id: int | None = None


@router.post("/api/staff/recordings/{rid}/feedback")
def give_feedback(rid: int, p: FeedbackIn, w: Who = Depends(security.staff)):
    if not db.scalar("SELECT 1 FROM recording WHERE id = :i", i=rid):
        raise HTTPException(404, "Recording not found.")
    body = p.body.strip()
    if not body:
        raise HTTPException(400, "Write a comment first.")
    db.run("""INSERT INTO feedback(recording_id, author_staff, parent_id, body, follow_up, created_at)
              VALUES (:r,:s,:p,:b,:f,:n)""", r=rid, s=w.id, p=p.parent_id, b=body[:4000], f=int(p.follow_up), n=db.now())
    return thread(rid)


@router.post("/api/staff/recordings/{rid}/follow-up")
def clear_follow_up(rid: int, on: bool = False, w: Who = Depends(security.staff)):
    db.run("UPDATE feedback SET follow_up = :o WHERE recording_id = :r AND author_staff IS NOT NULL", o=int(on), r=rid)
    return thread(rid)


# ---------------- student ----------------

@router.get("/api/my/feedback")
def my_feedback(w: Who = Depends(security.student)):
    recs = db.rows("""SELECT DISTINCT r.id, r.attempt_no, r.part, r.kind, r.started_at, r.sentence_id, r.version_id,
                        v.lesson_id, v.title AS lesson_title, s.text AS sentence_text, s.ord AS sentence_ord
                      FROM feedback f JOIN recording r ON r.id = f.recording_id
                      LEFT JOIN lesson_version v ON v.id = r.version_id LEFT JOIN sentence s ON s.id = r.sentence_id
                      WHERE r.student_id = :s ORDER BY r.started_at DESC""", s=w.id)
    out = []
    for r in recs:
        t = thread(r["id"])
        last = max(x["created_at"] for x in t)
        out.append({**r, "audio": f"/api/media/recording/{r['id']}" if r["kind"] else None, "thread": t,
                    "unread": sum(1 for x in t if x["from_staff"] and not x["seen_by_student_at"]),
                    "follow_up": any(x["follow_up"] for x in t), "last_at": last})
    out.sort(key=lambda x: x["last_at"], reverse=True)
    return out


@router.get("/api/my/feedback/unread")
def unread(w: Who = Depends(security.student_quiet)):
    return {"unread": db.scalar("""SELECT COUNT(*) FROM feedback f JOIN recording r ON r.id = f.recording_id
                                   WHERE r.student_id = :s AND f.author_staff IS NOT NULL
                                   AND f.seen_by_student_at IS NULL""", s=w.id)}


@router.post("/api/my/feedback/{rid}/seen")
def mark_seen(rid: int, w: Who = Depends(security.student)):
    if not db.scalar("SELECT 1 FROM recording WHERE id = :i AND student_id = :s", i=rid, s=w.id):
        raise HTTPException(404, "Not found.")
    db.run("""UPDATE feedback SET seen_by_student_at = :n WHERE recording_id = :r AND author_staff IS NOT NULL
                  AND seen_by_student_at IS NULL""", n=db.now(), r=rid)
    db.run("INSERT OR IGNORE INTO event(event_uuid, student_id, type, payload, ts) VALUES (:u,:s,'feedback_read',:p,:n)",
           u=f"fbread-{rid}-{db.now()}", s=w.id, p=json.dumps({"recording_id": rid}), n=db.now())
    return {"ok": True}


class ReplyIn(BaseModel):
    body: str


@router.post("/api/my/feedback/{rid}/reply")
def reply(rid: int, p: ReplyIn, w: Who = Depends(security.student)):
    if not db.scalar("SELECT 1 FROM recording WHERE id = :i AND student_id = :s", i=rid, s=w.id):
        raise HTTPException(404, "Not found.")
    last_staff = db.scalar("SELECT MAX(id) FROM feedback WHERE recording_id = :r AND author_staff IS NOT NULL", r=rid)
    if not last_staff:
        raise HTTPException(400, "There is no teacher comment to reply to.")
    body = p.body.strip()
    if not body:
        raise HTTPException(400, "Write your reply first.")
    db.run("""INSERT INTO feedback(recording_id, author_student, parent_id, body, created_at)
              VALUES (:r,:s,:p,:b,:n)""", r=rid, s=w.id, p=last_staff, b=body[:2000], n=db.now())
    return thread(rid)
