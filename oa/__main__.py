"""python -m oa <command>   (all deterministic; the model stages live in .claude/)

  prepare              ingest corpus + cut batches (skips work if corpus unchanged)
  pending              batches with no validated observations yet (one path per line)
  validate <raw.json>  validate one observer output into work/observations/
  digest               build work/digest.md; prints CURRENT if synthesis is up to date
  assemble             validate + measure + score processes -> output/report.json
  draft-queue          opportunities needing an artifact (JSON lines)
  show <id>            one opportunity from the report (drafter input)
  check-artifact <md>  check one draft's citations without moving it (hook)
  check-artifacts      validate every citation in output/artifacts/*.md
  finalize             write output/report.md, copy run log
  export               static dashboard in docs/ for GitHub Pages (also run by finalize)
  serve [port]         dashboard on http://127.0.0.1:8765
  status               where the run stands
"""
from __future__ import annotations

import glob
import json
import os
import shutil
import sys
import time

from . import assemble, batch, ingest, report, validate

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CORPUS = os.environ.get("OA_CORPUS", os.path.join(ROOT, "corpus"))
WORK = os.environ.get("OA_WORK", os.path.join(ROOT, "work"))
OUT = os.environ.get("OA_OUT", os.path.join(ROOT, "output"))
DB = os.path.join(WORK, "corpus.db")
BATCHES = os.path.join(WORK, "batches")
RAW = os.path.join(WORK, "raw")
OBS = os.path.join(WORK, "observations")
DIGEST = os.path.join(WORK, "digest.md")
PROCESSES = os.path.join(WORK, "processes.raw.json")
ARTIFACTS = os.path.join(OUT, "artifacts")
REPORT = os.path.join(OUT, "report.json")
LOG = os.path.join(WORK, "run.log")


def log(event: str, quiet: bool = False, **kw) -> None:
    line = json.dumps({"t": time.strftime("%Y-%m-%dT%H:%M:%S"), "event": event, **kw})
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(line + "\n")
    if not quiet:
        print(line)


def _rejected_count() -> int:
    p = os.path.join(WORK, "rejected.jsonl")
    return sum(1 for _ in open(p, encoding="utf-8")) if os.path.exists(p) else 0


