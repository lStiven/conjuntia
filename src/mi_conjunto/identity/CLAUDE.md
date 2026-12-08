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
| `invitation` | `id`, `email`, `full_name`, `created_at`, `expires_at`, `used_at`, `superseded_at`, `origin_community` (nullable) | Partial unique index on `email` where `used_at` and `superseded_at` are both null: one open invitation per address. `used_at` and `superseded_at` never both set. Never deleted. Holds no token |
| `refresh_token` | `id`, `family_id`, `account_id`, `token_hash`, `issued_at`, `expires_at`, `family_expires_at`, `rotated_at`, `revoked_at` | Only the SHA-256 of the token (32 bytes, unique). One family per login, indexed; the first token's `id` equals `family_id` and is the session's lock, held by a foreign key `family_id -> refresh_token(id)` (a token whose family has no first token cannot be written). A token ends rotated, revoked or expired; a family is deleted 30 days after its 30-day limit (see "Invitations"). Global like the account (no `community_id`) |

## Decisions

- Passwords: argon2id (argon2-cffi defaults, RFC 9106). At least 12 and at most 128 characters; no composition rules. A hash made with weaker parameters is upgraded on the next successful login.
- Access token: JWT HS256 with only `sub`, `iss`, `iat`, `exp`. Its expiry is checked against the `Clock` port. The secret is `JWT_SECRET` (at least 32 characters, `AuthSettings`).
- Every request reads the account: a disabled account stops working at once, even with a token that has not expired.
- Login rate limit: 5 failures per email and 20 per IP within a 15-minute sliding window; then 429 with `Retry-After`. Wrong password, unknown email and disabled account all get the same 401, and an unknown email still costs an argon2 check, so the login does not reveal who has an account.
- The login use case returns the rejection instead of raising it: the failed attempt is committed before answering.
- **The per-email login limit is (C) (2026-12-08, technical):** `Login` first counts without a lock and answers 429 at once if the email or the IP is already over its limit (a flood at a blocked address queues on nothing). Otherwise it takes `lock_address` on the email, counts again, and reads the clock only then, so simultaneous guesses at one address take turns until the commit and at most 5 wrong passwords per window are evaluated. Same lock as invitations, activation and `residents`; login takes only row locks after it (`account` update on rehash, `refresh_token` inserts), which none of them holds before the address lock, so no deadlock. Cost: evaluated attempts at one address are serialized, which is the point; the wait has no `lock_timeout` (a timeout would surface as an unmapped 500), bounded in practice because after 5 committed failures everyone takes the fast 429. Test: `tests/identity/integration/test_login_concurrency.py` (12 attempts held open after counting, exactly 5 evaluated; fails without the lock).
- **The per-IP limit (20) is not (C):** it is a count and an insert with no lock, so simultaneous requests from one IP at different addresses can exceed it by about the connection-pool width. Locking the IP would serialize every login behind a proxy or the `"unknown"` fallback, so it stays approximate (2026-12-08, technical); revisit with the deployment's real client-IP handling (M15).
- The platform administrator is a global role, so it lives here and not in `residents` (whose permissions are per community). It is checked on every request, never carried in the token.
- The first administrator is created with `just create-admin <email> "<name>"`.
- (2026-11-22) Browser sessions: the access token is kept in memory by the web app; the refresh token (M7) is an `httpOnly`, `Secure`, `SameSite` cookie set by the backend, rotated on every use, with CSRF protection on the refresh endpoint. No token is ever stored in browser storage.

### Sessions (approved 2026-11-23)

