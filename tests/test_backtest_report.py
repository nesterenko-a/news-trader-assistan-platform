from datetime import date

import pytest

from scripts.backtest_asof import VerdictResult, backtest_ticker, build_report, evaluate


def test_report_separates_price_change_and_direction():
    day = date(2026, 4, 1)
    report = build_report(
        [
            VerdictResult("A", day, "BUY", 0.02, True),
            VerdictResult("B", day, "SELL", -0.04, True),
            VerdictResult("A", day, "SELL", 0.0, False),
            VerdictResult("A", day, "HOLD", 0.06, None),
            VerdictResult("B", day, "HOLD", -0.02, None),
            VerdictResult("C", day, "BUY", None, None),
        ],
        5,
    )
    text = "\n".join(report)
    assert "3/6 (50.0%)" in text
    assert "HOLD: 2/6 (33.3%)" in text
    assert "среднее изменение цены +2.00% · средний модуль изменения 4.00%" in text
    assert "Оценено: 3 · Успех: 2 (67%)" in text
    assert "По бумагам:\n  A: 1/2 = 50%" in text
    assert "B: 1/1 = 100% · среднее изменение цены -4.00%" in text
    assert "2026-04: 2/3 = 67%" in text
    assert "SELL: 1/2 = 50%" in text


def test_report_without_directional_forecasts():
    assert "Нет оцениваемых" in build_report([], 1)[-1]
    report = build_report([VerdictResult("A", date(2026, 4, 1), "HOLD", 0, None)], 1)
    assert "HOLD: 1/1 (100.0%)" in report
    assert "Нет оцениваемых" in report[-1]
    assert evaluate("BUY", 0, 10) == (None, None)
    assert evaluate("SELL", 10, 10) == (0, False)


@pytest.mark.parametrize(("horizon", "step"), [(0, 1), (-1, 1), (1, 0), (1, -1)])
async def test_invalid_backtest_interval(horizon, step):
    with pytest.raises(ValueError, match="положительными"):
        await backtest_ticker(None, "A", date.min, date.max, horizon, step)
