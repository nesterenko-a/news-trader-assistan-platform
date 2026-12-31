from app.db.models import MarketCandle
from app.market.indicators.support_resistance import (
    calculate_support_resistance,
)
from app.market.indicators.volume_profile import calculate_volume_profile
from app.market.indicators.macd import calculate_macd
from app.market.indicators.bollinger import calculate_bollinger
from app.market.indicators.atr import calculate_atr
from app.market.indicators.adx import calculate_adx


def apply_technical_factors(
    candles: list[MarketCandle], signals: list[dict], net_score: float, indicator_note: str | None,
) -> tuple[float, str | None]:
    net_score, indicator_note = _volume_profile(candles, signals, net_score, indicator_note)
    trend_candles = [c for c in candles if c.close is not None][-200:]
    for adjust in (_macd, _levels, _bollinger, _volatility_and_trend):
        net_score, indicator_note = adjust(trend_candles, signals, net_score, indicator_note)
    return net_score, indicator_note


def _volume_profile(
    vp_candles: list[MarketCandle], signals: list[dict], net_score: float, indicator_note: str | None,
) -> tuple[float, str | None]:
    vp_meta = calculate_volume_profile(
        vp_candles, params={"period": 60}
    ).meta
    if vp_meta.get("nodes"):
        signals.append(
            {
                "entity": "Профиль объёма",
                "snippet": "",
                "url": "",
                "sentiment": "neutral",
                "kind": "vp",
                "path": [
                    f"POC {vp_meta['poc']:.2f} · "
                    f"Value Area {vp_meta['val']:.2f}–{vp_meta['vah']:.2f}"
                ],
                "weight": 0.0,
            }
        )
        last_close = vp_candles[-1].close if vp_candles else None
        if last_close is not None:
            vah, val = vp_meta["vah"], vp_meta["val"]
            if last_close > vah and net_score > 0:
                net_score *= 0.9
                indicator_note = (
                    f"цена {last_close:.2f} выше Value Area (VAH={vah:.2f}) — "
                    f"перекупленность по профилю объёма"
                    if not indicator_note
                    else f"{indicator_note}; цена выше Value Area (VAH={vah:.2f}) — перекупленность"
                )
            elif last_close < val and net_score < 0:
                net_score *= 0.9
                indicator_note = (
                    f"цена {last_close:.2f} ниже Value Area (VAL={val:.2f}) — "
                    f"перепроданность по профилю объёма"
                    if not indicator_note
                    else f"{indicator_note}; цена ниже Value Area (VAL={val:.2f}) — перепроданность"
                )
    return net_score, indicator_note


def _macd(
    trend_candles: list[MarketCandle], signals: list[dict], net_score: float, indicator_note: str | None,
) -> tuple[float, str | None]:
    # MACD: направление тренда как техсигнал (шаг 5 ТЗ §8.2).
    # Порог 40 свечей: при дефолтных параметрах 12/26/9 минимум 35 свечей
    # (первые MACD на 26-й свече, signal-EMA требует ещё 9); 40 — с запасом.
    if len(trend_candles) >= 40:
        macd_meta = calculate_macd(trend_candles).meta
        trend = macd_meta.get("trend")
        if trend in ("up", "down"):
            signals.append(
                {
                    "entity": "MACD (тренд)",
                    "snippet": "",
                    "url": "",
                    "sentiment": "positive" if trend == "up" else "negative",
                    "kind": "trend",
                    "path": [
                        "MACD "
                        + ("> signal — тренд вверх" if trend == "up" else "< signal — тренд вниз")
                    ],
                    "weight": 0.0,
                }
            )
            if trend == "down" and net_score > 0:
                net_score *= 0.9
                indicator_note = (
                    "тренд по MACD вниз — сигнал ослаблен"
                    if not indicator_note
                    else f"{indicator_note}; тренд по MACD вниз — сигнал ослаблен"
                )
            elif trend == "up" and net_score < 0:
                net_score *= 0.9
                indicator_note = (
                    "тренд по MACD вверх — сигнал ослаблен"
                    if not indicator_note
                    else f"{indicator_note}; тренд по MACD вверх — сигнал ослаблен"
                )
    return net_score, indicator_note


