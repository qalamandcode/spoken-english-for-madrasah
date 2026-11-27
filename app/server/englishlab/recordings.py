"""Recordings: upload (idempotent by client UUID), speech-check results, the student's own
recordings (play, compare, export, delete to archive), and staff restore / permanent delete.

Nothing is ever overwritten: each attempt is a new file and a new row (SRS §15 criterion 7).
"""
from __future__ import annotations

import datetime as dt
import io
import json
import shutil
import zipfile

import psutil
from fastapi import APIRouter, Depends, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel

from . import db, engine, files, security
from .security import Who

router = APIRouter()
PARTS = ("practice", "roleplay", "revise", "video", "mic_test")
MAX_BYTES = 200 * 1024 * 1024


def disk_status() -> dict:
    u = psutil.disk_usage(str(files.root()))
    pct = u.used * 100 / u.total
    low, crit = db.setting_int("disk_low_pct"), db.setting_int("disk_critical_pct")
    level = "critical" if pct >= crit else "low" if pct >= low else "normal"
    return {"level": level, "used_pct": round(pct, 1), "free_gb": round(u.free / 1e9, 1),
            "total_gb": round(u.total / 1e9, 1)}


class RecordingMeta(BaseModel):
    client_uuid: str
    version_id: int | None = None
    sentence_id: int | None = None
    part: str
    kind: str = "audio"
    outcome: str = "success"
    fail_reason: str | None = None
    duration_ms: int = 0
    started_at: str | None = None
    ended_at: str | None = None
    reply_to_feedback: int | None = None


def _attempt_no(student_id: int, m: RecordingMeta, conn) -> int:
    """Saved recordings are numbered 1, 2, 3 … per sentence (or per video lesson).
    Cancelled and failed tries are kept for the counts but get number 0."""
    if m.outcome != "success":
        return 0
    if m.sentence_id:
        n = db.scalar("SELECT MAX(attempt_no) FROM recording WHERE student_id=:s AND sentence_id=:x", conn,
                      s=student_id, x=m.sentence_id)
    else:
        n = db.scalar("SELECT MAX(attempt_no) FROM recording WHERE student_id=:s AND IFNULL(version_id,0)=:v AND part=:p",
                      conn, s=student_id, v=m.version_id or 0, p=m.part)
    return (n or 0) + 1


def _check_meta(w: Who, m: RecordingMeta) -> dict | None:
    if m.part not in PARTS or m.kind not in ("audio", "video") or m.outcome not in ("success", "cancelled", "failed"):
        raise HTTPException(400, "Bad recording details.")
    if len(m.client_uuid) < 8 or len(m.client_uuid) > 64:
        raise HTTPException(400, "Bad recording id.")
    ver = None
    if m.part != "mic_test":
        if not m.version_id:
            raise HTTPException(400, "Which lesson is this recording for?")
        ver = db.row("""SELECT v.*, l.status, l.current_version FROM lesson_version v JOIN lesson l ON l.id = v.lesson_id
                        WHERE v.id = :v""", v=m.version_id)
        reply_ok = m.reply_to_feedback and db.scalar(
            """SELECT 1 FROM feedback f JOIN recording r ON r.id = f.recording_id
               WHERE f.id = :f AND r.student_id = :s AND r.version_id = :v""",
            f=m.reply_to_feedback, s=w.id, v=m.version_id)
        if not ver or not (reply_ok or (ver["current_version"] == m.version_id and ver["status"] == "published")):
            raise HTTPException(400, "This lesson version is no longer open. Please reopen the lesson.")
        if m.sentence_id and not db.scalar("SELECT 1 FROM sentence WHERE id=:s AND version_id=:v",
                                           s=m.sentence_id, v=m.version_id):
            raise HTTPException(400, "That sentence is not in this lesson.")
    if m.reply_to_feedback and not db.scalar(
            """SELECT 1 FROM feedback f JOIN recording r ON r.id = f.recording_id
               WHERE f.id = :f AND r.student_id = :s""", f=m.reply_to_feedback, s=w.id):
        raise HTTPException(400, "Unknown feedback.")
    return ver


