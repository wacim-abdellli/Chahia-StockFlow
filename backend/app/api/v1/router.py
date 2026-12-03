"""API v1 router aggregation."""

from fastapi import APIRouter

from app.api.v1 import audit, auth, batches, catalogue, documents, health, sage, users

api_router = APIRouter()
api_router.include_router(health.router)
api_router.include_router(auth.router)
api_router.include_router(users.router)
api_router.include_router(catalogue.router)
api_router.include_router(documents.router)
api_router.include_router(batches.router)
api_router.include_router(sage.router)
api_router.include_router(audit.router)
