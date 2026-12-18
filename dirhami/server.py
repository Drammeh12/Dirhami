"""HTTP server: the public website, the application and its JSON API, in one process
with no framework. Run:  python3 -m dirhami.server  (PORT, default 8080)."""
from __future__ import annotations

import json
import mimetypes
mimetypes.add_type("application/manifest+json", ".webmanifest")
import os
import re
import sys
import time
import traceback
import urllib.parse
from http import cookies
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from . import VERSION, auth, llm, service as svc, store
from .i18n import LANGS

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WEB = os.path.join(ROOT, "web")
COOKIE = "dh_s"
PAGES = {"/", "/about", "/features", "/how-it-works", "/security", "/faq", "/contact", "/privacy", "/terms", "/signin", "/register", "/app"}
CSP = ("default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data: blob:; font-src 'self'; connect-src 'self'; "
       "object-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
PRINT_CSP = "default-src 'none'; style-src 'unsafe-inline'; font-src 'self'; img-src 'self'; frame-ancestors 'none'; base-uri 'none'"
MAX_JSON = 1_000_000
_hits: dict = {}


def limited(key: str, n: int, per: float) -> bool:
    now = time.time()
    q = [t for t in _hits.get(key, []) if now - t < per]
    q.append(now)
    _hits[key] = q
    return len(q) > n


class H(BaseHTTPRequestHandler):
    server_version = "Dirhami"
    sys_version = ""

    def log_message(self, fmt, *args):
        if os.environ.get("DIRHAMI_LOG"):
            super().log_message(fmt, *args)

    # ------------------------------------------------------------ plumbing
    def _headers(self, status, ctype, length, extra=None):
        extra = dict(extra or {})
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(length))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Content-Security-Policy", (extra or {}).pop("X-CSP", None) or CSP)
        self.send_header("Permissions-Policy", "camera=(), microphone=(), geolocation=(), payment=()")
        self.send_header("Cross-Origin-Opener-Policy", "same-origin")
        if self._https():
            self.send_header("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()

    def _https(self):
        return self.headers.get("X-Forwarded-Proto", "").lower() == "https" or os.environ.get("DIRHAMI_HTTPS") == "1"

    def send(self, status, body: bytes, ctype="application/json; charset=utf-8", extra=None):
        h = {"Cache-Control": "no-store"} if ctype.startswith("application/json") else {}
        h.update(extra or {})
        self._headers(status, ctype, len(body), h)
        if self.command != "HEAD":
            self.wfile.write(body)

    def json(self, status, obj, extra=None):
        self.send(status, svc.payload_json(obj), extra=extra)

    def err(self, status, code, detail=None):
        self.json(status, {"error": code, **({"detail": detail} if detail else {})})

    def token(self):
        c = cookies.SimpleCookie(self.headers.get("Cookie", ""))
        return c[COOKIE].value if COOKIE in c else None

    def set_cookie(self, value, max_age):
        secure = "; Secure" if self._https() else ""
        return {"Set-Cookie": f"{COOKIE}={value}; Path=/; HttpOnly; SameSite=Strict; Max-Age={max_age}{secure}"}

    def body(self, limit=MAX_JSON) -> bytes:
        n = int(self.headers.get("Content-Length") or 0)
        if n > limit:
            raise OverflowError()
        return self.rfile.read(n) if n else b""

    def data(self) -> dict:
        raw = self.body()
        try:
            d = json.loads(raw or b"{}")
        except json.JSONDecodeError as e:
            raise ValueError("bad_json") from e
        if not isinstance(d, dict):
            raise ValueError("bad_json")
        return d

    def ip(self):
        return (self.headers.get("X-Forwarded-For", "").split(",")[0].strip() if os.environ.get("DIRHAMI_TRUST_PROXY", "1") == "1" else "") or self.client_address[0]

    # ------------------------------------------------------------ static files
    def static(self, path):
        if path in PAGES or path.startswith("/app/") or re.fullmatch(r"/invite/[A-Za-z0-9_-]{10,64}", path):
            path = "/index.html"
        full = os.path.realpath(os.path.join(WEB, path.lstrip("/")))
        if not full.startswith(os.path.realpath(WEB) + os.sep) or not os.path.isfile(full):
            return self.send(404, b"Not found", "text/plain; charset=utf-8")
        ctype = mimetypes.guess_type(full)[0] or "application/octet-stream"
        if ctype.startswith("text/") or ctype in ("application/javascript", "application/json", "image/svg+xml"):
            ctype += "; charset=utf-8"
        size = os.path.getsize(full)
        rng = self.headers.get("Range", "")
        m = re.fullmatch(r"bytes=(\d*)-(\d*)", rng.strip()) if rng else None
        if m and (m.group(1) or m.group(2)):
            # Videos: browsers (Safari above all) ask for byte ranges to play and seek.
            a, b = m.group(1), m.group(2)
            start, end = (int(a), min(int(b) if b else size - 1, size - 1)) if a else (max(0, size - int(b)), size - 1)
            if start > end or start >= size:
                return self.send(416, b"", "text/plain", {"Content-Range": f"bytes */{size}"})
            with open(full, "rb") as f:
                f.seek(start)
                data = f.read(end - start + 1)
            return self.send(206, data, ctype, {"Content-Range": f"bytes {start}-{end}/{size}", "Accept-Ranges": "bytes", "Cache-Control": "public, max-age=86400"})
        with open(full, "rb") as f:
            data = f.read()
        cache = "public, max-age=604800, immutable" if path.startswith(("/fonts/", "/img/")) else "public, max-age=86400" if path.startswith("/media/") else "no-cache"
        self.send(200, data, ctype, {"Cache-Control": cache, "Accept-Ranges": "bytes"})

    # ------------------------------------------------------------ routing
    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        self.route("GET")

    def do_POST(self):
        self.route("POST")

    def do_PUT(self):
        self.route("PUT")

    def do_DELETE(self):
        self.route("DELETE")

    def route(self, method):
        u = urllib.parse.urlparse(self.path)
        path, qs = u.path, urllib.parse.parse_qs(u.query)
        try:
            if not path.startswith("/api/"):
                if method not in ("GET",):
                    return self.err(405, "method")
                if path == "/health":
                    return self.json(200, {"ok": True, "version": VERSION})
                return self.static(path)
            if method != "GET":
                # Same-site requests only: a custom header cannot be sent cross-site without CORS, which we never allow.
                if self.headers.get("X-Dirhami") != "1":
                    return self.err(403, "csrf")
                origin = self.headers.get("Origin")
                host = self.headers.get("X-Forwarded-Host") or self.headers.get("Host")
                if origin and urllib.parse.urlparse(origin).netloc != host:
                    return self.err(403, "csrf")
            return self.api(method, path, qs)
        except svc.Denied as e:
            return self.err(403, "forbidden", str(e))
        except svc.NotFound as e:
            return self.err(404, "not_found", str(e))
        except PermissionError as e:
            return self.err(401, str(e))
        except OverflowError:
            self.close_connection = True
            return self.err(413, "too_large")
        except ValueError as e:
            return self.err(400, str(e))
        except Exception:  # noqa: BLE001
            traceback.print_exc()
            return self.err(500, "server_error")

    def api(self, method, path, qs):
        lang = (qs.get("lang") or [""])[0]
        if path == "/api/info" and method == "GET":
            return self.json(200, {"version": VERSION, "model": llm.available(), "languages": LANGS})
        if path == "/api/register" and method == "POST":
            if limited("reg:" + self.ip(), 10, 3600):
                return self.err(429, "rate_limited")
            d = self.data()
            r = auth.register(d.get("email", ""), d.get("password", ""), d.get("name", ""), d.get("org", ""), d.get("lang", "en"), d.get("kind", "firm"))
            token, _ = auth.login(d["email"], d["password"])
            return self.json(200, {"ok": True, **r}, self.set_cookie(token, auth.ABSOLUTE))
        if path == "/api/login" and method == "POST":
            if limited("login:" + self.ip(), 20, 900):
                return self.err(429, "rate_limited")
            d = self.data()
            token, _ = auth.login(d.get("email", ""), d.get("password", ""))
            return self.json(200, {"ok": True}, self.set_cookie(token, auth.ABSOLUTE))
        if path.startswith("/api/invite/"):
            # Public: anyone holding the one-time link. The token itself is the secret.
            parts = path[len("/api/invite/"):].split("/")
            if limited("inv:" + self.ip(), 40, 900):
                return self.err(429, "rate_limited")
            if len(parts) == 1 and method == "GET":
                return self.json(200, svc.invite_info(parts[0]))
            if len(parts) == 2 and parts[1] == "accept" and method == "POST":
                d = self.data()
                uid, org = svc.accept_invite(parts[0], d.get("name", ""), d.get("password", ""))
                return self.json(200, {"ok": True}, self.set_cookie(auth.start_session(uid, org), auth.ABSOLUTE))
        if path == "/api/logout" and method == "POST":
            auth.logout(self.token())
            return self.json(200, {"ok": True}, self.set_cookie("", 0))
        sess = auth.session(self.token())
        if not sess:
            return self.err(401, "signed_out")
        lang = lang if lang in LANGS else sess["user"]["lang"]
        p = path[len("/api/"):].split("/")
        n = len(p)
        if p == ["me"] and method == "GET":
            return self.json(200, {**sess, "profile": svc.profile(sess), "setup": store.setting(sess["org"]["id"], "setup", None),
                                   "model": llm.available(), "ai": llm.describe(), "data_key_external": store.key_is_from_env(),
                                   "orgs": auth.orgs_of(sess["user"]["id"])})
        if p == ["me", "org"] and method == "PUT":
            auth.switch_org(self.token(), sess["user"]["id"], self.data().get("org_id", ""))
            return self.json(200, {"ok": True})
        if p == ["setup"] and method == "POST":
            return self.json(200, svc.setup(sess, self.data()))
        if p == ["me", "language"] and method == "PUT":
            svc.set_language(sess, self.data().get("lang"))
            return self.json(200, {"ok": True})
        if p == ["profile"] and method == "PUT":
            return self.json(200, svc.set_profile(sess, self.data()))
        if p == ["members"]:
            if method == "GET":
                return self.json(200, svc.members(sess))
            d = self.data()
            return self.json(200, svc.add_member(sess, d.get("email", ""), d.get("name", ""), d.get("role", ""), d.get("password", ""), d.get("client_id")))
        if n == 2 and p[0] == "members" and method in ("PUT", "DELETE"):
            if method == "DELETE":
                return self.json(200, svc.remove_member(sess, p[1]))
            d = self.data()
            return self.json(200, svc.set_member_role(sess, p[1], d.get("role", ""), d.get("client_id")))
        if p == ["invites"]:
            if method == "GET":
                return self.json(200, svc.invites(sess))
            d = self.data()
            return self.json(200, svc.create_invite(sess, d.get("email", ""), d.get("role", ""), d.get("client_id")))
        if n == 2 and p[0] == "invites" and method == "DELETE":
            return self.json(200, svc.cancel_invite(sess, p[1]))
        if p == ["clients"]:
            return self.json(200, svc.clients(sess) if method == "GET" else svc.save_client(sess, self.data()))
        if n == 2 and p[0] == "clients" and method == "PUT":
            return self.json(200, svc.save_client(sess, self.data(), p[1]))
        if p == ["engagements"]:
            return self.json(200, svc.engagements(sess) if method == "GET" else svc.create_engagement(sess, self.data()))
        if p == ["demo"] and method == "POST":
            return self.json(200, svc.load_demo(sess, lang))
        if p == ["demo", "croydon"] and method == "POST":
            return self.json(200, svc.load_croydon(sess, lang))
        if p == ["ai", "test"] and method == "POST":
            if not auth.allowed(sess, "manage_org"):
                return self.json(403, {"error": "forbidden"})
            return self.json(200, {"providers": llm.test_each()})
        if p == ["audit"] and method == "GET":
            return self.json(200, svc.audit_log(sess))
        if n >= 2 and p[0] == "engagements":
            eid = p[1]
            rest = p[2:]
            if not rest and method == "GET":
                return self.json(200, svc.engagement(sess, eid))
            if rest == ["documents"] and method == "POST":
                name = urllib.parse.unquote(self.headers.get("X-Filename", ""))
                if limited("up:" + sess["user"]["id"], 60, 600):
                    return self.err(429, "rate_limited")
                return self.json(200, svc.upload(sess, eid, name, self.body(svc.ingest.MAX_BYTES + 1)))
            if len(rest) == 2 and rest[0] == "documents" and method == "PUT":
                return self.json(200, svc.set_to_pay(sess, eid, rest[1], bool(self.data().get("to_pay"))))
            if len(rest) == 2 and rest[0] == "documents" and method == "DELETE":
                svc.delete_document(sess, eid, rest[1])
                return self.json(200, {"ok": True})
            if len(rest) == 3 and rest[0] == "documents" and rest[2] == "file" and method == "GET":
                name, data = svc.document_file(sess, eid, rest[1])
                ctype = mimetypes.guess_type(name)[0] or "application/octet-stream"
                return self.send(200, data, ctype, {"Content-Disposition": f"attachment; filename*=UTF-8''{urllib.parse.quote(name)}", "Cache-Control": "no-store"})
            if rest == ["records"] and method == "GET":
                return self.json(200, svc.records(sess, eid))
            if rest == ["run"]:
                return self.json(200, svc.run_analysis(sess, eid, self.data().get("task", "all")) if method == "POST" else svc.latest_run(sess, eid))
            if len(rest) == 2 and rest[0] == "findings" and method == "PUT":
                return self.json(200, svc.update_finding(sess, eid, rest[1], self.data()))
            if rest == ["letters"]:
                if method == "GET":
                    return self.json(200, svc.list_letters(sess, eid))
                d = self.data()
                return self.json(200, svc.create_letter(sess, eid, d.get("finding", ""), d.get("lang") if d.get("lang") in LANGS else lang))
            if len(rest) >= 2 and rest[0] == "letters":
                lid = rest[1]
                if len(rest) == 2:
                    return self.json(200, svc.get_letter(sess, eid, lid) if method == "GET" else svc.edit_letter(sess, eid, lid, self.data()))
                if rest[2] == "approve" and method == "POST":
                    return self.json(200, svc.approve_letter(sess, eid, lid))
                if rest[2] == "sent" and method == "POST":
                    return self.json(200, svc.mark_sent(sess, eid, lid))
                if rest[2] in ("docx", "pdf", "html") and method == "GET":
                    name, ctype, data = svc.letter_file(sess, eid, lid, rest[2])
                    disp = "inline" if rest[2] == "html" else "attachment"
                    return self.send(200, data, ctype, {"Content-Disposition": f"{disp}; filename*=UTF-8''{urllib.parse.quote(name)}", "Cache-Control": "no-store", "X-CSP": PRINT_CSP})
            if rest == ["ask"] and method == "POST":
                if limited("ask:" + sess["user"]["id"], 40, 300):
                    return self.err(429, "rate_limited")
                d = self.data()
                return self.json(200, svc.ask(sess, eid, d.get("question", ""), d.get("lang") if d.get("lang") in LANGS else lang))
            if rest == ["chat"] and method == "GET":
                return self.json(200, svc.chat_history(sess, eid))
            if rest == ["workpapers.xlsx"] and method == "GET":
                name, data = svc.workpapers(sess, eid, lang)
                return self.send(200, data, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                                 {"Content-Disposition": f"attachment; filename*=UTF-8''{urllib.parse.quote(name)}", "Cache-Control": "no-store"})
            if len(rest) == 1 and rest[0] in ("report.pdf", "report.html") and method == "GET":
                name, ctype, data = svc.report(sess, eid, lang, rest[0].split(".")[1])
                disp = "inline" if name.endswith(".html") else "attachment"
                return self.send(200, data, ctype, {"Content-Disposition": f"{disp}; filename*=UTF-8''{urllib.parse.quote(name)}", "Cache-Control": "no-store", "X-CSP": PRINT_CSP})
            if rest == ["audit"] and method == "GET":
                return self.json(200, svc.audit_log(sess, eid))
        return self.err(404, "not_found")


def main():
    store.init()
    port = int(os.environ.get("PORT", "8080"))
    srv = ThreadingHTTPServer(("0.0.0.0", port), H)
    srv.daemon_threads = True
    print(f"Dirhami {VERSION} on http://localhost:{port}  (data: {store.DATA_DIR}, model: {'on' if llm.available() else 'off'})", flush=True)
    if not (os.environ.get("DIRHAMI_DATA_DIR") or os.environ.get("BASHCLOUD_DISK_PATH")):
        # Without a disk, every redeploy starts with an empty database: accounts, files and letters are lost,
        # and people who signed up before are told their email and password do not match.
        print("WARNING: no persistent disk is set (DIRHAMI_DATA_DIR or BASHCLOUD_DISK_PATH). "
              "Accounts and files will be lost on the next deploy. Attach a disk and point DIRHAMI_DATA_DIR at it.", flush=True)
    if not os.environ.get("DIRHAMI_DATA_KEY"):
        print("NOTE: DIRHAMI_DATA_KEY is not set, so the encryption key is kept in the data folder.", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    sys.exit(main())
