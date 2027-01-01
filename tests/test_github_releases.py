#!/usr/bin/env python3
"""Регрессионные тесты 6.1.12: динамические версии GitHub и издания PRO/Lite."""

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
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))

import stubcheck  # noqa: E402

stubcheck.install()

from radar import github_releases  # noqa: E402
from radar.web import landing, landing_content  # noqa: E402


def _release(tag: str, prerelease: bool = False, assets: list[dict] | None = None,
             draft: bool = False) -> dict:
    return {
        "tag_name": tag,
        "html_url": f"https://github.com/Chistovik92/HydraVPN/releases/tag/{tag}",
        "prerelease": prerelease,
        "draft": draft,
        "assets": assets or [],
    }


PRO_ASSETS = [
    {"name": f"Hydra-full-0.8.7-a-{arch}.apk"}
    for arch in ("arm64-v8a", "armeabi-v7a", "x86_64", "x86")
]
LITE_ASSETS = [
    {"name": f"HydraLite-full-0.8.7-a-{arch}.apk"}
    for arch in ("arm64-v8a", "armeabi-v7a", "x86_64", "x86")
]


class ReleaseSelectionTests(unittest.TestCase):
    def test_pick_release_prefers_highest_semver_and_ignores_drafts(self) -> None:
        releases = [
            _release("v0.8.6"),
            _release("v0.8.7-a", prerelease=True),
            _release("v0.8.9", draft=True),
            _release("v0.8.10"),
        ]
        self.assertEqual(github_releases._version(github_releases.pick_release(releases)["tag_name"]), "0.8.10")
        stable = github_releases.pick_release(releases, allow_prerelease=False)
        self.assertEqual(github_releases._version(stable["tag_name"]), "0.8.10")

    def test_editions_from_assets_detects_pro_and_lite(self) -> None:
        editions = github_releases.editions_from_assets(PRO_ASSETS + LITE_ASSETS, "0.8.7-a")
        self.assertEqual([item["label"] for item in editions], ["Lite", "PRO"])
        self.assertEqual(editions[1]["package"], "ru.gidravpn.hydra")
        self.assertEqual(editions[1]["arm64"], "Hydra-full-0.8.7-a-arm64-v8a.apk")
        self.assertEqual(editions[0]["package"], "ru.gidravpn.hydralite")
        self.assertEqual(editions[0]["x86"], "HydraLite-full-0.8.7-a-x86.apk")
        self.assertEqual(len(github_releases.editions_from_assets(PRO_ASSETS, "0.8.7-a")), 1)

    def test_merge_content_substitutes_dynamic_versions_and_editions(self) -> None:
        content = landing_content.default_content()
        versions = {
            "client_version": "0.8.7-a",
            "router_version": "1.3.3",
            "client_url": "https://github.com/Chistovik92/HydraVPN/releases/tag/v0.8.7-a",
            "router_url": "https://github.com/Chistovik92/HydraVPNforRouters/releases/tag/v1.3.3",
            "editions": github_releases.editions_from_assets(PRO_ASSETS + LITE_ASSETS, "0.8.7-a"),
        }
        merged = github_releases.merge_content(content, versions)
        self.assertEqual(merged["downloads"]["client_version"], "0.8.7-a")
        self.assertEqual(merged["downloads"]["router_version"], "1.3.3")
        self.assertEqual(len(merged["downloads"]["editions"]), 2)
        self.assertNotIn("client_editions", merged["downloads"])
        self.assertEqual(content["downloads"]["client_version"], "0.8.7-a")


class FetchVersionsTests(unittest.IsolatedAsyncioTestCase):
    async def test_fetch_uses_assets_editions_and_router_release(self) -> None:
        async def fake_fetch(url: str):
            if "HydraVPNforRouters" in url:
                return [_release("v1.3.3")]
            return [_release("v0.8.6"), _release("v0.8.7-a", prerelease=True, assets=PRO_ASSETS + LITE_ASSETS)]

        with mock.patch.object(github_releases, "_fetch", new=fake_fetch):
            data = await github_releases.fetch_versions()
        self.assertEqual(data["client_version"], "0.8.7-a")
        self.assertEqual(data["router_version"], "1.3.3")
        self.assertEqual([item["label"] for item in data["editions"]], ["Lite", "PRO"])
        self.assertTrue(data["client_url"].endswith("/tag/v0.8.7-a"))

    async def test_fetch_falls_back_to_stable_without_two_editions(self) -> None:
        async def fake_fetch(url: str):
            if "HydraVPNforRouters" in url:
                return [_release("v1.3.3")]
            return [_release("v0.8.6", assets=PRO_ASSETS), _release("v0.8.7-a", prerelease=True, assets=PRO_ASSETS)]

        with mock.patch.object(github_releases, "_fetch", new=fake_fetch):
            data = await github_releases.fetch_versions()
        self.assertEqual(data["client_version"], "0.8.6")
        self.assertEqual(data["editions"], [])

    async def test_load_versions_uses_fresh_cache_and_ignores_expired(self) -> None:
        recent = datetime.now(timezone.utc).isoformat()
        stale = (datetime.now(timezone.utc) - timedelta(hours=2)).isoformat()
        with mock.patch.object(github_releases, "_cached", new=mock.AsyncMock(return_value={
            **github_releases.FALLBACK, "client_version": "0.8.7-a", "updated_at": recent,
        })):
            data = await github_releases.load_versions()
        self.assertEqual(data["client_version"], "0.8.7-a")

        with (mock.patch.object(github_releases, "_cached", new=mock.AsyncMock(return_value={
                **github_releases.FALLBACK, "client_version": "0.8.7-a", "updated_at": stale,
            })),
              mock.patch.object(github_releases, "fetch_versions",
                                new=mock.AsyncMock(side_effect=OSError("offline")))):
            data = await github_releases.load_versions()
        self.assertEqual(data["client_version"], "0.8.7-a")


class LandingPayloadTests(unittest.TestCase):
    def test_payload_exposes_rate_and_sales_bot_without_network(self) -> None:
        versions = dict(github_releases.FALLBACK, client_version="0.8.7-a")
        with (mock.patch("radar.vpnbot.bot_url", return_value="https://t.me/speedservart_bot"),
              mock.patch("radar.secrets.get", return_value="")):
            page = landing.render_landing_page("radar_bot", "https://radar.example", versions=versions)
        start = page.index('<script id="radar-config" type="application/json">')
        end = page.index("</script>", start)
        payload = json.loads(page[start + len('<script id="radar-config" type="application/json">'):end])
        self.assertEqual(payload["starRate"], 1.76)
        self.assertIn("зависит от площадки", payload["starRateNote"])
        self.assertIn("1,76 ₽", payload["starRateNote"])
        self.assertEqual(payload["vpnSalesBot"], "https://t.me/speedservart_bot")
        self.assertEqual(payload["content"]["downloads"]["client_version"], "0.8.7-a")


if __name__ == "__main__":
    unittest.main()
