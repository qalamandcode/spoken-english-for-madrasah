"""Admin and teacher tools: settings, help text, disk status, manual backup and restore,
aliases, Arabic terms and the English-voice lexicon, and the Arabic voice switch.

Backups are manual only (SRS §10). Nothing is ever deleted automatically: a restore keeps
a copy of the database it replaces, and never removes files.
"""
from __future__ import annotations

import datetime as dt
import json
import logging
import shutil
import sqlite3
import threading
from pathlib import Path

import psutil
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from . import config, db, engine, files, reports, security
from .recordings import disk_status
from .security import Who

router = APIRouter()
log = logging.getLogger("englishlab.admin")
LANGS = ("en", "ur", "ta", "te", "kn", "bn", "hi")
BACKUP_DIR = "EnglishLab_Backup"


# ---------------- help text (all users) ----------------

@router.get("/api/help")
def help_text(lang: str = "en"):
    en = {r["key"]: r["text"] for r in db.rows("SELECT key, text FROM help_text WHERE lang = 'en'")}
    translated: list[str] = []
    if lang != "en":
        for r in db.rows("SELECT key, text FROM help_text WHERE lang = :l", l=lang):
            if r["text"].strip():
                en[r["key"]] = r["text"]
                translated.append(r["key"])
    # keys missing a translation are shown in English, left to right
    return {"lang": lang, "rtl": lang == "ur", "text": en, "translated": translated}


@router.get("/api/admin/help")
def all_help(w: Who = Depends(security.admin)):
    rows = db.rows("SELECT key, lang, text FROM help_text")
    out: dict[str, dict] = {}
    for r in rows:
        out.setdefault(r["key"], {})[r["lang"]] = r["text"]
    return {"langs": LANGS, "keys": out}


class HelpIn(BaseModel):
    key: str
    lang: str
    text: str


@router.put("/api/admin/help")
def set_help(p: HelpIn, w: Who = Depends(security.admin)):
    if p.lang not in LANGS:
        raise HTTPException(400, "Unknown language.")
    if not db.scalar("SELECT 1 FROM help_text WHERE key = :k AND lang = 'en'", k=p.key):
        raise HTTPException(400, "Unknown help item.")
    db.run("""INSERT INTO help_text(key, lang, text) VALUES (:k,:l,:t)
              ON CONFLICT(key, lang) DO UPDATE SET text = :t""", k=p.key, l=p.lang, t=p.text.strip())
    return {"ok": True}


# ---------------- settings ----------------

EDITABLE = {"max_recording_s": (30, 600), "idle_timeout_s": (30, 1800), "session_timeout_min": (5, 240),
            "disk_low_pct": (50, 99), "disk_critical_pct": (60, 99), "video_height": (240, 720),
            "low_practice_minutes_per_week": (0, 2000), "prob_ok": (0.1, 0.99), "tts_speed": (0.6, 1.3),
            "silma_enabled": (0, 1), "asr_workers": (1, 4)}


@router.get("/api/admin/settings")
def get_settings(w: Who = Depends(security.staff)):
    s = {r["key"]: r["value"] for r in db.rows("SELECT key, value FROM setting")}
    return {"settings": s, "data_root": str(config.CFG.data_root), "models_dir": str(config.CFG.models_dir),
            "silma_available": engine.silma_available(), "speech_ready": engine.ready()}


class SettingsIn(BaseModel):
    values: dict[str, str]


@router.put("/api/admin/settings")
def set_settings(p: SettingsIn, w: Who = Depends(security.admin)):
    for k, v in p.values.items():
        if k not in EDITABLE:
            raise HTTPException(400, f"Unknown setting {k}.")
        lo, hi = EDITABLE[k]
        try:
            x = float(v)
        except ValueError:
            raise HTTPException(400, f"{k} must be a number.")
        if not lo <= x <= hi:
            raise HTTPException(400, f"{k} must be between {lo} and {hi}.")
        if k == "video_height" and int(x) not in (360, 480, 720):
            raise HTTPException(400, "Video size must be 360, 480 or 720.")
    merged = {**{r["key"]: r["value"] for r in db.rows("SELECT key, value FROM setting")}, **p.values}
    if float(merged["disk_low_pct"]) >= float(merged["disk_critical_pct"]):
        raise HTTPException(400, "The low level must be below the critical level.")
    with db.tx() as c:
        for k, v in p.values.items():
            db.run("UPDATE setting SET value = :v WHERE key = :k", c, k=k, v=str(v))
    security.log_action(w.id, "settings", json.dumps(p.values)[:200])
    return get_settings(w)


@router.get("/api/staff/disk")
def disk(w: Who = Depends(security.staff)):
    return disk_status()


# ---------------- aliases, terms, lexicon ----------------

class AliasIn(BaseModel):
    canonical: str
    variant: str


@router.get("/api/admin/aliases")
def aliases(w: Who = Depends(security.admin)):
    from .speech.aligner import DEFAULT_ALIASES
    return {"built_in": DEFAULT_ALIASES, "added": db.rows("SELECT * FROM alias ORDER BY canonical, variant")}


