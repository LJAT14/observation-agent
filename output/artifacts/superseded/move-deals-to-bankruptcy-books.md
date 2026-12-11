<!-- opp:move-deals-to-bankruptcy-books input:2bb6f0e3ad7c6e57 -->
# SOP: Move terminated-counterparty deals into bankruptcy books

## Purpose
Move deals for terminated counterparties out of NG-PRICE and other books into the bankruptcy books, retranslate them, and confirm that every deal and leg on the list was handled. The aim is one validated, reconciled pass for each list. This replaces repeated manual passes on partial lists.

## Owner
Owner to be confirmed. The evidence names no owner for this task. Step 1 settles it.

## Trigger
A credit or risk email arrives with a list of deals or counterparties to move into the bankruptcy books. Lists arrive in batches, so treat each email as one run.

## Steps
1. Settle ownership. Before the first run, the group sending the lists and the group running the moves agree in writing on one named person who runs the move. Record that name at the top of this SOP.
2. Save the list from the email or attachment. Note the sender, the date and the source book (for example NG-PRICE).
3. Validate the list against the current book extract. Check that every deal id and leg id exists. Flag any id that is not found.
4. Ask the sender about gaps. If a known deal is missing from the list, or an id does not match, reply to the sender and ask why before moving it.
5. Move the validated deals into the bankruptcy books.
6. Retranslate the moved deals.
7. Add the batch to the cumulative deal report, which lists every deal moved so far.
8. Send a reconciliation reply to the sender. List the legs moved and the legs missing or not found. Copy the risk groups the list was forwarded to.
9. Ask the sender whether more lists are coming, and log the answer. Late "stragglers" are normal, so keep the run repeatable.

## Exceptions
- Deal or leg ids not in the extract: do not guess. List them as missing in the reconciliation and ask the sender.
- Deal absent from the list but expected: raise it with the sender before closing the batch.
- Counterparty termination status is unclear: the termination decision belongs to credit. Do not move the deal until credit confirms.
- A list forwarded down to risk groups: reconcile against the original list, not a forwarded copy.

## Done looks like
- Every deal and leg on the list is either moved and retranslated, or named as missing in the reconciliation.
- The cumulative deal report includes the batch.
- The sender has the reconciliation, and has said whether more lists are coming.

## Automation note
A script could take the termination list, validate deal and leg ids against the book extract, move them, log the cumulative report and email the moved-versus-missing reconciliation. The termination decisions stay with people.

## Why
Lists arrive repeatedly and in pieces.

"Here are more deals that need to be moved into the bankruptcy books." -- [msg:giron-d/inbox/105]

"Here are a few more stragglers to move into the bankruptcy books:" -- [msg:giron-d/inbox/57]

Counterparties are moved out of NG-Price.

"Please move the following six counterparties from NG-Price to Bankruptcy." -- [msg:giron-d/inbox/84]

Physical gas deals are included too.

"Attached are some additional phy gas deals that need to be moved over to the bankruptcy books." -- [msg:giron-d/inbox/46]

Completeness is in doubt, which is why the validation and reconciliation steps exist.

"Is this the last list we are going to get?" -- [msg:giron-d/inbox/95]

"can you tell me why EH6453.2 is not on the list?" -- [msg:giron-d/inbox/42]
