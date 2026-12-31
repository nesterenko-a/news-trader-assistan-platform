"""Тесты REST-веток индикаторов bollinger/atr/adx (docs/19 §8.3/8.8/8.10)."""

from datetime import date, timedelta

import pytest
import pytest_asyncio
from fastapi import HTTPException
from sqlalchemy import event, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.api.routes.indicators import calculate_indicator
from app.db.connection import Base
from app.db.models import MarketCandle, MarketOpenPosition, Security
from app.market.candles import load_daily_rows
from app.market.indicators.basis_service import basis_for_ticker


@pytest_asyncio.fixture
async def session():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    async with factory() as store:
        yield store
    await engine.dispose()


async def test_api_bollinger_route(session):
    await _seed(session)
    await session.commit()
    res = await calculate_indicator(
        "bollinger",
        ticker="TEST",
        period=20,
        k=2,
        from_=date(2026, 1, 1),
        to=date(2026, 4, 1),
        limit=None,
        session=session,
    )
    assert res["indicator"] == "bollinger"
    assert res["params"]["period"] == 20
    assert res["meta"]["latest_upper"] is not None
    assert res["meta"]["latest_lower"] is not None
    # values сериализуются в ISO-строки (дата без времени)
    dates = {v["date"] for v in res["values"]}
    assert all("T" not in d for d in dates)
    # первое значение — на период-той свече (индекс period), даты согласованы
    first_date = sorted(dates)[0]
    assert first_date == "2026-01-20"


async def test_api_atr_route(session):
    await _seed(session)
    await session.commit()
    res = await calculate_indicator(
        "atr",
        ticker="TEST",
        period=14,
        from_=date(2026, 1, 1),
        to=date(2026, 4, 1),
        limit=None,
        session=session,
    )
    assert res["indicator"] == "atr"
    assert res["meta"]["latest_atr"] is not None
    assert res["meta"]["atr_pct"] is not None
    first_dates = sorted({v["date"] for v in res["values"]})
    assert first_dates[0] == "2026-01-15"


async def test_api_adx_route(session):
    await _seed(session)
    await session.commit()
    res = await calculate_indicator(
        "adx",
        ticker="TEST",
        period=14,
        from_=date(2026, 1, 1),
        to=date(2026, 4, 1),
        limit=None,
        session=session,
    )
    assert res["indicator"] == "adx"
    assert res["meta"]["latest_adx"] is not None
    # в восходящем тренде +DI выше −DI
    assert res["meta"]["latest_plus_di"] > res["meta"]["latest_minus_di"]
    first_dates = sorted({v["date"] for v in res["values"]})
    assert first_dates[0] == "2026-01-15"


async def test_api_unknown_ticker(session):
    await session.commit()
    from fastapi import HTTPException

    try:
        await calculate_indicator(
            "bollinger",
            ticker="NOPE",
            period=20,
            from_=date(2026, 1, 1),
            to=date(2026, 4, 1),
            limit=None,
            session=session,
        )
        assert False, "должен подняться HTTPException"
    except HTTPException as e:
        assert e.status_code == 400


async def _seed(session) -> None:
    security = Security(
        ticker="TEST",
        name="Тестовая бумага",
        security_type="stock",
        sector="металлургия",
    )
    session.add(security)
    await session.flush()
    start = date(2026, 1, 1)
    for i in range(60):
        base = 100.0 + 0.3 * i
        session.add(
            MarketCandle(
                security_id=security.id,
                trading_date=start + timedelta(days=i),
                open=base,
                high=base + 1.0,
                low=base - 1.0,
                close=base,
                volume=1000,
            )
        )


async def test_candle_range_and_sql_limit(session):
    await _seed(session)
    security = await session.scalar(select(Security))
    start = date(2026, 1, 1)
    session.add_all(
        MarketCandle(security_id=security.id, trading_date=start + timedelta(days=i),
                     close=None if i == 398 else i)
        for i in range(60, 401)
    )
    await session.flush()
    statements = []

    @event.listens_for(session.bind.sync_engine, "before_cursor_execute")
    def record(conn, cursor, statement, parameters, context, executemany):
        statements.append(statement.upper())

    end = start + timedelta(days=399)
    rows = await load_daily_rows(
        session, MarketCandle, security.id, from_date=start, till_date=end,
        require_close=True, limit=300,
    )
    assert len(statements) == 1
    assert "LIMIT" in statements[0] and "DESC" in statements[0]
    assert [row.close for row in rows] == [*range(99, 398), 399]
    rows = await load_daily_rows(
        session, MarketCandle, security.id, from_date=end - timedelta(days=1), till_date=end,
    )
    assert [row.close for row in rows] == [None, 399]
    assert "LIMIT" not in statements[-1]
    assert not await load_daily_rows(session, MarketCandle, security.id, from_date=end, till_date=start)


async def test_oi_limits_independent_histories(session):
    await _seed(session)
    security = await session.scalar(select(Security))
    for day in (1, 3, 5):
        session.add(MarketOpenPosition(
            security_id=security.id, trading_date=date(2026, 1, day), open_position=day * 100,
        ))
    await session.flush()
    result = await calculate_indicator(
        "oi", ticker="TEST", from_=None, to=None, limit=2, client_groups=0,
        oi_change_threshold_pct=None, price_change_threshold_pct=None, session=session,
    )
    assert [v["value"] for v in result["values"] if v["kind"] == "oi"] == [300, 500]
    assert not result["signals"]


async def test_basis_window_and_historical_cutoff(session):
    spot = Security(ticker="TEST", name="T", security_type="stock")
    future = Security(ticker="TESTF", name="TF", security_type="futures", assetcode="TEST")
    session.add_all([spot, future])
    await session.flush()
    cutoff = date(2020, 1, 1)
    for day in (cutoff - timedelta(days=121), cutoff, cutoff + timedelta(days=1)):
        for security, price in ((spot, 100), (future, 102)):
            session.add(MarketCandle(security_id=security.id, trading_date=day, close=price))
    await session.commit()

    basis = await basis_for_ticker(session, "TESTF", as_of=cutoff)
    assert [(v.date, v.value) for v in basis.values] == [(cutoff, 2.0)]
    await calculate_indicator("basis", ticker="TESTF", window=5, session=session)
    with pytest.raises(HTTPException) as error:
        await calculate_indicator("support_resistance", ticker="TEST", window=5, session=session)
    assert error.value.status_code == 422
