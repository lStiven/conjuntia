# service_requests

Owns damage reports, complaints and their follow-up.

- **Answers to others:** nothing.
- **May import from:** `residents`, `account_status`, `communities`, `identity`, `notifications`, `shared`.
- **Permissions:** `service_requests.create`, `service_requests.handle`.

## Rules

- States: open, in progress, resolved or closed.
- Every state change goes into the history, with its assignee and date. The history is never edited.
- A service request is visible only to whoever created it and to staff with the permission. For any other user it answers 404, with no hint that it exists.

## Tests

- A resident cannot see another resident's service request in the same community.
- Invalid state transitions are rejected in the domain, without a database.
