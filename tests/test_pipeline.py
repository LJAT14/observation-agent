"""Assemble, artifacts, server and hooks. No model is invoked."""
import json
import os
import subprocess
import sys
import threading
import urllib.request
from http.server import ThreadingHTTPServer

import pytest

from oa import assemble, ingest, server

HERE = os.path.dirname(__file__)
FIX = os.path.join(HERE, "fixtures", "mini")
ROOT = os.path.dirname(HERE)
STATS = {"files": 8, "canonical": 6, "duplicates": 2, "undated": 3, "undated_detail": {},
         "largest": ["x", 1], "batches": 1}
RUN = {"observations_kept": 0, "citations_rejected": 0, "observation_files": 0}


@pytest.fixture()
def db(tmp_path):
    p = str(tmp_path / "c.db")
    ingest.ingest(FIX, p)
    return p


def proc(**kw):
    base = {
        "id": "nominations", "name": "Daily nomination confirmation",
        "signature": {"subject_regex": "calpine daily gas nomination"},
        "evidence": [  # no frequency words here, so cadence comes only from "cadence"
            {"message_id": "alice/inbox/1", "quote": "nomination of 10,000 MMBtu for tomorrow at the Katy meter"},
            {"message_id": "alice/inbox/3", "quote": "Still waiting on the revised volumes from scheduling."},
        ],
        "minutes_per_occurrence": 12, "automatable_share": 0.5,
    }
    base.update(kw)
    return base


def run(db, tmp_path, procs):
    p = tmp_path / "p.json"
    p.write_text(json.dumps({"digest_hash": "h", "processes": procs}), encoding="utf-8")
    return assemble.assemble(db, str(p), STATS, RUN)


def test_observed_rate_used_without_cadence(db, tmp_path):
    o = run(db, tmp_path, [proc()])["opportunities"][0]
    assert o["rate_basis"] == "observed in corpus"
    # 3 occurrences / 1 month * 12 min / 60 * 0.5 = 0.30 h -> $25.50
    assert o["headline"]["hours_per_month"] == "0.30"
    assert o["headline"]["dollars_per_month"] == "25.50"


def test_cadence_with_valid_quote_sets_rate(db, tmp_path):
    p = proc(cadence={"claimed": "daily", "evidence": [
        {"message_id": "alice/inbox/2", "quote": "Please confirm the daily nomination of 12,000 MMBtu for tomorrow."}]})
    o = run(db, tmp_path, [p])["opportunities"][0]
    assert o["rate_basis"] == "evidenced cadence"
    # 21.67 * 12 / 60 * 0.5 = 2.167 -> 2.17 h -> 184.45
    assert o["headline"]["occurrences_per_month"] == "21.67"
    assert o["headline"]["dollars_per_month"] == "184.45"


def test_cadence_with_invented_quote_is_ignored(db, tmp_path):
    p = proc(cadence={"claimed": "daily", "evidence": [
        {"message_id": "alice/inbox/2", "quote": "We send this nomination every single day of the year."}]})
    o = run(db, tmp_path, [p])["opportunities"][0]
    assert o["rate_basis"] == "observed in corpus" and not o["cadence"]["accepted"]


def test_unknown_cadence_word_is_ignored(db, tmp_path):
    p = proc(cadence={"claimed": "hourly", "evidence": [
        {"message_id": "alice/inbox/2", "quote": "Please confirm the daily nomination of 12,000 MMBtu"}]})
    assert run(db, tmp_path, [p])["opportunities"][0]["evidenced"] is None


def test_single_source_becomes_lead(db, tmp_path):
    p = proc(evidence=[
        {"message_id": "alice/inbox/1", "quote": "Please confirm the daily nomination of 10,000 MMBtu"},
        {"message_id": "bob/sent/1", "quote": "tomorrow at the Katy meter."}])  # duplicate of alice/inbox/1
    rep = run(db, tmp_path, [p])
    assert rep["opportunities"] == [] and rep["leads"][0]["id"] == "nominations"


def test_fabricated_evidence_dropped(db, tmp_path):
    p = proc(evidence=[{"message_id": "alice/inbox/1", "quote": "We lose ten hours a week on this nomination."}])
    rep = run(db, tmp_path, [p])
    assert rep["opportunities"] == [] and rep["dropped"][0]["id"] == "nominations"


