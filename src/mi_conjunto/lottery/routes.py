"""FastAPI endpoints of lottery."""

from fastapi import APIRouter

router = APIRouter(prefix="/communities/{community_id}/lotteries", tags=["lottery"])
