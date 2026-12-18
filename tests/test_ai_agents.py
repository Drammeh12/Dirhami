"""The agents' AI steps: used when a model answers, checked, and skipped cleanly when none does.
A small fake model server stands in for Gemini (which fails here) and Groq (which answers)."""
import json
import os
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer

from dirhami import agent, ai, llm

CALLS = []


class Fake(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):  # /models
        body = json.dumps({"data": [{"id": "llama-3.1-8b-instant"}, {"id": "llama-3.3-70b-versatile"}]}).encode()
        self.send_response(200); self.send_header("content-type", "application/json"); self.end_headers(); self.wfile.write(body)

    def do_POST(self):
        n = int(self.headers.get("content-length") or 0)
        req = json.loads(self.rfile.read(n))
        if self.path.startswith("/broken"):
            CALLS.append(("broken", req.get("model")))
            self.send_response(429); self.end_headers(); return
        CALLS.append(("ok", req.get("model")))
        system = req["messages"][0]["content"]
        user = json.loads(req["messages"][1]["content"])
        if "Orchestrator" in system:
            out = {"why": "Only a payments register was uploaded, so the Discrepancy agent looks for repeats and the Verifier checks them."}
        elif "Verifier" in system:
            inv = ", ".join(user["facts"].get("invoice_numbers") or []) if isinstance(user["facts"].get("invoice_numbers"), list) else user["facts"].get("invoice_numbers")
            out = {"opinion": "unsure", "reason": f"Same supplier and amount {user['amount']}, but {inv} may be a replacement invoice."}
            if os.environ.get("FAKE_INVENT"):
                out["reason"] = "The supplier was paid 99999.99 twice."
        else:
            out = {"text": "Look at the held payment first. The rest were cleared with reasons. A person must confirm with the supplier."}
        body = json.dumps({"choices": [{"message": {"content": json.dumps(out)}}]}).encode()
        self.send_response(200); self.send_header("content-type", "application/json"); self.end_headers(); self.wfile.write(body)


_CTX = None


def payments_ctx():
    """Croydon's real August payments (paid) and September run (not paid yet), as in the demo."""
    global _CTX
    if _CTX is None:
        from dirhami import ingest
        here = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "demo", "croydon")
        recs = []
        for fn in sorted(os.listdir(here)):
            if not fn.endswith(".csv"):
                continue
            to_pay = "payment-run" in fn
            with open(os.path.join(here, fn), "rb") as fh:
                d = ingest.ingest(fn, fh.read(), fn[:8])
            for i, r in enumerate(d["records"]):
                r["id"], r["doc_name"] = f"{'s' if to_pay else 'a'}{i}", fn
                if to_pay:
                    r["to_pay"] = True
                recs.append(r)
        _CTX = recs
    return {"records": [dict(r) for r in _CTX], "documents": [{"id": "d", "kinds": ["payments"]}], "org": {}, "period_end": "2026-09-30", "lang": "en"}


class AiAgents(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = HTTPServer(("127.0.0.1", 0), Fake)
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
        base = f"http://127.0.0.1:{cls.srv.server_port}"
        cls.env = {"GEMINI_API_KEY": "x", "DIRHAMI_GEMINI_BASE_URL": base + "/broken", "GROQ_API_KEY": "y", "DIRHAMI_GROQ_BASE_URL": base}

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()

    def setUp(self):
        CALLS.clear(); llm._models_cache.clear()
        self.saved = {k: os.environ.get(k) for k in [*self.env, "FAKE_INVENT", "DIRHAMI_AI_AGENTS"]}
        os.environ.update(self.env)

    def tearDown(self):
        for k, v in self.saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v

    def test_falls_back_to_the_second_provider_and_marks_ai_steps(self):
        run = agent.analyse_engagement(payments_ctx(), "pay")
        self.assertIn(("broken", "gemini-2.5-flash"), CALLS)          # Gemini tried first, refused
        self.assertTrue(any(c == ("ok", "llama-3.3-70b-versatile") for c in CALLS))  # Groq answered, model picked from its list
        steps = {s["tool"]: s for s in run["trace"] if s.get("by")}
        self.assertEqual(set(steps), {"ai_plan", "ai_review", "ai_briefing"})
        self.assertTrue(steps["ai_plan"]["by"].startswith("Groq"))
        held = [f for f in run["findings"] if f.get("ai_review")]
        self.assertEqual(held[0]["ai_review"]["opinion"], "unsure")
        self.assertEqual(held[0]["amount_aed"], "14640.00")  # the AI never changes an amount
        self.assertTrue(run["briefing"]["text"].startswith("Look at the held payment"))

    def test_an_invented_figure_throws_the_answer_away(self):
        os.environ["FAKE_INVENT"] = "1"
        run = agent.analyse_engagement(payments_ctx(), "pay")
        self.assertFalse(any(f.get("ai_review") for f in run["findings"]))

    def test_no_model_or_switched_off_means_rules_only(self):
        os.environ["DIRHAMI_AI_AGENTS"] = "off"
        run = agent.analyse_engagement(payments_ctx(), "pay")
        self.assertFalse(any(s.get("by") for s in run["trace"]))
        self.assertIsNone(run["briefing"])
        self.assertEqual(CALLS, [])


if __name__ == "__main__":
    unittest.main()
