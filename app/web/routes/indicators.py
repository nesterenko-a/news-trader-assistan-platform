from datetime import date, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.connection import get_session
from app.db.models import MarketCandle, Security, UserFavorite
from app.market.candles import load_daily_rows
from app.market.indicators.adx import calculate_adx
from app.market.indicators.atr import calculate_atr
from app.market.indicators.basis_service import basis_for_ticker
from app.market.indicators.bollinger import calculate_bollinger
from app.market.indicators.ema import calculate_ema
from app.market.indicators.macd import calculate_macd
from app.market.indicators.oi_service import (
    MissingOpenInterest,
    calculate_oi_history,
    latest_oi,
)
from app.market.indicators.registry import INDICATOR_CATEGORIES, REGISTRY
from app.market.indicators.rsi_indicator import calculate_rsi
from app.market.indicators.support_resistance import calculate_support_resistance
from app.market.indicators.volume_profile import calculate_volume_profile
from app.market.oi_chart import build_net_chart, prepare_group_chart
from app.market.oi_data import client_groups_series
from app.web.charts import (
    _build_change_bars,
    _build_dual_chart,
    _build_indicator_charts,
    _build_net_bars,
    _build_volume_bars,
    _build_volume_profile_view,
)
from app.web.context import _base_context, _optional_user, templates

router = APIRouter()

SIGNAL_LABELS = {
    "strong_bull": "Strong Bull",
    "strong_bear": "Strong Bear",
    "long_liquidation": "Long Liquidation",
    "short_covering": "Short Covering",
    "bearish_setup": "Bearish Setup",
    "bullish_setup": "Bullish Setup",
    "cross_up": "Golden Cross",
    "cross_down": "Death Cross",
    "hist_positive": "Гистограмма положительная",
    "hist_negative": "Гистограмма отрицательная",
    "touch_upper": "Касание верхней полосы",
    "touch_lower": "Касание нижней полосы",
    "revert_in": "Возврат внутрь полос",
    "squeeze": "Сжатие полос (squeeze)",
    "bullish": "Бычий настрой",
    "bearish": "Медвежий настрой",
    "trend": "Тренд",
    "range": "Флэт (диапазон)",
}


