from datetime import date

import pytest
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import create_async_engine

from app.db.models import Alert, GraphCandidate, MarketCandle, PortfolioPosition, WatchlistItem


@pytest.mark.parametrize(("model", "values"), [
    (MarketCandle, dict(security_id=1, trading_date=date(2026, 1, 1))),
    (WatchlistItem, dict(user_id=1, security_id=1)),
    (PortfolioPosition, dict(user_id=1, security_id=1, quantity=2, avg_price=100)),
    (Alert, dict(user_id=1, article_id=1, security_id=1)),
    (GraphCandidate, dict(from_entity_id=1, to_entity_id=2, direction="positive", kind="direct")),
])
async def test_unique_keys(model, values):
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    try:
        async with engine.begin() as conn:
            table = model.__table__
            await conn.run_sync(table.create)
            if model is GraphCandidate:
                await conn.execute(table.insert().values(**values, status="rejected"))
                await conn.execute(table.insert().values(**values, status="pending"))
            else:
                await conn.execute(table.insert().values(**values))
            with pytest.raises(IntegrityError, match="UNIQUE constraint failed"):
                await conn.execute(table.insert().values(**values))
    finally:
        await engine.dispose()
