from datetime import date

from app.db.models import MarketCandle

MAX_CHART_POINTS = 360


def _build_indicator_charts(
    series_by_kind: dict[str, list[tuple]], width: int = 900, height: int = 180
) -> list[dict]:
    """Линейные графики по сериям значений индикатора (kind -> [(date, value)])."""
    charts: list[dict] = []
    for kind, points in series_by_kind.items():
        valid = [(d, v) for d, v in points if v is not None]
        if len(valid) < 2:
            continue
        vals = [v for _, v in valid]
        vmin, vmax = min(vals), max(vals)
        span = (vmax - vmin) or 1.0
        n = len(valid)
        coords = []
        for i, (_, v) in enumerate(valid):
            x = 10 + i * (width - 20) / (n - 1)
            y = height - 10 - (v - vmin) / span * (height - 20)
            coords.append(f"{x:.1f},{y:.1f}")
        charts.append(
            {
                "kind": kind,
                "points": " ".join(coords),
                "min": round(vmin, 4),
                "max": round(vmax, 4),
                "first_date": valid[0][0].isoformat(),
                "last_date": valid[-1][0].isoformat(),
                "width": width,
                "height": height,
                "count": n,
            }
        )
    return charts


def _build_chart(candles: list[MarketCandle], width: int = 900, height: int = 280) -> dict | None:
    valid = [(c.trading_date, c.close) for c in candles if c.close is not None]
    if not valid:
        return None
    if len(valid) == 1:
        sampled = [valid[0], valid[0]]
    else:
        step = max(1, len(valid) // MAX_CHART_POINTS)
        sampled = valid[::step]

    prices = [close for _, close in sampled]
    min_price = min(prices)
    max_price = max(prices)
    span = max_price - min_price or 1.0
    pad = span * 0.05
    low = min_price - pad
    high = max_price + pad

    points = []
    n = len(sampled)
    for i, (_, close) in enumerate(sampled):
        x = round(10 + i * (width - 20) / (n - 1), 1)
        y = round(10 + (high - close) / (high - low) * (height - 20), 1)
        points.append(f"{x},{y}")

    return {
        "points": " ".join(points),
        "min_price": round(min_price, 2),
        "max_price": round(max_price, 2),
        "first_date": sampled[0][0].isoformat(),
        "last_date": sampled[-1][0].isoformat(),
        "width": width,
        "height": height,
    }


def _chart_scale(
    values: list[float | None], width: int, height: int
) -> tuple[dict | None, list[str]]:
    """Масштаб и сегменты полилинии; None в ряду разрывает линию."""
    valid = [v for v in values if v is not None]
    if not valid:
        return None, []
    low = min(valid)
    high = max(valid)
    span = high - low or 1.0
    pad = span * 0.05
    low -= pad
    high += pad
    segments: list[str] = []
    points: list[str] = []
    n = len(values)
    for i, v in enumerate(values):
        x = round(10 + i * (width - 20) / (n - 1 if n > 1 else 1), 1)
        if v is None:
            if points:
                segments.append(" ".join(points))
                points = []
            continue
        y = round(10 + (high - v) / (high - low) * (height - 20), 1)
        points.append(f"{x},{y}")
    if points:
        segments.append(" ".join(points))
    return {"low": low, "high": high}, segments


def _axis_ticks(low: float, high: float, n: int = 5) -> list[float]:
    """n равномерных значений между low и high для шкалы оси."""
    return [low + (high - low) * i / (n - 1) for i in range(n)]


def _build_dual_chart(
    series: list[tuple[date, float | None, float | None]],
    width: int = 900,
    height: int = 280,
) -> dict | None:
    """Две линии на одной шкале времени: (дата, oi, close) — OI и цена.

    Возвращает также метки осей: даты по X, значения OI и цены по Y.
    """
    if not series:
        return None
    step = max(1, len(series) // MAX_CHART_POINTS)
    sampled = series[::step]
    oi_scale, oi_segments = _chart_scale(
        [s[1] for s in sampled], width, height
    )
    close_scale, close_segments = _chart_scale(
        [s[2] for s in sampled], width, height
    )
    if oi_scale is None:
        return None

    n = len(sampled)

    def _x(i: int) -> float:
        return round(10 + i * (width - 20) / (n - 1 if n > 1 else 1), 1)

    def _y(scale: dict, v: float) -> float:
        return round(
            10 + (scale["high"] - v) / (scale["high"] - scale["low"])
            * (height - 20),
            1,
        )

    idxs = sorted({round(i * (n - 1) / 4) for i in range(5)}) if n > 1 else [0]
    date_ticks = [
        (_x(i), sampled[i][0].strftime("%d.%m")) for i in idxs
    ]
    oi_ticks = [
        (8, _y(oi_scale, v), f"{v:.2f}") for v in _axis_ticks(oi_scale["low"], oi_scale["high"])
    ]
    close_ticks = []
    if close_scale:
        close_ticks = [
            (width - 8, _y(close_scale, v), f"{v:.2f}")
            for v in _axis_ticks(close_scale["low"], close_scale["high"])
        ]
    return {
        "oi_segments": oi_segments,
        "close_segments": close_segments,
        "min_oi": round(oi_scale["low"], 2),
        "max_oi": round(oi_scale["high"], 2),
        "min_close": round(close_scale["low"], 2) if close_scale else None,
        "max_close": round(close_scale["high"], 2) if close_scale else None,
        "first_date": sampled[0][0].isoformat(),
        "last_date": sampled[-1][0].isoformat(),
        "date_ticks": date_ticks,
        "oi_ticks": oi_ticks,
        "close_ticks": close_ticks,
        "width": width,
        "height": height,
    }


def _build_volume_profile_view(meta: dict | None) -> dict | None:
    """Вид профиля объёма для SVG: узлы, POC/VAH/VAL, размеры."""
    if not meta or not meta.get("nodes"):
        return None
    nodes = meta["nodes"]
    max_volume = max((n["volume"] for n in nodes), default=0.0) or 1.0
    bar_h = 8
    step_price = (nodes[-1]["price"] - nodes[0]["price"]) / max(1, len(nodes))

    def _y(price: float) -> float:
        frac = (price - nodes[0]["price"]) / max(step_price, 1e-9) - 0.5
        return round(max(0.0, min(len(nodes) - 1, frac)) * bar_h, 1)

    return {
        "nodes": nodes,
        "poc": meta["poc"],
        "vah": meta["vah"],
        "val": meta["val"],
        "y_vah": _y(meta["vah"]),
        "y_val": _y(meta["val"]),
        "max_volume": max_volume,
        "bins": len(nodes),
        "bar_h": bar_h,
        "height": 40 + len(nodes) * bar_h,
        "min_price": nodes[0]["price"],
        "max_price": nodes[-1]["price"],
        "from": meta.get("from"),
        "to": meta.get("to"),
        "candles": meta.get("candles"),
    }


def _build_change_bars(
    pairs: list[tuple[date, float | None]],
    width: int = 900,
    height: int = 160,
) -> dict | None:
    """Столбцы изменения (например OI, %) вокруг нулевой оси."""
    if not pairs:
        return None
    step = max(1, len(pairs) // MAX_CHART_POINTS)
    sampled = pairs[::step]
    valid = [v for _, v in sampled if v is not None]
    if not valid:
        return None
    max_abs = max(abs(v) for v in valid) or 1.0
    mid = 10 + (height - 20) / 2
    bar_width = max(2.0, (width - 20) / len(sampled) * 0.7)
    rects: list[str] = []
    m = len(sampled)
    for i, (_, v) in enumerate(sampled):
        if v is None:
            continue
        x = round(10 + i * (width - 20) / (m - 1 if m > 1 else 1) - bar_width / 2, 1)
        h = round((height - 20) * v / (2 * max_abs), 1)
        y = round(mid - h, 1)
        color = "#2f7d32" if v >= 0 else "#c0392b"
        rects.append(
            f'<rect x="{x}" y="{y}" width="{round(bar_width, 1)}" '
            f'height="{abs(h)}" fill="{color}" opacity="0.85"/>'
        )
    return {
        "rects": "".join(rects),
        "zero_y": round(mid, 1),
        "max_abs": round(max_abs, 2),
        "width": width,
        "height": height,
        "first_date": sampled[0][0].isoformat(),
        "last_date": sampled[-1][0].isoformat(),
    }


def _build_net_bars(
    series: list[tuple[date, float | None, float | None]],
    close_series: list[tuple[date, float | None]],
    width: int = 900,
    height: int = 320,
) -> dict | None:
    """COT-график нетто-позиций групп (long − short) под ценой.

    Верхняя панель — линия цены close; нижняя — группированные столбцы
    нетто-позиций физиков (net_ph) и юриков (net_jur) вокруг нулевой оси
    (пересечение нуля = смена перевеса группы). Канон COT-визуализации.
    """
    if not series:
        return None
    step = max(1, len(series) // MAX_CHART_POINTS)
    sampled = series[::step]
    n = len(sampled)
    top_h = 110
    bottom_top = top_h + 26
    bottom_h = height - bottom_top - 14

    def _x(i: int) -> float:
        return round(10 + i * (width - 20) / (n - 1 if n > 1 else 1), 1)

    # --- верхняя панель: цена ---
    close_segments: list[str] = []
    close_ticks: list[tuple[float, float, str]] = []
    close_vals = [c for _, c in close_series if c is not None]
    if close_vals:
        low, high = min(close_vals), max(close_vals)
        span = high - low or 1.0
        pad = span * 0.08
        low -= pad
        high += pad

        def _cy(v: float) -> float:
            return round(8 + (high - v) / (high - low) * (top_h - 16), 1)

        points: list[str] = []
        for i, (_, c) in enumerate(close_series[:n] or close_series):
            if i >= n:
                break
            if c is None:
                if points:
                    close_segments.append(" ".join(points))
                    points = []
                continue
            points.append(f"{_x(i)},{_cy(c)}")
        if points:
            close_segments.append(" ".join(points))
        close_ticks = [
            (width - 8, _cy(v), f"{v:.2f}")
            for v in (low, (low + high) / 2, high)
        ]

    # --- нижняя панель: нетто-позиции ---
    net_vals = [a for _, a, b in sampled if a is not None] + [
        b for _, a, b in sampled if b is not None
    ]
    max_abs = max((abs(v) for v in net_vals), default=0.0) or 1.0
    scale = max_abs * 1.12
    mid = bottom_top + bottom_h / 2

    def _ny(v: float) -> float:
        return round(mid - v / scale * (bottom_h / 2 - 6), 1)

    zero_y = _ny(0)
    bar_width = max(2.0, (width - 20) / n * 0.32)
    rects: list[dict] = []
    for i, (_, a, b) in enumerate(sampled):
        x = _x(i)
        for group, v in (("ph", a), ("jur", b)):
            if v is None:
                continue
            y = _ny(v)
            h = abs(zero_y - y)
            if h < 0.4:
                continue
            rects.append(
                {
                    "x": round(x - bar_width * 1.5 + (0 if group == "ph" else bar_width), 1),
                    "y": round(min(y, zero_y), 1),
                    "w": round(bar_width, 1),
                    "h": round(h, 1),
                    "group": group,
                }
            )

    # Сетка нижней панели: уровни −scale … +scale (нулевая линия выделена отдельно)
    net_grid = [(_ny(v), f"{v:.2f}") for v in (-scale, -scale / 2, 0, scale / 2, scale)]
    # Сетка верхней панели (цена)
    close_grid: list[tuple[float, float, str]] = []
    if close_vals:
        for v in (low, (low + high) / 2, high):
            close_grid.append((10, _cy(v), f"{v:g}"))

    idxs = sorted({round(i * (n - 1) / 4) for i in range(5)}) if n > 1 else [0]
    date_ticks = [(_x(i), sampled[i][0].strftime("%d.%m")) for i in idxs]
    net_ticks = [
        (8, _ny(v), f"{v:.2f}") for v in (-scale, 0, scale)
    ]
    return {
        "width": width,
        "height": height,
        "close_segments": close_segments,
        "close_ticks": close_ticks,
        "net_rects": rects,
        "zero_y": round(zero_y, 1),
        "net_scale": round(scale, 2),
        "net_ticks": net_ticks,
        "net_grid": net_grid,
        "close_grid": close_grid,
        "date_ticks": date_ticks,
        "first_date": sampled[0][0].isoformat(),
        "last_date": sampled[-1][0].isoformat(),
    }


def _build_volume_bars(
    pairs: list[tuple[date, float | None]],
    width: int = 900,
    height: int = 140,
) -> dict | None:
    """Столбцы объёма торгов (от нижней линии, в абсолютных значениях)."""
    if not pairs:
        return None
    step = max(1, len(pairs) // MAX_CHART_POINTS)
    sampled = pairs[::step]
    valid = [v for _, v in sampled if v is not None]
    if not valid:
        return None
    max_v = max(valid) or 1.0
    bar_width = max(2.0, (width - 20) / len(sampled) * 0.7)
    rects: list[str] = []
    m = len(sampled)
    base = height - 10
    for i, (_, v) in enumerate(sampled):
        if v is None:
            continue
        x = round(10 + i * (width - 20) / (m - 1 if m > 1 else 1) - bar_width / 2, 1)
        h = round((height - 20) * v / max_v, 1)
        y = round(base - h, 1)
        rects.append(
            f'<rect x="{x}" y="{y}" width="{round(bar_width, 1)}" '
            f'height="{h}" fill="var(--accent)" opacity="0.55"/>'
        )
    return {
        "rects": "".join(rects),
        "width": width,
        "height": height,
        "max_volume": round(max_v),
        "first_date": sampled[0][0].isoformat(),
        "last_date": sampled[-1][0].isoformat(),
    }
