# reservations

Owns common areas, reservation requests and their approvals.

- **Answers to others:** nothing.
- **May import from:** `residents`, `account_status`, `communities`, `identity`, `notifications`, `shared`.
- **Permissions:** `reservations.request`, `reservations.approve`.

## Rules

- A time slot of a common area has at most one approved reservation (rule 15): a Postgres exclusion constraint over time ranges. Pending ones may overlap.
- The resident sends the request; the administrator approves it or rejects it with a reason.
- When a reservation is approved, every pending one that overlaps it is rejected automatically, and whoever asked is notified.
- Time slots start on the hour and are stored as a time range in UTC.
- **One actor per unit (author, 2026-12-07):** the occupant reserves: the tenant while the unit has a tenancy, otherwise the owner; never both at once. Decided in `residents/CLAUDE.md`, "While a unit is leased".
- The reservation belongs to the unit: it is not lost when an owner is removed. A tenant's future reservations are dropped when their lease expires.
- **(Approved 2026-12-04)** A tenant's request is refused at request time through `residents.api.has_unit_access`, and their future reservations are dropped by the `TenancyEnded` reaction, which may run up to one cron tick late. The exclusion constraint needs the `btree_gist` extension, created by the first migration that uses it (M8.1); the production host is checked in M15.

## Configurable per common area

| Rule | Default |
| --- | --- |
| Minimum duration | 2 hours |
| Maximum duration | 6 hours |
| Turnaround time | 0 hours |
| Reservations per unit per month | 2 |
| Reserving requires good standing | Yes |
| A tenant may make reservations | Yes |

Also per area: minimum advance notice and opening hours. Reservation rules are good candidates for Strategy.

## Known cost of the MVP

With free-form ranges, 1-hour gaps that nobody can book may appear. If a community needs it, a fixed-block mode can be offered later.

## Tests (C)

- Same slot: 2 administrators approve different requests for the same hall and hour at once; 1 approved, the rest rejected with a notification.
- Out of 10 requests for the same slot, 1 ends up approved.
