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

Milestone M8, built slice by slice (what M8.1 built is under "Relations of a unit: persistence and slots"). Where this section contradicts a line above it, this section wins.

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
- `role`: `id`, `name`, `permissions` (`text[]`, validated against the catalogue in the domain; only this column may be updated, never on a system role). `role_change`: the append-only history of those edits (see "Editing a role"). `role_assignment`: `person_id`, `role_id`, `granted_by`, `valid_from`, `valid_until` (NULL, permanent).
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
- **While a unit is leased (author, 2026-12-07):**
  - Household: only the tenant registers it. The owner registers none while a tenancy (current or future) exists; what the owner registered before the lease stays, shares the same 4 places, and the administrator may remove it.
  - A tenant is the holder, never also a household member of the same unit at overlapping times (`_EXCLUSIVE`), which also refuses a tenant sponsoring themselves.
  - Reservations: one actor per unit. The occupant makes them (the tenant while there is a tenancy), and the owner only when the unit has no current tenancy; never both. A unit capability of M8.2's matrix, applied to the unit's reservations in M13.
  - Entering the community: the owner keeps it. Voting stays with the owner or their proxy (assemblies, rule 9).
- **A lease end has a ceiling (2026-12-07, after a review finding):** no tenancy ends more than `MAX_LEASE_AHEAD` (5 × 366 days) from now; the domain refuses a later end with `RelationRefused`, so a request cannot reach a date `end_of_local_day` cannot represent. It is a technical ceiling, not a legal figure; the author has not stated a maximum lease length. The administrator may shorten any lease at any time (author, 2026-12-07); the change is audited in `change_log`.
- **A tenancy may start in the future:** the owner gives a start date, today or up to 90 days ahead (`MAX_LEASE_START_AHEAD`, a domain constant; a per-community rule later if needed). A typed start date means the start of that day in `America/Bogota` (`shared.domain.time.start_of_local_day`). The future tenancy holds its slot only over its own range, so an outgoing and an incoming tenant can share a slot. Access is still the request-time check, so nothing activates it. The tenant's household inherits the tenant's range. Owners and owner-sponsored household start when registered. A tenancy cancelled before it starts is closed with `valid_until = valid_from` (an empty range, never deleted), so `CHECK (valid_until >= valid_from)`. The cross-kind rule (not owner and tenant, nor owner and household, of one unit) is checked over the whole range, under the unit's lock.

### Lease renewal (approved 2026-12-04)

- A lease is never renewed by itself (Ley 820 art. 6 renews real contracts silently; here it must be confirmed). 90 days before a tenancy ends (or when it is registered, if it is shorter), its owners are notified to confirm. The notification is M8.5/M8.6 (expiry job and notifications to persons).
- **Only the owner confirms.** Renewing is extending the lease (the existing operation); the tenant is told. Not renewing is marking the tenancy "not renewing" (`ending_confirmed_at`). With no answer the tenancy ends on its date, with its household, passes and future reservations.
- **A successor needs the current tenant to be leaving:** a tenancy that starts after the end of a current tenancy of the unit is registered only if that tenancy is marked "not renewing". Tenants who live there at the same time (up to `max_tenants_per_unit`) need no mark.
- **An extension never overlaps a later tenant** (author, 2026-12-04): if the incoming tenant is late, the owner changes the incoming tenant's dates; the outgoing one is not extended over them.
- **A tenancy marked "not renewing" is never extended** (author, 2026-12-04, replacing "extending clears the mark"): once the owner and the tenant decided not to renew, nobody extends it, owner or administrator; the administrator may still shorten it. A late successor moves their own dates. Since a later tenant exists only after the earlier lease is marked, the "later tenant" check above cannot be reached through the use cases and stays as a defensive check.
- **Change dates of a tenancy that has not started:** the owner moves its start (and, if given, its end), with the same limits as registering it (start today or up to 90 days ahead); its household follows. A later end follows the rules of an extension (author, 2026-12-04): refused for a marked tenancy and over a later tenant. Logged as a lease change.
- **Who the household member is registered under (the sponsor; author, 2026-12-07):** the owner or tenant who registers a household member is that member's sponsor, and cannot name another person. An administrator (`units.manage`) registering on their behalf may name any owner or tenant of that unit in force, and the change log records both. While a unit is leased only the tenant sponsors (see above).

### Relations of a unit: persistence and slots (M8.1)

