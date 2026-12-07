# lottery

Owns enrolments, the frozen list, the seed and the assigned parking spots.

- **Answers to others:** a unit's parking spot.
- **May import from:** `residents`, `account_status`, `communities`, `identity`, `notifications`, `shared`.
- **Permissions:** `events.convene`, `lottery.enrol`.

## Rules

- Only units in good standing take part, according to the account status at the cutoff time (rule 13). Whoever gets into good standing later is out. `account_status` is asked with the cutoff instant.
- Participants: the units that meet the requirements, with the administrator's filters (blocks, units, in arrears, hand-picked). The list is visible to every resident, and each filter shows who applied it and when.
- At the cutoff time, the list and the filters are frozen and published. They are not edited afterwards.
- The lottery runs exactly once, even if the button is pressed twice (rule 14).
- If there are more enrolled units than spots, a waitlist is kept, ordered by the same draw.
- The assignment is valid until the next lottery. If a unit loses its spot, it goes to the first unit on the waitlist.
- The spot belongs to the unit: it is not lost when an owner is removed.
- The frequency is configurable (yearly by default). A tenant enters only if the community allows it (not by default).
- When the lottery opens, the rules in force are copied into the event (rule 16).

## Verifiable

- When the lottery is convened, the system generates a secret and publishes only its fingerprint (hash).
- At draw time it reveals the secret. The seed is the hash of the secret together with the fingerprint of the frozen list.
- The algorithm is deterministic: frozen list + seed always give the same order. Anyone can repeat it.
- No unseeded `random` and no system time inside the algorithm.

## Tests (C)

- Lottery cutoff: a unit gets into good standing 5 minutes after the cutoff; it does not take part.
- Repeatable lottery: it is run twice; there is 1 single valid run and the same result when verified with the published data.

## Decision

- **No shared module (approved 2026-12-04).** The project document says a lottery "is convened just like an assembly", but this module cannot import from `assemblies`. The shared part is `communities.api.check_notice_period` (minimum days of notice), `residents.api.audience` (recipients) and `notifications.notify` (sending). The hash commitment stays here. This closes the open question.
