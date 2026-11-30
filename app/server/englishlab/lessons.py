"""Categories, lessons, versions, the lesson editor API, and the student lesson view.

A lesson is the permanent identity (Lesson ID). Editing works on a hidden working copy
(`lesson.draft_version`); Publish makes it the current version. Editing a published lesson
therefore makes a new version, and old recordings stay linked to the version they were
made on (§5.2). Teachers never see a list of drafts (SRS §5.4).
"""
from __future__ import annotations

import json
import re
import shutil

from fastapi import APIRouter, Depends, HTTPException, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from . import db, engine, files, richtext, security
from .security import Who

router = APIRouter()

TYPES = ("practice", "conversation", "video_review")
DIFFS = ("Beginner", "Intermediate", "Advanced")
SOURCES = ("tts", "mp3", "none")
ACCENTS = ("British", "American", "Indian", "Other")


# ---------------- categories ----------------

class CategoryIn(BaseModel):
    name: str
    ord: int | None = None


@router.get("/api/staff/categories")
def staff_categories(w: Who = Depends(security.staff)):
    return db.rows("""SELECT c.*, (SELECT COUNT(*) FROM lesson l WHERE l.category_id = c.id
                      AND l.status != 'archived') AS lessons FROM category c ORDER BY ord, name""")


def get_or_create_category(name: str, conn=None) -> int:
    name = re.sub(r"\s+", " ", name.strip())
    if not name:
        raise ValueError("Category is required.")
    cid = db.scalar("SELECT id FROM category WHERE name = :n COLLATE NOCASE", conn, n=name)
    if cid:
        return cid
    o = (db.scalar("SELECT MAX(ord) FROM category", conn) or 0) + 1
    return db.run("INSERT INTO category(name, ord) VALUES (:n, :o)", conn, n=name, o=o)


@router.post("/api/staff/categories")
def add_category(p: CategoryIn, w: Who = Depends(security.staff)):
    try:
        return {"id": get_or_create_category(p.name)}
    except ValueError as e:
        raise HTTPException(400, str(e))


@router.put("/api/staff/categories/{cid}")
def edit_category(cid: int, p: CategoryIn, w: Who = Depends(security.staff)):
    name = p.name.strip()
    if not name:
        raise HTTPException(400, "Name is required.")
    other = db.scalar("SELECT id FROM category WHERE name = :n COLLATE NOCASE AND id != :i", n=name, i=cid)
    if other:
        raise HTTPException(400, "Another category has that name.")
    db.run("UPDATE category SET name = :n, ord = COALESCE(:o, ord) WHERE id = :i", n=name, o=p.ord, i=cid)
    return {"ok": True}


# ---------------- editor payload ----------------

class SentenceIn(BaseModel):
    text: str
    speaker: str | None = None
    hint: str | None = None
    start_ms: int | None = None
    end_ms: int | None = None


class VocabIn(BaseModel):
    word: str
    arabic: str | None = None
    urdu: str | None = None
    example: str | None = None


class LessonIn(BaseModel):
    title: str
    category: str
    type: str = "practice"
    difficulty: str = "Beginner"
    audio_source: str = "tts"
    also_tts: bool = False          # MP3 lessons: also make George's voices for students to choose
    accent: str | None = None
    description: str | None = None
    guidance_md: str | None = None
    video_prompt: str | None = None
    sentences: list[SentenceIn] = Field(default_factory=list)
    vocabulary: list[VocabIn] = Field(default_factory=list)


def validate(p: LessonIn) -> None:
    if not p.title.strip():
        raise ValueError("Title is required.")
    if p.type not in TYPES:
        raise ValueError("Unknown lesson type.")
    if p.difficulty not in DIFFS:
        raise ValueError("Unknown difficulty.")
    if p.audio_source not in SOURCES:
        raise ValueError("Unknown audio source.")
    if p.accent and p.accent not in ACCENTS:
        raise ValueError("Unknown accent.")
    if p.type == "video_review":
        p.audio_source = "none"
        p.sentences = []
    for i, s in enumerate(p.sentences, 1):
        if not s.text.strip():
            raise ValueError(f"Sentence {i} is empty.")
        if p.type == "conversation" and s.speaker not in ("A", "B"):
            raise ValueError(f"Sentence {i} needs speaker A or B.")
        if s.start_ms is not None and s.end_ms is not None and s.end_ms <= s.start_ms:
            raise ValueError(f"Sentence {i}: the end time must be after the start time.")
    for i, v in enumerate(p.vocabulary, 1):
        if not v.word.strip():
            raise ValueError(f"Vocabulary row {i} has no word.")


