"""FastAPI endpoints of assemblies."""

from fastapi import APIRouter

router = APIRouter(prefix="/communities/{community_id}/assemblies", tags=["assemblies"])
