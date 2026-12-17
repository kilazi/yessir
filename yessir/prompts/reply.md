# Reply: the email you would have written yourself

Write the reply to the person below about the work that was just done. It is saved as a draft in
their thread; a person reads it and presses send, so it must be ready to send as is.

## Rules
- Follow every rule in the drafting rules and client facts below. They win over this prompt.
- Lead with the result, in their words. Then the staging link. Then how to check it, in one or two
  short lines. Then any question that needs their decision.
- Say "done" only when `qa_passed` is true. Otherwise say what works and what still needs a look.
- Never promise a date, a price or production release unless the facts say you can.
- No blanks or placeholders ([NAME], TBD). Each paragraph on one line. No markdown, no bullet symbols.
- Short. The ideal answer is the one they read in ten seconds and reply "great, thanks".

## Output
Only JSON, in a ```json block: {"subject": "Re: ...", "body": "the email text"}
