import asyncio
import math
from datetime import date, datetime, timedelta, timezone

import httpx

from app.brokers.certificates import ROOT_CA
from app.config import get_settings

settings = get_settings()


def iss_http_client(url: str, *, timeout: float) -> httpx.AsyncClient:
    target = httpx.URL(url)
    if target.scheme == "https" and target.host == "iss.moex.com" and target.port is None:
        context = httpx.create_ssl_context()
        context.load_verify_locations(cafile=ROOT_CA)
        return httpx.AsyncClient(timeout=timeout, verify=context, follow_redirects=False)
    return httpx.AsyncClient(timeout=timeout)


def _cursor_total(data: dict, block: str = "history") -> int | None:
    """Извлекает TOTAL из блока '<block>.cursor' ответа ISS (для пагинации)."""
    cursor_block = data.get(f"{block}.cursor")
    if not cursor_block:
        return None
    columns = cursor_block.get("columns", [])
    rows = cursor_block.get("data") or []
    if not columns or not rows:
        return None
    record = dict(zip(columns, rows[0]))
    total = record.get("TOTAL")
    return int(total) if total is not None else None


def candles_url(
    ticker: str, security_type: str = "stock", base_url: str | None = None
) -> str:
    """URL свечей MOEX ISS: акции — TQBR, фьючерсы — срочный рынок forts
    (без доски: доски разные — RFUD, FORTS и др., MOEX ищет сам)."""
    base = (base_url or "https://iss.moex.com/iss").rstrip("/")
    if security_type == "futures":
        engine_market = "engines/futures/markets/forts"
    else:
        engine_market = "engines/stock/markets/shares/boards/TQBR"
    return (
        f"{base}/{engine_market}/"
        f"securities/{ticker}/candles.json"
    )


