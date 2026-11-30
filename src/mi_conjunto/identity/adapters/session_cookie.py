"""The refresh cookie and the CSRF check of the endpoints that read it (approved 2026-11-23).

The cookie is `httpOnly`, `Secure` and `SameSite=Strict`, and its path covers only identity's
endpoints, so the browser never sends it anywhere else. Refreshing and logging out also need
the `X-Requested-With: mi-conjunto` header and an `Origin` equal to the web app's: a page on
another site cannot set either, so it cannot use the cookie (CSRF). Missing or wrong: 403.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Annotated, Final

from fastapi import Depends, Header, HTTPException, Request, Response, status

from mi_conjunto.shared.api import ErrorResponse

COOKIE_NAME: Final = "mc_refresh"
CSRF_HEADER: Final = "X-Requested-With"
CSRF_VALUE: Final = "mi-conjunto"


@dataclass(frozen=True, slots=True)
class RefreshCookie:
    path: str
    allowed_origin: str

    def set(self, response: Response, token: str, expires_at: datetime, now: datetime) -> None:
        response.set_cookie(
            COOKIE_NAME,
            token,
            max_age=max(int((expires_at - now).total_seconds()), 0),
            path=self.path,
            secure=True,  # always (approved 2026-11-23): no setting can turn it off
            httponly=True,
            samesite="strict",
        )

    def clearing_header(self) -> str:
        """The `Set-Cookie` that removes the cookie, for answers raised as exceptions."""
        response = Response()
        response.delete_cookie(
            COOKIE_NAME, path=self.path, secure=True, httponly=True, samesite="strict"
        )
        return response.headers["set-cookie"]


def refresh_cookie(request: Request) -> RefreshCookie:
    cookie: RefreshCookie = request.app.state.identity.cookie
    return cookie


CookieSettings = Annotated[RefreshCookie, Depends(refresh_cookie)]

_REFUSED = HTTPException(status.HTTP_403_FORBIDDEN, detail="Cross-site request refused")


def same_site_only(
    cookie: CookieSettings,
    origin: Annotated[str | None, Header()] = None,
    x_requested_with: Annotated[str | None, Header()] = None,
) -> None:
    if x_requested_with != CSRF_VALUE or origin != cookie.allowed_origin:
        raise _REFUSED


SameSiteOnly = Depends(same_site_only)

CSRF_RESPONSES: dict[int | str, dict[str, object]] = {
    status.HTTP_403_FORBIDDEN: {
        "model": ErrorResponse,
        "description": "Cross-site request refused: missing header or foreign origin",
    },
}