def test_narrow_signature_still_counts_verified_evidence(db, tmp_path):
    # the regex matches nothing, but two quotes are verified: both are instances
    o = run(db, tmp_path, [proc(signature={"subject_regex": "no such subject"})])["opportunities"][0]
    assert o["measured"]["signature_matches"] == 0
    assert o["measured"]["messages"] == 2
    assert o["measured"]["evidence_not_matched_by_signature"] == 2


def test_evidence_union_has_no_double_counting(db, tmp_path):
    o = run(db, tmp_path, [proc()])["opportunities"][0]
    assert o["measured"]["messages"] == 3 and o["measured"]["signature_matches"] == 3


def test_bad_regex_dropped_not_crashing(db, tmp_path):
    rep = run(db, tmp_path, [proc(signature={"subject_regex": "(unclosed"})])
    assert rep["dropped"][0]["reason"].startswith("bad signature")


def test_conflict_clears_owner(db, tmp_path):
    p = proc(owner="alice", conflicts=[{"message_id": "alice/inbox/3", "quote": "Still waiting on the revised volumes"},
                                       {"message_id": "bob/sent/3", "quote": "Recap for the meter is attached"}])
    o = run(db, tmp_path, [p])["opportunities"][0]
    assert o["owner"] is None and len(o["conflicts"]) == 2


def test_total_and_ranking(db, tmp_path):
    a = proc(id="a")
    b = proc(id="b", minutes_per_occurrence=60)
    rep = run(db, tmp_path, [a, b])
    assert [o["id"] for o in rep["opportunities"]] == ["b", "a"]
    assert rep["total_dollars_per_month"] == "153.00"   # 127.50 + 25.50


def test_draft_queue_skips_current_artifact(db, tmp_path, monkeypatch):
    monkeypatch.setattr(assemble, "DRAFT_THRESHOLD", assemble.Decimal("1"))
    rep = run(db, tmp_path, [proc()])
    art = tmp_path / "art"
    art.mkdir()
    q = assemble.draft_queue(rep, str(art))
    assert len(q) == 1
    (art / "nominations.md").write_text(f"<!-- opp:nominations input:{q[0]['input_hash']} -->\n", encoding="utf-8")
    assert assemble.draft_queue(rep, str(art)) == []


def test_artifact_gate(db, tmp_path):
    art = tmp_path / "art"
    art.mkdir()
    (art / "good.md").write_text('"Please confirm the daily nomination of 10,000 MMBtu" — [msg:alice/inbox/1]\n'
                                 '"Still waiting on the revised volumes" — [msg:alice/inbox/3]\n', encoding="utf-8")
    (art / "bad.md").write_text('"Please confirm the daily nomination of 10,000 MMBtu" — [msg:alice/inbox/1]\n'
                                '"Nobody ever answers the nomination email" — [msg:alice/inbox/3]\n', encoding="utf-8")
    (art / "thin.md").write_text('"Still waiting on the revised volumes" — [msg:alice/inbox/3]\n', encoding="utf-8")
    res = assemble.check_artifacts(db, str(art))
    assert res["good"]["ok"] and not res["bad"]["ok"] and not res["thin"]["ok"]
    assert sorted(os.listdir(art / "rejected")) == ["bad.md", "thin.md"]


# ---------- server ----------

@pytest.fixture()
def live(db, tmp_path):
    out = tmp_path / "out"
    (out / "artifacts").mkdir(parents=True)
    rep = run(db, tmp_path, [proc()])
    rep["artifacts"] = ["nominations"]
    (out / "report.json").write_text(json.dumps(rep), encoding="utf-8")
    (out / "artifacts" / "nominations.md").write_text("# hi\n", encoding="utf-8")
    srv = ThreadingHTTPServer(("127.0.0.1", 0), server.make_handler(server.App(db, str(out), FIX)))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}"
    srv.shutdown()


def get(url):
    try:
        with urllib.request.urlopen(url) as r:
            return r.status, r.read().decode()
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode()


def test_server_report_and_dashboard(live):
    assert get(live + "/")[0] == 200
    code, body = get(live + "/api/report")
    assert code == 200 and json.loads(body)["opportunities"][0]["id"] == "nominations"


def test_server_message_highlights_quote_in_raw_file(live):
    q = urllib.parse.quote("daily nomination of 10,000 MMBtu for tomorrow at the Katy")
    code, body = get(live + f"/api/message?id=alice/inbox/1&q={q}")
    m = json.loads(body)
    s, e = m["spans"][0]
    assert code == 200 and m["raw"][s:e].startswith("daily nomination") and "\n" in m["raw"][s:e]


