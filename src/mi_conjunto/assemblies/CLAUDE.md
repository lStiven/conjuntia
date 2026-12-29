# assemblies

Owns notices of meeting, attendance, proxies, questions, votes and minutes.

- **Answers to others:** nothing.
- **May import from:** `residents`, `account_status`, `communities`, `identity`, `notifications`, `shared`.
- **Permissions:** `events.convene`, `assembly.vote`.

## Vote

- One vote per unit per question, weighted by the unit's coefficient (rule 7): unique constraint `(question, unit)` and `INSERT ... ON CONFLICT DO NOTHING`. The row does not exist yet, so there is nothing to lock.
- Response: 201 if it was created; 200 if it is an identical retry; 409 if the unit already has a different vote.
- A cast vote is never changed or deleted, and nobody votes on a closed question (rule 10).
- Vote at the closing edge: closing is an explicit state change validated in the same insert as the vote. If the question is already closed, 0 rows are inserted.
- Options: yes, no or blank. Each question defines its majority: simple or qualified (70 % of the coefficients).
- The ballot type is set per question when it is created: open or secret.
- Open ballot: one row with unit, representative and option.
- Secret ballot: two writes in the same transaction. The participation (question, unit, representative, no option) and the increment of the chosen option's total (no unit). Nothing links them.
- Votes and attendance live in Postgres, not in DynamoDB.

## Who votes

- Only the owner or their proxy holder votes (rule 9). `residents` is asked whether the grantor is an owner.
- A proxy is granted and revoked in the app until the assembly opens, and is valid for a single assembly.
- Proxy limit per person (configurable, 2 by default): `SELECT ... FOR UPDATE` on the person before counting and inserting.
- A unit with outstanding items attends but does not vote (rule 8, configurable). It must be in good standing before the assembly, by a configurable deadline; getting into good standing afterwards does not enable the vote. `account_status` is asked with the deadline instant.
- Reacts to the `OwnerRemoved` event by voiding the proxies that owner granted, in the same transaction. Votes and attendance are kept.

## Quorum, attendance and results

- Without quorum no vote is opened (rule 12). It is measured at the start, with the coefficients of the units present. If someone leaves afterwards, the assembly goes on.
- Quorum rule (approved 2026-11-30, Ley 675 de 2001 art. 45 read in the text of sentence C-738 de 2002): more than half of the community's coefficients, not of its units and not only of those in good standing. The base is the real sum of the coefficients loaded, not the number 100; inside the tolerance the two are practically equal. Units with outstanding items that attend count towards quorum (they are present; rule 8 only affects the vote).
- An assembly opens only if the total of the community's coefficients is within 100 % plus or minus the community's coefficient tolerance (see `communities/CLAUDE.md`) and the administrator confirms that every unit is loaded, with the count of units shown. Outside the tolerance it is blocked with an explanation: the regulation has a mismatch and the legal way to fix it is an assembly decision on the coefficients (art. 28, qualified majority), outside the app.
- A unit counts once towards quorum, even if both of its owners arrive.
- Attendance is never edited: who attended, when they arrived, which unit they represent and whether they voted on each question (rule 11).
- Live quorum and results: periodic polling from the client, no permanent connections. Updated in under 2 seconds.
- The result is computed by counting the votes on each query, with a 1-second cache. When the question closes it is saved as the official result.
- Alert if the votes counted do not match the votes stored.

## Notice, rules and minutes

- When the assembly opens, the rules in force are copied into the event. A later change does not alter it (rule 16).
- **Coefficients are copied too (approved 2026-12-04):** `assembly_unit (assembly, unit, coefficient)` is written when the assembly opens, and quorum, votes and results read it. A later coefficient edit changes nothing in an open or closed assembly. It needs no help from `communities`, which cannot know about assemblies. This closes the open decision on copying the coefficient.
- **The notice of meeting (approved 2026-12-04):** the minimum days come from `CommunityRules.min_notice_days` (`communities.api.check_notice_period`, built in M11.1 as approved), the recipients from `residents.api.audience` and the sending from `notifications.notify`. The votes and attendance are kept permanently (a secret vote carries no unit link).
- The notice respects the minimum days of notice (configurable, 15). It is sent by email and the message for the WhatsApp channel is generated.
- Nobody receives the same notice twice, even if sending is interrupted and resumed.
- The minutes are a PDF with attendance, quorum and the result of each question. They are generated in a separate process, through the queue: they must not slow the platform down for other communities.
- With email down, the assembly and the votes keep working.

## Design (M11, technical decisions 2026-12-09)

Built in slices, each with its own review: **M11.1** `residents.api.audience` and the notice of meeting; **M11.2** opening (copies, confirmation) and attendance; **M11.3** proxies; **M11.4** questions, quorum at the start and votes; **M11.5** results, official result and alert; **M11.6** minutes (PDF through the queue). The module's tables arrive with the slice that needs them. Every table carries `community_id`, RLS forced with the approved policy, composite foreign keys `(community_id, id)`, and the application role has no `DELETE`.

**Tables (schema `assemblies`):**

