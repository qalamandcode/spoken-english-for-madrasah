"""Staff login, first-run setup, logout, and teacher accounts (admin)."""
from __future__ import annotations

from fastapi import APIRouter, Cookie, Depends, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from . import db, security
from .security import Who

router = APIRouter()


@router.get("/api/setup/status")
def setup_status():
    return {"needs_setup": not db.scalar("SELECT COUNT(*) FROM staff")}


class FirstAdmin(BaseModel):
    display_name: str
    pin: str


@router.post("/api/setup/admin")
def first_admin(p: FirstAdmin):
    """Only works while there is no staff account at all (first run). No default PIN exists."""
    with db.tx() as c:
        if db.scalar("SELECT COUNT(*) FROM staff", c):
            raise HTTPException(409, "The admin account already exists.")
        security.check_pin_format(p.pin, "admin")
        name = p.display_name.strip()
        if not name:
            raise HTTPException(400, "Name is required.")
        sid = db.run("INSERT INTO staff(display_name, pin_hash, role) VALUES (:n,:h,'admin')", c,
                     n=name, h=security.hash_pin(p.pin))
    return _login_response("staff", sid, {"id": sid, "display_name": name, "role": "admin"})


def _login_response(kind: str, uid: int, body: dict) -> JSONResponse:
    token = security.create_session(kind, uid)
    r = JSONResponse(body)
    r.set_cookie(security.COOKIE, token, httponly=True, samesite="strict", secure=True)
    return r


@router.get("/api/login/staff")
def staff_names():
    return db.rows("SELECT id, display_name, role FROM staff WHERE active = 1 ORDER BY display_name")


class StaffLogin(BaseModel):
    id: int
    pin: str


@router.post("/api/login/staff")
def staff_login(p: StaffLogin):
    s = security.verify_staff_pin(p.id, p.pin)
    return _login_response("staff", s["id"], {"id": s["id"], "display_name": s["display_name"], "role": s["role"]})


@router.post("/api/logout")
def logout(el_session: str | None = Cookie(default=None)):
    from . import reports
    w = security._lookup(el_session)
    security.end_session(el_session)
    if w and w.kind == "student":
        reports.schedule_activity_xlsx(w.id)
    r = JSONResponse({"ok": True})
    r.delete_cookie(security.COOKIE)
    return r


# ---------- teacher accounts (admin) ----------

class StaffIn(BaseModel):
    display_name: str
    role: str = "teacher"
    pin: str


@router.get("/api/admin/staff")
def list_staff(w: Who = Depends(security.admin)):
    return db.rows("SELECT id, display_name, role, active, locked_until FROM staff ORDER BY display_name")


@router.post("/api/admin/staff")
def add_staff(p: StaffIn, w: Who = Depends(security.admin)):
    if p.role not in ("teacher", "admin"):
        raise HTTPException(400, "Role must be teacher or admin.")
    security.check_pin_format(p.pin, p.role)
    name = p.display_name.strip()
    if not name:
        raise HTTPException(400, "Name is required.")
    if db.scalar("SELECT 1 FROM staff WHERE display_name = :n", n=name):
        raise HTTPException(400, "That name is already used.")
    sid = db.run("INSERT INTO staff(display_name, pin_hash, role) VALUES (:n,:h,:r)",
                 n=name, h=security.hash_pin(p.pin), r=p.role)
    security.log_action(w.id, "staff_add", name)
    return {"id": sid}


class StaffEdit(BaseModel):
    active: bool | None = None
    pin: str | None = None


@router.put("/api/admin/staff/{sid}")
def edit_staff(sid: int, p: StaffEdit, w: Who = Depends(security.admin)):
    s = db.row("SELECT * FROM staff WHERE id = :i", i=sid)
    if not s:
        raise HTTPException(404, "Not found.")
    if p.active is not None:
        if sid == w.id and not p.active:
            raise HTTPException(400, "You cannot deactivate yourself.")
        if not p.active and s["role"] == "admin" and db.scalar(
                "SELECT COUNT(*) FROM staff WHERE role='admin' AND active=1") <= 1:
            raise HTTPException(400, "The last admin cannot be deactivated.")
        db.run("UPDATE staff SET active = :a WHERE id = :i", a=int(p.active), i=sid)
        if not p.active:
            db.run("DELETE FROM session WHERE kind='staff' AND user_id = :i", i=sid)
        security.log_action(w.id, "staff_active" if p.active else "staff_deactivate", s["display_name"])
    if p.pin:
        security.check_pin_format(p.pin, s["role"])
        db.run("UPDATE staff SET pin_hash = :h, failed_pins = 0, locked_until = NULL WHERE id = :i",
               h=security.hash_pin(p.pin), i=sid)
        security.log_action(w.id, "pin_reset", s["display_name"])
    return {"ok": True}


class OwnPin(BaseModel):
    old_pin: str
    new_pin: str


@router.put("/api/staff/pin")
def change_own_pin(p: OwnPin, w: Who = Depends(security.staff)):
    security.verify_staff_pin(w.id, p.old_pin)
    security.check_pin_format(p.new_pin, w.role or "teacher")
    db.run("UPDATE staff SET pin_hash = :h WHERE id = :i", h=security.hash_pin(p.new_pin), i=w.id)
    return {"ok": True}
