# account_status

Owns each unit's outstanding items with their validity, and the port to the source of the account status.

- **Answers to others:** whether a unit was in good standing at a given moment.
- **May import from:** `communities`, `residents`, `identity`, `shared`.
- **Permissions:** `units.manage`.

## Rules

- Mi Conjunto handles no money. This module only records whether a unit has outstanding items; there are no amounts, payments or balances.
- H8: the administrator marks one unit at a time or uploads a CSV. Each outstanding item has a kind (administration fee, fine, other), a reason and a date.
- Each outstanding item is stored with its validity (`valid_from`, `valid_until`). The status at any past moment is queried by dates; it does not depend on a process running at that exact time.
- History is kept: outstanding items are closed, never deleted.
- The public question takes the instant as a parameter. It never uses the system time.
- **(Approved 2026-12-04)** Validity uses the system-wide convention in `shared/CLAUDE.md`: half-open `[valid_from, valid_until)` in UTC, and a date typed by the administrator means the end of that day in `America/Bogota`.
- The source of the account status is a port. Today there is a manual adapter; later there will be one for an accounting service (phase 8).

## Tests

- External account status: swapping the manual adapter for the simulated accounting service changes not a single line of the `assemblies` or `lottery` domain.
- A unit that gets into good standing after a given instant still shows outstanding items at that instant.
