"""Проверка отсылок суперадминского уровня в radar/web/panel.py."""

# --------------------------------------------------------------------------
# Система «Радар» — мониторинг городских угроз и аварий ЖКХ
# Автор: SecretHero · https://github.com/Chistovik92/radar
# Лицензия: GPL-3.0
# --------------------------------------------------------------------------

from __future__ import annotations

import asyncio
import unittest
from unittest import mock

from radar import chatpost
from radar.db import repo
from radar.web import panel


class SuperadminLoreTests(unittest.TestCase):
    def setUp(self) -> None:
        self.session = mock.Mock(role="superadmin", user_key="42")
        self.patches = [
            mock.patch.object(panel.auth, "csrf_token", return_value="tok"),
        ]
        for item in self.patches:
            item.start()

    def tearDown(self) -> None:
        for item in reversed(self.patches):
            item.stop()

    def test_update_body(self) -> None:
        with mock.patch("radar.features.enabled", return_value=True), \
             mock.patch("radar.updater.ready", return_value=(True, "")):
            page = panel._update_body(self.session, False)
        for phrase in (
            "ПЕРЕЗАПУСК ХЕЛИКЕРЬЕРА / ПЕРЕХОД В НОВУЮ ВЕТКУ МУЛЬТИВСЕЛЕННОЙ",
            "СОВЕТ Щ.И.Т. // УРОВЕНЬ ДОПУСКА 7",
            "МУЛЬТИВСЕЛЕННАЯ: ВЕТКА #6.1.12 / КОНТРОЛЬ ВЕТОК (TVA)",
            "ТЕРМИНАЛ ЗОЛЫ // ПРОЕКТ ИНСАЙТ",
            "АКТИВАЦИЯ H.Y.D.R.A.",
            "КОД_17: ПОДТВЕРЖДЁН",
            'action="/update/start"',
            'value="tok"',
        ):
            self.assertIn(phrase, page)

    def test_wipe_body_keeps_warnings_and_form(self) -> None:
        with mock.patch("radar.features.enabled", return_value=True), \
             mock.patch("radar.wipe.ready", return_value=(True, "")):
            page = panel._wipe_body(self.session)
        for phrase in (
            "ПРОТОКОЛ ПОЛНОЙ ДЕАКТИВАЦИИ ВЕТКИ",
            "НЕОБРАТИМАЯ АССИМИЛЯЦИЯ ДАННЫХ",
            "Это удаление всей установки, а не очистка данных",
            "Отменить нельзя",
            "ЦЕНТР АУДИТА Г.И.Д.Р.А.",
            "ПРОТОКОЛ ЗИМНИЙ СОЛДАТ",
            'action="/wipe/start"',
            'name="word"',
            'value="tok"',
        ):
            self.assertIn(phrase, page)

    def test_audit_body(self) -> None:
        page = panel._audit_body()
        for phrase in (
            "ЦЕНТР АУДИТА Г.И.Д.Р.А.",
            "СОВЕТ Щ.И.Т. // УРОВЕНЬ ДОПУСКА 7",
            "ПРОТОКОЛ ЗИМНИЙ СОЛДАТ",
            "КОД_17: ПОДТВЕРЖДЁН",
            "ТЕРМИНАЛ ЗОЛЫ // ПРОЕКТ ИНСАЙТ",
        ):
            self.assertIn(phrase, page)

    def test_chats_body_and_forms(self) -> None:
        with mock.patch.object(repo, "chat_list", return_value=[]):
            page = asyncio.run(panel._chats_body(self.session))
        for phrase in (
            "КВАДЖЕТ: ПРЯМАЯ ЛИНИЯ",
            "СЕКРЕТНЫЙ КАНАЛ / АССИМИЛЯЦИЯ ОТКЛЮЧЕНА",
            "ПРЕВЬЮ СООБЩЕНИЯ В ГРУППЫ Щ.И.Т.",
            "КОД_17: ПОДТВЕРЖДЁН",
        ):
            self.assertIn(phrase, page)

        form = panel._announce_form("tok", [
            {"chat_id": -1001, "title": "<b>Двор</b>"},
        ])
        self.assertIn("ПРЕВЬЮ СООБЩЕНИЯ В ГРУППЫ Щ.И.Т.", form)
        self.assertIn("&lt;b&gt;Двор&lt;/b&gt;", form)
        self.assertNotIn("<b>Двор</b>", form)

    def test_announce_preview_keeps_body_and_escaping(self) -> None:
        draft = chatpost.Draft(
            chat_id=-1001, title="Двор", text="<b>Воду</b> дадут в 18:00")
        page = panel._announce_preview("tok", draft)
        for phrase in (
            "ПРОТОКОЛ ОПОВЕЩЕНИЯ Щ.И.Т. // ПРЕДПРОСМОТР",
            "[ЗОЛА] ПРОВЕРКА КАНАЛА ПРОЙДЕНА",
            "<b>Воду</b> дадут в 18:00",
            "Двор",
            'action="/chats/send"',
            'action="/chats/drop"',
            'value="-1001"',
            'value="tok"',
        ):
            self.assertIn(phrase, page)


if __name__ == "__main__":
    unittest.main()
