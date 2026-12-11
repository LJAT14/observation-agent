"""Local dashboard server. Standard library only, binds 127.0.0.1.

GET /                         dashboard
GET /api/report               output/report.json
GET /api/message?id=&q=       the raw file as stored on disk, plus the character
                              spans of quote q inside it (found deterministically,
                              tolerant only of whitespace and '>' reply markers)
GET /api/artifact?id=         a drafted artifact (markdown)
"""
from __future__ import annotations

import json
import os
import re
import sqlite3
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

STATIC = os.path.join(os.path.dirname(__file__), "static")
SAFE_ID = re.compile(r"^[A-Za-z0-9_.\-/]+$")


def quote_spans(text: str, quote: str) -> list[list[int]]:
    words = quote.split()
    if not words:
        return []
    sep = r"(?:\s+(?:>[ \t]?)*\s*)"
    pat = re.compile(sep.join(re.escape(w) for w in words))
    return [[m.start(), m.end()] for m in pat.finditer(text)]


class App:
    def __init__(self, db: str, out: str, corpus: str):
        self.db, self.out, self.corpus = db, out, corpus

    def report(self) -> dict:
        return json.load(open(os.path.join(self.out, "report.json"), encoding="utf-8"))

    def message(self, mid: str, q: str) -> dict | None:
        con = sqlite3.connect(self.db)
        con.row_factory = sqlite3.Row
        row = con.execute("SELECT * FROM messages WHERE id=?", (mid,)).fetchone()
        if not row:
            return None
        r = dict(row)
        raw = open(os.path.join(self.corpus, r["path"]), "rb").read().decode("latin-1")
        spans = quote_spans(raw, q) if q else []
        if q and not spans:  # quoted-printable files: fall back to the decoded body
            spans_body = quote_spans(r["body"], q)
        else:
            spans_body = []
        copies = [x[0] for x in con.execute(
            "SELECT id FROM messages WHERE canonical_id=? AND id!=? ORDER BY id",
            (r["canonical_id"], mid))]
        return {"id": mid, "path": "corpus/" + r["path"], "raw": raw, "spans": spans,
                "body": r["body"], "body_spans": spans_body, "date_utc": r["date_utc"],
                "date_status": r["date_status"], "canonical_id": r["canonical_id"],
                "copies": copies, "subject": r["subject"], "sender": r["sender"]}

    def artifact(self, aid: str) -> str | None:
        if aid not in self.report().get("artifacts", []):
            return None
        return open(os.path.join(self.out, "artifacts", f"{aid}.md"), encoding="utf-8").read()


def make_handler(app: App):
    class H(BaseHTTPRequestHandler):
        def _send(self, code, body, ctype="application/json"):
            data = body if isinstance(body, bytes) else body.encode()
            self.send_response(code)
            self.send_header("Content-Type", ctype + "; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *a):
            pass

        def do_GET(self):
            u = urlparse(self.path)
            qs = {k: v[0] for k, v in parse_qs(u.query).items()}
            try:
                if u.path in ("/", "/index.html"):
                    return self._send(200, open(os.path.join(STATIC, "index.html"), "rb").read(),
                                      "text/html")
                if u.path == "/api/report":
                    return self._send(200, json.dumps(app.report()))
                if u.path == "/api/message":
                    mid = qs.get("id", "")
                    if not SAFE_ID.match(mid) or ".." in mid:
                        return self._send(400, '{"error":"bad id"}')
                    m = app.message(mid, qs.get("q", ""))
                    return self._send(200, json.dumps(m)) if m else self._send(404, '{"error":"not found"}')
                if u.path == "/api/artifact":
                    aid = qs.get("id", "")
                    if not SAFE_ID.match(aid) or "/" in aid:
                        return self._send(400, '{"error":"bad id"}')
                    a = app.artifact(aid)
                    return self._send(200, a, "text/markdown") if a is not None else self._send(404, "not found", "text/plain")
                return self._send(404, '{"error":"not found"}')
            except FileNotFoundError:
                return self._send(503, '{"error":"no report yet: run the pipeline first"}')
    return H


def serve(db: str, out: str, port: int, corpus: str) -> None:
    srv = ThreadingHTTPServer(("127.0.0.1", port), make_handler(App(db, out, corpus)))
    print(f"Dashboard: http://127.0.0.1:{port}")
    srv.serve_forever()