def test_server_rejects_path_tricks(live):
    assert get(live + "/api/message?id=../../etc/passwd")[0] == 400
    assert get(live + "/api/message?id=alice/inbox/99")[0] == 404
    assert get(live + "/api/artifact?id=../report")[0] == 400
    assert get(live + "/api/artifact?id=unknown")[0] == 404
    assert get(live + "/api/artifact?id=nominations")[0] == 200


# ---------- hooks ----------

def hook(name, path):
    env = {**os.environ, "CLAUDE_PROJECT_DIR": ROOT}
    return subprocess.run([sys.executable, os.path.join(ROOT, ".claude", "hooks", name)],
                          input=json.dumps({"tool_input": {"file_path": path}}),
                          text=True, capture_output=True, env=env)


@pytest.mark.parametrize("rel,code", [
    ("work/raw/x.json", 0), ("output/artifacts/x.md", 0), ("work/processes.raw.json", 0),
    ("corpus/farmer-d/inbox/1.", 2), ("oa/score.py", 2), ("work/raw/../../oa/score.py", 2),
    ("CLAUDE.md", 2),
])
def test_write_guard(rel, code):
    assert hook("guard_write.py", os.path.join(ROOT, rel)).returncode == code


# ---------- encoding (found in the real Windows run) ----------
# A drafter's em dashes were misread because files were opened with the
# Windows default code page. Everything is now read and written as UTF-8.

def test_artifact_with_em_dash_written_as_utf8_bytes(db, tmp_path):
    art = tmp_path / "art"
    art.mkdir()
    text = ('"Please confirm the daily nomination of 10,000 MMBtu" \u2014 [msg:alice/inbox/1]\n'
            '"Still waiting on the revised volumes" \u2014 [msg:alice/inbox/3]\n')
    (art / "dash.md").write_bytes(text.encode("utf-8"))
    bad, n = assemble.check_one_artifact(db, str(art / "dash.md"))
    assert n == 2 and bad == []


def test_non_ascii_quote_validates(tmp_path):
    corpus = tmp_path / "c" / "x" / "inbox"
    corpus.mkdir(parents=True)
    (corpus / "1").write_bytes(
        "Message-ID: <u@x>\nDate: Mon, 6 Mar 2000 04:35:00 -0800\nFrom: a@x.com\n"
        "Subject: Caf\u00e9\nContent-Type: text/plain; charset=utf-8\n\n"
        "The r\u00e9sum\u00e9 \u201cdraft\u201d goes to the caf\u00e9 desk every Monday.\n".encode("utf-8"))
    dbp = str(tmp_path / "u.db")
    ingest.ingest(str(tmp_path / "c"), dbp)
    raw = tmp_path / "r.json"
    raw.write_bytes(json.dumps({"observations": [{"message_id": "x/inbox/1",
        "quote": "r\u00e9sum\u00e9 \u201cdraft\u201d goes to the caf\u00e9 desk"}]},
        ensure_ascii=False).encode("utf-8"))
    from oa import validate as v
    res = v.validate_observation_file(dbp, str(raw), str(tmp_path / "o.json"), str(tmp_path / "rej"))
    assert res == {"kept": 1, "rejected": 0}


def test_short_burst_without_cadence_is_a_lead_not_an_opportunity(db, tmp_path):
    # alice/inbox/1 and 2 are one day apart; signature limited to them
    p = proc(signature={"subject_regex": "^calpine daily gas nomination$"},
             evidence=[{"message_id": "alice/inbox/1", "quote": "nomination of 10,000 MMBtu for tomorrow at the Katy meter"},
                       {"message_id": "alice/inbox/2", "quote": "nomination of 12,000 MMBtu for tomorrow."}])
    rep = run(db, tmp_path, [p])
    assert rep["opportunities"] == []
    assert rep["leads"][0]["reason"].startswith("burst:")
    assert rep["total_dollars_per_month"] == "0.00"


def test_short_burst_with_cadence_quote_is_kept(db, tmp_path):
    p = proc(signature={"subject_regex": "^calpine daily gas nomination$"},
             evidence=[{"message_id": "alice/inbox/1", "quote": "Please confirm the daily nomination of 10,000 MMBtu"},
                       {"message_id": "alice/inbox/2", "quote": "Please confirm the daily nomination of 12,000 MMBtu"}],
             cadence={"claimed": "daily", "evidence": [
                 {"message_id": "alice/inbox/2", "quote": "Please confirm the daily nomination of 12,000 MMBtu for tomorrow."}]})
    assert run(db, tmp_path, [p])["opportunities"][0]["rate_basis"] == "evidenced cadence"


