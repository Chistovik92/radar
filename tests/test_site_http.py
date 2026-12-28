#!/usr/bin/env python3
"""HTTP-проверки редактора текстов сайта /site (Часть A, 6.0.0+).

Проверяют реальный цикл: суперадминистратор открывает /site и /site/{page},
сохраняет форму с CSRF → значения попадают в meta → отдаются на лендинге;
администратор не проходит, просроченный CSRF возвращает на ту же страницу;
сброс отдельного поля и отдельного блока возвращает дефолт.
В офлайн-тестах aiohttp подменён заглушкой, поэтому реальные типы ответов
берутся из свежего модуля aiohttp.web, а обработчики извлекаются из
create_app по AST и выполняются с подставленным запросом.
"""

# --------------------------------------------------------------------------
# Система «Радар» — мониторинг городских угроз и аварий ЖКХ
# Автор: SecretHero · https://github.com/Chistovik92/radar
# Лицензия: GPL-3.0
# --------------------------------------------------------------------------

from __future__ import annotations

import ast
import asyncio
import copy
import importlib.util
import inspect
import os
import sys
import textwrap
import types
import unittest
from unittest import mock
from urllib.parse import quote

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))

_RealWeb = None
_RealHTTPFound = None
try:
    from aiohttp import web as _RealWeb  # до stubcheck.install()

    _RealHTTPFound = _RealWeb.HTTPFound
except ImportError:
    pass

import stubcheck  # noqa: E402

stubcheck.install()

# Другие тесты могут перезаписать sys.modules["aiohttp.web"] заглушкой;
# держим настоящие типы в локальном снимке, чтобы порядок загрузки тестов
# не влиял на проверки редактора сайта.
if _RealWeb is None or not isinstance(_RealWeb.HTTPFound, type):
    class _Found(Exception):
        def __init__(self, location: str = ""):
            super().__init__(location)
            self.location = location

    class _Response:
        def __init__(self, text: str = "", *, status: int = 200,
                     content_type: str = "text/html", **kwargs):
            self.text = text
            self.status = status
            self.content_type = content_type

    REAL_WEB = types.SimpleNamespace(HTTPFound=_Found, Response=_Response)
else:
    REAL_WEB = _RealWeb

from radar.db import repo  # noqa: E402
from radar.roles import at_least  # noqa: E402
from radar.web import auth, landing, landing_content, panel, sitepages  # noqa: E402


def run(coro):
    return asyncio.run(coro)


def _site_handlers():
    """Достать реальные тела site_overview / site_edit / site_save / _guarded_form."""
    source = inspect.getsource(panel.create_app)
    tree = ast.parse(source)
    fn = tree.body[0]
    wanted = {"site_overview", "site_edit", "site_save", "_guarded_form", "guard", "owner_only"}
    return {
        node.name: textwrap.dedent(ast.get_source_segment(source, node))
        for node in ast.walk(fn)
        if isinstance(node, (ast.AsyncFunctionDef, ast.FunctionDef)) and node.name in wanted
    }


