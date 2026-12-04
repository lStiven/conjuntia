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

Superseded (approved 2026-12-04): there is no cache in the MVP, and no shared cache was built. See "Permissions per request, no cache" below.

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
- (2026-12-04) No consolidated total of the person's coefficients is shown: votes stay one per unit and nothing adds them up.

## Design (approved 2026-12-04)

Not built yet; milestone M8. Where this section contradicts a line above it, this section wins.

### Two kinds of permission

- **Staff permissions** are granted by roles: `community.configure`, `units.manage`, `events.convene`, `reservations.approve`, `service_requests.handle`, `gatehouse.operate` (later `announcements.publish`).
- **Unit capabilities** are not granted by roles: they follow from the `person_unit` kind through one fixed matrix in `domain/` (capabilities: administer household, authorise visitors, vote, request reservations, create service requests, enrol in the lottery). A tenant's reservations and lottery access also depend on `community_rules`. `unit.administer`, `access.authorize`, `assembly.vote`, `reservations.request`, `service_requests.create` and `lottery.enrol` are unit capabilities.
- The catalogue of staff permissions is a `StrEnum` in `domain/permissions.py`, exported by `api.py`; every consumer is above this module, so it imports the names. A test fails when any module's `CLAUDE.md` lists a permission that is not in the catalogue.

### Request pipeline

`CommunityAccess(permission)` replaces `CommunityContext` on every `/communities/{community_id}/...` route, in this fixed order (a test pins it):

1. Authenticate; the account is read and must be active.
2. Set `app.account_id`, transaction-local and re-applied after a mid-request commit, like `app.community_id`.
3. Look the community up in `membership`. Absent: `404`, the same answer as a community that does not exist.
4. Set the community context from the same path parameter.
5. Load in one query the person, the roles and the unit relations valid at `clock.now()`. No valid role and no valid relation: `404` (an expired tenant is no longer a member).
6. The route's required permission is missing: `403`.
7. The handler receives an immutable `Actor` (account, person, community, permissions, unit relations).

A platform administrator skips 3 and 5 and holds every staff permission (`Actor.is_platform`, recorded in every audit row). Reason: onboarding loads a new community's units before its administrator exists.

### Permissions per request, no cache

- Every request reads permissions from PostgreSQL: one indexed query. A revocation or expiry is effective at once, so rule 6 holds with margin, and there is no invalidation to get wrong. About 20 requests per second at the 1,200-unit stampede.
- Behind a `PermissionSource` port. If the M15 load test shows the lookup is a bottleneck, add an in-process cache with a TTL of at most 15 seconds; a shared cache only if that is not enough. This closes the open decision about where a shared cache lives.

### Tables (schema `residents`, all with `community_id`, RLS and composite keys)

- `person`: `id`, `account_id` (NULL), `full_name`, `document_type`, `document_number`, `is_minor`, `invited_email` (NULL), `created_at`. `UNIQUE (community_id, account_id)` where not null; `UNIQUE (community_id, document_type, document_number)` where not null; `CHECK (is_minor OR document_number IS NOT NULL)`; `CHECK (NOT is_minor OR account_id IS NULL)`. A minor is a flag the sponsor declares, not a birth date. The document is never logged and only `units.manage` holders read it.
- `person_unit`: `id`, `person_id`, `unit_id`, `kind`, `slot`, `sponsor_person_id` (NULL), `valid_from`, `valid_until` (NULL). Validity is the half-open range `[valid_from, valid_until)`. Held by the database: `EXCLUDE USING gist (community_id WITH =, unit_id WITH =, kind WITH =, slot WITH =, tstzrange(valid_from, valid_until) WITH &&)`, with `slot` checked to 1..2 for owners, 1..4 for household and 1..6 for tenants; and a second exclusion on `(unit_id, person_id, kind)` so nobody holds a role twice. Needs `btree_gist`.
- `membership`: `account_id`, `person_id`, written with the person's link to an account; unique on `(account_id, community_id)`. Ids only, no personal data. Two permissive policies: the standard one for everything, and `FOR SELECT USING (account_id = NULLIF(current_setting('app.account_id', true), '')::uuid)`. This is the second named exception of the RLS meta-test, tied to this table like `shared.job` (see `communities/CLAUDE.md`). `GET /me/communities` joins it with `communities.community`. Known limit: a former tenant still sees the community name in the picker; entering it answers `404`.
- `role`: `id`, `name`, `permissions` (`text[]`, validated against the catalogue in the domain). `role_assignment`: `person_id`, `role_id`, `granted_by`, `valid_from`, `valid_until` (NULL, permanent).
- `change_log`: append-only (no `UPDATE` or `DELETE` for the application role): who, when, subject, action, ids and dates only, never documents.

### `person_unit` rules

