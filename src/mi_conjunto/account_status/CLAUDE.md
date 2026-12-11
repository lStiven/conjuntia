# account_status

Owns each unit's outstanding items with their validity, and the port to the source of the account status.

- **Answers to others:** whether a unit was in good standing at a given moment.
- **May import from:** `communities`, `residents`, `identity`, `shared`.
- **Permissions:** `units.manage` (mark, close and read items).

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

## Design (M9, technical decisions 2026-12-08)

Built in two slices: M9.1 the table, the use cases, the port with its manual adapter, `api.py` and the per-unit routes; M9.2 the CSV (H8).

- **Table `account_status.outstanding_item`** (`community_id`, RLS and the approved policy): `id`, `unit_id`, `kind` (`administration_fee`, `fine`, `other`, held by a `CHECK`), `reason` (1 to 200 characters, trimmed), `incurred_on` (the date the administrator types, never after today in `America/Bogota`), `valid_from` (the instant it was recorded, from `Clock`), `valid_until` (NULL while open), `opened_by`, `closed_by` (identity account ids, no foreign key across modules) and `opened_by_platform`, `closed_by_platform` (whether the account acted as a platform administrator, who holds every permission; the same audit as `coefficient_change`). `UNIQUE (community_id, id)`; `CHECK (valid_until IS NULL OR valid_until >= valid_from)`; `CHECK ((valid_until IS NULL) = (closed_by IS NULL))`. `unit_id` has no foreign key to `communities.unit` (no foreign key crosses modules); the unit is checked through `communities.api` and units are never deleted.
- **The past never changes:** `valid_from` is when the item was recorded, not `incurred_on`, and closing sets `valid_until` to now. So the answer for any past instant is the one the system would have given then; a fine recorded today for a debt of last month does not appear in last week's answer. The application role has no `DELETE` and may `UPDATE` only `valid_until`, `closed_by` and `closed_by_platform`.
- **Closing is one conditional `UPDATE ... WHERE valid_until IS NULL RETURNING`**: two administrators closing the same item at once have one winner and the other gets 409. No lock is needed. A unit may hold several open items (a fee and a fine); it is in good standing only when none is open.
- **The question:** `in_good_standing(session, community_id, unit_ids, at)` returns the subset of `unit_ids` that exist in the community and have no item with `valid_from <= at < valid_until` (open-ended counts as infinite). An unknown unit, or one of another community, is never returned: it fails closed. `at` is a parameter; nothing here reads the system clock.
- **The port:** `AccountStatusSource.in_good_standing(community_id, unit_ids, at)`, with `ManualAccountStatus` (reads this table) as today's adapter. The accounting-service adapter (phase 8) implements the same port, and the callers (`assemblies`, `lottery`) only see `api.in_good_standing`.
- **Routes** (`/communities/{community_id}/account-status`, all `units.manage`, platform administrators included): `POST /units/{unit_id}/items` (201; 404 unknown unit; 422), `GET /units/{unit_id}/items` (every item of the unit, newest first, closed ones too; a unit has a handful, so no pagination), `POST /items/{item_id}/close` (200; 404; 409 already closed). Another community's unit or item answers 404 like a missing one.
- **Caller contract (decided 2026-12-08, after review):** an answer is final once the instant is past by more than a request: an item is visible from its commit, so a caller that asks about an instant while a marking or a closing is still in flight may be told otherwise later. Cutoffs are set in the future and asked after they pass, so assemblies and the lottery ask about instants that already passed; none stores or relies on a reading taken at the very instant. The question checks that units exist now, not at `at` (units are never deleted): callers pass the units they know at that instant. `at` must be timezone-aware.
- **Reason text (decided 2026-12-08):** control, format, surrogate, private-use and unassigned characters are refused; everything else is allowed, a non-breaking space pasted from a spreadsheet included.
- **Never logged:** reasons are free text and may name a person; they are not written to logs.

### Approved by the author (2026-12-08)

1. **Every debt is its own item.** A unit may have several open at once; it is in good standing only when none is open.
2. **Two CSV files**, not one: one opens items, another closes them. Closing is also available one item at a time.
3. **No money.** Mi Conjunto only informs *whether* a unit is in arrears. No amount, balance or payment is stored or shown, even to the resident; an amount would come, if ever, from the accounting service (phase 8).
4. **The past never changes** (see above): an item recorded late does not alter an earlier answer, and keeping the data up to date is the administrators' responsibility.

### CSV files: opening and closing items (M9.2, technical decisions, 2026-12-08)

