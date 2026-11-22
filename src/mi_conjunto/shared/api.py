"""Public interface of shared: the only thing other modules may import."""

from mi_conjunto.shared.adapters.clock import ManualClock, SystemClock
from mi_conjunto.shared.adapters.community_context import (
    CommunityContext,
    install_community_context,
)
from mi_conjunto.shared.adapters.naming import NAMING_CONVENTION
from mi_conjunto.shared.adapters.web import AppClock, DbSession
from mi_conjunto.shared.domain.clock import Clock
from mi_conjunto.shared.domain.errors import DomainError

__all__ = [
    "NAMING_CONVENTION",
    "AppClock",
    "Clock",
    "CommunityContext",
    "DbSession",
    "DomainError",
    "ManualClock",
    "SystemClock",
    "install_community_context",
]
