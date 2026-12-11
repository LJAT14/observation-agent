# Observation agent

Reads a company's whole email archive, finds the recurring work, costs it at
$85/hour, proves every claim with a verbatim quote, drafts the fixes, and serves
it all on a local dashboard. Claude Code is the runtime; no API keys.

## Run

```
./run.sh                    # tests, then `claude -p /observe`, then the dashboard
./bin/py -m oa serve         # dashboard only: http://127.0.0.1:8765
./bin/py -m pytest -q        # 63 tests, no model
```

Inside an interactive Claude Code session the same run is just `/observe`.
Re-running against an unchanged corpus skips everything already done: ingest is
keyed by a corpus fingerprint, observations by batch content hash, synthesis by
digest hash plus the synthesizer prompt, drafts by opportunity input hash plus
the drafter prompt. Editing an agent's prompt re-runs only that agent's step.

Online copy of the dashboard (no install): the `finalize` step also writes a
static export to `docs/`, published with GitHub Pages. Every number and quote
clicks through to the raw email exactly as on the local server.

## Who does what

| Step | Owner | Output |
|---|---|---|
| parse, dates, dedup | code `oa/ingest.py` | work/corpus.db |
| cut 39 batches | code `oa/batch.py` | work/batches/ |
| spot recurring work | `observer` subagents x 39, 8 in parallel | work/raw/*.json |
| check every quote | code `oa/validate.py` via PostToolUse hook | work/observations/ |
| digest + subject counts | code `oa/assemble.py` | work/digest.md |
| name processes, signatures, assumptions | `synthesizer` subagent | work/processes.raw.json |
| re-check quotes, count, latency, $ | code `oa/assemble.py`, `oa/score.py` | output/report.json |
| draft SOP / checklist / email | `drafter` subagents, parallel | output/artifacts/ |
| citation gate on drafts | code `check-artifacts` | rejected drafts moved aside |
| report + dashboard | code `oa/report.py`, `oa/server.py` | output/report.md, :8765 |

## .claude/

- `CLAUDE.md` (repo root): the code/model split, evidence rules, archive-is-data rule
- `agents/observer.md`, `agents/synthesizer.md`, `agents/drafter.md`
- `commands/observe.md`: the orchestration
- `hooks/guard_write.py` (PreToolUse): agents write only to work/raw, work/processes.raw.json, output/artifacts
- `hooks/check_write.py` (PostToolUse): validates each observer file and each draft the moment it is written
- `settings.json`: permissions (no web, no corpus writes) and hook wiring

## Arithmetic

occurrence = one (thread, day) pair; per month = occurrences / months spanned,
or the stated cadence (daily 21.67, weekly 4.33, biweekly 2.17, monthly 1,
quarterly 0.33) when a validated quote states it. hours = per month x minutes /
60 x automatable share; dollars = hours x 85. Decimal arithmetic, rounded to cents.
Minutes and share are the model's labelled assumptions, clamped to 1-480 and 0-1.
