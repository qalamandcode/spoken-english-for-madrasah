"""Video review lesson (§7.1): the optional 5-step self-review wizard, and the teachers'
list of submitted reviews. Steps go in order; the student can leave and continue later."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from . import db, security
from .security import Who

router = APIRouter()


def _lesson_version(lesson_id: int) -> dict:
    v = db.row("""SELECT v.* FROM lesson l JOIN lesson_version v ON v.id = l.current_version
                  WHERE l.id = :l AND l.status = 'published' AND v.type = 'video_review'""", l=lesson_id)
    if not v:
        raise HTTPException(404, "This video lesson is not available.")
    return v


def _view(r: dict | None) -> dict | None:
    if not r:
        return None
    out = dict(r)
    out["video"] = f"/api/media/recording/{r['video_id']}" if r["video_id"] else None
    out["rerecord"] = f"/api/media/recording/{r['rerecord_id']}" if r["rerecord_id"] else None
    return out


@router.get("/api/video/{lesson_id}")
def state(lesson_id: int, w: Who = Depends(security.student)):
    v = _lesson_version(lesson_id)
    cur = db.row("""SELECT * FROM video_review WHERE student_id = :s AND version_id IN
                    (SELECT id FROM lesson_version WHERE lesson_id = :l) ORDER BY attempt_no DESC LIMIT 1""",
                 s=w.id, l=lesson_id)
    past = db.rows("""SELECT * FROM video_review WHERE student_id = :s AND submitted_at IS NOT NULL AND version_id IN
                      (SELECT id FROM lesson_version WHERE lesson_id = :l) ORDER BY attempt_no DESC""", s=w.id, l=lesson_id)
    return {"version_id": v["id"], "prompt": v["video_prompt"], "title": v["title"],
            "video_height": db.setting_int("video_height"), "current": _view(cur) if cur and not cur["submitted_at"] else None,
            "submitted": [_view(p) for p in past]}


@router.post("/api/video/{lesson_id}/start")
def start(lesson_id: int, w: Who = Depends(security.student)):
    v = _lesson_version(lesson_id)
    open_one = db.row("""SELECT id FROM video_review WHERE student_id = :s AND version_id = :v AND submitted_at IS NULL""",
                      s=w.id, v=v["id"])
    if open_one:
        return _view(db.row("SELECT * FROM video_review WHERE id = :i", i=open_one["id"]))
    n = (db.scalar("SELECT MAX(attempt_no) FROM video_review WHERE student_id = :s AND version_id = :v",
                   s=w.id, v=v["id"]) or 0) + 1
    rid = db.run("""INSERT INTO video_review(student_id, version_id, attempt_no, created_at) VALUES (:s,:v,:n,:t)""",
                 s=w.id, v=v["id"], n=n, t=db.now())
    return _view(db.row("SELECT * FROM video_review WHERE id = :i", i=rid))


class StepIn(BaseModel):
    step_done: int | None = None
    video_id: int | None = None
    notes_body: str | None = None
    notes_voice: str | None = None
    rerecord_id: int | None = None


@router.put("/api/video/review/{rid}")
def update(rid: int, p: StepIn, w: Who = Depends(security.student)):
    r = db.row("SELECT * FROM video_review WHERE id = :i AND student_id = :s", i=rid, s=w.id)
    if not r:
        raise HTTPException(404, "Not found.")
    if r["submitted_at"]:
        raise HTTPException(400, "This review was already submitted. Start a new one.")
    for rec_id in (p.video_id, p.rerecord_id):
        if rec_id and not db.scalar("SELECT 1 FROM recording WHERE id = :i AND student_id = :s AND kind = 'video'",
                                    i=rec_id, s=w.id):
            raise HTTPException(400, "Unknown video.")
    step = r["step_done"]
    if p.step_done is not None:
        if p.step_done > step + 1:
            raise HTTPException(400, "Please do the steps in order.")
        if p.step_done >= 1 and not (p.video_id or r["video_id"]):
            raise HTTPException(400, "Record your video first (step 1).")
        step = max(step, p.step_done)
    db.run("""UPDATE video_review SET step_done = :st, video_id = COALESCE(:v, video_id),
              notes_body = COALESCE(:nb, notes_body), notes_voice = COALESCE(:nv, notes_voice),
              rerecord_id = COALESCE(:rr, rerecord_id) WHERE id = :i""",
           st=step, v=p.video_id, nb=p.notes_body, nv=p.notes_voice, rr=p.rerecord_id, i=rid)
    return _view(db.row("SELECT * FROM video_review WHERE id = :i", i=rid))


@router.post("/api/video/review/{rid}/submit")
def submit(rid: int, w: Who = Depends(security.student)):
    r = db.row("SELECT * FROM video_review WHERE id = :i AND student_id = :s", i=rid, s=w.id)
    if not r:
        raise HTTPException(404, "Not found.")
    if r["step_done"] < 5:
        raise HTTPException(400, "Finish all 5 steps before sending it to your teacher.")
    db.run("UPDATE video_review SET submitted_at = :n WHERE id = :i AND submitted_at IS NULL", n=db.now(), i=rid)
    return _view(db.row("SELECT * FROM video_review WHERE id = :i", i=rid))


# ---------------- staff ----------------

@router.get("/api/staff/video-reviews")
def reviews(w: Who = Depends(security.staff)):
    rs = db.rows("""SELECT vr.*, s.full_name, s.student_id AS code, v.title AS lesson_title,
                      (SELECT COUNT(*) FROM feedback f WHERE f.recording_id = vr.video_id AND f.author_staff IS NOT NULL) AS comments
                    FROM video_review vr JOIN student s ON s.id = vr.student_id
                    JOIN lesson_version v ON v.id = vr.version_id
                    WHERE vr.submitted_at IS NOT NULL ORDER BY vr.submitted_at DESC LIMIT 500""")
    return [_view(r) for r in rs]
