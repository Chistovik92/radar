#!/usr/bin/env python3
"""Обновление системы из панели (4.9.6).

Кнопка запускает не произвольную команду, а один заранее заданный
сценарий, и только при трёх выполненных условиях: возможность включена,
сокет Docker проброшен, путь установки на хосте передан. Здесь закреплены
именно они — потому что каждое несоблюдённое условие выглядит на живом
сервере одинаково («кнопка не работает»), а причины разные.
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
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))

import stubcheck  # noqa: E402

stubcheck.install()

from radar import features, updater  # noqa: E402
from tests._fakedocker import FakeResponse, FakeSession  # noqa: E402


class Readiness(unittest.TestCase):
    def tearDown(self) -> None:
        features.set_local("panel_update", False)

    def test_disabled_by_default(self) -> None:
        # Сокет Docker в контейнере равносилен root на хосте: возможность
        # обязана быть выключенной, пока её не включили руками.
        flag = features.resolve("panel_update")
        self.assertIsNotNone(flag)
        self.assertFalse(flag.default)

    def test_refuses_while_flag_off(self) -> None:
        features.set_local("panel_update", False)
        allowed, reason = updater.ready()
        self.assertFalse(allowed)
        self.assertIn("выключена", reason)

    def test_refuses_without_socket(self) -> None:
        features.set_local("panel_update", True)
        with mock.patch("os.path.exists", return_value=False):
            allowed, reason = updater.ready()
        self.assertFalse(allowed)
        self.assertIn("Сокет Docker", reason)

    def test_refuses_when_socket_not_writable(self) -> None:
        # Живой случай с сервера: сокет проброшен, но контейнер не в группе
        # docker — кнопка отвечала «Permission denied» вместо объяснения.
        features.set_local("panel_update", True)
        with mock.patch("os.path.exists", return_value=True), \
             mock.patch("os.access", return_value=False):
            allowed, reason = updater.ready()
        self.assertFalse(allowed)
        self.assertIn("прав", reason)
        self.assertIn("DOCKER_GID", reason)

    def test_refuses_without_host_dir(self) -> None:
        features.set_local("panel_update", True)
        with mock.patch("os.path.exists", return_value=True), \
             mock.patch("os.access", return_value=True), \
             mock.patch.dict(os.environ, {"RADAR_HOST_DIR": ""}, clear=False):
            allowed, reason = updater.ready()
        self.assertFalse(allowed)
        self.assertIn("RADAR_HOST_DIR", reason)

    def test_ready_when_all_three_hold(self) -> None:
        features.set_local("panel_update", True)
        with mock.patch("os.path.exists", return_value=True), \
             mock.patch("os.access", return_value=True), \
             mock.patch.dict(os.environ, {"RADAR_HOST_DIR": "/root/radar_bot"}):
            allowed, reason = updater.ready()
        self.assertTrue(allowed, reason)

    def test_start_refused_when_not_ready(self) -> None:
        features.set_local("panel_update", False)
        started, reason = asyncio.run(updater.start("тест"))
        self.assertFalse(started)
        self.assertIn("выключена", reason)


class RunnerRecipe(unittest.TestCase):
    """Сценарий исполнителя: важны детали, которые ломают обновление молча."""

    def test_installer_gets_no_questions(self) -> None:
        # Без RADAR_ASKED установщик ждал бы ответа у терминала, которого
        # у исполнителя нет, и обновление зависло бы на первом вопросе.
        source = open(os.path.join(ROOT, "radar", "updater.py"),
                      encoding="utf-8").read()
        self.assertIn('"RADAR_ASKED=1"', source)
        self.assertIn('"NO_ANIMATION=1"', source)

    def test_compose_passes_docker_group(self) -> None:
        # Без группы docker сокет виден, но недоступен: это и был отказ
        # «Permission denied» на живом сервере в 4.9.6.1.
        compose = open(os.path.join(ROOT, "docker-compose.yml"),
                       encoding="utf-8").read()
        self.assertIn("group_add", compose)
        self.assertIn("DOCKER_GID", compose)

    def test_installer_fills_docker_group(self) -> None:
        template = open(os.path.join(ROOT, "tools", "install.template.sh"),
                        encoding="utf-8").read()
        self.assertIn("getent group docker", template)
        self.assertIn("set_env_value DOCKER_GID", template)

    def test_host_path_is_mounted_as_itself(self) -> None:
        # Каталог обязан попасть в исполнитель по своему же пути: иначе
        # docker compose передаст демону пути, которых на хосте нет,
        # и тома бота отвалятся при первом же обновлении.
        source = open(os.path.join(ROOT, "radar", "updater.py"),
                      encoding="utf-8").read()
        self.assertIn('f"{directory}:{directory}"', source)

    def test_script_runs_installer_with_bash(self) -> None:
        # install.sh написан на bash, а в образе docker:cli его нет.
        self.assertIn("apk add --no-cache bash", updater.SCRIPT)
        self.assertIn("bash install.sh", updater.SCRIPT)

    def test_script_keeps_system_packages_alone(self) -> None:
        # Обновлять пакеты системы изнутри контейнера бессмысленно.
        self.assertIn("--skip-updates", updater.SCRIPT)

    def test_compose_is_ensured(self) -> None:
        self.assertIn("docker compose version", updater.SCRIPT)

    def test_installer_is_fetched_not_reused(self) -> None:
        # 4.9.8.9: запускался install.sh с сервера, а он несёт код внутри
        # себя — кнопка проходила все шаги и ставила ту же версию.
        self.assertTrue(updater.RELEASES_LATEST.endswith("/releases/latest"))
        self.assertIn('"$RADAR_RAW_BASE/$tag/install.sh"', updater.SCRIPT)

    def test_download_checked_before_replacing(self) -> None:
        script = updater.SCRIPT
        check = script.index("bash -n install.sh.new")
        swap = script.index("mv -f install.sh.new install.sh")
        run = script.index("bash install.sh --skip-updates")
        self.assertLess(check, swap)
        self.assertLess(swap, run)

    def test_tag_parsed_without_gnu_grep(self) -> None:
        # В Alpine grep из busybox: -P там нет, и разбор молча дал бы пусто.
        self.assertNotIn("grep -oP", updater.SCRIPT)
        self.assertIn('sed -n', updater.SCRIPT)

    def test_fetch_failure_lands_in_panel_log(self) -> None:
        # Панель показывает свежий installer_log_*; иначе над ошибкой
        # скачивания висел бы журнал прошлой установки.
        self.assertIn("data/logs/installer_log_", updater.SCRIPT)

    def test_installer_home_is_the_host_dir(self) -> None:
        source = open(os.path.join(ROOT, "radar", "updater.py"),
                      encoding="utf-8").read()
        self.assertIn('f"RADAR_HOME={directory}"', source)


class ImagePull(unittest.TestCase):
    """4.9.8.3: свежий сервер валился на первой же кнопке — демон Docker
    не знал `docker:cli`, а код ни разу не пытался его скачать."""

    def test_skips_pull_when_image_already_present(self) -> None:
        session = FakeSession({
            ("GET", f"/images/{updater.IMAGE}/json"): FakeResponse(200, {"Id": "sha256:x"}),
        })
        ok, reason = asyncio.run(updater._ensure_image(session))
        self.assertTrue(ok, reason)
        self.assertNotIn(("POST", f"{updater.API}/images/create"), session.calls)

    def test_pulls_missing_image(self) -> None:
        pull_log = "\n".join(json.dumps(e) for e in [
            {"status": "Pulling from library/docker", "id": "cli"},
            {"status": "Download complete"},
            {"status": "Status: Downloaded newer image for docker:cli"},
        ])
        session = FakeSession({
            ("GET", f"/images/{updater.IMAGE}/json"): FakeResponse(404, {"message": "no such image"}),
            ("POST", f"{updater.API}/images/create"): FakeResponse(200, pull_log),
        })
        ok, reason = asyncio.run(updater._ensure_image(session))
        self.assertTrue(ok, reason)
        self.assertIn(("POST", f"{updater.API}/images/create"), session.calls)

    def test_pull_error_is_reported(self) -> None:
        # Docker отвечает построчным JSON и может вернуть HTTP 200
        # с ошибкой внутри потока — например, тег не существует.
        pull_log = json.dumps({"errorDetail": {"message": "manifest unknown"},
                                "error": "manifest unknown"})
        session = FakeSession({
            ("GET", f"/images/{updater.IMAGE}/json"): FakeResponse(404, {}),
            ("POST", f"{updater.API}/images/create"): FakeResponse(200, pull_log),
        })
        ok, reason = asyncio.run(updater._ensure_image(session))
        self.assertFalse(ok)
        self.assertIn("manifest unknown", reason)

    def test_start_stops_before_create_when_pull_fails(self) -> None:
        features.set_local("panel_update", True)
        session = FakeSession({
            ("GET", f"{updater.API}/containers/json"): FakeResponse(200, []),
            ("GET", f"/images/{updater.IMAGE}/json"): FakeResponse(404, {}),
            ("POST", f"{updater.API}/images/create"):
                FakeResponse(500, "registry unavailable"),
        })

        async def fake_session():
            return session

        try:
            with mock.patch("os.path.exists", return_value=True), \
                 mock.patch("os.access", return_value=True), \
                 mock.patch.dict(os.environ, {"RADAR_HOST_DIR": "/root/radar_bot"}), \
                 mock.patch("radar.updater._session", fake_session):
                started, reason = asyncio.run(updater.start("тест"))
        finally:
            features.set_local("panel_update", False)

        self.assertFalse(started)
        self.assertIn(f"Образ {updater.IMAGE} не скачан", reason)
        # Главное: до создания самого исполнителя дело не дошло —
        # иначе пользователь снова увидит «No such image» вместо
        # понятной причины.
        self.assertNotIn(("POST", f"{updater.API}/containers/create"), session.calls)


class PanelRoutes(unittest.TestCase):
    """Маршруты обновления закрыты правами суперадминистратора."""

    def setUp(self) -> None:
        self.source = open(os.path.join(ROOT, "radar", "web", "panel.py"),
                           encoding="utf-8").read()

    def test_page_is_owner_only(self) -> None:
        index = self.source.index("async def update_page")
        self.assertIn("@owner_only", self.source[index - 40:index])

    def test_start_is_post_with_form_guard(self) -> None:
        # Запуск обновления обязан идти POST-ом с токеном формы: по GET
        # его можно было бы вызвать чужой страницей через редирект.
        self.assertIn('web.post("/update/start", update_start)', self.source)
        self.assertNotIn('web.get("/update/start"', self.source)
        index = self.source.index("async def update_start")
        body = self.source[index:index + 400]
        self.assertIn('_guarded_form(request, "superadmin")', body)

    def test_menu_item_always_visible(self) -> None:
        # Раздел не прячется за выключенной возможностью: спрятанный пункт
        # не находят, и включать его человеку оказывается нечем. Проверяем
        # само меню, а не текст файла: разметка меняется, правило — нет.
        from radar import features
        from radar.web import panel

        was = features.enabled("panel_update")
        features.set_local("panel_update", False)
        try:
            pages = [item[2] for item in panel._links_for("superadmin")]
        finally:
            features.set_local("panel_update", was)
        self.assertIn("update", pages)

    def test_update_lives_under_overview(self) -> None:
        from radar.web import panel

        overview = next(group for group in panel._nav_groups("superadmin")
                        if group[2] == "home")
        self.assertIn("update", [item[2] for item in overview[3]])

    def test_page_offers_to_enable_itself(self) -> None:
        self.assertIn('name="key" value="panel_update"', self.source)
        self.assertIn("Включить обновление из панели", self.source)

    def test_toggle_returns_where_it_came_from(self) -> None:
        # Иначе включение из раздела «Обновление» выбрасывало бы человека
        # в «Возможности», и дорогу назад он ищет сам.
        self.assertIn('name="back" value="/update"', self.source)


if __name__ == "__main__":
    unittest.main()


class NewerReleaseOfferTests(unittest.TestCase):
    """Сохранённый старый install.sh по «последнему коду» ставил свою же
    старую версию (5.8.1): теперь он сверяется с последним выпуском."""

    def run_bash(self, script: str) -> str:
        import shutil
        import subprocess

        bash = shutil.which("bash")
        # На Windows system32\bash.EXE (WSL-мост) теряет подстановку
        # локальных функций; Git Bash работает корректно — предпочитаем его,
        # чтобы тест реально проверял логику, а не пропускался.
        if os.name == "nt":
            for candidate in (
                r"C:\Program Files\Git\bin\bash.exe",
                r"C:\Program Files (x86)\Git\bin\bash.exe",
            ):
                if os.path.isfile(candidate):
                    bash = candidate
                    break
        if bash is None:
            self.skipTest("нет bash")
        # На Windows shutil.which("bash") может дать WSL-мост из system32,
        # в котором `x="$(local_func)"` теряет значение. Проверяем именно
        # среду до запуска сценария: иначе тест «проходит» на пустом выводе,
        # а настоящая ошибка установщика остаётся незамеченной.
        probe = subprocess.run(
            [bash, "-c", 'f(){ echo ok; }; x="$(f)"; printf "%s" "$x"'],
            capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=15,
        )
        if probe.returncode != 0 or probe.stdout.strip() != "ok":
            self.skipTest(f"bash не поддерживает подстановку локальных функций: {bash}")
        with open(os.path.join(ROOT, "tools", "install.template.sh"), encoding="utf-8") as handle:
            template = handle.read()
        functions = []
        for name in ("version_newer", "offer_newer_release"):
            start = template.index(f"{name}() {{")
            end = template.index("\n}\n", start) + 3
            functions.append(template[start:end])
        code = "\n".join(functions) + '\nt(){ echo "[$1]"; }\n' + script
        result = subprocess.run([bash, "-c", code], capture_output=True, text=True,
                                stdin=subprocess.DEVNULL, timeout=20)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn("command not found", result.stderr, result.stderr)
        return result.stdout

    def test_old_installer_offers_latest(self):
        out = self.run_bash(
            "fetch_versions(){ printf 'v5.8\\nv5.7.1\\nv5.10\\nv4.9.9.4\\n'; }\n"
            'VERSION=4.9.9.4; TARGET_VERSION=""; offer_newer_release; echo "T=$TARGET_VERSION"')
        self.assertIn("T=v5.10", out, "берётся самый новый по номеру, а не первый в списке")

    def test_same_or_offline_changes_nothing(self):
        out = self.run_bash(
            "fetch_versions(){ printf 'v5.8\\n'; }\n"
            'VERSION=5.8; TARGET_VERSION=""; offer_newer_release; echo "A=$TARGET_VERSION."\n'
            "fetch_versions(){ :; }\n"
            'VERSION=4.9; TARGET_VERSION=""; offer_newer_release; echo "B=$TARGET_VERSION."')
        self.assertIn("A=.", out)
        self.assertIn("B=.", out)

    def test_main_choice_goes_through_offer(self):
        with open(os.path.join(ROOT, "tools", "install.template.sh"), encoding="utf-8") as handle:
            template = handle.read()
        body = template[template.index("ask_action() {"):template.index("version_newer() {")]
        self.assertIn("*) offer_newer_release ;;", body)
