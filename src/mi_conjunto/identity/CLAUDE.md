# identity

Owns accounts, login and sessions.

- **Answers to others:** who the user of this request is; an invitation's address and link (to email it).
- **May import from:** `shared`.

## Rules

- A person has a single account, even if they own several units or belong to several communities.
- The JWT carries no community, roles or permissions: those are validated on every request (`residents` module, M8). It lasts 15 minutes.
- The invitation to activate an account arrives by email, expires after 72 hours and works once (H2, M7). Activating it sets the password and opens the account.
- A minor has no account (H3): they do not exist in this module.

## Tables (schema `identity`)

| Table | Columns | Integrity |
| --- | --- | --- |
| `account` | `id`, `email`, `full_name`, `password_hash`, `created_at`, `disabled_at` | `email` unique and stored in lower case (`INSERT ... ON CONFLICT`) |
| `platform_administrator` | `account_id`, `valid_from`, `valid_until` | Partial unique index: one open grant per account. Revoked by closing `valid_until`, never deleted |
| `login_attempt` | `email`, `ip`, `attempted_at` | Failed logins only; indexed by `(email, attempted_at)` and `(ip, attempted_at)`. Rows older than 24 hours are deleted by a recurring global job |
| `invitation` | `id`, `email`, `full_name`, `created_at`, `expires_at`, `used_at`, `superseded_at` | Partial unique index on `email` where `used_at` and `superseded_at` are both null: one open invitation per address. `used_at` and `superseded_at` never both set. Never deleted. Holds no token |
| `refresh_token` | `id`, `family_id`, `account_id`, `digest`, `family_started_at`, `issued_at`, `expires_at`, `used_at`, `revoked_at` | `digest` unique (SHA-256 of the token, never the token). Replaced and revoked rows stay: they are how a copied token is recognised |

## Decisions

- Passwords: argon2id (argon2-cffi defaults, RFC 9106). At least 12 and at most 128 characters; no composition rules. A hash made with weaker parameters is upgraded on the next successful login.
- Access token: JWT HS256 with only `sub`, `iss`, `iat`, `exp`. Its expiry is checked against the `Clock` port. The secret is `JWT_SECRET` (at least 32 characters, `AuthSettings`).
- Every request reads the account: a disabled account stops working at once, even with a token that has not expired.
- Login rate limit: 5 failures per email and 20 per IP within a 15-minute sliding window; then 429 with `Retry-After`. Wrong password, unknown email and disabled account all get the same 401, and an unknown email still costs an argon2 check, so the login does not reveal who has an account.
- The login use case returns the rejection instead of raising it: the failed attempt is committed before answering.
- The platform administrator is a global role, so it lives here and not in `residents` (whose permissions are per community). It is checked on every request, never carried in the token.
- The first administrator is created with `just create-admin <email> "<name>"`.
- (2026-11-22) Browser sessions: the access token is kept in memory by the web app; the refresh token (M7) is an `httpOnly`, `Secure`, `SameSite` cookie set by the backend, rotated on every use, with CSRF protection on the refresh endpoint. No token is ever stored in browser storage.

### Invitations (approved 2026-11-30, M7)

