"""Accounts, sessions and roles.

Passwords are hashed with scrypt. Session tokens are random, stored only as hashes,
end after 30 idle minutes or 12 hours, and repeated wrong passwords lock the account
for 15 minutes. Roles decide what each person may do inside their organisation.
"""
from __future__ import annotations

import hashlib
import hmac
import os
import re
import secrets
import time

from . import store

IDLE = int(os.environ.get("DIRHAMI_IDLE_MINUTES", "30")) * 60
ABSOLUTE = 12 * 3600
LOCK_AFTER, LOCK_SECONDS = 5, 15 * 60

ROLES = ("admin", "auditor", "reviewer", "viewer", "client")
CAN = {
    "manage_org": {"admin"},
    "manage_members": {"admin"},
    "manage_clients": {"admin", "auditor"},
    "create_engagement": {"admin", "auditor"},
    "upload": {"admin", "auditor", "client"},
    "run_analysis": {"admin", "auditor"},
    "edit_findings": {"admin", "auditor", "reviewer"},
    "draft_letters": {"admin", "auditor", "reviewer"},
    "approve_letters": {"admin", "reviewer"},
    "export": {"admin", "auditor", "reviewer", "viewer"},
    "view_audit_log": {"admin", "reviewer", "auditor", "viewer"},
    "ask_agent": {"admin", "auditor", "reviewer", "viewer", "client"},
    "manage_integrations": {"admin"},
}
COMMON = {"password", "password123", "1234567890", "qwertyuiop", "dirhami123", "letmein123", "welcome123", "admin12345"}


def hash_pw(pw: str) -> str:
    salt = secrets.token_bytes(16)
    h = hashlib.scrypt(pw.encode(), salt=salt, n=2 ** 14, r=8, p=1, dklen=32)
    return f"scrypt${salt.hex()}${h.hex()}"


def check_pw(pw: str, stored: str) -> bool:
    try:
        _, salt, h = stored.split("$")
        got = hashlib.scrypt(pw.encode(), salt=bytes.fromhex(salt), n=2 ** 14, r=8, p=1, dklen=32)
        return hmac.compare_digest(got.hex(), h)
    except Exception:  # noqa: BLE001
        return False


def password_problem(pw: str, email: str = "") -> str | None:
    if len(pw) < 10:
        return "password_short"
    if pw.lower() in COMMON or (email and email.split("@")[0].lower() in pw.lower()):
        return "password_weak"
    if not (re.search(r"[A-Za-z؀-ۿ]", pw) and re.search(r"\d", pw)):
        return "password_mix"
    return None


EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def register(email: str, password: str, name: str, org_name: str, lang: str = "en", kind: str = "firm") -> dict:
    email = email.strip().lower()
    if not EMAIL.match(email):
        raise ValueError("email_invalid")
    if not name.strip():
        raise ValueError("fields_required")
    if not org_name.strip():  # chosen in the setup step that follows sign-up
        org_name, kind = name.strip(), "new"
    p = password_problem(password, email)
    if p:
        raise ValueError(p)
    if store.q1("SELECT 1 FROM users WHERE email=?", email):
        raise ValueError("email_taken")
    uid, oid = store.new_id("u"), store.new_id("o")
    now = time.time()
    with store.tx() as c:
        c.execute("INSERT INTO users(id, email, name, pw, lang, created_at) VALUES(?,?,?,?,?,?)", (uid, email, name.strip(), hash_pw(password), lang, now))
        c.execute("INSERT INTO orgs(id, name, kind, created_at) VALUES(?,?,?,?)", (oid, org_name.strip(), kind, now))
        c.execute("INSERT INTO members(org_id, user_id, role) VALUES(?,?,?)", (oid, uid, "admin"))
    store.audit(oid, uid, "account_created", uid, {"email": email})
    return {"user_id": uid, "org_id": oid}


