from datetime import date

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import (
    MarketCandle,
    MarketOpenPosition,
    MarketOpenPositionClientGroup,
    Security,
)
from app.market.candles import load_daily_rows
from app.market.indicators.base import IndicatorResult
from app.market.indicators.oi import calculate_oi


class MissingOpenInterest(ValueError):
    pass


async def calculate_oi_history(
    session: AsyncSession,
    security: Security,
    from_date: date | None,
    till_date: date | None,
    limit: int | None,
    params: dict,
) -> tuple[IndicatorResult, list[MarketCandle]]:
    candles = await load_daily_rows(
        session, MarketCandle, security.id, from_date=from_date, till_date=till_date, limit=limit
    )
    oi_rows = await load_daily_rows(
        session,
        MarketOpenPosition,
        security.id,
        from_date=from_date,
        till_date=till_date,
        limit=limit,
    )

    close_by_date = {c.trading_date: c.close for c in candles}
    oi_by_date = {r.trading_date: r.open_position for r in oi_rows}

    if not oi_by_date:
        raise MissingOpenInterest(
            "Нет данных по открытым позициям: запустите scripts/update_oi.py --ticker <SECID>"
        )

    dates = sorted(set(close_by_date) | set(oi_by_date))
    series = [(d, close_by_date.get(d), oi_by_date.get(d)) for d in dates]

    effective_params = {k: v for k, v in params.items() if v is not None}
    return calculate_oi(series, params=effective_params), candles


async def latest_oi(session: AsyncSession, security_id: int) -> dict | None:
    """Последнее значение OI фьючерса (open_position) + изменение к предыдущему дню
    + группы клиентов (физ/юр), из market_open_positions (обновляется демоном)."""
    rows = await load_daily_rows(session, MarketOpenPosition, security_id, limit=2)
    if not rows:
        return None
    latest = rows[-1]
    prev = rows[0] if len(rows) > 1 else None
    change_pct = None
    if prev is not None and prev.open_position:
        change_pct = round(
            (latest.open_position - prev.open_position) * 100.0 / prev.open_position, 2
        )
    groups = {"physical": None, "juridical": None}
    grows = (
        await session.scalars(
            select(MarketOpenPositionClientGroup).where(
                MarketOpenPositionClientGroup.security_id == security_id,
                MarketOpenPositionClientGroup.trading_date == latest.trading_date,
            )
        )
    ).all()
    for g in grows:
        groups[g.client_group] = {
            "long": g.long_pos,
            "short": g.short_pos,
            "net": g.long_pos - g.short_pos,
        }
    return {
        "ticker": None,  # заполняется в emit
        "date": latest.trading_date.isoformat() if latest.trading_date else None,
        "open_position": latest.open_position,
        "change_pct": change_pct,
        "groups": groups,
    }
