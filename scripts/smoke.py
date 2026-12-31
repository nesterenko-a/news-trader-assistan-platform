import argparse
import asyncio
import os
from html.parser import HTMLParser
from unittest.mock import patch

import httpx
from fastapi.testclient import TestClient
from sqlalchemy import select


class UserMenu(HTMLParser):
    def __init__(self):
        super().__init__()
        self.toggle = False
        self.alerts = False
        self.links = set()
        self.depth = 0

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        if tag == "button" and attributes.get("aria-controls") == "user-menu":
            self.toggle = (
                "menu-toggle" in attributes.get("class", "").split()
                and attributes.get("aria-expanded") == "false"
                and attributes.get("aria-label") == "Меню пользователя"
            )
        if tag == "div" and (self.depth or attributes.get("id") == "user-menu"):
            self.depth += 1
        if tag == "a":
            if self.depth:
                self.links.add(attributes.get("href"))
            if (
                attributes.get("href") == "/alerts"
                and "alert-link" in attributes.get("class", "").split()
            ):
                self.alerts = True

    def handle_endtag(self, tag):
        if tag == "div" and self.depth:
            self.depth -= 1


def _check_menu(html: str, *, admin: bool) -> None:
    menu = UserMenu()
    menu.feed(html)
    required = {"/settings", "/news", "/history", "/top5", "/logout"}
    missing = required - menu.links
    if missing:
        raise AssertionError(f"В меню отсутствуют ссылки {sorted(missing)}")
    if ("/admin" in menu.links) != admin:
        raise AssertionError("Пункт администрирования не соответствует роли")
    if not menu.toggle or not menu.alerts:
        raise AssertionError("Проверьте кнопку меню и ссылку на алерты")


def _check(label, status, *details, expected=200):
    print(label, status, *details)
    if status != expected or any(value is False for value in details):
        raise AssertionError(
            f"{label} ожидался HTTP {expected}, получено {status}, детали {details}"
        )


async def _market_response(transport, request):
    if request.method != "GET" or not request.url.path.endswith("/boards/TQBR/securities.json"):
        raise AssertionError(f"Непредусмотренный запрос {request.method} {request.url.path}")
    return httpx.Response(
        200,
        json={
            "marketdata": {
                "columns": ["SECID", "LAST", "OPEN", "HIGH", "LOW", "VOLUME"],
                "data": [["AFLT", 50, 49, 51, 48, 500], ["SBER", 110, 100, 115, 95, 1000]],
            }
        },
    )


async def _live_moex():
    from app.market.moex import MOEXClient

    try:
        async with asyncio.timeout(5):
            quote = await MOEXClient().fetch_quote("SBER")
    except (TimeoutError, httpx.HTTPError, ValueError) as exc:
        raise SystemExit(f"MOEX ISS недоступен ({type(exc).__name__})") from None
    if not quote:
        raise SystemExit("MOEX ISS ответил без цены SBER")
    print("MOEX ISS — получена котировка SBER")


async def _seed() -> None:
    from app.auth import hash_password
    from app.db.connection import SessionLocal, init_db
    from app.db.models import Security, Strategy, User
    from app.graph.service import seed_graph

    await init_db()
    async with SessionLocal() as session:
        await seed_graph(session)
        sber = await session.scalar(select(Security).where(Security.ticker == "SBER"))
        if sber is not None:
            session.add(
                Strategy(
                    security_id=sber.id,
                    verdict="HOLD",
                    horizon="medium",
                    confidence="low",
                    model_version="mvp-0.1",
                    rationale_summary="smoke seed",
                )
            )
        session.add(
            User(
                username="admin",
                password_hash=hash_password("admin123"),
                role="admin",
            )
        )
        await session.commit()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--live-moex", action="store_true", help="Дополнительно проверить доступ к MOEX ISS"
    )
    args = parser.parse_args()
    os.environ["DATABASE_URL"] = "sqlite+aiosqlite:///:memory:"
    from app.db.connection import engine
    from app.main import app

    if engine.url.drivername != "sqlite+aiosqlite" or engine.url.database != ":memory:":
        raise RuntimeError("Smoke требует отдельного процесса с SQLite в памяти")

    try:
        asyncio.run(_seed())
        with (
            patch("app.main.run_monitor"),
            patch("app.main._check_feeds_background"),
            patch.object(httpx.AsyncHTTPTransport, "handle_async_request", _market_response),
            TestClient(app) as client,
        ):
            _run(client)
    finally:
        asyncio.run(engine.dispose())
    print("Автономная проверка API и веба пройдена")
    if args.live_moex:
        asyncio.run(_live_moex())


