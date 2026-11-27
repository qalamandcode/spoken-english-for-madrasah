"""Activity tracking (§5.4). Every row carries a browser-made UUID, so a repeated upload
of the same event changes nothing. Login/logout times and PC identity are not recorded."""
from __future__ import annotations

import json

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from . import db, security
from .security import Who

router = APIRouter()
BEAT_MAX_MS = 20_000          # the browser beats every 15 s; never count more than 20 s per beat


class SessionOpen(BaseModel):
    event_uuid: str
    version_id: int


@router.post("/api/activity/session")
def open_session(p: SessionOpen, w: Who = Depends(security.student)):
    if not db.scalar("SELECT 1 FROM lesson_version WHERE id = :v", v=p.version_id):
        raise HTTPException(400, "Unknown lesson.")
    n = db.now()
    db.run("""INSERT OR IGNORE INTO lesson_session(event_uuid, student_id, version_id, opened_at, last_beat_at)
              VALUES (:u,:s,:v,:n,:n)""", u=p.event_uuid[:64], s=w.id, v=p.version_id, n=n)
    return {"ok": True}


class Beat(BaseModel):
    event_uuid: str
    active_ms: int = 0
    idle_ms: int = 0
    seq: int = 0


@router.post("/api/activity/beat")
def beat(p: Beat, w: Who = Depends(security.student_quiet)):
    a = max(0, min(p.active_ms, BEAT_MAX_MS))
    if a > 0:                       # real use in the last beat keeps the login alive
        security.touch(w)
    i = max(0, min(p.idle_ms, BEAT_MAX_MS - a))
    db.run("""UPDATE lesson_session SET active_ms = active_ms + :a, idle_ms = idle_ms + :i, last_beat_at = :n
              WHERE event_uuid = :u AND student_id = :s""", a=a, i=i, n=db.now(), u=p.event_uuid, s=w.id)
    return {"ok": True}


class Playback(BaseModel):
    event_uuid: str
    version_id: int | None = None
    sentence_id: int | None = None
    part: str
    media_kind: str = "lesson"
    recording_id: int | None = None
    started_at: str | None = None
    played_ms: int = 0
    completed: bool = False


@router.post("/api/activity/playback")
def playback(p: Playback, w: Who = Depends(security.student)):
    if p.media_kind not in ("lesson", "own_recording", "own_video"):
        raise HTTPException(400, "Bad media kind.")
    if p.recording_id and not db.scalar("SELECT 1 FROM recording WHERE id=:r AND student_id=:s", r=p.recording_id, s=w.id):
        raise HTTPException(400, "Unknown recording.")
    played = max(0, min(p.played_ms, 30 * 60 * 1000))
    db.run("""INSERT INTO playback(event_uuid, student_id, version_id, sentence_id, part, media_kind, recording_id,
              started_at, played_ms, completed) VALUES (:u,:s,:v,:se,:p,:k,:r,:st,:pl,:c)
              ON CONFLICT(event_uuid) DO UPDATE SET played_ms = MAX(played_ms, :pl), completed = MAX(completed, :c)
              WHERE student_id = :s""",
           u=p.event_uuid[:64], s=w.id, v=p.version_id, se=p.sentence_id, p=p.part[:20], k=p.media_kind,
           r=p.recording_id, st=p.started_at or db.now(), pl=played, c=int(p.completed))
    return {"ok": True}


class Event(BaseModel):
    event_uuid: str
    type: str
    version_id: int | None = None
    payload: dict = Field(default_factory=dict)
    ts: str | None = None


class Events(BaseModel):
    events: list[Event]


ALLOWED = {"part_start", "part_complete", "video_step_done", "feedback_read", "recording_exported",
           "voice_changed", "mic_check", "help_opened"}


@router.post("/api/activity/events")
def events(p: Events, w: Who = Depends(security.student)):
    with db.tx() as c:
        for e in p.events[:200]:
            if e.type not in ALLOWED:
                continue
            db.run("""INSERT OR IGNORE INTO event(event_uuid, student_id, type, version_id, payload, ts)
                      VALUES (:u,:s,:t,:v,:p,:ts)""", c, u=e.event_uuid[:64], s=w.id, t=e.type, v=e.version_id,
                   p=json.dumps(e.payload)[:2000], ts=e.ts or db.now())
    return {"ok": True}