- **Tables:** `person`, `person_unit` and `change_log` in the `residents` schema, as above, with `ENABLE`+`FORCE` RLS and the approved policy. The application role has no `DELETE` on `person` and `person_unit` (closed, never deleted) and no `UPDATE` or `DELETE` on `change_log`; the migration revokes them and `scripts/app-role-grants.sql` repeats it. `person_unit.ending_confirmed_at` holds the "not renewing" mark, on tenancies only (`CHECK`). `change_log` columns: `id`, `community_id`, `at`, `by_account`, `action` (`person_registered`, `relation_started`, `relation_closed`, `relation_cancelled`, `lease_end_changed`, `lease_not_renewing`, `lease_dates_changed`, and since 2026-12-09 `staff_registered`), `person_id`, `unit_id`, `relation_id`, `kind`, `previous_from`, `new_from`, `previous_until`, `new_until`.
- **Changes:** the domain returns each change as `Change(relation, before)`; the repository's `save` writes all the relations of one decision, and the change log records `before` and after, at the instant the decision was taken (one clock read per use case, also for `OwnerRemoved.at`). Both exclusions are `DEFERRABLE INITIALLY IMMEDIATE` (2026-12-04, after a review finding): `save` defers them while it writes and sets them `IMMEDIATE` before returning, so a tenancy and its household moved together may trade slots, and a real clash is still answered inside `save` as `UnitFull` or `RelationConflict`. Every other write checks them per row. A `UnitRelations` object sees its own earlier decisions (new, closed and changed relations), so one decision may chain several.
- **Defensive checks of an extension:** a household member following the lease being household again later, or a slot taken after the current end, cannot be reached through the use cases today (a later tenant refuses the extension first), but the extension still refuses them under the lock, before writing anything.
- **No foreign key to `communities.unit`:** no foreign key crosses modules (the precedent of `changed_by` in communities and of `notifications.notification`). The unit is checked and locked through `communities.api.lock_unit` (`FOR NO KEY UPDATE`, 5 seconds, then `UnitBusy`); units are never deleted, and PostgreSQL holds it: the application role has no `DELETE` on `communities.unit` (migration and grants script; technical decision, 2026-12-07, after a review finding). Foreign keys inside the module are composite `(community_id, id)`.
- **The lock decides, the constraints back it up:** every change reads the unit's relations that have not ended only after locking the unit. The exclusions `ex_person_unit_slot` and `ex_person_unit_person_kind` refuse what a path without the lock would let through; the repository answers their violation as `UnitFull` or `RelationConflict`. The cross-kind rule (owner and tenant, owner and household) is held by the lock only.
- **Slots:** a new relation takes the lowest slot free over its whole range. When every slot of the kind is used at some point of that range it is refused, even if fewer are used at once (it needs future ranges: a future tenancy or its household, and slots freed and taken again around it).
- **An ended relation is no longer in the unit:** closing it again answers `RelationNotFound` (404), like an unknown one; M8.2's error contract keeps that.
- **Document number:** stored without the separators people type (spaces, dots, hyphens) and in upper case, 3 to 20 letters or digits (`CHECK`).
- **`by`:** every use case takes the acting account id for the change log. The rules that depend on who acts (only the unit's owner registers a tenant, an owner only extends a lease) take the acting person explicitly; the permission to call each use case comes with M8.2.

### Roles

- Two system roles per community, created on first use and idempotently: `administrator` (every staff permission, immutable) and `guard` (`gatehouse.operate`). Administrators with `community.configure` may create more roles from the catalogue.
- An assignment is permanent or ends on a date (see time below). Only a person with an account holds a role.
- A community always keeps at least one active administrator: removing or ending the last one is refused under a lock on the role (an advisory lock, see "Roles and administrators"; `(C)`, `tests/residents/integration/test_roles_concurrency.py`).
- The first administrator: platform-only `POST /communities/{community_id}/administrators` (name, document, email) creates the person, seeds the system roles, assigns `administrator` and follows the link-or-invite path above. Later residents are invited by community administrators, not by the platform.

### Roles and administrators (M8.2a, technical decisions, 2026-12-07)

- **Tables:** `role` (`id`, `community_id`, `name`, `permissions text[]`, `system`) and `role_assignment` (`id`, `community_id`, `person_id`, `role_id`, `granted_by`, `ended_by`, `valid_from`, `valid_until`), with RLS and composite foreign keys. `role`: the name is unique per community in any case (`UNIQUE` on `lower(name)`), at least one permission and all of them in the catalogue (`CHECK`). `role_assignment`: an exclusion on `(community_id, person_id, role_id, range)` so nobody holds a role twice at once; `ended_by` is set when someone ends it.
- **Immutable and append-only:** the application role has no `DELETE` on `role` or `role_assignment` (an assignment is ended). Since 2026-12-12 it may `UPDATE (permissions)` on `role` and nothing else (see "Editing a role"); the name, the community and `system` never change. Migration and grants script both say so.
- **The last administrator:** ending an `administrator` assignment first takes a transaction advisory lock on that role (`pg_advisory_xact_lock`, waiting at most 5 seconds, then `RoleBusy`), then counts the assignments in force; one or fewer refuses with `LastAdministrator` (409). `FOR UPDATE` is not used because it needs the `UPDATE` privilege that roles do not give. The `(C)` test holds the decision open after the count, so it fails when the lock is removed.
- **Who may grant (author, 2026-12-07):** nobody creates or assigns a role with a permission they do not hold; only an administrator assigns or ends `administrator`; nobody assigns a role to themselves. Refused with `RoleForbidden` (403). Since 2026-12-08 ending any assignment also needs `may_grant(role)` (see "Approved by the author (2026-12-08)"). The use cases take a `Grantor` (account, person or none for the platform, permissions held, whether administrator); M8.2c builds it from the `Actor`.
- **Administrators are permanent (author, 2026-12-07):** an `administrator` assignment never has an end date, so the guard cannot be sidestepped by assigning someone for a day, and nothing expires by itself into a community with no administrator. Any number of administrators may exist; at least one must stay. "Active" means an assignment in force; the state of the account is not looked at (the platform administrator can always create a new first administrator).
- **Audit:** `granted_by`, `ended_by` and the instants live on the assignment; since 2026-12-12 every edit of a role's permissions is a `role_change` row (see "Editing a role").

### Editing a role (technical decisions, 2026-12-12; the author chose "edit permissions, with history")

- **What changes:** only the `permissions` of a custom role (`PATCH /roles/{role_id}`, the whole new set). The name never changes. A system role answers 422 and the database refuses it too: the trigger `system_role_is_immutable` on `role` raises for any `UPDATE` of a row with `system` true (it is not `SECURITY DEFINER`).
- **History:** `role_change` (`id`, `community_id`, `role_id`, `previous_permissions`, `new_permissions`, `changed_by` account, `changed_at`), append-only like `change_log` (no `UPDATE` or `DELETE` for the application role), RLS and a composite foreign key to `role`; `previous <> new`, both in the catalogue and non-empty. The same permissions change nothing and write no row (200). Its migration refuses to downgrade while it holds rows.
- **Who may edit:** `community.configure`, plus every permission the role has now and every one it will have (`Grantor.may_edit`, 403): editing changes what everyone holding the role may do, so it needs what granting needs, in both directions. The effect is immediate (permissions are read on every request).
- **`(C)`:** the edit takes the role's advisory lock first (the one assignments use), then reads the role, so two edits at once are chained: the second one's "before" is what the first left (`tests/residents/integration/test_role_edit_concurrency.py`).
- **The grantor's authority is read again under the lock (technical decision, 2026-12-12, after a review finding):** the request's `Actor` was read before the role's lock, so a delegate could keep a permission in that copy after another administrator took it away by editing a different role the delegate holds, and then distribute it by editing, assigning or ending. `edit`, `assign` and `end` now take the role's lock first and then ask `GrantorSource.current` (`PostgresGrantors`, the same read as the request pipeline) for what the grantor holds at that instant; a platform grantor (no person) is unchanged. `end` takes the role's lock for every role, not only `administrator`, so the three use cases lock in one order and cannot deadlock. An edit that commits after the grantor's re-read is serialised after it, which is the same as the edit having come later. **Since the CodeRabbit review of PR #50 (2026-12-12):** the lock is one per community, not per role (a grantor's authority may depend on another role, so two delegates editing the roles each depends on would both pass under per-role locks), and the authority read again must still hold `community.configure`, whatever the target role holds. The downgrade of `b2e5a8d3c611` refuses while a row has `by_platform` true, like the other `by_platform` migration. `RoleBusy` answers 409 on every route that locks a role (`PATCH /roles`, `POST /role-assignments`, `.../end`, `POST /administrators`).
- **A platform action is recorded as one (technical decision, 2026-12-12, after a review finding):** `role_assignment.by_platform` and `role_change.by_platform` (migration `b2e5a8d3c611`, default `false`) say the platform acted. `Grantor.platform` carries it from `Actor.is_platform`. The lists show `granted_by_name` and `changed_by_name` as `null` for those rows even when the platform account is also a person of the community, as the coefficient history already does with its own `by_platform`. Rows written before the migration keep `false`: the fact was not recorded and cannot be reconstructed.
- **Not built:** retiring or renaming a role. A role that nobody should use any more has its assignments ended.

### Linking accounts to people (M8.2b, technical decisions, 2026-12-07)

- **`membership`** (`account_id`, `community_id`, `person_id`; primary key `(account_id, community_id)`, unique `(community_id, person_id)`, composite foreign key to `person`): the standard policy for everything plus `by_account`, `FOR SELECT USING (account_id = NULLIF(current_setting('app.account_id', true), '')::uuid)`. The meta-test allows that extra policy only on `residents.membership` (`EXTRA_SELECT`), only for `SELECT`, only with that text. The application role has no `UPDATE` or `DELETE` (migration and grants script): a tenant whose lease ended keeps the row and the pipeline answers 404 from the person's relations. `app.account_id` is set by `CommunityAccess` (M8.2c); until then nothing sets it.
- **Linking** (`application/links.py`): `Links.link` sets the person's `account_id`, clears `invited_email` and writes the membership in the caller's transaction. Only an adult with no account can be linked; an account has one person per community (`AccountAlreadyLinked`, 409), checked in the `UPDATE` itself so a refusal leaves the transaction usable, with the unique constraint as backstop for two links at the same instant. `People.register_person` links at once when `identity.api.account_id_for_email` finds an active account for the address.
- **Activation** (`adapters/reactions.link_waiting_persons`, subscribed in `main.py` to `InvitationActivated`): an activation has no community, so the reaction walks `communities.api.community_ids` and, inside `shared.api.in_community` (which clears the setting on exit), links the persons waiting for that very address whom staff vouched for (`link_on_activation`, see "Approved by the author (2026-12-08)" below). A person whose account already has another person in that community stays waiting: an activation never fails because of it. Cost: one query per community per activation; fine for the expected number of communities, and the alternative (a table of pending addresses) would add a second cross-community read that needs its own approved decision.
- **The address lock (C):** registering a person at an address and activating that address's invitation take the same transaction advisory lock (`identity.api.lock_address`, the one invitations already use). `IdentityAccounts.id_for_email` takes it before looking up the account, and `ActivateInvitation` takes it before it consumes the invitation (the order an invitation takes them, so they never deadlock). So the activation's account is either committed before the registration looks, or the activation waits for the registration and its reaction links the person: nobody vouched for by staff is left waiting at an address that has an account (a resident's own registration waits by design, see "Approved by the author (2026-12-08)"). `(C)`: `tests/residents/integration/test_links_concurrency.py`, which fails without the lock. Two links of one account at once leave one person: the unique constraint `uq_person_community_account` refuses the second and `PostgresPersonRepository.link` answers `AccountAlreadyLinked`.
- **`membership` names the person's own account:** its foreign key is `(community_id, person_id, account_id)` to `person`, so a person's account cannot change while a membership names it.
- **Limits, recorded (2026-12-07):** `account_id_for_email` finds only active accounts, so a person registered at the address of a disabled account waits (access fails closed anyway; re-enabling does not link them: the administrator removes and registers again). Registering a second person at an address whose account already has a person in the community is refused with `AccountAlreadyLinked` (409): one account has one person per community (`UNIQUE (community_id, account_id)`, approved design), so this is that rule, not a new one.
- **Who may walk the communities:** `shared.api.in_community` outside a request is a cross-community read; `tests/test_architecture.py` lists its only callers, `residents/adapters/reactions.py` and `residents/adapters/access.py` (the request pipeline), and fails for any other. The walk reads, in each community and under its own RLS context, only the persons waiting for the very address whose invitation was just activated.
- **No change-log row for a link:** the membership row and the person's `account_id` are the record, and `change_log` holds relations and registrations only.
- **Not in this slice:** sending the invitation when a person is registered (M8.3).

### Capabilities and the request pipeline (M8.2c-1, 2026-12-07)

- **Capability matrix (strict; author, 2026-12-07)** in `domain/capabilities.py`: an owner holds every capability, except that while the unit has a tenancy in force they do not request reservations; a tenant administers their household, authorises visitors, requests reservations and creates service requests, and enrols in the lottery only when the community rule `tenant_may_enter_lottery` is on (the module that asks passes it); a household member authorises visitors and creates service requests; nobody but the owner votes. Widening it is a business decision.
- **`CommunityAccess`** (`adapters/access.py`) runs the pipeline of "Request pipeline" in that order (a platform administrator on a community that does not exist gets the same 404, so nothing is written to a typo); a test spies the order (a stranger never gets the community context). Deviation from "one query": the standing is three indexed reads (roles, relations with the `leased` flag in the same select), still all inside the request. `Actor` has `has(permission)` and `can(capability, unit_id)`; a platform administrator holds every staff permission and no unit capability. A person with no valid role and no valid relation is answered 404; a member without the route's permission 403.
- **`app.account_id`** is set by `shared.api.set_account_context` (transaction-local, re-applied after a mid-request commit like the community) and cleared when the request ends.
- `tests/residents/unit/test_permission_catalogue.py` fails when a module's `CLAUDE.md` lists a permission that is neither in the catalogue nor a capability, and when a staff permission is listed by nobody.

### Role endpoints (M8.2c-2, technical decisions, 2026-12-07)

All under `/communities/{community_id}`, `responses=` declared and in `openapi.json`:

| Route | Who | Answers |
| --- | --- | --- |
| `GET /roles`, `POST /roles` | `community.configure` | 201; 403 a permission the creator lacks; 409 name taken in any case; 422 |
| `PATCH /roles/{role_id}` | `community.configure` | 200 with the role; 403 (a permission the editor lacks, before or after); 404; 409 the role is busy; 422 a system role or an empty or unknown set |
| `GET /roles/{role_id}/changes` | `community.configure` | the role's edits, newest first, with the name of the person the editing account has here (`null` for the platform); 404 |
| `GET /people` | `community.configure` | (2026-12-12) the community's persons by name, a page at a time: `q` (part of the name), `with_account`, `limit` (1 to 100, default 50), `offset`; answers `{items: [{id, full_name, has_account}], total, unlisted_household_members}`. Adults only, a name and whether there is an account, never a document or an address. For choosing who receives a role. **Minors are never named (author, 2026-12-12):** `unlisted_household_members` is how many the community has, for the whole community and ignoring `q` and `with_account`, so a search cannot tell whether a name is one of them; the web says "n personas más del núcleo familiar", not "menores". Their names are in their unit (`GET /relations`, for whoever manages it or lives there) |
| `GET /role-assignments` | `community.configure` | the assignments in force now, with `person_full_name` and `granted_by_name` (the person the granting account has here; `null` when the platform granted) |
| `POST /role-assignments` | `community.configure` | 201; `until` is a calendar day, the end of that day in Bogotá; 403 (a permission the granter lacks, `administrator` by a non-administrator, to oneself); 404; 409 (holds it then); 422 (an `administrator` is permanent) |
| `POST /role-assignments/{id}/end` | `community.configure` | 200; 409 the last administrator or the role is busy; 403; 404 |
| `POST /administrators` | platform only | 201 `{person_id, assignment_id}`; 409 the document is registered, the address has no account, or its account already has a person here; 404 unknown community; 422 |

- **The first administrator needs an account already:** only a person with an account holds a role, so the platform invites the address first (`POST /identity/invitations`) and calls this once it is activated; the person is then linked at once. Without an account it answers 409 and writes nothing. (The identity design said the platform keeps its own invitation endpoint for first administrators; this is that flow.)
- Lists are not paginated: a community has a handful of roles and assignments in force.
- `Actor.grantor()` builds the `Grantor` of the role use cases from the request's actor; `Standing.administrator` says whether the person holds the system role.

### The people of a unit: endpoints (M8.2c-3, technical decisions, 2026-12-07)

Under `/communities/{community_id}/units/{unit_id}` (`routes_people.py`; every body that names a person is either `{person_id}`, only for `units.manage`, or `{person: {...}}`, which registers them and links an existing account in the same transaction, so a refusal writes nothing):

| Route | Who | Notes |
| --- | --- | --- |
| `GET /relations` | `units.manage`, or anyone with a relation to the unit | names, kinds, dates and the "not renewing" mark, plus `is_minor` and `has_account` (2026-12-12, the only two account states the web tells apart; an adult waiting for an invitation has none yet); never a document or an address; 403 otherwise |
| `GET /coefficient-changes` | `units.manage` | (2026-12-12) the unit's audited coefficient changes from `communities.api.unit_coefficient_changes`, newest first: both coefficients as six-decimal strings, `changed_by`, `changed_by_name` (the person that account has here, `null` when the platform changed it), `by_platform`; 404 for a missing or another community's unit. It lives here, not in `communities`, because only `residents` knows names |
| `POST /owners` | `units.manage` | rule 1 |
| `POST /tenants` | an owner of the unit (not the administrator) | `start` today to +90 days, `end` a day; the lease ends at the end of that day in Bogotá |
| `POST /household` | the owner while the unit is not leased, or the tenant, under themselves; `units.manage` names `sponsor_person_id` | rule 2; a minor needs neither document nor email |
| `POST /relations/{id}/close` | `units.manage`, or the sponsor of that household member | ends it now (cancels it if not started) and the household it sponsored; an ended one answers 404 |
| `POST /relations/{id}/lease-end` | an owner extends; `units.manage` also shortens | never a lease marked "not renewing" |
| `POST /relations/{id}/not-renewing` | an owner | a successor may follow |
| `POST /relations/{id}/lease-dates` | an owner | only a tenancy that has not started |

- Domain refusals map to 404 (unit or relation not found), 422 (a rule refuses data or dates), 409 (a cap, an excluding relation, a registered document, a busy unit). The route answers 403 when the actor has no relation or permission that could do it; a refusal that depends on the unit's state is the domain's 422 by design (an owner registering household while the unit is leased, an owner shortening a lease, marking a lease twice), because the strict matrix still gives the owner `unit.administer` and the lease rules, not the matrix, decide.
- **Linking at registration only for `units.manage` and the platform (security review, 2026-12-07):** `People.register_person` takes `link_account`. A resident (owner or tenant) registering a person never learns whether the address has an account and never attaches a stranger's account to the community: the person waits (`invited_email`) and the answer is the same either way. Completing the link or sending the invitation is `units.manage`'s (M8.3). The address lock is still taken, so an activation meanwhile sees the person.
- **Approved by the author (2026-12-08, after a backend review):**
  - **An activation links only persons staff vouched for (option A).** `person.link_on_activation` is true when `units.manage` or the platform registers the person (`link_account`), or when `units.manage` completes the link (`POST .../people/{id}/invitation`, which vouches before inviting). `link_waiting_persons` links only those, so a resident's registration (the person only waits, `invited_email` set) never attaches a neighbour's account to an invented person; staff complete it with the endpoint above. Persons waiting before this change were not backfilled. Tests: `test_a_residents_waiting_person_is_not_linked_to_the_address_owner_on_activation`, `test_a_person_staff_invited_is_linked_when_the_address_activates`, `test_an_activation_never_links_a_person_staff_did_not_vouch_for`. Migration `a3f5c8d27b19`.
  - **Ending an assignment needs what granting needs.** `Roles.end` now requires `grantor.may_grant(role)` (every permission of the role, and being an administrator for `administrator`), so a delegate with only `community.configure` cannot end someone's `units.manage` (403). Test: `test_a_delegate_cannot_end_the_assignment_of_a_role_with_permissions_they_do_not_hold`.
- **Open question for the author:** a resident registering someone with a document already registered in the community gets 409 (`DuplicateDocument`), which confirms the document exists there. Cheap to keep (one community, noisy audit), but the rule "only `units.manage` reads documents" arguably forbids it; the alternative is a neutral answer that sends it to the administrator.
- **Technical limits to revisit with the author:** an owner who wants to cancel a tenancy that has not started cannot (only `units.manage` closes tenancies); an owner or tenant registers only new persons (a person already registered elsewhere is `units.manage`'s to attach); minors turning 18 are not modelled (approved out of M8, 2026-12-07).

### Time and expiry

- A calendar date typed by a person means the end of that day in `America/Bogota`: `valid_until` is the next local midnight (`shared.domain.time.end_of_local_day`, see `shared/CLAUDE.md`).
- Enforcement is the query of the request pipeline and needs no event. `OwnerRemoved` is published synchronously in the closing transaction.
- `TenancyEnded(person, unit)` is published by a recurring global job (the M7 mechanism) that takes tenancies whose end passed and have no `ended_published_at`, with `FOR UPDATE SKIP LOCKED`. `reservations` and `gatehouse` react by voiding future reservations and passes. If the job is late, those modules' request-time check through `api.has_unit_access` still refuses the person, so correctness never waits for the job.

### Expiry, lease notices and the questions of `api.py` (M8.5 and M8.6, technical decisions, 2026-12-08)

- **Expiry job:** `residents.announce_expiry`, a recurring global job (the M7 mechanism) every minute. Each run queues its successor first, then walks the communities (`communities.api.community_ids`, each inside `in_community`: a third approved caller of the walk, listed in `tests/test_architecture.py`) and, per community, claims at most 200 rows of each kind with `UPDATE ... FROM (SELECT ... FOR UPDATE SKIP LOCKED)` that marks them in the same statement. A failure rolls back the claims with the events. Cost: one query per community per minute; revisit with the M15 load test. Known trade-off: all communities share one transaction, so a failure in one blocks the announcements of every community until it is fixed (enforcement never depends on the job); isolate each community in its own job if that ever matters.
- **`TenancyEnded(community_id, unit_id, person_id, at)`** is published once for each tenancy that ended (by its date or closed by hand) and for each household member sponsored by a tenant of that unit, never for an owner's household (the owner's removal has `OwnerRemoved`) nor for a tenancy cancelled before it started. `person_unit.ended_published_at` holds the mark (a partial index covers the unannounced ones); the migration marks the history that ended before it. Nothing subscribes yet: `gatehouse` and `reservations` will.
- **`LeaseEnding(community_id, unit_id, tenant_id, owner_ids, ends_at, not_renewing)`** is published 90 days before a tenancy ends, or at once if it was registered with less left, and again for the new end when the lease is extended (`person_unit.renewal_notice_for` holds the end date a notice was sent for). **The author decided on 2026-12-08 that the tenant is told too** (asked "how does the tenant know their contract is ending?"): `notifications` reacts by asking the owners to confirm (unless the lease is already marked "not renewing") and telling the tenant the last day of the lease. The wording is fixed Spanish, the date in Colombian time.
- **`api.py` questions** `is_owner`, `has_unit_access` (any relation in force: owner, tenant, household) and `has_permission` read PostgreSQL at the instant given, with no cache (rule 6 holds with the request pipeline's own reads); the session must already be inside the community. `account_of(session, community_id, person_id)` gives notifications the account to send to.
- **Approved by the author (2026-12-08):** (1) the expiry job's walk over every community is a cross-community read, like M8.2b's activation walk; the 2026-12-04 design (a recurring global job) implies it. (2) A unit with no current owner: nobody is asked to confirm a renewal and only the tenant is told; the administrator manages it. (3) A household member of an owner removed by hand publishes no event (rule 3 and `OwnerRemoved` do not cover it). (4) A lease shortened by the administrator, or a not-started tenancy whose dates the owner changes, gets a new notice for its new end, like an extension.
- **Marking "not renewing" tells the tenant at once (author, 2026-12-08, option B of the 5 questions):** `LeaseNotRenewing(community_id, unit_id, tenant_id, ends_at)` is published in the owner's request and `notifications` emails the tenant. The other four questions kept their proposed defaults and are now approved decisions (the expiry job's walk of the communities, a unit without owner, an owner's household removed by hand, a notice for every change of end date).
- **A change of dates restarts the announcement:** `save` sets `ended_published_at` back to NULL, so an extension that raced the job's claim is announced at its new end.
- **`GET /me/communities`** (`routes_me.py`, any signed-in account): `{communities: [{community_id, name, person_id}]}` sorted by name, read through `membership`'s `by_account` policy, never more than ids and names. It does not show lease dates: that would need a walk of the account's communities; the tenant reads them from `GET .../relations` and the 90-day email.
- **`GET /communities/{community_id}/me` (technical decision, 2026-12-10, flagged in the review):** `{person_id, is_platform_administrator, permissions, relations: [{unit_id, tower, number, kind}], temporary_pass_days}`, read from the request's `Actor` (`CommunityAccess()`, any member; no table of its own: the unit labels and the pass length are two reads added on 2026-12-13, see below). **Why:** the web app has to show a person only the sections they can enter, and no endpoint said what the caller holds. It is a convenience for the UI: every route still checks its permission or capability itself, and a hidden menu entry is never a control. A person with no role and no relation in force gets 404 like everywhere else; a platform administrator gets every staff permission, no person and no relations. Unit capabilities are not listed: each unit route answers for itself. The client may read `kind` only to choose which menu entries to show (an owner or tenant sees the account status, an owner the assemblies), never to decide what a person may do.
- **`/me` also carries the unit label and the pass length (technical decision, 2026-12-13, for web stage 2 "Mi unidad"):** each relation is `{unit_id, tower, number, kind}` (labels from `communities.api.unit_labels`; a relation whose unit no longer resolves is left out) and the answer has `temporary_pass_days` (the community rule, 1 or 2). **Why:** a resident has no `units.manage`, so `GET /units/{id}` could not name their own unit, and the rule is readable only with `community.configure` while a resident issuing a pass must tell the visitor how long it lasts. Both are non-sensitive and visible to any member of the community.
- **`audience` (M11.1, built 2026-12-09):** `audience(session, community_id, at)` returns the owners in force at `at`, ordered by tower then unit number in natural order (2 before 10), each person once. Only the whole community: narrower scopes (a tower, given units or persons) come with their first caller. Owners only, a proposed default pending the author (see `assemblies/CLAUDE.md`).

### `api.py`

Exported: `PersonId`; `OwnerRemoved(community_id, unit_id, person_id, at)`, published in the transaction that closes an owner's relation; since M8.2c `Permission`, `Capability`, `Actor`, `CommunityAccess` and `COMMUNITY_ACCESS_RESPONSES`. Since M8.5: `is_owner`, `has_unit_access`, `has_permission`, `account_of`, `TenancyEnded`, `LeaseEnding`, `ANNOUNCE_EXPIRY` and `AnnounceExpiryHandler`. Since M11.1: `audience`.

## Tests (C)

- A unit never ends up with 3 owners (H2); also when the code path skips the lock, because the exclusion constraint refuses it (`tests/residents/integration/test_people_concurrency.py`).
- Fifth household member: 2 owners add the fifth member at the same time; there are never 5 (H3); also without the lock (same file). The "constraint only" variants of both fail when `ex_person_unit_slot` is removed; the locked variants hold through the lock alone.
- The last administrator of a community is never removed: two administrators remove each other at once, one stays.
- Two edits of one role at once are chained in its history (`tests/residents/integration/test_role_edit_concurrency.py`).
- Staff registrations never pass the hourly cap: two at once for the last place leave one (`tests/residents/integration/test_staff_concurrency.py`).
- Expired lease: once the simulated end date passes, the tenant, their household and their passes stop working in under 1 minute.

## Completing a person's link (M8.3)

- `POST /communities/{community_id}/people/{person_id}/invitation` (`units.manage`): finishes the link of a person waiting at an address. If the address has an account now the person is linked (`{"outcome": "linked"}`); otherwise `identity.api.invite_account` sends an invitation (`"invited"`; asking again within the cooldown, or while another inviter's invitation is open, answers 409). 404 unknown person, 409 when the person already has an account or has no address. Registering a person with an address that has no account invites it when `units.manage` or the platform registers (`link_account`), approved 2026-12-07; a resident registering a person never invites (it would reveal whether an address has an account). A refused invitation leaves the person waiting and the registration stands; staff can retry with the endpoint above.
- **Invitation policy (approved 2026-12-07):** a community never replaces another inviter's open invitation and waits out a cooldown between its own (see `identity/CLAUDE.md`); both answer 409 on the endpoint above. Accepted as is: `DuplicateDocument` 409 tells a resident that a document is already registered in their own community.
- Guards for modules below: `guard_for(permission)` in `api.py` (see `shared/CLAUDE.md`).

### Staff without a unit (author, 2026-12-09)

- **The gap (found by the e2e suite):** a guard or any worker who does not live in the community could not be registered: a person was only born as owner, tenant, household or first administrator, and `POST /role-assignments` needs a person. The author chose a dedicated route (option A) over registering the guard as household (it would give resident capabilities) or leaving the gate to administrators.
- **`POST /communities/{community_id}/staff`** (`units.manage`; body `full_name`, `document_type`, `document_number`, `email`, all required): `People.register_person` with `link_account=True`, so the person is linked at once when the address has an account and invited otherwise (vouched, so the activation links them). 201 `{person_id}`; 409 document registered or the account already has a person here; 422. No `person_unit` row and no new table.
- **Access only through a role:** the person enters nothing until `POST /role-assignments` gives them one (`guard` for the gate); ending the role answers 404 on the next request. A staff person holds no unit capability. Linking writes the `membership` row at once, so an unassigned or retired staff account still sees the community's name in `GET /me/communities` and entering answers 404: the same known limit as a former tenant.
- **Hourly cap (author, 2026-12-09; the figure is pending confirmation):** the author answered «sí» to the proposed hourly cap per community. At most 20 staff registrations (`STAFF_PER_HOUR`) within a sliding hour (`STAFF_WINDOW`), like the login's window (`domain/staff.py`, `staff_wait`). Each registration holds a place for exactly one hour. When all 20 are held, the route answers 429 with `Retry-After` (seconds until the oldest turns one hour old). A refused registration (409, 422) takes no place.
  - **Technical decisions (2026-12-09, after the review):**
    - The count and the insert run under a per-community transaction advisory lock (`PostgresChangeLog.lock_staff`, key `residents.staff:<community>`). It waits at most 5 seconds, like the role lock, and then answers `StaffBusy` (409).
    - Each registration writes a `change_log` row with the new action `staff_registered`, which is what the cap counts (partial index `ix_change_log_staff`). Together with the `person_registered` row that `register_person` writes, a staff registration leaves two rows.
    - Migration `c4e7a9d1f2b3` widens the action check. Its downgrade fails while a `staff_registered` row exists, so it never erases history.
  - **Scope (author, 2026-12-09):** the cap applies only to staff (employees and staff members, `POST /staff`). People registered with a unit, such as owners, tenants and household, are never capped: an initial load registers any number of owners at once. Their invitations are limited only by the per-address cooldown. The security review had proposed one cap over every invitation. The author did not take it.
- `(C)`: `tests/residents/integration/test_staff_concurrency.py` (two registrations racing for the 20th place leave one; it holds the decision open after the count).
- **Permission (technical reading of the decision):** the option offered named a `roles.manage` that the catalogue does not have; `units.manage` ("units, people and their relations") is the catalogue's permission for registering people and is the one `link_account` already requires. Assigning the role stays `community.configure`.
- **Tests:** `tests/residents/integration/test_staff_routes.py`; end to end, `tests/e2e/api/test_gatehouse_journey.py` (a guard registered as staff runs the gate and loses it when the role ends).

- **M10 (design 2026-12-08, `gatehouse/CLAUDE.md`):** `api.is_titular(session, community_id, person_id, unit_id, at)` (owner or tenant) is built (M10.1) and `Actor.is_titular(unit_id)` answers the same from the request's relations. `api.titulars_of_unit(session, community_id, unit_id, at)` (their person ids, for package notices) is built (M10.4; named so on 2026-12-09, the design said `titulares`). `api.relation_started(session, community_id, person_id, unit_id, at)` (the earliest `valid_from` of the person's relations in force with the unit, so a reader sees a unit's history only since then) and `api.adults_of_unit(session, community_id, unit_id, at)` (id and full name of the adults related to the unit, by name; no minors and nothing else, for the gate staff) were added on 2026-12-09 (approved by the author, `gatehouse/CLAUDE.md`). `api.unit_has_owner(session, community_id, unit_id, at)` (whether a unit has an owner in force) was added on 2026-12-10 for `assemblies`' manual attendance. `api.is_resident(session, community_id, person_id, at)` (any relation with any unit in force; a proxy holder must be one) and `api.lock_person(session, community_id, person_id)` with `PersonBusy` (locks the person's row, `FOR NO KEY UPDATE`, 5 seconds, so a count of what they hold and its write run one at a time; `False` when the person is not in the community) were added on 2026-12-10 for `assemblies`' proxies.
