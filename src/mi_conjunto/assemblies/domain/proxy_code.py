"""The code a resident gives an owner so the owner can name them their proxy holder (B2). Pure.

Eight characters of base32, shown as `R4TN 6HYP`: no `0`, `1`, `8` or `9` to mistake for a letter.
"""

from __future__ import annotations

from typing import Final

ALPHABET: Final = "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567"
LENGTH: Final = 8


def read_code(typed: str) -> str | None:
    """The code as it is stored, whatever its case and spaces; `None` when it cannot be one."""
    code = "".join(typed.split()).upper()
    return code if len(code) == LENGTH and set(code) <= set(ALPHABET) else None
