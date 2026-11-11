"""FastAPI endpoints of reservations."""

from fastapi import APIRouter

router = APIRouter(prefix="/communities/{community_id}/reservations", tags=["reservations"])
