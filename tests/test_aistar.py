#!/usr/bin/env python3
"""AI Star: подписка, каталог агентов, выбор агента и резерв Gemini (6.1.0).

За здесь проверяемое: активация и списки не подменяются выдуманным успехом,
ключ и выбранный агент пишутся в `.env` и применяются без перезапуска,
а разбор новостей и ассистент идут через выбранного агента AI Star.
"""

# --------------------------------------------------------------------------
# Система «Радар» — мониторинг городских угроз и аварий ЖКХ
# Автор: SecretHero · https://github.com/Chistovik92/radar
# Лицензия: GPL-3.0
# --------------------------------------------------------------------------

from __future__ import annotations

import asyncio
import json
import os
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))

import stubcheck  # noqa: E402

stubcheck.install()

from radar import ai, aistar, ops, provider, secrets  # noqa: E402


def run(coro):
    return asyncio.run(coro)


class FakeResponse:
    def __init__(self, status: int = 200, text: str = "", cookie: str = ""):
        self.status = status
        self._text = text
        self.headers = {"Set-Cookie": cookie} if cookie else {}

    async def text(self, errors: str = "replace") -> str:
        return self._text

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_args):
        return False


class FakeSession:
    """Миниатюрный aiohttp-клиент: фиксирует запросы и отдаёт подготовку."""

    def __init__(self, responses: list[FakeResponse]):
        self.responses = list(responses)
        self.calls: list[tuple[str, str, dict]] = []

    def request(self, method: str, url: str, **kwargs):
        self.calls.append((method, url, kwargs))
        return self.responses.pop(0)

    def get(self, url: str, **kwargs):
        return self.request("GET", url, **kwargs)

    def post(self, url: str, **kwargs):
        return self.request("POST", url, **kwargs)

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_args):
        return False


def bootstrap(csrf: str = "tok", err: str = "", key: dict | None = None) -> str:
    payload = {
        "csrf": csrf,
        "models": [{"id": "claude", "label": "Claude", "models": [
            {"id": "claude-fable-5-2", "display_name": "Claude Fable 5.2"}]}],
        "state": {
            "err": err,
            "key": key or {"api_key": "", "base_url": "https://ai.starimg.ru"},
        },
    }
    return "window.__STARIMG_BOOTSTRAP__=" + json.dumps(payload) + ";</script>"


