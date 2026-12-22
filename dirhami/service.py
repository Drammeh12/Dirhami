"""Engagement operations. Every function takes the caller's session and checks what
that person may do; every query is scoped to the caller's organisation."""
from __future__ import annotations

import hashlib
import json
import os
import re
import secrets
import threading
import time
from datetime import date

from . import agent, auth, ingest, letters, reports, store
from .i18n import t

CROYDON_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "demo", "croydon")
DEMO_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "demo", "files")


class Denied(Exception):
    pass


class NotFound(Exception):
    pass


def need(sess, perm):
    if not auth.allowed(sess, perm):
        raise Denied(perm)


# ---------------------------------------------------------------- organisation profile
def profile(sess) -> dict:
    return store.setting(sess["org"]["id"], "profile", {"name": sess["org"]["name"]})


def set_profile(sess, data: dict) -> dict:
    need(sess, "manage_org")
    keep = {k: str(data.get(k) or "").strip()[:300] for k in ("name", "trn", "address", "emirate", "email", "phone", "signatory", "signatory_title")}
    if keep["trn"] and not re.fullmatch(r"1\d{14}", keep["trn"]):
        raise ValueError("trn_invalid")
    store.set_setting(sess["org"]["id"], "profile", keep)
    store.audit(sess["org"]["id"], sess["user"]["id"], "profile_updated", "org")
    return keep


EMIRATES = ("Abu Dhabi", "Dubai", "Sharjah", "Ajman", "Umm Al Quwain", "Ras Al Khaimah", "Fujairah")
ORG_KINDS = ("sme", "enterprise", "firm")
GOALS = ("close", "vat", "receivables", "audit", "letters")


def setup(sess, data: dict) -> dict:
    """The step after sign-up: what kind of organisation this is, and its details. It shapes the
    workspace: a business gets its own company ready to work on, an enterprise one entry per
    entity, and a firm starts by adding clients."""
    need(sess, "manage_org")
    org = sess["org"]["id"]
    kind = data.get("kind")
    if kind not in ORG_KINDS:
        raise ValueError("fields_required")
    name = str(data.get("name") or "").strip()[:200]
    if not name:
        raise ValueError("fields_required")
    trn = str(data.get("trn") or "").strip()
    if trn and not re.fullmatch(r"1\d{14}", trn):
        raise ValueError("trn_invalid")
    emirate = data.get("emirate") if data.get("emirate") in EMIRATES else ""
    vat_period = data.get("vat_period") if data.get("vat_period") in ("monthly", "quarterly") else "quarterly"
    try:
        fy_start = min(12, max(1, int(data.get("fy_start") or 1)))
    except (TypeError, ValueError):
        fy_start = 1
    goals = [g for g in (data.get("goals") or []) if g in GOALS]
    entities = [str(x).strip()[:200] for x in (data.get("entities") or []) if str(x).strip()][:20]
    st = {"kind": kind, "vat_registered": bool(data.get("vat_registered", True)), "vat_period": vat_period,
          "fy_start": fy_start, "goals": goals, "done_at": time.time()}
    store.run("UPDATE orgs SET name=?, kind=? WHERE id=?", name, kind, org)
    sess["org"]["name"], sess["org"]["kind"] = name, kind
    prof = {**profile(sess), "name": name, "trn": trn, "emirate": emirate}
    store.set_setting(org, "profile", prof)
    store.set_setting(org, "setup", st)
    store.audit(org, sess["user"]["id"], "org_setup", "org", {"kind": kind})
    nxt = "/app"
    if kind in ("sme", "enterprise"):
        main = save_client(sess, {"name": name, "trn": trn, "emirate": emirate, "email": sess["user"]["email"]})
        for ent in entities:
            if ent.lower() != name.lower():
                save_client(sess, {"name": ent, "emirate": emirate})
        # A first month-end close for the last full month, so the user lands where they can upload.
        today = date.today()
        last_end = date.fromordinal(date(today.year, today.month, 1).toordinal() - 1)
        e = create_engagement(sess, {"client_id": main["id"], "period_start": last_end.replace(day=1).isoformat(),
                                     "period_end": last_end.isoformat(), "kind": "close",
                                     "name": t(sess["user"]["lang"], "setup.first_close")})
        nxt = f"/app/e/{e['id']}/documents"
    else:
        nxt = "/app/clients?new=1"
    return {"ok": True, "next": nxt, "setup": st}


def set_language(sess, lang: str):
    if lang not in ("en", "ar"):
        raise ValueError("lang_invalid")
    store.run("UPDATE users SET lang=? WHERE id=?", lang, sess["user"]["id"])


# ---------------------------------------------------------------- members
def members(sess) -> list[dict]:
    rows = store.q("SELECT u.id, u.name, u.email, m.role, m.client_id FROM members m JOIN users u ON u.id=m.user_id WHERE m.org_id=? ORDER BY u.name", sess["org"]["id"])
    return [dict(r) for r in rows]


