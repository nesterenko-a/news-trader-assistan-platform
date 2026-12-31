from unittest.mock import AsyncMock

import httpx
import pytest

from app.api.routes import portfolio
from app.market.moex import MOEXClient
from scripts.smoke import _check, _check_menu, _live_moex


async def test_single_market_snapshot(monkeypatch):
    requests = []

    async def snapshot(transport, request):
        requests.append(request)
        return httpx.Response(
            200,
            json={
                "marketdata": {
                    "columns": ["SECID", "LAST"],
                    "data": [
                        ["SBER", 110],
                        ["AFLT", 45],
                        ["BAD", "?"],
                        ["NAN", "NaN"],
                        ["EMPTY", None],
                        ["OTHER", 20],
                    ],
                }
            },
        )

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", snapshot)
    assert await portfolio._portfolio_quotes(set()) == {}
    assert not requests
    quotes = await portfolio._portfolio_quotes({"AFLT", "SBER", "BAD", "EMPTY", "NAN"})
    assert len(requests) == 1
    assert {k: v["price"] for k, v in quotes.items()} == {"SBER": 110, "AFLT": 45}
    assert await MOEXClient().fetch_quote("SBER") == quotes["SBER"]


@pytest.mark.parametrize(
    "error", [TimeoutError(), httpx.ConnectTimeout("MOEX"), httpx.ReadTimeout("MOEX")]
)
async def test_portfolio_transport_errors(monkeypatch, error):
    monkeypatch.setattr(portfolio._moex, "fetch_quotes", AsyncMock(side_effect=error))
    assert await portfolio._portfolio_quotes({"SBER"}) == {}


@pytest.mark.parametrize("status", [200, 503])
async def test_portfolio_unusable_response(monkeypatch, status):
    async def unavailable(transport, request):
        return httpx.Response(status, text="unavailable")

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", unavailable)
    assert await portfolio._portfolio_quotes({"SBER"}) == {}


async def test_live_probe_reports_timeout(monkeypatch):
    monkeypatch.setattr(
        MOEXClient, "fetch_quote", AsyncMock(side_effect=httpx.ConnectTimeout("MOEX"))
    )
    with pytest.raises(SystemExit, match="ConnectTimeout"):
        await _live_moex()


def test_smoke_detects_misplaced_links_and_wrong_role():
    markup = """
    <button class="menu-toggle" aria-label="Меню пользователя" aria-expanded="false" aria-controls="user-menu"></button>
    <a href="/alerts" class="alert-link"></a>
    <div id="user-menu">
      <a href="/settings"></a><a href="/news"></a><a href="/history"></a>
      <a href="/top5"></a><a href="/logout"></a>
    </div>
    """
    _check_menu(markup, admin=False)
    with pytest.raises(AssertionError, match="роли"):
        _check_menu(markup, admin=True)
    with pytest.raises(AssertionError, match="/logout"):
        _check_menu(
            markup.replace('<a href="/logout"></a>', "") + '<a href="/logout"></a>', admin=False
        )
    with pytest.raises(AssertionError):
        _check("menu", 200, False)
    with pytest.raises(AssertionError):
        _check("menu", 500, True)
