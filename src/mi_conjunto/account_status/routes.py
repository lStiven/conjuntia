"""FastAPI endpoints of account_status."""

from fastapi import APIRouter

router = APIRouter(prefix="/communities/{community_id}/account-status", tags=["account_status"])