def add_member(sess, email, name, role, password, client_id=None) -> dict:
    need(sess, "manage_members")
    if role not in auth.ROLES:
        raise ValueError("role_invalid")
    if role == "client" and not client_id:
        raise ValueError("client_required")
    email = email.strip().lower()
    if not auth.EMAIL.match(email):
        raise ValueError("email_invalid")
    p = auth.password_problem(password, email)
    if p:
        raise ValueError(p)
    if store.q1("SELECT 1 FROM users WHERE email=?", email):
        raise ValueError("email_taken")
    uid = store.new_id("u")
    with store.tx() as c:
        c.execute("INSERT INTO users(id, email, name, pw, lang, created_at) VALUES(?,?,?,?,?,?)", (uid, email, name.strip(), auth.hash_pw(password), sess["user"]["lang"], time.time()))
        c.execute("INSERT INTO members(org_id, user_id, role, client_id) VALUES(?,?,?,?)", (sess["org"]["id"], uid, role, client_id))
    store.audit(sess["org"]["id"], sess["user"]["id"], "member_added", uid, {"email": email, "role": role})
    return {"id": uid}


# ---------------------------------------------------------------- team invites
INVITE_DAYS = 7


def _admins(org_id) -> int:
    return store.q1("SELECT COUNT(*) n FROM members WHERE org_id=? AND role='admin'", org_id)["n"]


def invites(sess) -> list[dict]:
    need(sess, "manage_members")
    rows = store.q("SELECT i.id, i.email, i.role, i.client_id, i.created_at, i.expires_at, u.name invited_by FROM invites i "
                   "LEFT JOIN users u ON u.id=i.invited_by WHERE i.org_id=? AND i.used_at IS NULL AND i.expires_at>? ORDER BY i.created_at DESC",
                   sess["org"]["id"], time.time())
    return [dict(r) for r in rows]


def create_invite(sess, email, role, client_id=None) -> dict:
    """An admin invites someone by email. Dirhami returns a one-time link; the admin shares it."""
    need(sess, "manage_members")
    if role not in auth.ROLES:
        raise ValueError("role_invalid")
    if role == "client":
        if not client_id or not any(c["id"] == client_id for c in store.list_obj("clients", sess["org"]["id"])):
            raise ValueError("client_required")
    else:
        client_id = None
    email = (email or "").strip().lower()
    if not auth.EMAIL.match(email):
        raise ValueError("email_invalid")
    u = store.q1("SELECT id FROM users WHERE email=?", email)
    if u and store.q1("SELECT 1 FROM members WHERE org_id=? AND user_id=?", sess["org"]["id"], u["id"]):
        raise ValueError("already_member")
    org = sess["org"]["id"]
    # One open invite per email: a new one replaces the old link.
    store.run("DELETE FROM invites WHERE org_id=? AND email=? AND used_at IS NULL", org, email)
    token = secrets.token_urlsafe(24)
    iid = store.new_id("i")
    now = time.time()
    store.run("INSERT INTO invites(id, token, org_id, email, role, client_id, invited_by, created_at, expires_at) VALUES(?,?,?,?,?,?,?,?,?)",
              iid, auth._h(token), org, email, role, client_id, sess["user"]["id"], now, now + INVITE_DAYS * 86400)
    store.audit(org, sess["user"]["id"], "invite_sent", iid, {"email": email, "role": role})
    return {"id": iid, "token": token, "email": email, "role": role, "expires_at": now + INVITE_DAYS * 86400}


def cancel_invite(sess, iid):
    need(sess, "manage_members")
    r = store.q1("SELECT id, email FROM invites WHERE id=? AND org_id=? AND used_at IS NULL", iid, sess["org"]["id"])
    if not r:
        raise NotFound("invite")
    store.run("DELETE FROM invites WHERE id=?", iid)
    store.audit(sess["org"]["id"], sess["user"]["id"], "invite_cancelled", iid, {"email": r["email"]})
    return {"ok": True}


def _open_invite(token):
    r = store.q1("SELECT * FROM invites WHERE token=?", auth._h(token or ""))
    if not r or r["used_at"] or r["expires_at"] < time.time():
        raise NotFound("invite")
    return r


def invite_info(token) -> dict:
    """What the person opening the link sees: who invited them, to which organisation, as what."""
    r = _open_invite(token)
    org = store.q1("SELECT name FROM orgs WHERE id=?", r["org_id"])
    by = store.q1("SELECT name FROM users WHERE id=?", r["invited_by"])
    return {"email": r["email"], "role": r["role"], "org": org["name"] if org else "", "invited_by": by["name"] if by else "",
            "has_account": bool(store.q1("SELECT 1 FROM users WHERE email=?", r["email"]))}


