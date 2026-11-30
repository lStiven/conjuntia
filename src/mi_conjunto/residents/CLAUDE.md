# residents

Owns person-unit relationships, households, leases, roles and permissions.

- **Answers to others:** whether someone owns a unit; whether they hold a permission in a community.
- **May import from:** `communities`, `identity`, `shared`.
- **Permissions:** `units.manage` (owners), `unit.administer` (household, tenants), `community.configure` (roles and assignments).

## Model

- A person's roles in a unit come from a relationship with a kind and a validity period: `person_unit (person, unit, kind, valid_from, valid_until)`, where kind is owner, tenant or household. One person can hold all three.
- A role is a name with permissions from the catalogue. It is assigned permanently or with an expiry date.
- The proxy holder does not live here: a proxy belongs to the `assemblies` module.

## Rules

- Only the administrator registers owners. At most 2 per unit (rule 1).
- Household: at most 4 per unit, not counting the owners (rule 2). A minor is registered without an account and only shows up at the gatehouse.
- Both rules above count rows: `SELECT ... FOR UPDATE` on the unit before counting and inserting.
- A tenant's access expires on its own when the lease ends, and with it everything they created: their household, their passes and their future reservations (rule 3). The owner can extend the lease before it expires.
- A tenant never votes, unless the owner names them proxy holder.
- Removing someone means closing their relationship with a `valid_until` date. Rows are never deleted.
- Expiries are checked on every request, not by a scheduled process: the instance may be asleep.
- Revoking a permission, or a lease or pass expiring, takes effect in under 1 minute, even if the token is still valid (rule 6).

## Permission cache

- Shared by every instance, with each permission's expiry date.
- After a change is committed to the database the entry is deleted; it is not updated.
- If the cache fails, the database is queried. Access is never granted by default.

## When an owner is removed

This module publishes the `OwnerRemoved` event and does not know who reacts.

| Item | Rule |
| --- | --- |
| Household | Only the members that owner registered are removed |
| Tenant | The lease stays valid by default; the administrator may shorten it |
| Proxies, passes and QR codes | `assemblies` and `gatehouse` void them when they react to the event, in the same transaction |
| Reservations and parking spot | They stay: they belong to the unit |
| Unit without an owner | Managed by the administrator; nobody new is registered and the unit does not vote |

## A person with several units

- (2026-11-30) A person has one account and one `person_unit` row per unit and kind; each unit keeps its own coefficient, a person has none.
- (2026-11-30) Web view (option C): the home shows one card per unit (role, coefficient, standing); sections that act on one unit (reservations, passes, requests) use a unit selector; the vote screen lists one row per unit with its coefficient and its own vote button. Votes are never merged across units.
- **Open:** whether to show a consolidated total of the person's coefficients (informational only, never used to vote). Not decided; do not build it until the author approves.

## Tests (C)

- A unit never ends up with 3 owners (H2).
- Fifth household member: 2 owners add the fifth member at the same time; there are never 5 (H3).
- Expired lease: once the simulated end date passes, the tenant, their household and their passes stop working in under 1 minute.
