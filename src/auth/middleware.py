from fastapi import Security, HTTPException, status
from fastapi.security.api_key import APIKeyHeader

from src.utils.config import ADMIN_API_KEY, ALL_VALID_KEYS

api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)


async def require_any_user(api_key: str = Security(api_key_header)) -> str:
    """일반 사용자 또는 어드민 키 허용 — /chat 엔드포인트용"""
    if api_key and api_key in ALL_VALID_KEYS:
        return api_key
    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="유효하지 않은 API 키입니다.",
    )


async def require_admin(api_key: str = Security(api_key_header)) -> str:
    """어드민 키만 허용 — /upload 엔드포인트용"""
    if api_key and api_key == ADMIN_API_KEY:
        return api_key
    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="관리자 API 키가 필요합니다.",
    )