@router.get("/indicators")
async def indicators_page(
    request: Request,
    name: str = "oi",
    ticker: str = "",
    from_: str | None = Query(None, alias="from"),
    to: str | None = Query(None, alias="to"),
    oi_change_threshold_pct: float | None = Query(None, gt=0),
    cg_group: str = "physical",
    cg_period: str = "1y",
    vp_period: int | None = Query(None, ge=5, le=3650),
    fast: int | None = Query(None, ge=2, le=500),
    slow: int | None = Query(None, ge=3, le=500),
    signal: int | None = Query(None, ge=2, le=100),
    sr_window: Annotated[
        int | None, Query(ge=1, le=500, description="Минимум 1 для basis, 10 для остальных индикаторов")
    ] = None,
    bb_period: int | None = Query(None, ge=5, le=500),
    bb_k: float | None = Query(None, gt=0, le=5),
    atr_period: int | None = Query(None, ge=2, le=500),
    adx_period: int | None = Query(None, ge=2, le=100),
    rsi_period: int | None = Query(None, ge=2, le=100),
    session: AsyncSession = Depends(get_session),
):
    """Страница индикаторов: каталог из реестра (OI, Volume Profile, ...)."""
    if name != "basis" and sr_window is not None and sr_window < 10:
        raise HTTPException(status_code=422, detail="Минимальное окно для этого индикатора — 10")
    raw_from = from_.isoformat() if isinstance(from_, date) else (from_ or "").strip()
    raw_to = to.isoformat() if isinstance(to, date) else (to or "").strip()
    period_error = ""
    try:
        from_date = date.fromisoformat(raw_from) if raw_from else None
        to_date = date.fromisoformat(raw_to) if raw_to else None
    except ValueError:
        from_date = to_date = None
        period_error = "Укажите даты в формате ГГГГ-ММ-ДД."
    if from_date is not None and to_date is not None and from_date > to_date:
        period_error = "Дата начала периода не может быть позже даты окончания."
    indicator_name = name if name in REGISTRY else "oi"
    if indicator_name == "oi" and not period_error:
        to_date = to_date or date.today()
        from_date = from_date or (to_date - timedelta(days=30))
    from_, to = from_date, to_date
    user = await _optional_user(request, session)
    context = await _base_context(session, user)
    category_titles = dict(INDICATOR_CATEGORIES)
    grouped_indicators = {key: [] for key, _ in INDICATOR_CATEGORIES}
    other_indicators: list[tuple[str, dict]] = []
    for key, meta in REGISTRY.items():
        category = meta.get("category")
        if category in grouped_indicators:
            grouped_indicators[category].append((key, meta))
        else:
            other_indicators.append((key, meta))
    indicator_groups = [
        (category_titles[key], items) for key, items in grouped_indicators.items() if items
    ]
    if other_indicators:
        indicator_groups.append(("Прочие", other_indicators))
    context["indicator_title"] = REGISTRY[indicator_name]["title"]
    is_favorite = False
    if user is not None and ticker:
        favorite_security = await session.scalar(
            select(Security).where(Security.ticker == ticker.upper())
        )
        is_favorite = bool(
            favorite_security is not None
            and await session.scalar(
                select(UserFavorite.id).where(
                    UserFavorite.user_id == user.id,
                    UserFavorite.security_id == favorite_security.id,
                )
            )
        )
    context.update(
        is_favorite=is_favorite,
        indicator_name=indicator_name,
        indicator_groups=indicator_groups,
        ticker=ticker,
    )

    if indicator_name == "volume_profile":
        await _volume_context(session, context, ticker, vp_period)
    elif indicator_name in ("ema", "macd"):
        await _trend_context(
            session, context, indicator_name, ticker, from_, to, fast, slow, signal
        )
    elif indicator_name == "support_resistance":
        await _levels_context(session, context, ticker, sr_window)
    elif indicator_name == "basis":
        await _basis_context(session, context, ticker, from_, to, sr_window)
    elif indicator_name in ("bollinger", "atr", "adx", "rsi"):
        await _technical_context(
            session,
            context,
            indicator_name,
            ticker,
            from_,
            to,
            bb_period,
            bb_k,
            atr_period,
            adx_period,
            rsi_period,
        )
    else:
        await _oi_context(
            session,
            context,
            indicator_name,
            ticker,
            from_,
            to,
            period_error,
            oi_change_threshold_pct,
            cg_group,
            cg_period,
        )
    return templates.TemplateResponse(request, "indicators.html", context)


async def _volume_context(session, context, ticker, vp_period) -> None:
    vp_period_used = vp_period if vp_period is not None else 60
    vp = None
    vp_signals: list[dict] = []
    vp_error = ""
    vp_security_name = ""
    if ticker:
        security = await session.scalar(select(Security).where(Security.ticker == ticker.upper()))
        if security is None:
            vp_error = "Бумага не найдена."
        else:
            vp_security_name = security.name
            vp_candles = await load_daily_rows(
                session,
                MarketCandle,
                security.id,
                from_date=date.today() - timedelta(days=max(vp_period_used * 2, 90)),
            )
            vp_result = calculate_volume_profile(vp_candles, params={"period": vp_period_used})
            vp = _build_volume_profile_view(vp_result.meta)
            vp_signals = [
                {"kind": s.kind, "severity": s.severity, "note": s.note} for s in vp_result.signals
            ]
    context.update(
        {
            "vp": vp,
            "vp_period": vp_period_used,
            "vp_options": [30, 60, 90, 180, 365],
            "vp_signals": vp_signals,
            "vp_error": vp_error,
            "vp_security_name": vp_security_name,
            "from": "",
            "to": "",
            "oi_threshold": 1.0,
            "error": "",
            "chart_oi": None,
            "chart_change": None,
            "chart_volume": None,
            "signals": [],
            "params_used": None,
            "security_name": "",
        }
    )


