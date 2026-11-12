from fastapi import APIRouter

from app.api import admin, assets, auth, health, market, social, wallet

api_router = APIRouter(prefix="/api")
for module in (health, auth, wallet, assets, market, social, admin):
    api_router.include_router(module.router)
