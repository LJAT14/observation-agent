<!-- opp:daily-dpr-and-origination-pnl-reconciliation input:5cad0123e5fd386d -->
# SOP: Daily DPR approval and origination P&L reconciliation

## Purpose
Confirm each day that the preliminary DPR matches the P&L and open position, and that origination granted to each book equals origination recognized on that book's P&L. Chase any mismatch or missing DPR the same day.

## Owner
Owner to be confirmed. The archive does not name one person responsible. Draft assumption: the desk lead who replies to the preliminary DPR. Confirm this before first use.

## Trigger
- A preliminary DPR email arrives (daily), or
- No DPR has arrived by the usual time, or
- A book's P&L shows origination that does not match what was granted.

## Steps
1. Open the preliminary DPR for the day (subject like "Prelim ... DPR for [date]"). If none has arrived, go to step 7.
2. Compare the P&L in the DPR with your own P&L figures for the desk.
3. Compare the open position in the DPR with your own position. Record it as "net open position of ([x]) contracts" or "Open position is [x] contracts".
4. If both agree, reply "P&L is OK. Open position is [x] contracts." Stop here for the DPR.
5. If they differ, reply with your figure, for example "I show a net open position of ([x]) contracts", and name the book and the difference.
6. Reconcile origination for each book. List origination granted and origination recognized on the P&L. For any difference, email the book owner stating the book, the amount and the direction (recognized but not granted, or claimed more than granted).
7. Missing DPR: ask the sender "Did you ever send out the DPR for [date]?" and note the time asked.
8. Origination ticket not yet applied: ask whether the granted amount from the previous day's ticket was entered.
9. Log each mismatch until the sender confirms the correction. Re-check the next day.

## Exceptions
- New recipients of the daily report (for example a new desk): add them to the distribution so they receive the same DPR and check.
- A difference you cannot explain: do not approve; escalate to the person who prepared the DPR.
- Approving by reply is a judgment step and stays with a person even if the checks are automated.

## Done looks like
- A reply of OK (or a stated mismatch) is sent for the day's DPR.
- Every book's origination granted equals recognized, or each difference has an open email to the book owner.
- No DPR is left unaccounted for.

## Automation note
Generate the DPR check from the P&L and position data, and diff origination granted versus recognized by book daily, flagging only differences for review.

## Why
The preliminary DPR is sent for review and reply.

"Prelim Enovate DPR for 3-7-2001" -- [msg:giron-d/sent/161]

The reply approves P&L and states the open position.

"P&L is OK.  Open position is 39.0 contracts." -- [msg:giron-d/sent/476]

Mismatches are answered with the reviewer's own figure.

"I show a net open position of (15.9) contracts." -- [msg:giron-d/sent/478]

Origination granted versus recognized is checked between books.

"Intracentral recognized $11,812 origination on their P&L that was not granted" -- [msg:giron-d/sent/695]

"Central origination claimed $750 more than what was granted to them." -- [msg:giron-d/sent/677]

The report is daily.

"Fred Lagrasta (Middle Market NYMEX) will begin getting a daily report" -- [msg:giron-d/sent/343]

Missing items are chased by email.

"Did you ever send out the DPR for Feb 13th?" -- [msg:giron-d/sent/221]

"Did you grant the $750 in orig from the ticket I gave you yesterday?" -- [msg:giron-d/sent/675]
