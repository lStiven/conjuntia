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

- **Who issues:** owners and tenants of the unit; household members do not. This overrides the household's `access.authorize` in the capability matrix of `residents` (approved 2026-12-07): `gatehouse` asks `residents.api` for the capability **and** for an owner or tenant relation. The matrix keeps the capability for now; retiring it is a separate decision of the author.
- **Limit per unit:** 10 active visitor QR codes and 3 active temporary passes, both configurable per community rules and audited.
- **Visitor data:** only the name when issuing; the document is typed at the gate when the person enters and feeds the HMAC index.
- **Validity of a QR (day):** a date chosen by the resident, the whole day in `America/Bogota`, up to 7 days ahead and never in the past.
- **Entry without QR or pass:** the gate staff may register an entry authorised by intercom: the unit, the visitor's name and document, and which resident of the unit authorised it. It is logged like any other entry.
- **Packages:** the owners and tenants of the unit are notified through the queue; the gate staff marks the package delivered to a resident.
- **Erasure on request:** the visitor or the resident who invited them asks the administration, who executes it: name and document are erased, and the gate log keeps only the opaque `visitor_ref`.
- **Arrears do not affect the gate:** a unit in arrears issues and receives like any other; `gatehouse` does not import `account_status`. Confirm with the lawyer consulted for M11.

## Design (M10, technical decisions 2026-12-08)

Built in slices: **M10.1** gates, visitors, QR codes, validation and the one-entry rule; **M10.2** temporary passes; **M10.3** gate log (pending table, worker, DynamoDB), exits and household entries; **M10.4** packages; **M10.5** reactions (`OwnerRemoved`, `TenancyEnded`) and erasure. Each slice has its own review; the module's tables arrive with the slice that needs them.

**Tables (schema `gatehouse`, every one with `community_id`, RLS forced and the approved policy, composite foreign keys `(community_id, id)`):**

- `gate` (`id`, `name` unique per community). Created and listed with `gatehouse.operate`.
- `visitor` (`id`, `name` 1 to 100 characters, `document` and `document_hmac` NULL until the gate takes them, `erased_at`). The `id` is the opaque `visitor_ref` of the log. Erasing sets `name`, `document` and `document_hmac` to NULL and `erased_at`; the row stays (history is not hard-deleted), the application role has no `DELETE`.
- `visit_qr` (`id`, `unit_id`, `visitor_id`, `issued_by` person, `valid_on` date, `status` `active` or `void`, `voided_at`, `void_reason`, `issued_at`).
- `qr_entry` (`qr_id`, `gate_id`, `entered_at`, `UNIQUE (community_id, qr_id)`): one entry per QR. The claim is `INSERT INTO qr_entry SELECT ... FROM visit_qr WHERE ... AND status = 'active' FOR SHARE ... ON CONFLICT DO NOTHING RETURNING`, so a void racing an entry is ordered by the row lock and two simultaneous scans have one winner. No row inserted means 409 `used`.
- `temporary_pass` (`id`, `unit_id`, `visitor_id`, `issued_by`, `valid_from`, `valid_until` instants, `days` copied from the rule at issue, `status`, `voided_at`). Valid on `[valid_from, valid_until)`: whole days in `America/Bogota`, starting on a date up to 7 days ahead. It admits many entries.
- `gate_event` (the pending gate log: `id` = the event id, `gate_id`, `kind` `entry`, `exit` or `package`, `via` `qr`, `pass`, `authorized`, `household` or `package`, `unit_id`, `visitor_ref` NULL, `document_hmac` NULL, `occurred_at`, `delivered_at` NULL). Insert-only: the application role may `UPDATE` only `delivered_at`.
- `package` (`id`, `unit_id`, `description` up to 100 characters, `received_by` account, `received_at`, `delivered_at`, `delivered_to` person, `delivered_by` account).
- Unit caps: `visit_qr` and `temporary_pass` rows count while `active` and not past their validity.