def _write_version_content(vid: int, p: LessonIn, conn) -> None:
    """Replace sentences and vocabulary of a working version, keeping made audio for
    sentences whose text did not change."""
    old_audio = {}
    for r in db.rows("""SELECT s.text, s.speaker, a.* FROM sentence s JOIN sentence_audio a ON a.sentence_id = s.id
                        WHERE s.version_id = :v""", conn, v=vid):
        old_audio.setdefault((r["text"], r["speaker"]), []).append(r)
    old_times = {(r["text"], r["start_ms"], r["end_ms"]): r["word_times"] for r in db.rows(
        "SELECT text, start_ms, end_ms, word_times FROM sentence WHERE version_id = :v", conn, v=vid)}
    old_vocab = {r["word"]: r["audio_path"] for r in db.rows(
        "SELECT word, audio_path FROM vocabulary WHERE version_id = :v", conn, v=vid)}
    db.run("DELETE FROM sentence_audio WHERE sentence_id IN (SELECT id FROM sentence WHERE version_id = :v)", conn, v=vid)
    # sentences referenced by nothing yet (working copy is never shown to students)
    db.run("DELETE FROM sentence WHERE version_id = :v", conn, v=vid)
    db.run("DELETE FROM vocabulary WHERE version_id = :v", conn, v=vid)
    for i, s in enumerate(p.sentences, 1):
        text = re.sub(r"\s+", " ", s.text.strip())
        speaker = s.speaker if p.type == "conversation" else None
        hint = (s.hint or "").strip() or (text.split()[0] if text.split() else None)
        sid = db.run("""INSERT INTO sentence(version_id, ord, text, speaker, hint, start_ms, end_ms, word_times)
                        VALUES (:v,:o,:t,:sp,:h,:a,:b,:wt)""", conn, v=vid, o=i, t=text, sp=speaker, h=hint,
                     a=s.start_ms, b=s.end_ms, wt=old_times.get((text, s.start_ms, s.end_ms)))
        for a in old_audio.get((text, speaker), []):
            db.run("""INSERT OR IGNORE INTO sentence_audio(sentence_id, voice, audio_path, audio_ms, word_times, text_hash)
                      VALUES (:s,:vo,:p,:m,:w,:h)""", conn, s=sid, vo=a["voice"], p=a["audio_path"],
                   m=a["audio_ms"], w=a["word_times"], h=a["text_hash"])
    for i, v in enumerate(p.vocabulary, 1):
        db.run("""INSERT INTO vocabulary(version_id, ord, word, arabic, urdu, example, audio_path)
                  VALUES (:v,:o,:w,:a,:u,:e,:p)""", conn, v=vid, o=i, w=v.word.strip(),
               a=(v.arabic or "").strip() or None, u=(v.urdu or "").strip() or None,
               e=(v.example or "").strip() or None, p=old_vocab.get(v.word.strip()))


def _version_fields(p: LessonIn) -> dict:
    return {"title": p.title.strip(), "description": (p.description or "").strip() or None, "type": p.type,
            "difficulty": p.difficulty, "audio_source": p.audio_source,
            "accent": p.accent if p.audio_source == "mp3" else ("British" if p.audio_source == "tts" else None),
            "guidance_md": p.guidance_md or None, "video_prompt": (p.video_prompt or "").strip() or None,
            "also_tts": int(bool(p.also_tts) and p.audio_source == "mp3")}


def create_lesson(p: LessonIn, staff_id: int, conn, duplicated_from: int | None = None) -> int:
    validate(p)
    cid = get_or_create_category(p.category, conn)
    o = (db.scalar("SELECT MAX(ord) FROM lesson WHERE category_id = :c", conn, c=cid) or 0) + 1
    lid = db.run("""INSERT INTO lesson(category_id, ord, status, duplicated_from, created_at)
                    VALUES (:c,:o,'unpublished',:d,:n)""", conn, c=cid, o=o, d=duplicated_from, n=db.now())
    vid = db.run("""INSERT INTO lesson_version(lesson_id, version_no, title, description, type, difficulty,
                    audio_source, accent, guidance_md, video_prompt, also_tts)
                    VALUES (:l, 1, :title, :description, :type, :difficulty, :audio_source, :accent,
                    :guidance_md, :video_prompt, :also_tts)""", conn, l=lid, **_version_fields(p))
    db.run("UPDATE lesson SET draft_version = :v WHERE id = :l", conn, v=vid, l=lid)
    _write_version_content(vid, p, conn)
    return lid


