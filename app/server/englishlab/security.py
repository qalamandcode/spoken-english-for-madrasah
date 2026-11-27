"""Sessions, staff PINs and access checks (§1 logins, §12 criterion 2).

Students log in with name + date of birth (no PIN, decided 2026-11-25). Staff pick their
name and enter a PIN; 5 wrong tries lock the account for 5 minutes. Every request is
checked against the logged-in person; a student can only ever reach his own data.
"""
from __future__ import annotations

import datetime as dt
import secrets
from dataclasses import dataclass

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError, InvalidHashError
from fastapi import Cookie, Depends, HTTPException, Request

from . import db

COOKIE = "el_session"
_ph = PasswordHasher()
LOCK_TRIES = 5
LOCK_MINUTES = 5


def hash_pin(pin: str) -> str:
    return _ph.hash(pin)


def check_pin_format(pin: str, role: str) -> None:
    if not pin.isdigit():
        raise HTTPException(400, "The PIN must be digits only.")
    if role == "admin" and len(pin) != 6:
        raise HTTPException(400, "An admin PIN has exactly 6 digits.")
    if role == "teacher" and not 4 <= len(pin) <= 6:
        raise HTTPException(400, "A teacher PIN has 4 to 6 digits.")


def _utc(s: str) -> dt.datetime:
    return dt.datetime.fromisoformat(s.replace("Z", "+00:00"))


def verify_staff_pin(staff_id: int, pin: str) -> dict:
    s = db.row("SELECT * FROM staff WHERE id = :i AND active = 1", i=staff_id)
    if not s:
        raise HTTPException(404, "No such staff member.")
    nowt = dt.datetime.now(dt.timezone.utc)
    if s["locked_until"] and _utc(s["locked_until"]) > nowt:
        mins = max(1, int((_utc(s["locked_until"]) - nowt).total_seconds() // 60) + 1)
        raise HTTPException(423, f"Too many wrong PINs. Try again in {mins} minute(s).")
    try:
        _ph.verify(s["pin_hash"], pin)
    except (VerifyMismatchError, InvalidHashError):
        fails = s["failed_pins"] + 1
        if fails >= LOCK_TRIES:
            until = (nowt + dt.timedelta(minutes=LOCK_MINUTES)).strftime("%Y-%m-%dT%H:%M:%S.000Z")
            db.run("UPDATE staff SET failed_pins = 0, locked_until = :u WHERE id = :i", u=until, i=staff_id)
            raise HTTPException(423, f"Too many wrong PINs. The account is locked for {LOCK_MINUTES} minutes.")
        db.run("UPDATE staff SET failed_pins = :f WHERE id = :i", f=fails, i=staff_id)
        raise HTTPException(401, f"Wrong PIN. {LOCK_TRIES - fails} tries left.")
    db.run("UPDATE staff SET failed_pins = 0, locked_until = NULL WHERE id = :i", i=staff_id)
    return s


def create_session(kind: str, user_id: int) -> str:
    token = secrets.token_urlsafe(32)
    t = db.now()
    db.run("INSERT INTO session(token, kind, user_id, created_at, last_seen) VALUES (:t,:k,:u,:n,:n)",
           t=token, k=kind, u=user_id, n=t)
    return token


def end_session(token: str | None) -> None:
    if token:
        db.run("DELETE FROM session WHERE token = :t", t=token)


@dataclass
class Who:
    kind: str           # 'student' | 'staff'
    id: int
    role: str | None    # 'admin' | 'teacher' for staff
    name: str
    token: str


def _lookup(token: str | None, touch: bool = True) -> Who | None:
    if not token:
        return None
    s = db.row("SELECT * FROM session WHERE token = :t", t=token)
    if not s:
        return None
    timeout = db.setting_int("session_timeout_min")
    if s["kind"] == "student" and _utc(s["last_seen"]) < dt.datetime.now(dt.timezone.utc) - dt.timedelta(minutes=timeout):
        end_session(token)
        return None
    if s["kind"] == "student":
        u = db.row("SELECT id, full_name AS name FROM student WHERE id = :i AND active = 1", i=s["user_id"])
        role = None
    else:
        u = db.row("SELECT id, display_name AS name, role FROM staff WHERE id = :i AND active = 1", i=s["user_id"])
        role = u["role"] if u else None
    if not u:
        end_session(token)
        return None
    if touch:
        db.run("UPDATE session SET last_seen = :n WHERE token = :t", n=db.now(), t=token)
    return Who(s["kind"], u["id"], role, u["name"], token)


def who(request: Request, el_session: str | None = Cookie(default=None)) -> Who | None:
    return _lookup(el_session)


def anyone(w: Who | None = Depends(who)) -> Who:
    if not w:
        raise HTTPException(401, "Please log in.")
    return w


def touch(w: Who) -> None:
    """Mark the session as used. Background calls (heartbeats, polls) do not do this,
    so a student who walks away is logged out after session_timeout_min."""
    db.run("UPDATE session SET last_seen = :n WHERE token = :t", n=db.now(), t=w.token)


def student_quiet(el_session: str | None = Cookie(default=None)) -> Who:
    """A student request that must not keep an abandoned session alive."""
    w = _lookup(el_session, touch=False)
    if not w or w.kind != "student":
        raise HTTPException(401, "Please log in as a student.")
    return w


def student(w: Who | None = Depends(who)) -> Who:
    if not w or w.kind != "student":
        raise HTTPException(401, "Please log in as a student.")
    return w


def staff(w: Who | None = Depends(who)) -> Who:
    if not w or w.kind != "staff":
        raise HTTPException(401, "Please log in as a teacher.")
    return w


def admin(w: Who = Depends(staff)) -> Who:
    if w.role != "admin":
        raise HTTPException(403, "Only the admin can do this.")
    return w


def log_action(staff_id: int, action: str, target: str | None = None) -> None:
    db.run("INSERT INTO staff_action(staff_id, action, target, ts) VALUES (:s,:a,:t,:n)",
           s=staff_id, a=action, t=target, n=db.now())