**The token** is `base64url(id || HMAC-SHA256(key, community_id || id)[:16])`, so nothing secret is stored and a resident can show the QR again. A bad signature or an unknown id answers 404 with no hint. `key` derives from a new `GATEHOUSE_SECRET` setting (`SecretStr`, at least 32 characters; the app refuses to start without it; `.env.example`, compose and CI get it). The document index uses a second key derived from it with another label, never the same bytes.

**Validation** (`POST /communities/{community_id}/gate/entries`, `gatehouse.operate`): body `{gate_id, token}` for a QR or a pass, or `{gate_id, unit_id, visitor_name, document, authorised_by}` for an authorised entry. It makes no external call: one indexed read, `residents.api` checks that the issuer is still an owner or tenant of the unit at `now` (a lease that ended refuses it at once), one insert of the claim and one of `gate_event` plus its job. Answer: the unit (tower and number), the visitor's name, never a resident's data. Errors in a structured `detail` `{reason}`: `used`, `void`, `expired`, `not_yet`, `issuer_lost_access`; 404 for an unknown token. A test checks the p95 under 300 ms with the real database.

**Issuing** (`POST /communities/{community_id}/units/{unit_id}/visitor-qrs` and `.../passes`; a resident, never staff-only): the caller must hold `access.authorize` and an owner or tenant relation (`residents.api`, two new questions: `is_titular`, and the persons who are owners or tenants of a unit, for packages). The route takes `communities.api.lock_unit` and counts before inserting, so two issues at once never pass the cap (`(C)`). The caps are two new community rules, `max_active_visitor_qr_per_unit` (default 10, 1 to 50) and `max_active_passes_per_unit` (default 3, 1 to 10), audited like the rest; the pass length is the existing `temporary_pass_days`. Rate limit: 20 issues per hour per person, counted over the rows written, and 60 per hour per IP counted over an HMAC of the address stored with the row; both answer 429 and neither is a correctness invariant (the unit cap is). `GET` lists a unit's QR codes and passes, `POST .../{id}/void` voids one (the issuer, or any owner or tenant of the unit, or `units.manage`), a conditional `UPDATE ... WHERE status = 'active'`.

**Gate log delivery:** the entry's transaction inserts the `gate_event` and enqueues a job `gatehouse.ship_gate_event` with its id. The handler writes DynamoDB with `attribute_not_exists` on the event id (a retry never duplicates), then sets `delivered_at`; permanent errors are not retried, the shared retry rules apply. One item per question of the table above (unit, gate and day, document hash), with `expires_at` one year after `occurred_at` as the TTL. The table is created with a `just` recipe in development like the delivery log's; production's comes with M15. Exits: `POST .../gate/exits` records one with the same pipeline. Household members: `POST .../gate/entries` with a person of the unit, checked with `residents.api.has_unit_access`; no QR.

**Packages:** `POST .../gate/packages` (`gatehouse.operate`) stores the package, queues one notification to the unit's owners and tenants in the same transaction, and writes the log event. `POST .../packages/{id}/deliver` is a conditional `UPDATE ... WHERE delivered_at IS NULL RETURNING` (a second delivery is 409). A resident reads their unit's packages.

**Reactions:** `OwnerRemoved` voids the active QR codes and passes that owner issued in that unit, in the same transaction; `TenancyEnded` does the same for that person's passes. Correctness never waits for them: the request-time check already refuses.

**Erasure:** `POST .../visitors/{id}/erase`, permission `units.manage`; idempotent. The gate log is not edited. **Flagged for review:** the document index in DynamoDB keeps `HMAC(document)` for a year; it is pseudonymous, not reversible without the key, but a lawyer has not confirmed it satisfies Ley 1581 deletion.

**Never logged:** names, documents, tokens and the HMACs.

## As built in M10.1 (technical decisions, 2026-12-09)