class SiteHttp(unittest.TestCase):
    def setUp(self) -> None:
        self._meta = {}
        self._patches = [
            mock.patch.object(repo, "get_meta",
                              side_effect=lambda key, default=None: self._meta.get(key, default)),
            mock.patch.object(repo, "set_meta",
                              side_effect=lambda key, value: self._meta.__setitem__(key, value)),
            mock.patch.object(auth, "csrf_token", return_value="tok"),
            mock.patch.object(auth, "csrf_valid", return_value=True),
        ]
        for item in self._patches:
            item.start()
        self.session = mock.Mock(user_key="42", role="superadmin")
        self._patches.append(mock.patch.object(auth, "session_by_token",
                                               return_value=self.session))
        ns = {
            "__name__": "radar.web.panel",
            "__package__": "radar.web",
            "web": REAL_WEB, "roles": mock.Mock(title=lambda role: role, at_least=at_least),
            "quote": quote, "copy": copy,
            "auth": auth, "audit": mock.Mock(), "landing_content": landing_content,
            "sitepages": sitepages, "repo": repo, "_layout": panel._layout,
            "_PARENT_PAGE": panel._PARENT_PAGE,
            "_security_headers": panel._security_headers,
            "current_session": lambda request: self.session,
        }
        for name, code in _site_handlers().items():
            exec(compile(code, "<site-handlers>", "exec"), ns)
        ns["site_overview"] = ns["owner_only"](ns["site_overview"])
        ns["site_edit"] = ns["owner_only"](ns["site_edit"])
        self.handlers = ns

    def tearDown(self) -> None:
        for item in reversed(self._patches):
            item.stop()

    def _call(self, name: str, req, *args):
        fn = self.handlers[name]
        if getattr(fn, "__name__", "") == "wrapper":
            return run(fn(req))
        return run(fn(req, *args))

    def _request(self, path: str, data=None, role: str = "superadmin"):
        self.session.role = role
        req = mock.Mock(path=path, method="POST" if data else "GET",
                        match_info={"page": path.rsplit("/", 1)[-1]}
                        if path.startswith("/site/") else {},
                        query={})
        req.post = mock.AsyncMock(return_value=data or {})
        req.cookies = {auth.SESSION_COOKIE: "valid"}
        return req

    def _form(self, page_key: str) -> dict[str, str]:
        """Собрать POST-поля формы так, как их отправляет браузер."""
        posted = {}
        for key, value in landing_content.default_content()[page_key].items():
            if isinstance(value, list):
                if value and isinstance(value[0], dict):
                    for idx, row in enumerate(value):
                        for subkey, subval in row.items():
                            posted[f"{key}.{idx}.{subkey}"] = (
                                "\n".join(str(line) for line in subval)
                                if isinstance(subval, list) else subval)
                else:
                    posted[key] = "\n".join(str(line) for line in value)
            else:
                posted[key] = value
        posted["csrf"] = "tok"
        return posted

    def test_owner_can_open_site_and_edit_page(self):
        resp = self._call("site_overview", self._request("/site"), self.session)
        self.assertEqual(resp.status, 200)
        self.assertIn("Обзор", resp.text)
        page = self._call("site_edit", self._request("/site/home"), self.session)
        self.assertEqual(page.status, 200)
        self.assertIn("csrf", page.text)
        self.assertIn("tok", page.text)

    def test_non_owner_redirected_from_site(self):
        with self.assertRaises(REAL_WEB.HTTPFound) as ctx:
            self._call("site_overview", self._request("/site", role="admin"), self.session)
        self.assertEqual(ctx.exception.location, "/")

    def test_save_changes_content_and_lands_on_site(self):
        posted = self._form("home")
        posted["hero_title"] = "Новый заголовок"
        with self.assertRaises(REAL_WEB.HTTPFound) as ctx:
            self._call("site_save", self._request("/site/home", posted))
        self.assertIn("/site/home?ok=", ctx.exception.location)
        loaded = run(landing_content.load_content())
        self.assertEqual(loaded["home"]["hero_title"], "Новый заголовок")
        self.assertIn("Новый заголовок", landing.render_landing_page(content=loaded))

    def test_csrf_failure_redirects_back_to_site_page(self):
        with mock.patch.object(auth, "csrf_valid", return_value=False):
            with self.assertRaises(REAL_WEB.HTTPFound) as ctx:
                self._call("site_save", self._request("/site/home", {"csrf": "bad"}))
        self.assertTrue(ctx.exception.location.startswith("/?err="))

    def test_reset_single_field_and_block(self):
        data = self._form("home")
        data["hero_title"] = "Изменено"
        data["capabilities.0.title"] = "Изменённый блок"
        with self.assertRaises(REAL_WEB.HTTPFound):
            self._call("site_save", self._request("/site/home", data))
        loaded = run(landing_content.load_content())
        self.assertEqual(loaded["home"]["hero_title"], "Изменено")
        self.assertEqual(loaded["home"]["capabilities"][0]["title"], "Изменённый блок")

        with self.assertRaises(REAL_WEB.HTTPFound) as ctx:
            self._call("site_save", self._request("/site/home", {
                "csrf": "tok", "reset_field": "hero_title"}))
        self.assertIn("/site/home?ok=", ctx.exception.location)
        loaded = run(landing_content.load_content())
        self.assertEqual(loaded["home"]["hero_title"],
                         landing_content.default_content()["home"]["hero_title"])
        self.assertEqual(loaded["home"]["capabilities"][0]["title"], "Изменённый блок")

        with self.assertRaises(REAL_WEB.HTTPFound):
            self._call("site_save", self._request("/site/home", {
                "csrf": "tok", "reset_field": "capabilities.0"}))
        loaded = run(landing_content.load_content())
        self.assertEqual(loaded["home"]["capabilities"][0]["title"],
                         landing_content.default_content()["home"]["capabilities"][0]["title"])

    def test_reset_nonexistent_block_index_redirects_with_error(self):
        """Сброс несуществующего индекса блока не должен ронять панель."""
        with self.assertRaises(REAL_WEB.HTTPFound) as ctx:
            self._call("site_save", self._request("/site/home", {
                "csrf": "tok", "reset_field": "capabilities.99"}))
        self.assertIn("/site/home?err=", ctx.exception.location)
        self.assertIn("/site/home?err=" + quote("Неизвестный блок"), ctx.exception.location)


    def test_security_headers_enable_hsts_only_under_https(self):
        """HSTS из _security_headers включается по WEB_HTTPS, а не никогда."""
        from radar.web import panel as panel_module
        with mock.patch.object(panel_module.config, "WEB_HTTPS", False):
            headers = panel_module._security_headers()
        self.assertNotIn("Strict-Transport-Security", headers)
        self.assertEqual(headers["X-Frame-Options"], "DENY")
        with mock.patch.object(panel_module.config, "WEB_HTTPS", True):
            headers = panel_module._security_headers()
        self.assertIn("max-age=", headers["Strict-Transport-Security"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
