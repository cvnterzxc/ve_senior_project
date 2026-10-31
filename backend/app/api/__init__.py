from fastapi import APIRouter

from app.api import admin, assets, auth, health, market, wallet

api_router = APIRouter(prefix="/api")
for module in (health, auth, wallet, assets, market, admin):
    api_router.include_router(module.router)
