# identity

Owns accounts, login and sessions.

- **Answers to others:** who the user of this request is.
- **May import from:** `shared`.

## Rules

- A person has a single account, even if they own several units or belong to several communities.
- The JWT carries no community, roles or permissions: those are validated on every request (`residents` module, M8). It lasts 15 minutes.
- The invitation to activate an account arrives by email and expires after 72 hours (H2, M7).
- A minor has no account (H3): they do not exist in this module.

## Tables (schema `identity`)

| Table | Columns | Integrity |
| --- | --- | --- |
| `account` | `id`, `email`, `full_name`, `password_hash`, `created_at`, `disabled_at` | `email` unique and stored in lower case (`INSERT ... ON CONFLICT`) |
| `platform_administrator` | `account_id`, `valid_from`, `valid_until` | Partial unique index: one open grant per account. Revoked by closing `valid_until`, never deleted |
| `login_attempt` | `email`, `ip`, `attempted_at` | Failed logins only; indexed by `(email, attempted_at)` and `(ip, attempted_at)` |
| `refresh_token` | `id`, `family_id`, `account_id`, `token_hash`, `issued_at`, `expires_at`, `family_expires_at`, `rotated_at`, `revoked_at` | Only the SHA-256 of the token (32 bytes, unique). One family per login, indexed; the first token's `id` equals `family_id` and is the session's lock, held by a foreign key `family_id -> refresh_token(id)` (a token whose family has no first token cannot be written). A token ends rotated, revoked or expired; a family is deleted 30 days after its 30-day limit (see "Failed logins"). Global like the account (no `community_id`) |

## Decisions

- Passwords: argon2id (argon2-cffi defaults, RFC 9106). At least 12 and at most 128 characters; no composition rules. A hash made with weaker parameters is upgraded on the next successful login.
- Access token: JWT HS256 with only `sub`, `iss`, `iat`, `exp`. Its expiry is checked against the `Clock` port. The secret is `JWT_SECRET` (at least 32 characters, `AuthSettings`).
- Every request reads the account: a disabled account stops working at once, even with a token that has not expired.
- Login rate limit: 5 failures per email and 20 per IP within a 15-minute sliding window; then 429 with `Retry-After`. Wrong password, unknown email and disabled account all get the same 401, and an unknown email still costs an argon2 check, so the login does not reveal who has an account.
- The login use case returns the rejection instead of raising it: the failed attempt is committed before answering.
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

### Invitations (approved 2026-11-23, H2)

- An invitation is to a community: the route lives under `/communities/{community_id}/...` and, until M8, only a platform administrator sends it.
- The invited account is created at once, without a password; login refuses it with the usual 401 until it is activated. Inviting an email that already has an active account answers 409 and sends nothing. Inviting again an email with a pending invitation closes the old one (its link stops working) and sends a new one valid for 72 hours.
- The link carries a token that is the invitation id signed with HMAC and its own secret (`INVITATION_SECRET`): it is computed when the email is sent and never stored; expiry and single use come from the invitation's row. Link: `{WEB_BASE_URL}/activar#t=<token>` (after `#`, so it never reaches server logs or `Referer`).
- identity cannot import `notifications` (lower level), so issuing an invitation publishes an internal event that `notifications` reacts to in the same transaction; its email job asks `identity.api` for the signed link when it sends.
- Email: subject "Te invitaron a Mi Conjunto"; the body names the community, carries the link and says it expires in 72 hours and can be ignored if unexpected.
- Activating sets the password and answers like a login (access token and refresh cookie).

### Failed logins (approved 2026-11-23)

- `login_attempt` rows older than 30 days are deleted by a global maintenance task of the job runner (see `shared/CLAUDE.md`), not through the queue.
- The same task deletes the refresh-token families whose `family_expires_at` passed more than 30 days ago (approved 2026-11-23: an explicit exception to keeping history, so the table does not grow without end while a month of trace remains).

## For other modules (`identity.api`)

- `CurrentAccountId`: route parameter; 401 without a valid token for an active account.
- `PlatformAdministratorId`: the same, plus 403 if the caller is not a platform administrator.
- `active_account_email(session, account_id)`: the address of an account that exists and is not disabled, or `None`. Used by `notifications` to send to an account (approved 2026-11-22: until M8 a notification's recipient is an account).
- `AUTHENTICATED_RESPONSES`, `PLATFORM_ADMINISTRATOR_RESPONSES`: those 401 and 403 answers for a router's or route's `responses=`, so the contract declares them (`tests/test_openapi_contract.py` fails when a route that uses the dependency does not).