- **Tables:** `gate`, `visitor`, `visit_qr` and `qr_entry`, as designed, with RLS forced and composite foreign keys inside the module (no foreign key to `communities.unit` or to persons). The application role has no `DELETE` on any of them, no `UPDATE` on `gate` and `qr_entry`, and `UPDATE` on `visit_qr` only for `status`, `voided_at` and `void_reason` (migration and `scripts/app-role-grants.sql`). `visit_qr.issued_ip` holds an HMAC of the client address (32 hex characters), never the address.
- **Keys:** `GATEHOUSE_SECRET` (`GatehouseSettings`, at least 32 characters) must differ from `JWT_SECRET`, `JOB_RUNNER_SECRET` and `INVITATION_SECRET`; `GatehouseKeys.derive` makes three keys (QR, document, address) with different labels. `api.py` exports `GatehouseKeys` for the composition root only.
- **Routes** under `/communities/{community_id}`: `POST|GET /gates` (`gatehouse.operate`), `POST|GET /units/{unit_id}/visitor-qrs` (an owner or tenant holding `access.authorize`; the list also for `units.manage`), `POST /units/{unit_id}/visitor-qrs/{qr_id}/void` (the issuer, an owner or tenant, or `units.manage`; voiding a void code answers 200 with the same state). **Provisional default, to confirm with the author:** `token` is `null` in the list and in the void answer for a caller who is not an owner or tenant of the unit (staff and the platform see the codes, never the working credential), `POST /gate/entries` (`gatehouse.operate`).
- **Entry:** a refusal answers 409 `{detail: {reason}}` (`used`, `void`, `expired`, `not_yet`, `issuer_lost_access`); unknown or forged token, other community's token and unknown gate answer 404. A refusal writes nothing. The optional `document` is typed at the gate (4 to 20 letters or digits, upper-cased) and stored in `visitor` with its HMAC only when the entry succeeds. When the claim finds nothing to insert, the code is read again: a void code answers `void`, otherwise `used`.
- **Cap and rate limits:** the issue takes `communities.api.lock_unit`, then counts active codes (`active` and `valid_on` today or later, in Bogotá) against the rule; 20 issues an hour per person and 60 an hour per address are counted over `visit_qr` rows. Unit cap is 409, rate limit is 429. A code voided frees its place.
- **Not in M10.1:** temporary passes, the gate log (`gate_event`, worker, DynamoDB), exits, household and authorised entries, packages, reactions and erasure (M10.2 to M10.5). Their routes, tables and the `visit_qr`'s `issued_ip` index for passes arrive with them.
- **Tests built:** the p95 of an entry under 300 ms against PostgreSQL (60 scans through the API, TestClient included), the tenant branch, and `issuer_lost_access` when a tenancy is closed after issuing.
- **Open, with proposed defaults (asked 2026-12-09):** a code already used still counts toward the unit's cap until its day ends (a unit may be unable to invite an 11th visitor the same day; proposed: keep it, the cap exists to limit codes in circulation); `visit_qr.issued_ip` stays on the row (proposed: keep until M10.5 decides retention); the per-address limit uses `request.client.host`, which behind a proxy that hides the address would pool a community (decide with M15). **Asked 2026-12-09 for M10.2:** the hourly limits (20 per person, 60 per address) are counted separately for QR codes and for passes, so one person could issue 20 of each an hour; proposed: keep them separate, since passes are rarer and a shared budget would let a burst of codes block a pass; the alternative is one shared budget (stricter, simpler to explain).
- **Test limit, recorded:** the `(C)` test of a void racing a scan proves a consistent outcome in either order, not the `FOR SHARE` itself (removing it does not fail the test: both orders are valid outcomes). The cap and the double scan tests fail without their mechanism (cap: checked without the unit lock).

## As built in M10.2 (technical decisions, 2026-12-09)