- **Who invites:** platform administrators only, until M8 brings community roles. `POST /identity/invitations` (`{email, full_name}`): `201`, `409` if the address already has an account (explicit: the caller is an authenticated administrator), `422`.
- **The token is stateless:** `<invitation id as 32 hex>.<HMAC-SHA256 of the id under INVITATION_SECRET>`. Nothing secret rests in the database or in the job queue, which never deletes finished jobs. It needs `INVITATION_SECRET` (at least 32 characters, different from `JWT_SECRET` and `JOB_RUNNER_SECRET`; the app refuses to start otherwise). Rotating the key invalidates the open invitations. The link is `WEB_BASE_URL + /activate#token=<token>`: the token is in the URL fragment, which a browser never sends to a server, so it stays out of access logs and `Referer`.
- **One open invitation per address:** a new invitation retires the open one (`superseded_at`) in the same transaction, under a transaction-level advisory lock on the address plus the partial unique index. Replaced, used, expired and unknown invitations all answer the same `404` on activation, so a token holder learns nothing.
- **Activation:** `POST /identity/invitations/activate` (`{token, password}`): `201`, `404`, `409` (the address got an account meanwhile; the invitation is then not consumed), `422` (password policy; the invitation stays usable). The invitation is consumed with a conditional `UPDATE ... RETURNING` (the single winner of simultaneous activations) in the same transaction that opens the account. The account's name is the invited one. It does not log the person in.
- **The email:** `Invite` saves the invitation and queues a global job (`INVITATION_EMAIL`, payload `{invitation_id}` only) in the same transaction. `identity` cannot import `notifications`, so main registers `notifications.api.SendInvitationHandler` for that kind; it asks `identity.api.InvitationDirectory` for the address and link at send time, so a replaced, used or expired invitation sends nothing and the job fails for good.
- **Clean-up of `login_attempt`:** a global job (`PURGE_LOGIN_ATTEMPTS`) deletes attempts older than 24 hours (the rate limit looks back 15 minutes). Each run queues its successor an hour later, in the same transaction, so a failed run rolls both back. The first run is queued by the migration. If one run fails 5 times the chain stops and the failed job is the anomaly to act on.

### Browser sessions (approved 2026-11-22 and 2026-11-30, M7)

- `POST /identity/token` also sets the refresh cookie: name `refresh_token`, `HttpOnly`, `Secure`, `SameSite=Strict`, `Path=/identity`, 7 days. The access token (15 minutes) stays in the web app's memory.
- **A session is a family of refresh tokens.** Each use replaces the token (`POST /identity/token/refresh`) with a new one, in the same family. A token lasts 7 days; the whole family at most 30 days from login, however often it is renewed. Tokens are 256 random bits, stored only as SHA-256.
- **Reuse:** presenting a token already replaced revokes the whole family (it was copied), except within 10 seconds of the replacement (two tabs refreshing at once): then only that request gets `401` and the session lives. Simultaneous refreshes of one token have a single winner (conditional `UPDATE ... RETURNING`). The revocation is committed before answering `401`.
- A disabled account cannot refresh, and its family is revoked. `POST /identity/logout` revokes the family and clears the cookie (`204`).
- **CSRF:** on top of `SameSite=Strict`, both cookie endpoints require the `Origin` header to equal the origin of `WEB_BASE_URL`; otherwise `403`, and the token is not used. Browsers always send `Origin` on a `POST`.
- **Rule for the web client (M-web, not built yet):** a `401` on `POST /identity/token/refresh` means the session is over; the app clears its state and sends the person to log in. It never retries the same cookie, and when two tabs may refresh at once only one renews (a lock in the browser) so the other reads the cookie the first one set. A replaced token is recognised even after it expires, so a copy is detected whenever it is presented.
- Not done: deleting expired `refresh_token` rows (nothing reads them but the family check); decide with the retention items in `ROADMAP.md`.

## For other modules (`identity.api`)

- `CurrentAccountId`: route parameter; 401 without a valid token for an active account.
- `PlatformAdministratorId`: the same, plus 403 if the caller is not a platform administrator.
- `active_account_email(session, account_id)`: the address of an account that exists and is not disabled, or `None`. Used by `notifications` to send to an account (approved 2026-11-22: until M8 a notification's recipient is an account).
- `INVITATION_EMAIL`, `InvitationDirectory`, `PendingInvitation`: the job kind of an invitation's email and what a handler needs to write it (address, name, link, deadline). Used by `notifications` and wired in `main.py`.
- `PURGE_LOGIN_ATTEMPTS`, `PurgeLoginAttemptsHandler`: the recurring clean-up job and its handler, for the composition root.
- `AUTHENTICATED_RESPONSES`, `PLATFORM_ADMINISTRATOR_RESPONSES`: those 401 and 403 answers for a router's or route's `responses=`, so the contract declares them (`tests/test_openapi_contract.py` fails when a route that uses the dependency does not).