def working_version(lesson_id: int, conn) -> int:
    """The hidden working copy; made from the current version on the first edit."""
    l = db.row("SELECT * FROM lesson WHERE id = :i", conn, i=lesson_id)
    if not l:
        raise HTTPException(404, "Lesson not found.")
    if l["draft_version"]:
        return l["draft_version"]
    cur = db.row("SELECT * FROM lesson_version WHERE id = :v", conn, v=l["current_version"])
    n = db.scalar("SELECT MAX(version_no) FROM lesson_version WHERE lesson_id = :l", conn, l=lesson_id) + 1
    vid = db.run("""INSERT INTO lesson_version(lesson_id, version_no, title, description, type, difficulty,
                    audio_source, accent, mp3_path, mp3_ms, guidance_md, video_prompt, also_tts)
                    SELECT lesson_id, :n, title, description, type, difficulty, audio_source, accent,
                    mp3_path, mp3_ms, guidance_md, video_prompt, also_tts FROM lesson_version WHERE id = :v""",
                 conn, n=n, v=cur["id"])
    for s in db.rows("SELECT * FROM sentence WHERE version_id = :v ORDER BY ord", conn, v=cur["id"]):
        nid = db.run("""INSERT INTO sentence(version_id, ord, text, speaker, hint, start_ms, end_ms, word_times)
                        VALUES (:v,:ord,:text,:speaker,:hint,:start_ms,:end_ms,:word_times)""", conn,
                     **{**s, "v": vid})
        db.run("""INSERT INTO sentence_audio(sentence_id, voice, audio_path, audio_ms, word_times, text_hash)
                  SELECT :n, voice, audio_path, audio_ms, word_times, text_hash FROM sentence_audio
                  WHERE sentence_id = :o""", conn, n=nid, o=s["id"])
    db.run("""INSERT INTO vocabulary(version_id, ord, word, arabic, urdu, example, audio_path)
              SELECT :n, ord, word, arabic, urdu, example, audio_path FROM vocabulary WHERE version_id = :v""",
           conn, n=vid, v=cur["id"])
    db.run("UPDATE lesson SET draft_version = :v WHERE id = :l", conn, v=vid, l=lesson_id)
    return vid


def editor_payload(lesson_id: int) -> dict:
    l = db.row("""SELECT l.*, c.name AS category FROM lesson l JOIN category c ON c.id = l.category_id
                  WHERE l.id = :i""", i=lesson_id)
    if not l:
        raise HTTPException(404, "Lesson not found.")
    vid = l["draft_version"] or l["current_version"]
    v = db.row("SELECT * FROM lesson_version WHERE id = :v", v=vid)
    sents = db.rows("SELECT id, ord, text, speaker, hint, start_ms, end_ms FROM sentence WHERE version_id = :v ORDER BY ord", v=vid)
    vocab = db.rows("SELECT word, arabic, urdu, example FROM vocabulary WHERE version_id = :v ORDER BY ord", v=vid)
    return {"lesson_id": lesson_id, "status": l["status"], "version_no": v["version_no"],
            "has_unpublished_changes": bool(l["draft_version"]) and l["status"] != "unpublished",
            "category": l["category"], "title": v["title"], "description": v["description"], "type": v["type"],
            "difficulty": v["difficulty"], "audio_source": v["audio_source"], "accent": v["accent"],
            "also_tts": bool(v["also_tts"]), "guidance_md": v["guidance_md"], "video_prompt": v["video_prompt"],
            "mp3": bool(v["mp3_path"]), "mp3_ms": v["mp3_ms"], "version_id": vid,
            "sentences": sents, "vocabulary": vocab, "audio": audio_status(vid)}


def audio_status(vid: int) -> dict:
    v = db.row("SELECT audio_source FROM lesson_version WHERE id = :v", v=vid)
    n = db.scalar("SELECT COUNT(*) FROM sentence WHERE version_id = :v", v=vid)
    k = db.scalar("""SELECT COUNT(*) FROM sentence s JOIN sentence_audio a ON a.sentence_id = s.id
                     WHERE s.version_id = :v AND a.voice='kokoro' AND a.audio_path IS NOT NULL""", v=vid)
    si = db.scalar("""SELECT COUNT(*) FROM sentence s JOIN sentence_audio a ON a.sentence_id = s.id
                      WHERE s.version_id = :v AND a.voice='silma' AND a.audio_path IS NOT NULL""", v=vid)
    t = db.scalar("SELECT COUNT(*) FROM sentence WHERE version_id = :v AND word_times IS NOT NULL", v=vid)
    timed = db.scalar("SELECT COUNT(*) FROM sentence WHERE version_id = :v AND start_ms IS NOT NULL AND end_ms IS NOT NULL", v=vid)
    errs = db.rows("""SELECT j.kind, j.error FROM job j WHERE j.status = 'error' AND j.kind IN ('tts_kokoro','mp3_timings')
                      AND j.target_id IN (SELECT id FROM sentence WHERE version_id = :v)""", v=vid)
    busy = db.scalar("""SELECT COUNT(*) FROM job WHERE status IN ('queued','running') AND kind != 'tts_silma'
                        AND target_id IN (SELECT id FROM sentence WHERE version_id = :v)""", v=vid)
    return {"source": v["audio_source"], "sentences": n, "english_ready": k, "arabic_ready": si,
            "mp3_marked": timed, "mp3_timed": t, "busy": busy, "errors": errs[:5]}


@router.get("/api/staff/lessons")
def list_lessons(include_archived: bool = False, w: Who = Depends(security.staff)):
    sql = """SELECT l.id, l.status, l.ord, l.category_id, c.name AS category, c.ord AS cat_ord,
               v.title, v.type, v.difficulty, v.audio_source, v.version_no,
               (l.draft_version IS NOT NULL AND l.status != 'unpublished') AS has_unpublished_changes
             FROM lesson l JOIN category c ON c.id = l.category_id
             JOIN lesson_version v ON v.id = COALESCE(l.draft_version, l.current_version)"""
    if not include_archived:
        sql += " WHERE l.status != 'archived'"
    return db.rows(sql + " ORDER BY c.ord, c.name, l.ord, l.id")


