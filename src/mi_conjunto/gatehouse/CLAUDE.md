# gatehouse

Owns visitors, temporary passes, QR codes, packages and the gate log.

- **Answers to others:** nothing. No module depends on this one.
- **May import from:** `residents`, `account_status`, `communities`, `identity`, `notifications`, `shared`.
- **Permissions:** `access.authorize`, `gatehouse.operate`.

## Rules

- Visitor: a single-entry QR code, valid for one day. Temporary pass: permissions for 1 or 2 days (configurable) to come and go several times (rule 4).
- "One entry per QR" is a unique constraint with `INSERT ... ON CONFLICT`. It is not solved by reading first and writing afterwards.
- Validating an entry answers in under 300 ms (p95) and says which unit the person is going to.
- Household members enter without authorization.
- When a package is registered, the resident gets a notification through the queue, never inside the request.
- Reacts to the `OwnerRemoved` event by voiding the passes and QR codes that person issued, in the same transaction.
- A tenant's passes stop working when their lease expires.
- Rate limit per user and per IP when generating passes.
- For visitors and minors, ask for the minimum, state what it is for, and allow their data to be deleted on request.

## Data lifecycle (approved 2026-12-04)

- A visitor's personal data (name, document) lives in a Postgres table that can be deleted on request. The append-only gate log holds an opaque `visitor_ref`, never the document, so deleting a person never edits the log.
- The "entries by document" index below uses `HMAC-SHA256(secret, document)` in place of the raw document in its key. Searching by document stays possible; reading one from the table does not.
- A tenant's passes are refused at request time through `residents.api.has_unit_access`, and voided by the `TenancyEnded` reaction.

## Gate log

- Every entry, exit and package goes into the gate log. It is append-only; it is never edited.
- When an entry is validated, a "pending gate log entry" is saved in Postgres, in the same transaction. A worker moves it to DynamoDB with retries.
- Every event carries a unique id so it is not duplicated if the worker retries.
- In DynamoDB it deletes itself after a year (TTL).

| Question | Partition key | Sort key |
| --- | --- | --- |
| A unit's movements, newest first | `COMMUNITY#12#UNIT#301` | timestamp + event id |
| Everything at one gate during a shift (index) | `GATE#2#2026-11-10` | timestamp |
| A person's entries by identity document (index) | `COMMUNITY#12#DOC#1020304050` | timestamp |

No question is answered by scanning the whole table.

## Decisions approved by the author (2026-12-08)

- **Who issues:** owners and tenants of the unit (through `residents.api`); household members do not.
- **Limit per unit:** 10 active visitor QR codes and 3 active temporary passes, both configurable per community rules and audited.
- **Visitor data:** only the name when issuing; the document is typed at the gate when the person enters and feeds the HMAC index.
- **Arrears do not affect the gate:** a unit in arrears issues and receives like any other; `gatehouse` does not import `account_status`. Confirm with the lawyer consulted for M11.

## Tests (C)

- Double QR: the same QR code scanned at 2 gates at once lets one person in, once.
- A 1-day pass stops working the next day (with the test clock).
