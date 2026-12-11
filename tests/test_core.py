"""Deterministic core tests. No model is invoked anywhere in this file."""
import json
import os
import sqlite3
from decimal import Decimal

import pytest

from oa import batch, ingest, score, validate

FIX = os.path.join(os.path.dirname(__file__), "fixtures", "mini")


@pytest.fixture()
def db(tmp_path):
    path = str(tmp_path / "c.db")
    ingest.ingest(FIX, path)
    return path


def rows(db):
    con = sqlite3.connect(db)
    con.row_factory = sqlite3.Row
    return {r["id"]: dict(r) for r in con.execute("SELECT * FROM messages")}


# ---------- ingest ----------

def test_every_file_is_read(db):
    assert len(rows(db)) == 8


def test_ids_are_paths_without_trailing_dot(db):
    # Fixture files have no trailing dot (Windows cannot create "1."); the
    # real corpus does. Both forms must give the same id.
    assert "alice/inbox/1" in rows(db)
    assert ingest.msg_id_from_path("farmer-d/inbox/880.") == "farmer-d/inbox/880"
    assert ingest.msg_id_from_path("farmer-d/inbox/880") == "farmer-d/inbox/880"


def test_empty_corpus_fails_clearly(tmp_path):
    (tmp_path / "empty").mkdir()
    with pytest.raises(SystemExit, match="No message files"):
        ingest.ingest(str(tmp_path / "empty"), str(tmp_path / "x.db"))


def test_date_policy(db):
    r = rows(db)
    assert r["alice/inbox/1"]["date_utc"] == "2000-03-06T12:35:00Z"
    assert r["bob/sent/3"]["date_status"] == "unparseable"
    assert r["bob/sent/4"]["date_status"] == "implausible_year_2031"
    assert r["bob/sent/5"]["date_status"] == "missing"
    assert all(r[i]["date_utc"] is None for i in ("bob/sent/3", "bob/sent/4", "bob/sent/5"))


def test_duplicate_by_message_id(db):
    assert rows(db)["bob/sent/1"]["canonical_id"] == "alice/inbox/1"


def test_duplicate_by_content_with_different_message_id(db):
    assert rows(db)["bob/sent/2"]["canonical_id"] == "alice/inbox/2"


def test_quoted_printable_decoded(db):
    assert "Soft break line that continues here." in rows(db)["bob/sent/5"]["body"]


def test_thread_key_strips_reply_prefixes():
    assert ingest.thread_key("RE: Fw: re[2]: Calpine  Daily") == "calpine daily"


def test_reingest_unchanged_corpus_is_skipped(db):
    assert ingest.ingest(FIX, db)["skipped"] is True


# ---------- batching ----------

def test_batches_cover_every_canonical_message(db, tmp_path):
    out = str(tmp_path / "b")
    st = batch.make_batches(db, out)
    assert st["messages_covered"] == 6  # 8 files - 2 duplicates


def test_oversize_message_is_split_not_dropped(db, tmp_path):
    out = str(tmp_path / "b")
    batch.make_batches(db, out, max_chars=700, max_lines=8)
    man = json.load(open(os.path.join(out, "manifest.json"), encoding="utf-8"))
    covered = {m for b in man for m in b["message_ids"]}
    assert len(covered) == 6
    text = "".join(open(os.path.join(out, b["batch"]), encoding="utf-8").read() for b in man)
    assert "(part 1/" in text


def test_batches_are_deterministic_and_resume(db, tmp_path):
    out, obs = str(tmp_path / "b"), str(tmp_path / "o")
    batch.make_batches(db, out)
    first = json.load(open(os.path.join(out, "manifest.json"), encoding="utf-8"))
    batch.make_batches(db, out)
    assert json.load(open(os.path.join(out, "manifest.json"), encoding="utf-8")) == first
    os.makedirs(obs)
    open(os.path.join(obs, first[0]["hash"] + ".json"), "w", encoding="utf-8").write("{}")
    assert len(batch.pending(out, obs)) == len(first) - 1


