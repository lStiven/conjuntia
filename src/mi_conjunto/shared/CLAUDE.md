# shared

Generic utilities with no business rules: clock, internal events, job queue, errors and pagination.

- **May import from:** no other module.
- **Used by:** everyone.

## Rules

- If something has a business rule, it does not belong here. This module is not a junk drawer.
- **Clock:** the `Clock` port. In production it returns the real time in UTC; in tests, a time the test moves forward. It is the only source of time for every module's domain.
- **Internal events:** the publisher does not know who reacts. A reaction that must be consistent right now runs in the same transaction as the fact; one that can take a while goes through the queue.
- **Queue:** a Postgres table read with `FOR UPDATE SKIP LOCKED`. At most 5 attempts with Fibonacci backoff (1, 1, 2, 3 and 5 minutes); after that the job stays as failed with its error saved.
- Pending work is saved in the same transaction as the fact that caused it.
- The instance may be asleep: nothing correct depends on a process being awake. Jobs live in the database.

## Tests

- The test clock lets a test simulate months in milliseconds.
- Two workers never take the same job from the queue and never wait on each other.
