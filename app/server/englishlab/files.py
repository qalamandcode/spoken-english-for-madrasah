"""Files on disk (§6). All paths stored in the database are relative to data_root."""
from __future__ import annotations

import json
import re
from pathlib import Path

from fastapi import HTTPException

from . import config


def root() -> Path:
    return config.CFG.data_root


def abs_path(rel: str) -> Path:
    """Resolve a stored relative path, refusing anything outside data_root."""
    p = (root() / rel).resolve()
    if root().resolve() not in p.parents and p != root().resolve():
        raise HTTPException(400, "Bad path.")
    return p


def rel(p: Path) -> str:
    return p.resolve().relative_to(root().resolve()).as_posix()


def safe_name(s: str) -> str:
    return re.sub(r"[^A-Za-z0-9_-]", "_", s)[:40]


def student_dir(student_code: str) -> Path:
    d = root() / "Students" / safe_name(student_code)
    for sub in ("Profile", "Activity", "Recordings", "Archive"):
        (d / sub).mkdir(parents=True, exist_ok=True)
    return d


def student_profile(student_code: str, data: dict) -> None:
    d = student_dir(student_code)
    keep = {k: data.get(k) for k in ("student_id", "full_name", "dob", "father_name", "madrasa",
                                     "email", "phone", "help_language")}
    (d / "Profile" / "profile.json").write_text(json.dumps(keep, ensure_ascii=False, indent=2), encoding="utf-8")


def content_dir(lesson_id: int, version_no: int) -> Path:
    d = root() / "Content" / f"Lesson_{lesson_id:06d}" / f"Version_{version_no}"
    d.mkdir(parents=True, exist_ok=True)
    return d


def recording_path(student_code: str, lesson_id: int | None, version_no: int | None, stamp: str,
                   sentence_ord: int | None, attempt: int, part: str, ext: str) -> Path:
    """Student ID, Lesson ID, date-time, sentence and attempt number in the name (SRS §7.2)."""
    sc = safe_name(student_code)
    if lesson_id is None:
        d = student_dir(student_code) / "Recordings" / "MicTest"
        name = f"{sc}_mictest_{stamp}_a{attempt:03d}.{ext}"
    else:
        d = student_dir(student_code) / "Recordings" / f"Lesson_{lesson_id:06d}" / f"Version_{version_no}"
        s = f"s{sentence_ord:03d}" if sentence_ord is not None else part
        name = f"{sc}_L{lesson_id:06d}_{stamp}_{s}_{part}_a{attempt:03d}.{ext}"
    d.mkdir(parents=True, exist_ok=True)
    return d / name


def activity_xlsx(student_code: str) -> Path:
    return student_dir(student_code) / "Activity" / "Activity.xlsx"
