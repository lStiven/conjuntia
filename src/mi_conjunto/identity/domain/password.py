"""What a password must be before it is hashed. The plain text never leaves memory."""

from __future__ import annotations

from typing import Final

from mi_conjunto.shared.api import DomainError

PASSWORD_MIN_LENGTH: Final = 12
PASSWORD_MAX_LENGTH: Final = 128


class WeakPassword(DomainError):
    """The password does not meet the policy."""


def check_password_policy(password: str) -> None:
    """Length is what protects most; composition rules mostly produce 'Password1!'."""
    if len(password) < PASSWORD_MIN_LENGTH:
        raise WeakPassword(f"A password has at least {PASSWORD_MIN_LENGTH} characters")
    if len(password) > PASSWORD_MAX_LENGTH:
        raise WeakPassword(f"A password has at most {PASSWORD_MAX_LENGTH} characters")
    if not password.strip():
        raise WeakPassword("A password cannot be only whitespace")
