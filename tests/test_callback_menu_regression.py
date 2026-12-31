#!/usr/bin/env python3
"""Регрессия: кнопки меню приватного чата обязаны вызывать хендлер.

Поломка 6.0.4–6.0.5: `router.callback_query.filter(F.chat.type == "private")`.
У `CallbackQuery` нет атрибута `chat`, фильтр разрешался в None и молча
отсекал все callback'ы приватных роутеров. Проверяем на настоящем
MagicFilter из aiogram и реальном получателе `_chat_type`.
"""

# --------------------------------------------------------------------------
# Система «Радар» — мониторинг городских угроз и аварий ЖКХ
# Автор: SecretHero · https://github.com/Chistovik92/radar
# Лицензия: GPL-3.0
# --------------------------------------------------------------------------

from __future__ import annotations

import importlib.util
import os
import site
import sys
import unittest
from types import SimpleNamespace

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))

import stubcheck  # noqa: E402

stubcheck.install()


def _site_file(relative: str) -> str:
    for base in list(site.getsitepackages()) + [site.getusersitepackages()]:
        candidate = os.path.join(base, relative)
        if os.path.isfile(candidate):
            return candidate
    raise FileNotFoundError(relative)


_spec = importlib.util.spec_from_file_location(
    "aiogram.utils.magic_filter",
    _site_file("aiogram/utils/magic_filter.py"),
)
_mf = importlib.util.module_from_spec(_spec)
sys.modules["aiogram.utils.magic_filter"] = _mf
_spec.loader.exec_module(_mf)
F = _mf.MagicFilter()


def make_callback(chat_type: str = "private", with_message: bool = True):
    """Минимальный объект с полями настоящего CallbackQuery из aiogram."""
    return SimpleNamespace(
        id="cb1",
        chat_instance="inst",
        data="menu:main",
        message=(
            SimpleNamespace(
                message_id=10,
                chat=SimpleNamespace(id=1, type=chat_type),
                text="меню",
            )
            if with_message else None
        ),
    )


class TestCallbackMenu(unittest.TestCase):
    def test_callback_query_has_no_chat_field(self):
        """Причина бага: F.chat.type на CallbackQuery всегда даёт None."""
        callback = make_callback()
        self.assertFalse(hasattr(callback, "chat"))
        self.assertFalse((F.chat.type == "private").resolve(callback))

    def test_private_callback_passes_message_chat_filter(self):
        callback = make_callback("private")
        self.assertTrue((F.message.chat.type == "private").resolve(callback))
        self.assertTrue(F.message.chat.type.in_({"group", "supergroup"}).resolve(
            make_callback("group")
        ))

    def test_group_callback_rejected_by_private_filter(self):
        callback = make_callback("group")
        self.assertFalse((F.message.chat.type == "private").resolve(callback))
        self.assertTrue(F.message.chat.type.in_({"group", "supergroup"}).resolve(callback))

    def test_inline_callback_without_message_needs_middleware(self):
        """Inline-кнопка без message не различается по типу чата — её проверяет AccessMiddleware."""
        from radar.handlers import _chat_type

        self.assertEqual(_chat_type(make_callback(with_message=False)), "private")

    def test_setup_chat_type_helper(self):
        from radar.handlers import _chat_type

        self.assertEqual(_chat_type(make_callback("private")), "private")
        self.assertEqual(_chat_type(make_callback("group")), "group")
        self.assertEqual(_chat_type(SimpleNamespace(chat=SimpleNamespace(type="supergroup"))),
                         "supergroup")

    def test_setup_does_not_use_broken_filter(self):
        with open(os.path.join(ROOT, "radar", "handlers", "__init__.py"),
                  encoding="utf-8") as handle:
            source = handle.read()
        self.assertIn('module.router.callback_query.filter(lambda event: _chat_type(event) == "private")',
                      source)
        self.assertIn('group.router.callback_query.filter(', source)
        self.assertNotIn("callback_query.filter(F.chat.type", source)


if __name__ == "__main__":
    unittest.main(verbosity=2)