@router.post("/api/recordings")
async def upload(meta: str = Form(...), file: UploadFile | None = None, w: Who = Depends(security.student)):
    m = RecordingMeta(**json.loads(meta))
    existing = db.row("SELECT id, student_id FROM recording WHERE client_uuid = :u", u=m.client_uuid)
    if existing:                                   # a retry of an upload that already arrived
        if existing["student_id"] != w.id:
            raise HTTPException(409, "Duplicate id.")
        return result(existing["id"], w)
    ver = _check_meta(w, m)
    if m.outcome == "success":
        if file is None:
            raise HTTPException(400, "The recording file is missing.")
        if disk_status()["level"] == "critical":
            raise HTTPException(507, "The lab server's disk is full, so new recordings cannot be saved. Please tell your teacher.")
    data = await file.read() if file is not None and m.outcome == "success" else b""
    if len(data) > MAX_BYTES:
        raise HTTPException(413, "The recording is too large.")
    if m.outcome == "success" and len(data) < 200:
        m.outcome, m.fail_reason = "failed", "empty_file"
    cap = db.setting_int("max_recording_s") * 1000
    if m.kind == "audio":
        m.duration_ms = max(0, min(m.duration_ms, cap + 2000))
    stu = db.row("SELECT student_id FROM student WHERE id = :i", i=w.id)
    sent = db.row("SELECT ord FROM sentence WHERE id = :i", i=m.sentence_id) if m.sentence_id else None
    nowt = db.now()
    with db.tx() as c:
        attempt = _attempt_no(w.id, m, c)
        path = None
        if m.outcome == "success":
            stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
            ext = "webm"
            p = files.recording_path(stu["student_id"], ver["lesson_id"] if ver else None,
                                     ver["version_no"] if ver else None, stamp, sent["ord"] if sent else None,
                                     attempt, m.part, ext)
            p.write_bytes(data)
            path = files.rel(p)
        rid = db.run("""INSERT INTO recording(client_uuid, student_id, version_id, sentence_id, part, attempt_no, kind,
                        outcome, fail_reason, path, duration_ms, bytes, reply_to_feedback, started_at, ended_at)
                        VALUES (:u,:s,:v,:se,:p,:a,:k,:o,:f,:path,:d,:b,:rf,:st,:en)""", c,
                     u=m.client_uuid, s=w.id, v=m.version_id, se=m.sentence_id, p=m.part, a=attempt, k=m.kind,
                     o=m.outcome, f=m.fail_reason, path=path, d=m.duration_ms, b=len(data),
                     rf=m.reply_to_feedback, st=m.started_at or nowt, en=m.ended_at or nowt)
    if path and m.kind == "audio" and (m.sentence_id or m.part == "mic_test"):
        engine.queue_check(rid)
    return result(rid, w)


def _owned(rid: int, w: Who) -> dict:
    r = db.row("SELECT * FROM recording WHERE id = :i", i=rid)
    if not r or (w.kind == "student" and r["student_id"] != w.id):
        raise HTTPException(404, "Recording not found.")
    return r


def highlights(rid: int) -> dict:
    rec = db.row("SELECT * FROM recognition WHERE recording_id = :i", i=rid)
    if not rec:
        return {"status": "none"}
    out = {"status": rec["status"], "no_speech": bool(rec["no_speech"]), "transcript": rec["transcript"]}
    if rec["status"] == "queued":
        out["ahead"] = engine.position(rid)
    if rec["status"] == "done":
        out["words"] = db.rows("SELECT expected AS word, status, heard FROM recognition_word WHERE recording_id = :i ORDER BY idx", i=rid)
    return out


@router.get("/api/recordings/{rid}")
def result(rid: int, w: Who = Depends(security.anyone)):
    r = _owned(rid, w)
    return {"id": r["id"], "attempt_no": r["attempt_no"], "outcome": r["outcome"], "part": r["part"],
            "sentence_id": r["sentence_id"], "version_id": r["version_id"], "duration_ms": r["duration_ms"],
            "started_at": r["started_at"], "kind": r["kind"], "archived": bool(r["archived_at"]),
            "deleted": bool(r["deleted_at"]), "audio": None if not r["path"] or r["deleted_at"] else f"/api/media/recording/{r['id']}",
            "check": highlights(rid) if r["kind"] == "audio" else None}


@router.get("/api/media/recording/{rid}")
def media_recording(rid: int, w: Who = Depends(security.anyone)):
    r = _owned(rid, w)
    if not r["path"] or r["deleted_at"]:
        raise HTTPException(404, "This recording was deleted.")
    p = files.abs_path(r["path"])
    if not p.exists():
        raise HTTPException(404, "The file is missing.")
    return FileResponse(p, media_type="video/webm" if r["kind"] == "video" else "audio/webm")


@router.get("/api/my/recordings")
def my_recordings(sentence_id: int | None = None, lesson_id: int | None = None, include_archived: bool = False,
                  w: Who = Depends(security.student)):
    return list_recordings(w.id, sentence_id, lesson_id, include_archived)