async def _trend_context(
    session, context, indicator_name, ticker, from_, to, fast, slow, signal
) -> None:
    ema_error = ""
    ema_security_name = ""
    ema_charts: list[dict] = []
    ema_signals: list[dict] = []
    ema_meta: dict = {}
    ema_params = {"fast": fast, "slow": slow, "signal": signal}
    if ticker:
        security = await session.scalar(select(Security).where(Security.ticker == ticker.upper()))
        if security is None:
            ema_error = "Бумага не найдена."
        else:
            ema_security_name = security.name
            eff_fast = fast if fast is not None else 12
            eff_slow = slow if slow is not None else 26
            if eff_fast >= eff_slow:
                ema_error = "fast должен быть меньше slow"
            else:
                candles = await load_daily_rows(
                    session,
                    MarketCandle,
                    security.id,
                    from_date=from_,
                    till_date=to,
                    require_close=True,
                    limit=300,
                )
                result = (
                    calculate_ema(candles, params=ema_params)
                    if indicator_name == "ema"
                    else calculate_macd(candles, params=ema_params)
                )
                ema_meta = result.meta
                series: dict[str, list[tuple]] = {}
                for value in result.values:
                    series.setdefault(value.kind, []).append((value.date, value.value))
                ema_charts = _build_indicator_charts(series)
                ema_signals = [
                    {
                        "date": s.date.strftime("%d.%m.%Y"),
                        "kind": s.kind,
                        "label": SIGNAL_LABELS.get(s.kind, s.kind),
                        "severity": s.severity,
                        "note": s.note,
                    }
                    for s in sorted(result.signals, key=lambda s: s.date, reverse=True)
                ]
    context.update(
        {
            "ema_error": ema_error,
            "ema_security_name": ema_security_name,
            "ema_charts": ema_charts,
            "ema_signals": ema_signals,
            "ema_meta": ema_meta,
            "ema_params": ema_params,
            "from": from_.isoformat() if from_ else "",
            "to": to.isoformat() if to else "",
            "oi_threshold": 1.0,
            "error": "",
            "chart_oi": None,
            "chart_change": None,
            "chart_volume": None,
            "signals": [],
            "params_used": None,
            "security_name": "",
        }
    )


async def _levels_context(session, context, ticker, sr_window) -> None:
    sr_window_used = sr_window if sr_window is not None else 20
    sr = None
    sr_signals: list[dict] = []
    sr_error = ""
    sr_security_name = ""
    if ticker:
        security = await session.scalar(select(Security).where(Security.ticker == ticker.upper()))
        if security is None:
            sr_error = "Бумага не найдена."
        else:
            sr_security_name = security.name
            candles = await load_daily_rows(
                session,
                MarketCandle,
                security.id,
                require_close=True,
                limit=max(sr_window_used * 3, 90),
            )
            sr_result = calculate_support_resistance(candles, params={"window": sr_window_used})
            sr = sr_result.meta if sr_result.meta.get("levels") else None
            sr_signals = [
                {"kind": s.kind, "severity": s.severity, "note": s.note} for s in sr_result.signals
            ]
    context.update(
        {
            "sr": sr,
            "sr_window": sr_window_used,
            "sr_options": [10, 20, 30, 50, 100],
            "sr_signals": sr_signals,
            "sr_error": sr_error,
            "sr_security_name": sr_security_name,
            "from": "",
            "to": "",
            "oi_threshold": 1.0,
            "error": "",
            "chart_oi": None,
            "chart_change": None,
            "chart_volume": None,
            "signals": [],
            "params_used": None,
            "security_name": "",
        }
    )


async def _basis_context(session, context, ticker, from_, to, sr_window) -> None:
    basis_window = sr_window if sr_window is not None else 5
    basis_err = ""
    basis_security_name = ""
    basis_charts: list[dict] = []
    basis_signals: list[dict] = []
    basis_meta: dict = {}
    if ticker:
        basis_result = await basis_for_ticker(session, ticker, params={"window": basis_window})
        basis_sec = await session.scalar(select(Security).where(Security.ticker == ticker.upper()))
        basis_security_name = basis_sec.name if basis_sec else ""
        basis_meta = basis_result.meta
        series: dict[str, list[tuple]] = {}
        for value in basis_result.values:
            series.setdefault(value.kind, []).append((value.date, value.value))
        basis_charts = _build_indicator_charts(series)
        basis_signals = [
            {
                "date": s.date.strftime("%d.%m.%Y"),
                "kind": s.kind,
                "label": SIGNAL_LABELS.get(s.kind, s.kind),
                "severity": s.severity,
                "note": s.note,
            }
            for s in sorted(basis_result.signals, key=lambda s: s.date, reverse=True)
        ]
        if basis_meta.get("note"):
            basis_err = basis_meta["note"]
        elif not basis_result.values:
            basis_err = "Нет данных для расчёта базиса (нужны свечи фьючерса и спота)."
    context.update(
        {
            "basis_error": basis_err,
            "basis_security_name": basis_security_name,
            "basis_charts": basis_charts,
            "basis_signals": basis_signals,
            "basis_meta": basis_meta,
            "basis_window": basis_window,
            "from": from_.isoformat() if from_ else "",
            "to": to.isoformat() if to else "",
            "oi_threshold": 1.0,
            "error": "",
            "chart_oi": None,
            "chart_change": None,
            "chart_volume": None,
            "signals": [],
            "params_used": None,
            "security_name": "",
        }
    )