- `assembly` (`id`, `title`, `scheduled_at` instant, `status` `convened`, `open`, `closed` or `cancelled`, `convened_by` person, `notice_sent_at`, `opened_at`, `closed_at`, `rules` jsonb copied at opening, `units_confirmed` int, `coefficient_total` numeric(9,6) written at opening). The notice check is `scheduled_at >= now + min_notice_days` at convening, checked by `communities.api.check_notice_period` (the 2026-12-04 decision; it was built in M11.1, not before).
- `assembly_unit` (`assembly_id`, `unit_id`, `coefficient`, `may_vote` bool; PK `(community_id, assembly_id, unit_id)`). Written once, when the assembly opens, from `communities.api.unit_coefficients` and `account_status.api.in_good_standing` at the deadline instant. Quorum, votes and results read this table and never `communities`.
- `attendance` (`id`, `assembly_id`, `unit_id`, `person_id`, `representing_person_id` NULL, `arrived_at`; `UNIQUE (community_id, assembly_id, unit_id)`). Insert-only: no `UPDATE` grant. A unit counts once: the second owner's insert hits `ON CONFLICT DO NOTHING` and the answer is the existing row (200).
- `proxy` (`id`, `assembly_id`, `unit_id`, `grantor_person`, `grantee_person`, `status` `granted`, `revoked` or `void`, `granted_at`, `ended_at`). One active proxy per `(assembly, unit)` (partial unique index). Counting per grantee runs under `SELECT ... FOR UPDATE` on the grantee's person row, through a new `residents.api.lock_person` (the same pattern as `communities.api.lock_unit`).
- `question` (`id`, `assembly_id`, `position`, `text`, `majority` `simple` or `qualified`, `ballot` `open` or `secret`, `status` `draft`, `open` or `closed`, `opened_at`, `closed_at`, `quorum_coefficient` numeric written when it opens, `result` jsonb written when it closes).
- `vote` (open ballot: `question_id`, `unit_id`, `representative_person`, `option`; `PRIMARY KEY (community_id, question_id, unit_id)`).
- `participation` (secret ballot: `question_id`, `unit_id`, `representative_person`; same key) and `tally` (`question_id`, `option`, `votes` int, `coefficient` numeric; no unit, no person). A secret vote is `INSERT participation ... ON CONFLICT DO NOTHING RETURNING` and, only when a row came back, `INSERT tally ... ON CONFLICT DO UPDATE SET votes = votes + 1, coefficient = coefficient + EXCLUDED.coefficient`, in one transaction. Neither table has a timestamp, so nothing orders the two.

**Votes under concurrency.** The vote is `INSERT INTO vote SELECT ... FROM question q JOIN assembly_unit u ... WHERE q.status = 'open' AND u.may_vote FOR SHARE OF q ON CONFLICT DO NOTHING RETURNING`. Closing is `UPDATE question SET status = 'closed' ... WHERE status = 'open'`, which waits for the share locks of votes in flight, and later votes insert 0 rows: the same ordering as the QR claim in gatehouse. 0 rows inserted means one of: an identical earlier vote (200), a different one (409), a closed question (409 `closed`) or a unit that may not vote (403). The route tells them apart with a read after the failed insert, never before.

**Who may vote.** The caller holds `assembly.vote` and either is an owner of the unit (`residents.api.is_owner`) or holds a `granted` proxy of its owner for this assembly. The vote row stores the representative. A unit with `may_vote = false` attends and counts for quorum.

**Quorum.** Measured when a question opens (rule 12): the sum of `assembly_unit.coefficient` of the units with an `attendance` row, strictly more than half of `assembly.coefficient_total`. It is saved in `question.quorum_coefficient`. Opening a question without quorum answers 409 `no_quorum`. Quorum and majority are two policy classes (`QuorumPolicy`, `MajorityPolicy`) in `domain/`, so the lawyer's answers replace a class, not the flow.

**Majority.** Simple: more yes than no by coefficient, blank not counted. Qualified: yes at least 70 % of the coefficients of the units present at the start. Both over `assembly_unit.coefficient`, in `Decimal`.

**Results and the alert.** `GET .../questions/{id}/result` counts (open: `GROUP BY option` over `vote`; secret: reads `tally`) with a 1-second in-process cache keyed by community and question. Closing writes `question.result`. The alert compares `count(vote)` or `sum(tally.votes)` against the participation rows and logs a structured warning without any option.

**Notice.** `POST /communities/{id}/assemblies` (`events.convene`) creates the assembly, checks the notice days and queues one `notifications` job per recipient from `residents.api.audience` (whole community) in unit order, in the same transaction. The WhatsApp text is generated and stored with the notification, not sent (the channel is later). A resumed sending reuses the job ids, so nobody gets it twice.

**Opening** (`POST .../assemblies/{id}/open`, `events.convene`): body `{units_confirmed}` must equal the count of the community's units, and the coefficient total must be within 100 % plus or minus the tolerance, else 409 `coefficients_out_of_tolerance` with the figures. One transaction copies rules, coefficients and `may_vote` and sets `status = 'open'` with a conditional `UPDATE ... WHERE status = 'convened'`.

**Reaction.** `OwnerRemoved` sets `void` on the `granted` proxies that owner granted for assemblies not yet `closed`, in the publisher's transaction. Votes and attendance are kept.

**Minutes.** A queued job `assemblies.generate_minutes` builds the PDF from `assembly`, `attendance` and `question.result` and stores it in `minutes` (`assembly_id`, `content` bytea, `generated_at`). The PDF library is ReportLab (see M11.6).

**Permissions.** `events.convene` for staff and `assembly.vote` as a unit capability; both already exist in `residents`. Who reads an assembly, its questions and its results: see "Reading rule".

**Never logged:** the option of a secret vote, a person's vote, names and documents.

**Approved by the author (2026-12-09):**

- **Second call (art. 41) is outside M11.** Without quorum no question opens and the administrator convenes another ordinary assembly; the app enforces neither the interval nor the plural quorum. Revisit after the lawyer's answer.
- **Open ballot detail:** each resident (since 2026-12-28, each owner or proxy holder) sees their own vote and the totals; only `events.convene` sees the vote of each unit (for the minutes). Nobody sees a secret ballot's option beyond totals.
- **WhatsApp text:** fixed Spanish text, the same content as the email in short (title, date and time in Colombian time, place or link, days of notice), generated and stored with the notification, not sent. A per-community template waits for the provider.
- **Technical, same day:** `lottery` cannot import `assemblies`, so the shared notice is not shared code: each module builds its own notice over `residents.api.audience` and `notifications`.

## Convening (M11.1, 2026-12-09)

