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

## Decisions

- Passwords: argon2id (argon2-cffi defaults, RFC 9106). At least 12 and at most 128 characters; no composition rules. A hash made with weaker parameters is upgraded on the next successful login.
- Access token: JWT HS256 with only `sub`, `iss`, `iat`, `exp`. Its expiry is checked against the `Clock` port. The secret is `JWT_SECRET` (at least 32 characters, `AuthSettings`).
- Every request reads the account: a disabled account stops working at once, even with a token that has not expired.
- Login rate limit: 5 failures per email and 20 per IP within a 15-minute sliding window; then 429 with `Retry-After`. Wrong password, unknown email and disabled account all get the same 401, and an unknown email still costs an argon2 check, so the login does not reveal who has an account.
- The login use case returns the rejection instead of raising it: the failed attempt is committed before answering.
- The platform administrator is a global role, so it lives here and not in `residents` (whose permissions are per community). It is checked on every request, never carried in the token.
- The first administrator is created with `just create-admin <email> "<name>"`.

## For other modules (`identity.api`)

- `CurrentAccountId`: route parameter; 401 without a valid token for an active account.
- `PlatformAdministratorId`: the same, plus 403 if the caller is not a platform administrator.
