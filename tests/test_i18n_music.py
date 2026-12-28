#!/usr/bin/env python3
"""Локализация музыкального раздела: все пользовательские строки вынесены в i18n.

Проверяет полноту ключей mus.*/msc.*/mss.* во всех пяти языках, целостность
подстановок, HTML-тегов и команд, а также отсутствие русских пользовательских
строк прямо в трёх музыкальных обработчиках.
"""

# --------------------------------------------------------------------------
# Система «Радар» — мониторинг городских угроз и аварий ЖКХ
# Автор: SecretHero · https://github.com/Chistovik92/radar
# Лицензия: GPL-3.0
# --------------------------------------------------------------------------

from __future__ import annotations

import ast
import os
import re
import sys
import unittest
from pathlib import Path

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))

import stubcheck  # noqa: E402

stubcheck.install()

from radar import i18n  # noqa: E402

HANDLERS = (
    "radar/handlers/music.py",
    "radar/handlers/music_search.py",
    "radar/handlers/music_social.py",
)
PREFIXES = ("mus.", "msc.", "mss.")
CYRILLIC = re.compile(r"[а-яА-Я]")
PLACEHOLDER = re.compile(r"\{[a-z_0-9]*\}")
HTML_TAG = re.compile(r"</?[a-z]+(?: [^>]*)?>")
COMMAND = re.compile(r"(?<![\w/])/[a-z_]+")


def music_keys() -> list[str]:
    return sorted(k for k in i18n.EN_STRINGS if k.startswith(PREFIXES))


def placeholders(text: str) -> list[str]:
    return sorted(PLACEHOLDER.findall(text))


def tags(text: str) -> list[str]:
    return sorted(HTML_TAG.findall(text))


def commands(text: str) -> list[str]:
    return sorted(COMMAND.findall(text))


def user_strings(path: str) -> list[tuple[int, str]]:
    """Русские пользовательские строковые константы вне вызовов i18n.t/_tr.

    В обработанных файлах русский текст допустим только как третий
    (fallback) аргумент `i18n.t` / `_tr` / `_tr_lang` / `tr`, как ключ
    вида «mus.*» и в docstring'ах. Логи (`log.*`) не показываются
    пользователю и потому исключаются.
    """
    tree = ast.parse((Path(ROOT) / path).read_text(encoding="utf-8"))
    fallback_nodes: set[int] = set()
    log_nodes: set[int] = set()
    doc_nodes: set[int] = set()
    for parent in ast.walk(tree):
        if isinstance(parent, (ast.Module, ast.FunctionDef,
                               ast.AsyncFunctionDef, ast.ClassDef)):
            body = getattr(parent, "body", [])
            if body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant):
                doc_nodes.add(id(body[0].value))
        if isinstance(parent, ast.Call):
            func = parent.func
            name = func.attr if isinstance(func, ast.Attribute) else (
                func.id if isinstance(func, ast.Name) else "")
            if name in {"t", "_tr", "_tr_lang", "tr"} and len(parent.args) >= 2:
                for arg in parent.args[1:]:
                    if isinstance(arg, ast.Constant):
                        fallback_nodes.add(id(arg))
                for kw in parent.keywords:
                    if kw.arg in {"russian", "fallback"} and isinstance(kw.value, ast.Constant):
                        fallback_nodes.add(id(kw.value))
            if isinstance(func, ast.Attribute) and isinstance(func.value, ast.Name) \
                    and func.value.id == "log":
                for arg in parent.args:
                    if isinstance(arg, ast.Constant):
                        log_nodes.add(id(arg))
    # Служебные причины ошибок: попадают только в log.info / log.warning.
    SERVICE_REASONS = {"недопустимый размер аудио", "источник недоступен"}
    found: list[tuple[int, str]] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Constant) or not isinstance(node.value, str):
            continue
        if id(node) in fallback_nodes or id(node) in doc_nodes or id(node) in log_nodes:
            continue
        if node.value in SERVICE_REASONS:
            continue
        if not CYRILLIC.search(node.value) or node.value.startswith(PREFIXES):
            continue
        found.append((node.lineno, node.value))
    return found


class MusicKeys(unittest.TestCase):
    def test_english_has_music_keys(self):
        self.assertGreaterEqual(len(music_keys()), 180)

    def test_all_languages_have_full_music_set(self):
        for code in ("en", "uk", "fa", "zh"):
            with self.subTest(language=code):
                table = i18n.TABLES[code]
                self.assertEqual([k for k in music_keys() if k not in table], [])
                self.assertEqual([k for k in table if k.startswith(PREFIXES)
                                  and k not in i18n.EN_STRINGS], [])

    def test_placeholders_tags_and_commands_match_english(self):
        for code in ("uk", "fa", "zh"):
            for key in music_keys():
                english = i18n.EN_STRINGS[key]
                value = i18n.TABLES[code][key]
                with self.subTest(language=code, key=key):
                    self.assertEqual(placeholders(value), placeholders(english))
                    self.assertEqual(tags(value), tags(english))
                    self.assertEqual(commands(value), commands(english))

    def test_placeholders_match_russian_fallbacks_used_by_handlers(self):
        """Перевод обязан сохранять плейсхолдеры русского fallback, который
        передаётся в .format() в обработчиках: иначе список треков молча
        пропадает у пользователей EN/UK/FA/ZH."""
        fallbacks = {
            "msc.favorites_title": "⭐ <b>Избранное</b> ({n})\n\n{empty}",
            "msc.history_title": "🕘 <b>История за 30 дней</b> ({n})\n\n{empty}",
            "mss.top_tracks": "🏆 <b>Топ треков</b>\n\n{empty}",
        }
        for code in ("en", "uk", "fa", "zh"):
            for key, fallback in fallbacks.items():
                with self.subTest(language=code, key=key):
                    self.assertEqual(placeholders(i18n.TABLES[code][key]),
                                     placeholders(fallback))

    def test_music_keys_are_used_in_handlers(self):
        source = "\n".join((Path(ROOT) / p).read_text(encoding="utf-8")
                           for p in HANDLERS)
        unused = [k for k in music_keys() if f'"{k}"' not in source]
        self.assertEqual(unused, [])


class HandlersAreLocalized(unittest.TestCase):
    def test_no_russian_user_strings_in_handlers(self):
        for path in HANDLERS:
            with self.subTest(path=path):
                leftovers = user_strings(path)
                self.assertEqual(leftovers, [],
                                 f"не вынесены в i18n: {leftovers}")

    def test_russian_and_no_language_get_original_fallback(self):
        self.assertEqual(i18n.t("mus.stale", i18n.RU, "Запрос устарел."),
                         "Запрос устарел.")
        self.assertEqual(i18n.t("mus.stale", None, "Запрос устарел."),
                         "Запрос устарел.")
        self.assertEqual(i18n.t("msc.disabled_alert", "", "Поиск музыки отключён."),
                         "Поиск музыки отключён.")
        self.assertEqual(i18n.t("mss.unavailable", "ru", "Плейлист недоступен."),
                         "Плейлист недоступен.")

    def test_other_languages_use_dictionary(self):
        self.assertNotEqual(i18n.t("mus.stale", "en", "Запрос устарел."),
                            "Запрос устарел.")
        self.assertNotEqual(i18n.t("msc.disabled_alert", "uk", "Поиск музыки отключён."),
                            "Поиск музыки отключён.")


if __name__ == "__main__":
    unittest.main()