@router.post("/api/staff/lessons")
def new_lesson(p: LessonIn, w: Who = Depends(security.staff)):
    try:
        with db.tx() as c:
            lid = create_lesson(p, w.id, c)
    except ValueError as e:
        raise HTTPException(400, str(e))
    security.log_action(w.id, "lesson_create", str(lid))
    return editor_payload(lid)


@router.get("/api/staff/lessons/{lid}")
def get_lesson(lid: int, w: Who = Depends(security.staff)):
    return editor_payload(lid)


@router.put("/api/staff/lessons/{lid}")
def save_lesson(lid: int, p: LessonIn, w: Who = Depends(security.staff)):
    try:
        validate(p)
        with db.tx() as c:
            vid = working_version(lid, c)
            cid = get_or_create_category(p.category, c)
            db.run("UPDATE lesson SET category_id = :c WHERE id = :l", c, c=cid, l=lid)
            db.run("""UPDATE lesson_version SET title=:title, description=:description, type=:type,
                      difficulty=:difficulty, audio_source=:audio_source, accent=:accent,
                      guidance_md=:guidance_md, video_prompt=:video_prompt, also_tts=:also_tts WHERE id=:v""", c,
                   v=vid, **_version_fields(p))
            _write_version_content(vid, p, c)
    except ValueError as e:
        raise HTTPException(400, str(e))
    db.run("DELETE FROM lesson_autosave WHERE staff_id = :s AND lesson_key = :k", s=w.id, k=str(lid))
    return editor_payload(lid)


@router.post("/api/staff/lessons/{lid}/make-audio")
def make_audio(lid: int, w: Who = Depends(security.staff)):
    """Queue the English voice (Kokoro) clips, MP3 timings and vocabulary clips."""
    with db.tx() as c:
        vid = working_version(lid, c)
        queue_audio(vid, c)
    return audio_status(vid)


def queue_audio(vid: int, conn) -> None:
    v = db.row("SELECT * FROM lesson_version WHERE id = :v", conn, v=vid)
    for s in db.rows("SELECT * FROM sentence WHERE version_id = :v", conn, v=vid):
        if v["audio_source"] == "tts" or v["also_tts"]:
            engine.add_job("tts_kokoro", s["id"], conn)
        if v["audio_source"] == "mp3" and s["start_ms"] is not None and s["end_ms"] is not None and not s["word_times"]:
            engine.add_job("mp3_timings", s["id"], conn)
    for vo in db.rows("SELECT id FROM vocabulary WHERE version_id = :v AND audio_path IS NULL", conn, v=vid):
        engine.add_job("vocab_audio", vo["id"], conn)


@router.get("/api/staff/lessons/{lid}/audio")
def lesson_audio_status(lid: int, w: Who = Depends(security.staff)):
    l = db.row("SELECT draft_version, current_version FROM lesson WHERE id = :i", i=lid)
    if not l:
        raise HTTPException(404, "Lesson not found.")
    return audio_status(l["draft_version"] or l["current_version"])


@router.post("/api/staff/lessons/{lid}/mp3")
async def upload_mp3(lid: int, file: UploadFile, w: Who = Depends(security.staff)):
    data = await file.read()
    if len(data) > 200 * 1024 * 1024:
        raise HTTPException(400, "The MP3 is larger than 200 MB.")
    with db.tx() as c:
        vid = working_version(lid, c)
        v = db.row("SELECT * FROM lesson_version WHERE id = :v", c, v=vid)
    out = files.content_dir(lid, v["version_no"]) / "lesson.mp3"
    out.write_bytes(data)
    try:
        from .speech import asr
        ms = asr.duration_ms(str(out))
    except Exception:
        out.unlink(missing_ok=True)
        raise HTTPException(400, "That file could not be read as audio. Please upload an MP3.")
    db.run("UPDATE lesson_version SET mp3_path = :p, mp3_ms = :m WHERE id = :v", p=files.rel(out), m=ms, v=vid)
    db.run("UPDATE sentence SET word_times = NULL WHERE version_id = :v", v=vid)
    return {"mp3_ms": ms}


@router.post("/api/staff/lessons/{lid}/suggest-times")
def suggest_times(lid: int, w: Who = Depends(security.staff)):
    """Fill sentence start/end times from speech recognition on the whole MP3. The teacher checks them."""
    from .speech import aligner
    with db.tx() as c:
        vid = working_version(lid, c)
    v = db.row("SELECT * FROM lesson_version WHERE id = :v", v=vid)
    if not v["mp3_path"]:
        raise HTTPException(400, "Upload the MP3 first.")
    sents = db.rows("SELECT id, text FROM sentence WHERE version_id = :v ORDER BY ord", v=vid)
    res = engine.transcribe(str(files.abs_path(v["mp3_path"])), None, None, None, True)
    al = engine.aliases()
    heard = aligner.heard_tokens(res["words"], al)
    exp_all, owner = [], []
    for i, s in enumerate(sents):
        _w, toks = aligner.expected_tokens(s["text"], al)
        exp_all += toks
        owner += [i] * len(toks)
    found: dict[int, list[float]] = {}
    for op in aligner._align(exp_all, heard):
        if op[0] == "pair" and op[3] != "diff":
            i, j = op[1], op[2]
            found.setdefault(owner[i], []).extend([heard[j].start, heard[j].end])
    out = []
    for i, s in enumerate(sents):
        if i in found:
            a, b = int(min(found[i]) * 1000) - 150, int(max(found[i]) * 1000) + 250
            out.append({"id": s["id"], "start_ms": max(0, a), "end_ms": min(b, v["mp3_ms"] or b)})
        else:
            out.append({"id": s["id"], "start_ms": None, "end_ms": None})
    return {"suggestions": out, "found": len(found), "total": len(sents)}


