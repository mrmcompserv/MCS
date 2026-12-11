# Complaint Clock Keeper

## Problem statement

A fictional complaints analyst needs to log a complaint, obtain a controlled
classification, and know the 56-calendar-day response deadline. The system must
keep acknowledgement drafts and approvals inside a human-review boundary.

## V1 stories

1. **Synthetic intake and ticket ID** — Given fictional complaint data, when a
   ticket is submitted, then the app persists the text, date, channel, and a
   unique ID.
2. **Controlled classification** — Given complaint text, when it is classified,
   then only approved labels are returned.
3. **Deterministic deadline** — Given a received date, when the ticket is
   created, then the deadline is exactly 56 calendar days later.
4. **Acknowledgement draft** — Given a ticket, when it is created, then the app
   provides a draft that cannot be sent by the application.
5. **Human review and audit** — Given a pending ticket, when a reviewer approves
   it, then the approval is recorded in an append-only audit trail.
