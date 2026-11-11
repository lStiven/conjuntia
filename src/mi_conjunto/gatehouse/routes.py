"""FastAPI endpoints of gatehouse."""

from fastapi import APIRouter

router = APIRouter(prefix="/communities/{community_id}/gatehouse", tags=["gatehouse"])