def accept_invite(token, name, password) -> str:
    """New people choose their own name and password. People who already have an account confirm with their password.
    Returns the user id; the caller signs them in to the inviting organisation."""
    r = _open_invite(token)
    u = store.q1("SELECT * FROM users WHERE email=?", r["email"])
    now = time.time()
    if u:
        if not auth.check_pw(password or "", u["pw"]):
            raise PermissionError("bad_login")
        uid = u["id"]
    else:
        name = (name or "").strip()[:200]
        if not name:
            raise ValueError("fields_required")
        p = auth.password_problem(password or "", r["email"])
        if p:
            raise ValueError(p)
        uid = store.new_id("u")
    with store.tx() as c:
        cur = c.execute("UPDATE invites SET used_at=? WHERE id=? AND used_at IS NULL", (now, r["id"]))
        if cur.rowcount != 1:  # someone used this link a moment ago
            raise NotFound("invite")
        if not u:
            c.execute("INSERT INTO users(id, email, name, pw, lang, created_at) VALUES(?,?,?,?,?,?)", (uid, r["email"], name, auth.hash_pw(password), "en", now))
        c.execute("INSERT OR IGNORE INTO members(org_id, user_id, role, client_id) VALUES(?,?,?,?)", (r["org_id"], uid, r["role"], r["client_id"]))
    store.audit(r["org_id"], uid, "invite_accepted", r["id"], {"email": r["email"], "role": r["role"]})
    return uid, r["org_id"]


def set_member_role(sess, uid, role, client_id=None) -> dict:
    need(sess, "manage_members")
    org = sess["org"]["id"]
    m = store.q1("SELECT role FROM members WHERE org_id=? AND user_id=?", org, uid)
    if not m:
        raise NotFound("member")
    if role not in auth.ROLES:
        raise ValueError("role_invalid")
    if role == "client" and not (client_id and any(c["id"] == client_id for c in store.list_obj("clients", org))):
        raise ValueError("client_required")
    if m["role"] == "admin" and role != "admin" and _admins(org) == 1:
        raise ValueError("last_admin")
    store.run("UPDATE members SET role=?, client_id=? WHERE org_id=? AND user_id=?", role, client_id if role == "client" else None, org, uid)
    store.audit(org, sess["user"]["id"], "member_role_changed", uid, {"from": m["role"], "role": role})
    return {"ok": True}


def remove_member(sess, uid) -> dict:
    need(sess, "manage_members")
    org = sess["org"]["id"]
    m = store.q1("SELECT role FROM members WHERE org_id=? AND user_id=?", org, uid)
    if not m:
        raise NotFound("member")
    if m["role"] == "admin" and _admins(org) == 1:
        raise ValueError("last_admin")
    with store.tx() as c:
        c.execute("DELETE FROM members WHERE org_id=? AND user_id=?", (org, uid))
        c.execute("DELETE FROM sessions WHERE org_id=? AND user_id=?", (org, uid))  # signed out of this organisation at once
    store.audit(org, sess["user"]["id"], "member_removed", uid)
    return {"ok": True}


# ---------------------------------------------------------------- clients and engagements
def clients(sess) -> list[dict]:
    cs = store.list_obj("clients", sess["org"]["id"])
    if sess["role"] == "client":
        cs = [c for c in cs if c["id"] == sess["client_id"]]
    return cs


def save_client(sess, data: dict, client_id: str | None = None) -> dict:
    need(sess, "manage_clients")
    c = {k: str(data.get(k) or "").strip()[:300] for k in ("name", "trn", "address", "emirate", "email", "industry")}
    if not c["name"]:
        raise ValueError("fields_required")
    if c["trn"] and not re.fullmatch(r"1\d{14}", c["trn"]):
        raise ValueError("trn_invalid")
    cid = client_id or store.new_id("c")
    if client_id and not store.get_obj("clients", sess["org"]["id"], client_id):
        raise NotFound("client")
    store.put_obj("clients", sess["org"]["id"], cid, c, created_at=time.time())
    store.audit(sess["org"]["id"], sess["user"]["id"], "client_saved", cid, {"name": c["name"]})
    return {"id": cid, **c}


def _eng(sess, eid) -> dict:
    e = store.get_obj("engagements", sess["org"]["id"], eid)
    if not e:
        raise NotFound("engagement")
    if sess["role"] == "client" and e["client_id"] != sess["client_id"]:
        raise NotFound("engagement")
    e["id"] = eid
    return e


def engagements(sess) -> list[dict]:
    es = store.list_obj("engagements", sess["org"]["id"])
    if sess["role"] == "client":
        es = [e for e in es if e["client_id"] == sess["client_id"]]
    cs = {c["id"]: c for c in store.list_obj("clients", sess["org"]["id"])}
    for e in es:
        e["client_name"] = cs.get(e["client_id"], {}).get("name")
        run = latest_run_raw(sess["org"]["id"], e["id"])
        e["summary"] = run["summary"] if run else None
        e["documents"] = store.q1("SELECT COUNT(*) n FROM documents WHERE org_id=? AND engagement_id=?", sess["org"]["id"], e["id"])["n"]
    return es


