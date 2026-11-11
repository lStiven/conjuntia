"""FastAPI endpoints of residents."""

from fastapi import APIRouter

router = APIRouter(prefix="/communities/{community_id}/residents", tags=["residents"])