@router.post("/api/admin/aliases")
def add_alias(p: AliasIn, w: Who = Depends(security.admin)):
    c, v = p.canonical.strip().lower().replace(" ", "_"), p.variant.strip().lower()
    if not c or not v:
        raise HTTPException(400, "Both words are needed.")
    db.run("INSERT OR IGNORE INTO alias(canonical, variant) VALUES (:c, :v)", c=c, v=v)
    return aliases(w)


@router.delete("/api/admin/aliases")
def del_alias(canonical: str, variant: str, w: Who = Depends(security.admin)):
    db.run("DELETE FROM alias WHERE canonical = :c AND variant = :v", c=canonical, v=variant)
    return aliases(w)


class TermIn(BaseModel):
    term: str
    arabic: str | None = None
    respell: str | None = None


@router.get("/api/admin/terms")
def terms(w: Who = Depends(security.admin)):
    ar = {r["term"]: r["arabic"] for r in db.rows("SELECT * FROM arabic_term")}
    lx = {r["word"]: r["respell"] for r in db.rows("SELECT * FROM tts_lexicon")}
    return [{"term": t, "arabic": ar.get(t), "respell": lx.get(t)} for t in sorted(set(ar) | set(lx), key=str.lower)]


@router.put("/api/admin/terms")
def set_term(p: TermIn, w: Who = Depends(security.admin)):
    t = p.term.strip()
    if not t:
        raise HTTPException(400, "Term is required.")
    if p.arabic is not None:
        if p.arabic.strip():
            db.run("INSERT INTO arabic_term(term, arabic) VALUES (:t,:a) ON CONFLICT(term) DO UPDATE SET arabic=:a",
                   t=t, a=p.arabic.strip())
        else:
            db.run("DELETE FROM arabic_term WHERE term = :t", t=t)
    if p.respell is not None:
        if p.respell.strip():
            db.run("INSERT INTO tts_lexicon(word, respell) VALUES (:t,:r) ON CONFLICT(word) DO UPDATE SET respell=:r",
                   t=t, r=p.respell.strip())
        else:
            db.run("DELETE FROM tts_lexicon WHERE word = :t", t=t)
    return terms(w)


@router.post("/api/admin/terms/remake")
def remake_term_clips(term: str, w: Who = Depends(security.admin)):
    """Remake the clips of every published sentence containing this term (both voices)."""
    rows = db.rows("""SELECT s.id FROM sentence s JOIN lesson l ON l.current_version = s.version_id
                      WHERE s.text LIKE :q""", q=f"%{term}%")
    with db.tx() as c:
        for r in rows:
            db.run("UPDATE sentence_audio SET text_hash = NULL WHERE sentence_id = :s", c, s=r["id"])
            engine.add_job("tts_kokoro", r["id"], c)
            engine.add_job("tts_silma", r["id"], c)
    return {"sentences": len(rows)}


@router.get("/api/admin/voice-status")
def voice_status(w: Who = Depends(security.staff)):
    return {
        "enabled": db.setting("silma_enabled") == "1", "available": engine.silma_available(),
        "jobs": {r["status"]: r["n"] for r in db.rows(
            "SELECT status, COUNT(*) AS n FROM job WHERE kind='tts_silma' GROUP BY status")},
        "published_sentences": db.scalar("""SELECT COUNT(*) FROM sentence s JOIN lesson l ON l.current_version = s.version_id
                                            JOIN lesson_version v ON v.id = s.version_id WHERE v.audio_source='tts'"""),
        "arabic_ready": db.scalar("""SELECT COUNT(*) FROM sentence s JOIN lesson l ON l.current_version = s.version_id
                                     JOIN sentence_audio a ON a.sentence_id = s.id WHERE a.voice='silma' AND a.audio_path IS NOT NULL"""),
    }


# ---------------- backup ----------------

_backup_state = {"running": False, "progress": "", "error": None}


def drives() -> list[dict]:
    out = []
    for p in psutil.disk_partitions(all=False):
        try:
            u = psutil.disk_usage(p.mountpoint)
        except OSError:
            continue
        out.append({"path": p.mountpoint, "removable": "removable" in p.opts, "free_gb": round(u.free / 1e9, 1),
                    "total_gb": round(u.total / 1e9, 1)})
    return out


@router.get("/api/staff/backup")
def backup_info(w: Who = Depends(security.staff)):
    return {"drives": drives(), "state": _backup_state,
            "log": db.rows("""SELECT b.*, s.display_name FROM backup_log b JOIN staff s ON s.id = b.staff_id
                              ORDER BY b.id DESC LIMIT 50""")}


class BackupIn(BaseModel):
    destination: str
    confirm_overwrite: bool = False


def _dest(p: str) -> Path:
    d = Path(p.strip())
    if not d.is_absolute() or not d.exists() or not d.is_dir():
        raise HTTPException(400, "Choose a drive or folder that exists, for example E:\\")
    if files.root().resolve() in [d.resolve(), *d.resolve().parents]:
        raise HTTPException(400, "The backup cannot go inside the app's own data folder.")
    return d / BACKUP_DIR


