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
- **The notice of meeting (approved 2026-12-04):** the minimum days come from `communities.api.check_notice_period`, the recipients from `residents.api.audience` and the sending from `notifications.notify`. The votes and attendance are kept permanently (a secret vote carries no unit link).
- The notice respects the minimum days of notice (configurable, 15). It is sent by email and the message for the WhatsApp channel is generated.
- Nobody receives the same notice twice, even if sending is interrupted and resumed.
- The minutes are a PDF with attendance, quorum and the result of each question. They are generated in a separate process, through the queue: they must not slow the platform down for other communities.
- With email down, the assembly and the votes keep working.

## Tests (C)

- Triple vote: both owners and the proxy holder vote at once against 2 instances; 1 vote, 2 clear rejections.
- Retried vote: the same vote 3 times; 1 vote, 3 identical responses.
- Stampede: 1,200 units in 60 seconds; the counted total matches exactly what is stored.
- Unit with outstanding items: the vote is rejected; its attendance is still recorded.
- Rule changed mid-flight: the open assembly keeps the original rule.
- Closed question: a vote arriving 1 second after closing is rejected and the result does not change.
- Quorum: both owners of a unit register attendance; the unit counts once.
- Proxy limit: 3 owners delegate at once to someone with a limit of 2; 2 accepted, 1 rejected.
- Interrupted notice: everyone gets 1 notification, nobody gets 2.

## Never

- The option of a secret vote in the logs, in a trace, or in a row that also holds the unit.

## Open question

- Rule 8 (2026-11-30, the author took the suggestion to make it per community): Ministerio de Vivienda wrote in a 2010 concept (link not kept) that Ley 675 does not require being in good standing to vote and the community's regulation may require it. The restriction should reflect each community's regulation. Approved 2026-12-04: a per-community switch, **on** by default.
- Unverified with a lawyer: whether owners in arrears count towards quorum (art. 37 and its parágrafo 2 were not read in full); second-call meetings (art. 41: reportedly a third working day later, any plural number of owners, never for qualified-majority decisions, art. 46); and sentence C-522 de 2002, which conditioned art. 37 parágrafo 2 so that the vote by coefficient would apply only to economic decisions in housing, which may contradict rule 7 for other questions. Until the lawyer answers (2026-12-04), quorum and majority are separate, replaceable policy classes, so a ruling changes one class and not the voting flow.
- The project document says a lottery "is convened just like an assembly", but `lottery` cannot import from `assemblies`. Where the shared notice lives is still undecided.