def list_recordings(student_id: int, sentence_id: int | None = None, lesson_id: int | None = None,
                    include_archived: bool = False, outcome: str | None = "success") -> list[dict]:
    sql = """SELECT r.id, r.attempt_no, r.part, r.kind, r.outcome, r.duration_ms, r.started_at, r.archived_at,
               r.deleted_at, r.sentence_id, r.version_id, s.ord AS sentence_ord, s.text AS sentence_text,
               v.lesson_id, v.version_no, v.title AS lesson_title,
               (SELECT COUNT(*) FROM feedback f WHERE f.recording_id = r.id) AS feedback_count
             FROM recording r LEFT JOIN sentence s ON s.id = r.sentence_id
             LEFT JOIN lesson_version v ON v.id = r.version_id
             WHERE r.student_id = :st AND r.part != 'mic_test' AND r.deleted_at IS NULL"""
    if outcome:
        sql += " AND r.outcome = :o"
    if sentence_id:
        sql += " AND r.sentence_id = :se"
    if lesson_id:
        sql += " AND v.lesson_id = :l"
    if not include_archived:
        sql += " AND r.archived_at IS NULL"
    rs = db.rows(sql + " ORDER BY r.started_at DESC LIMIT 2000", st=student_id, o=outcome, se=sentence_id, l=lesson_id)
    for r in rs:
        r["audio"] = f"/api/media/recording/{r['id']}" if r["outcome"] == "success" else None
    return rs


@router.post("/api/my/recordings/{rid}/archive")
def archive_mine(rid: int, w: Who = Depends(security.student)):
    """The student's 'Delete': the file moves to Archive and can be restored by a teacher."""
    r = _owned(rid, w)
    _archive(r)
    return {"ok": True}


def _archive(r: dict) -> None:
    if r["archived_at"] or not r["path"]:
        return
    src = files.abs_path(r["path"])
    code = db.scalar("SELECT student_id FROM student WHERE id = :i", i=r["student_id"])
    dst = files.student_dir(code) / "Archive" / src.name
    if src.exists():
        shutil.move(str(src), str(dst))
    db.run("UPDATE recording SET archived_at = :n, path = :p WHERE id = :i", n=db.now(), p=files.rel(dst), i=r["id"])


class ExportIn(BaseModel):
    ids: list[int]


@router.post("/api/my/recordings/export")
def export_mine(p: ExportIn, w: Who = Depends(security.student)):
    rows = [_owned(i, w) for i in p.ids[:500]]
    code = db.scalar("SELECT student_id FROM student WHERE id = :i", i=w.id)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_STORED) as z:
        for r in rows:
            if r["path"] and not r["deleted_at"]:
                f = files.abs_path(r["path"])
                if f.exists():
                    z.write(f, f.name)
    db.run("INSERT OR IGNORE INTO event(event_uuid, student_id, type, payload, ts) VALUES (:u,:s,'recording_exported',:p,:n)",
           u=f"export-{w.id}-{db.now()}", s=w.id, p=json.dumps({"count": len(rows)}), n=db.now())
    buf.seek(0)
    return StreamingResponse(buf, media_type="application/zip",
                             headers={"Content-Disposition": f'attachment; filename="{code}_recordings.zip"'})


# ---------------- staff: restore and permanent delete ----------------

@router.post("/api/staff/recordings/{rid}/restore")
def restore(rid: int, w: Who = Depends(security.staff)):
    r = _owned(rid, w)
    if not r["archived_at"] or r["deleted_at"]:
        raise HTTPException(400, "This recording is not in the archive.")
    src = files.abs_path(r["path"])
    code = db.scalar("SELECT student_id FROM student WHERE id = :i", i=r["student_id"])
    v = db.row("SELECT lesson_id, version_no FROM lesson_version WHERE id = :v", v=r["version_id"]) if r["version_id"] else None
    d = (files.student_dir(code) / "Recordings" / f"Lesson_{v['lesson_id']:06d}" / f"Version_{v['version_no']}") if v \
        else files.student_dir(code) / "Recordings" / "MicTest"
    d.mkdir(parents=True, exist_ok=True)
    if src.exists():
        shutil.move(str(src), str(d / src.name))
    db.run("UPDATE recording SET archived_at = NULL, path = :p WHERE id = :i", p=files.rel(d / src.name), i=rid)
    security.log_action(w.id, "recording_restore", str(rid))
    return {"ok": True}


@router.delete("/api/admin/recordings/{rid}")
def delete_forever(rid: int, w: Who = Depends(security.admin)):
    """Admin only. The file is removed; the row stays so the totals stay correct."""
    r = _owned(rid, w)
    if r["path"]:
        files.abs_path(r["path"]).unlink(missing_ok=True)
    db.run("UPDATE recording SET deleted_at = :n, path = NULL WHERE id = :i", n=db.now(), i=rid)
    security.log_action(w.id, "recording_delete", str(rid))
    return {"ok": True}


@router.get("/api/admin/archived")
def archived(w: Who = Depends(security.staff)):
    return db.rows("""SELECT r.id, r.archived_at, r.started_at, r.duration_ms, r.part, r.kind, st.full_name, st.student_id AS code,
                        v.title AS lesson_title, s.ord AS sentence_ord
                      FROM recording r JOIN student st ON st.id = r.student_id
                      LEFT JOIN lesson_version v ON v.id = r.version_id LEFT JOIN sentence s ON s.id = r.sentence_id
                      WHERE r.archived_at IS NOT NULL AND r.deleted_at IS NULL ORDER BY r.archived_at DESC LIMIT 1000""")
