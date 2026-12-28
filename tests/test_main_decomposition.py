#!/usr/bin/env python3
"""Проверка декомпозиции composition root main.py.

Composition root остаётся тонкой точкой входа: логи и валидация конфигурации
до aiogram-слоя, ре-экспорты для tools/stubcheck.py и запуск процесса.
Самодостаточные части перенесены в radar/supervisor.py и radar/startup.py.
Тест не зависит от установленных сторонних пакетов и от состояния других
модулей проекта: нужные имена подставляются в sys.modules на время импорта.
"""

# --------------------------------------------------------------------------
# Система «Радар» — мониторинг городских угроз и аварий ЖКХ
# Автор: SecretHero · https://github.com/Chistovik92/radar
# Лицензия: GPL-3.0
# --------------------------------------------------------------------------

from __future__ import annotations

import ast
import asyncio
import os
import sys
import types
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
os.environ.setdefault("BOT_TOKEN", "123456:stub")
os.environ.setdefault("SUPERADMIN_ID", "1")
os.environ.setdefault("GEMINI_API_KEY", "")
os.environ.setdefault("DB_PASSWORD", "stub")


class Any:
    """Заглушка для внешних и не импортируемых модулей при загрузке main."""

    def __init__(self, *args, **kwargs):
        pass

    def __getattr__(self, item):
        return Any()

    def __call__(self, *args, **kwargs):
        return Any()

    def __or__(self, other):
        return Any()

    def __and__(self, other):
        return Any()

    def __eq__(self, other):
        return Any()

    def __hash__(self):
        return 0

    async def __aenter__(self):
        return Any()

    async def __aexit__(self, *args):
        return False


class ImportsMixin:
    @staticmethod
    def load_main():
        """Импортирует main.py с изолированными заглушками слоёв handlers/web."""
        saved = {}
        names = [
            "main", "radar.startup", "radar.supervisor",
            "radar.ai", "radar.features", "radar.handlers", "radar.logs",
            "radar.monitor", "radar.roles", "radar.storage", "radar.releases",
            "radar.middlewares", "radar.tg", "radar.db", "radar.db.engine",
            "radar.db.importer", "radar.db.repo", "radar.chatlink",
            "radar.adminsock", "radar.restartnotice", "radar.i18n",
            "radar.mirror", "radar.secrets", "radar.platforms",
            "radar.platforms.max", "radar.platforms.vk", "radar.platforms.vkbot",
            "radar.platforms.discord", "radar.platforms.discordbot",
            "radar.web", "radar.handlers.group",
        ]
        for name in names:
            saved[name] = sys.modules.get(name)
            module = types.ModuleType(name)
            module.__path__ = []
            sys.modules[name] = module

        sys.modules["radar.startup"].__dict__.clear()
        sys.modules["radar.supervisor"].__dict__.clear()
        sys.modules["main"].__dict__.clear()

        # Заполняем заглушки атрибутами Any, чтобы `from ... import name` работал.
        for module in sys.modules.values():
            if isinstance(module, types.ModuleType) and not getattr(module, "__file__", None):
                for name in (
                    "bot", "dp", "send_html", "roles", "storage", "monitor",
                    "features", "ai", "handlers", "logstore", "importer", "repo",
                    "db_engine", "AccessMiddleware", "RELEASES", "build_changelog",
                ):
                    setattr(module, name, Any())

        # Реальные функции из вынесенных модулей загружаем их собственным
        # файлом, подменив только их зависимости.
        for mod_name in ("radar.supervisor", "radar.startup"):
            target = ROOT / (mod_name.replace(".", os.sep) + ".py")
            source = target.read_text(encoding="utf-8")
            code = compile(source, str(target), "exec")
            exec(code, sys.modules[mod_name].__dict__)

        log = Any()
        sys.modules["radar.supervisor"].log = log
        for mod_name in ("radar.startup", "main"):
            sys.modules[mod_name].log = log

        # Ре-экспорты из main.py берём из его инструкций импорта, подставив
        # реальные объекты из supervisor/startup и заглушки для остального.
        tree = ast.parse((ROOT / "main.py").read_text(encoding="utf-8"))
        supervisor = sys.modules["radar.supervisor"]
        startup = sys.modules["radar.startup"]
        main_ns = sys.modules["main"].__dict__
        for node in tree.body:
            if not isinstance(node, ast.ImportFrom):
                continue
            pkg = sys.modules.get(node.module or "")
            for alias in node.names:
                if pkg is not None and hasattr(pkg, alias.name):
                    value = getattr(pkg, alias.name)
                else:
                    value = Any()
                main_ns[alias.asname or alias.name] = value
        main_ns["log"] = log
        main_ns["config"] = sys.modules["radar.config"]
        return sys.modules["main"]

    @staticmethod
    def restore(saved):
        for name, module in saved.items():
            if module is None:
                sys.modules.pop(name, None)
            else:
                sys.modules[name] = module