def _levels(
    trend_candles: list[MarketCandle], signals: list[dict], net_score: float, indicator_note: str | None,
) -> tuple[float, str | None]:
    # Поддержка/сопротивление: уровни как информирующий сигнал и
    # сдерживающий фактор «цена у уровня» (ТЗ §8.11).
    sr_meta = calculate_support_resistance(
        trend_candles, params={"window": 20}
    ).meta
    sr_levels = sr_meta.get("levels") or []
    if sr_levels:
        signals.append(
            {
                "entity": "Уровни S/R",
                "snippet": "",
                "url": "",
                "sentiment": "neutral",
                "kind": "sr",
                "path": [
                    " · ".join(
                        f"{'R' if lv['kind'] == 'resistance' else 'S'}{lv['price']:.2f}"
                        for lv in sr_levels[:4]
                    )
                ],
                "weight": 0.0,
            }
        )
        last_close = trend_candles[-1].close if trend_candles else None
        if last_close is not None:
            tol = max(0.25 * sr_meta.get("atr", 0.0), last_close * 0.01)
            near_res = next(
                (
                    lv
                    for lv in sr_levels
                    if lv["kind"] == "resistance"
                    and abs(lv["price"] - last_close) <= tol
                ),
                None,
            )
            near_sup = next(
                (
                    lv
                    for lv in sr_levels
                    if lv["kind"] == "support"
                    and abs(lv["price"] - last_close) <= tol
                ),
                None,
            )
            if near_res and net_score > 0:
                net_score *= 0.9
                indicator_note = (
                    f"цена {last_close:.2f} у сопротивления "
                    f"{near_res['price']:.2f} — сигнал ослаблен"
                    if not indicator_note
                    else (
                        f"{indicator_note}; цена у сопротивления "
                        f"{near_res['price']:.2f} — сигнал ослаблен"
                    )
                )
            elif near_sup and net_score < 0:
                net_score *= 0.9
                indicator_note = (
                    f"цена {last_close:.2f} у поддержки "
                    f"{near_sup['price']:.2f} — сигнал ослаблен"
                    if not indicator_note
                    else (
                        f"{indicator_note}; цена у поддержки "
                        f"{near_sup['price']:.2f} — сигнал ослаблен"
                    )
                )
    return net_score, indicator_note


def _bollinger(
    trend_candles: list[MarketCandle], signals: list[dict], net_score: float, indicator_note: str | None,
) -> tuple[float, str | None]:
    # Полосы Боллинджера: цена за upper/lower как зоны перекупленности/
    # перепроданности (сдерживающий фактор, аналогично RSI/VP; ТЗ §8.3).
    bb_meta = calculate_bollinger(trend_candles, params={"period": 20, "k": 2}).meta
    bb_close = bb_meta.get("last_close")
    bb_upper = bb_meta.get("latest_upper")
    bb_lower = bb_meta.get("latest_lower")
    bb_zone = bb_meta.get("zone")
    if bb_close is not None and bb_upper is not None and bb_lower is not None:
        if bb_zone in ("upper", "lower"):
            signals.append(
                {
                    "entity": "Полосы Боллинджера",
                    "snippet": "",
                    "url": "",
                    "sentiment": "negative" if bb_zone == "upper" else "positive",
                    "kind": "bollinger",
                    "path": [
                        f"цена {bb_close:.2f} за {'верхней' if bb_zone == 'upper' else 'нижней'} "
                        f"полосой ({bb_upper:.2f}/{bb_lower:.2f})"
                    ],
                    "weight": 0.0,
                }
            )
            if bb_zone == "upper" and net_score > 0:
                net_score *= 0.9
                indicator_note = (
                    f"цена {bb_close:.2f} выше верхней полосы Боллинджера — перекупленность"
                    if not indicator_note
                    else f"{indicator_note}; цена выше верхней полосы — перекупленность"
                )
            elif bb_zone == "lower" and net_score < 0:
                net_score *= 0.9
                indicator_note = (
                    f"цена {bb_close:.2f} ниже нижней полосы Боллинджера — перепроданность"
                    if not indicator_note
                    else f"{indicator_note}; цена ниже нижней полосы — перепроданность"
                )
    return net_score, indicator_note


def _volatility_and_trend(
    trend_candles: list[MarketCandle], signals: list[dict], net_score: float, indicator_note: str | None,
) -> tuple[float, str | None]:
    # ATR: контекст волатильности как информационный сигнал (ТЗ §8.8).
    atr_meta = calculate_atr(trend_candles, params={"period": 14}).meta
    if atr_meta.get("latest_atr") is not None and atr_meta.get("atr_pct") is not None:
        signals.append(
            {
                "entity": "ATR (волатильность)",
                "snippet": "",
                "url": "",
                "sentiment": "neutral",
                "kind": "atr",
                "path": [
                    f"ATR {atr_meta['latest_atr']:.2f} · "
                    f"{atr_meta['atr_pct']:.2f}% от цены"
                ],
                "weight": 0.0,
            }
        )

    # ADX/DI: сила тренда как фильтр — при противоречии знаку net_score
    # ослабляем сигнал (ТЗ §8.10).
    adx_meta = calculate_adx(trend_candles, params={"period": 14}).meta
    plus_di = adx_meta.get("latest_plus_di")
    minus_di = adx_meta.get("latest_minus_di")
    if (
        adx_meta.get("state") == "trend"
        and adx_meta.get("latest_adx") is not None
        and plus_di is not None
        and minus_di is not None
    ):
        di_up = plus_di > minus_di
        signals.append(
            {
                "entity": "ADX (сила тренда)",
                "snippet": "",
                "url": "",
                "sentiment": "positive" if di_up else "negative",
                "kind": "adx",
                "path": [
                    f"ADX {adx_meta['latest_adx']:.0f} · "
                    f"{'+DI выше −DI' if di_up else '−DI выше +DI'}"
                ],
                "weight": 0.0,
            }
        )
        if (di_up and net_score < 0) or (not di_up and net_score > 0):
            net_score *= 0.9
            indicator_note = (
                "сильный тренд по ADX против сигнала — ослаблен"
                if not indicator_note
                else f"{indicator_note}; сильный тренд по ADX против сигнала — ослаблен"
            )
    return net_score, indicator_note