def create_engagement(sess, data: dict) -> dict:
    need(sess, "create_engagement")
    cid = data.get("client_id")
    client = store.get_obj("clients", sess["org"]["id"], cid or "")
    if not client:
        raise NotFound("client")
    ps, pe = data.get("period_start") or None, data.get("period_end") or None
    for d in (ps, pe):
        if d:
            date.fromisoformat(d)
    name = (data.get("name") or "").strip()[:200] or t(sess["user"]["lang"], "eng.default_name")
    prefix = re.sub(r"[^A-Z]", "", client["name"].upper())[:3] or "ENG"
    ref = f"{prefix}-{(pe or date.today().isoformat())[:7]}"
    eid = store.new_id("e")
    e = {"client_id": cid, "name": name, "period_start": ps, "period_end": pe, "status": "open", "ref": ref,
         "created_by": sess["user"]["id"], "kind": data.get("kind") or "audit"}
    store.put_obj("engagements", sess["org"]["id"], eid, e, client_id=cid, created_at=time.time())
    store.audit(sess["org"]["id"], sess["user"]["id"], "engagement_created", eid, {"name": name})
    return {"id": eid, **e}


def engagement(sess, eid) -> dict:
    e = _eng(sess, eid)
    c = store.get_obj("clients", sess["org"]["id"], e["client_id"]) or {}
    e["client"] = c
    e["documents"] = documents(sess, eid)
    return e


# ---------------------------------------------------------------- documents and records
def documents(sess, eid) -> list[dict]:
    _eng(sess, eid)
    out = []
    for r in store.q("SELECT id, meta, created_at FROM documents WHERE org_id=? AND engagement_id=? ORDER BY created_at", sess["org"]["id"], eid):
        m = store.unseal(r["meta"], f"docmeta:{sess['org']['id']}:{r['id']}")
        m.update({"id": r["id"], "created_at": r["created_at"]})
        out.append(m)
    return out


def upload(sess, eid, filename: str, data: bytes, prepared=None) -> dict:
    with _HEAVY:
        try:
            return _upload(sess, eid, filename, data, prepared)
        finally:
            _release()


def _upload(sess, eid, filename: str, data: bytes, prepared=None) -> dict:
    need(sess, "upload")
    e = _eng(sess, eid)
    filename = os.path.basename(filename or "").strip()[:180] or "document"
    err = ingest.validate(filename, data)
    if err:
        raise ValueError(err)
    sha = hashlib.sha256(data).hexdigest()
    if store.q1("SELECT 1 FROM documents WHERE org_id=? AND engagement_id=? AND sha256=?", sess["org"]["id"], eid, sha):
        raise ValueError("file_duplicate")
    client = store.get_obj("clients", sess["org"]["id"], e["client_id"]) or {}
    did = store.new_id("d")
    try:
        result = (prepared(did) if prepared else None) or \
            ingest.ingest(filename, data, did, org_trn=client.get("trn") or None, org_name=client.get("name") or None)
    except Exception as ex:  # noqa: BLE001 - a broken file is reported, never trusted
        raise ValueError("file_unreadable") from ex
    meta = {"filename": filename, "size": len(data), "kinds": result["kinds"], "parts": result["parts"], "records": len(result["records"]),
            "uploaded_by": sess["user"]["name"], "sha256": sha,
            # A payment run that has not been paid yet is checked against everything paid before.
            "to_pay": "payments" in result["kinds"] and bool(TO_PAY_NAME.search(filename))}
    org = sess["org"]["id"]
    seq0 = (store.q1("SELECT COALESCE(MAX(seq),0) m FROM records WHERE org_id=? AND engagement_id=?", org, eid)["m"])
    with store.tx() as c:
        c.execute("INSERT INTO documents(id, org_id, engagement_id, meta, blob, sha256, created_at) VALUES(?,?,?,?,?,?,?)",
                  (did, org, eid, store.seal(meta, f"docmeta:{org}:{did}"), store.seal(data, f"doc:{org}:{did}"), sha, time.time()))
        for i, rec in enumerate(result["records"], start=1):
            rid = f"r{seq0 + i}"
            rec["id"], rec["doc_name"] = rid, filename
            rec.pop("raw", None) if rec.get("single") else None
            c.execute("INSERT INTO records(id, org_id, engagement_id, doc_id, data, seq) VALUES(?,?,?,?,?,?)",
                      (f"{eid}:{rid}", org, eid, did, store.seal(rec, f"rec:{org}:{eid}:{rid}"), seq0 + i))
    store.audit(org, sess["user"]["id"], "document_uploaded", f"{eid}/{did}", {"file": filename, "sha256": sha, "records": len(result["records"]), "kinds": result["kinds"]})
    return {"id": did, **meta}


TO_PAY_NAME = re.compile(r"(payment[ _-]?run|to[ _-]?pay|unpaid|proposed|pending|batch|approval)", re.I)


