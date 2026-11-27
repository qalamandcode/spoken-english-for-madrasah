"""Students: add, edit, deactivate, CSV import with a look-alike report, login search.

Only teachers add students (§1). CSV format: import-templates/IMPORT_GUIDE.md §1.
"""
from __future__ import annotations

import csv
import datetime as dt
import io
import json
import re

from fastapi import APIRouter, Depends, HTTPException, UploadFile
from pydantic import BaseModel
from rapidfuzz.fuzz import token_sort_ratio

from . import db, files, security
from .security import Who

router = APIRouter()
HELP_LANGS = ("en", "ur", "ta", "te", "kn", "bn", "hi")
SID_RE = re.compile(r"^[A-Za-z0-9-]{1,20}$")


def name_key(name: str) -> str:
    return re.sub(r"\s+", " ", name.strip().lower())


def parse_dob(s: str) -> str:
    s = (s or "").strip()
    for fmt in ("%d-%m-%Y", "%Y-%m-%d", "%d/%m/%Y"):
        try:
            d = dt.datetime.strptime(s, fmt).date()
            break
        except ValueError:
            continue
    else:
        raise ValueError("Date of birth must be DD-MM-YYYY or YYYY-MM-DD.")
    age = (dt.date.today() - d).days / 365.25
    if not 10 <= age <= 40:
        raise ValueError("Age must be between 10 and 40.")
    return d.isoformat()


def next_student_id(conn=None) -> str:
    n = db.scalar("SELECT COUNT(*) FROM student", conn) + 1
    while True:
        sid = f"S{n:05d}"
        if not db.scalar("SELECT 1 FROM student WHERE student_id = :s", conn, s=sid):
            return sid
        n += 1


class StudentIn(BaseModel):
    full_name: str
    dob: str
    madrasa: str
    father_name: str | None = None
    student_id: str | None = None
    help_language: str = "en"
    email: str | None = None
    phone: str | None = None


def _clean(p: StudentIn) -> dict:
    name = re.sub(r"\s+", " ", p.full_name.strip())
    if not name:
        raise ValueError("Name is required.")
    if not p.madrasa.strip():
        raise ValueError("Madrasa is required.")
    lang = (p.help_language or "en").strip().lower() or "en"
    if lang not in HELP_LANGS:
        raise ValueError(f"help_language must be one of {', '.join(HELP_LANGS)}.")
    sid = (p.student_id or "").strip() or None
    if sid and not SID_RE.match(sid):
        raise ValueError("student_id may only use letters, digits and '-' (max 20).")
    phone = (p.phone or "").strip() or None
    if phone and not re.fullmatch(r"[0-9+ ]{3,20}", phone):
        raise ValueError("phone may only use digits, + and spaces.")
    return {"full_name": name, "name_key": name_key(name), "dob": parse_dob(p.dob),
            "father_name": (p.father_name or "").strip() or None, "madrasa": p.madrasa.strip(),
            "student_id": sid, "help_language": lang, "email": (p.email or "").strip() or None,
            "phone": phone}


def _insert(d: dict, staff_id: int, conn) -> dict:
    if not d["student_id"]:
        d["student_id"] = next_student_id(conn)
    elif db.scalar("SELECT 1 FROM student WHERE student_id = :s", conn, s=d["student_id"]):
        raise ValueError(f"Student ID {d['student_id']} is already used.")
    same = db.rows("SELECT father_name FROM student WHERE name_key = :n AND dob = :d", conn,
                   n=d["name_key"], d=d["dob"])
    if same and (not d["father_name"] or any((r["father_name"] or "") == d["father_name"] for r in same)):
        raise ValueError("A student with the same name and date of birth exists. Add the father's name to tell them apart.")
    new_id = db.run("""INSERT INTO student(student_id, full_name, name_key, dob, father_name, madrasa, email, phone,
                       help_language, created_by, created_at)
                       VALUES (:student_id,:full_name,:name_key,:dob,:father_name,:madrasa,:email,:phone,
                       :help_language,:by,:now)""", conn, **d, by=staff_id, now=db.now())
    files.student_profile(d["student_id"], {**d, "id": new_id})
    return {**d, "id": new_id}


@router.post("/api/staff/students")
def add_student(p: StudentIn, w: Who = Depends(security.staff)):
    try:
        d = _clean(p)
        with db.tx() as c:
            s = _insert(d, w.id, c)
    except ValueError as e:
        raise HTTPException(400, str(e))
    security.log_action(w.id, "student_add", s["student_id"])
    return s


@router.get("/api/staff/students")
def list_students(q: str = "", include_inactive: bool = False, w: Who = Depends(security.staff)):
    sql = "SELECT * FROM student WHERE 1=1"
    if not include_inactive:
        sql += " AND active = 1"
    if q.strip():
        sql += " AND (name_key LIKE :q OR student_id LIKE :q OR IFNULL(father_name,'') LIKE :q)"
    sql += " ORDER BY full_name LIMIT 1000"
    return db.rows(sql, q=f"%{name_key(q)}%")