class Store:
    def __enter__(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.old = secrets.ENV_PATH, os.environ.get(aistar.KEY_ENV), os.environ.get("AI_PROVIDER")
        secrets.ENV_PATH = os.path.join(self.tmp.name, ".env")
        os.environ.pop(aistar.KEY_ENV, None)
        os.environ.pop("AI_PROVIDER", None)
        aistar.invalidate_cache()
        return self

    def __exit__(self, *_args):
        secrets.ENV_PATH, old_key, old_provider = self.old
        for name, value in ((aistar.KEY_ENV, old_key), ("AI_PROVIDER", old_provider)):
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value
        aistar.invalidate_cache()
        self.tmp.cleanup()


class TestProtocol(unittest.TestCase):
    def test_code_and_key_formats(self):
        self.assertTrue(aistar.valid_code("ABCD1234EFGH5678"))
        self.assertEqual(aistar.normalize_code(" abcd1234efgh5678 "), "ABCD1234EFGH5678")
        self.assertFalse(aistar.valid_code("SHORT"))
        self.assertTrue(aistar.is_api_key("sk-star-abcdef"))
        self.assertFalse(aistar.is_api_key("sk-other"))

    def test_base_url_normalized_to_v1(self):
        with mock.patch.object(secrets, "get", return_value="https://ai.starimg.ru/"):
            self.assertEqual(aistar.base_url(), "https://ai.starimg.ru/v1")
        with mock.patch.object(secrets, "get", return_value="https://alt.example/v1/"):
            self.assertEqual(aistar.base_url(), "https://alt.example/v1")

    def test_activation_sends_csrf_cookie_and_reads_key(self):
        key = {"access_code": "ABCD1234EFGH5678", "api_key": "sk-star-live",
               "service": "Claude", "limit": 100, "used": 3,
               "activated_at": "2026-01-01", "base_url": "https://ai.starimg.ru"}
        session = FakeSession([
            FakeResponse(200, bootstrap(), "tokens_user_csrf=cookie-value; HttpOnly"),
            FakeResponse(200, bootstrap(key=key)),
        ])
        with mock.patch("aiohttp.ClientSession", return_value=session):
            result = run(aistar.activate("ABCD1234EFGH5678"))
        self.assertEqual(result.api_key, "sk-star-live")
        self.assertEqual(result.base_url, "https://ai.starimg.ru/v1")
        self.assertEqual(result.limit, 100)
        method, url, kwargs = session.calls[1]
        self.assertEqual((method, url), ("POST", aistar.BASE_URL))
        self.assertEqual(kwargs["headers"]["Cookie"], "tokens_user_csrf=cookie-value")
        self.assertIn("access_code=ABCD1234EFGH5678", kwargs["data"])

    def test_activation_error_is_not_success(self):
        session = FakeSession([
            FakeResponse(200, bootstrap(), "tokens_user_csrf=c; HttpOnly"),
            FakeResponse(404, bootstrap(err="The access key does not exist.")),
        ])
        with mock.patch("aiohttp.ClientSession", return_value=session):
            with self.assertRaisesRegex(aistar.AIStarError, "does not exist"):
                run(aistar.activate("INVALIDTESTCODE1234"))

    def test_models_and_bootstrap_catalog(self):
        body = json.dumps({"data": [
            {"id": "claude-fable-5-2", "display_name": "Claude Fable 5.2", "multiplier": 8},
            {"id": "gpt-6", "display_name": "GPT 6"},
        ]})
        session = FakeSession([FakeResponse(200, body)])
        with mock.patch("aiohttp.ClientSession", return_value=session):
            found = run(aistar.fetch_models("sk-star-live"))
        self.assertEqual([a.id for a in found.agents], ["claude-fable-5-2", "gpt-6"])
        self.assertEqual(found.agents[0].multiplier, 8)
        self.assertEqual(session.calls[0][2]["headers"]["Authorization"], "Bearer sk-star-live")

        session = FakeSession([FakeResponse(200, bootstrap())])
        with mock.patch("aiohttp.ClientSession", return_value=session):
            public = run(aistar.fetch_bootstrap_agents())
        self.assertEqual([a.id for a in public.agents], ["claude-fable-5-2"])
        self.assertIn("не активирована", public.detail)

    def test_invalid_key_returns_error_not_empty_catalog(self):
        session = FakeSession([
            FakeResponse(401, '{"error":{"message":"Invalid API key."}}')
        ])
        with mock.patch("aiohttp.ClientSession", return_value=session):
            with self.assertRaisesRegex(aistar.AIStarError, "401"):
                run(aistar.fetch_models("sk-star-bad"))


class TestDefaultAndSelection(unittest.TestCase):
    def test_aistar_is_default_when_key_present_gemini_fallback(self):
        with Store():
            with mock.patch.object(secrets, "get", side_effect=lambda k: "sk-star-live" if k == aistar.KEY_ENV else ""):
                self.assertEqual(provider.current(), provider.AI_STAR)
            with mock.patch.object(secrets, "get", return_value=""):
                self.assertEqual(provider.current(), provider.GEMINI)

    def test_selected_agent_applies_to_batch_and_assistant(self):
        with Store():
            self.assertTrue(secrets.write(aistar.KEY_ENV, "sk-star-live"))
            self.assertTrue(aistar.choose_model("gpt-6-astra"))
            self.assertEqual(provider.model_of(provider.AI_STAR), "gpt-6-astra")

            sent: list[dict] = []

            async def fake_chat(messages, name="", **kwargs):
                sent.append({"messages": messages, "name": name, "kwargs": kwargs})
                if kwargs.get("json_mode"):
                    return json.dumps([{"index": 1, "relevant": True, "city": "Москва",
                                        "categories": ["jkh"], "summary": "Течь",
                                        "severity": "medium"}])
                return "Ответ ассистента"

            with mock.patch.object(ai, "_openai_chat", side_effect=fake_chat), \
                    mock.patch.object(ai, "limiter") as limiter:
                limiter.try_acquire = mock.AsyncMock(return_value=True)
                limiter.note_rejection = mock.Mock()
                limiter.snapshot = mock.Mock(return_value={"limit_day": 100, "used_today": 0})
                limiter.wait_acquire = mock.AsyncMock(return_value=True)
                with mock.patch.object(secrets, "get", side_effect=lambda k: {
                    aistar.KEY_ENV: "sk-star-live",
                    "AI_MODEL_AISTAR": "gpt-6-astra",
                }.get(k, "")), mock.patch.object(ai.config, "AI_PREFILTER", False), \
                        mock.patch.object(ai, "_cache", {}) as cache:
                    from radar.matching import Analysis
                    cache["__miss__"] = Analysis(relevant=False)
                    reports = run(ai.analyze_batch([("Пожар в жилом доме, эвакуация", "Telegram")]))
                    reply = run(ai.assistant([], "Что делать?"))

            self.assertTrue(reports[0].relevant)
            self.assertEqual(reply, "Ответ ассистента")
            self.assertEqual([item["name"] for item in sent], [provider.AI_STAR, provider.AI_STAR])
            self.assertTrue(sent[0]["kwargs"]["json_mode"])
            self.assertEqual(sent[1]["messages"][0]["role"], "system")

    def test_ops_activate_save_check_and_select(self):
        key = {"api_key": "sk-star-live", "base_url": "https://ai.starimg.ru",
               "access_code": "ABCD1234EFGH5678", "limit": 50, "used": 1}
        session = FakeSession([
            FakeResponse(200, bootstrap(), "tokens_user_csrf=c; HttpOnly"),
            FakeResponse(200, bootstrap(key=key)),
        ])
        with Store():
            with mock.patch("aiohttp.ClientSession", return_value=session):
                result = run(ops.aistar_activate("ABCD1234EFGH5678"))
            self.assertTrue(result.ok, result.message)
            self.assertEqual(aistar.api_key(), "sk-star-live")
            self.assertEqual(provider.current(), provider.AI_STAR)

            self.assertTrue(run(ops.aistar_select("claude-fable-5-2")).ok)
            self.assertEqual(aistar.selected_model(), "claude-fable-5-2")

            catalog_body = json.dumps({"data": [{"id": "claude-fable-5-2", "display_name": "Claude Fable 5.2"}]})
            with mock.patch("aiohttp.ClientSession", return_value=FakeSession([FakeResponse(200, catalog_body)])):
                check = run(ops.aistar_check())
                self.assertTrue(check.ok, check.message)
            with mock.patch("aiohttp.ClientSession", return_value=FakeSession([FakeResponse(200, catalog_body)])):
                models = run(ops.aistar_models(refresh=True))
                self.assertTrue(models.ok, models.message)
            with mock.patch("aiohttp.ClientSession", return_value=FakeSession([FakeResponse(401, "{}")])):
                bad = run(ops.aistar_check())
                self.assertFalse(bad.ok)
                self.assertIn("401", bad.message)


class TestPanelSection(unittest.TestCase):
    def test_agents_page_shows_aistar_subscription_and_agents(self):
        from radar.web import panel

        session = SimpleNamespace(role="superadmin")
        catalog = aistar.Catalog(
            agents=[aistar.StarAgent(id="claude-fable-5-2", name="Claude Fable 5.2")],
            source="API подписки",
        )
        with mock.patch.object(aistar, "api_key", return_value="sk-star-live"), \
                mock.patch.object(aistar, "access_code", return_value="ABCD1234EFGH5678"), \
                mock.patch.object(aistar, "selected_model", return_value="claude-fable-5-2"), \
                mock.patch.object(aistar, "catalog", mock.AsyncMock(return_value=catalog)), \
                mock.patch.object(panel.auth, "csrf_token", return_value="tok"):
            body = run(panel._aistar_section(session))
        for needle in ("/agents/aistar/activate", "/agents/config",
                       "/agents/aistar/check", "/agents/aistar/models",
                       "/agents/aistar/select", "Claude Fable 5.2",
                       "Проверить соединение", "Код доступа AI Star",
                       "AI_STAR_API_KEY", "ABCD1234EFGH5678"):
            self.assertIn(needle, body)

    def test_agents_page_reports_catalog_failure_honestly(self):
        from radar.web import panel

        session = SimpleNamespace(role="superadmin")
        with mock.patch.object(aistar, "api_key", return_value="sk-star-live"), \
                mock.patch.object(aistar, "access_code", return_value=""), \
                mock.patch.object(aistar, "selected_model", return_value=""), \
                mock.patch.object(aistar, "catalog",
                                  mock.AsyncMock(side_effect=aistar.AIStarError("HTTP 401"))), \
                mock.patch.object(panel.auth, "csrf_token", return_value="tok"):
            body = run(panel._aistar_section(session))
        self.assertIn("HTTP 401", body)
        self.assertIn('<span class="warn">HTTP 401</span>', body)


if __name__ == "__main__":
    unittest.main()
