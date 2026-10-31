from fastapi import HTTPException


def not_implemented(use_case: str) -> HTTPException:
    return HTTPException(status_code=501, detail=f"Not implemented yet: {use_case}")
