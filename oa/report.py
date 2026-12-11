"""Render report.json as markdown. Deterministic: every number comes from the JSON."""
from __future__ import annotations


def _money(s: str) -> str:
    return f"${float(s):,.2f}"


def markdown(rep: dict) -> str:
    c, r = rep["corpus"], rep["run"]
    L = [
        "# Where the company loses time",
        "",
        f"Total automation opportunity: **{_money(rep['total_dollars_per_month'])} per month** "
        f"({rep['total_hours_per_month']} hours at ${rep['rate']}/h). "
        f"Counting only what the archive itself shows: {_money(rep['total_dollars_per_month_observed_only'])}.",
        "",
        f"Read {c['files']} files: {c['canonical']} unique messages, {c['duplicates']} duplicates folded, "
        f"{c['undated']} undated. {r['observations_kept']} observations survived citation checks; "
        f"{r['citations_rejected']} citations were rejected (quote not in the cited message, too short, or unknown id).",
        "",
        "| # | Process | Per month | Hours | $ / month | Basis |",
        "|---|---|---|---|---|---|",
    ]
    for o in rep["opportunities"]:
        h = o["headline"]
        L.append(f"| {o['rank']} | {o['name']} | {h['occurrences_per_month']} | {h['hours_per_month']} | "
                 f"{_money(h['dollars_per_month'])} | {o['rate_basis']} |")
    for o in rep["opportunities"]:
        h, m, a = o["headline"], o["measured"], o["assumptions"]
        L += ["", f"## {o['rank']}. {o['name']}", "", o["description"], "",
              f"Automation: {o['automation']}", "",
              f"Measured by code: {m['messages']} messages ({m.get('signature_matches', m['messages'])} matched by the "
              f"pattern, {m.get('evidence_not_matched_by_signature', 0)} more from verified evidence), "
              f"{m['occurrences']} occurrences, "
              f"{m['first']} to {m['last']}; median reply gap {m['reply_gap_hours_median']} h, "
              f"{m['replies_over_24h']} replies waited over 24 h.",
              f"Arithmetic: {h['formula']} = {_money(h['dollars_per_month'])}.",
              f"Assumed {a['minutes_per_occurrence']} min each ({a['minutes_rationale']}); "
              f"{a['automatable_share']} automatable ({a['share_rationale']}).", "",
              "Evidence:"]
        for e in o["evidence"]:
            L.append(f"- `{e['message_id']}`: \"{e['quote']}\"")
        if o["cadence"]["accepted"]:
            L.append(f"\nCadence '{o['cadence']['claimed']}' evidenced by:")
            for e in o["cadence"]["evidence"]:
                L.append(f"- `{e['message_id']}`: \"{e['quote']}\"")
        if o.get("conflicts"):
            L.append("\nConflicting evidence (not resolved by the system; needs a human):")
            for e in o["conflicts"]:
                L.append(f"- `{e['message_id']}`: \"{e['quote']}\"")
        if o.get("draft"):
            L.append(f"\nDrafted artifact: `artifacts/{o['id']}.md`")
    if rep.get("leads"):
        L += ["", "## Leads: single-source claims and one-off bursts, not counted in the total", ""]
        for d in rep["leads"]:
            L.append(f"- {d['name']} ({d['reason']}): {d['description']}")
            L += [f"  - `{e['message_id']}`: \"{e['quote']}\"" for e in d["evidence"]]
    if rep.get("anomalies"):
        L += ["", "## Flagged for a human (recorded, never obeyed)", ""]
        for a in rep["anomalies"]:
            L.append(f"- `{a['message_id']}`: \"{a['quote']}\" ({a.get('note', '')})")
    if rep["dropped"]:
        L += ["", "## Dropped for lack of evidence", ""]
        L += [f"- {d['id']}: {d['reason']}" for d in rep["dropped"]]
    return "\n".join(L) + "\n"