def main(argv: list[str]) -> int:
    cmd = argv[0] if argv else "status"
    for d in (WORK, RAW, OBS, OUT, ARTIFACTS):
        os.makedirs(d, exist_ok=True)

    if cmd == "prepare":
        t = time.time()
        st = ingest.ingest(CORPUS, DB)
        log("ingest", seconds=round(time.time() - t, 2), **st)
        st2 = batch.make_batches(DB, BATCHES)
        log("batch", **st2, pending=len(batch.pending(BATCHES, OBS)))
        with open(os.path.join(WORK, "ingest_stats.json"), "w", encoding="utf-8") as f:
            json.dump({**st, **st2}, f, indent=1)

    elif cmd == "pending":
        for b in batch.pending(BATCHES, OBS):
            print(f"{os.path.join(BATCHES, b['batch'])}\t{os.path.join(RAW, b['hash'] + '.json')}")

    elif cmd == "validate":
        raw = argv[1]
        h = os.path.basename(raw).split(".")[0]
        try:
            res = validate.validate_observation_file(
                DB, raw, os.path.join(OBS, f"{h}.json"), os.path.join(WORK, "rejected.jsonl"))
        except (json.JSONDecodeError, OSError) as e:
            log("validate_failed", batch=h, error=str(e))
            print(f"INVALID JSON in {raw}: {e}. Rewrite the file.", file=sys.stderr)
            return 2
        log("validate", batch=h, **res)

    elif cmd == "digest":
        h = assemble.build_digest(DB, OBS, DIGEST)
        current = assemble.synthesis_is_current(DIGEST, PROCESSES)
        log("digest", digest_hash=h, synthesis_current=current)
        print("CURRENT" if current else f"NEEDS_SYNTHESIS digest_hash={h}")

    elif cmd == "assemble":
        stats = json.load(open(os.path.join(WORK, "ingest_stats.json"), encoding="utf-8"))
        run = {"observation_files": len(glob.glob(os.path.join(OBS, "*.json"))),
               "observations_kept": sum(len(json.load(open(p, encoding="utf-8"))["observations"])
                                        for p in glob.glob(os.path.join(OBS, "*.json"))),
               "citations_rejected": _rejected_count()}
        rep = assemble.assemble(DB, PROCESSES, stats, run)
        with open(REPORT, "w", encoding="utf-8") as f:
            json.dump(rep, f, indent=1)
        log("assemble", opportunities=len(rep["opportunities"]), dropped=len(rep["dropped"]),
            total=rep["total_dollars_per_month"])

    elif cmd == "draft-queue":
        rep = json.load(open(REPORT, encoding="utf-8"))
        q = assemble.draft_queue(rep, ARTIFACTS)
        log("draft_queue", quiet=True, todo=[x["id"] for x in q])
        for x in q:
            print(json.dumps(x))

    elif cmd == "show":
        rep = json.load(open(REPORT, encoding="utf-8"))
        o = next((x for x in rep["opportunities"] if x["id"] == argv[1]), None)
        if not o:
            print(f"no opportunity {argv[1]}", file=sys.stderr)
            return 2
        o = {k: v for k, v in o.items() if k not in ("matched_message_ids", "evidence_rejected")}
        print(json.dumps(o, indent=1))

    elif cmd == "check-artifact":
        bad, n = assemble.check_one_artifact(DB, argv[1])
        if bad or n < assemble.MIN_EVIDENCE:
            print(f"{argv[1]}: {n} citations, {len(bad)} invalid. Fix or remove these:", file=sys.stderr)
            for b in bad:
                print(f'  [{b["reason"]}] "{b["quote"]}" -- [msg:{b["message_id"]}]', file=sys.stderr)
            if n < assemble.MIN_EVIDENCE:
                print(f"  need at least {assemble.MIN_EVIDENCE} citations in the form "
                      '"exact quote" -- [msg:mailbox/folder/N]', file=sys.stderr)
            return 2
        print(f"{argv[1]}: {n} citations, all valid")

    elif cmd == "check-artifacts":
        res = assemble.check_artifacts(DB, ARTIFACTS)
        log("check_artifacts", results=res)
        return 0 if all(r["ok"] for r in res.values()) else 1

    elif cmd == "finalize":
        rep = json.load(open(REPORT, encoding="utf-8"))
        moved = assemble.retire_superseded(rep, ARTIFACTS)
        if moved:
            log("superseded_artifacts", moved=moved)
        rep["artifacts"] = sorted(os.path.basename(p)[:-3]
                                  for p in glob.glob(os.path.join(ARTIFACTS, "*.md")))
        with open(REPORT, "w", encoding="utf-8") as f:
            json.dump(rep, f, indent=1)
        with open(os.path.join(OUT, "report.md"), "w", encoding="utf-8") as f:
            f.write(report.markdown(rep))
        log("finalize", artifacts=rep["artifacts"])
        shutil.copy(LOG, os.path.join(OUT, "run.log"))
        from . import export
        log("export", **export.export(DB, OUT, CORPUS, os.path.join(ROOT, "docs")))

    elif cmd == "export":
        from . import export
        log("export", **export.export(DB, OUT, CORPUS, os.path.join(ROOT, "docs")))

    elif cmd == "serve":
        from . import server
        server.serve(DB, OUT, int(argv[1]) if len(argv) > 1 else 8765, CORPUS)

    elif cmd == "status":
        print(json.dumps({
            "batches_pending": len(batch.pending(BATCHES, OBS)) if os.path.exists(BATCHES) else None,
            "batches_done": len(os.listdir(OBS)),
            "observations_kept": sum(len(json.load(open(p, encoding="utf-8"))["observations"])
                                     for p in glob.glob(os.path.join(OBS, "*.json"))),
            "citations_rejected": _rejected_count(),
            "synthesis_current": assemble.synthesis_is_current(DIGEST, PROCESSES),
            "report": os.path.exists(REPORT),
            "artifacts": len(glob.glob(os.path.join(ARTIFACTS, "*.md"))),
        }, indent=1))
    else:
        print(__doc__)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
