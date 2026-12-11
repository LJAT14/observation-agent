---
description: Full observation run over corpus/. Resumable; re-running skips finished work.
allowed-tools: Bash(./bin/py -m oa:*), Task, Read
---

Run the pipeline below in order. Every step is idempotent: a command that finds
nothing to do is a success. Do not do any step's work yourself; delegate or run
the command. Do not read batch files or the corpus yourself: your context is
for orchestration only.

1. Prepare. Run `./bin/py -m oa prepare`.

2. Observe. Run `./bin/py -m oa pending`. Each line is `<batch path>\t<output path>`.
   Launch one `observer` subagent per line, **8 at a time in a single message**
   (parallel Task calls). Prompt each with only:
   "Batch: <batch path>. Write observations to: <output path>."
   After each wave, run `./bin/py -m oa pending` again and launch the next wave.
   If a batch is still pending after two attempts, log it with
   `./bin/py -m oa status` and move on; never write observations yourself.

3. Synthesize. Run `./bin/py -m oa digest`. If it prints `CURRENT`, skip.
   Otherwise launch one `synthesizer` subagent: "Read work/digest.md and write
   work/processes.raw.json."

4. Assemble. Run `./bin/py -m oa assemble`.

5. Act. Run `./bin/py -m oa draft-queue`. Each line is JSON with id, path,
   input_hash, artifact_type. Launch one `drafter` per line, all in a single
   message: "Opportunity <id>. Write to <path>. Input hash <input_hash>."

6. Gate. Run `./bin/py -m oa check-artifacts` (moves any artifact with a bad
   citation to output/artifacts/rejected/), then `./bin/py -m oa finalize`.

7. Run `./bin/py -m oa status` for the totals (do not add numbers up yourself).
   Report back in five lines: batches read, observations kept / rejected,
   opportunities, total $/month, artifacts shipped / rejected. Then tell the
   user to run `./bin/py -m oa serve` and open http://127.0.0.1:8765.
