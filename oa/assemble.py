"""Stages between and after the model calls. Deterministic, no model.

digest      validated observations + subject frequency table -> work/digest.md
            (the synthesizer's only input; its hash makes synthesis resumable)
assemble    work/processes.raw.json (synthesizer output) -> output/report.json
            * every evidence quote re-validated; a process with < MIN_EVIDENCE
              valid quotes is dropped
            * the signature is run over every message to count occurrences
            * a cadence claim ("daily") counts only if its own quote validates;
              the code, not the model, turns the cadence into a monthly rate
            * hours and dollars computed for observed and evidenced rates
check       output/artifacts/*.md -> every [msg:...] citation validated; an
            artifact with any bad citation is moved to artifacts/rejected/
"""
from __future__ import annotations

import glob
import hashlib
import json
import os
import re
import shutil
import sqlite3
from collections import Counter, defaultdict
from decimal import Decimal

from . import score, validate

MIN_EVIDENCE = 2
MIN_SPAN_DAYS = 28   # without a cadence quote, activity inside four weeks is a burst
DRAFT_THRESHOLD = Decimal("200")   # $/month of headline value; see NOTES.md for why
MAX_DRAFTS = 6
# months per year / 12, business days for "daily": fixed here, never by the model
CADENCE_PER_MONTH = {
    "daily": Decimal("21.67"),     # business days
    "weekly": Decimal("4.33"),
    "biweekly": Decimal("2.17"),
    "monthly": Decimal("1"),
    "quarterly": Decimal("0.33"),
}
AGENTS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".claude", "agents")


def prompt_hash(name: str) -> str:
    """Hash of an agent's prompt: editing the prompt invalidates its cached output."""
    p = os.path.join(AGENTS, f"{name}.md")
    return hashlib.sha256(open(p, "rb").read()).hexdigest()[:16] if os.path.exists(p) else "none"


# Plain-language frequency words, checked only inside quotes that already passed
# validation. Used when the model stated no cadence. If quotes point to more
# than one frequency, nothing is inferred.
CADENCE_WORDS = [
    ("daily", re.compile(r"\b(daily|every\s+(day|night|morning|evening)|each\s+(day|night|morning)|nightly)\b", re.I)),
    ("weekly", re.compile(r"\b(weekly|every\s+(week|monday|tuesday|wednesday|thursday|friday)|each\s+week)\b", re.I)),
    ("monthly", re.compile(r"\b(monthly|every\s+month|each\s+month)\b", re.I)),
    ("quarterly", re.compile(r"\b(quarterly|every\s+quarter|each\s+quarter)\b", re.I)),
]


def cadence_from_quotes(quotes: list[dict]) -> tuple[str | None, list[dict]]:
    found: dict[str, list[dict]] = {}
    for q in quotes:
        for name, rx in CADENCE_WORDS:
            if rx.search(q["quote"]):
                found.setdefault(name, []).append(q)
    if len(found) != 1:
        return None, []
    return next(iter(found.items()))


CITE = re.compile(r'"([^"\n]{20,500})"\s*[—–-]+\s*\[msg:([^\]\s]+)\]')


def sha(obj) -> str:
    return hashlib.sha256(json.dumps(obj, sort_keys=True).encode()).hexdigest()[:16]


# ---------------------------------------------------------------- digest

def build_digest(db_path: str, obs_dir: str, out_path: str, top_subjects: int = 150) -> str:
    obs = []
    for p in sorted(glob.glob(os.path.join(obs_dir, "*.json"))):
        obs += json.load(open(p, encoding="utf-8")).get("observations", [])
    con = sqlite3.connect(db_path)
    rows = con.execute(
        "SELECT thread_key, substr(date_utc,1,10), mailbox FROM messages "
        "WHERE id = canonical_id AND thread_key != ''").fetchall()
    msgs, days, boxes = Counter(), defaultdict(set), defaultdict(set)
    for tk, d, mb in rows:
        msgs[tk] += 1
        if d:
            days[tk].add(d)
        boxes[tk].add(mb)
    lines = ["# Digest", "", f"{len(obs)} validated observations.", "",
             "## Most frequent subjects (counted by code)", "",
             "| subject (normalised) | messages | distinct days | mailboxes |", "|---|---|---|---|"]
    for tk, n in msgs.most_common(top_subjects):
        lines.append(f"| {tk[:90]} | {n} | {len(days[tk])} | {','.join(sorted(boxes[tk]))} |")
    lines += ["", "## Observations (grouped by hint)", ""]
    obs.sort(key=lambda o: ((o.get("process_hint") or "").lower(), o["message_id"]))
    for o in obs:
        lines.append(f"- [{o.get('kind','?')}] {o.get('process_hint','')} | {o['message_id']} | "
                     f"\"{o['quote']}\"" + (f" | {o['note']}" if o.get("note") else ""))
    text = "\n".join(lines) + "\n"
    h = hashlib.sha256((text + prompt_hash("synthesizer")).encode()).hexdigest()[:16]
    text = f"<!-- digest:{h} -->\n" + text
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(text)
    return h


