"""FastAPI endpoints of notifications."""

from fastapi import APIRouter

router = APIRouter(prefix="/communities/{community_id}/notifications", tags=["notifications"])
