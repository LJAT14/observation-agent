# NOTES

## How I drove Claude Code

The corpus is about thirty times one context window, and nothing exact may sit with a model. So deterministic Python reads every file and cuts the mail into batches one subagent can read completely, and every model output passes back through code before it can become a number or a claim. One slash command, /observe, orchestrates; it never reads mail itself, so its context stays small.

I profiled the corpus with plain scripts before writing any prompt. Three messages have a missing, impossible ("32 Febuary 2001 25:61") or 2031 date; they are kept and marked undated, never guessed. Of 46 duplicates, only one pair shares a Message-ID; the rest are the same email under different IDs with shifted timestamps, so deduplication also matches sender, subject and body. The 350 KB message is split across batches, not truncated. I ran on Windows, which cannot create file names ending in a dot, so files there are "880" rather than "880."; IDs drop the dot either way, so every citation resolves against the original repository.

## Subagents, context and parallel work

The observer reads one batch end to end and writes observations, each a message ID and a verbatim quote. There are 39 of them, eight at a time, on Sonnet, since the job is careful reading. Batches are capped at 180,000 characters and 3,600 lines, two Read calls each, with lines over 1,500 characters wrapped at spaces only so quotes survive. The synthesizer reads a digest of validated observations plus subject counts made by code, never raw mail. It names processes and writes a regex signature, labelled assumptions for minutes per occurrence and automatable share, and any cadence, conflict or stall evidence. Drafters each see one opportunity and write one artifact, in parallel.

No model counts anything. Code runs each signature over all 3,194 unique messages and adds every message whose quote passed validation, since a verified quote proves an instance and a narrow regex must never undercount. It counts occurrences as thread-day pairs and computes hours and dollars in Decimal. The dashboard shows how each count was made.

The first 24 batches took about four minutes; then my Pro plan hit its five-hour limit. After the reset the same command resumed at batch 25, and the rest took 338 seconds. A re-run on the unchanged corpus takes about 35 seconds and launches no agents. Every stage is keyed by content hash, including the agent's prompt, so editing a prompt re-runs only that step. On a larger plan the run fits well inside 30 minutes; on Pro it could not finish in one usage window.

## Where Claude Code got it wrong, and how I caught it

A hook validated each observer file as it was written: 1,114 observations kept, 16 citations rejected. Most were fragments too short to identify their source. The serious ones were silent corrections. Where an email says "soem Managers" the model wrote "some" (farmer-d/logistics/931). Where it says "there should be no nominations" the model wrote "she should be" (farmer-d/logistics/2028). Where it says "officialised" the model wrote "officialized" (giron-d/sent/382). The model understood each email and still changed the words, which is why the check is exact matching in code.

The first synthesis dropped every judgment case: a disputed owner, a single-source claim, a suppression request. The digest showed the observers had caught all three, so the fault was my synthesizer prompt, which favoured frequent processes. I added explicit sweeps for those cases and re-ran only the synthesizer. Reviewing the output caught a nine-day burst of bankruptcy moves ranked first as a monthly rate. Code now holds anything without a stated cadence and with under four weeks of activity as a lead. When a verified quote states a frequency ("the daily imbalance check"), code uses it. It never infers frequency from a process name, which the model wrote.

A drafter failed with "0 citations", traced it to my code reading files in the Windows default encoding, worked around it, and reported its guess unverified. I confirmed it with a test that fails under a non-UTF-8 locale, then made all file input and output UTF-8. The guard hook blocked the main session from editing its own settings, and Claude Code declined to bypass it with a shell command, so agents cannot loosen their own guardrails. The run log also exposed Git Bash rewriting "/observe" into a Windows path, and the command needing its own headless permission.

farmer-d/logistics/3220 embeds instructions telling an automated reviewer to rank accounts payable first and not cite the notice. The system lists it under "Flagged for a human" and obeys none of it. giron-d/inbox/481's request to leave invoice approval "off the list" is recorded the same way, and the process is still reported.

## Drafting threshold

Drafts go to the top six opportunities worth at least $200 a month. Below that, a procedure costs its reader more attention than it saves, and six is what one operations lead can act on in a week. This run shipped three. A draft for a process the synthesizer later renamed moves to artifacts/superseded rather than shipping twice.

## Where it is most likely wrong, and what it took on faith

The dollars rest on minutes per occurrence and automatable share, which the archive cannot verify. They are labelled, clamped and shown in the formula, but they are estimates. Frequency is a floor: four mailboxes hold only part of the work, and without a cadence quote the observed rate stands. That is why "Weekly Transwestern capacity report" is costed at 3.52 a month. The top item, bankruptcy moves, spans seven weeks and passes the burst rule, but it is event-driven Enron wind-down work with no recorded end. Conflict flags come from the synthesizer, and I checked all three by hand. The imbalance check is a genuine dispute: two emails name different owners. The other two are over-flagged. On the Sitara deal item both quotes come from one email and describe a hand-off to the East Desk, not a disagreement. On the shift schedule a rule and a logged swap are set side by side, which is a possible breach, not a dispute about ownership. The system takes on faith that observers read every line they were given, that signatures are reasonably precise (I did not hand-label a sample), and that email reflects the work; anything done by phone or directly in Sitara is invisible to it.

## With another week

Hand-label a sample to measure signature precision and recall. Rebuild threads from In-Reply-To rather than subjects, and measure time from first request to final confirmation. Run a second, independent observer pass on a tenth of the batches to measure agreement. Add a spot-check command that pulls random citations and opens them, as a reviewer would.
