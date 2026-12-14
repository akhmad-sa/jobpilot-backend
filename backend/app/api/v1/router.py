from fastapi import APIRouter
from app.api.v1 import health
from app.api.v1.auth import router as auth_router
from app.api.v1.integrations import router as integrations_router
#from app.api.v1.ingestion import router as ingestion_router

api_router = APIRouter()
api_router.include_router(health.router, tags=["Health"])
api_router.include_router(auth_router)
api_router.include_router(integrations_router)
#api_router.include_router(ingestion_router)