"""FastAPI endpoints of service_requests."""

from fastapi import APIRouter

router = APIRouter(prefix="/communities/{community_id}/service-requests", tags=["service_requests"])
