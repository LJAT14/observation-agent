"""Citation validation. Deterministic, no model.

A citation is {message_id, quote}. It is valid only if, after collapsing
whitespace and stripping '>' reply markers at line starts, the quote occurs
inside the body (or subject) of that message or of an exact duplicate of it.
Nothing fuzzy: a quote that is close but not equal is rejected.
"""
from __future__ import annotations

import json
import re
import sqlite3

MIN_QUOTE = 20
MAX_QUOTE = 500
_PART = re.compile(r"\s*\(part \d+/\d+\)\s*$")
_REPLY = re.compile(r"(?m)^[ \t]*(>[ \t]?)+")
_WS = re.compile(r"\s+")


def normalize(s: str) -> str:
    s = _REPLY.sub("", s or "")
    s = s.replace(" ", " ")
    return _WS.sub(" ", s).strip()


class Validator:
    def __init__(self, db_path: str):
        self.con = sqlite3.connect(db_path)
        self._cache: dict[str, tuple[str, list[str]] | None] = {}

    def resolve(self, message_id: str):
        """-> (canonical_id, [normalized texts of every copy]) or None."""
        mid = _PART.sub("", (message_id or "").strip()).rstrip(".")
        if mid in self._cache:
            return self._cache[mid]
        row = self.con.execute("SELECT canonical_id FROM messages WHERE id=?", (mid,)).fetchone()
        if not row:
            self._cache[mid] = None
            return None
        canon = row[0]
        texts = [normalize(s + "\n" + b) for s, b in self.con.execute(
            "SELECT subject, body FROM messages WHERE canonical_id=?", (canon,))]
        self._cache[mid] = (canon, texts)
        return self._cache[mid]

    def check(self, message_id: str, quote: str) -> tuple[bool, str, str | None]:
        """-> (ok, reason, canonical_id)."""
        if not isinstance(quote, str) or not quote.strip():
            return False, "empty_quote", None
        q = normalize(quote)
        if len(q) < MIN_QUOTE:
            return False, "quote_too_short", None
        if len(q) > MAX_QUOTE:
            return False, "quote_too_long", None
        res = self.resolve(message_id)
        if res is None:
            return False, "unknown_message_id", None
        canon, texts = res
        if any(q in t for t in texts):
            return True, "ok", canon
        return False, "quote_not_found_in_message", canon

    def filter_citations(self, items: list[dict]) -> tuple[list[dict], list[dict]]:
        """Split items carrying message_id + quote into (valid, rejected)."""
        good, bad = [], []
        for it in items:
            ok, reason, canon = self.check(it.get("message_id", ""), it.get("quote", ""))
            if ok:
                good.append({**it, "message_id": canon})
            else:
                bad.append({**it, "reject_reason": reason})
        return good, bad


def validate_observation_file(db_path: str, raw_path: str, out_path: str,
                              reject_log: str) -> dict:
    """Validate one observer output. Writes only the surviving observations."""
    data = json.load(open(raw_path, encoding="utf-8"))
    obs = data.get("observations", [])
    v = Validator(db_path)
    good, bad = v.filter_citations(obs)
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump({**data, "observations": good}, f, indent=1)
    if bad:
        with open(reject_log, "a", encoding="utf-8") as f:
            for b in bad:
                f.write(json.dumps({"source": raw_path, **b}) + "\n")
    return {"kept": len(good), "rejected": len(bad)}
