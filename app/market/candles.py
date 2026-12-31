from datetime import date

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import MarketCandle, MarketOpenPosition


async def load_daily_rows[T: (MarketCandle, MarketOpenPosition)](
    session: AsyncSession,
    model: type[T],
    security_id: int,
    *,
    from_date: date | None = None,
    till_date: date | None = None,
    limit: int | None = None,
    require_close: bool = False,
) -> list[T]:
    query = select(model).where(model.security_id == security_id)
    if from_date is not None:
        query = query.where(model.trading_date >= from_date)
    if till_date is not None:
        query = query.where(model.trading_date <= till_date)
    if require_close:
        if model is not MarketCandle:
            raise ValueError("Цена закрытия применима только к свечам")
        query = query.where(MarketCandle.close.is_not(None))
    if limit is None:
        return list(await session.scalars(query.order_by(model.trading_date)))
    if limit < 1:
        raise ValueError("Лимит должен быть положительным")
    query = query.order_by(model.trading_date.desc()).limit(limit)
    return list(reversed((await session.scalars(query)).all()))