def digest_hash(path: str) -> str | None:
    if not os.path.exists(path):
        return None
    m = re.match(r"<!-- digest:(\w+) -->", open(path, encoding="utf-8").readline())
    return m.group(1) if m else None


def synthesis_is_current(digest_path: str, processes_path: str) -> bool:
    if not os.path.exists(processes_path):
        return False
    try:
        return json.load(open(processes_path, encoding="utf-8")).get("digest_hash") == digest_hash(digest_path)
    except json.JSONDecodeError:
        return False


# ---------------------------------------------------------------- assemble

def assemble(db_path: str, processes_path: str, ingest_stats: dict, run_stats: dict) -> dict:
    data = json.load(open(processes_path, encoding="utf-8"))
    v = validate.Validator(db_path)
    con = sqlite3.connect(db_path)
    kept, dropped, leads = [], [], []
    for p in data.get("processes", []):
        pid = p.get("id") or re.sub(r"\W+", "-", p.get("name", "x").lower()).strip("-")
        ev, bad = v.filter_citations(p.get("evidence", []))
        distinct = len({e["message_id"] for e in ev})
        if ev and distinct < MIN_EVIDENCE:
            # one voice, however vivid, is a lead to investigate, not a finding
            leads.append({"id": pid, "name": p.get("name", pid),
                          "description": p.get("description", ""), "evidence": ev,
                          "reason": "single source: no second message corroborates it"})
            continue
        if len(ev) < MIN_EVIDENCE:
            dropped.append({"id": pid, "reason": f"only {len(ev)} valid evidence quotes",
                            "rejected": bad})
            continue
        cad = p.get("cadence") or {}
        cad_ev, cad_bad = v.filter_citations(cad.get("evidence", []))
        stall_ev, _ = v.filter_citations((p.get("stall") or {}).get("evidence", []))
        conflicts, _ = v.filter_citations(p.get("conflicts", []))
        verified_ids = {e["message_id"] for e in ev + cad_ev + stall_ev + conflicts}
        try:
            m = score.measure(con, p["signature"], verified_ids)
        except (KeyError, ValueError, re.error) as e:
            dropped.append({"id": pid, "reason": f"bad signature: {e}"})
            continue
        if m["messages"] == 0:
            dropped.append({"id": pid, "reason": "signature matches no messages"})
            continue
        matched = set(m["message_ids"])
        evidence_in_signature = len(ev) - sum(1 for e in ev if e["message_id"] not in matched)

        cad_name = (cad.get("claimed") or "").lower()
        evidenced_rate = CADENCE_PER_MONTH.get(cad_name) if cad_ev else None
        cad_source = "stated by the model, quote verified" if evidenced_rate is not None else None
        if evidenced_rate is None:
            word, word_quotes = cadence_from_quotes(ev + conflicts + stall_ev)
            if word:
                cad_name, cad_ev = word, word_quotes
                evidenced_rate = CADENCE_PER_MONTH[word]
                cad_source = "frequency word found by code in a verified quote"

        observed = score.opportunity(m, p.get("minutes_per_occurrence", 1),
                                     p.get("automatable_share", 0))
        if evidenced_rate is not None:
            evidenced = score.opportunity(m, p.get("minutes_per_occurrence", 1),
                                          p.get("automatable_share", 0), evidenced_rate)
        else:
            evidenced = None
        # a quoted cadence is the stated truth; the archive count is a floor because
        # the corpus holds only a few mailboxes. Without a cadence quote, the count rules.
        headline = evidenced if evidenced else observed
        # a burst (e.g. a one-off clean-up) is not a recurring process: with no
        # stated cadence and every dated match inside MIN_SPAN_DAYS, the per-month
        # rate would be extrapolated from days, so it is held as a lead instead
        span_days = ((score._dt(m["last"]) - score._dt(m["first"])).total_seconds() / 86400
                     if m["first"] else 0)
        if evidenced is None and span_days < MIN_SPAN_DAYS:
            leads.append({"id": pid, "name": p.get("name", pid),
                          "description": p.get("description", ""), "evidence": ev,
                          "reason": (f"seen on only one day and no email states that it recurs"
                                     if m["occurrences"] <= 1 else
                                     f"burst: {m['occurrences']} occurrences within "
                                     f"{span_days:.0f} days and no email states that it recurs")})
            continue
        kept.append({
            "id": pid,
            "name": p.get("name", pid),
            "description": p.get("description", ""),
            "automation": p.get("automation", ""),
            "artifact_type": p.get("artifact_type", "sop"),
            "signature": p["signature"],
            "measured": {k: m[k] for k in m if k != "message_ids"},
            "matched_message_ids": m["message_ids"],
            "evidence": ev,
            "evidence_rejected": bad,
            "evidence_in_signature": evidence_in_signature,
            "cadence": {"claimed": cad_name or None, "evidence": cad_ev,
                        "accepted": evidenced_rate is not None, "rejected": cad_bad,
                        "source": cad_source},
            "stall_evidence": stall_ev,
            "conflicts": conflicts,
            "owner": p.get("owner") if not conflicts else None,
            "assumptions": {
                "minutes_per_occurrence": observed["minutes_per_occurrence"],
                "minutes_rationale": p.get("minutes_rationale", ""),
                "automatable_share": observed["automatable_share"],
                "share_rationale": p.get("share_rationale", ""),
            },
            "observed": observed,
            "evidenced": evidenced,
            "headline": headline,
            "rate_basis": "evidenced cadence" if headline is evidenced else "observed in corpus",
        })
    anomalies, anomalies_rejected = v.filter_citations(data.get("anomalies", []))
    kept.sort(key=lambda o: Decimal(o["headline"]["dollars_per_month"]), reverse=True)
    for i, o in enumerate(kept, 1):
        o["rank"] = i
        o["draft"] = i <= MAX_DRAFTS and Decimal(o["headline"]["dollars_per_month"]) >= DRAFT_THRESHOLD
        o["input_hash"] = sha({**{k: o[k] for k in ("id", "name", "description", "automation",
                                                    "artifact_type", "evidence", "headline")},
                               "prompt": prompt_hash("drafter")})
    return {
        "generated_from": {"digest_hash": data.get("digest_hash")},
        "rate": str(score.BLENDED_RATE),
        "draft_threshold_dollars": str(DRAFT_THRESHOLD),
        "total_dollars_per_month": score.total_dollars([o["headline"] for o in kept]),
        "total_dollars_per_month_observed_only": score.total_dollars([o["observed"] for o in kept]),
        "total_hours_per_month": str(sum((Decimal(o["headline"]["hours_per_month"]) for o in kept),
                                         Decimal("0.00"))),
        "corpus": ingest_stats,
        "run": run_stats,
        "opportunities": kept,
        "dropped": dropped,
        "leads": leads,
        "anomalies": anomalies,
        "anomalies_rejected": anomalies_rejected,
    }


