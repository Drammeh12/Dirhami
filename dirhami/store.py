"""Storage: SQLite with every row scoped to one organisation, sensitive data encrypted
at rest with AES-256-GCM, and an audit trail where each entry is chained to the
previous one so that a changed or deleted entry can be detected.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import secrets
import sqlite3
import threading
import time
from contextlib import contextmanager

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

DATA_DIR = os.environ.get("DIRHAMI_DATA_DIR") or os.environ.get("BASHCLOUD_DISK_PATH") or os.path.join(os.getcwd(), "data")
_lock = threading.RLock()
_conn: sqlite3.Connection | None = None
_key: bytes | None = None

SCHEMA = """
CREATE TABLE IF NOT EXISTS users(id TEXT PRIMARY KEY, email TEXT UNIQUE NOT NULL, name TEXT NOT NULL, title TEXT, pw TEXT NOT NULL,
  lang TEXT NOT NULL DEFAULT 'en', created_at REAL NOT NULL, failed INTEGER NOT NULL DEFAULT 0, locked_until REAL NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS orgs(id TEXT PRIMARY KEY, name TEXT NOT NULL, kind TEXT NOT NULL DEFAULT 'firm', created_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS members(org_id TEXT NOT NULL, user_id TEXT NOT NULL, role TEXT NOT NULL, client_id TEXT, PRIMARY KEY(org_id, user_id));
CREATE TABLE IF NOT EXISTS sessions(token TEXT PRIMARY KEY, user_id TEXT NOT NULL, org_id TEXT NOT NULL, created_at REAL NOT NULL, seen_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS clients(id TEXT PRIMARY KEY, org_id TEXT NOT NULL, data BLOB NOT NULL, created_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS engagements(id TEXT PRIMARY KEY, org_id TEXT NOT NULL, client_id TEXT NOT NULL, data BLOB NOT NULL, created_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS documents(id TEXT PRIMARY KEY, org_id TEXT NOT NULL, engagement_id TEXT NOT NULL, meta BLOB NOT NULL, blob BLOB NOT NULL,
  sha256 TEXT NOT NULL, created_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS records(id TEXT PRIMARY KEY, org_id TEXT NOT NULL, engagement_id TEXT NOT NULL, doc_id TEXT NOT NULL, data BLOB NOT NULL, seq INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS runs(id TEXT PRIMARY KEY, org_id TEXT NOT NULL, engagement_id TEXT NOT NULL, data BLOB NOT NULL, created_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS finding_state(org_id TEXT NOT NULL, engagement_id TEXT NOT NULL, finding_id TEXT NOT NULL, data BLOB NOT NULL,
  PRIMARY KEY(org_id, engagement_id, finding_id));
CREATE TABLE IF NOT EXISTS letters(id TEXT PRIMARY KEY, org_id TEXT NOT NULL, engagement_id TEXT NOT NULL, finding_id TEXT NOT NULL, data BLOB NOT NULL,
  created_at REAL NOT NULL, updated_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS chat(id INTEGER PRIMARY KEY AUTOINCREMENT, org_id TEXT NOT NULL, engagement_id TEXT NOT NULL, data BLOB NOT NULL, created_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS audit(seq INTEGER PRIMARY KEY AUTOINCREMENT, org_id TEXT NOT NULL, at REAL NOT NULL, user_id TEXT, action TEXT NOT NULL,
  target TEXT, detail TEXT, prev TEXT NOT NULL, hash TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS invites(id TEXT PRIMARY KEY, token TEXT UNIQUE NOT NULL, org_id TEXT NOT NULL, email TEXT NOT NULL, role TEXT NOT NULL,
  client_id TEXT, invited_by TEXT NOT NULL, created_at REAL NOT NULL, expires_at REAL NOT NULL, used_at REAL);
CREATE TABLE IF NOT EXISTS settings(org_id TEXT NOT NULL, k TEXT NOT NULL, v BLOB NOT NULL, PRIMARY KEY(org_id, k));
CREATE INDEX IF NOT EXISTS i_rec ON records(org_id, engagement_id, seq);
CREATE INDEX IF NOT EXISTS i_doc ON documents(org_id, engagement_id);
CREATE INDEX IF NOT EXISTS i_eng ON engagements(org_id);
CREATE INDEX IF NOT EXISTS i_aud ON audit(org_id, seq);
"""


def _load_key() -> bytes:
    env = os.environ.get("DIRHAMI_DATA_KEY")
    if env:
        k = base64.b64decode(env)
        if len(k) != 32:
            raise SystemExit("DIRHAMI_DATA_KEY must be 32 bytes, base64-encoded")
        return k
    path = os.path.join(DATA_DIR, "master.key")
    if os.path.exists(path):
        return base64.b64decode(open(path).read().strip())
    k = AESGCM.generate_key(bit_length=256)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write(base64.b64encode(k).decode())
    return k


def init(data_dir: str | None = None):
    global _conn, _key, DATA_DIR
    if data_dir:
        DATA_DIR = data_dir
    os.makedirs(DATA_DIR, exist_ok=True)
    _key = _load_key()
    _conn = sqlite3.connect(os.path.join(DATA_DIR, "dirhami.db"), check_same_thread=False, isolation_level=None)
    _conn.row_factory = sqlite3.Row
    _conn.execute("PRAGMA journal_mode=WAL")
    _conn.execute("PRAGMA foreign_keys=ON")
    _conn.executescript(SCHEMA)


def key_is_from_env() -> bool:
    return bool(os.environ.get("DIRHAMI_DATA_KEY"))


@contextmanager
def tx():
    with _lock:
        _conn.execute("BEGIN IMMEDIATE")
        try:
            yield _conn
            _conn.execute("COMMIT")
        except Exception:
            _conn.execute("ROLLBACK")
            raise


def q(sql, *args):
    with _lock:
        return _conn.execute(sql, args).fetchall()


def q1(sql, *args):
    with _lock:
        return _conn.execute(sql, args).fetchone()


def run(sql, *args):
    with _lock:
        return _conn.execute(sql, args)


# ---------------------------------------------------------------- encryption
def seal(obj, aad: str) -> bytes:
    raw = obj if isinstance(obj, bytes) else json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode()
    nonce = secrets.token_bytes(12)
    return nonce + AESGCM(_key).encrypt(nonce, raw, aad.encode())


def unseal(blob: bytes, aad: str, raw=False):
    data = AESGCM(_key).decrypt(blob[:12], blob[12:], aad.encode())
    return data if raw else json.loads(data)


def new_id(prefix: str) -> str:
    return prefix + secrets.token_hex(8)


# ---------------------------------------------------------------- audit trail
def audit(org_id: str, user_id: str | None, action: str, target: str | None = None, detail: dict | None = None):
    with _lock:
        last = _conn.execute("SELECT hash FROM audit WHERE org_id=? ORDER BY seq DESC LIMIT 1", (org_id,)).fetchone()
        prev = last["hash"] if last else "0" * 64
        at = time.time()
        det = json.dumps(detail or {}, ensure_ascii=False, sort_keys=True)
        h = hashlib.sha256(f"{prev}|{org_id}|{at:.6f}|{user_id}|{action}|{target}|{det}".encode()).hexdigest()
        _conn.execute("INSERT INTO audit(org_id, at, user_id, action, target, detail, prev, hash) VALUES(?,?,?,?,?,?,?,?)",
                      (org_id, at, user_id, action, target, det, prev, h))


def audit_list(org_id: str, limit=500, target_prefix: str | None = None):
    rows = q("SELECT a.*, u.name AS who FROM audit a LEFT JOIN users u ON u.id=a.user_id WHERE a.org_id=? ORDER BY seq DESC LIMIT ?", org_id, limit)
    out = []
    for r in rows:
        if target_prefix and not (r["target"] or "").startswith(target_prefix):
            continue
        out.append({"seq": r["seq"], "at": r["at"], "who": r["who"], "action": r["action"], "target": r["target"], "detail": json.loads(r["detail"] or "{}")})
    return out


def audit_verify(org_id: str) -> dict:
    prev = "0" * 64
    n = 0
    for r in q("SELECT * FROM audit WHERE org_id=? ORDER BY seq", org_id):
        h = hashlib.sha256(f"{prev}|{r['org_id']}|{r['at']:.6f}|{r['user_id']}|{r['action']}|{r['target']}|{r['detail']}".encode()).hexdigest()
        if r["prev"] != prev or r["hash"] != h:
            return {"ok": False, "at": r["seq"], "checked": n}
        prev, n = h, n + 1
    return {"ok": True, "checked": n}


# ---------------------------------------------------------------- org-scoped objects
def put_obj(table: str, org_id: str, obj_id: str, data: dict, **cols):
    blob = seal(data, f"{table}:{org_id}:{obj_id}")
    names = ["id", "org_id", "data"] + list(cols)
    vals = [obj_id, org_id, blob] + list(cols.values())
    run(f"INSERT OR REPLACE INTO {table}({','.join(names)}) VALUES({','.join('?' * len(names))})", *vals)


def get_obj(table: str, org_id: str, obj_id: str) -> dict | None:
    r = q1(f"SELECT data FROM {table} WHERE org_id=? AND id=?", org_id, obj_id)
    return unseal(r["data"], f"{table}:{org_id}:{obj_id}") if r else None


def list_obj(table: str, org_id: str, where: str = "", *args) -> list[dict]:
    rows = q(f"SELECT id, data FROM {table} WHERE org_id=? {where} ORDER BY created_at DESC", org_id, *args)
    out = []
    for r in rows:
        d = unseal(r["data"], f"{table}:{org_id}:{r['id']}")
        d["id"] = r["id"]
        out.append(d)
    return out


def setting(org_id: str, k: str, default=None):
    r = q1("SELECT v FROM settings WHERE org_id=? AND k=?", org_id, k)
    return unseal(r["v"], f"settings:{org_id}:{k}") if r else default


def set_setting(org_id: str, k: str, v):
    run("INSERT OR REPLACE INTO settings(org_id, k, v) VALUES(?,?,?)", org_id, k, seal(v, f"settings:{org_id}:{k}"))
