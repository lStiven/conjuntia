"""Base of every error a business rule raises."""

from __future__ import annotations


class DomainError(Exception):
    """A business rule rejected the operation.

    Each module subclasses it. Routes map the subclasses to HTTP codes, so a
    rejection never reaches the client as a 500.
    """