def test_long_lines_wrapped_at_spaces_only():
    long = " ".join(["word"] * 1000)
    wrapped = batch._wrap(long)
    assert max(len(l) for l in wrapped.split("\n")) <= batch.WRAP
    assert validate.normalize(wrapped) == long


# ---------- citation validation ----------

def test_quote_across_line_break_is_valid(db):
    ok, _, canon = validate.Validator(db).check(
        "alice/inbox/1", "daily nomination of 10,000 MMBtu for tomorrow at the Katy meter")
    assert ok and canon == "alice/inbox/1"


def test_reply_markers_ignored(db):
    ok, *_ = validate.Validator(db).check("alice/inbox/1", "quoted older line here for the reply test")
    assert ok


def test_quote_via_duplicate_resolves_to_canonical(db):
    ok, _, canon = validate.Validator(db).check("bob/sent/1", "Please confirm the daily nomination")
    assert ok and canon == "alice/inbox/1"


@pytest.mark.parametrize("mid,quote,reason", [
    ("alice/inbox/1", "Please confirm the daily nomination of 99,000", "quote_not_found_in_message"),
    ("alice/inbox/2", "Still waiting on the revised volumes", "quote_not_found_in_message"),
    ("nobody/inbox/9", "Please confirm the daily nomination", "unknown_message_id"),
    ("alice/inbox/1", "confirm", "quote_too_short"),
    ("alice/inbox/1", "", "empty_quote"),
])
def test_bad_citations_rejected(db, mid, quote, reason):
    ok, why, _ = validate.Validator(db).check(mid, quote)
    assert not ok and why == reason


def test_part_suffix_accepted(db):
    ok, *_ = validate.Validator(db).check("alice/inbox/3 (part 1/2)", "Still waiting on the revised volumes")
    assert ok


def test_validate_file_writes_only_survivors(db, tmp_path):
    raw = tmp_path / "abc.json"
    raw.write_text(json.dumps({"observations": [
        {"message_id": "alice/inbox/3", "quote": "Still waiting on the revised volumes"},
        {"message_id": "alice/inbox/3", "quote": "We never wrote this sentence anywhere"},
    ]}), encoding="utf-8")
    out, rej = tmp_path / "out.json", tmp_path / "rej.jsonl"
    res = validate.validate_observation_file(db, str(raw), str(out), str(rej))
    assert res == {"kept": 1, "rejected": 1}
    assert len(json.load(open(out, encoding="utf-8"))["observations"]) == 1
    assert "quote_not_found_in_message" in rej.read_text(encoding="utf-8")


# ---------- measurement and arithmetic ----------

def test_measure_counts_occurrences_and_latency(db):
    con = sqlite3.connect(db)
    m = score.measure(con, {"subject_regex": r"calpine daily gas nomination"})
    assert m["messages"] == 3            # duplicates excluded
    assert m["occurrences"] == 3         # three distinct days
    assert m["reply_gaps"] == 0          # the RE: comes 29 days later: new cycle, not a wait
    assert m["months"] == "1"           # 30-day span floors to one month


def test_months_floor_is_one():
    assert score.months_between("2000-01-01T00:00:00Z", "2000-01-02T00:00:00Z") == Decimal("1")


def test_opportunity_arithmetic_exact():
    measured = {"occurrences": 60, "months": "3", "threads": 1}
    o = score.opportunity(measured, minutes=15, share=0.8)
    # 20/month * 15 min / 60 * 0.8 = 4.00 h ; * 85 = 340.00
    assert o["occurrences_per_month"] == "20.00"
    assert o["hours_per_month"] == "4.00"
    assert o["dollars_per_month"] == "340.00"


def test_model_assumptions_are_clamped():
    measured = {"occurrences": 10, "months": "1", "threads": 1}
    o = score.opportunity(measured, minutes=100000, share=7)
    assert o["minutes_per_occurrence"] == "480" and o["automatable_share"] == "1"


def test_total_is_exact_decimal():
    assert score.total_dollars([{"dollars_per_month": "0.10"}, {"dollars_per_month": "0.20"}]) == "0.30"


def test_signature_requires_a_pattern():
    with pytest.raises(ValueError):
        score.compile_signature({"participants_any": ["x"]})