async def _technical_context(
    session,
    context,
    indicator_name,
    ticker,
    from_,
    to,
    bb_period,
    bb_k,
    atr_period,
    adx_period,
    rsi_period,
) -> None:
    bb_period_used = bb_period if bb_period is not None else 20
    bb_k_used = bb_k if bb_k is not None else 2.0
    atr_period_used = atr_period if atr_period is not None else 14
    adx_period_used = adx_period if adx_period is not None else 14
    rsi_period_used = rsi_period if rsi_period is not None else 14
    tech_error = ""
    tech_security_name = ""
    tech_charts: list[dict] = []
    tech_signals: list[dict] = []
    tech_meta: dict = {}
    if ticker:
        security = await session.scalar(select(Security).where(Security.ticker == ticker.upper()))
        if security is None:
            tech_error = "Бумага не найдена."
        else:
            tech_security_name = security.name
            candles = await load_daily_rows(
                session,
                MarketCandle,
                security.id,
                from_date=from_,
                till_date=to,
                require_close=True,
                limit=300,
            )
            if indicator_name == "bollinger":
                result = calculate_bollinger(
                    candles,
                    params={"period": bb_period_used, "k": bb_k_used},
                )
            elif indicator_name == "atr":
                result = calculate_atr(candles, params={"period": atr_period_used})
            elif indicator_name == "rsi":
                result = calculate_rsi(candles, params={"period": rsi_period_used})
            else:
                result = calculate_adx(candles, params={"period": adx_period_used})
            tech_meta = result.meta
            series: dict[str, list[tuple]] = {}
            for value in result.values:
                series.setdefault(value.kind, []).append((value.date, value.value))
            tech_charts = _build_indicator_charts(series)
            tech_signals = [
                {
                    "date": s.date.strftime("%d.%m.%Y"),
                    "kind": s.kind,
                    "label": SIGNAL_LABELS.get(s.kind, s.kind),
                    "severity": s.severity,
                    "note": s.note,
                }
                for s in sorted(result.signals, key=lambda s: s.date, reverse=True)
            ]
    context.update(
        {
            "tech_error": tech_error,
            "tech_security_name": tech_security_name,
            "tech_charts": tech_charts,
            "tech_signals": tech_signals,
            "tech_meta": tech_meta,
            "bb_period": bb_period_used,
            "bb_k": bb_k_used,
            "atr_period": atr_period_used,
            "adx_period": adx_period_used,
            "rsi_period": rsi_period_used,
            "from": from_.isoformat() if from_ else "",
            "to": to.isoformat() if to else "",
            "oi_threshold": 1.0,
            "error": "",
            "chart_oi": None,
            "chart_change": None,
            "chart_volume": None,
            "signals": [],
            "params_used": None,
            "security_name": "",
        }
    )