def draft_queue(report: dict, art_dir: str) -> list[dict]:
    """Opportunities that need an artifact and do not already have a current one."""
    todo = []
    for o in report["opportunities"]:
        if not o["draft"]:
            continue
        path = os.path.join(art_dir, f"{o['id']}.md")
        if os.path.exists(path) and f"input:{o['input_hash']}" in open(path, encoding="utf-8").readline():
            continue
        todo.append({"id": o["id"], "path": path, "input_hash": o["input_hash"],
                     "artifact_type": o["artifact_type"]})
    return todo


# ---------------------------------------------------------------- artifacts

def check_one_artifact(db_path: str, path: str) -> tuple[list[dict], int]:
    v = validate.Validator(db_path)
    cites = CITE.findall(open(path, encoding="utf-8").read())
    bad = []
    for q, mid in cites:
        ok, reason, _ = v.check(mid, q)
        if not ok:
            bad.append({"message_id": mid, "quote": q, "reason": reason})
    return bad, len(cites)


def check_artifacts(db_path: str, art_dir: str) -> dict:
    rej_dir = os.path.join(art_dir, "rejected")
    results = {}
    for p in sorted(glob.glob(os.path.join(art_dir, "*.md"))):
        bad, n = check_one_artifact(db_path, p)
        name = os.path.basename(p)
        ok = n >= MIN_EVIDENCE and not bad
        results[name[:-3]] = {"citations": n, "invalid": bad, "ok": ok}
        if not ok:
            os.makedirs(rej_dir, exist_ok=True)
            shutil.move(p, os.path.join(rej_dir, name))
    return results


def retire_superseded(report: dict, art_dir: str) -> list[str]:
    """Move drafts whose opportunity is no longer drafted (renamed, merged or
    re-ranked by a later synthesis) to artifacts/superseded/, so only drafts for
    the current report ship. Nothing is deleted."""
    current = {o["id"] for o in report["opportunities"] if o.get("draft")}
    moved = []
    for p in sorted(glob.glob(os.path.join(art_dir, "*.md"))):
        aid = os.path.basename(p)[:-3]
        if aid not in current:
            dest = os.path.join(art_dir, "superseded")
            os.makedirs(dest, exist_ok=True)
            shutil.move(p, os.path.join(dest, os.path.basename(p)))
            moved.append(aid)
    return moved