def login(email: str, password: str) -> tuple[str, dict]:
    email = (email or "").strip().lower()
    u = store.q1("SELECT * FROM users WHERE email=?", email)
    now = time.time()
    if u and u["locked_until"] > now:
        raise PermissionError("locked")
    if not u or not check_pw(password or "", u["pw"]):
        if u:
            failed = u["failed"] + 1
            store.run("UPDATE users SET failed=?, locked_until=? WHERE id=?", failed if failed < LOCK_AFTER else 0,
                      now + LOCK_SECONDS if failed >= LOCK_AFTER else 0, u["id"])
            m = store.q1("SELECT org_id FROM members WHERE user_id=? LIMIT 1", u["id"])
            if m:
                store.audit(m["org_id"], u["id"], "login_failed", u["id"], {"locked": failed >= LOCK_AFTER})
        else:
            check_pw(password or "", "scrypt$00$00")  # same work either way
        raise PermissionError("bad_login")
    store.run("UPDATE users SET failed=0, locked_until=0 WHERE id=?", u["id"])
    m = store.q1("SELECT org_id FROM members WHERE user_id=? ORDER BY rowid LIMIT 1", u["id"])
    token = secrets.token_urlsafe(32)
    store.run("INSERT INTO sessions(token, user_id, org_id, created_at, seen_at) VALUES(?,?,?,?,?)", _h(token), u["id"], m["org_id"], now, now)
    store.audit(m["org_id"], u["id"], "signed_in", u["id"])
    return token, {"user_id": u["id"], "org_id": m["org_id"]}


def _h(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def session(token: str | None) -> dict | None:
    if not token:
        return None
    s = store.q1("SELECT * FROM sessions WHERE token=?", _h(token))
    now = time.time()
    if not s:
        return None
    if now - s["seen_at"] > IDLE or now - s["created_at"] > ABSOLUTE:
        store.run("DELETE FROM sessions WHERE token=?", _h(token))
        return None
    if now - s["seen_at"] > 30:
        store.run("UPDATE sessions SET seen_at=? WHERE token=?", now, _h(token))
    u = store.q1("SELECT id, email, name, title, lang FROM users WHERE id=?", s["user_id"])
    m = store.q1("SELECT role, client_id FROM members WHERE org_id=? AND user_id=?", s["org_id"], s["user_id"])
    o = store.q1("SELECT id, name, kind FROM orgs WHERE id=?", s["org_id"])
    if not (u and m and o):
        return None
    return {"user": dict(u), "org": dict(o), "role": m["role"], "client_id": m["client_id"],
            "can": sorted(k for k, roles in CAN.items() if m["role"] in roles)}


def start_session(uid: str, org_id: str) -> str:
    """A new session for this person in this organisation (used after accepting an invite)."""
    token = secrets.token_urlsafe(32)
    now = time.time()
    store.run("INSERT INTO sessions(token, user_id, org_id, created_at, seen_at) VALUES(?,?,?,?,?)", _h(token), uid, org_id, now, now)
    store.audit(org_id, uid, "signed_in", uid)
    return token


def orgs_of(uid: str) -> list[dict]:
    rows = store.q("SELECT o.id, o.name, m.role FROM members m JOIN orgs o ON o.id=m.org_id WHERE m.user_id=? ORDER BY o.name", uid)
    return [dict(r) for r in rows]


def switch_org(token: str, uid: str, org_id: str):
    if not store.q1("SELECT 1 FROM members WHERE org_id=? AND user_id=?", org_id, uid):
        raise PermissionError("forbidden")
    store.run("UPDATE sessions SET org_id=? WHERE token=? AND user_id=?", org_id, _h(token), uid)
    store.audit(org_id, uid, "signed_in", uid)


def logout(token: str | None):
    if token:
        store.run("DELETE FROM sessions WHERE token=?", _h(token))


def allowed(sess: dict, perm: str) -> bool:
    return sess["role"] in CAN.get(perm, set())