async def _oi_context(
    session,
    context,
    indicator_name,
    ticker,
    from_,
    to,
    period_error,
    oi_change_threshold_pct,
    cg_group,
    cg_period,
) -> None:
    error = period_error
    chart_oi = None
    chart_change = None
    chart_volume = None
    client_groups: list[dict] = []
    chart_groups_net = None
    chart_group_positions = None
    group_positions = None
    totals: dict = {}
    signals: list[dict] = []
    params_used = None
    security_name = ""

    if ticker and not period_error:
        security = await session.scalar(select(Security).where(Security.ticker == ticker.upper()))
        if security is None:
            error = (
                "Бумага не найдена. Для фьючерсов сначала скачайте OI: "
                "админка → «Обновить открытые позиции (OI)» или "
                "scripts.update_oi --ticker <SECID>."
            )
        else:
            security_name = security.name
            try:
                result, candles = await calculate_oi_history(
                    session,
                    security,
                    from_date=from_,
                    till_date=to,
                    limit=None,
                    params={
                        "oi_change_threshold_pct": oi_change_threshold_pct,
                        "price_change_threshold_pct": None,
                    },
                )
            except MissingOpenInterest as exc:
                error = str(exc)
                result = None
            if result is not None:
                params_used = result.params
                close_by_date = {c.trading_date: c.close for c in candles}
                volume_by_date = {c.trading_date: c.volume for c in candles}
                oi_by_date = {v.date: v.value for v in result.values if v.kind == "oi"}
                change_by_date = {
                    v.date: v.value for v in result.values if v.kind == "oi_change_pct"
                }
                volume_change_by_date = {
                    v.date: v.value for v in result.values if v.kind == "volume_change_pct"
                }
                dates = sorted(set(close_by_date) | set(oi_by_date))
                chart_oi = _build_dual_chart(
                    [(d, oi_by_date.get(d), close_by_date.get(d)) for d in dates]
                )
                chart_change = _build_change_bars([(d, change_by_date.get(d)) for d in dates])
                chart_volume = _build_volume_bars([(d, volume_by_date.get(d)) for d in dates])
                client_groups = await client_groups_series(session, security.id, from_, to)
                group_positions = prepare_group_chart(
                    await client_groups_series(session, security.id),
                    group=cg_group,
                    period=cg_period,
                    from_date=from_,
                    till_date=to,
                )
                chart_group_positions = build_net_chart(group_positions["points"])
                chart_groups_net = _build_net_bars(
                    [
                        (
                            g["date"],
                            (g.get("physical") or {}).get("net"),
                            (g.get("juridical") or {}).get("net"),
                        )
                        for g in client_groups
                    ],
                    [(g["date"], close_by_date.get(g["date"])) for g in client_groups],
                )
                totals = {}
                if client_groups and all(
                    g["physical"] is not None and g["juridical"] is not None for g in client_groups
                ):

                    def _sum(side: str, key: str) -> int:
                        return sum((g.get(side) or {}).get(key, 0) for g in client_groups)

                    totals = {
                        "physical_long": _sum("physical", "long"),
                        "physical_short": _sum("physical", "short"),
                        "physical_net": _sum("physical", "net"),
                        "juridical_long": _sum("juridical", "long"),
                        "juridical_short": _sum("juridical", "short"),
                        "juridical_net": _sum("juridical", "net"),
                        "summary": sum(g.get("summary") or 0 for g in client_groups),
                    }
                    total_summary = totals["summary"]
                    totals["physical_share_pct"] = (
                        round(totals["physical_long"] * 100.0 / total_summary, 1)
                        if total_summary
                        else None
                    )
                ordered_signals = sorted(result.signals, key=lambda s: s.date, reverse=True)
                signals = [
                    {
                        "date": s.date.strftime("%d.%m.%Y"),
                        "kind": s.kind,
                        "label": SIGNAL_LABELS.get(s.kind, s.kind),
                        "severity": s.severity,
                        "note": s.note,
                        "volume": s.volume,
                        "volume_value": volume_by_date.get(s.date),
                        "volume_change_pct": volume_change_by_date.get(s.date),
                    }
                    for s in ordered_signals
                ]

    oi_live = None
    if indicator_name == "oi" and ticker:
        oi_sec = await session.scalar(select(Security).where(Security.ticker == ticker.upper()))
        if oi_sec is not None:
            oi_live = await latest_oi(session, oi_sec.id)
    context.update(
        {
            "from": from_.isoformat() if from_ else "",
            "to": to.isoformat() if to else "",
            "oi_threshold": (
                oi_change_threshold_pct if oi_change_threshold_pct is not None else 1.0
            ),
            "oi_live": oi_live,
            "error": error,
            "chart_oi": chart_oi,
            "chart_change": chart_change,
            "chart_volume": chart_volume,
            "client_groups": client_groups,
            "chart_groups_net": chart_groups_net,
            "chart_group_positions": chart_group_positions,
            "group_positions": group_positions,
            "client_groups_totals": totals,
            "signals": signals,
            "params_used": params_used,
            "security_name": security_name,
            "vp": None,
            "vp_period": 60,
            "vp_options": [30, 60, 90, 180, 365],
            "vp_signals": [],
            "vp_error": "",
            "vp_security_name": "",
        }
    )