@router.get("/api/staff/students/{sid}")
def get_student(sid: int, w: Who = Depends(security.staff)):
    s = db.row("SELECT * FROM student WHERE id = :i", i=sid)
    if not s:
        raise HTTPException(404, "Student not found.")
    return s


class StudentEdit(StudentIn):
    active: bool = True


@router.put("/api/staff/students/{sid}")
def edit_student(sid: int, p: StudentEdit, w: Who = Depends(security.staff)):
    old = db.row("SELECT * FROM student WHERE id = :i", i=sid)
    if not old:
        raise HTTPException(404, "Student not found.")
    try:
        d = _clean(p)
    except ValueError as e:
        raise HTTPException(400, str(e))
    if d["student_id"] and d["student_id"] != old["student_id"]:
        raise HTTPException(400, "The Student ID can never change.")
    try:
        db.run("""UPDATE student SET full_name=:full_name, name_key=:name_key, dob=:dob, father_name=:father_name,
                  madrasa=:madrasa, email=:email, phone=:phone, help_language=:help_language, active=:active
                  WHERE id=:id""", **{**d, "active": int(p.active), "id": sid})
    except Exception as e:
        if "UNIQUE" in str(e):
            raise HTTPException(400, "A student with the same name, date of birth and father's name exists.")
        raise
    files.student_profile(old["student_id"], db.row("SELECT * FROM student WHERE id = :i", i=sid))
    security.log_action(w.id, "student_edit", old["student_id"])
    return db.row("SELECT * FROM student WHERE id = :i", i=sid)


# ---------- CSV import ----------

COLS = ("name", "dob", "father_name", "madrasa", "student_id", "help_language", "email", "phone")


def _read_csv(raw: bytes) -> list[dict]:
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise HTTPException(400, "The file is not UTF-8. In Excel use Save As → CSV UTF-8 (Comma delimited).")
    rdr = csv.DictReader(io.StringIO(text))
    heads = [h.strip().lower() for h in (rdr.fieldnames or [])]
    missing = [c for c in ("name", "dob", "madrasa") if c not in heads]
    if missing:
        raise HTTPException(400, f"Missing column(s): {', '.join(missing)}. The first line must be the column names.")
    unknown = [h for h in heads if h and h not in COLS]
    if unknown:
        raise HTTPException(400, f"Unknown column(s): {', '.join(unknown)}.")
    out = []
    for r in rdr:
        r = {(k or "").strip().lower(): (v or "").strip() for k, v in r.items()}
        if any(r.values()):
            out.append(r)
    return out


def _lookalikes(d: dict, existing: list[dict], batch: list[dict]) -> list[str]:
    hits = []
    for e in existing + batch:
        if e is d or e.get("dob") != d["dob"]:
            continue
        if e["name_key"] == d["name_key"] and (e.get("father_name") or "") != (d.get("father_name") or ""):
            continue  # same name told apart by father's name: expected
        if token_sort_ratio(e["name_key"], d["name_key"]) >= 80:
            hits.append(f"{e['full_name']} ({e.get('student_id') or 'in this file'})")
    return hits


@router.post("/api/staff/students/import/check")
async def import_check(file: UploadFile, w: Who = Depends(security.staff)):
    """Validates the whole file. Nothing is saved. Returns errors and the look-alike report."""
    raw = await file.read()
    recs = _read_csv(raw)
    existing = db.rows("SELECT full_name, name_key, dob, father_name, student_id FROM student")
    used_ids = {e["student_id"] for e in existing}
    errors, good = [], []
    seen_ids: set[str] = set()
    for n, r in enumerate(recs, start=2):
        try:
            d = _clean(StudentIn(full_name=r.get("name", ""), dob=r.get("dob", ""), madrasa=r.get("madrasa", ""),
                                 father_name=r.get("father_name"), student_id=r.get("student_id"),
                                 help_language=r.get("help_language") or "en", email=r.get("email"),
                                 phone=r.get("phone")))
            if d["student_id"]:
                if d["student_id"] in used_ids:
                    raise ValueError(f"Student ID {d['student_id']} is already used in the app.")
                if d["student_id"] in seen_ids:
                    raise ValueError(f"Student ID {d['student_id']} appears twice in the file.")
                seen_ids.add(d["student_id"])
            twins = [g for g in good + existing if g["name_key"] == d["name_key"] and g["dob"] == d["dob"]]
            if twins and (not d["father_name"] or any((t.get("father_name") or "") == d["father_name"] for t in twins)):
                raise ValueError("Same name and date of birth as another student, and no different father_name.")
            d["row"] = n
            good.append(d)
        except ValueError as e:
            errors.append({"row": n, "error": str(e)})
        except Exception as e:  # pydantic etc.
            errors.append({"row": n, "error": str(e).splitlines()[0]})
    looks = []
    for d in good:
        hits = _lookalikes(d, existing, good)
        if hits:
            looks.append({"row": d["row"], "name": d["full_name"], "dob": d["dob"], "similar_to": hits})
    return {"rows": len(recs), "ok": len(good), "errors": errors, "lookalikes": looks}


