"""Stage 1: read every file in the corpus into SQLite. Deterministic, no model.

Message IDs are the file's path relative to the corpus root without the trailing
dot (e.g. ``farmer-d/logistics/880``), so a reviewer can open the raw file directly.

Date policy
  * Parsed with email.utils. Anything that does not parse, or falls outside
    PLAUSIBLE_YEARS, is stored as undated (date_utc NULL) with date_status
    explaining why. The raw header is always kept.

Duplicate policy
  * Two files are the same message if they share a Message-ID, OR they share
    sender + normalised subject + normalised body (copies of one mail filed in
    two folders sometimes carry different Message-IDs and shifted timestamps).
  * The first path in sorted order is canonical; every other copy points at it
    via canonical_id. Counting always uses canonical messages only.
"""
from __future__ import annotations

import email
import hashlib
import os
import re
import sqlite3
from datetime import timezone
from email.utils import getaddresses, parsedate_to_datetime

PLAUSIBLE_YEARS = range(1997, 2003)  # Enron archive spans 1998-2002

SCHEMA = """
CREATE TABLE IF NOT EXISTS messages (
  id TEXT PRIMARY KEY,
  path TEXT NOT NULL,
  mailbox TEXT NOT NULL,
  folder TEXT NOT NULL,
  message_id_hdr TEXT,
  date_raw TEXT,
  date_utc TEXT,
  date_status TEXT NOT NULL,
  sender TEXT,
  recipients TEXT,
  subject TEXT,
  thread_key TEXT,
  body TEXT NOT NULL,
  body_chars INTEGER NOT NULL,
  content_hash TEXT NOT NULL,
  canonical_id TEXT NOT NULL,
  file_sha256 TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_canon ON messages(canonical_id);
CREATE INDEX IF NOT EXISTS ix_thread ON messages(thread_key);
CREATE TABLE IF NOT EXISTS meta (k TEXT PRIMARY KEY, v TEXT);
"""

_PREFIX = re.compile(r"^\s*((re|fw|fwd)\s*(\[\d+\])?\s*:\s*)+", re.I)
_WS = re.compile(r"\s+")


def norm_ws(s: str) -> str:
    return _WS.sub(" ", s or "").strip()


def thread_key(subject: str | None) -> str:
    s = norm_ws(subject or "")
    s = _PREFIX.sub("", s)
    return s.lower()


def parse_date(raw: str | None) -> tuple[str | None, str]:
    if not raw:
        return None, "missing"
    try:
        dt = parsedate_to_datetime(raw)
    except (TypeError, ValueError, IndexError):
        return None, "unparseable"
    if dt is None:
        return None, "unparseable"
    if dt.year not in PLAUSIBLE_YEARS:
        return None, f"implausible_year_{dt.year}"
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "ok"


def decode_body(msg: email.message.Message) -> str:
    if msg.is_multipart():
        parts = [decode_body(p) for p in msg.get_payload() if p.get_content_maintype() == "text"]
        return "\n\n".join(parts)
    payload = msg.get_payload(decode=True)
    if payload is None:
        return str(msg.get_payload() or "")
    charset = msg.get_content_charset() or "latin-1"
    try:
        return payload.decode(charset, errors="replace")
    except LookupError:
        return payload.decode("latin-1", errors="replace")


def msg_id_from_path(rel: str) -> str:
    return rel[:-1] if rel.endswith(".") else rel


def iter_files(corpus: str):
    for d, dirs, files in os.walk(corpus):
        dirs.sort()
        for f in sorted(files):
            p = os.path.join(d, f)
            yield os.path.relpath(p, corpus).replace(os.sep, "/"), p


