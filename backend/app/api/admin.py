from fastapi import APIRouter, Depends

from app.api.dependencies import require_admin
from app.api.errors import not_implemented

router = APIRouter(prefix="/admin", tags=["admin"], dependencies=[Depends(require_admin)])


@router.get("/stats")
def economy_stats():
    raise not_implemented("UC-13 monitor economy")


@router.post("/issue")
def issue_tokens():
    raise not_implemented("UC-05 issue tokens")