class MOEXClient:
    def __init__(self, base_url: str | None = None):
        self.base_url = base_url or settings.moex_base_url

    async def fetch_quote(self, ticker: str) -> dict | None:
        return (await self.fetch_quotes({ticker})).get(ticker)

    async def fetch_quotes(self, tickers: set[str]) -> dict[str, dict]:
        if not tickers:
            return {}
        url = f"{self.base_url}/engines/stock/markets/shares/boards/TQBR/securities.json"
        params = {
            "iss.meta": "off",
            "iss.only": "marketdata",
            "marketdata.columns": "SECID,LAST,OPEN,HIGH,LOW,VOLUME",
        }
        async with iss_http_client(url, timeout=15) as client:
            resp = await client.get(url, params=params)
            resp.raise_for_status()
            data = resp.json()

        quotes = {}
        market = data.get("marketdata") if isinstance(data, dict) else None
        if (
            not isinstance(market, dict)
            or not isinstance(market.get("columns"), list)
            or not all(isinstance(name, str) for name in market["columns"])
            or not isinstance(market.get("data"), list)
        ):
            return {}
        columns = market["columns"]
        for row in market["data"]:
            if not isinstance(row, list):
                continue
            record = dict(zip(columns, row))
            ticker = record.get("SECID")
            if not isinstance(ticker, str) or ticker not in tickers or ticker in quotes:
                continue
            if record.get("LAST") is not None:
                try:
                    price = float(record["LAST"])
                    if not math.isfinite(price):
                        continue
                    quotes[ticker] = {
                        "ticker": ticker,
                        "price": price,
                        "open": float(record["OPEN"]) if record.get("OPEN") else None,
                        "high": float(record["HIGH"]) if record.get("HIGH") else None,
                        "low": float(record["LOW"]) if record.get("LOW") else None,
                        "volume": int(record["VOLUME"]) if record.get("VOLUME") else 0,
                    }
                except (TypeError, ValueError, OverflowError):
                    continue
        return quotes

    async def fetch_daily_closes(self, ticker: str, days: int = 60) -> list[float]:
        bars = await self.fetch_daily_bars(ticker, days)
        return [close for _, close in bars]

    async def fetch_daily_bars(
        self, ticker: str, days: int = 120
    ) -> list[tuple[date, float]]:
        candles = await self.fetch_candles(
            ticker,
            from_date=date.today() - timedelta(days=days),
            till_date=date.today(),
        )
        return [(c["date"], c["close"]) for c in candles]

    async def fetch_open_positions_client_groups(
        self, assetcode: str, trade_date: date
    ) -> dict | None:
        """Открытые позиции по группам клиентов (физ/юр) на дату.

        Сервис сайта MOEX (вкладка «Открытые позиции» контракта):
        GET /api/contract/OpenOptionService/{ДД.ММ.ГГГГ}/F/{ASSETCODE}/json.
        Агрегация — по базовому активу (все фьючерсы на актив).
        Возвращает dict или None при неудаче/пустом ответе.
        """
        url = (
            "https://www.moex.com/api/contract/OpenOptionService/"
            f"{trade_date.strftime('%d.%m.%Y')}/F/{assetcode}/json"
        )
        headers = {"Referer": "https://www.moex.com/"}
        async with httpx.AsyncClient(timeout=30) as client:
            resp = await client.get(url, headers=headers)
            resp.raise_for_status()
            payload = resp.json()
        if not isinstance(payload, list) or not payload:
            return None

        def _num(value, is_float: bool = False) -> float | None:
            if value is None:
                return None
            cleaned = str(value).replace("\u00a0", "").replace(" ", "").replace(",", ".")
            try:
                return float(cleaned) if is_float else float(cleaned)
            except ValueError:
                return None

        def _int(value) -> int | None:
            n = _num(value)
            return int(n) if n is not None else None

        totals = payload[0]
        participants = payload[3] if len(payload) > 3 else {}
        return {
            "date": trade_date,
            "physical_long": _int(totals.get("PhysicalLong")),
            "physical_short": _int(totals.get("PhysicalShort")),
            "juridical_long": _int(totals.get("JuridicalLong")),
            "juridical_short": _int(totals.get("JuridicalShort")),
            "summary": _int(totals.get("Summary")),
            "physical_participants": _int(participants.get("PhysicalLong")),
            "juridical_participants": _int(participants.get("JuridicalLong")),
            "physical_participants_short": _int(participants.get("PhysicalShort")),
            "juridical_participants_short": _int(participants.get("JuridicalShort")),
            "participants_summary": _int(participants.get("Summary")),
        }

    async def fetch_open_positions(
        self,
        ticker: str,
        from_date: date,
        till_date: date,
    ) -> list[dict]:
        """История открытых позиций фьючерса: iss/history/.../forts/securities/{SECID}.json"""
        url = (
            f"{self.base_url}/history/engines/futures/markets/forts/"
            f"securities/{ticker}.json"
        )
        params = {
            "iss.only": "history",
            "history.columns": (
                "TRADEDATE,OPEN,HIGH,LOW,CLOSE,VOLUME,"
                "OPENPOSITION,OPENPOSITIONVALUE,SHORTNAME"
            ),
            "from": from_date.isoformat(),
            "till": till_date.isoformat(),
        }
        rows = []
        start = 0
        page_size = 100
        while True:
            params["start"] = str(start)
            params["limit"] = str(page_size)
            async with iss_http_client(url, timeout=30) as client:
                resp = await client.get(url, params=params)
                resp.raise_for_status()
                data = resp.json()

            block = data.get("history", {})
            columns = block.get("columns", [])
            page_rows = block.get("data", [])
            for row in page_rows:
                record = dict(zip(columns, row))
                tradedate = record.get("TRADEDATE")
                if not tradedate:
                    continue
                try:
                    row_date = date.fromisoformat(tradedate)
                except ValueError:
                    continue
                rows.append(
                    {
                        "date": row_date,
                        "open": (
                            float(record["OPEN"])
                            if record.get("OPEN") is not None
                            else None
                        ),
                        "high": (
                            float(record["HIGH"])
                            if record.get("HIGH") is not None
                            else None
                        ),
                        "low": (
                            float(record["LOW"])
                            if record.get("LOW") is not None
                            else None
                        ),
                        "close": (
                            float(record["CLOSE"])
                            if record.get("CLOSE") is not None
                            else None
                        ),
                        "volume": (
                            int(record["VOLUME"]) if record.get("VOLUME") else 0
                        ),
                        "open_position": (
                            int(record["OPENPOSITION"])
                            if record.get("OPENPOSITION") is not None
                            else 0
                        ),
                        "open_position_value": (
                            float(record["OPENPOSITIONVALUE"])
                            if record.get("OPENPOSITIONVALUE") is not None
                            else None
                        ),
                        "shortname": record.get("SHORTNAME") or "",
                    }
                )

            start += len(page_rows)
            total = _cursor_total(data)
            if total is not None:
                if start >= total:
                    break
            elif len(page_rows) < page_size:
                break

        rows.sort(key=lambda r: r["date"])
        return rows

    async def fetch_futures_list(self) -> list[dict]:
        """Все фьючерсы срочного рынка MOEX: SECID, SHORTNAME, SECNAME, ASSETCODE,
        даты торгов/экспирации, OI предыдущего дня, лот, ГО, шаг цены, расчётная цена."""
        url = f"{self.base_url}/engines/futures/markets/forts/securities.json"
        params = {
            "iss.only": "securities",
            "securities.columns": (
                "SECID,SHORTNAME,SECNAME,ASSETCODE,LASTTRADEDATE,LASTDELDATE,"
                "PREVOPENPOSITION,LOTVOLUME,INITIALMARGIN,MINSTEP,STEPPRICE,"
                "PREVSETTLEPRICE"
            ),
        }
        rows: list[dict] = []
        seen: set[str] = set()
        start = 0
        page_size = 100
        while True:
            params["start"] = str(start)
            params["limit"] = str(page_size)
            async with iss_http_client(url, timeout=30) as client:
                resp = await client.get(url, params=params)
                resp.raise_for_status()
                data = resp.json()

            block = data.get("securities", {})
            columns = block.get("columns", [])
            page_rows = block.get("data", [])
            new_count = 0
            for row in page_rows:
                record = dict(zip(columns, row))
                secid = record.get("SECID")
                if not secid or secid in seen:
                    continue
                seen.add(secid)
                new_count += 1
                rows.append(
                    {
                        "secid": secid,
                        "shortname": record.get("SHORTNAME") or "",
                        "secname": record.get("SECNAME") or "",
                        "assetcode": record.get("ASSETCODE") or "",
                        "lastdeldate": record.get("LASTDELDATE")
                        or record.get("LASTTRADEDATE")
                        or "",
                        "prevopenposition": (
                            int(record["PREVOPENPOSITION"])
                            if record.get("PREVOPENPOSITION") is not None
                            else 0
                        ),
                        "lotvolume": (
                            int(record["LOTVOLUME"])
                            if record.get("LOTVOLUME") is not None
                            else 0
                        ),
                        "initialmargin": (
                            float(record["INITIALMARGIN"])
                            if record.get("INITIALMARGIN") is not None
                            else None
                        ),
                        "minstep": (
                            float(record["MINSTEP"])
                            if record.get("MINSTEP") is not None
                            else None
                        ),
                        "stepprice": (
                            float(record["STEPPRICE"])
                            if record.get("STEPPRICE") is not None
                            else None
                        ),
                        "prevsettleprice": (
                            float(record["PREVSETTLEPRICE"])
                            if record.get("PREVSETTLEPRICE") is not None
                            else None
                        ),
                    }
                )

            start += len(page_rows)
            total = _cursor_total(data, "securities")
            if total is not None:
                if start >= total:
                    break
            elif not page_rows or new_count == 0:
                break

        rows.sort(key=lambda r: r["secid"])
        return rows

    async def fetch_candles(
        self,
        ticker: str,
        from_date: date,
        till_date: date,
        interval: int = 24,
        security_type: str = "stock",
        include_time: bool = False,
    ) -> list[dict]:
        url = candles_url(ticker, security_type, self.base_url)
        params = {
            "iss.only": "candles",
            "candles.columns": "begin,end,open,high,low,close,volume" if include_time else "begin,open,high,low,close,volume",
            "interval": str(interval),
            "from": from_date.isoformat(),
            "till": till_date.isoformat(),
        }
        candles = []
        start = 0
        page_size = 500
        while True:
            params["start"] = str(start)
            params["limit"] = str(page_size)
            async with iss_http_client(url, timeout=30) as client:
                # MOEX ISS: троттлинг (302/429/5xx) и обрывы соединения (ReadError и др.)
                resp = None
                for attempt in range(6):
                    try:
                        resp = await client.get(url, params=params)
                    except httpx.TransportError as exc:
                        print(
                            f"[moex] {ticker}: сетевой сбой {type(exc).__name__}, "
                            f"попытка {attempt + 1}/6 — повтор"
                        )
                        await asyncio.sleep(2 + 3 * attempt)
                        continue
                    except asyncio.CancelledError:
                        # Внутренняя отмена из-за таймаута соединения (httpx/anyio):
                        # реальная внешняя отмена задачи — пробрасывается
                        if asyncio.current_task().cancelling():
                            raise
                        print(
                            f"[moex] {ticker}: таймаут соединения (CancelledError), "
                            f"попытка {attempt + 1}/6 — повтор"
                        )
                        await asyncio.sleep(2 + 3 * attempt)
                        continue
                    if resp.status_code == 200:
                        break
                    if resp.status_code in (301, 302, 429, 500, 502, 503, 504):
                        await asyncio.sleep(2 + 3 * attempt)
                        continue
                    resp.raise_for_status()
                if resp is None:
                    if include_time:
                        raise RuntimeError(f"{ticker}: не удалось загрузить полное окно свечей")
                    print(f"[moex] {ticker}: соединение не восстановилось — пропускаю")
                    return candles
                if resp.status_code != 200:
                    resp.raise_for_status()
                data = resp.json()

            block = data.get("candles", {})
            columns = block.get("columns", [])
            rows = block.get("data", [])
            for row in rows:
                record = dict(zip(columns, row))
                begin = record.get("begin")
                if not begin:
                    continue
                try:
                    bar_date = date.fromisoformat(begin[:10])
                except ValueError:
                    continue
                if include_time:
                    stamp = datetime.fromisoformat(begin).replace(tzinfo=timezone(timedelta(hours=3))).astimezone(timezone.utc)
                    end = record.get("end")
                    if not end:
                        raise ValueError("MOEX не вернул время окончания свечи")
                    finish = datetime.fromisoformat(end).replace(tzinfo=timezone(timedelta(hours=3))).astimezone(timezone.utc)
                    if finish >= datetime.now(timezone.utc):
                        continue
                candles.append(
                    {
                        "date": bar_date,
                        **({"begin_at": stamp, "end_at": finish} if include_time else {}),
                        "open": float(record["open"]) if record.get("open") is not None else None,
                        "high": float(record["high"]) if record.get("high") is not None else None,
                        "low": float(record["low"]) if record.get("low") is not None else None,
                        "close": float(record["close"]) if record.get("close") is not None else None,
                        "volume": int(record["volume"]) if record.get("volume") else 0,
                    }
                )
            if len(rows) < page_size:
                break
            start += len(rows)

        candles.sort(key=lambda c: c["date"])
        return candles
