"""Process measurement and opportunity arithmetic. Deterministic, no model.

The model proposes, for each process, a *signature* (subject / sender / body
patterns) plus two labelled assumptions: minutes of human work per occurrence
and the share of that work automation removes. Everything else is counted here:
which messages belong to the process, how often it recurs, who touches it, how
long threads wait between replies, and the hours and dollars.

  occurrence        = one (thread, calendar day) pair; a daily report with one
                      subject line counts once per day, a back-and-forth on one
                      day counts once. Undated matches count once each.
  occurrences/month = occurrences / months spanned by the dated matches
  hours/month       = occurrences/month * minutes/60 * automatable_share
  dollars/month     = hours/month * BLENDED_RATE
"""
from __future__ import annotations

import re
import sqlite3
import statistics
from collections import Counter, defaultdict
from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal

BLENDED_RATE = Decimal("85")
MIN_MINUTES, MAX_MINUTES = Decimal("1"), Decimal("480")
STALL_HOURS = 24
_RE = re.compile(r"^\s*re\s*:", re.I)


def _dt(s: str) -> datetime:
    return datetime.strptime(s, "%Y-%m-%dT%H:%M:%SZ")


def months_between(first: str, last: str) -> Decimal:
    """Calendar span in months (days / 30.4375), never below 1."""
    days = (_dt(last) - _dt(first)).total_seconds() / 86400
    return max(Decimal("1"), Decimal(str(round(days / 30.4375, 4))))


def q2(x: Decimal) -> Decimal:
    return x.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def compile_signature(sig: dict):
    flags = re.I
    subj = re.compile(sig["subject_regex"], flags) if sig.get("subject_regex") else None
    body = re.compile(sig["body_regex"], flags) if sig.get("body_regex") else None
    parts = [p.lower() for p in sig.get("participants_any", [])]
    if not (subj or body):
        raise ValueError("signature needs subject_regex or body_regex")

    def match(row: dict) -> bool:
        if subj and not subj.search(row["subject"] or ""):
            return False
        if body and not body.search(row["body"] or ""):
            return False
        if parts:
            people = (row["sender"] or "") + "," + (row["recipients"] or "")
            if not any(p in people for p in parts):
                return False
        return True
    return match


def measure(con: sqlite3.Connection, sig: dict, evidence_ids: set[str] | None = None) -> dict:
    """Instances = messages the signature matches PLUS every message whose quote
    already passed validation (canonical ids). A verified quote proves its message
    is an instance, so a too-narrow regex can never count fewer than the evidence."""
    con.row_factory = sqlite3.Row
    match = compile_signature(sig)
    evidence_ids = evidence_ids or set()
    rows = [dict(r) for r in con.execute(
        "SELECT id, sender, recipients, subject, body, thread_key, date_utc "
        "FROM messages WHERE id = canonical_id")]
    sig_hits = {r["id"] for r in rows if match(r)}
    hits = [r for r in rows if r["id"] in sig_hits or r["id"] in evidence_ids]
    threads = defaultdict(list)
    for r in hits:
        threads[r["thread_key"]].append(r)
    dated = sorted(r["date_utc"] for r in hits if r["date_utc"])
    occ = {(r["thread_key"], r["date_utc"][:10]) for r in hits if r["date_utc"]}
    occurrences = len(occ) + sum(1 for r in hits if not r["date_utc"])
    # reply latency: a reply (Re:) measured against the previous message in its
    # thread, ignoring gaps over 14 days (those are a new cycle, not a wait)
    gaps = []
    for msgs in threads.values():
        ds = sorted((m for m in msgs if m["date_utc"]), key=lambda m: m["date_utc"])
        for a, b in zip(ds, ds[1:]):
            h = (_dt(b["date_utc"]) - _dt(a["date_utc"])).total_seconds() / 3600
            if _RE.match(b["subject"] or "") and h <= 24 * 14:
                gaps.append(h)
    people = Counter()
    for r in hits:
        people[r["sender"]] += 1
    return {
        "message_ids": sorted(r["id"] for r in hits),
        "messages": len(hits),
        "signature_matches": len(sig_hits),
        "evidence_not_matched_by_signature": len(evidence_ids - sig_hits),
        "threads": len(threads),
        "occurrences": occurrences,
        "undated_messages": len(hits) - len(dated),
        "first": dated[0] if dated else None,
        "last": dated[-1] if dated else None,
        "months": str(months_between(dated[0], dated[-1])) if dated else None,
        "top_senders": people.most_common(5),
        "reply_gap_hours_median": round(statistics.median(gaps), 1) if gaps else None,
        "replies_over_24h": sum(g > STALL_HOURS for g in gaps),
        "reply_gaps": len(gaps),
    }


def opportunity(measured: dict, minutes: float, share: float,
                per_month_override: Decimal | None = None) -> dict:
    m = min(max(Decimal(str(minutes)), MIN_MINUTES), MAX_MINUTES)
    s = min(max(Decimal(str(share)), Decimal("0")), Decimal("1"))
    if per_month_override is not None:
        per_month = Decimal(per_month_override)
    elif not measured["months"] or measured["occurrences"] == 0:
        per_month = Decimal("0")
    else:
        per_month = Decimal(measured["occurrences"]) / Decimal(measured["months"])
    hours = per_month * m / Decimal(60) * s
    return {
        "occurrences_per_month": str(q2(per_month)),
        "minutes_per_occurrence": str(m),
        "automatable_share": str(s),
        "hours_per_month": str(q2(hours)),
        "dollars_per_month": str(q2(q2(hours) * BLENDED_RATE)),
        "formula": f"{q2(per_month)} occ/mo x {m} min / 60 x {s} = {q2(hours)} h; x ${BLENDED_RATE}",
    }


def total_dollars(opps: list[dict]) -> str:
    return str(sum((Decimal(o["dollars_per_month"]) for o in opps), Decimal("0.00")))