@router.post("/api/staff/backup")
def backup_now(p: BackupIn, w: Who = Depends(security.staff)):
    if _backup_state["running"]:
        raise HTTPException(409, "A backup is already running.")
    target = _dest(p.destination)
    if target.exists() and any(target.iterdir()) and not p.confirm_overwrite:
        info = target / "backup_info.json"
        when = json.loads(info.read_text(encoding="utf-8")).get("finished_at") if info.exists() else "unknown"
        raise HTTPException(409, f"A backup already exists here (made {when}). Updating it replaces it. Continue?")
    bid = db.run("INSERT INTO backup_log(staff_id, destination, started_at) VALUES (:s,:d,:n)",
                 s=w.id, d=str(target), n=db.now())
    _backup_state.update(running=True, progress="Starting…", error=None)
    threading.Thread(target=_do_backup, args=(bid, target), daemon=True).start()
    return {"id": bid}


def _copy_tree(src: Path, dst: Path) -> int:
    """Copy new or changed files only. Never deletes anything at the destination."""
    total = 0
    for f in src.rglob("*"):
        if not f.is_file():
            continue
        t = dst / f.relative_to(src)
        st = f.stat()
        if t.exists():
            ts = t.stat()
            if ts.st_size == st.st_size and int(ts.st_mtime) >= int(st.st_mtime):
                continue
        t.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(f, t)
        total += st.st_size
    return total


def _do_backup(bid: int, target: Path) -> None:
    try:
        target.mkdir(parents=True, exist_ok=True)
        _backup_state["progress"] = "Updating each student's Activity.xlsx…"
        reports.rebuild_all_activity_xlsx()
        _backup_state["progress"] = "Copying the database…"
        tmp = target / "englishlab.db.tmp"
        src = sqlite3.connect(str(files.root() / "englishlab.db"))
        dst = sqlite3.connect(str(tmp))
        with dst:
            src.backup(dst)
        src.close()
        dst.close()
        tmp.replace(target / "englishlab.db")
        size = (target / "englishlab.db").stat().st_size
        for sub in ("Content", "Students", "certs"):
            _backup_state["progress"] = f"Copying {sub}…"
            if (files.root() / sub).exists():
                size += _copy_tree(files.root() / sub, target / sub)
        fin = db.now()
        (target / "backup_info.json").write_text(json.dumps({"finished_at": fin, "app": "English Lab"}), encoding="utf-8")
        db.run("UPDATE backup_log SET finished_at=:n, outcome='ok', bytes=:b WHERE id=:i", n=fin, b=size, i=bid)
        _backup_state.update(running=False, progress="Finished.", error=None)
    except Exception as e:
        log.exception("backup failed")
        db.run("UPDATE backup_log SET finished_at=:n, outcome='failed', note=:e WHERE id=:i", n=db.now(), e=str(e)[:300], i=bid)
        _backup_state.update(running=False, progress="", error=str(e)[:300])


class RestoreIn(BaseModel):
    source: str
    confirm: bool = False


@router.post("/api/admin/restore")
def restore(p: RestoreIn, w: Who = Depends(security.admin)):
    src = Path(p.source.strip())
    if src.name != BACKUP_DIR:
        src = src / BACKUP_DIR
    dbf = src / "englishlab.db"
    if not dbf.exists():
        raise HTTPException(400, f"No backup found in {src}.")
    info = src / "backup_info.json"
    when = json.loads(info.read_text(encoding="utf-8")).get("finished_at") if info.exists() else "unknown"
    if not p.confirm:
        return {"needs_confirm": True, "backup_made": when,
                "message": "Restoring replaces everything recorded since this backup. Everyone will be logged out."}
    root = files.root()
    stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    engine.stop()
    db.reset()
    keep = root / f"englishlab.before-restore-{stamp}.db"
    s = sqlite3.connect(str(root / "englishlab.db"))
    d = sqlite3.connect(str(keep))
    with d:
        s.backup(d)
    s.close()
    d.close()
    s = sqlite3.connect(str(dbf))
    d = sqlite3.connect(str(root / "englishlab.db"))
    with d:
        s.backup(d)
    s.close()
    d.close()
    for sub in ("Content", "Students"):
        if (src / sub).exists():
            _copy_tree(src / sub, root / sub)
    db.engine()
    db.run("DELETE FROM session")
    engine.start(load_models=engine.TRANSCRIBE is None)
    db.run("INSERT INTO staff_action(staff_id, action, target, ts) VALUES (:s,'restore',:t,:n)",
           s=w.id, t=f"{src} ({when}); previous database kept as {keep.name}", n=db.now())
    return {"ok": True, "previous_database": keep.name}


@router.get("/api/admin/actions")
def actions(w: Who = Depends(security.admin)):
    return db.rows("""SELECT a.*, s.display_name FROM staff_action a JOIN staff s ON s.id = a.staff_id
                      ORDER BY a.id DESC LIMIT 300""")
