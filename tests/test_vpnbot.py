#!/usr/bin/env python3
"""Переключение продажи VPN: внешний бот по умолчанию, заморозка встроенной.

Доступ к переключателю и адресу внешнего бота есть только у
суперадминистратора; флаг `vpn_sales` и старые настройки тарифов сами по
себе больше не включают продажу.
"""

# --------------------------------------------------------------------------
# Система «Радар» — мониторинг городских угроз и аварий ЖКХ
# Автор: SecretHero · https://github.com/Chistovik92/radar
# Лицензия: GPL-3.0
# --------------------------------------------------------------------------

from __future__ import annotations

import asyncio
import os
import sys
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))

import stubcheck  # noqa: E402

stubcheck.install()

from radar import features, secrets, vpnbot, vpnsales  # noqa: E402
from radar.web import adminpages, panel, settingspages  # noqa: E402


class VpnBotSwitchTests(unittest.TestCase):
    def setUp(self) -> None:
        self.values: dict[str, str] = {}
        self.written: dict[str, str] = {}
        patches = [
            mock.patch.object(secrets, "get", lambda key: self.values.get(key, "")),
            mock.patch.object(secrets, "write", lambda key, value: (
                self.written.__setitem__(key, value) or True)),
        ]
        for item in patches:
            item.start()
            self.addCleanup(item.stop)

    def test_default_is_external(self) -> None:
        self.assertEqual(vpnbot.mode(), vpnbot.EXTERNAL)
        self.assertTrue(vpnbot.is_external())
        self.assertFalse(vpnbot.is_builtin())
        self.assertEqual(secrets.BY_KEY["VPN_SALES_MODE"].default, "external")

    def test_builtin_sales_is_frozen_in_external_mode(self) -> None:
        features.set_local("vpn_sales", True)
        ok, reason = vpnsales.ready()
        self.assertFalse(ok)
        self.assertIn("внешний бот", reason)
        self.assertFalse(vpnbot.available())

        async def frozen():
            for call in (vpnsales.create("42", 0), vpnsales.check("abc", "42"),
                         vpnsales.confirm("abc", "superadmin", "1"),
                         vpnsales.retry("abc", "superadmin"),
                         vpnsales.cancel("abc", "42", "superadmin")):
                with self.assertRaises(vpnsales.SaleError):
                    await call
                # Действие отклонено до чтения/записи хранилища.

        with mock.patch.object(vpnsales, "_load", side_effect=AssertionError("read")):
            asyncio.run(frozen())

    def test_bot_menu_shows_external_link_in_external_mode(self) -> None:
        from radar import storage, vpn
        from radar.handlers import vpn as vpn_handlers

        self.values["VPN_SALES_BOT"] = "https://t.me/MyVpnBot"
        features.set_local("vpn", False)

        async def no_record(_uid):
            return {}

        with mock.patch.object(storage, "meta_get", side_effect=AssertionError("db")):
            with mock.patch.object(vpn, "record", no_record):
                _text, markup = asyncio.run(vpn_handlers._menu_view("42", {}, "user"))
        urls = [button.url for row in markup.inline_keyboard
                for button in row if button.url]
        self.assertIn("https://t.me/MyVpnBot", urls)

    def test_bot_menu_external_button_exists_even_before_url_is_saved(self) -> None:
        from radar import storage, vpn
        from radar.handlers import vpn as vpn_handlers

        # Внешний режим выбран по умолчанию, но ссылка ещё не сохранена:
        # кнопка всё равно ведёт в главный бот, а не пропадает из раздела.
        features.set_local("vpn", False)

        async def no_record(_uid):
            return {}

        with mock.patch.object(storage, "meta_get", side_effect=AssertionError("db")):
            with mock.patch.object(vpn, "record", no_record):
                _text, markup = asyncio.run(vpn_handlers._menu_view("42", {}, "user"))
        urls = [button.url for row in markup.inline_keyboard
                for button in row if button.url]
        self.assertEqual(urls[0], "https://t.me/SecretHeroBot")

    def test_url_validation_and_normalization(self) -> None:
        self.assertEqual(vpnbot.check_url(""), "")
        self.assertEqual(vpnbot.normalize_url("@My_VpnBot"), "https://t.me/My_VpnBot")
        self.assertEqual(vpnbot.check_url("https://t.me/My_VpnBot"), "")
        self.assertEqual(vpnbot.check_url("http://example.com/bot"), "")
        for bad in ("javascript:alert(1)", "https://t.me/<script>", "ftp://t.me/bot",
                    "https://user:pass@t.me/bot", "@a", "@bad name"):
            with self.subTest(bad=bad):
                self.assertTrue(vpnbot.check_url(bad), bad)

    def test_legacy_at_username_is_normalized_when_read(self) -> None:
        """Старая запись `@username` в .env не должна ломать inline-кнопку."""
        with mock.patch.object(vpnbot.secrets, "get", return_value="@speedservart_bot"):
            self.assertEqual(vpnbot.bot_url(), "https://t.me/speedservart_bot")

    def test_only_superadmin_can_switch_or_set_url(self) -> None:
        for role in ("user", "moderator", "admin", "", None):
            with self.subTest(role=role):
                ok, _ = vpnbot.set_mode(vpnbot.BUILTIN, role)
                self.assertFalse(ok)
                ok, _ = vpnbot.set_url("https://t.me/MyVpnBot", role)
                self.assertFalse(ok)
                ok, _ = vpnbot.toggle(role)
                self.assertFalse(ok)
                self.assertFalse(vpnbot.can_manage(role))
        self.assertTrue(vpnbot.can_manage("superadmin"))
        ok, _ = vpnbot.set_url("@MyVpnBot", "superadmin")
        self.assertTrue(ok)
        self.assertEqual(self.written["VPN_SALES_BOT"], "https://t.me/MyVpnBot")
        ok, _ = vpnbot.toggle("superadmin")
        self.assertTrue(ok)
        self.assertEqual(self.written["VPN_SALES_MODE"], vpnbot.BUILTIN)

    def test_panel_route_is_registered(self) -> None:
        import inspect

        source = inspect.getsource(panel.create_app)
        self.assertIn('web.post("/vpn/sales-mode", vpn_sales_mode)', source)

    def test_settings_and_validation_declared(self) -> None:
        self.assertEqual(secrets.BY_KEY["VPN_SALES_MODE"].group, "Внешний бот VPN")
        self.assertEqual(secrets.BY_KEY["VPN_SALES_BOT"].group, "Внешний бот VPN")
        self.assertFalse(secrets.BY_KEY["VPN_SALES_BOT"].secret)
        self.assertIn("Внешний бот VPN", settingspages.ELSEWHERE_GROUPS)
        self.assertIn("https://", secrets.validate_extra("VPN_SALES_BOT",
                                                        "javascript:alert(1)"))
        self.assertEqual(secrets.validate_extra(secrets.BY_KEY["VPN_SALES_BOT"],
                                                "@MyVpnBot"), "")

    def test_orders_card_respects_external_mode(self) -> None:
        async def go():
            return await adminpages._orders_card("CSRF")

        body = asyncio.run(go())
        self.assertIn("внешний бот", body)
        self.assertNotIn("подтвердить оплату", body)


if __name__ == "__main__":
    unittest.main()
