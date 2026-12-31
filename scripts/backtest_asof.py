import argparse
import asyncio
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from statistics import fmean

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.connection import SessionLocal, init_db
from app.db.models import MarketCandle, Security
from app.market.candles import load_daily_rows
from app.strategy.engine import generate_strategy

DEFAULT_HORIZON = 5
DEFAULT_PERIOD_DAYS = 180
AS_OF_TIME = time(18, 0)


@dataclass
class VerdictResult:
    ticker: str
    as_of: date
    verdict: str
    forward_return: float | None
    correct: bool | None


async def _load_bars(session: AsyncSession, security_id: int, start: date) -> list[tuple[date, float]]:
    rows = await load_daily_rows(session, MarketCandle, security_id, from_date=start, require_close=True)
    return [(r.trading_date, r.close) for r in rows]


def evaluate(
    verdict: str, entry: float | None, exit_price: float | None
) -> tuple[float | None, bool | None]:
    if entry is None or entry == 0 or exit_price is None:
        return None, None
    ret = exit_price / entry - 1.0
    if verdict == "BUY":
        return ret, ret > 0
    if verdict == "SELL":
        return ret, ret < 0
    return ret, None


async def backtest_ticker(
    session: AsyncSession,
    ticker: str,
    start: date,
    end: date,
    horizon: int = DEFAULT_HORIZON,
    step_days: int = 1,
) -> list[VerdictResult]:
    if horizon < 1 or step_days < 1:
        raise ValueError("Горизонт и шаг должны быть положительными")
    security = await session.scalar(select(Security).where(Security.ticker == ticker))
    if security is None:
        return []
    bars = await _load_bars(session, security.id, start)
    results: list[VerdictResult] = []
    for i, (bar_date, close) in enumerate(bars):
        if bar_date > end:
            break
        if i % step_days != 0:
            continue
        exit_index = i + horizon
        if exit_index >= len(bars):
            continue
        as_of = datetime.combine(bar_date, AS_OF_TIME, tzinfo=timezone.utc)
        result = await generate_strategy(
            session, ticker, as_of=as_of, persist=False, use_live_market=False
        )
        verdict = result["strategy"]["verdict"]
        if verdict == "INSUFFICIENT_DATA":
            continue
        ret, correct = evaluate(verdict, close, bars[exit_index][1])
        results.append(
            VerdictResult(
                ticker=ticker,
                as_of=bar_date,
                verdict=verdict,
                forward_return=ret,
                correct=correct,
            )
        )
    return results


def build_report(results: list[VerdictResult], horizon: int) -> list[str]:
    evaluable = [
        r
        for r in results
        if r.verdict in ("BUY", "SELL") and r.correct is not None and r.forward_return is not None
    ]
    lines = []
    for r in sorted(results, key=lambda r: (r.ticker, r.as_of)):
        mark = "OK" if r.correct is True else ("MISS" if r.correct is False else "-")
        ret_str = f"{r.forward_return:+.2%}" if r.forward_return is not None else "-"
        lines.append(f"{r.ticker:6s} {r.as_of} {r.verdict:4s} ret={ret_str} {mark}")

    lines.append("")
    total = len(evaluable)
    if results:
        lines.append(
            f"Оценено направленных прогнозов среди вердиктов: {total}/{len(results)} ({total / len(results):.1%})"
        )
        holds = [r for r in results if r.verdict == "HOLD"]
        changes = [r.forward_return for r in holds if r.forward_return is not None]
        lines.append(f"HOLD: {len(holds)}/{len(results)} ({len(holds) / len(results):.1%})")
        if changes:
            lines.append(
                f"После HOLD за {horizon} торговых дней (n={len(changes)}) · "
                f"среднее изменение цены {fmean(changes):+.2%} · "
                f"средний модуль изменения {fmean(map(abs, changes)):.2%}"
            )
    if total == 0:
        lines.append("Нет оцениваемых вердиктов за период.")
        return lines

    hits = sum(1 for r in evaluable if r.correct)
    avg = fmean(r.forward_return for r in evaluable)
    lines.append(f"Оценено: {total} · Успех: {hits} ({hits / total:.0%})")
    lines.append(f"Среднее изменение цены за {horizon} торговых дней для BUY и SELL: {avg:+.2%}")

    for title, group_key in (
        ("По вердиктам", lambda r: r.verdict),
        ("По бумагам", lambda r: r.ticker),
        ("По периодам (месяц)", lambda r: r.as_of.strftime("%Y-%m")),
    ):
        lines.extend(["", title + ":"])
        groups: dict[str, list[VerdictResult]] = {}
        for r in evaluable:
            groups.setdefault(group_key(r), []).append(r)
        for key, items in sorted(groups.items()):
            successes = sum(1 for r in items if r.correct)
            change = fmean(r.forward_return for r in items)
            lines.append(
                f"  {key}: {successes}/{len(items)} = {successes / len(items):.0%} · "
                f"среднее изменение цены {change:+.2%}"
            )
    return lines


async def main() -> None:
    parser = argparse.ArgumentParser(
        description="Backtest: reconstruct verdicts 'as of time T' and measure forward quality"
    )
    parser.add_argument("--tickers", action="append", default=[])
    parser.add_argument("--start", default="", help="start date YYYY-MM-DD")
    parser.add_argument("--end", default="", help="end date YYYY-MM-DD")
    parser.add_argument("--horizon", type=int, default=DEFAULT_HORIZON)
    parser.add_argument(
        "--step",
        type=int,
        default=1,
        help="sample every Nth trading day (1 = every day)",
    )
    args = parser.parse_args()

    if args.horizon < 1 or args.step < 1:
        parser.error("Горизонт и шаг должны быть положительными")
    await init_db()
    async with SessionLocal() as session:
        if args.tickers:
            tickers = [t.upper() for t in args.tickers]
        else:
            tickers = [
                s.ticker
                for s in (await session.scalars(select(Security).order_by(Security.ticker))).all()
            ]
        end = date.fromisoformat(args.end) if args.end else date.today()
        start = (
            date.fromisoformat(args.start)
            if args.start
            else end - timedelta(days=DEFAULT_PERIOD_DAYS)
        )

        print(
            f"Бэктест «на момент T»: {', '.join(tickers)} · {start} .. {end} · горизонт {args.horizon} торговых дней",
            flush=True,
        )
        all_results: list[VerdictResult] = []
        for i, ticker in enumerate(tickers, 1):
            print(f"  [{i}/{len(tickers)}] {ticker}: реконструкция вердиктов...", flush=True)
            results = await backtest_ticker(
                session, ticker, start, end, horizon=args.horizon, step_days=args.step
            )
            print(
                f"    {ticker}: оценено {len([r for r in results if r.correct is not None])}",
                flush=True,
            )
            all_results.extend(results)

        lines = build_report(all_results, args.horizon)
        print("\n".join(lines))
        if not all_results:
            print(
                "Подсказка: нужны новости и свечи за период; каждый вердикт оценивается "
                f"через {args.horizon} торговых дней после даты T."
            )


if __name__ == "__main__":
    asyncio.run(main())
