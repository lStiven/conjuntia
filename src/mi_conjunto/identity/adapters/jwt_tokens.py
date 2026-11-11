"""AccessTokens as JWT signed with HS256.

The expiry is checked against the Clock port, not the system time, so tests can
make 15 minutes pass. The algorithm list is fixed, so a token that claims
`alg: none` or another algorithm is rejected.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Final
from uuid import UUID

import jwt

from mi_conjunto.identity.domain.access_token import (
    ACCESS_TOKEN_LIFETIME,
    AccessToken,
    InvalidToken,
)
from mi_conjunto.identity.domain.account import AccountId

ALGORITHM: Final = "HS256"
ISSUER: Final = "mi-conjunto"


class JwtAccessTokens:
    def __init__(self, secret: str) -> None:
        self._secret = secret

    def issue(self, account_id: AccountId, now: datetime) -> AccessToken:
        expires_at = now + ACCESS_TOKEN_LIFETIME
        claims = {"sub": str(account_id), "iss": ISSUER, "iat": now, "exp": expires_at}
        return AccessToken(jwt.encode(claims, self._secret, algorithm=ALGORITHM), expires_at)

    def read(self, token: str, now: datetime) -> AccountId:
        try:
            claims = jwt.decode(
                token,
                self._secret,
                algorithms=[ALGORITHM],
                issuer=ISSUER,
                options={
                    "require": ["sub", "iss", "iat", "exp"],
                    "verify_exp": False,  # checked below with the Clock
                    "verify_iat": False,
                },
            )
            expires_at = datetime.fromtimestamp(claims["exp"], UTC)
            account_id = AccountId(UUID(claims["sub"]))
        except (jwt.PyJWTError, ValueError, TypeError) as error:
            raise InvalidToken("The token is not valid") from error
        if now >= expires_at:
            raise InvalidToken("The token has expired")
        return account_id