def parse_file(rel: str, path: str) -> dict:
    raw = open(path, "rb").read()
    msg = email.message_from_bytes(raw)
    parts = rel.split("/")
    body = decode_body(msg).replace("\r\n", "\n")
    sender = norm_ws(msg.get("From", "")).lower()
    rcpts = [a.lower() for _, a in getaddresses(msg.get_all("To", []) + msg.get_all("Cc", [])) if a]
    subject = norm_ws(str(msg.get("Subject", "")))
    date_utc, status = parse_date(msg.get("Date"))
    content_hash = hashlib.sha256(
        "\x1f".join([sender, thread_key(subject), norm_ws(body)]).encode()
    ).hexdigest()
    return {
        "id": msg_id_from_path(rel),
        "path": rel,
        "mailbox": parts[0],
        "folder": "/".join(parts[1:-1]),
        "message_id_hdr": (msg.get("Message-ID") or "").strip() or None,
        "date_raw": msg.get("Date"),
        "date_utc": date_utc,
        "date_status": status,
        "sender": sender,
        "recipients": ",".join(rcpts),
        "subject": subject,
        "thread_key": thread_key(subject),
        "body": body,
        "body_chars": len(body),
        "content_hash": content_hash,
        "file_sha256": hashlib.sha256(raw).hexdigest(),
    }


def assign_canonical(rows: list[dict]) -> None:
    """Union-find over Message-ID and content hash; canonical = smallest id."""
    parent = {r["id"]: r["id"] for r in rows}

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a, b):
        ra, rb = find(a), find(b)
        if ra != rb:
            lo, hi = sorted((ra, rb))
            parent[hi] = lo

    seen: dict[str, str] = {}
    for r in rows:
        for key in (("mid", r["message_id_hdr"]), ("hash", r["content_hash"])):
            if key[1] is None:
                continue
            if key in seen:
                union(seen[key], r["id"])
            else:
                seen[key] = r["id"]
    for r in rows:
        r["canonical_id"] = find(r["id"])


def corpus_fingerprint(corpus: str) -> str:
    h = hashlib.sha256()
    for rel, p in iter_files(corpus):
        st = os.stat(p)
        h.update(f"{rel}\x1f{st.st_size}\x1f{int(st.st_mtime)}\n".encode())
    return h.hexdigest()


def ingest(corpus: str, db_path: str, force: bool = False) -> dict:
    fp = corpus_fingerprint(corpus)
    con = sqlite3.connect(db_path)
    con.executescript(SCHEMA)
    prev = con.execute("SELECT v FROM meta WHERE k='corpus_fingerprint'").fetchone()
    if prev and prev[0] == fp and not force:
        stats = summary(con)
        stats["skipped"] = True
        con.close()
        return stats
    rows = [parse_file(rel, p) for rel, p in iter_files(corpus)]
    if not rows:
        con.close()
        raise SystemExit(f"No message files found under {corpus}. Is the corpus folder in place?")
    assign_canonical(rows)
    cols = list(rows[0].keys()) if rows else []
    with con:
        con.execute("DELETE FROM messages")
        con.executemany(
            f"INSERT INTO messages ({','.join(cols)}) VALUES ({','.join('?' * len(cols))})",
            [tuple(r[c] for c in cols) for r in rows],
        )
        con.execute("INSERT OR REPLACE INTO meta VALUES ('corpus_fingerprint', ?)", (fp,))
    stats = summary(con)
    stats["skipped"] = False
    con.close()
    return stats


def summary(con: sqlite3.Connection) -> dict:
    q = lambda s: con.execute(s).fetchone()[0]
    return {
        "files": q("SELECT COUNT(*) FROM messages"),
        "canonical": q("SELECT COUNT(*) FROM messages WHERE id = canonical_id"),
        "duplicates": q("SELECT COUNT(*) FROM messages WHERE id != canonical_id"),
        "undated": q("SELECT COUNT(*) FROM messages WHERE date_utc IS NULL"),
        "undated_detail": dict(
            con.execute(
                "SELECT id, date_status FROM messages WHERE date_status != 'ok' ORDER BY id"
            ).fetchall()
        ),
        "largest": con.execute(
            "SELECT id, body_chars FROM messages ORDER BY body_chars DESC LIMIT 1"
        ).fetchone(),
    }
