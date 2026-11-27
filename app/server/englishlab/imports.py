"""Bulk lesson import (import-templates/IMPORT_GUIDE.md §2).

Accepts lessons.xlsx alone, or a zip with lessons.xlsx and an audio/ folder. The whole
file is checked first; any error and nothing is imported. Imported lessons are not
published: they appear in the editor for the teacher to preview and publish. Zip members
are read by name only and never extracted to a path taken from the zip.
"""
from __future__ import annotations

import io
import re
import zipfile

from fastapi import APIRouter, Depends, Form, HTTPException, UploadFile
from openpyxl import load_workbook

from . import db, files, security
from .lessons import LessonIn, SentenceIn, VocabIn, create_lesson, queue_audio, validate
from .security import Who

router = APIRouter()


def _sheet(wb, name: str) -> list[dict]:
    ws = next((wb[s] for s in wb.sheetnames if s.strip().lower() == name.lower()), None)
    if ws is None:
        return []
    rows = list(ws.iter_rows(values_only=True))
    if not rows:
        return []
    heads = [str(h).strip().lower() if h is not None else "" for h in rows[0]]
    out = []
    for n, r in enumerate(rows[1:], start=2):
        d = {heads[i]: r[i] for i in range(min(len(heads), len(r))) if heads[i]}
        if any(v not in (None, "") for v in d.values()):
            d["_row"] = n
            out.append(d)
    return out


def _s(v) -> str:
    if v is None:
        return ""
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    return str(v).strip()


def _secs(v, where: str, errors: list) -> int | None:
    if v in (None, ""):
        return None
    try:
        x = float(v)
        if x < 0:
            raise ValueError
        return int(round(x * 1000))
    except (TypeError, ValueError):
        errors.append(f"{where}: '{v}' is not a number of seconds (e.g. 12.5).")
        return None


def parse(raw: bytes, filename: str) -> tuple[list[dict], dict[str, bytes], list[str]]:
    audio: dict[str, bytes] = {}
    if filename.lower().endswith(".zip"):
        try:
            z = zipfile.ZipFile(io.BytesIO(raw))
        except zipfile.BadZipFile:
            raise HTTPException(400, "The zip file could not be opened.")
        xl = [n for n in z.namelist() if n.lower().endswith("lessons.xlsx") and "__macosx" not in n.lower()]
        if not xl:
            raise HTTPException(400, "The zip has no lessons.xlsx.")
        book = z.read(xl[0])
        for n in z.namelist():
            base = n.replace("\\", "/").split("/")[-1]
            if base.lower().endswith(".mp3") and "/audio/" in "/" + n.replace("\\", "/").lower():
                info = z.getinfo(n)
                if info.file_size > 200 * 1024 * 1024:
                    raise HTTPException(400, f"{base} is larger than 200 MB.")
                audio[base.lower()] = z.read(n)
    elif filename.lower().endswith(".xlsx"):
        book = raw
    else:
        raise HTTPException(400, "Upload lessons.xlsx, or a zip with lessons.xlsx and an audio folder.")
    try:
        wb = load_workbook(io.BytesIO(book), read_only=True, data_only=True)
    except Exception:
        raise HTTPException(400, "lessons.xlsx could not be read. Save it again from Excel as .xlsx.")
    errors: list[str] = []
    lessons = _sheet(wb, "Lessons")
    if not lessons:
        raise HTTPException(400, "The sheet 'Lessons' is missing or empty.")
    sents = _sheet(wb, "Sentences")
    vocab = _sheet(wb, "Vocabulary")
    keys: dict[str, dict] = {}
    for l in lessons:
        k = _s(l.get("lesson_key"))
        where = f"Lessons row {l['_row']}"
        if not k:
            errors.append(f"{where}: lesson_key is empty.")
            continue
        if k in keys:
            errors.append(f"{where}: lesson_key {k} is used twice.")
            continue
        src = _s(l.get("audio_source")).lower()
        typ = _s(l.get("type")).lower()
        diff = _s(l.get("difficulty")).capitalize()
        acc = _s(l.get("accent")).capitalize() or None
        if typ not in ("practice", "conversation"):
            errors.append(f"{where}: type must be practice or conversation.")
        if diff not in ("Beginner", "Intermediate", "Advanced"):
            errors.append(f"{where}: difficulty must be Beginner, Intermediate or Advanced.")
        if src not in ("tts", "mp3", "none"):
            errors.append(f"{where}: audio_source must be tts, mp3 or none.")
        if acc and acc not in ("British", "American", "Indian", "Other"):
            errors.append(f"{where}: accent must be British, American, Indian or Other.")
        af = _s(l.get("audio_file"))
        if src == "mp3":
            if not af:
                errors.append(f"{where}: an mp3 lesson needs audio_file.")
            elif af.lower() not in audio:
                errors.append(f"{where}: {af} is not in the audio folder of the zip.")
        if not _s(l.get("title")):
            errors.append(f"{where}: title is empty.")
        if not _s(l.get("category")):
            errors.append(f"{where}: category is empty.")
        keys[k] = {"key": k, "row": l["_row"], "title": _s(l.get("title")), "category": _s(l.get("category")),
                   "type": typ, "difficulty": diff, "audio_source": src, "accent": acc if src == "mp3" else None,
                   "audio_file": af.lower() if af else None, "description": _s(l.get("description")) or None,
                   "guidance_md": _s(l.get("guidance")) or None, "sentences": [], "vocabulary": []}
    for s in sents:
        k = _s(s.get("lesson_key"))
        where = f"Sentences row {s['_row']}"
        if k not in keys:
            errors.append(f"{where}: lesson_key {k or '(empty)'} is not in the Lessons sheet.")
            continue
        try:
            order = int(float(s.get("order")))
        except (TypeError, ValueError):
            errors.append(f"{where}: order must be 1, 2, 3 …")
            order = 0
        text = _s(s.get("text"))
        if not text:
            errors.append(f"{where}: text is empty.")
        sp = _s(s.get("speaker")).upper() or None
        L = keys[k]
        if L["type"] == "conversation" and sp not in ("A", "B"):
            errors.append(f"{where}: a conversation sentence needs speaker A or B.")
        a, b = _secs(s.get("start"), where, errors), _secs(s.get("end"), where, errors)
        if a is not None and b is not None and b <= a:
            errors.append(f"{where}: end must be after start.")
        L["sentences"].append({"order": order, "text": text, "speaker": sp if L["type"] == "conversation" else None,
                               "start_ms": a, "end_ms": b, "row": s["_row"]})
    for v in vocab:
        k = _s(v.get("lesson_key"))
        where = f"Vocabulary row {v['_row']}"
        if k not in keys:
            errors.append(f"{where}: lesson_key {k or '(empty)'} is not in the Lessons sheet.")
            continue
        if not _s(v.get("word")):
            errors.append(f"{where}: word is empty.")
        keys[k]["vocabulary"].append({"word": _s(v.get("word")), "arabic": _s(v.get("arabic")) or None,
                                      "urdu": _s(v.get("urdu")) or None, "example": _s(v.get("example")) or None})
    for L in keys.values():
        orders = [s["order"] for s in L["sentences"]]
        if len(orders) != len(set(orders)):
            errors.append(f"Sentences for {L['key']}: the same order number is used twice.")
        L["sentences"].sort(key=lambda s: s["order"])
        if not L["sentences"]:
            errors.append(f"Lessons row {L['row']} ({L['key']}): no sentences.")
    # MP3 length checks
    if not errors:
        from .speech import asr
        import tempfile, os
        for L in keys.values():
            if L["audio_source"] != "mp3":
                continue
            with tempfile.NamedTemporaryFile(suffix=".mp3", delete=False) as t:
                t.write(audio[L["audio_file"]])
            try:
                ms = asr.duration_ms(t.name)
            except Exception:
                errors.append(f"{L['audio_file']} could not be read as audio.")
                continue
            finally:
                os.unlink(t.name)
            L["mp3_ms"] = ms
            for s in L["sentences"]:
                if s["end_ms"] is not None and s["end_ms"] > ms + 500:
                    errors.append(f"Sentences row {s['row']}: end {s['end_ms']/1000:.1f}s is after the end of the MP3 ({ms/1000:.1f}s).")
    return list(keys.values()), audio, errors