- Registering an owner or household member takes the unit's row under `SELECT ... FOR UPDATE` and the lowest free slot, so concurrent callers queue instead of failing; the exclusion constraint is the backstop. The `(C)` tests assert the constraint as well as the lock.
- The household cap of 4 counts every household row of the unit, whoever registered it; `sponsor_person_id` is the owner or tenant who did. A tenant's household counts inside the same 4.
- A tenant has a mandatory `valid_until`. At most `max_tenants_per_unit` active tenants per unit (community rule, default 2, range 1 to 6; the number is a default chosen at design time, not the project document's, and changing it needs no migration).
- A person may not be owner and tenant, nor owner and household, of the same unit at the same time.
- A household member registered under a tenant gets `valid_until` equal to the tenant's. Extending the lease (owner or administrator, only before it expires) updates both in one transaction, so a lease ending needs no process to stop the household.
- Removing someone closes `valid_until`. Removing an owner closes only the household members that owner sponsored.
- Registering a person takes name, document and, for an adult, an email. If the email already has an account (`identity.api`), the person is linked at once and the `membership` row written. Otherwise `invited_email` is set and the invitation sent; when identity publishes `InvitationActivated` (internal event) this module links the person, writes `membership` and clears `invited_email`.

### M8.1 decisions (approved 2026-12-04)

Where these contradict a line above, these win.

- **Scope:** M8.1 builds domain, tables, use cases and `api.py`, tested against PostgreSQL, with no routes: the routes come with `CommunityAccess` in M8.2, so the contract changes once.
- **Accounts:** linking a person to an existing account, the invitation, `membership` and the `InvitationActivated` reaction all come in M8.2. In M8.1 an adult is stored with `invited_email` and no account.
- **Who registers:** the administrator registers owners (rule 1). **Only the unit's owner registers a tenant**; the administrator does not. Extending a lease stays owner or administrator; the administrator may shorten it (see "When an owner is removed").
- **Household sponsor is mandatory:** every household row names the active owner or tenant of that unit it belongs to. When the administrator registers a household member, they choose that sponsor. Owner and tenant rows have no sponsor (`CHECK`).
- **Unit without an active owner:** no new tenant and no new household member is registered; owners can be. Relations already valid continue.
- **A minor is only ever household:** never owner or tenant, so every owner and tenant has (or will have) an account.
- **Document types:** `CC`, `CE`, `TI`, `PA`, `PPT` (cédula de ciudadanía, cédula de extranjería, tarjeta de identidad, pasaporte, Permiso por Protección Temporal), held by a `CHECK`. A new type needs a migration.
- **A tenancy may start in the future:** the owner gives a start date, today or up to 90 days ahead (`MAX_LEASE_START_AHEAD`, a domain constant; a per-community rule later if needed). A typed start date means the start of that day in `America/Bogota` (`shared.domain.time.start_of_local_day`). The future tenancy holds its slot only over its own range, so an outgoing and an incoming tenant can share a slot. Access is still the request-time check, so nothing activates it. The tenant's household inherits the tenant's range. Owners and owner-sponsored household start when registered. A tenancy cancelled before it starts is closed with `valid_until = valid_from` (an empty range, never deleted), so `CHECK (valid_until >= valid_from)`. The cross-kind rule (not owner and tenant, nor owner and household, of one unit) is checked over the whole range, under the unit's lock.

### Roles

- Two system roles per community, created on first use and idempotently: `administrator` (every staff permission, immutable) and `guard` (`gatehouse.operate`). Administrators with `community.configure` may create more roles from the catalogue.
- An assignment is permanent or ends on a date (see time below). Only a person with an account holds a role.
- A community always keeps at least one active administrator: removing or ending the last one is refused under `FOR UPDATE` on the role row (`(C)`).
- The first administrator: platform-only `POST /communities/{community_id}/administrators` (name, document, email) creates the person, seeds the system roles, assigns `administrator` and follows the link-or-invite path above. Later residents are invited by community administrators, not by the platform.

### Time and expiry

- A calendar date typed by a person means the end of that day in `America/Bogota`: `valid_until` is the next local midnight (`shared.domain.time.end_of_local_day`, see `shared/CLAUDE.md`).
- Enforcement is the query of the request pipeline and needs no event. `OwnerRemoved` is published synchronously in the closing transaction.
- `TenancyEnded(person, unit)` is published by a recurring global job (the M7 mechanism) that takes tenancies whose end passed and have no `ended_published_at`, with `FOR UPDATE SKIP LOCKED`. `reservations` and `gatehouse` react by voiding future reservations and passes. If the job is late, those modules' request-time check through `api.has_unit_access` still refuses the person, so correctness never waits for the job.

### `api.py` (planned)

`Permission`, `PersonId`, `Actor`, `CommunityAccess`, `is_owner(session, community_id, person_id, unit_id, at)`, `has_permission(...)`, `has_unit_access(session, community_id, person_id, unit_id, at)`, `audience(session, community_id, scope)` (persons ordered by tower and unit number: the whole community, a tower, given units or given persons), `OwnerRemoved`, `TenancyEnded`.

## Tests (C)

- A unit never ends up with 3 owners (H2); also when the code path skips the lock, because the exclusion constraint refuses it.
- Fifth household member: 2 owners add the fifth member at the same time; there are never 5 (H3); also without the lock.
- The last administrator of a community is never removed: two administrators remove each other at once, one stays.
- Expired lease: once the simulated end date passes, the tenant, their household and their passes stop working in under 1 minute.