- **Table `assembly`** (schema `assemblies`): `id`, `community_id`, `title` (at most 150 characters, so the notice subject fits notifications' 200), `location` (optional, added with the author's WhatsApp text), `scheduled_at`, `status`, `convened_by`, `created_at`, `notice_queued_at`, `whatsapp_text`; RLS forced, `UNIQUE (community_id, id)`, checks on title, place and status; the application role has no `DELETE`. `notice_queued_at` replaces the design's `notice_sent_at`: the notice is queued, not sent, in the convening transaction. The columns of opening and closing arrive with their slices.
- **`whatsapp_text` lives on the assembly**, not with the notification: `notifications` has no WhatsApp channel yet, so the text is generated and stored where it is built. Revisit when the channel exists.
- **Routes** under `/communities/{community_id}/assemblies`: `POST` (`events.convene`; 201; 422 invalid data, a date more than 5 years ahead (`MAX_SCHEDULE_AHEAD`, a technical ceiling) or less notice than the community's days; 409 no owners to notify), `GET` (who may read, see "Reading rule"; staff with no unit, such as a guard, answer 403; the latest meeting first, at most 100) and `GET /{assembly_id}` (404 for another community's, same as a missing one).
- **The notice goes to owners only** (`residents.api.audience`: owners in force, in unit order by tower and natural unit number, each person once). A tenant does not vote and the convocation is the owners' (Ley 675); confirmed by the author on 2026-12-28. With no owners the convening is refused (409), so an assembly never exists without a notice.
- **Nobody gets the notice twice:** the assembly and its queued sends are one transaction, so there is no resumed sending to deduplicate; `notifications` already removes repeated recipients.
- **`convened_by` is an account id**, not a person as the design drew it: a platform administrator, who may convene, has no person. The change log of residents does the same (`by_account`).
- **Idempotency (M11.2, author 2026-12-10):** `POST` requires the `Idempotency-Key` header (8 to 64 characters of letters, digits, `-` and `_`; a UUID works). `assembly.idempotency_key` is unique per community (partial unique index, nullable for rows older than the key). The same key with the same request (same cleaned title and place, instant and convener) answers 200 with the assembly already created and queues nothing; the same key for a different request answers 409; a repeat is answered even when the notice period has since run out. PostgreSQL decides under concurrency: `INSERT ... ON CONFLICT DO NOTHING` on the key, and only the request whose insert wrote the row queues the notice. `(C)` `tests/assemblies/integration/test_convene_concurrency.py`. The key is never expired: it lives with the assembly row.
- **`communities.api.check_notice_period`** was built here, as approved on 2026-12-04, and `lottery` will use the same.

## Opening (M11.2, 2026-12-10)

- **`POST .../assemblies/{id}/open`** (`events.convene`; body `{units_confirmed}`): 200 with the assembly; 404 not found; 409 when the assembly is not waiting to open, the good-standing deadline has not passed, `units_confirmed` differs from the units loaded, or the coefficients are not 100 % within the community's tolerance (the message gives the figures). A refusal writes nothing.
- **Good-standing deadline (author, 2026-12-10):** a per-community rule, `outstanding_items_deadline_days` (default 1, 1 to 30): a unit must be in good standing at `scheduled_at` minus that many days. The assembly cannot open at or before that instant, so who may vote is final when it opens (`account_status` answers about the past never change). Paying after the deadline does not give the vote back. The rule is in `communities/CLAUDE.md`.
- **What opening copies, once:** `assembly.rules` (the rules in force as plain JSON, rule 16), `opened_at`, `units_confirmed`, `coefficient_total`, and one `assembly_unit` row per unit with its coefficient and `may_vote` (good standing at the deadline, or the community lets units with outstanding items vote). `assembly_unit` is insert-only for the application role; of `assembly` only `status, opened_at, rules, units_confirmed, coefficient_total, attendance_seed` can be updated. A later change to the rules or to a coefficient changes nothing in an open assembly.
- **One winner:** the conditional `UPDATE ... WHERE status = 'convened' ... RETURNING` claims the opening; a simultaneous second opening is told it is not waiting. `(C)` `tests/assemblies/integration/test_opening.py::test_two_simultaneous_openings_have_one_winner_and_one_copy`.
- **A margin of 10 seconds after the deadline** (`DEADLINE_MARGIN`): `account_status` answers about an instant are final only once it is past by more than a request, so an item committed at the very edge cannot be missed. Marking an item exactly at the deadline is still a race the administrators' own care covers.
- **Known limit:** the units and coefficients are read without locking `communities`' units, so a coefficient edit committed in the same instant as an opening may or may not be in the copy. The copy is the one in force when it was read.
- **`communities.api.community_unit_coefficients`** (every unit with its coefficient) was added for this.

## Attendance (M11.2, author, 2026-12-10)

- **Two ways to register, both only while the assembly is open:**
  - **Rotating code (recommended by the agent, accepted):** `GET .../assemblies/{id}/attendance/code` (`events.convene`) gives the code for the room's screen, which changes every 30 seconds; the owner scans it and sends it with their unit to `POST .../attendance` (201, or 200 with the earlier entry when the unit is already registered). Only an owner of the unit registers it (a tenant, a household member or the administrator answer 403); a wrong or stale code answers 422. The code is an HMAC of the 30-second window under a random seed kept in `assembly.attendance_seed` (written when it opens, never returned), so nothing is stored per code and no new secret setting is needed; the current and the previous window are accepted. It proves a person looked at the screen a moment ago; it does not stop someone in the room passing it on live. The attendance says how it was registered.
  - **Manual fallback:** `POST .../attendance/manual` (`events.convene`, body `{unit_id}`) for an owner in the room with no phone or no account. The entry is marked `manual` and carries the administrator's account in `registered_by`; the minutes will show it.