def set_to_pay(sess, eid, did, to_pay: bool) -> dict:
    """Mark a payments file as "not paid yet", so the next check looks at it before the money leaves."""
    need(sess, "upload")
    _eng(sess, eid)
    org = sess["org"]["id"]
    r = store.q1("SELECT meta FROM documents WHERE org_id=? AND engagement_id=? AND id=?", org, eid, did)
    if not r:
        raise NotFound("document")
    meta = store.unseal(r["meta"], f"docmeta:{org}:{did}")
    if "payments" not in meta.get("kinds", []):
        raise ValueError("not_payments")
    meta["to_pay"] = bool(to_pay)
    with store.tx() as c:
        c.execute("UPDATE documents SET meta=? WHERE org_id=? AND engagement_id=? AND id=?", (store.seal(meta, f"docmeta:{org}:{did}"), org, eid, did))
    store.audit(org, sess["user"]["id"], "document_marked_to_pay" if to_pay else "document_marked_paid", f"{eid}/{did}", {"file": meta["filename"]})
    return {"id": did, **meta}


def delete_document(sess, eid, did):
    need(sess, "upload")
    _eng(sess, eid)
    org = sess["org"]["id"]
    if not store.q1("SELECT 1 FROM documents WHERE org_id=? AND engagement_id=? AND id=?", org, eid, did):
        raise NotFound("document")
    with store.tx() as c:
        c.execute("DELETE FROM records WHERE org_id=? AND engagement_id=? AND doc_id=?", (org, eid, did))
        c.execute("DELETE FROM documents WHERE org_id=? AND engagement_id=? AND id=?", (org, eid, did))
    store.audit(org, sess["user"]["id"], "document_deleted", f"{eid}/{did}")


def document_file(sess, eid, did) -> tuple[str, bytes]:
    _eng(sess, eid)
    org = sess["org"]["id"]
    r = store.q1("SELECT meta, blob FROM documents WHERE org_id=? AND engagement_id=? AND id=?", org, eid, did)
    if not r:
        raise NotFound("document")
    meta = store.unseal(r["meta"], f"docmeta:{org}:{did}")
    store.audit(org, sess["user"]["id"], "document_viewed", f"{eid}/{did}")
    return meta["filename"], store.unseal(r["blob"], f"doc:{org}:{did}", raw=True)


def records(sess, eid) -> list[dict]:
    _eng(sess, eid)
    org = sess["org"]["id"]
    out = []
    to_pay = {d["id"] for d in documents(sess, eid) if d.get("to_pay")}
    for r in store.q("SELECT id, doc_id, data FROM records WHERE org_id=? AND engagement_id=? ORDER BY seq", org, eid):
        rid = r["id"].split(":", 1)[1]
        rec = store.unseal(r["data"], f"rec:{org}:{eid}:{rid}")
        if r["doc_id"] in to_pay:
            rec["to_pay"] = True
        out.append(rec)
    return out


# ---------------------------------------------------------------- analysis runs
def _ctx(sess, eid) -> dict:
    e = _eng(sess, eid)
    client = store.get_obj("clients", sess["org"]["id"], e["client_id"]) or {}
    prof = profile(sess)
    # Letters are written on behalf of the audited company, so the client's details are the sender.
    org = {"name": client.get("name") or prof.get("name"), "trn": client.get("trn"), "address": client.get("address"), "email": client.get("email")}
    return {"records": records(sess, eid), "documents": documents(sess, eid), "org": org, "client_name": client.get("name"),
            "name": e["name"], "ref": e["ref"], "period_start": e.get("period_start"), "period_end": e.get("period_end"),
            "signatory": prof.get("signatory") and (prof["signatory"] + (", " + prof["signatory_title"] if prof.get("signatory_title") else ""))}


# Heavy work (reading files, running the agents) is done one job at a time, and the memory it used is
# handed back afterwards. On a small server (512 MB) two big demos at once used to run it out of memory.
_HEAVY = threading.RLock()


def _release():
    import gc  # noqa: PLC0415
    gc.collect()
    try:
        import ctypes  # noqa: PLC0415
        ctypes.CDLL("libc.so.6").malloc_trim(0)
    except Exception:  # noqa: BLE001 - not glibc: nothing to hand back
        pass


def run_analysis(sess, eid, task: str = "all") -> dict:
    """Runs only what the person pressed: reconcile, VAT, audit, analyse, or all of it."""
    with _HEAVY:
        try:
            return _run_analysis(sess, eid, task)
        finally:
            _release()


def _run_analysis(sess, eid, task: str = "all") -> dict:
    need(sess, "run_analysis")
    if task not in agent.TASKS:
        raise ValueError("bad_task")
    ctx = _ctx(sess, eid)
    if not ctx["records"]:
        raise ValueError("no_records")
    ctx["lang"] = (sess.get("user") or {}).get("lang") or "en"  # the AI briefing and second opinions are written in it
    ctx["ai_later"] = True  # the rules answer now; the AI agents add their part in the background
    org = sess["org"]["id"]
    run = agent.analyse_engagement(ctx, task, latest_run_raw(org, eid))
    rid = store.new_id("x")
    created = time.time()
    store.put_obj("runs", org, rid, run, engagement_id=eid, created_at=created)
    store.audit(org, sess["user"]["id"], "task_" + task, eid, {"findings": run["summary"]["findings"], "checks_passed": run["summary"]["checks_passed"]})
    if (run.get("ai") or {}).get("pending"):
        threading.Thread(target=_ai_later, args=(org, eid, rid, created, run, ctx), daemon=True).start()
    return with_state(org, eid, run)


