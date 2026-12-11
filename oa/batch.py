"""Stage 2: cut the canonical messages into batches a subagent can read in one pass.

Batches are deterministic: same corpus -> same batches -> same content hashes.
A batch's results are stored under its hash, so a re-run skips finished work.

Messages stay together by mailbox and thread so an observer sees a conversation
whole. A message larger than the budget is split into numbered parts, each in
its own batch: every byte is still read, nothing is sampled.
"""
from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import textwrap

MAX_CHARS = 180_000   # ~45k tokens of mail, leaves room for instructions + output
MAX_LINES = 3_600     # observer reads in two Read calls of <=2,000 lines each
WRAP = 1_500          # Read truncates lines over 2,000 chars; wrap at spaces only
HEADER = "=== MESSAGE {id}{part} ===\nDate: {date}\nFrom: {sender}\nTo: {rcpt}\nSubject: {subject}\n\n"
FOOTER = "\n=== END {id}{part} ===\n\n"


def _wrap(body: str) -> str:
    """Wrap only over-long lines, and only at whitespace, so a verbatim quote
    still matches after the validator collapses whitespace."""
    out = []
    for line in body.split("\n"):
        if len(line) <= WRAP:
            out.append(line)
        else:
            out += textwrap.wrap(line, WRAP, break_long_words=False,
                                 break_on_hyphens=False, drop_whitespace=True) or [""]
    return "\n".join(out)


def _render(m: dict, body: str, part: str = "") -> str:
    rcpt = m["recipients"] or ""
    if len(rcpt) > 300:
        n = rcpt.count(",") + 1
        rcpt = rcpt[:300] + f"... ({n} recipients)"
    return HEADER.format(
        id=m["id"], part=part, date=m["date_utc"] or f"UNDATED ({m['date_status']})",
        sender=m["sender"], rcpt=rcpt, subject=m["subject"],
    ) + body + FOOTER.format(id=m["id"], part=part)


def _split_body(body: str, max_chars: int, max_lines: int) -> list[str]:
    parts, cur, cur_len = [], [], 0
    for line in body.split("\n"):
        if cur and (cur_len + len(line) + 1 > max_chars or len(cur) >= max_lines):
            parts.append("\n".join(cur))
            cur, cur_len = [], 0
        cur.append(line)
        cur_len += len(line) + 1
    if cur:
        parts.append("\n".join(cur))
    return parts


def blocks(con: sqlite3.Connection, max_chars: int, max_lines: int) -> list[tuple[str, str]]:
    """(message id, rendered text) in stable order; oversize messages become several blocks."""
    con.row_factory = sqlite3.Row
    rows = con.execute(
        "SELECT * FROM messages WHERE id = canonical_id "
        "ORDER BY mailbox, thread_key, COALESCE(date_utc, '9999'), id"
    ).fetchall()
    out = []
    budget_c, budget_l = max_chars - 600, max_lines - 12
    for r in rows:
        m = dict(r)
        m["body"] = _wrap(m["body"])
        text = _render(m, m["body"])
        if len(text) <= max_chars and text.count("\n") <= max_lines:
            out.append((m["id"], text))
            continue
        pieces = _split_body(m["body"], budget_c, budget_l)
        for i, p in enumerate(pieces, 1):
            out.append((m["id"], _render(m, p, f" (part {i}/{len(pieces)})")))
    return out


def make_batches(db_path: str, out_dir: str, max_chars: int = MAX_CHARS,
                 max_lines: int = MAX_LINES) -> dict:
    con = sqlite3.connect(db_path)
    bl = blocks(con, max_chars, max_lines)
    con.close()
    batches, cur, cur_c, cur_l = [], [], 0, 0
    for mid, text in bl:
        c, l = len(text), text.count("\n")
        if cur and (cur_c + c > max_chars or cur_l + l > max_lines):
            batches.append(cur)
            cur, cur_c, cur_l = [], 0, 0
        cur.append((mid, text))
        cur_c += c
        cur_l += l
    if cur:
        batches.append(cur)

    os.makedirs(out_dir, exist_ok=True)
    manifest = []
    keep = set()
    for i, b in enumerate(batches, 1):
        text = "".join(t for _, t in b)
        h = hashlib.sha256(text.encode()).hexdigest()[:16]
        name = f"batch_{i:03d}_{h}.txt"
        keep.add(name)
        path = os.path.join(out_dir, name)
        if not os.path.exists(path):
            with open(path, "w", encoding="utf-8") as f:
                f.write(text)
        manifest.append({
            "batch": name, "hash": h, "chars": len(text), "lines": text.count("\n"),
            "message_ids": sorted({mid for mid, _ in b}),
        })
    for stale in os.listdir(out_dir):
        if stale.startswith("batch_") and stale not in keep:
            os.remove(os.path.join(out_dir, stale))
    with open(os.path.join(out_dir, "manifest.json"), "w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=1)
    covered = {m for b in manifest for m in b["message_ids"]}
    return {"batches": len(manifest), "messages_covered": len(covered)}


def pending(batch_dir: str, obs_dir: str) -> list[dict]:
    """Batches that have no validated observation file yet (the resume point)."""
    manifest = json.load(open(os.path.join(batch_dir, "manifest.json"), encoding="utf-8"))
    done = set(os.listdir(obs_dir)) if os.path.isdir(obs_dir) else set()
    return [b for b in manifest if f"{b['hash']}.json" not in done]