- **Table:** `temporary_pass` as designed (`valid_from` and `valid_until` instants, `days` copied from the rule at issue, `status`, the same void columns and `issued_ip` HMAC as `visit_qr`), RLS forced, composite foreign key to `visitor`. The application role has no `DELETE` and `UPDATE` only on `status`, `voided_at` and `void_reason` (migration and `scripts/app-role-grants.sql`). Checks: `valid_until > valid_from` and `days BETWEEN 1 AND 2`.
- **Window:** the pass starts at the local midnight of a day chosen by the resident (today to 7 days ahead, like a QR) and ends at the end of its `days`-th day (`pass_window`). Changing the rule later does not change a pass already issued.
- **Token:** a fourth derived key (`GatehouseKeys.temporary_pass`, label `pass`), so a QR token never parses as a pass and the other way round. `POST /gate/entries` tells them apart by signature (`GateEntries`); the answer and the refusals are the same. A pass is never `used`: nothing is claimed and two scans at once both get in.
- **Routes** under `/communities/{community_id}/units/{unit_id}`: `POST|GET /passes` and `POST /passes/{pass_id}/void`, with the same permissions, token visibility and 403 rules as the visitor QR codes. Cap (`max_active_passes_per_unit`): counted under `lock_unit` over passes `active` and not past `valid_until`; 409 when full. Rate limits: 20 an hour per person and 60 an hour per address, counted over `temporary_pass` rows separately from the QR codes' (provisional, asked above).
- **Document:** the first document typed at the gate stays on the visitor; a later scan with another one does not replace it (technical decision).
- **Recording:** an entry with a pass is logged in the gate log (M10.3), because a pass has no entry table by design.
- **Tests built:** `(C)` two simultaneous issues never pass the pass cap (`test_pass_concurrency.py`); a one-day pass stops working the next day; a tenant's pass is refused the moment the tenancy ends.

## As built in M10.3 (technical decisions, 2026-12-09)