@router.post("/api/staff/lessons/{lid}/publish")
def publish(lid: int, w: Who = Depends(security.staff)):
    l = db.row("SELECT * FROM lesson WHERE id = :i", i=lid)
    if not l:
        raise HTTPException(404, "Lesson not found.")
    if not l["draft_version"]:
        raise HTTPException(400, "There are no changes to publish.")
    vid = l["draft_version"]
    v = db.row("SELECT * FROM lesson_version WHERE id = :v", v=vid)
    st = audio_status(vid)
    if v["type"] != "video_review" and st["sentences"] == 0:
        raise HTTPException(400, "Add at least one sentence before publishing.")
    if v["type"] == "video_review" and not v["video_prompt"]:
        raise HTTPException(400, "Write the speaking prompt for the video before publishing.")
    if v["audio_source"] == "tts" and st["english_ready"] < st["sentences"]:
        raise HTTPException(400, f"The voice is ready for {st['english_ready']} of {st['sentences']} sentences. "
                                 "Press 'Make audio' and wait until it is finished.")
    if v["audio_source"] == "mp3":
        if not v["mp3_path"]:
            raise HTTPException(400, "Upload the lesson MP3 first.")
        if st["mp3_marked"] < st["sentences"]:
            raise HTTPException(400, "Every sentence needs a start and end time in the MP3.")
        if st["mp3_timed"] < st["sentences"]:
            with db.tx() as c:
                queue_audio(vid, c)
            raise HTTPException(400, "The word timings are still being made. Try again in a minute.")
    with db.tx() as c:
        db.run("UPDATE lesson_version SET published_by=:s, published_at=:n WHERE id=:v", c, s=w.id, n=db.now(), v=vid)
        db.run("UPDATE lesson SET current_version=:v, draft_version=NULL, status='published' WHERE id=:l", c, v=vid, l=lid)
        if v["audio_source"] == "tts" or v["also_tts"]:
            for s in db.rows("SELECT id FROM sentence WHERE version_id = :v", c, v=vid):
                engine.add_job("tts_silma", s["id"], c)
    security.log_action(w.id, "lesson_publish", f"{lid} v{v['version_no']}")
    return editor_payload(lid)


@router.post("/api/staff/lessons/{lid}/discard-changes")
def discard_changes(lid: int, w: Who = Depends(security.staff)):
    l = db.row("SELECT * FROM lesson WHERE id = :i", i=lid)
    if not l or not l["draft_version"] or not l["current_version"]:
        raise HTTPException(400, "Nothing to discard.")
    with db.tx() as c:
        vid = l["draft_version"]
        db.run("UPDATE lesson SET draft_version = NULL WHERE id = :l", c, l=lid)
        db.run("DELETE FROM sentence_audio WHERE sentence_id IN (SELECT id FROM sentence WHERE version_id=:v)", c, v=vid)
        db.run("DELETE FROM job WHERE target_id IN (SELECT id FROM sentence WHERE version_id=:v) AND kind IN ('tts_kokoro','mp3_timings','tts_silma')", c, v=vid)
        db.run("DELETE FROM sentence WHERE version_id = :v", c, v=vid)
        db.run("DELETE FROM vocabulary WHERE version_id = :v", c, v=vid)
        db.run("DELETE FROM lesson_version WHERE id = :v", c, v=vid)
    return editor_payload(lid)


@router.post("/api/staff/lessons/{lid}/duplicate")
def duplicate(lid: int, w: Who = Depends(security.staff)):
    p = editor_payload(lid)
    src = LessonIn(**{k: p[k] for k in ("title", "category", "type", "difficulty", "audio_source", "accent", "also_tts",
                                         "description", "guidance_md", "video_prompt")},
                   sentences=[SentenceIn(**{k: s[k] for k in ("text", "speaker", "hint", "start_ms", "end_ms")})
                              for s in p["sentences"]],
                   vocabulary=[VocabIn(**v) for v in p["vocabulary"]])
    src.title = f"{src.title} (copy)"
    with db.tx() as c:
        new = create_lesson(src, w.id, c, duplicated_from=lid)
        if p["mp3"]:
            v = db.row("SELECT mp3_path, mp3_ms FROM lesson_version WHERE id = :v", c, v=p["version_id"])
            dst = files.content_dir(new, 1) / "lesson.mp3"
            shutil.copyfile(files.abs_path(v["mp3_path"]), dst)
            db.run("UPDATE lesson_version SET mp3_path=:p, mp3_ms=:m WHERE lesson_id=:l", c,
                   p=files.rel(dst), m=v["mp3_ms"], l=new)
    security.log_action(w.id, "lesson_duplicate", f"{lid} -> {new}")
    return editor_payload(new)