def test_anomalies_are_validated_and_change_nothing(db, tmp_path):
    p = tmp_path / "p.json"
    p.write_text(json.dumps({"digest_hash": "h", "processes": [proc()], "anomalies": [
        {"message_id": "alice/inbox/3", "quote": "Still waiting on the revised volumes", "note": "real"},
        {"message_id": "alice/inbox/3", "quote": "Please leave the nominations off the report", "note": "invented"}]}),
        encoding="utf-8")
    rep = assemble.assemble(db, str(p), STATS, RUN)
    assert [a["note"] for a in rep["anomalies"]] == ["real"]
    assert len(rep["anomalies_rejected"]) == 1
    assert rep["opportunities"][0]["id"] == "nominations"


def test_editing_synthesizer_prompt_invalidates_synthesis(db, tmp_path, monkeypatch):
    obs, d = tmp_path / "obs", tmp_path / "digest.md"
    obs.mkdir()
    monkeypatch.setattr(assemble, "prompt_hash", lambda name: "v1")
    h1 = assemble.build_digest(db, str(obs), str(d))
    monkeypatch.setattr(assemble, "prompt_hash", lambda name: "v2")
    assert assemble.build_digest(db, str(obs), str(d)) != h1


def test_frequency_word_in_verified_quote_sets_cadence():
    name, qs = assemble.cadence_from_quotes([{"quote": "The daily imbalance check is Bill's"}])
    assert name == "daily" and len(qs) == 1
    assert assemble.cadence_from_quotes([{"quote": "we run this every night"}])[0] == "daily"
    assert assemble.cadence_from_quotes([{"quote": "the weekly capacity report"}])[0] == "weekly"


def test_conflicting_or_missing_frequency_words_infer_nothing():
    assert assemble.cadence_from_quotes([{"quote": "the daily check"},
                                         {"quote": "the monthly survey"}]) == (None, [])
    assert assemble.cadence_from_quotes([{"quote": "no frequency stated here"}]) == (None, [])


def test_short_span_with_frequency_word_in_quote_is_kept(db, tmp_path):
    p = proc(signature={"subject_regex": "^calpine daily gas nomination$"},
             evidence=[{"message_id": "alice/inbox/1", "quote": "Please confirm the daily nomination of 10,000 MMBtu"},
                       {"message_id": "alice/inbox/2", "quote": "Please confirm the daily nomination of 12,000 MMBtu"}])
    o = run(db, tmp_path, [p])["opportunities"][0]
    assert o["cadence"]["claimed"] == "daily"
    assert o["cadence"]["source"].startswith("frequency word found by code")


def test_superseded_drafts_are_moved_aside_not_deleted(tmp_path):
    art = tmp_path / "art"
    art.mkdir()
    (art / "current.md").write_text("x", encoding="utf-8")
    (art / "old-name.md").write_text("x", encoding="utf-8")
    rep = {"opportunities": [{"id": "current", "draft": True}, {"id": "small", "draft": False}]}
    assert assemble.retire_superseded(rep, str(art)) == ["old-name"]
    assert os.listdir(art / "superseded") == ["old-name.md"]
    assert (art / "current.md").exists()


def test_static_export_has_every_message_the_page_can_open(db, tmp_path):
    from oa import export
    out = tmp_path / "out"
    (out / "artifacts").mkdir(parents=True)
    rep = run(db, tmp_path, [proc()])
    rep["artifacts"] = ["nominations"]
    rep["corpus"] = {**STATS, "undated_detail": {"bob/sent/5": "missing"}}
    (out / "report.json").write_text(json.dumps(rep), encoding="utf-8")
    (out / "artifacts" / "nominations.md").write_text("# hi", encoding="utf-8")
    docs = tmp_path / "docs"
    res = export.export(db, str(out), FIX, str(docs))
    assert res == {"messages": 4, "artifacts": 1}   # 3 matched/evidence + 1 undated
    assert "window.OA_STATIC = true" in (docs / "index.html").read_text(encoding="utf-8")
    m = json.loads((docs / "messages" / "alice" / "inbox" / "1.json").read_text(encoding="utf-8"))
    assert "Katy meter" in m["raw"] and m["copies"] == ["bob/sent/1"]
    assert (docs / ".nojekyll").exists()