def _duplicates(lessons: list[dict]) -> list[dict]:
    out = []
    for L in lessons:
        hit = db.scalar("""SELECT l.id FROM lesson l JOIN category c ON c.id = l.category_id
                           JOIN lesson_version v ON v.id = COALESCE(l.draft_version, l.current_version)
                           WHERE c.name = :c COLLATE NOCASE AND v.title = :t COLLATE NOCASE AND l.status != 'archived'""",
                        c=L["category"], t=L["title"])
        if hit:
            out.append({"key": L["key"], "title": L["title"], "category": L["category"], "existing_lesson_id": hit})
    return out


@router.post("/api/staff/lessons/import/check")
async def check(file: UploadFile, w: Who = Depends(security.staff)):
    lessons, _audio, errors = parse(await file.read(), file.filename or "")
    return {"lessons": [{"key": L["key"], "title": L["title"], "category": L["category"], "type": L["type"],
                         "audio_source": L["audio_source"], "sentences": len(L["sentences"]),
                         "vocabulary": len(L["vocabulary"])} for L in lessons],
            "errors": errors, "duplicates": _duplicates(lessons) if not errors else []}


@router.post("/api/staff/lessons/import/commit")
async def commit(file: UploadFile, duplicates: str = Form("skip"), w: Who = Depends(security.staff)):
    lessons, audio, errors = parse(await file.read(), file.filename or "")
    if errors:
        raise HTTPException(400, "Nothing was imported. Fix the errors first: " + " | ".join(errors[:10]))
    dup_keys = {d["key"] for d in _duplicates(lessons)}
    made = []
    try:
        with db.tx() as c:
            for L in lessons:
                if L["key"] in dup_keys and duplicates != "separate":
                    continue
                p = LessonIn(title=L["title"], category=L["category"], type=L["type"], difficulty=L["difficulty"],
                             audio_source=L["audio_source"], accent=L["accent"], description=L["description"],
                             guidance_md=L["guidance_md"],
                             sentences=[SentenceIn(text=s["text"], speaker=s["speaker"], start_ms=s["start_ms"],
                                                   end_ms=s["end_ms"]) for s in L["sentences"]],
                             vocabulary=[VocabIn(**v) for v in L["vocabulary"]])
                validate(p)
                lid = create_lesson(p, w.id, c)
                vid = db.scalar("SELECT draft_version FROM lesson WHERE id = :l", c, l=lid)
                if L["audio_source"] == "mp3":
                    out = files.content_dir(lid, 1) / "lesson.mp3"
                    out.write_bytes(audio[L["audio_file"]])
                    db.run("UPDATE lesson_version SET mp3_path=:p, mp3_ms=:m WHERE id=:v", c,
                           p=files.rel(out), m=L.get("mp3_ms"), v=vid)
                queue_audio(vid, c)
                made.append({"lesson_id": lid, "title": L["title"]})
    except ValueError as e:
        raise HTTPException(400, f"Nothing was imported. {e}")
    security.log_action(w.id, "lesson_import", f"{len(made)} lessons")
    return {"imported": made, "skipped": len(lessons) - len(made)}


_ = re
