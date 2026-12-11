"""Static export of the dashboard for GitHub Pages. Deterministic, no model.

Writes docs/: index.html (static mode), report.json, the shipped artifacts, and
one JSON file per message the report can open (every evidence, cadence, stall,
conflict, lead, anomaly and matched message, plus the undated ones). Quote
highlighting runs in the browser with the same rule as the server.
"""
from __future__ import annotations

import glob
import json
import os
import shutil
import sqlite3

STATIC = os.path.join(os.path.dirname(__file__), "static")


def referenced_ids(rep: dict) -> set[str]:
    ids: set[str] = set(rep.get("corpus", {}).get("undated_detail", {}))
    def add(items):
        ids.update(e["message_id"] for e in items or [])
    for o in rep.get("opportunities", []):
        ids.update(o.get("matched_message_ids", []))
        add(o.get("evidence")); add(o.get("stall_evidence")); add(o.get("conflicts"))
        add((o.get("cadence") or {}).get("evidence"))
    for lead in rep.get("leads", []):
        add(lead.get("evidence"))
    add(rep.get("anomalies"))
    return ids


def export(db_path: str, out_dir: str, corpus: str, docs: str) -> dict:
    rep = json.load(open(os.path.join(out_dir, "report.json"), encoding="utf-8"))
    if os.path.isdir(docs):
        shutil.rmtree(docs)
    os.makedirs(os.path.join(docs, "messages"))
    html = open(os.path.join(STATIC, "index.html"), encoding="utf-8").read()
    html = html.replace("<head>", "<head>\n<script>window.OA_STATIC = true;</script>", 1)
    open(os.path.join(docs, "index.html"), "w", encoding="utf-8").write(html)
    open(os.path.join(docs, ".nojekyll"), "w").close()
    json.dump(rep, open(os.path.join(docs, "report.json"), "w", encoding="utf-8"))
    art_out = os.path.join(docs, "artifacts")
    os.makedirs(art_out)
    for a in rep.get("artifacts", []):
        src = os.path.join(out_dir, "artifacts", f"{a}.md")
        if os.path.exists(src):
            shutil.copy(src, os.path.join(art_out, f"{a}.md"))
    con = sqlite3.connect(db_path)
    con.row_factory = sqlite3.Row
    written = 0
    for mid in sorted(referenced_ids(rep)):
        r = con.execute("SELECT * FROM messages WHERE id=?", (mid,)).fetchone()
        if not r:
            continue
        r = dict(r)
        raw = open(os.path.join(corpus, r["path"]), "rb").read().decode("latin-1")
        copies = [x[0] for x in con.execute(
            "SELECT id FROM messages WHERE canonical_id=? AND id!=? ORDER BY id", (r["canonical_id"], mid))]
        dest = os.path.join(docs, "messages", *mid.split("/")) + ".json"
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        json.dump({"id": mid, "path": "corpus/" + r["path"], "raw": raw, "body": r["body"],
                   "date_utc": r["date_utc"], "date_status": r["date_status"],
                   "canonical_id": r["canonical_id"], "copies": copies,
                   "subject": r["subject"], "sender": r["sender"]},
                  open(dest, "w", encoding="utf-8"), ensure_ascii=False)
        written += 1
    return {"messages": written, "artifacts": len(os.listdir(art_out))}