- **`GET .../attendance`** (`events.convene`): who attended, in arrival order, with the method.
- **Table `attendance`:** `id`, `community_id`, `assembly_id`, `unit_id`, `method` (`qr` or `manual`), `person_id` (the owner who scanned; NULL for a manual entry, `CHECK`), `representing_person_id` (the proxy's grantor, M11.3), `registered_by` (account), `arrived_at`. `UNIQUE (community_id, assembly_id, unit_id)`: a unit counts once, however many owners arrive and however it was registered; `INSERT ... ON CONFLICT DO NOTHING`, the loser is answered with the entry that won. The application role has no `UPDATE` or `DELETE`. `(C)` `tests/assemblies/integration/test_attendance.py::test_two_owners_and_the_administrator_registering_one_unit_at_once_register_it_once`.
- **Entry limit:** the community rule `assembly_entry_limit_minutes` (0, no limit, by default) counts from the opening and applies to both ways; the value is the one copied when the assembly opened, so changing it later does not affect an open assembly (rule 16).
- **Known limits:** no rate limit on wrong codes (the code is 80 bits and changes every 30 seconds, so guessing is not practical, but a limit would cost nothing; revisit with the security review); the manual entry trusts the administrator, which the record makes visible but does not prevent; there is no remote (virtual) attendance.
- **Voting needs attendance** (accepted proposal, applied in M11.4): a unit votes only if it has an attendance entry; an owner can register at any moment while the assembly is open.

## Proxies (M11.3, technical decisions, 2026-12-10)

- **Routes** under `/communities/{id}/assemblies/{assembly_id}/proxies` (`routes_proxies.py`): `POST` (an owner names a resident, body `{unit_id, grantee_person_id}`, 201), `POST /{proxy_id}/revoke` (200) and `GET` (the convener reads every proxy, anyone else who may read the assembly those they granted or hold). 403 when the caller is not an owner of the unit (a revoke: neither who granted it nor an owner of its unit); 404 an unknown assembly, proxy or holder; 409 the assembly already opened, the unit already has a proxy, the holder is at the limit or the proxy is no longer granted; 422 naming oneself. The administrator does not grant on behalf of an owner: that is a legal question left for the lawyer's review.
- **Who may hold one:** a resident (any relation in force with a unit, `residents.api.is_resident`) with an account (`account_of`). A person with neither could not enter the community (the pipeline answers 404), so naming them would silently waste the unit's representation. A non-resident holder is a later, separate decision.
- **Closing at the opening:** every grant and revoke first reads the assembly with `FOR SHARE` (`get_shared`); the opening is a conditional `UPDATE` of its status, which waits for that lock, so a proxy is ordered before the opening or refused after it. The proxies granted when it opens stand for that assembly alone.
- **The limit (`max_proxies_per_person`, default 2, 0 to 5, 0 allows none):** the grant takes the grantee's person row (`residents.api.lock_person`, `FOR NO KEY UPDATE`, 5 seconds, then `PersonBusy` 409), counts what they hold granted for this assembly and writes, so the count and the write of one holder run one at a time. One proxy per unit is held by the partial unique index `uq_proxy_granted_unit` (`status = 'granted'`) with `INSERT ... ON CONFLICT DO NOTHING`. `(C)` `tests/assemblies/integration/test_proxies.py` (three owners at once for a limit of two; two co-owners naming different holders).
- **Table `proxy`** (`id`, `community_id`, `assembly_id`, `unit_id`, `grantor_person`, `grantee_person`, `status` `granted`, `revoked` or `void`, `granted_at`, `granted_by`, `ended_at`, `ended_by`): composite foreign key to `assembly`; `CHECK (grantor_person <> grantee_person)` and `CHECK ((status = 'granted') = (ended_at IS NULL))`. The application role has no `DELETE` and `UPDATE` only on `status`, `ended_at` and `ended_by` (migration `c6e9a2d57fb8` and `scripts/app-role-grants.sql`). There is no foreign key to `assembly_unit` because the units are copied only when it opens.
- **Revoking:** who granted it or any current owner of the unit (co-owners share the unit). `ended_by` is the account.
- **`OwnerRemoved`** (`adapters/reactions.VoidProxies`, subscribed in `main.py`): voids what that owner granted for that unit at assemblies that are `convened` or `open`, unless they are still an owner of it. The `void` keeps the row; votes and attendance are kept.
- **Attendance by the holder:** a proxy holder registers the unit with the screen's code like an owner; the entry records the holder as `person_id` and the owner they stand for as `representing_person_id` (and the response says it). The owner can still register their own unit: a unit counts once, whoever arrives first.
- **Known limit:** a resident does not know another person's id, so naming a holder needs the id from the administrator for now; the proxy code decided on 2026-12-28 replaces it (B2).

## Questions, quorum and votes (M11.4, technical decisions, 2026-12-10)

- **Routes** under `/communities/{id}/assemblies/{assembly_id}/questions` (`routes_questions.py`): `POST` draft (`events.convene`; text, `majority` simple or qualified, `ballot` open or secret; a draft is allowed while the assembly is `convened` or `open`, never after), `GET` list (whoever may read the assembly, see "Reading rule"), `POST /{id}/open` and `POST /{id}/close` (`events.convene`), `POST /{id}/vote` (body `{unit_id, option}`, `yes`, `no` or `blank`). A question is found only under its own assembly (404 otherwise).
- **Table `question`** (`position` given out one at a time per assembly under a transaction advisory lock; `status` `draft`, `open`, `closed`; `quorum_coefficient` written when it opens; `CHECK` that an open or closed question has its quorum and a closed one its end). The application role has no `DELETE` and `UPDATE` only on `status`, `opened_at`, `closed_at`, `quorum_coefficient` (`result` came with M11.5). **One question open at a time** per assembly (technical decision, partial unique index `uq_question_open`; the design did not say): meetings vote one question after another and it keeps quorum and results unambiguous.
- **Opening a question** (`Questions.open`): the assembly must be `open` (read with `FOR SHARE`, so closing it, later, orders against this), the question a `draft`, and the units that registered attendance (each once) must hold strictly more than half of `assembly.coefficient_total`, summed over the `assembly_unit` copy (`QuorumPolicy`, class `MoreThanHalf`). A unit with outstanding items that is present counts. 409 `no_quorum` otherwise. One conditional `UPDATE ... WHERE status = 'draft'` decides under concurrency.
- **Voting** (`Voting.cast`): who may stand for a unit is checked first from the caller and the unit alone (an owner, or the holder of its granted proxy **while its grantor still owns the unit**, so a proxy stops counting at once even if the `OwnerRemoved` reaction has not run: 403 otherwise). The write is one `INSERT ... SELECT ... FOR SHARE OF question ... ON CONFLICT DO NOTHING` that only writes when the question is `open` and the unit was copied, `may_vote` and has an attendance entry (voting needs attendance, accepted in M11.2). Only when it writes nothing is the database read again to say why: an identical earlier vote **200**, a different one **409**, a question not open **409**, a unit that may not vote **403** (rule 8), a unit not present **403**, a unit that is not one of the assembly's **403**. Closing is `UPDATE ... WHERE status = 'open'`, which waits for the share locks of votes in flight; a later vote inserts nothing. Open ballot: `vote` (`PRIMARY KEY (community_id, question_id, unit_id)`, representative and option). Secret ballot: `participation` (unit and representative, no option) and `tally` (option, votes, coefficient) in the same transaction; neither has a timestamp, so nothing orders the two, and the answer never gives the option back.
- **A repeat on a secret ballot answers 409 whatever the option** (technical decision): the option is not kept, so an identical retry cannot be told from a change without breaking the secret. A client that sees `already voted` after a lost answer knows its vote is recorded.
- **Tables written once:** `vote` and `participation` have no `UPDATE` or `DELETE` for the application role; `tally` can only `UPDATE` `votes` and `coefficient`, never `DELETE` (migration `d7fab3e68c09` and `scripts/app-role-grants.sql`).
- **`(C)`** `tests/assemblies/integration/test_questions.py`: both owners and the proxy holder at once (1 vote, 2 `DifferentVote`), a vote retried three times at once (1 created, 2 identical), votes racing the closing (what is stored is exactly what was recorded), and 1,200 units voting at once on a secret ballot (the tally and the participations agree in count and coefficient; the units are written directly so the race is in the votes). The stampede runs on 16 connections because this environment refuses more threads.

## Results, official result and closing (M11.5, technical decisions, 2026-12-10)

- **Routes:** `GET .../questions/{id}/result` (whoever may read the assembly, see "Reading rule"; 409 for a question not opened), `GET .../questions/{id}/votes` (a resident reads the units they own or hold a proxy for; the convener all) and `POST .../assemblies/{id}/close` (`events.convene`; 409 while a question is open or the assembly is not `open`). `POST .../assemblies/{id}/cancel` (`events.convene`) cancels an assembly that has not opened, so a postponed meeting is cancelled and convened again.
- **Result:** counted from the votes on each query (open: `GROUP BY option` over `vote`; secret: `tally`), weighted by the `assembly_unit` coefficients, in `Decimal`, with a 1-second in-process cache keyed by community and question on the injected clock (`ResultCache`; per process, so with several instances a reading can be one second stale in each). Closing a question computes the result once and saves it in `question.result`; every later reading returns that, never a recount.
- **Majority policies** (`domain/result.py`): `SimpleMajority` (yes coefficient > no coefficient, blank ignored, a tie does not approve) and `QualifiedMajority` (yes >= 70 % of `question.quorum_coefficient`, the coefficients present at the start). Replaceable classes pending the lawyer's answer (art. 46, C-522).
- **Alert:** each count compares votes counted, votes stored and participations; a mismatch sets `consistent = false` and logs the structured warning `assemblies.result_mismatch` with ids and counts only, never an option, unit or person.
- **`/votes`:** the convener sees every unit (and, on an open ballot, the option, for the minutes); a resident sees units they own or hold a granted proxy for; a secret ballot never gives an option to anyone.
- **Closing an assembly:** `assembly.closed_at` (`CHECK` closed implies an end) is set by a conditional `UPDATE ... WHERE status = 'open'`; closing takes the assembly with the same ordering as question opening, so a question cannot open on an assembly that is closing. The application role can `UPDATE` `assembly.closed_at` and `question.result` (migration `e8a1c4f79d20` and `scripts/app-role-grants.sql`).

## Minutes (M11.6, technical decisions, 2026-12-10)

- **Library (agent's choice, the author's criteria: free, light, easy to design, quality first):** ReportLab (BSD) with `types-reportlab` for the type checker. It pulls Pillow. Its platypus layout gives tables that break across pages with a repeated header, which the attendance list needs; the output is deterministic (`invariant=1`), so the same data renders the same bytes. Standard Helvetica covers Spanish; characters outside Latin-1 in a title would not draw. Considered `fpdf2` (also needs Pillow, weaker tables).
- **Table `minutes`** (`id`, `community_id`, `assembly_id`, `content` bytea, `sha256`, `generated_at`): `UNIQUE (community_id, assembly_id)`, composite FK to `assembly`, RLS forced, no `UPDATE` or `DELETE` for the application role (migration `f9b2d5a83e11`, `scripts/app-role-grants.sql`).
- **Flow:** `POST .../assemblies/{id}/minutes` (`events.convene`) needs a `closed` assembly (409 otherwise) and queues one `assemblies.generate_minutes` job (202; 200 `{ready: true}` if they exist). The job (`adapters/jobs.GenerateMinutesHandler`, registered in `main.job_handlers`) reads only stored data (the `assembly_unit` copy, attendance, each question's official `result`), renders and does `INSERT ... ON CONFLICT DO NOTHING`, so repeated or simultaneous jobs write one row. A job for a missing or unclosed assembly, or with a bad payload, fails for good (`PermanentJobError`). `GET .../minutes` (the convener only, see the review decisions below) returns the PDF with the digest as `ETag`; 404 until written.
- **Content:** community, title, place, dates in Colombian time, attendance (unit, coefficient, arrival, how registered, proxy or owner), quorum, and per question its majority, ballot, quorum at the start, totals, verdict and, on an open ballot only, each unit's vote. A secret ballot shows totals only. Names and documents are not printed.
- **Known limits (CodeRabbit review):** the job runs inside the process that serves `POST /internal/jobs/run` (the shared queue's design); a separate worker process arrives with hosting (M15). Revoking the ownership that backs a proxy or a vote races with requests already in flight: attendance and votes re-check that the grantor owns the unit, but a request that read ownership just before its removal commits can still land; the vote is kept, as designed. Repeated `POST`s while the job is pending queue repeated jobs; the second one finds the minutes written and does nothing.

## Decisions on the M11 security review (technical defaults, 2026-12-10; the first two confirmed by the author, 2026-12-28)

- **A secret ballot shows no totals while it is open** (proposed default): `/result` returns only `participated` (and `consistent`) until the question closes; `yes`, `no`, `blank` and `approved` are `null`. A total refreshed every second, matched against the coefficients (which the minutes print), reveals how the unit that just voted chose. Open ballots keep the live result (rule: updated in under 2 seconds). The published totals after closing, with the list of who voted, can still be split in a very small assembly: that comes with voting by coefficient and is a question for the lawyer.
- **The minutes are downloaded by the convener only** (proposed default): they print each unit's vote on an open ballot, which the approved design lets only `events.convene` see. A residents' version with totals only is a later option.
- **Known limit, storage level:** a secret vote's `participation` row and `tally` upsert share one transaction, so `xmin` and the write-ahead log can link them for someone with SQL or operator access. The API cannot. Secrecy against a database operator is not claimed.

## Decisions on the M11.2 reviews (author, 2026-12-10)

- **An assembly opens only on its scheduled day (author):** from the start of `scheduled_at`'s day in Colombian time until that day ends (`NotTheDay`, 409, after the good-standing deadline check). Earlier it would freeze the coefficients and who may vote too soon; later the meeting has passed. A postponed or advanced meeting is cancelled and convened again.
- **A manual entry needs an owner in force (author):** `Attendances.manual` asks `residents.api.unit_has_owner` and refuses a unit with none (`UnitWithoutOwner`, 409), so an entry nobody can vouch for never counts towards quorum. The unit is checked to exist first (404).
- **Rules frozen at opening, not at convening (technical, proposal kept):** eligibility rules are read when it opens and copied then (rule 16). Changing them between the notice and the opening changes who may vote; the change is audited in `rule_change`.
- **The room's screen needs a session with `events.convene` (technical, accepted as an operating rule):** whoever holds it can register units; a display-only token can come later.

## Decisions for the web (author, 2026-12-28)

Taken on the review of the mockup MC · 12. Until the change that builds each one is merged, the code still does what the sections above describe.

- **Who reads assemblies (supersedes "a person related to a unit", 2026-12-09):** the convener, every owner of a unit of the community, and whoever holds a `granted` proxy, only the assembly of that proxy. Tenants and household members without a proxy read nothing here, results included. The notice of meeting keeps going to owners only: confirmed, no longer a proposed default.
- **Naming a holder from another unit: a proxy code.** The holder gives the owner a code they see in their own app. Nobody searches neighbours by name, and there is no directory. Every resident with an account can have a code, in the "Más" menu, because someone with no proxy yet does not enter Assemblies.
- **The minutes** are still downloaded by the convener only. A version with totals only for owners is a later option.
- **A secret ballot hides its totals while it is open:** confirmed.
- **Live quorum:** the convener and the room's screen (the convener's session). Residents read the quorum of a question once it opens (`quorum_coefficient`).
- **Cancelling sends an email** to the owners and to the holders of granted proxies. Being named a holder sends none.
- **Residents see the drafts** as planned questions before the assembly, so a draft must be editable (B7).
- **Whoever is registered by hand votes with their own account** from any device. The administrator never votes for anyone. Someone with no account counts towards quorum and does not vote in the app: a question for the lawyer.
- **Who may not vote:** each person sees it for the units they own or represent. The convener sees how many present units may not vote; which ones needs `units.manage` too, since it reveals outstanding items (`account_status/CLAUDE.md`). Confirmed by the author on 2026-12-28: whoever only convenes sees how many, never which.
- **The history belongs to the unit (author, 2026-12-29):** whether it could vote, its attendance and its open-ballot votes are facts of the unit, not of the person who owned it. Its current owner reads them in every assembly, also in those held before they owned it.

## Design of the web's gaps (B1 to B9, technical, 2026-12-28; built: B9, B4, B5 for residents and B6 for residents)

Paths are under `/communities/{community_id}`; `A` is `/assemblies/{assembly_id}`. Common to all: another community's assembly, question or unit answers 404 like a missing one; coefficients are strings; every answer is declared in `responses=` and `openapi.json` is refreshed in the same change; names are read through `residents.api` and never logged. Every new route has tests of its permission, of a member without it and of another community.

### B9. A reason code in 403 and 409

- **Answer:** `{detail: {reason, message}}`, model `AssemblyRefusal`, on every 403 and 409 that this module raises. `reason` is a closed enum (`AssemblyReason`), so the generated client types it; `message` is today's English text, for whoever reads the API, never for the screen. The access pipeline's own 403 keeps `detail` as text, so the 403 model is the union of both. 404 and 422 do not change, except 404 `holder_not_found` (B2). It replaces the text `detail`: no client reads these routes yet.
- **Reasons, 403:** `may_not_read` (a member with no unit who does not convene; added when it was built, 2026-12-28, because the module raises that 403 itself and the design had no reason for it), `not_your_unit` (attendance, proxy or vote), `not_your_proxy`, `unit_may_not_vote`, `unit_not_present`. A platform administrator with no person in the community gets `not_your_unit`, or `not_your_proxy` when revoking.
- **Reasons, 409:** convening `no_recipients`, `idempotency_key_reused`; opening `not_convened`, `deadline_not_reached`, `not_the_day`, `units_mismatch`, `coefficients_out_of_tolerance`; the assembly's state `assembly_not_open`, `assembly_not_convened`, `assembly_finished`, `assembly_not_closed`, `question_still_open`; attendance `entry_closed`, `unit_without_owner`; proxies `proxies_closed`, `unit_already_represented`, `proxy_limit_reached`, `proxy_not_granted`, `person_busy`; questions `question_not_draft`, `question_not_open`, `question_not_started`, `another_question_open`, `no_quorum`; votes `different_vote`, `already_voted`.
- **Where it lives:** `AssemblyReason` and the base class `Refusal` in `domain/refusal.py`; each refusal class carries its `reason`; one function (`routes_errors.http_error`) turns any error of the module into its answer, and `FORBIDDEN` there lists the reasons answered 403 (any other is a 409). An error answered 404 or 422 is not a `Refusal`. The `PersonBusy` of `residents` becomes `HolderBusy` in the adapter, because another module's error cannot carry a reason of this one. `already_voted` never says or hints at the option of a secret vote.
- **Tests:** every refusal class has a reason and no two causes a screen must tell apart share one (a test walks the subclasses); one test per route and reason; the contract. The existing `(C)` tests keep passing and also check the loser's reason.

### Reading rule, B4, B5 (residents) and B6 (residents)

- **Reading rule:** one class (`application/reading.py`, `Reading`, wired in `routes_reading.py`) used by every `GET` of the module except those of the convener. An assembly it hides and one that does not exist give the same 404. A holder counts only while the grantor still owns the unit, like the vote. `GET /assemblies` answers a related person who is no owner with the assemblies of their granted proxies, possibly none (200); `GET A`, its questions, results, votes and proxies answer them 404 for any other assembly, so the list and the detail agree. A member with no unit and no `events.convene` still gets 403. A revoked or void proxy stops reading at once; a granted one keeps reading after the assembly closes.
- **B4 and B5, `GET A/my-units`** (owner or holder; the convener with no unit gets an empty list): one row per unit the caller owns or represents: `{unit_id, tower, number, relation: owner | proxy, grantor_name, coefficient, may_vote, attendance: {arrived_at, method} | null}`. `grantor_name` only for `proxy`. Before the opening `coefficient` is the current one and `may_vote` is null (nothing is decided before the deadline; today's standing is `GET .../standing`, which a holder may not read for the grantor's unit). After it, both come from `assembly_unit`. A unit loaded after the opening is not listed. The caller's own units come first; one they own and whose proxy a co-owner gave them is one row, as `owner`.
- **B6, fields of the assembly answer:** `good_standing_deadline`, `max_proxies_per_person` and `unit_with_outstanding_items_may_vote` (if true, the screen must not say that being up to date is needed). From the rules in force until it opens, from the copied `rules` afterwards. The list reads the rules once.
- **Tests:** `tests/assemblies/unit/test_reading.py` holds the rule, the rows and the terms with fakes (owner, someone related who owns nothing, holder, former holder, guard, convener, platform; before and after the opening; a rule changed later). The author asked for unit tests only in this change (2026-12-29), so the wiring of `my-units` to PostgreSQL was checked by hand over HTTP and has no permanent test. No `(C)`: these are reads.

### B1, B5 (convener) and B6 (convener)

- **B1, `GET A/quorum`** (`events.convene`): `{present_coefficient, total_coefficient, reached, units_present, units_total, units_not_voting}`. `reached` comes from `QuorumPolicy`, the same class that opens a question: the web never computes it. For an `open` or `closed` assembly; 409 `assembly_not_open` for the others. No cache: one screen or two poll it. It is information: opening a question measures again.
- **B5, `GET A/attendance/not-voting`** (`events.convene` and `units.manage`, 403 without either): `[{unit_id, tower, number}]`, the present units with `may_vote = false`, never why or how much.
- **B6, `GET /assemblies/convening-rules`** (`events.convene`): `{min_notice_days, earliest_at}`. Declared before `/{assembly_id}`.
- **B6, `GET A/opening-check`** (`events.convene`): `{units_loaded, coefficient_total, coefficient_tolerance, coefficients_ok, opens_on, is_the_day, good_standing_deadline, deadline_passed}`; 409 `not_convened`. `plan_opening` and this route share the same pure checks, so the screen and the opening cannot disagree. It reserves nothing: the opening checks again.
- **B6, `GET A/units`** (`events.convene`): `[{unit_id, tower, number}]`, to register by hand and to name the units of attendance and votes. The community's units until it opens, those of `assembly_unit` afterwards. No coefficient, owner or standing.
- **Tests:** exactly half does not reach quorum and the smallest coefficient above does; a unit with outstanding items adds to the quorum and to `units_not_voting`; a unit with two owners counts once; each failed opening check alone, compared with what `open` answers for the same data; the not-voting list with only one of the two permissions; a unit loaded after the opening. No `(C)` of their own; `test_attendance.py` keeps the one-entry rule.

### B2 and B3. Proxy code and names in the proxies

- **Table `proxy_code`** (`community_id`, `person_id`, `code`, `created_at`): PK `(community_id, person_id)`, `UNIQUE (community_id, code)`, RLS forced, no foreign key to `residents` (none crosses modules). The application role has `UPDATE` only on `code` and `created_at` and no `DELETE`. A replaced code is not kept: it is an identifier, not history; the proxies it produced are.
- **The code:** 8 characters of base32 (`A` to `Z`, `2` to `7`) from `secrets`, 40 bits, shown as `R4TN 6HYP`; spaces and case are ignored when read. Per person and community, not per assembly, and valid until its owner changes it. It is stored readable because its owner must see it again; all it allows is reading a name and naming that person. Never logged.
- **`GET /proxy-code`** (a person with a relation in force; 403 otherwise): `{code}`, null when they have none: a `GET` writes nothing. **`POST /proxy-code`:** creates it or replaces it with another (200 `{code}`).
- **`POST A/proxies/holder`** (an owner; body `{code}`): `{name}`, so the owner confirms who it is before granting. 404 `holder_not_found` for an unknown code or one of someone who is no longer a resident; 422 for their own. In the body, so the code stays out of the access logs.
- **`POST A/proxies`** takes exactly one of `grantee_person_id` and `holder_code` (422 with both or none). By id, only someone related to that same unit, whom the owner already sees; anyone else is 404, so an id is no way around the code. The limit, the lock and the one-proxy index do not change.
- **B3:** each proxy carries `tower`, `number`, `grantor_name` and `grantee_name`. The convener reads all, an owner those of their units (today a co-owner may revoke a proxy they cannot see) and a holder those they hold granted. The names come from `residents.api.names_of_persons`.
- **Known limit:** no limit on wrong codes. With 40 bits a guess is not practical and a hit gives a name; the security review of the change decides if it needs one.
- **`(C)` tests:** two simultaneous first `POST /proxy-code` of one person leave one row, and the code read afterwards is the stored one; three owners at once with the same code and a limit of 2 get two proxies and one `proxy_limit_reached`; a code changed while it is being used either grants or answers 404, never names someone else. **Others:** a collision draws again; the code of a former resident, of another community and one's own; the id of a neighbour is 404; who sees which names.

### B7. Correct or discard a draft question

- **`PATCH A/questions/{question_id}`** (`events.convene`; one or more of `text`, `majority`, `ballot`, 422 with none): 200. **`POST A/questions/{question_id}/discard`** (`events.convene`): 200. Both are one conditional `UPDATE ... WHERE status = 'draft'` with the assembly read `FOR SHARE`; 409 `question_not_draft` or `assembly_finished`.
- **Discarded is a state, not a deletion:** `question.status` gains `discarded`, with `discarded_at` and `discarded_by` and a `CHECK` that ties them. No list, result or minutes shows it; its route answers 404. `position` is never reused, so an open question's number does not change and the minutes may skip a number. The application role gains `UPDATE` on `text`, `majority`, `ballot`, `discarded_at` and `discarded_by`.
- **Edits are not audited** (technical): a draft decides nothing, and an opened question can no longer change.
- **Deployment:** the previous code cannot read `discarded`; nothing is in production yet, so both ship together.
- **`(C)` tests:** an edit and an opening at once: the question opens with the old or the new text and never changes after opening; a discard and an opening at once have one winner; two discards at once, one 200 and one 409. **Others:** an open or closed question refuses both; owners stop seeing a discarded one; the minutes omit it.

### B8. Email when an assembly is cancelled

- **`POST A/cancel`** (`events.convene`, same answer): after its conditional `UPDATE` wins, it queues one notification in the same transaction. Recipients: `residents.api.audience` at that instant plus the holders of granted proxies of that assembly, each person once. The holders are read after the claim, which waits for the grants in flight (they hold `FOR SHARE`), so none is missed. With nobody to tell, it still cancels.
- **Text:** fixed Spanish, subject `Asamblea cancelada: <title>`, with the date, time and place it had and that a new notice will come if it is held another day. It gives no reason and says nothing about who holds a proxy.
- **`(C)` tests:** two cancellations at once, one 200, one 409 and one email per person; a cancellation and an opening at once: emails only if the cancellation won; a grant and a cancellation at once: a holder whose grant succeeded is told. **Others:** an owner who also holds a proxy gets one; a revoked holder gets none; a failed queue insert undoes the cancellation; email down, the cancellation stands.

## Tests (C)

- Triple vote: both owners and the proxy holder vote at once against 2 instances; 1 vote, 2 clear rejections.
- Retried vote: the same vote 3 times; 1 vote, 3 identical responses.
- Stampede: 1,200 units in 60 seconds; the counted total matches exactly what is stored.
- Unit with outstanding items: the vote is rejected; its attendance is still recorded.
- Rule changed mid-flight: the open assembly keeps the original rule.
- Closed question: a vote arriving 1 second after closing is rejected and the result does not change.
- Quorum: both owners of a unit register attendance; the unit counts once.
- Proxy limit: 3 owners delegate at once to someone with a limit of 2; 2 accepted, 1 rejected.
- Two simultaneous openings: one opens, the others are refused, and the copy has one row per unit (`tests/assemblies/integration/test_opening.py`).
- Convening twice at once with one key: one assembly, one notice per owner (`tests/assemblies/integration/test_convene_concurrency.py`).
- Interrupted notice: everyone gets 1 notification, nobody gets 2 (`tests/notifications/integration/test_notice_concurrency.py` holds the queue side; the assembly and its sends are one transaction).

## Never

- The option of a secret vote in the logs, in a trace, or in a row that also holds the unit.

## Open question

- Rule 8 (2026-11-30, the author took the suggestion to make it per community): Ministerio de Vivienda wrote in a 2010 concept (link not kept) that Ley 675 does not require being in good standing to vote and the community's regulation may require it. The restriction should reflect each community's regulation. Approved 2026-12-04: a per-community switch, **on** by default.
- Unverified with a lawyer: whether owners in arrears count towards quorum (art. 37 and its parágrafo 2 were not read in full); second-call meetings (art. 41: reportedly a third working day later, any plural number of owners, never for qualified-majority decisions, art. 46); and sentence C-522 de 2002, which conditioned art. 37 parágrafo 2 so that the vote by coefficient would apply only to economic decisions in housing, which may contradict rule 7 for other questions. Until the lawyer answers (2026-12-04), quorum and majority are separate, replaceable policy classes, so a ruling changes one class and not the voting flow.
- **Majorities, for the lawyer (found 2026-12-28 by reading arts. 45 and 46 on leyes.co, not on an official source):** art. 45 decides with "la mitad más uno de los coeficientes de propiedad representados en la respectiva sesión", while `SimpleMajority` only asks for more yes than no, so 26 % yes against 20 % no with 60 % present is approved here and would not be under that text. Art. 46 measures the 70 % over the coefficients "que integran el edificio o conjunto", while `QualifiedMajority` uses those present. Art. 45 calls decisions against it "absolutamente nulas". Also open: whether units that attend but may not vote belong to the base. Nothing changes until the lawyer answers; do not run a real assembly with these policies before that.
- **Also for the lawyer (2026-12-28):** whether the administrator may grant a proxy on behalf of an owner, and how someone with no account votes.
- The project document says a lottery "is convened just like an assembly", but `lottery` cannot import from `assemblies`. Where the shared notice lives is still undecided.
