"""API v1 router aggregation."""

from fastapi import APIRouter

from app.api.v1 import (
    audit,
    auth,
    blockchain,
    cases,
    custody,
    dashboard,
    evidence,
    system,
    telemetry,
    users,
    verify,
)

api_router = APIRouter()
api_router.include_router(auth.router)
api_router.include_router(users.router)
api_router.include_router(cases.router)
api_router.include_router(evidence.router)
api_router.include_router(custody.router)
api_router.include_router(verify.router)
api_router.include_router(audit.router)
api_router.include_router(blockchain.router)
api_router.include_router(dashboard.router)
api_router.include_router(system.router)
api_router.include_router(telemetry.router)