- **Table `gate_event`** (the pending gate log): `id` is the event id, `gate_id`, `kind` (`entry` or `exit`), `via` (`qr`, `pass`, `authorized`, `household`), `unit_id`, `visitor_ref` (composite foreign key to `visitor`, NULL for a household member), `document_hmac`, `authorised_by` (a person id, set exactly when `via = 'authorized'`), `occurred_at`, `delivered_at`. RLS forced; the application role inserts and reads, and may `UPDATE` only `delivered_at`, never `DELETE` (migration and grants script). It holds no name and no document.
- **Same transaction:** every entry and exit inserts its `gate_event` and queues the job `gatehouse.ship_gate_event` (payload: the event id) before the route commits, so a refusal or a rollback leaves neither. `PostgresGateEventRepository` does both.
- **The job** (`ShipGateEventHandler`) reads the event, writes DynamoDB and sets `delivered_at`. A missing event is a `PermanentJobError`; a delivered one is skipped; anything else follows the shared retry rules. Each put is conditional on the key being absent and treats `ConditionalCheckFailedException` as done, so a retry after a lost commit leaves one item per question.
- **DynamoDB** (`DYNAMODB_ENDPOINT_URL`, table `GATE_LOG_TABLE`, default `mi_conjunto_gate_log`; `just gate-log-table` creates it in DynamoDB Local; production's comes with M15): one table, `pk` and `sk`, three items per event: `COMMUNITY#c#UNIT#u`, `COMMUNITY#c#GATE#g#YYYY-MM-DD` (local day in `America/Bogota`) and, only when a document was typed, `COMMUNITY#c#DOC#<hmac>`; sort key `<UTC ISO instant>#<event id>`; TTL attribute `expires_at` one year after the event. The community is in every key, so no read crosses communities. Reads use `Query` with `ScanIndexForward=False` and a `Limit`, never a scan. The gate's key carries the community too (the design's `GATE#2#date` had none).
- **Ways in** (`POST /gate/entries`, exactly one per request, else 422): `token` (+ optional `document`) for a QR or pass; `unit_id` + `person_id` for a person of the unit (checked with `residents.api.has_unit_access` at request time; a stranger is 422); `unit_id` + `visitor_name` + `document` + `authorised_by` for an entry authorised by intercom (the authoriser must be related to the unit; the visitor is stored with name and document and its HMAC). A unit that does not exist answers 404.
- **Exits** (`POST /gate/exits`, `gatehouse.operate`): `token` or `unit_id` + `person_id`. A visitor leaves with their code or pass **whatever its state** (void, expired): a person must always be able to leave. A visitor QR must have let someone in first (409 `not_inside`). **Decision to confirm:** an exit of a visitor admitted by intercom has no code, so it is not logged.
- **Exit with a document** (review fix, 2026-12-09): if the visitor already has a document on record, the one typed at an exit must match its HMAC (422 otherwise), so the event is never indexed under another person's document.
- **Reading** (technical decision): `GET /units/{unit_id}/movements` (owners and tenants of the unit, and `gatehouse.operate`), `GET /gates/{gate_id}/movements?day=` and `POST /gate/movements/by-document` (`gatehouse.operate`; a `POST` so the document never travels in a URL). Newest first, `limit` 1 to 100 (default 50), no cursor yet. An answer carries opaque ids, `kind`, `via` and the instant: no name, no document, no `authorised_by`.
- **Race of a void with a pass scan:** a pass entry share-locks its row (`hold_active`, `FOR SHARE`) after the checks, so a void is ordered with it: committed first, the scan is refused `void`; after, it waits for the scan. Two scans still both get in (shared locks). Review fix, 2026-12-09.
- **`api.py` exports (M10.3):** `SHIP_GATE_EVENT` (the job kind), `gate_event_handler(store, clock)`, `DynamoDbGateLog` and `create_gate_log_table`, all for the composition root (`main.py`) and the table script.
- **Known gap, closed on 2026-12-09 by the re-queueing job (see "Decisions approved by the author (2026-12-09)"):** an event whose job failed for good (five attempts, about 15 minutes of DynamoDB outage) keeps `delivered_at IS NULL` and never reaches the queries. Nothing re-queues it yet: the worker role cannot read `gate_event`, so a sweep needs a decision (a per-community recurring job over `ix_gate_event_pending`, proposed). The pending table itself is complete.
- **Asked 2026-12-09, M10.3 (answered: the proposals were accepted, see "Decisions approved by the author (2026-12-09)"):** (1) who may authorise an intercom entry: any person related to the unit, as built, or only owners and tenants like issuing (proposed: owners and tenants, consistent with issuing; a minor then never authorises); (2) who reads the movements: a unit's titulars and the gate staff, as built; a new owner would see the previous occupants' history (proposed: a titular sees only events from their relation's start); (3) how long a delivered `gate_event` keeps `document_hmac` and `authorised_by` in Postgres (proposed: clear the HMAC once delivered, which needs a column grant, so the one-year retention holds); (4) a household member's exit requires a current relation (as built), so a lease that ended while the person was inside refuses the exit (proposed: no relation needed to leave); (5) the gate staff have no endpoint that lists a unit's persons, so `person_id` and `authorised_by` must come from the intercom's own register (proposed: a minimal list of names and ids of a unit's residents for `gatehouse.operate`); (6) the exit of an intercom visitor is not logged.
- **Tests built:** pending event and job written with the entry and not on a refusal; shipping and the three questions by key; idempotent re-ship; who may read; another community's log is never read; household and authorised entries; exits in every state; the grants of `gate_event`.

## As built in M10.4 (technical decisions, 2026-12-09)

- **Table `package`:** `id`, `unit_id`, `gate_id` (composite foreign key), `description` (trimmed, 1 to 100 characters), `received_by` (staff account), `received_at`, `delivered_at`, `delivered_to` (person), `delivered_by` (staff account); the three delivery columns are all NULL or all set. RLS forced; the application role has no `DELETE` and may `UPDATE` only the three delivery columns (migration and grants script). `gate_event` now also accepts `kind = 'package'` and `via = 'package'` (its two checks were widened; an older version never writes them).
- **Registering** (`POST /gate/packages`, `gatehouse.operate`; body `gate_id`, `unit_id`, `description`): one transaction stores the package, writes the gate log event (`kind` and `via` `package`) and queues one notification (`notifications.api.notify`) to the unit's owners and tenants, found with the new `residents.api.titulars_of_unit` (household members are not told). Nothing is sent inside the request. The email says the description, never a name.
- **Delivering** (`POST /gate/packages/{id}/deliver`, `gatehouse.operate`; body `person_id`): the person must be related to the package's unit at that instant (owner, tenant or household; 422 otherwise); a conditional `UPDATE ... WHERE delivered_at IS NULL RETURNING`, so a second delivery is 409 and two at once have one winner (`(C)`).
- **Reading:** `GET /units/{unit_id}/packages` (anyone related to the unit, and `gatehouse.operate`; newest first) and `GET /gate/packages` (`gatehouse.operate`; what is still undelivered, oldest first); `limit` 1 to 100. A package of another community answers 404 like a missing one.
- **`residents.api.titulars_of_unit(session, community_id, unit_id, at)`:** owners and tenants of a unit at an instant, each once.
- **Asked 2026-12-09, M10.4 (answered: accepted, and the notice stays as built, see "Decisions approved by the author (2026-12-09)"):** (1) the notice goes only to owners and tenants, as designed; a household member who is home is not told (proposed: keep it); (2) a unit's packages are read by anyone currently related to it with no time bound, so a new owner or tenant sees the previous occupants' packages: the same question as M10.3 (2) (proposed: only packages received since the reader's relation began); (3) a package may be handed to any person of the unit, minors included, as M10.3 (1) asks for intercom authorisation (proposed: as built); (4) only the arrival is written to the gate log, not the hand-over (proposed: also log the hand-over as a second `package` event).
- **Compatibility:** the widened `gate_event` checks and the new `package` kind and `via` are read by M10.3's code as enums, so an M10.3 instance meeting a package event would fail to read it. M10.3 and M10.4 are meant to deploy together (nothing is in production yet); a `(kind = 'package') = (via = 'package')` check keeps the pair consistent.
- **Descriptions and names** refuse control, surrogate and line-separator characters (422), like `notifications`; checked on the raw text, before spaces are normalised (`"a\nb"` is refused, not turned into `"a b"`).
- **Tests built:** the notice, the package row and the log event written together and none of them on a refusal; delivery to a person of the unit only, once; who reads; isolation; the grants; `(C)` two simultaneous deliveries have one winner (it fails without the `delivered_at IS NULL` condition).

## As built in M10.5 (technical decisions, 2026-12-09)

- **Reactions** (`VoidWhatTheyIssued`, exported from `api.py`, subscribed in `main.subscribe_reactions`): `OwnerRemoved` and `TenancyEnded` void, in the publisher's transaction and community, every `active` visitor QR code and temporary pass that person issued **for that unit** (a conditional `UPDATE`, reason `voided: ...`). What the person issued in other units is untouched. A tenant's household needs nothing: it issues nothing. Correctness never waited for it: the gate already refuses with `issuer_lost_access`.
- **Erasure** (`POST /visitors/{visitor_id}/erase`, `units.manage`): sets `name`, `document` and `document_hmac` to NULL and `erased_at`, and voids the visitor's active codes and passes in the same transaction (an anonymous credential must not keep working; technical decision). The visitor row stays; `gate_event` and DynamoDB are not edited (they hold only the opaque `visitor_ref`). Idempotent: a repeat answers the first instant. Unknown or another community's visitor: 404. The erased visitor's name shows as `null` in lists and entries.
- **Not covered by erasure, flagged for the lawyer:** the document's HMAC in DynamoDB's index (one year) and in `gate_event.document_hmac` (see M10.3 open question 3), the `authorised_by` person id, and `visit_qr.issued_ip` / `temporary_pass.issued_ip` (an HMAC of the issuer's address, not the visitor's).
- **Known limits (review, 2026-12-09):** (1) `TenancyEnded` comes from the expiry job, so a code the same person issued under a *new* relation to the same unit before the job runs is voided too; the person can issue again. (2) Erase locks `visitor` then `visit_qr`; a QR entry that types a document locks them in the opposite order, so a deadlock (one request aborted, no corruption) is possible in that narrow overlap. (3) Open question for the author: voiding when the person still holds another owner or tenant relation to the unit (a tenant who buys it); the gate accepts them, the codes are voided anyway.
- **Tests built:** an owner removed voids their codes and passes; a tenancy that ended voids only the tenant's; erasure clears the data, voids codes and passes, leaves the log identical, is idempotent and 404 across communities; only `units.manage` may erase.

## Decisions approved by the author (2026-12-09)

The author accepted every proposed default of the open questions of M10.1 to M10.5. They override the "as built" lines above wherever they differ.

- **History starts with the relation (M10.3 (2), M10.4 (2)):** an owner or tenant reads a unit's movements, and anyone related reads its packages, only from the instant their own earliest relation in force with the unit began (`residents.api.relation_started`). The gate staff (`gatehouse.operate`) read everything. In DynamoDB it is a range on the sort key (`sk >= since`); in Postgres, `received_at >= since`.
- **Intercom authorisation (M10.3 (1)):** only an owner or tenant of the unit authorises an entry by intercom (`is_titular`); a household member or a minor is refused (422).
- **The gate's list of residents (M10.3 (5)):** `GET /units/{unit_id}/residents` (`gatehouse.operate`) answers `[{person_id, full_name}]` for the adults related to the unit, from `residents.api.adults_of_unit`: no minors, no document, no address, no kind of relation.
- **Leaving needs no relation (M10.3 (4)):** a household member's exit is logged even if their relation ended while they were inside; coming in still needs the relation.
- **An intercom visitor's exit is logged (M10.3 (6)):** `POST /gate/exits` with `unit_id` and `document` finds the visitor most recently let in by intercom to that unit with that document (through `visitor.document_hmac`, since the event's copy is cleared once delivered) and logs an exit with `via = 'authorized'`, the same `visitor_ref` and the entry's `authorised_by`. No such visitor answers 409 `not_inside`. Index `ix_gate_event_unit`.
- **The event's HMAC is cleared once delivered (M10.3 (3)):** `mark_delivered` sets `document_hmac` to NULL (the application role may update `delivered_at` and `document_hmac`, nothing else), so Postgres keeps no copy beyond the shipping and DynamoDB's TTL holds the one-year retention. `authorised_by` stays (audit of who authorised).
- **The hand-over is logged (M10.4 (4)):** delivering a package writes a second event, `kind = 'handover'`, `via = 'package'`, under the gate where it was left. The `package_kind_matches_via` check is `(kind IN ('package', 'handover')) = (via = 'package')`. Notices stay as built: only owners and tenants are told; the notification reaches their panel and it is up to them to tell their household. Delivery to any person of the unit stays.
- **Kept as built:** the hourly issue limits stay separate for QR codes and passes; a used QR keeps counting toward the unit's cap until its day ends; `issued_ip` stays until M10.5's retention is decided; the per-address limit and the proxy are decided with M15.
- **A tenant who still holds a relation (M10.5 (3)):** `OwnerRemoved` and `TenancyEnded` void nothing when the person is still an owner or tenant of that unit at that instant (a new lease, a tenant who bought it); the gate keeps checking at the door.
- **Re-queueing the pending log (M10.3 known gap):** the recurring global job `gatehouse.requeue_stale_events` (the M7 mechanism, every 5 minutes, queues its successor first) visits every community inside its own context, an approved caller of the communities walk listed in `tests/test_architecture.py`, and queues `gatehouse.ship_gate_event` again for up to 200 events per community pending for more than 30 minutes (longer than the five attempts). The shipping job is idempotent, so a duplicate finds the event delivered.
- **Migration `b9d3f6c81e7c`:** the widened `kind` and `package_kind_matches_via` checks (`handover`), `ix_gate_event_unit` and the column grant. Its downgrade fails while a `handover` event exists: history is never erased.
- **Legal, still open:** whether the document's HMAC in DynamoDB for one year satisfies Ley 1581 deletion, and the arrears rule, with the lawyer (M11).

## Tests (C)

- Double QR: the same QR code scanned at 2 gates at once lets one person in, once.
- A 1-day pass stops working the next day (with the test clock).
- Two issues at once never pass the unit's cap of QR codes or passes.
- Two deliveries of one package at once have one winner.
- A void and a scan of the same QR at once: if the scan wins the void still answers, if the void wins the scan is refused; never both entering and being void without order.