- `POST /identity/token` answers the access token and sets the refresh cookie `mc_refresh`: `httpOnly`, always `Secure` (no setting turns it off), `SameSite=Strict`, path `REFRESH_COOKIE_PATH` (default `/api/identity`, what the browser sees behind the web app's proxy). The refresh token is 256 random bits; only its SHA-256 is stored, and it never appears in a body.
- Each login opens a family. `POST /identity/refresh` rotates the token (a new one replaces it) and answers a new access token. A session ends after 7 days without use or 30 days after the login, whichever comes first.
- A rotated token still refreshes for 30 seconds (two tabs at once each get their own token), even if its own 7 idle days ended within those seconds (approved 2026-11-23: the grace is checked before the token's own expiry); used later (expired or not, while the family's 30 days last), it is taken as stolen and the whole family is revoked (committed before answering 401). A disabled account's family is revoked on its next refresh.
- `POST /identity/logout` revokes the family and removes the cookie; without a valid cookie it still answers 204.
- CSRF: refresh and logout require `X-Requested-With: mi-conjunto` and an `Origin` equal to `WEB_BASE_URL`; otherwise 403 and nothing changes. `WEB_BASE_URL` is required: the app refuses to start without it, and a wrong value refuses every refresh (fails closed).
- Concurrency: the first token of a family has the family's id, and every change of a session (refresh, revocation, logout) first locks that one row (`FOR UPDATE`) and only then reads the token. So a stolen token and its owner refreshing at the same instant run one after the other, the revocation reaches every token, and there is a single lock per session, so no deadlock. (C) test: `tests/identity/integration/test_sessions_concurrency.py`.

### Invitations (approved 2026-11-30, M7; replaces the 2026-11-23 design)

- **Who invites:** platform administrators only, until M8 brings community roles. `POST /identity/invitations` (`{email, full_name}`): `201`, `409` if the address already has an account (explicit: the caller is an authenticated administrator), `422`.
- **The token is stateless:** `<invitation id as 32 hex>.<HMAC-SHA256 of the id under INVITATION_SECRET>`. Nothing secret rests in the database or in the job queue, which never deletes finished jobs. It needs `INVITATION_SECRET` (at least 32 characters, different from `JWT_SECRET` and `JOB_RUNNER_SECRET`; the app refuses to start otherwise). Rotating the key invalidates the open invitations. The link is `WEB_BASE_URL + /activate#token=<token>` (`WEB_BASE_URL` is `SessionSettings.web_base_url`): the token is in the URL fragment, which a browser never sends to a server, so it stays out of access logs and `Referer`.
- **One open invitation per address (C):** a new invitation retires the open one (`superseded_at`) in the same transaction, under a transaction-level advisory lock on the address plus the partial unique index. Replaced, used, expired and unknown invitations all answer the same `404` on activation, so a token holder learns nothing.
- **Activation (C):** `POST /identity/invitations/activate` (`{token, password}`): `201`, `404`, `409` (the address got an account meanwhile; the invitation is then not consumed), `422` (password policy; the invitation stays usable). The invitation is consumed with a conditional `UPDATE ... RETURNING` (the single winner of simultaneous activations) in the same transaction that opens the account. The account's name is the invited one. It does not log the person in.
- **(C) tests:** `tests/identity/integration/test_invitation_concurrency.py` (simultaneous activations of one invitation have a single winner; simultaneous invitations to one address leave exactly one open).
- **The email:** `Invite` saves the invitation and queues a global job (`INVITATION_EMAIL`, payload `{invitation_id}` only) in the same transaction. `identity` cannot import `notifications`, so main registers `notifications.api.SendInvitationHandler` for that kind; it asks `identity.api.InvitationDirectory` for the address and link at send time, so a replaced, used or expired invitation sends nothing and the job fails for good.
- **Clean-up of `login_attempt` (replaces the 2026-11-23 maintenance task and its 30 days):** a global job (`PURGE_LOGIN_ATTEMPTS`) deletes attempts older than 24 hours (the rate limit looks back 15 minutes). Each run queues its successor an hour later, in the same transaction, so a failed run rolls both back. The migration queues the first run, and the job runner keeps the chain alive (approved 2026-11-30): `main.py` lists `PURGE_LOGIN_ATTEMPTS` as recurring, so each call of `POST /internal/jobs/run`, after running the due jobs, queues a new run when none is pending (`shared` `ensure_pending`). A run that failed 5 times stays failed as the anomaly to look at, and a new chain starts within two minutes.

- **Clean-up of ended sessions (approved 2026-11-23, mechanism 2026-11-30):** a global job (`PURGE_REFRESH_TOKENS`) deletes every token of the families whose `family_expires_at` passed more than 30 days ago, an approved exception to keeping history so the table does not grow without end. One `DELETE` takes a whole family, so the foreign key to its first token never blocks it; a family past its limit can no longer rotate, and a refresh or logout that was waiting for the lock of a family the clean-up just deleted finds no token and answers as for an unknown one (401, or 204 for logout). It runs once a day and chains and recovers exactly like `PURGE_LOGIN_ATTEMPTS` (its migration queues the first run; `main.py` lists it as recurring).

### M8 additions (approved 2026-12-04)

- **Who invites:** community administrators too, through `residents` (which registers the person first and then asks identity to invite). The platform keeps `POST /identity/invitations` for the first administrators.
- **`InvitationActivated(account_id, email)`:** an internal event published in the activation transaction, so `residents` links the person that was waiting for that address. Identity never imports `residents`.
- **`identity.api.invite_account(session, clock, email=, full_name=, community_id=)` (M8.3):** the invitation from inside a community. Its email is queued as that community's job (`community_id` set): a global job cannot be written under a community context. The handler needs only the invitation id, so it runs the same. The caller holds `lock_address`.
- **`identity.api.account_id_for_email(session, email)`:** the id of an active account with that address, or `None`; `residents` uses it to link a person at once. Only callers that are already authenticated administrators may expose its result, as with the explicit `409` above.

- **Who may replace an open invitation (approved 2026-12-07):** an invitation records `origin_community` (NULL: the platform; not named `community_id`, the table is global). A community's administrator never retires an invitation another inviter left open (`InvitationRefused`, answered 409 by `residents`), and cannot re-invite the same address within `COOLDOWN` (5 minutes, a technical default) of its own open invitation, so one request cannot become a stream of emails. The platform may replace any, through `POST /identity/invitations` (a platform administrator acting inside a community route is treated as that community). An expired invitation holds nothing. The rule is the pure `check_may_replace` (domain) and runs under the address lock. Both refusals share one message. Accepted trade-offs, recommended and approved 2026-12-07: the bare 409 still tells a community that someone else holds the address, and an inviter can keep an address for 72 hours by re-inviting after each cooldown (only the platform can break it). Invitations sent from a community before `origin_community` existed read as the platform's.
- **Address lock (M8.2b):** `lock_address(session, email)` is a transaction advisory lock per address, taken by an invitation (`replace_open`), by the activation before it consumes the invitation, and by `residents` before it looks an address up. Same order everywhere (address lock, then invitation row), so no deadlock.

## For other modules (`identity.api`)

- `CurrentAccountId`: route parameter; 401 without a valid token for an active account.
- `PlatformAdministratorId`: the same, plus 403 if the caller is not a platform administrator.
- `lock_address(session, email)`: see "Address lock" above.
- `Email`: an address trimmed and in lower case; `Email.parse` raises `InvalidAccount` (a `DomainError`) for something that is not one. `residents` stores a person's `invited_email` in this form (M8.1), so it matches the account and the invitation later.
- `active_account_email(session, account_id)`: the address of an account that exists and is not disabled, or `None`. Used by `notifications` to send to an account (approved 2026-11-22: until M8 a notification's recipient is an account).
- `INVITATION_EMAIL`, `InvitationDirectory`, `PendingInvitation`: the job kind of an invitation's email and what a handler needs to write it (address, name, link, deadline). Used by `notifications` and wired in `main.py`.
- `PURGE_LOGIN_ATTEMPTS`, `PurgeLoginAttemptsHandler`, `PURGE_REFRESH_TOKENS`, `PurgeRefreshTokensHandler`: the recurring clean-up jobs and their handlers, for the composition root.
- `AUTHENTICATED_RESPONSES`, `PLATFORM_ADMINISTRATOR_RESPONSES`: those 401 and 403 answers for a router's or route's `responses=`, so the contract declares them (`tests/test_openapi_contract.py` fails when a route that uses the dependency does not).