- **Opening, `POST .../account-status/items`:** body `text/csv`, header `tower,number,kind,reason,incurred_on` (an empty date is today in Bogotá). 201 `{items_opened}`. All or nothing: an unknown unit or an invalid row rejects the file with 422 `{detail: {message, errors: [{line, message}], truncated}}` (at most 20 errors, never echoing a cell) and records nothing.
- **Closing, `POST .../account-status/items/close`:** header `tower,number,kind`; an empty kind closes every open item of the unit, a given kind only that kind. 200 `{items_closed, skipped: [{line, reason}]}`. A unit with nothing open is **skipped and reported** (two administrators closing the same debts is not a mistake); an unknown unit rejects the file. Each row is one conditional `UPDATE ... WHERE valid_until IS NULL`, so concurrent closings never close an item twice.
- **Limits:** the units CSV limits apply (`UNITS_CSV_MAX_BYTES` 2 MiB in the middleware, `UNITS_CSV_MAX_ROWS` 5,000, 415 for another media type or charset). The setting names say "units"; they cover both families of files until a second set is needed. The reading (`shared.adapters.csv_body`: content type, chunks, UTF-8 lines) is shared with `communities`, which keeps its own rejection through a wrapper. The file is not spooled to disk: at most 5,000 short rows are held.
- **Units by name:** `communities.api.unit_ids_by_key` resolves `(tower, number)`, ignoring surrounding and repeated spaces.
- **What a resident sees, `GET .../account-status/units/{unit_id}/standing`:** any member of the community may call it; the owner or tenant of that unit (and `units.manage`, platform included) get `{unit_id, in_good_standing, open_items: [{kind, incurred_on}]}` for now. A household member, or anyone about another unit, gets 403 before the unit is looked up, so the answer reveals nothing about it; staff get 404 for an unknown unit. **The reason is never shown to a resident** (free text that can name a person); the administrator tells them. **Approved by the author (2026-12-08): household members do not see it**; the CSV files use the same limits as the units CSV.
- **After review (2026-12-08):** both CSV routes `rollback()` the guard's transaction before the body streams in, so a slow upload holds no pooled connection (tested by reading the pool's checked-out count mid-body). The closing file applies its rows ordered by unit, so two files listing the same units in opposite orders queue instead of deadlocking (`(C)`: `test_two_closing_files_listing_the_same_units_in_opposite_orders_never_deadlock`, which fails without the order). A NUL character anywhere in a CSV is refused by the shared reader (PostgreSQL text cannot hold it), for every module.

### Questions for the author (answered)

1. ~~Owner and tenant seeing each other's debts~~ **Approved by the author (2026-12-08): keep as built.** The owner and the tenant of a unit both see its arrears (kind and date, never the reason or an amount); household members do not. Known and accepted: a tenant may learn of debts from before the lease or owed by the owner (Ley 1581 concern).
2. **Identical rows within one file** each create an item (two equal fines are legitimate debts). The risk that motivated rejecting them, a retried upload, is closed by the idempotency key (see below), so no duplicate check is built. Revisit only if the author asks for one.
3. **Retries of a file whose answer was lost** are closed by the idempotency key (approved by the author, 2026-12-08; see "Idempotency of the CSV files"). Without a key the risk stays: a second opening duplicates the items and a second closing closes whatever matches by then.
- **Authorization is read before the upload and holds for the write** (at most the 30-second body timeout later, inside rule 6's one minute). Not rechecked after the body: a revocation made during an upload takes effect on the next request.
- **The closing file does not take `communities.api.lock_unit`:** it updates only `outstanding_item` rows, in unit order, and the row locks of that table are all it needs; the unit lock would make it wait behind unrelated coefficient and household changes (and answer 409 on `UnitBusy`).

### Idempotency of the CSV files (approved 2026-12-08)

- **Header `Idempotency-Key`** (optional, 1 to 64 characters of `A-Z a-z 0-9 _ -`; another format is 422) on both `POST .../items` and `POST .../items/close`. The first request with a key applies the file and remembers its answer; the same key with the same file answers the same body and status with `Idempotent-Replayed: true` and changes nothing. The same key with another file (or the other endpoint) is 409. A file that is rejected records nothing, so its key is free for the corrected file.
- **Table `account_status.csv_upload`** (`community_id`, RLS and the approved policy): `id`, `key`, `kind` (`open` or `close`), `body_sha256` (hash of the bytes, taken while streaming), `response` (jsonb), `created_by`, `created_by_platform`, `created_at`. `UNIQUE (community_id, key)`: a key belongs to a community. Written in the same transaction that applied the file; the application role has no `UPDATE`.
- **Retention (the author delegated the choice and confirmed it on 2026-12-08; an approved exception to "history is never hard-deleted", for this idempotency bookkeeping only, not for items):** a key is remembered for at least 30 days (`RETENTION`). Each new upload of a community deletes that community's keys older than that, inside the same transaction and under its own RLS context, so the table is bounded by each community's own activity. Chosen over a purge job because it needs no job, no walk over every community (a cross-community read), no worker privilege and no operator action. The application role therefore has `DELETE` on this table (`scripts/app-role-grants.sql` revokes only `UPDATE`); the repository is its only caller. Consequences: a retry with the same key after 30 days may apply the file again, and an unused community keeps its last rows (one small row per upload, bounded). Test: `test_a_new_upload_clears_only_its_own_communitys_keys_older_than_the_retention`.
- **Concurrency `(C)`:** a request takes `pg_advisory_xact_lock` on `community_id:key` (5 seconds, then 409), reads the stored answer and, if there is none, applies the file and stores the answer before the commit. Two requests with one key at once therefore apply the file once: the second waits for the first's commit and replays it. The unique constraint is the backstop. `tests/account_status/integration/test_items_isolation_and_concurrency.py::test_two_requests_with_one_key_at_once_apply_the_file_once`, which fails without the lock.
- **Order of checks:** the file is read and validated before the key is looked up, so a used key sent with another file that also has row errors answers 422 with those errors, not 409. No data is at risk; fix the file and the 409 follows. The stored answer is read back through the current response models: a field added to them later needs a default, or older rows would fail to replay.
- **Contract:** the key is a header parameter in `openapi.json`; the generated web client may send one UUID per file chosen by the user, kept for retries of that same file.