def _run(client: TestClient):
    health = client.get("/v1/health")
    _check("health:", health.status_code, health.json())

    securities = client.get("/v1/securities")
    _check("securities:", securities.status_code, [s["ticker"] for s in securities.json()])

    search = client.get("/v1/securities/search", params={"q": "аэро"})
    _check("search 'аэро':", search.status_code, [s["ticker"] for s in search.json()])

    strategy = client.post("/v1/securities/AFLT/strategy")
    body = strategy.json()
    _check(
        "strategy AFLT:",
        strategy.status_code,
        body["strategy"]["verdict"],
        "counterarguments" in body,
        "risks" in body,
    )

    unknown = client.post("/v1/securities/XXXX/strategy")
    _check("strategy unknown:", unknown.status_code, expected=404)

    index = client.get("/")
    _check("web index:", index.status_code, "NewsTrader" in index.text)

    page = client.get("/securities/AFLT")
    _check("web AFLT page:", page.status_code, "AFLT" in page.text)

    css = client.get("/static/style.css")
    _check("web css:", css.status_code)

    search_web = client.get("/securities", params={"ticker": "AFLT"})
    _check("web search redirect:", search_web.status_code, "AFLT" in search_web.text)

    filtered = client.get("/", params={"sector": "Авиаперевозки"})
    _check(
        "web sector filter:",
        filtered.status_code,
        "AFLT" in filtered.text,
        "LKOH" not in filtered.text,
    )

    chart_page = client.get("/securities/AFLT", params={"range": "all"})
    _check(
        "web chart block:",
        chart_page.status_code,
        "История цены" in chart_page.text,
        "chart-range" in chart_page.text,
        ">Всё</a>" in chart_page.text,
        ">1 день</a>" in chart_page.text,
        ">7 дней</a>" in chart_page.text,
    )

    page = client.get("/securities/AFLT")
    _check(
        "web screenshot btn:",
        page.status_code,
        "Сделать скриншот" in page.text,
        "app.js" in page.text,
    )

    register = client.post(
        "/v1/auth/register",
        json={"username": "smoke", "password": "secret123"},  # pragma: allowlist secret
    )
    _check("auth register:", register.status_code, expected=201)
    token = register.json().get("token", "")
    headers = {"Authorization": f"Bearer {token}"}

    wl_add = client.post("/v1/watchlist", json={"ticker": "AFLT"}, headers=headers)
    _check("watchlist add:", wl_add.status_code, expected=201)
    wl_list = client.get("/v1/watchlist", headers=headers)
    _check(
        "watchlist list:",
        wl_list.status_code,
        any(i["ticker"] == "AFLT" for i in wl_list.json()),
    )

    pf_add = client.post(
        "/v1/portfolio",
        json={"ticker": "SBER", "quantity": 10, "avg_price": 100},
        headers=headers,
    )
    _check("portfolio add:", pf_add.status_code, expected=201)
    pf_list = client.get("/v1/portfolio", headers=headers)
    positions = pf_list.json()
    _check(
        "portfolio list:",
        pf_list.status_code,
        len(positions) == 1,
        positions[0]["ticker"] == "SBER",
        positions[0]["market_value"] == 1100,
        positions[0]["pnl"] == 100,
        positions[0]["pnl_percent"] == 10,
    )
    print("Имитация двух таймаутов MOEX для GET и PATCH портфеля", flush=True)
    with patch.object(
        httpx.AsyncHTTPTransport, "handle_async_request", side_effect=httpx.ConnectTimeout("MOEX")
    ):
        unavailable = client.get("/v1/portfolio", headers=headers)
        _check(
            "portfolio timeout:",
            unavailable.status_code,
            unavailable.json()[0]["cost_basis"] == 1000,
            unavailable.json()[0]["current_price"] is None,
            unavailable.json()[0]["pnl"] is None,
        )
        updated = client.patch("/v1/portfolio/SBER", headers=headers, json={"quantity": 11})
        _check(
            "portfolio update timeout:",
            updated.status_code,
            updated.json()["cost_basis"] == 1100,
            updated.json()["market_value"] is None,
        )
    restored = client.get("/v1/portfolio", headers=headers)
    _check("portfolio recovery:", restored.status_code, restored.json()[0]["market_value"] == 1210)
    _check("unauthorized portfolio:", client.get("/v1/portfolio").status_code, expected=401)

    web_login = client.get("/login")
    _check("web login page:", web_login.status_code, "Вход" in web_login.text)
    user_page = client.get("/watchlist", headers=headers)
    _check("web watchlist:", user_page.status_code, "<h1>Watchlist</h1>" in user_page.text)
    _check_menu(user_page.text, admin=False)
    wl_page = client.get("/watchlist", follow_redirects=False)
    _check("web watchlist unauth redirect:", wl_page.status_code, expected=303)

    alerts = client.get("/v1/alerts", headers=headers)
    _check("alerts list:", alerts.status_code)
    alert_settings = client.put("/v1/alerts/settings", json={"min_impact": 0.5}, headers=headers)
    _check("alerts settings:", alert_settings.status_code)
    alerts_page = client.get("/alerts", headers=headers)
    _check(
        "web alerts page:",
        alerts_page.status_code,
        "Алерты" in alerts_page.text,
        "Telegram-уведомления" in alerts_page.text,
    )
    link_bad = client.post("/v1/alerts/telegram/link", json={"code": "INVALID"}, headers=headers)
    _check("telegram link invalid:", link_bad.status_code, expected=400)
    link_off = client.delete("/v1/alerts/telegram/link", headers=headers)
    _check("telegram unlink:", link_off.status_code)

    history = client.get("/v1/strategies/history", headers=headers)
    hist_items = history.json()
    _check("strategy history:", history.status_code, len(hist_items))
    first_id = hist_items[0]["id"] if hist_items else None
    fb = None
    if first_id:
        fb = client.post(
            f"/v1/strategies/{first_id}/feedback",
            json={"rating": "worked"},
            headers=headers,
        )
    _check("feedback post:", fb.status_code if fb else "skip")
    fb_stats = client.get("/v1/strategies/feedback/stats", headers=headers)
    _check(
        "feedback stats:",
        fb_stats.status_code,
        fb_stats.json() if fb_stats.status_code == 200 else "",
    )
    history_page = client.get("/history", headers=headers)
    _check(
        "web history page:",
        history_page.status_code,
        "История стратегий" in history_page.text,
        "Сработало" in history_page.text,
    )

    close_pf = client.post(
        "/api-portfolio-remove",
        data={"ticker": "SBER", "rating": "neutral"},
        headers=headers,
    )
    _check("portfolio close with rating:", close_pf.status_code)
    fb_stats2 = client.get("/v1/strategies/feedback/stats", headers=headers)
    _check("feedback stats after close:", fb_stats2.status_code, fb_stats2.json()["neutral"] == 1)
    pf_after = client.get("/v1/portfolio", headers=headers)
    _check(
        "portfolio after close:",
        pf_after.status_code,
        not pf_after.json(),
    )

    admin_login = client.post(
        "/v1/auth/login",
        json={"username": "admin", "password": "admin123"},  # pragma: allowlist secret
    )
    admin_headers = {"Authorization": f"Bearer {admin_login.json().get('token', '')}"}
    me = client.get("/v1/auth/me", headers=admin_headers)
    _check("admin me:", me.status_code, me.json().get("role") if me.status_code == 200 else "")
    admin_page = client.get("/admin", headers=admin_headers)
    _check(
        "web admin page:",
        admin_page.status_code,
        "Администрирование" in admin_page.text,
        "Ежедневный конвейер" in admin_page.text,
        "Калибровка весов факторов" in admin_page.text,
    )
    _check_menu(admin_page.text, admin=True)
    print("Меню пользователя и администратора проверены")
    admin_anon = client.get("/admin", follow_redirects=False)
    _check("web admin unauth:", admin_anon.status_code, expected=303)

    paper = client.get("/v1/paper", headers=headers)
    paper_ok = (
        paper.status_code == 200 and "positions" in paper.json() and "metrics" in paper.json()
    )
    _check("paper api:", paper.status_code, paper_ok)
    paper_page = client.get("/paper", headers=headers)
    _check("web paper page:", paper_page.status_code, "Виртуальный портфель" in paper_page.text)
    paper_reset = client.post("/v1/paper/reset", headers=headers)
    _check("paper reset:", paper_reset.status_code)

    outcomes = client.get("/v1/top5/outcomes", headers=headers)
    assert outcomes.status_code == 200 and outcomes.json()["total"] == 0
    outcome_summary = client.get("/v1/top5/outcomes/summary", headers=headers)
    assert outcome_summary.status_code == 200 and outcome_summary.json()["mean_r"] is None
    outcomes_page = client.get("/top5?tab=outcomes", headers=headers)
    assert outcomes_page.status_code == 200 and "Исходы сценариев Top-5" in outcomes_page.text
    _check(
        "top5 outcomes API, summary, web:",
        outcomes.status_code,
        outcome_summary.status_code,
        outcomes_page.status_code,
    )

    sandbox_page = client.get("/broker/t-invest/sandbox", headers=headers)
    assert (
        sandbox_page.status_code == 200
        and 'data-broker="sandbox"' in sandbox_page.text
        and 'id="sandbox-create"' not in sandbox_page.text
    )
    sandbox_accounts = client.get("/v1/brokers/t-invest/sandbox/accounts", headers=headers)
    assert sandbox_accounts.status_code == 409
    sandbox_create = client.post(
        "/v1/brokers/t-invest/sandbox/accounts",
        headers=headers,
        json={"operation_key": "00000000-0000-0000-0000-000000000001"},
    )
    assert sandbox_create.status_code == 409
    _check(
        "sandbox web, disconnected accounts/create:",
        sandbox_page.status_code,
        sandbox_accounts.status_code,
        sandbox_create.status_code,
    )
    broker_settings = client.get("/settings/brokers", headers=headers)
    assert (
        broker_settings.status_code == 200
        and 'id="brokers"' in broker_settings.text
        and 'id="profile"' not in broker_settings.text
    )
    settings_page = client.get("/settings", headers=headers)
    assert settings_page.status_code == 200 and 'id="brokers"' not in settings_page.text
    _check(
        "separate broker settings and general settings:",
        broker_settings.status_code,
        settings_page.status_code,
    )

    notices = client.get("/api/notices")
    n_body = notices.json() if notices.status_code == 200 else {}
    _check("notices api:", notices.status_code, "state" in n_body, n_body.get("state"))

    macro = client.get("/v1/macro/calendar")
    _check("macro calendar:", macro.status_code)
    macro_page = client.get("/macro")
    _check("web macro page:", macro_page.status_code, "Макрокалендарь" in macro_page.text)
    sber_macro = client.get("/v1/macro/securities/SBER")
    _check("macro by security:", sber_macro.status_code)


if __name__ == "__main__":
    main()
