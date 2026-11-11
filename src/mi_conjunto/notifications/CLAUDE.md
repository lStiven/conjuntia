# notifications

Owns the notification port, the channel adapters and the delivery log.

- **Answers to others:** send a notification to a person or to a community.
- **May import from:** `residents`, `communities`, `identity`, `shared`.

## Rules

- A single notification port with one adapter per channel: email, WhatsApp, Telegram and push. SMS will be an optional channel paid for by the community.
- Whoever asks for a notification knows neither the channel nor the provider.
- No notification is sent inside the request. The pending job is saved in the same transaction as the fact, and a worker from the `shared` queue sends it.
- At most 5 attempts with Fibonacci backoff (1, 1, 2, 3 and 5 minutes). After that it is not sent again: it stays as failed, with the error saved as an anomaly for review.
- Nobody receives the same notification twice, even if sending is interrupted and resumed.
- Sending respects each provider's per-second limit. A notice of meeting is sent in unit order.
- Email is the only exception to zero cost: there is no daily cap.
- A provider being down does not stop the main operation: with email down, the assembly goes on.
- Every external provider is simulated, including the ways it misbehaves.

## How each channel misbehaves

| Channel | Behaviour |
| --- | --- |
| Email | Limits sends per second. Sometimes accepts a send and never delivers it |
| WhatsApp | Goes down for a few hours a month. Does not confirm who read the message |
| Push | Limits sends per second and repeats deliveries |

## Delivery log

It lives in DynamoDB: what was sent to whom, through which channel and with what result. It deletes itself after 90 days (TTL).

| Question | Partition key | Sort key |
| --- | --- | --- |
| Who received a notice of meeting and who did not | `COMMUNITY#12#EVENT#88` | `UNIT#301#PERSON#55#EMAIL` |
| Which notifications a person received (index) | `PERSON#55` | timestamp |

No question is answered by scanning the whole table.

## Tests (C)

- Interrupted notice: sending fails halfway and resumes; everyone gets 1 notification, nobody gets 2.
- A notice to 3,000 people without exceeding the email per-second limit.
- A job that fails 5 times stays as failed with its error and is not retried again.