@router.post("/api/staff/lessons/{lid}/archive")
def archive(lid: int, w: Who = Depends(security.staff)):
    db.run("UPDATE lesson SET status = 'archived' WHERE id = :l", l=lid)
    security.log_action(w.id, "lesson_archive", str(lid))
    return {"ok": True}


@router.post("/api/staff/lessons/{lid}/unarchive")
def unarchive(lid: int, w: Who = Depends(security.staff)):
    l = db.row("SELECT current_version FROM lesson WHERE id = :l", l=lid)
    db.run("UPDATE lesson SET status = :s WHERE id = :l", s="published" if l and l["current_version"] else "unpublished", l=lid)
    security.log_action(w.id, "lesson_unarchive", str(lid))
    return {"ok": True}


# ---------------- permanent delete (admin) ----------------
# Only for lessons no student has touched and for empty categories. Anything with student
# activity is archived instead, so recordings and report totals never disappear.

@router.delete("/api/admin/lessons/{lid}")
def delete_lesson(lid: int, w: Who = Depends(security.admin)):
    vids = "SELECT id FROM lesson_version WHERE lesson_id = :l"
    sids = f"SELECT id FROM sentence WHERE version_id IN ({vids})"
    words = f"SELECT id FROM vocabulary WHERE version_id IN ({vids})"
    jobs = (f"((kind IN ('tts_kokoro','tts_silma','mp3_timings') AND target_id IN ({sids})) "
            f"OR (kind = 'vocab_audio' AND target_id IN ({words})))")
    with db.tx() as c:
        if not db.scalar("SELECT 1 FROM lesson WHERE id = :l", c, l=lid):
            raise HTTPException(404, "Lesson not found.")
        used = db.scalar(f"""SELECT EXISTS(SELECT 1 FROM recording WHERE version_id IN ({vids}) OR sentence_id IN ({sids}))
              OR EXISTS(SELECT 1 FROM playback WHERE version_id IN ({vids}) OR sentence_id IN ({sids}))
              OR EXISTS(SELECT 1 FROM lesson_session WHERE version_id IN ({vids}))
              OR EXISTS(SELECT 1 FROM video_review WHERE version_id IN ({vids}))
              OR EXISTS(SELECT 1 FROM event WHERE student_id IS NOT NULL AND version_id IN ({vids}))""", c, l=lid)
        if used:
            raise HTTPException(409, "Students have used this lesson, so it cannot be deleted. Archive it instead.")
        if db.scalar(f"SELECT 1 FROM job WHERE status = 'running' AND {jobs}", c, l=lid):
            raise HTTPException(409, "Audio for this lesson is being made now. Try again in a few minutes.")
        db.run(f"DELETE FROM job WHERE {jobs}", c, l=lid)
        db.run(f"UPDATE event SET version_id = NULL WHERE version_id IN ({vids})", c, l=lid)
        db.run(f"DELETE FROM sentence_audio WHERE sentence_id IN ({sids})", c, l=lid)
        db.run(f"DELETE FROM sentence WHERE version_id IN ({vids})", c, l=lid)
        db.run(f"DELETE FROM vocabulary WHERE version_id IN ({vids})", c, l=lid)
        db.run("DELETE FROM lesson_version WHERE lesson_id = :l", c, l=lid)
        # the id may be given to the next new lesson, so nothing may still point at it
        db.run("DELETE FROM lesson_autosave WHERE lesson_key = :k", c, k=str(lid))
        db.run("UPDATE lesson SET duplicated_from = NULL WHERE duplicated_from = :l", c, l=lid)
        db.run("DELETE FROM lesson WHERE id = :l", c, l=lid)
    shutil.rmtree(files.root() / "Content" / f"Lesson_{lid:06d}", ignore_errors=True)
    security.log_action(w.id, "lesson_delete", str(lid))
    return {"ok": True}


@router.delete("/api/admin/categories/{cid}")
def delete_category(cid: int, w: Who = Depends(security.admin)):
    with db.tx() as c:
        name = db.scalar("SELECT name FROM category WHERE id = :i", c, i=cid)
        if name is None:
            raise HTTPException(404, "Category not found.")
        n = db.scalar("SELECT COUNT(*) FROM lesson WHERE category_id = :i", c, i=cid)
        if n:
            raise HTTPException(409, f"This category still has {n} lesson(s), counting archived ones. "
                                     "Delete them or move them to another category first.")
        db.run("DELETE FROM category WHERE id = :i", c, i=cid)
    security.log_action(w.id, "category_delete", name)
    return {"ok": True}


class MoveIn(BaseModel):
    ord: int