@router.post("/api/staff/students/import/commit")
async def import_commit(file: UploadFile, skip_rows: str = "", w: Who = Depends(security.staff)):
    """Imports every row, except rows the teacher chose to skip in the look-alike report.
    All or nothing: any error and nothing is saved."""
    raw = await file.read()
    recs = _read_csv(raw)
    skip = {int(x) for x in re.findall(r"\d+", skip_rows)}
    added = []
    try:
        with db.tx() as c:
            for n, r in enumerate(recs, start=2):
                if n in skip:
                    continue
                d = _clean(StudentIn(full_name=r.get("name", ""), dob=r.get("dob", ""), madrasa=r.get("madrasa", ""),
                                     father_name=r.get("father_name"), student_id=r.get("student_id"),
                                     help_language=r.get("help_language") or "en", email=r.get("email"),
                                     phone=r.get("phone")))
                try:
                    added.append(_insert(d, w.id, c))
                except ValueError as e:
                    raise ValueError(f"Row {n}: {e}")
    except ValueError as e:
        raise HTTPException(400, f"Nothing was imported. {e}")
    except Exception as e:
        raise HTTPException(400, f"Nothing was imported. {str(e).splitlines()[0]}")
    security.log_action(w.id, "student_import", f"{len(added)} students")
    return {"imported": len(added), "skipped": len(skip)}


# ---------- student login ----------

@router.get("/api/login/students")
def login_search(q: str):
    """Type the first letters of a name; returns matching students to pick from."""
    q = name_key(q)
    if len(q) < 2:
        return []
    rs = db.rows("""SELECT id, full_name, student_id, father_name, name_key, dob FROM student
                    WHERE active = 1 AND (name_key LIKE :a OR name_key LIKE :b) ORDER BY full_name LIMIT 30""",
                 a=f"{q}%", b=f"% {q}%")
    counts: dict[str, int] = {}
    for r in rs:
        counts[r["name_key"]] = counts.get(r["name_key"], 0) + 1
    return [{"id": r["id"], "full_name": r["full_name"], "student_id": r["student_id"],
             "father_name": r["father_name"] if counts[r["name_key"]] > 1 else None} for r in rs]


class StudentLogin(BaseModel):
    id: int
    dob: str


@router.post("/api/login/student")
def student_login(p: StudentLogin):
    from fastapi.responses import JSONResponse
    s = db.row("SELECT * FROM student WHERE id = :i AND active = 1", i=p.id)
    try:
        dob = parse_dob(p.dob)
    except ValueError:
        dob = None
    if not s or s["dob"] != dob:
        raise HTTPException(401, "The date of birth does not match. Please check it, or ask your teacher.")
    token = security.create_session("student", s["id"])
    r = JSONResponse({"id": s["id"], "full_name": s["full_name"], "student_id": s["student_id"]})
    r.set_cookie(security.COOKIE, token, httponly=True, samesite="strict", secure=True)
    return r


@router.get("/api/me")
def me(w: Who = Depends(security.anyone)):
    if w.kind == "student":
        s = db.row("""SELECT id, student_id, full_name, help_language, voice_pref, teacher_audio, mic_checked, madrasa
                      FROM student WHERE id = :i""", i=w.id)
        return {"kind": "student", **s}
    s = db.row("SELECT id, display_name, role FROM staff WHERE id = :i", i=w.id)
    return {"kind": "staff", **s}


class Prefs(BaseModel):
    help_language: str | None = None
    voice_pref: str | None = None
    mic_checked: bool | None = None
    teacher_audio: bool | None = None


@router.put("/api/me/prefs")
def set_prefs(p: Prefs, w: Who = Depends(security.student)):
    if p.help_language is not None:
        if p.help_language not in HELP_LANGS:
            raise HTTPException(400, "Unknown language.")
        db.run("UPDATE student SET help_language = :v WHERE id = :i", v=p.help_language, i=w.id)
    if p.voice_pref is not None:
        if p.voice_pref not in ("kokoro", "silma"):
            raise HTTPException(400, "Unknown voice.")
        db.run("UPDATE student SET voice_pref = :v WHERE id = :i", v=p.voice_pref, i=w.id)
    if p.teacher_audio is not None:
        db.run("UPDATE student SET teacher_audio = :v WHERE id = :i", v=int(p.teacher_audio), i=w.id)
    if p.mic_checked is not None:
        db.run("UPDATE student SET mic_checked = :v WHERE id = :i", v=int(p.mic_checked), i=w.id)
    return me(w)
