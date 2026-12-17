# Client facts (example)

Copy to client.md (any name without ".example") and fill in. Every file in this folder is given to
the doer and the reply writer. Each fact has a "Second check" line: how to re-verify it before it is
used, because facts go stale and a stale fact in a reply is worse than none.

## Who
- Ember & Oak Coffee, a small roaster with an online shop. Main contact: Priya (owner). Sam tests on iPhone.
  Second check: the sender's signature in the newest email.

## Environments
- Staging: https://staging.example.com, deployed by `make deploy-staging` from any branch.
  Second check: the deploy command's last line prints the URL; use that, not this note.
- Production releases happen only after the client writes "approved" in the thread.
  Second check: search the thread for "approved" newer than the staging link.

## Product rules
- A customer must never see another customer's orders or address. Any change to order pages needs a test for it.
  Second check: run the access tests (`make test-access`) on the branch.
- Prices, discounts and shipping thresholds are set by the client; never change a number customers see without a request.
  Second check: the request quotes the new number in writing.

## Tone
- Priya prefers short replies with the link first. Sam wants the exact steps to try.
  Second check: the length of their own last three emails.