@router.put("/api/staff/lessons/{lid}/order")
def move_lesson(lid: int, p: MoveIn, w: Who = Depends(security.staff)):
    db.run("UPDATE lesson SET ord = :o WHERE id = :l", o=p.ord, l=lid)
    return {"ok": True}


@router.get("/api/staff/lessons/{lid}/preview")
def preview(lid: int, voice: str = "", w: Who = Depends(security.staff)):
    l = db.row("SELECT draft_version, current_version FROM lesson WHERE id = :i", i=lid)
    if not l:
        raise HTTPException(404, "Lesson not found.")
    return lesson_view(l["draft_version"] or l["current_version"], voice, None)


# ---------------- autosave (hidden) ----------------

class AutosaveIn(BaseModel):
    payload: dict


@router.put("/api/staff/autosave/{key}")
def autosave(key: str, p: AutosaveIn, w: Who = Depends(security.staff)):
    db.run("""INSERT INTO lesson_autosave(staff_id, lesson_key, payload, saved_at) VALUES (:s,:k,:p,:n)
              ON CONFLICT(staff_id, lesson_key) DO UPDATE SET payload=:p, saved_at=:n""",
           s=w.id, k=key[:40], p=json.dumps(p.payload), n=db.now())
    return {"saved_at": db.now()}


@router.get("/api/staff/autosave/{key}")
def get_autosave(key: str, w: Who = Depends(security.staff)):
    r = db.row("SELECT payload, saved_at FROM lesson_autosave WHERE staff_id=:s AND lesson_key=:k", s=w.id, k=key)
    return {"payload": json.loads(r["payload"]), "saved_at": r["saved_at"]} if r else None


@router.delete("/api/staff/autosave/{key}")
def drop_autosave(key: str, w: Who = Depends(security.staff)):
    db.run("DELETE FROM lesson_autosave WHERE staff_id=:s AND lesson_key=:k", s=w.id, k=key)
    return {"ok": True}


# ---------------- sentence splitter ----------------

class SplitIn(BaseModel):
    text: str
    conversation: bool = False


@router.post("/api/staff/split")
def split(p: SplitIn, w: Who = Depends(security.staff)):
    return split_text(p.text, p.conversation)


def split_text(text: str, conversation: bool) -> list[dict]:
    out = []
    names: list[str] = []
    for line in text.replace("\r\n", "\n").split("\n"):
        line = line.strip()
        if not line:
            continue
        speaker = None
        m = re.match(r"^([A-Za-z][A-Za-z .'-]{0,30}):\s+(.*)$", line)
        if conversation and m:
            nm = m.group(1).strip().lower()
            if nm in ("a", "b"):
                speaker = nm.upper()
            else:
                if nm not in names:
                    names.append(nm)
                speaker = "A" if names.index(nm) % 2 == 0 else "B"
            line = m.group(2)
        for part in re.split(r"(?<=[.?!])\s+(?=[\"'A-Z0-9{])", line):
            part = part.strip()
            if part:
                out.append({"text": part, "speaker": speaker})
    if conversation:
        last = "B"
        for s in out:
            if s["speaker"] is None:
                s["speaker"] = "A" if last == "B" else "B"
            last = s["speaker"]
    return out


# ---------------- student lesson view ----------------

def lesson_view(vid: int, voice: str, student_id: int | None) -> dict:
    v = db.row("""SELECT v.*, l.status, c.name AS category FROM lesson_version v JOIN lesson l ON l.id = v.lesson_id
                  JOIN category c ON c.id = l.category_id WHERE v.id = :v""", v=vid)
    mp3 = v["audio_source"] == "mp3" and bool(v["mp3_path"])
    voices = ["kokoro", "silma"] if v["audio_source"] == "tts" else (["mp3", "kokoro", "silma"] if mp3 and v["also_tts"] else [])
    if voice not in voices:
        voice = voices[0] if voices else ("mp3" if mp3 else "kokoro")
    sents = []
    for s in db.rows("SELECT * FROM sentence WHERE version_id = :v ORDER BY ord", v=vid):
        item = {"id": s["id"], "ord": s["ord"], "text": s["text"], "speaker": s["speaker"], "hint": s["hint"],
                "audio": None, "word_times": None, "voice_used": None}
        clips = {}
        if voice in ("kokoro", "silma"):
            clips = {a["voice"]: a for a in db.rows(
                "SELECT * FROM sentence_audio WHERE sentence_id = :s AND audio_path IS NOT NULL", s=s["id"])}
        use = voice if voice in clips else ("kokoro" if "kokoro" in clips else None)
        if use:
            item.update(audio=f"/api/media/sentence/{s['id']}?voice={use}", voice_used=use,
                        word_times=json.loads(clips[use]["word_times"] or "null"), audio_ms=clips[use]["audio_ms"])
        elif mp3:
            item.update(audio=f"/api/media/mp3/{vid}", start_ms=s["start_ms"], end_ms=s["end_ms"],
                        word_times=json.loads(s["word_times"] or "null"), voice_used="mp3")
        if student_id:
            item["attempts"] = db.scalar("""SELECT COUNT(*) FROM recording WHERE student_id=:st AND sentence_id=:s
                                            AND outcome='success' AND archived_at IS NULL AND deleted_at IS NULL""",
                                         st=student_id, s=s["id"])
        sents.append(item)
    vocab = [{"id": r["id"], "word": r["word"], "arabic": r["arabic"], "urdu": r["urdu"], "example": r["example"],
              "audio": f"/api/media/vocab/{r['id']}" if r["audio_path"] else None}
             for r in db.rows("SELECT * FROM vocabulary WHERE version_id = :v ORDER BY ord", v=vid)]
    silma_total = sum(1 for s in sents if s["voice_used"] == "silma")
    english_total = sum(1 for s in sents if s["voice_used"] == "kokoro")
    return {"lesson_id": v["lesson_id"], "version_id": vid, "version_no": v["version_no"], "title": v["title"],
            "description": v["description"], "category": v["category"], "type": v["type"],
            "difficulty": v["difficulty"], "audio_source": v["audio_source"], "accent": v["accent"],
            "guidance_html": richtext.render(v["guidance_md"]), "video_prompt": v["video_prompt"],
            "voice": voice, "voices": voices, "arabic_voice_ready": silma_total, "english_voice_ready": english_total, "sentences": sents, "vocabulary": vocab,
            "max_recording_s": db.setting_int("max_recording_s")}


