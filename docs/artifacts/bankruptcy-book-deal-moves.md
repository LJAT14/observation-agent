<!-- opp:bankruptcy-book-deal-moves input:a8f442ab4114bee5 -->
# SOP: Move terminated-counterparty deals to bankruptcy books

## Purpose
Move the deals of terminated counterparties from the NG-Price book into the bankruptcy books, retranslate, and confirm the result, even though lists arrive in repeated, revised batches.

## Owner
Estate risk team (per the opportunity record). No conflicting owner was found in the evidence.

## Trigger
A message from a risk group that lists counterparties or deals to move into the bankruptcy books, including "more" or "stragglers" follow-up lists.

## Steps
1. Log the incoming list: sender, date, and whether it names counterparties or individual deals.
2. Check each counterparty against the current termination list. Set aside any that are not on it and ask the sender to confirm.
3. Check the list against earlier lists. Remove deals already moved and flag any that conflict with a previous batch.
4. Move the validated deals from NG-Price to the Bankruptcy book.
5. Start the retranslation. Large batches take a while, so tell the requester when it starts and when it ends.
6. Build a reconciliation file: deals requested, deals moved, deals set aside, with reasons.
7. Send the reconciliation file to the requester and ask: "Is this the last list we are going to get?" Record the answer.
8. When a further list arrives, repeat from step 1.

## Exceptions
- List is incomplete or revised: reconcile against the earlier batches and report the differences. Do not silently overwrite.
- Counterparty not on the termination list: hold it and ask before moving.
- Very large volume: retranslation can take long. Give the requester an expected completion time before they ask.
- No confirmed end of lists: keep the SOP open and ask for confirmation at each batch.

## Done
Every deal on the list is either moved and retranslated or on the set-aside list with a reason. The reconciliation file has been sent. The requester has confirmed whether more lists are coming.

## Why
The work arrives as a stream of lists.

"Please move the following six counterparties from NG-Price to Bankruptcy." — [msg:giron-d/inbox/84]

"Here are more deals that need to be moved into the bankruptcy books." — [msg:giron-d/inbox/105]

"Here are a few more stragglers to move into the bankruptcy books:" — [msg:giron-d/inbox/57]

Moves are large, and the retranslation is slow.

"2923 deals with NG-PRICE book attached have been moved to the Bankruptcy book" — [msg:giron-d/inbox/82]

"There are more than 10,000 deals and it's going to take a while to complete the retranslation." — [msg:giron-d/inbox/94]

The end of the lists is unclear, which is why step 7 asks.

"Is this the last list we are going to get?" — [msg:giron-d/inbox/95]