def _ai_later(org, eid, rid, created, run, ctx):
    """Background: the AI agents review the saved result. The run is updated only if nobody ran a newer check meanwhile."""
    import copy
    from . import agents
    try:
        new = copy.deepcopy(run)
        agents.add_ai(new, ctx)
    except Exception as ex:  # noqa: BLE001 - the rules result stands; the AI part is simply missing
        print(f"[ai] background review stopped: {ex}", flush=True)
        new = copy.deepcopy(run)
        new["ai"] = {"used": False, "on": True, "pending": False}
    latest = store.q1("SELECT id FROM runs WHERE org_id=? AND engagement_id=? ORDER BY created_at DESC LIMIT 1", org, eid)
    if latest and latest["id"] == rid:
        store.put_obj("runs", org, rid, new, engagement_id=eid, created_at=created)
    ctx.clear()  # the records are no longer needed: let their memory go
    del new
    _release()


def latest_run_raw(org, eid):
    r = store.q1("SELECT id, data FROM runs WHERE org_id=? AND engagement_id=? ORDER BY created_at DESC LIMIT 1", org, eid)
    return store.unseal(r["data"], f"runs:{org}:{r['id']}") if r else None


def with_state(org, eid, run):
    if not run:
        return None
    states = {r["finding_id"]: store.unseal(r["data"], f"fstate:{org}:{eid}:{r['finding_id']}")
              for r in store.q("SELECT finding_id, data FROM finding_state WHERE org_id=? AND engagement_id=?", org, eid)}
    for f in run["findings"]:
        st = states.get(f["id"])
        if st:
            f["status"] = st.get("status", f["status"])
            f["notes"] = st.get("notes", [])
            f["review"] = st.get("review", f["review"])
    return run


def latest_run(sess, eid):
    _eng(sess, eid)
    return with_state(sess["org"]["id"], eid, latest_run_raw(sess["org"]["id"], eid))


def update_finding(sess, eid, fid, data: dict) -> dict:
    need(sess, "edit_findings")
    _eng(sess, eid)
    org = sess["org"]["id"]
    row = store.q1("SELECT data FROM finding_state WHERE org_id=? AND engagement_id=? AND finding_id=?", org, eid, fid)
    st = store.unseal(row["data"], f"fstate:{org}:{eid}:{fid}") if row else {"notes": []}
    if data.get("status") in ("open", "investigating", "resolved", "dismissed"):
        st["status"] = data["status"]
    if data.get("review") in ("needs_review", "reviewed"):
        st["review"] = data["review"]
        st["reviewed_by"] = sess["user"]["name"]
    note = (data.get("note") or "").strip()[:2000]
    if note:
        st.setdefault("notes", []).append({"text": note, "by": sess["user"]["name"], "at": time.time()})
    store.run("INSERT OR REPLACE INTO finding_state(org_id, engagement_id, finding_id, data) VALUES(?,?,?,?)", org, eid, fid,
              store.seal(st, f"fstate:{org}:{eid}:{fid}"))
    store.audit(org, sess["user"]["id"], "finding_updated", f"{eid}/{fid}", {k: v for k, v in data.items() if k in ("status", "review")} | ({"note": True} if note else {}))
    return st


# ---------------------------------------------------------------- letters
def _finding(sess, eid, fid):
    run = latest_run(sess, eid)
    f = next((x for x in (run or {}).get("findings", []) if x["id"] == fid), None)
    if not f:
        raise NotFound("finding")
    return f


def create_letter(sess, eid, fid, lang) -> dict:
    need(sess, "draft_letters")
    ctx = _ctx(sess, eid)
    f = _finding(sess, eid, fid)
    L = letters.draft(f, lang, ctx["org"], ctx["ref"], ctx.get("signatory"))
    if L.get("error"):
        raise ValueError(L["error"])
    lid = store.new_id("l")
    L.update({"engagement": eid, "drafted_by": sess["user"]["id"], "drafted_by_name": sess["user"]["name"], "history": [{"at": time.time(), "by": sess["user"]["name"], "action": "drafted"}]})
    now = time.time()
    store.put_obj("letters", sess["org"]["id"], lid, L, engagement_id=eid, finding_id=fid, created_at=now, updated_at=now)
    store.audit(sess["org"]["id"], sess["user"]["id"], "letter_drafted", f"{eid}/{lid}", {"finding": fid, "lang": lang, "type": L["type"]})
    return {"id": lid, **L}