@router.get("/api/categories")
def student_categories(w: Who = Depends(security.student)):
    cats = db.rows("SELECT * FROM category ORDER BY ord, name")
    lessons = db.rows("""SELECT l.id, l.category_id, v.title, v.type, v.difficulty, v.audio_source, v.description,
                           (SELECT COUNT(*) FROM lesson_session ls JOIN lesson_version lv ON lv.id = ls.version_id
                            WHERE lv.lesson_id = l.id AND ls.student_id = :s) AS visits,
                           (SELECT COUNT(*) FROM recording r JOIN lesson_version lv ON lv.id = r.version_id
                            WHERE lv.lesson_id = l.id AND r.student_id = :s AND r.outcome='success') AS recordings
                         FROM lesson l JOIN lesson_version v ON v.id = l.current_version
                         WHERE l.status = 'published' ORDER BY l.ord, l.id""", s=w.id)
    out = []
    for c in cats:
        ls = [x for x in lessons if x["category_id"] == c["id"]]
        if ls:
            out.append({"id": c["id"], "name": c["name"], "lessons": ls})
    return out


@router.get("/api/lessons/{lid}")
def student_lesson(lid: int, w: Who = Depends(security.student)):
    l = db.row("SELECT * FROM lesson WHERE id = :i AND status = 'published'", i=lid)
    if not l:
        raise HTTPException(404, "This lesson is not available.")
    st = db.row("SELECT voice_pref, teacher_audio FROM student WHERE id = :i", i=w.id)
    voice = "mp3" if st["teacher_audio"] else st["voice_pref"]
    return lesson_view(l["current_version"], voice, w.id)


# ---------------- media ----------------

def _can_see_version(w: Who, vid: int) -> bool:
    if w.kind == "staff":
        return True
    # students: published current versions, or any version they have recordings on
    if db.scalar("SELECT 1 FROM lesson WHERE current_version = :v AND status = 'published'", v=vid):
        return True
    return bool(db.scalar("SELECT 1 FROM recording WHERE version_id = :v AND student_id = :s LIMIT 1", v=vid, s=w.id))


def _media(path: str | None, media_type: str):
    if not path:
        raise HTTPException(404, "Audio not ready yet.")
    p = files.abs_path(path)
    if not p.exists():
        raise HTTPException(404, "The file is missing.")
    return FileResponse(p, media_type=media_type, headers={"Cache-Control": "private, max-age=3600"})


@router.get("/api/media/sentence/{sid}")
def media_sentence(sid: int, voice: str = "kokoro", w: Who = Depends(security.anyone)):
    s = db.row("SELECT version_id FROM sentence WHERE id = :i", i=sid)
    if not s or not _can_see_version(w, s["version_id"]):
        raise HTTPException(404, "Not found.")
    a = db.row("SELECT audio_path FROM sentence_audio WHERE sentence_id = :i AND voice = :v", i=sid, v=voice)
    return _media(a and a["audio_path"], "audio/ogg")


@router.get("/api/media/mp3/{vid}")
def media_mp3(vid: int, w: Who = Depends(security.anyone)):
    if not _can_see_version(w, vid):
        raise HTTPException(404, "Not found.")
    return _media(db.scalar("SELECT mp3_path FROM lesson_version WHERE id = :v", v=vid), "audio/mpeg")


@router.get("/api/media/vocab/{vid}")
def media_vocab(vid: int, w: Who = Depends(security.anyone)):
    r = db.row("SELECT version_id, audio_path FROM vocabulary WHERE id = :i", i=vid)
    if not r or not _can_see_version(w, r["version_id"]):
        raise HTTPException(404, "Not found.")
    return _media(r["audio_path"], "audio/ogg")
