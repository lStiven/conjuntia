"""Public interface of shared: the only thing other modules may import."""

from mi_conjunto.shared.adapters.clock import ManualClock, SystemClock
from mi_conjunto.shared.adapters.community_context import (
    CommunityContext,
    clear_account_context,
    in_community,
    install_community_context,
    set_account_context,
)
from mi_conjunto.shared.adapters.csv_body import (
    MAX_LINE_LENGTH,
    body_chunks,
    decode_lines,
    require_csv,
)
from mi_conjunto.shared.adapters.events import Events
from mi_conjunto.shared.adapters.guards import (
    COMMUNITY_GUARD_RESPONSES,
    Caller,
    community_guard,
    wire_guards,
)
from mi_conjunto.shared.adapters.job_queue import Job, JobHandler, enqueue_job
from mi_conjunto.shared.adapters.naming import NAMING_CONVENTION
from mi_conjunto.shared.adapters.pagination import CursorPage, PageRequest, Pagination, paginate
from mi_conjunto.shared.adapters.web import (
    AppClock,
    DbSession,
    ErrorResponse,
    UnprocessableResponse,
    ValidationIssue,
    install_validation_errors,
)
from mi_conjunto.shared.domain.clock import Clock
from mi_conjunto.shared.domain.errors import DomainError
from mi_conjunto.shared.domain.events import EventPublisher
from mi_conjunto.shared.domain.jobs import PermanentJobError, RetryJobLater
from mi_conjunto.shared.domain.time import (
    LOCAL_ZONE,
    end_of_local_day,
    local_date,
    start_of_local_day,
)

__all__ = [
    "COMMUNITY_GUARD_RESPONSES",
    "LOCAL_ZONE",
    "MAX_LINE_LENGTH",
    "NAMING_CONVENTION",
    "AppClock",
    "Caller",
    "Clock",
    "CommunityContext",
    "CursorPage",
    "DbSession",
    "DomainError",
    "ErrorResponse",
    "EventPublisher",
    "Events",
    "Job",
    "JobHandler",
    "ManualClock",
    "PageRequest",
    "Pagination",
    "PermanentJobError",
    "RetryJobLater",
    "SystemClock",
    "UnprocessableResponse",
    "ValidationIssue",
    "body_chunks",
    "clear_account_context",
    "community_guard",
    "decode_lines",
    "end_of_local_day",
    "enqueue_job",
    "in_community",
    "install_community_context",
    "install_validation_errors",
    "local_date",
    "paginate",
    "require_csv",
    "set_account_context",
    "start_of_local_day",
    "wire_guards",
]
