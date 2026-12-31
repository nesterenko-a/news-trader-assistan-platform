from pathlib import Path

from fastapi import HTTPException, Request
from fastapi.templating import Jinja2Templates
from sqlalchemy.ext.asyncio import AsyncSession

from app.alerts.service import unread_count
from app.auth import get_current_user
from app.db.models import User

templates = Jinja2Templates(directory=Path(__file__).parent / "templates")


async def _optional_user(request: Request, session: AsyncSession) -> User | None:
    try:
        return await get_current_user(request, session)
    except HTTPException:
        return None


async def _base_context(session: AsyncSession, user: User | None) -> dict:
    unread_alerts = await unread_count(session, user.id) if user is not None else 0
    return {
        "user": user,
        "is_admin": bool(user is not None and user.role == "admin"),
        "unread_alerts": unread_alerts,
    }