def list_letters(sess, eid) -> list[dict]:
    _eng(sess, eid)
    return store.list_obj("letters", sess["org"]["id"], "AND engagement_id=?", eid)


def get_letter(sess, eid, lid) -> dict:
    _eng(sess, eid)
    L = store.get_obj("letters", sess["org"]["id"], lid)
    if not L or L.get("engagement") != eid:
        raise NotFound("letter")
    L["id"] = lid
    return L


EDITABLE = ("subject", "paragraphs", "recipient", "sender", "signature", "deadline", "closing", "salutation")


def edit_letter(sess, eid, lid, data: dict) -> dict:
    need(sess, "draft_letters")
    L = get_letter(sess, eid, lid)
    if L["status"] == "approved":
        raise ValueError("letter_locked")
    for k in EDITABLE:
        if k in data:
            v = data[k]
            L[k] = [str(x)[:4000] for x in v][:30] if isinstance(v, list) else str(v)[:4000]
    # The amounts and references in the facts table are never editable: they come from the records.
    L["gaps"] = [g for g in L.get("gaps", []) if not (
        (g == "recipient_address" and not any("[" in s for s in L["recipient"][1:])) or
        (g == "recipient" and "[" not in L["recipient"][0]) or (g == "signatory" and "[" not in L["signature"][0]))]
    L.setdefault("history", []).append({"at": time.time(), "by": sess["user"]["name"], "action": "edited"})
    store.put_obj("letters", sess["org"]["id"], lid, L, engagement_id=eid, finding_id=L["finding"], created_at=time.time(), updated_at=time.time())
    store.audit(sess["org"]["id"], sess["user"]["id"], "letter_edited", f"{eid}/{lid}")
    return L


def approve_letter(sess, eid, lid) -> dict:
    need(sess, "approve_letters")
    L = get_letter(sess, eid, lid)
    solo = store.q1("SELECT COUNT(*) n FROM members WHERE org_id=?", sess["org"]["id"])["n"] == 1
    if L["drafted_by"] == sess["user"]["id"] and not solo:
        raise Denied("maker_checker")
    if any("[" in s for s in L["recipient"] + L["signature"] + L["sender"]):
        raise ValueError("letter_has_gaps")
    L["status"] = "approved"
    L["approved_by"] = sess["user"]["name"]
    L.setdefault("history", []).append({"at": time.time(), "by": sess["user"]["name"], "action": "approved"})
    store.put_obj("letters", sess["org"]["id"], lid, L, engagement_id=eid, finding_id=L["finding"], created_at=time.time(), updated_at=time.time())
    store.audit(sess["org"]["id"], sess["user"]["id"], "letter_approved", f"{eid}/{lid}")
    return L


def mark_sent(sess, eid, lid) -> dict:
    need(sess, "approve_letters")
    L = get_letter(sess, eid, lid)
    if L["status"] != "approved":
        raise ValueError("letter_not_approved")
    L["status"] = "sent"
    L.setdefault("history", []).append({"at": time.time(), "by": sess["user"]["name"], "action": "marked_sent"})
    store.put_obj("letters", sess["org"]["id"], lid, L, engagement_id=eid, finding_id=L["finding"], created_at=time.time(), updated_at=time.time())
    store.audit(sess["org"]["id"], sess["user"]["id"], "letter_marked_sent", f"{eid}/{lid}")
    return L


def letter_file(sess, eid, lid, fmt: str) -> tuple[str, str, bytes]:
    need(sess, "export")
    L = get_letter(sess, eid, lid)
    name = f"{L['ref'].replace('/', '-')}-{L['lang']}"
    store.audit(sess["org"]["id"], sess["user"]["id"], "letter_exported", f"{eid}/{lid}", {"format": fmt})
    if fmt == "docx":
        return name + ".docx", "application/vnd.openxmlformats-officedocument.wordprocessingml.document", reports.docx_letter(L)
    doc = reports.letter_html(L)
    if fmt == "pdf":
        pdf = reports.pdf_from_html(doc)
        if pdf:
            return name + ".pdf", "application/pdf", pdf
    return name + ".html", "text/html; charset=utf-8", doc.encode()


# ---------------------------------------------------------------- the agent
def ask(sess, eid, question: str, lang: str) -> dict:
    need(sess, "ask_agent")
    question = (question or "").strip()[:2000]
    if not question:
        raise ValueError("question_empty")
    ctx = _ctx(sess, eid)
    run = latest_run(sess, eid)
    org = sess["org"]["id"]
    hist = [store.unseal(r["data"], f"chat:{org}:{eid}") for r in store.q("SELECT data FROM chat WHERE org_id=? AND engagement_id=? ORDER BY id DESC LIMIT 6", org, eid)][::-1]
    ans = agent.answer(ctx, run, question, lang, hist)
    now = time.time()
    store.run("INSERT INTO chat(org_id, engagement_id, data, created_at) VALUES(?,?,?,?)", org, eid, store.seal({"role": "user", "text": question, "by": sess["user"]["name"], "at": now}, f"chat:{org}:{eid}"), now)
    store.run("INSERT INTO chat(org_id, engagement_id, data, created_at) VALUES(?,?,?,?)", org, eid, store.seal({"role": "assistant", **{k: v for k, v in ans.items() if k != "letter"}, "at": now}, f"chat:{org}:{eid}"), now)
    store.audit(org, sess["user"]["id"], "agent_asked", eid, {"chars": len(question)})
    if ans.get("letter") and auth.allowed(sess, "draft_letters"):
        f = ans["cites"][0]["finding"]
        ans["letter_id"] = create_letter(sess, eid, f, lang)["id"]
    ans.pop("letter", None)
    return ans