class MainDecomposition(ImportsMixin, unittest.TestCase):
    def test_new_modules_present(self):
        for name in ("radar/supervisor.py", "radar/startup.py"):
            self.assertTrue((ROOT / name).is_file(), f"нет модуля {name}")

    def test_headers_and_future_annotations(self):
        for name in ("radar/supervisor.py", "radar/startup.py", "tests/test_main_decomposition.py"):
            text = (ROOT / name).read_text(encoding="utf-8")
            self.assertIn("Система «Радар» — мониторинг городских угроз и аварий ЖКХ", text)
            self.assertIn("Автор: SecretHero · https://github.com/Chistovik92/radar", text)
            self.assertIn("Лицензия: GPL-3.0", text)
            self.assertIn("from __future__ import annotations", text)

    def test_main_is_thin(self):
        tree = ast.parse((ROOT / "main.py").read_text(encoding="utf-8"))
        definitions = [
            node.name for node in tree.body
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
        ]
        self.assertEqual(definitions, [])

    def test_config_before_aiogram_layer(self):
        lines = (ROOT / "main.py").read_text(encoding="utf-8").splitlines()
        setup = next(i for i, line in enumerate(lines) if "config.setup_logging()" in line)
        validate = next(i for i, line in enumerate(lines) if "config.validate()" in line)
        tg = next(i for i, line in enumerate(lines) if "from radar.tg import" in line)
        self.assertLess(setup, tg)
        self.assertLess(validate, tg)

    def test_stubcheck_holders_reexported(self):
        saved = dict(sys.modules)
        try:
            main = self.load_main()
            for holder, attribute in (
                ("db_engine", "wait_ready"),
                ("db_engine", "AuthenticationError"),
                ("db_engine", "ensure_schema"),
                ("db_engine", "missing_columns"),
                ("db_engine", "add_missing_columns"),
                ("db_engine", "repair_schema"),
                ("db_engine", "check_schema_compatible"),
                ("db_engine", "dispose"),
                ("importer", "is_empty"),
                ("importer", "run"),
                ("repo", "load_features"),
                ("repo", "purge_old_events"),
                ("features", "apply"),
                ("features", "FLAGS"),
                ("storage", "load"),
                ("storage", "meta_get"),
                ("storage", "meta_set"),
                ("monitor", "run"),
            ):
                target = getattr(main, holder, None)
                self.assertIsNotNone(target, f"main.py: нет «{holder}»")
                self.assertTrue(hasattr(target, attribute), f"«{holder}»: нет «{attribute}»")
        finally:
            self.restore(saved)

    def test_runtime_symbols_reexported(self):
        saved = dict(sys.modules)
        try:
            main = self.load_main()
            supervisor = sys.modules["radar.supervisor"]
            startup = sys.modules["radar.startup"]
            for name in (
                "log", "RELEASES", "build_changelog", "announce", "setup_commands",
                "prepare_database", "main", "spawn", "watchdog", "notify_admins",
                "_task_finished", "_background", "_monitor_task",
                "WATCHDOG_INTERVAL", "WATCHDOG_REVIVALS",
            ):
                self.assertTrue(hasattr(main, name), f"main.py: нет «{name}»")
            self.assertIs(main.announce, startup.announce)
            self.assertIs(main.setup_commands, startup.setup_commands)
            self.assertIs(main.prepare_database, startup.prepare_database)
            self.assertIs(main.main, startup.main)
            self.assertIs(main.spawn, supervisor.spawn)
            self.assertIs(main.watchdog, supervisor.watchdog)
            self.assertIs(main.notify_admins, supervisor.notify_admins)
            self.assertIs(main.log, supervisor.log)
        finally:
            self.restore(saved)

    async def _exercise_supervisor(self):
        supervisor = sys.modules["radar.supervisor"]

        async def noop():
            return None

        task = supervisor.spawn(noop(), "test-shared")
        self.assertIn(task, supervisor._background)
        self.assertIsNone(supervisor.get_monitor_task())
        supervisor.set_monitor_task(task)
        self.assertIs(supervisor._monitor_task, task)
        supervisor.set_monitor_task(None)
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass

    def test_supervisor_and_startup_share_state(self):
        saved = dict(sys.modules)
        try:
            self.load_main()
            asyncio.run(self._exercise_supervisor())
        finally:
            self.restore(saved)

    def test_releases_only_in_radar_releases(self):
        tree = ast.parse((ROOT / "main.py").read_text(encoding="utf-8"))
        assigned = {
            target.id
            for node in tree.body if isinstance(node, (ast.Assign, ast.AnnAssign))
            for target in (node.targets if isinstance(node, ast.Assign) else [node.target])
            if isinstance(target, ast.Name)
        }
        self.assertNotIn("RELEASES", assigned)

    def test_all_init_steps_preserved_in_order(self):
        source = (ROOT / "radar/startup.py").read_text(encoding="utf-8")
        main_start = source.find("async def main()")
        self.assertNotEqual(main_start, -1)
        body = source[main_start:]
        steps = (
            "await prepare_database()",
            "setup_dispatcher()",
            "await setup_commands()",
            "await start_workers()",
            "await notify_restart_missed()",
            "await bot.delete_webhook(drop_pending_updates=True)",
            "await dp.start_polling(bot, allowed_updates=dp.resolve_used_update_types())",
            "await shutdown(panel_started)",
        )
        positions = [body.find(step) for step in steps]
        self.assertNotIn(-1, positions, "потерян шаг инициализации")
        self.assertEqual(positions, sorted(positions), "нарушен порядок инициализации")


if __name__ == "__main__":
    unittest.main()