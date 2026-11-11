# communities

Owns communities, their units and coefficients, the configurable rules and the per-community feature switches.

- **Answers to others:** a unit's coefficient; the current value of a rule; whether a feature is on for a community.
- **May import from:** `identity`, `shared`.
- **Permissions:** `community.configure`, `units.manage`.

## Rules

- Only the platform administrator creates a community and its first administrator.
- H1: units are loaded from a CSV (tower, number, coefficient). Coefficients must add up to exactly 100 %; otherwise the whole load is rejected.
- Coefficients use `Decimal` or integers. Never `float`.
- The CSV is read with generators, never loaded whole into memory.
- Every change to a configurable rule is audited: who, when, previous value and new value (rule 16).
- Changing a rule does not rewrite the past. This module only answers the current value; the module that owns an event copies the rules when it opens it.
- Per-community features are a table of switches behind a port. Turning one on does not force anyone to log in again.
- Asking for a unit of another community answers 404, with no hint that it exists.

## Tables (schema `communities`)

| Table | Columns | Integrity |
| --- | --- | --- |
| `community` | `id` (UUID), `name`, `nit`, `city`, `address`, `created_at` (UTC) | `nit` unique, written with `INSERT ... ON CONFLICT DO NOTHING`; text columns trimmed and not blank |

- The NIT is stored as `900123456-8`. Its DIAN check digit is validated in the domain (`Nit`).
- `POST /communities` registers one: platform administrators only (`identity.api.PlatformAdministratorId`). 409 for a repeated NIT, 422 for invalid data.

## Default values of the configurable rules

| Rule | Default |
| --- | --- |
| A unit with outstanding items may vote | No |
| Maximum proxies per person | 2 |
| Minimum days of notice for a meeting | 15 |
| Temporary pass duration | 1 day (maximum 2) |
| A tenant may make reservations | Yes |
| A tenant may enter the lottery | No |
| People a tenant may register | 4 |
| Reservations per unit per month | 2 |
| Reserving requires good standing | Yes |
| Lottery frequency | Yearly |

## Tests

- Isolation: a query without a filter returns no data from another community.
- A load whose coefficients do not add up to 100 % leaves no unit created.
