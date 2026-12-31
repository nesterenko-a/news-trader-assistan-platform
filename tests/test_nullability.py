import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.exc import IntegrityError

from app.db.models import Base
from tools.check_nullability import compare_nullability


def test_sqlite_required_and_optional_columns():
    engine = create_engine("sqlite://")
    with engine.begin() as connection:
        Base.metadata.create_all(connection)
        assert compare_nullability(connection) == []
        with pytest.raises(IntegrityError, match="market_candles.security_id"):
            connection.execute(
                text(
                    "INSERT INTO market_candles (security_id, trading_date, volume) "
                    "VALUES (NULL, '2026-01-10', 0)"
                )
            )
        connection.execute(
            text(
                "INSERT INTO market_candles (security_id, trading_date, volume, close) "
                "VALUES (1, '2026-01-10', 0, NULL)"
            )
        )


def test_detect_nullable_drift_in_both_directions():
    engine = create_engine("sqlite://")
    with engine.begin() as connection:
        Base.metadata.create_all(connection)
        connection.execute(text("DROP TABLE market_candles"))
        connection.execute(
            text(
                "CREATE TABLE market_candles (id INTEGER NOT NULL, security_id INTEGER, "
                "trading_date DATE NOT NULL, open FLOAT, high FLOAT, low FLOAT, "
                "close FLOAT NOT NULL, volume BIGINT NOT NULL)"
            )
        )
        assert compare_nullability(connection) == [
            "market_candles.close — ORM NULL, БД NOT NULL",
            "market_candles.security_id — ORM NOT NULL, БД NULL",
        ]