def chat_history(sess, eid) -> list[dict]:
    _eng(sess, eid)
    org = sess["org"]["id"]
    return [store.unseal(r["data"], f"chat:{org}:{eid}") for r in store.q("SELECT data FROM chat WHERE org_id=? AND engagement_id=? ORDER BY id", org, eid)]


# ---------------------------------------------------------------- exports
def workpapers(sess, eid, lang) -> tuple[str, bytes]:
    need(sess, "export")
    ctx = _ctx(sess, eid)
    run = latest_run(sess, eid)
    if not run:
        raise ValueError("no_run")
    store.audit(sess["org"]["id"], sess["user"]["id"], "workpapers_exported", eid, {"lang": lang})
    return f"{ctx['ref']}-workpapers-{lang}.xlsx", reports.xlsx_workpapers(ctx, run, lang)


def report(sess, eid, lang, fmt) -> tuple[str, str, bytes]:
    need(sess, "export")
    ctx = _ctx(sess, eid)
    run = latest_run(sess, eid)
    if not run:
        raise ValueError("no_run")
    doc = reports.report_html(ctx, run, lang)
    store.audit(sess["org"]["id"], sess["user"]["id"], "report_exported", eid, {"lang": lang, "format": fmt})
    if fmt == "pdf":
        pdf = reports.pdf_from_html(doc)
        if pdf:
            return f"{ctx['ref']}-audit-summary-{lang}.pdf", "application/pdf", pdf
    return f"{ctx['ref']}-audit-summary-{lang}.html", "text/html; charset=utf-8", doc.encode()


# ---------------------------------------------------------------- demo company
def load_demo(sess, lang) -> dict:
    """A fictional UAE company with a month of records, so anyone can see the agent work."""
    need(sess, "create_engagement")
    if not os.path.isdir(DEMO_DIR) or not os.listdir(DEMO_DIR):
        from demo import make_demo  # noqa: PLC0415
        make_demo.make()
    c = save_client(sess, {"name": "Rimal Trading LLC", "trn": "100111222300003", "address": "Office 1204, Bay Square, Business Bay, Dubai, UAE",
                           "emirate": "Dubai", "email": "finance@rimal-trading.example", "industry": t(lang, "demo.industry")})
    e = create_engagement(sess, {"client_id": c["id"], "name": t(lang, "demo.engagement"), "period_start": "2026-10-01", "period_end": "2026-10-31"})
    for fn in sorted(os.listdir(DEMO_DIR)):
        with open(os.path.join(DEMO_DIR, fn), "rb") as f:
            upload(sess, e["id"], fn, f.read())
    return e


def load_croydon(sess, lang) -> dict:
    """Real public data: Croydon Council's published payments for August (paid) and September,
    replayed as a payment run that has not been paid yet, then checked before paying."""
    with _HEAVY:
        try:
            return _load_croydon(sess, lang)
        finally:
            _release()


def _load_croydon(sess, lang) -> dict:
    need(sess, "create_engagement")
    files = sorted(f for f in os.listdir(CROYDON_DIR) if f.endswith(".csv")) if os.path.isdir(CROYDON_DIR) else []
    if len(files) < 2:
        raise NotFound("demo")
    c = save_client(sess, {"name": t(lang, "croydon.client"), "industry": t(lang, "croydon.industry")})
    e = create_engagement(sess, {"client_id": c["id"], "name": t(lang, "croydon.engagement"), "period_start": "2026-08-01", "period_end": "2026-09-30"})
    # August first (already paid), then the September run, which its file name marks "not paid yet".
    for fn in sorted(files, key=lambda f: "payment-run" in f):
        with open(os.path.join(CROYDON_DIR, fn), "rb") as f:
            data = f.read()
        from . import demo_cache  # read once when the image was built, if it was
        upload(sess, e["id"], fn, data, prepared=lambda did, fn=fn, data=data: demo_cache.load(fn, data, did))
    run_analysis(sess, e["id"], "pay")
    return e


def audit_log(sess, eid=None):
    need(sess, "view_audit_log")
    return {"entries": store.audit_list(sess["org"]["id"], 400, eid), "verify": store.audit_verify(sess["org"]["id"])}


def payload_json(obj) -> bytes:
    return json.dumps(obj, ensure_ascii=False, default=str).encode()
