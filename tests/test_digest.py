#!/usr/bin/env python3
"""Новостные подборки, тихие часы, антиспам и веб-панель."""

# --------------------------------------------------------------------------
# Система «Радар» — мониторинг городских угроз и аварий ЖКХ
# Автор: SecretHero · https://github.com/Chistovik92/radar
# Лицензия: GPL-3.0
# --------------------------------------------------------------------------

from __future__ import annotations

import hashlib
import hmac
import os
import sys
import time
import unittest
from datetime import datetime, timedelta, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))

import stubcheck  # noqa: E402

stubcheck.install()

from radar import digest, quiet  # noqa: E402
from radar.web import auth  # noqa: E402


# ==========================================================================
#  Подборки
# ==========================================================================

class TestTopics(unittest.TestCase):
    def test_city_topics_present(self):
        """Городские тематики — ядро системы, они обязаны быть все."""
        keys = {item.key for item in digest.TOPICS}
        for key in ("city", "incidents", "utilities", "transport", "health",
                    "education", "social", "economy", "culture",
                    "weather_nature", "region", "federal"):
            self.assertIn(key, keys)

    def test_thematic_topics_have_sources(self):
        """Тематика без своих лент осталась бы пустой — платить за замок,
        за которым ничего нет, человек не должен."""
        from radar import presets

        city_keys = {"city", "incidents", "utilities", "transport", "health",
                     "education", "social", "economy", "culture",
                     "weather_nature", "region", "federal"}
        for topic in digest.TOPICS:
            if topic.key in city_keys:
                continue
            with self.subTest(topic=topic.key):
                preset = presets.BY_TOPIC.get(topic.key)
                self.assertIsNotNone(preset, f"{topic.key}: нет источников")
                self.assertTrue(preset.channels or preset.rss or preset.vk)

    def test_keys_unique(self):
        keys = [item.key for item in digest.TOPICS]
        self.assertEqual(len(keys), len(set(keys)))

    def test_classification(self):
        cases = {
            "Отключение отопления по улице Чапаева": "utilities",
            "ДТП на трассе, пострадали двое": "incidents",
            "Открылась выставка в музее": "culture",
            "Губернатор подписал постановление": "city",
        }
        for text, expected in cases.items():
            self.assertEqual(digest.topic_of(text), expected, text)

    def test_unknown_text_gives_none(self):
        self.assertIsNone(digest.topic_of("абракадабра ъъъ"))


class TestSubscription(unittest.TestCase):
    def setUp(self):
        self.subscription = digest.Subscription()

    def test_free_limit(self):
        self.assertEqual(self.subscription.limit, digest.FREE_TOPICS)

    def test_toggle_within_limit(self):
        enabled, reason = self.subscription.toggle("city")
        self.assertTrue(enabled)
        self.assertEqual(reason, "")

    def test_toggle_beyond_free_limit(self):
        self.subscription.toggle("city")
        enabled, reason = self.subscription.toggle("incidents")
        self.assertFalse(enabled)
        self.assertIn("подписк", reason.lower())

    def test_toggle_off(self):
        self.subscription.toggle("city")
        enabled, _reason = self.subscription.toggle("city")
        self.assertFalse(enabled)
        self.assertEqual(self.subscription.topics, [])

    def test_unknown_topic_rejected(self):
        enabled, reason = self.subscription.toggle("выдуманная")
        self.assertFalse(enabled)
        self.assertIn("Неизвестная", reason)

    def test_paid_unlocks_all(self):
        self.subscription.extend(30)
        self.assertTrue(self.subscription.active)
        self.assertEqual(self.subscription.limit, len(digest.TOPICS))

    def test_extend_keeps_remainder(self):
        self.subscription.extend(10)
        first = self.subscription.days_left
        self.subscription.extend(10)
        self.assertGreater(self.subscription.days_left, first)

    def test_expired_subscription_inactive(self):
        past = datetime.now(timezone.utc) - timedelta(days=3)
        self.subscription.paid_until = past.isoformat()
        self.assertFalse(self.subscription.active)
        self.assertEqual(self.subscription.days_left, 0)

    def test_broken_date_is_inactive(self):
        self.subscription.paid_until = "не дата"
        self.assertFalse(self.subscription.active)

    def test_allowed_trimmed_without_payment(self):
        self.subscription.topics = ["city", "incidents", "culture"]
        self.assertEqual(len(self.subscription.allowed_topics()), digest.FREE_TOPICS)

    def test_serialization_roundtrip(self):
        self.subscription.toggle("city")
        self.subscription.extend(30)
        restored = digest.Subscription.from_dict(self.subscription.to_dict())
        self.assertEqual(restored.topics, ["city"])
        self.assertTrue(restored.active)

    def test_garbage_topics_dropped(self):
        restored = digest.Subscription.from_dict({"topics": ["city", "чепуха", 5]})
        self.assertEqual(restored.topics, ["city"])


class TestComplimentaryAccess(unittest.TestCase):
    """Администрации платная часть открыта без оплаты — для поиска ошибок."""

    def test_admin_gets_all_topics(self):
        for role in ("admin", "superadmin"):
            with self.subTest(role=role):
                subscription = digest.subscription_of({"role": role, "digest": {}})
                self.assertTrue(subscription.complimentary)
                self.assertTrue(subscription.active)
                self.assertEqual(subscription.limit, len(digest.TOPICS))

    def test_user_and_moderator_stay_limited(self):
        for role in ("user", "moderator"):
            with self.subTest(role=role):
                subscription = digest.subscription_of({"role": role, "digest": {}})
                self.assertFalse(subscription.complimentary)
                self.assertFalse(subscription.active)
                self.assertEqual(subscription.limit, digest.FREE_TOPICS)

    def test_admin_selects_every_topic(self):
        subscription = digest.subscription_of({"role": "admin", "digest": {}})
        for topic in digest.TOPICS:
            enabled, reason = subscription.toggle(topic.key)
            self.assertTrue(enabled, f"{topic.key}: {reason}")
        self.assertEqual(len(subscription.allowed_topics()), len(digest.TOPICS))

    def test_complimentary_is_not_paid(self):
        """Служебный доступ не выдаёт себя за оплаченную подписку."""
        subscription = digest.subscription_of({"role": "superadmin", "digest": {}})
        self.assertFalse(subscription.paid)
        self.assertEqual(subscription.days_left, 0)

    def test_complimentary_not_stored(self):
        """Флаг не попадает в базу: понижение роли обязано закрывать доступ."""
        subscription = digest.subscription_of({"role": "admin", "digest": {}})
        self.assertNotIn("complimentary", subscription.to_dict())
        demoted = digest.subscription_of(
            {"role": "user", "digest": subscription.to_dict()}
        )
        self.assertFalse(demoted.active)

    def test_payment_on_top_of_complimentary(self):
        """Админ может протестировать оплату — extend не падает на пустой дате."""
        subscription = digest.subscription_of({"role": "admin", "digest": {}})
        subscription.extend(30)
        self.assertTrue(subscription.paid)
        self.assertEqual(subscription.days_left, 30)

    def test_role_argument_wins_over_record(self):
        subscription = digest.subscription_of({"role": "user", "digest": {}}, role="admin")
        self.assertTrue(subscription.complimentary)


class TestSummaries(unittest.TestCase):
    """Пересказ заменяет список, но источники обязаны остаться."""

    def setUp(self):
        self.subscription = digest.Subscription(topics=["utilities"])
        self.subscription.complimentary = True
        self.entries = [
            digest.Entry(topic="utilities", summary="Отключили воду на Чапаева",
                         source="ЖКХ", link="https://example.ru/1"),
            digest.Entry(topic="utilities", summary="Ремонт продлится до вечера",
                         source="ЖКХ", link="https://example.ru/2"),
        ]

    def build(self, summaries=None):
        return digest.build(self.entries, self.subscription,
                            datetime(2026, 8, 19, 9, 0), "Саратов", summaries)

    def test_without_summary_lists_items(self):
        text = self.build()
        self.assertIn("Отключили воду", text)
        self.assertIn("Ремонт продлится", text)

    def test_summary_replaces_list(self):
        text = self.build({"utilities": "Воду отключили, ремонт до вечера."})
        self.assertIn("Воду отключили, ремонт до вечера.", text)
        self.assertNotIn("Ремонт продлится", text)

    def test_summary_keeps_sources(self):
        """Сводка без возможности проверить — слухи, а не новости."""
        text = self.build({"utilities": "Воду отключили."})
        self.assertIn("Источники", text)
        self.assertIn("https://example.ru/1", text)
        self.assertIn("https://example.ru/2", text)

    def test_empty_summary_falls_back_to_list(self):
        text = self.build({"utilities": "   "})
        self.assertIn("Отключили воду", text)

    def test_summary_for_other_topic_ignored(self):
        text = self.build({"culture": "Что-то про театр"})
        self.assertIn("Отключили воду", text)
        self.assertNotIn("театр", text)


class TestDigestIntake(unittest.TestCase):
    """Наполнение пула подборок.

    Подборки не приходили вовсе: пул наполнялся из разобранных ИИ
    сообщений, а разбор помечает нетревожные новости как нерелевантные —
    и они отбрасывались дважды, до модели и после. Для подборки важна
    тематика, а не уровень опасности.
    """

    def test_topics_of_real_headlines(self):
        cases = {
            "Вышло крупное обновление Cyberpunk 2077": "it",
            "Nvidia представила новую видеокарту": "it",
            "Сборная России обыграла соперника": "sport",
            "Учёные обнаружили новую экзопланету": "science",
            "Курс доллара опустился ниже 90 рублей": "finance",
            "Netflix показал трейлер сериала": "cinema",
            "В Саратове отключат воду на улице Чапаева": "utilities",
            "Мэрия утвердила бюджет города": "city",
        }
        for text, expected in cases.items():
            with self.subTest(text=text):
                self.assertEqual(digest.topic_of(text), expected)

    def test_forecast_is_not_gardening(self):
        """«осадков» содержит «сад»: короткий корень уводил прогноз в хобби."""
        self.assertEqual(
            digest.topic_of("Сегодня солнечно, без осадков"), "weather_nature"
        )

    def test_nontroubling_news_still_classified(self):
        """Спокойная новость обязана получить тематику: именно из таких
        и состоит подборка."""
        for text in ("Матч чемпионата перенесли",
                     "Премьера фильма состоится осенью",
                     "ЦБ снизил ключевую ставку"):
            with self.subTest(text=text):
                self.assertIsNotNone(digest.topic_of(text))

    def test_short_roots_do_not_overlap(self):
        """Короткие корни ловят чужие слова — проверяем самые опасные."""
        risky = {"сад": "осадков", "игр": "тигр", "вод": "водитель"}
        for root, word in risky.items():
            for topic in digest.TOPICS:
                if root in topic.keywords:
                    self.fail(
                        f"корень «{root}» из темы {topic.key} ловит «{word}»"
                    )


class TestSchedule(unittest.TestCase):
    def setUp(self):
        self.subscription = digest.Subscription(topics=["city"], times=["08:30"])

    def test_due_in_window(self):
        moment = datetime(2026, 8, 15, 8, 32)
        self.assertIsNotNone(digest.due(self.subscription, moment))

    def test_not_due_before(self):
        self.assertIsNone(digest.due(self.subscription, datetime(2026, 8, 15, 8, 25)))

    def test_not_due_long_after(self):
        self.assertIsNone(digest.due(self.subscription, datetime(2026, 8, 15, 9, 30)))

    def test_not_sent_twice(self):
        moment = datetime(2026, 8, 15, 8, 31)
        marker = digest.due(self.subscription, moment)
        self.subscription.last_sent = marker
        self.assertIsNone(digest.due(self.subscription, moment))

    def test_no_topics_means_no_delivery(self):
        empty = digest.Subscription(times=["08:30"])
        self.assertIsNone(digest.due(empty, datetime(2026, 8, 15, 8, 31)))

    def test_late_cycle_still_delivers(self):
        """Цикл опоздал на 20 минут (медленный проход, перезапуск) —
        оплаченная подборка всё равно уходит (до 5.7.1 окно было 5 минут)."""
        self.assertIsNotNone(digest.due(self.subscription, datetime(2026, 8, 15, 8, 50)))

    def test_only_latest_of_missed_times(self):
        two = digest.Subscription(topics=["city"], times=["08:30", "08:45"])
        marker = digest.due(two, datetime(2026, 8, 15, 8, 50))
        self.assertTrue(marker.endswith("08:45"))
        two.last_sent = marker
        self.assertIsNone(digest.due(two, datetime(2026, 8, 15, 8, 53)),
                          "за 08:30 вторая подборка следом не уходит")

    def test_broken_time_ignored(self):
        broken = digest.Subscription(topics=["city"], times=["25:99", "08:30"])
        self.assertIsNotNone(digest.due(broken, datetime(2026, 8, 15, 8, 31)))


class TestBuild(unittest.TestCase):
    def setUp(self):
        self.entries = [
            digest.Entry(topic="city", summary="Открыт новый сквер"),
            digest.Entry(topic="incidents", summary="ДТП на кольце",
                         link="https://example.ru/1"),
        ]

    def test_only_allowed_topics(self):
        subscription = digest.Subscription(topics=["city", "incidents"])
        text = digest.build(self.entries, subscription, datetime(2026, 8, 15, 8, 30))
        self.assertIn("сквер", text)
        self.assertNotIn("ДТП", text)   # вторая тематика недоступна без подписки

    def test_paid_gets_everything(self):
        subscription = digest.Subscription(topics=["city", "incidents"])
        subscription.extend(30)
        text = digest.build(self.entries, subscription, datetime(2026, 8, 15, 8, 30))
        self.assertIn("сквер", text)
        self.assertIn("ДТП", text)

    def test_link_rendered(self):
        subscription = digest.Subscription(topics=["incidents"])
        text = digest.build(self.entries, subscription, datetime(2026, 8, 15, 8, 30))
        self.assertIn("https://example.ru/1", text)

    def test_empty_gives_nothing(self):
        subscription = digest.Subscription(topics=["city"])
        self.assertEqual(digest.build([], subscription, datetime.now()), "")

    def test_separated_from_alerts(self):
        subscription = digest.Subscription(topics=["city"])
        text = digest.build(self.entries, subscription, datetime(2026, 8, 15, 8, 30))
        self.assertIn("Об опасности бот сообщает отдельно", text)

    def test_period_titles(self):
        self.assertIn("утренняя", digest.period_title(datetime(2026, 8, 15, 9, 0)))
        self.assertIn("вечерняя", digest.period_title(datetime(2026, 8, 15, 20, 0)))


# ==========================================================================
#  Тихие часы и антиспам
# ==========================================================================

class TestQuietHours(unittest.TestCase):
    def setUp(self):
        self.user = {"quiet_from": "23:00", "quiet_to": "07:00"}

    def test_inside_overnight_interval(self):
        self.assertTrue(quiet.in_quiet_hours(self.user, datetime(2026, 8, 15, 2, 0)))
        self.assertTrue(quiet.in_quiet_hours(self.user, datetime(2026, 8, 15, 23, 30)))

    def test_outside_interval(self):
        self.assertFalse(quiet.in_quiet_hours(self.user, datetime(2026, 8, 15, 12, 0)))

    def test_daytime_interval(self):
        user = {"quiet_from": "10:00", "quiet_to": "12:00"}
        self.assertTrue(quiet.in_quiet_hours(user, datetime(2026, 8, 15, 11, 0)))
        self.assertFalse(quiet.in_quiet_hours(user, datetime(2026, 8, 15, 13, 0)))

    def test_not_set_means_off(self):
        self.assertFalse(quiet.in_quiet_hours({}, datetime(2026, 8, 15, 3, 0)))

    def test_broken_values_ignored(self):
        user = {"quiet_from": "мусор", "quiet_to": "07:00"}
        self.assertFalse(quiet.in_quiet_hours(user, datetime(2026, 8, 15, 3, 0)))

    def test_urgent_always_passes(self):
        """Военные угрозы и МЧС должны будить — в этом смысл системы."""
        night = datetime(2026, 8, 15, 3, 0)
        self.assertFalse(quiet.should_hold({"bpla"}, self.user, night))
        self.assertFalse(quiet.should_hold({"mchs"}, self.user, night))

    def test_utility_held_at_night(self):
        night = datetime(2026, 8, 15, 3, 0)
        self.assertTrue(quiet.should_hold({"jkh"}, self.user, night))

    def test_utility_passes_by_day(self):
        noon = datetime(2026, 8, 15, 12, 0)
        self.assertFalse(quiet.should_hold({"jkh"}, self.user, noon))

    def test_hold_and_release(self):
        quiet._held.clear()
        quiet.hold("42", "Нет воды")
        self.assertEqual(quiet.release("42", self.user, datetime(2026, 8, 15, 3, 0)), [])
        released = quiet.release("42", self.user, datetime(2026, 8, 15, 12, 0))
        self.assertEqual(released, ["Нет воды"])
        self.assertEqual(quiet.held_count(), 0)


class TestAntispam(unittest.TestCase):
    def setUp(self):
        quiet.deliveries.seen.clear()

    def test_same_text_detected(self):
        text = "Отключение воды по улице Чапаева, дома 12 и 14"
        self.assertFalse(quiet.deliveries.already("1", "loc", text))
        quiet.deliveries.remember("1", "loc", text)
        self.assertTrue(quiet.deliveries.already("1", "loc", text))

    def test_reworded_text_detected(self):
        """Городские каналы пересказывают одно событие по-разному."""
        first = "Внимание! Отключение воды по улице Чапаева, дома 12 и 14"
        second = "Отключение воды: улица Чапаева, дома 12 и 14. Внимание!"
        self.assertEqual(quiet.fingerprint(first), quiet.fingerprint(second))

    def test_different_events_not_confused(self):
        first = "Отключение воды по улице Чапаева"
        second = "Отключение электричества по проспекту Кирова"
        self.assertNotEqual(quiet.fingerprint(first), quiet.fingerprint(second))

    def test_separate_users_independent(self):
        text = "Нет воды"
        quiet.deliveries.remember("1", "loc", text)
        self.assertFalse(quiet.deliveries.already("2", "loc", text))

    def test_memory_expires(self):
        text = "Нет воды"
        old = time.time() - (quiet.MEMORY_HOURS + 1) * 3600
        quiet.deliveries.remember("1", "loc", text, now=old)
        self.assertFalse(quiet.deliveries.already("1", "loc", text))

    def test_merge_similar_in_batch(self):
        messages = [
            ("city", "Отключение воды по улице Чапаева дома 12"),
            ("city", "По улице Чапаева отключение воды, дома 12"),
            ("city", "Гроза с усилением ветра до 25 метров"),
        ]
        self.assertEqual(len(quiet.merge_similar(messages)), 2)


# ==========================================================================
#  Веб-панель
# ==========================================================================

class TestWebAuth(unittest.TestCase):
    TOKEN = "123456:TESTTOKEN"

    def _sign(self, data: dict) -> dict:
        pairs = sorted(f"{key}={value}" for key, value in data.items())
        secret = hashlib.sha256(self.TOKEN.encode()).digest()
        signature = hmac.new(secret, "\n".join(pairs).encode(), hashlib.sha256).hexdigest()
        return {**data, "hash": signature}

    def test_valid_signature(self):
        data = self._sign({"id": "42", "auth_date": str(int(time.time()))})
        self.assertTrue(auth.check_signature(data, self.TOKEN))

    def test_tampered_data_rejected(self):
        data = self._sign({"id": "42", "auth_date": str(int(time.time()))})
        data["id"] = "43"
        self.assertFalse(auth.check_signature(data, self.TOKEN))

    def test_wrong_token_rejected(self):
        data = self._sign({"id": "42", "auth_date": str(int(time.time()))})
        self.assertFalse(auth.check_signature(data, "другой:токен"))

    def test_missing_hash_rejected(self):
        self.assertFalse(auth.check_signature({"id": "42"}, self.TOKEN))

    def test_fresh_auth_date(self):
        self.assertTrue(auth.check_freshness({"auth_date": str(int(time.time()))}))

    def test_stale_auth_date_rejected(self):
        old = int(time.time()) - auth.AUTH_TTL - 100
        self.assertFalse(auth.check_freshness({"auth_date": str(old)}))

    def test_missing_auth_date_rejected(self):
        self.assertFalse(auth.check_freshness({}))

    def test_plain_user_enters_profile(self):
        """Обычный пользователь получает сессию личного кабинета."""
        data = self._sign({"id": "42", "auth_date": str(int(time.time()))})
        session, reason = auth.authenticate(data, self.TOKEN, lambda _key: "user")
        self.assertIsNotNone(session)
        self.assertEqual((session.role, reason), ("user", ""))
        self.assertIsNotNone(auth.session_by_token(session.token))

    def test_moderator_allowed(self):
        data = self._sign({"id": "42", "auth_date": str(int(time.time()))})
        session, reason = auth.authenticate(data, self.TOKEN, lambda _key: "moderator")
        self.assertIsNotNone(session)
        self.assertEqual(session.role, "moderator")

    def test_sections_scoped_by_role(self):
        """Разделы панели повторяют права бота, а не расширяют их.

        С 4.9.8 меню двухуровневое: редкое (копии, партнёры, возможности,
        журнал) убрано на страницу «Обслуживание». Здесь проверяется
        доступность, а не место пункта в разметке.
        """
        from radar.web.panel import _links_for

        moderator = {key for _href, _name, key in _links_for("moderator")}
        admin = {key for _href, _name, key in _links_for("admin")}
        owner = {key for _href, _name, key in _links_for("superadmin")}

        self.assertNotIn("maintenance", moderator)
        self.assertNotIn("keys", moderator)
        self.assertNotIn("maintenance", admin)
        self.assertNotIn("files", admin)
        self.assertIn("events", admin)
        self.assertIn("maintenance", owner)
        self.assertIn("keys", owner)
        self.assertIn("media", owner)
        self.assertTrue(moderator < admin < owner)

    def test_navigation_order_matches_use(self):
        """Порядок разделов: обзор, люди, источники, VPN (с 5.9.2), медиа, агенты, настройки (с 5.9.2.2)."""
        from radar.web.panel import _nav_groups

        self.assertEqual([group[2] for group in _nav_groups("superadmin")],
                         ["home", "profile", "users", "sources", "vpn", "media", "agents", "site", "settings"])
        self.assertEqual([group[2] for group in _nav_groups("user")], ["profile"])

    def test_rare_pages_still_owner_only(self):
        """Убрали из меню — не значит открыли: страницы закрыты ролью."""
        import os

        source = open(os.path.join(ROOT, "radar", "web", "panel.py"),
                      encoding="utf-8").read()
        for handler in ("backup_page", "audit_page", "features_page",
                        "maintenance_page", "media_page", "vpn_page",
                        "settings_overview"):
            index = source.index(f"async def {handler}")
            self.assertIn("@owner_only", source[index - 40:index], handler)

    def test_full_flow_admin_passes(self):
        data = self._sign({"id": "42", "auth_date": str(int(time.time()))})
        session, reason = auth.authenticate(data, self.TOKEN, lambda _key: "admin")
        self.assertIsNotNone(session)
        self.assertEqual(reason, "")
        self.assertIsNotNone(auth.session_by_token(session.token))

    def test_unknown_user_rejected(self):
        data = self._sign({"id": "99", "auth_date": str(int(time.time()))})
        session, reason = auth.authenticate(data, self.TOKEN, lambda _key: "")
        self.assertIsNone(session)
        self.assertIn("не зарегистрирован", reason)

    def test_session_dropped(self):
        data = self._sign({"id": "42", "auth_date": str(int(time.time()))})
        session, _reason = auth.authenticate(data, self.TOKEN, lambda _key: "superadmin")
        auth.drop_session(session.token)
        self.assertIsNone(auth.session_by_token(session.token))

    def test_rate_limit_blocks(self):
        address = "203.0.113.7"
        for _ in range(auth.MAX_ATTEMPTS):
            auth.note_failure(address)
        self.assertTrue(auth.rate_limited(address))
        auth.clear_failures(address)
        self.assertFalse(auth.rate_limited(address))


class TestWebAudit(unittest.TestCase):
    def setUp(self):
        from radar.web import audit

        self.audit = audit
        audit.clear()

    def test_record_and_read(self):
        self.audit.record("42", "вход в панель", "admin")
        entries = self.audit.recent()
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0].actor, "42")

    def test_newest_first(self):
        self.audit.record("1", "первое")
        self.audit.record("2", "второе")
        self.assertEqual(self.audit.recent()[0].action, "второе")


class TestBackup(unittest.TestCase):
    """Резервные копии: общий модуль для бота и панели."""

    def setUp(self):
        import tempfile

        from radar import backup as backup_module

        self.backup = backup_module
        self.tmp = tempfile.mkdtemp()
        self.saved = backup_module.DIRECTORY
        backup_module.DIRECTORY = os.path.join(self.tmp, "backups")

    def tearDown(self):
        import shutil

        self.backup.DIRECTORY = self.saved
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_empty_listing(self):
        self.assertEqual(self.backup.listing(), [])

    def test_summary_without_copies(self):
        self.assertIn("пока нет", self.backup.summary())

    def test_find_rejects_traversal(self):
        self.assertIsNone(self.backup.find("../../etc/passwd"))
        self.assertIsNone(self.backup.find(".hidden"))
        self.assertIsNone(self.backup.find(""))

    def test_find_rejects_foreign_names_and_symlinks(self):
        """Выдаём только свои архивы, не произвольные файлы и не симлинки."""
        path, _ = self.backup.create_sync("тест")
        self.assertEqual(self.backup.find(path.name), path)
        (self.backup.directory() / "secret.txt").write_text("x", encoding="utf-8")
        self.assertIsNone(self.backup.find("secret.txt"))
        self.assertIsNone(self.backup.find("radar-backup-6.0.4-20260101-000000.tar.gz"))
        if os.name != "nt":  # симлинки на Windows требуют привилегий
            link = self.backup.directory() / "radar-backup-6.0.4-20260101-000000.tar.gz"
            link.symlink_to(path)
            self.assertIsNone(self.backup.find(link.name))

    def test_create_makes_archive(self):
        path, error = self.backup.create_sync("тест")
        self.assertEqual(error, "")
        self.assertIsNotNone(path)
        self.assertTrue(path.exists())
        self.assertEqual(len(self.backup.listing()), 1)

    def test_archive_contains_manifest(self):
        import tarfile

        path, _error = self.backup.create_sync("тест")
        with tarfile.open(path) as bundle:
            self.assertIn("manifest.txt", bundle.getnames())

    def test_summary_lists_copies(self):
        self.backup.create_sync("тест")
        self.assertIn("radar-backup-", self.backup.summary())


class TestMenus(unittest.TestCase):
    """Структура меню: без дублей и с учётом флагов."""

    def setUp(self):
        from radar import features, keyboards

        self.keyboards = keyboards
        self.features = features
        features.apply({})

    def tearDown(self):
        self.features.apply({})

    def _callbacks(self, markup) -> list[str]:
        return [
            button.callback_data
            for row in markup.inline_keyboard
            for button in row
            if getattr(button, "callback_data", None)
        ]

    def test_manage_menu_has_single_ai_entry(self):
        """Раньше проверка ИИ открывалась из двух мест сразу."""
        calls = self._callbacks(self.keyboards.manage_menu("superadmin"))
        self.assertIn("ai:menu", calls)
        self.assertNotIn("bench:menu", calls)
        self.assertNotIn("prov:menu", calls)

    def test_manage_menu_no_duplicates(self):
        for role in ("moderator", "admin", "superadmin"):
            calls = self._callbacks(self.keyboards.manage_menu(role))
            self.assertEqual(len(calls), len(set(calls)), role)

    def test_manage_menu_scoped_by_role(self):
        moderator = set(self._callbacks(self.keyboards.manage_menu("moderator")))
        owner = set(self._callbacks(self.keyboards.manage_menu("superadmin")))
        self.assertNotIn("feat:list", moderator)
        self.assertIn("feat:list", owner)
        self.assertTrue(moderator < owner)

    def test_ai_menu_gathers_everything(self):
        calls = self._callbacks(self.keyboards.ai_menu())
        for expected in ("prov:menu", "bench:menu", "ai:models"):
            self.assertIn(expected, calls)

    def test_main_menu_has_invite_for_everyone(self):
        calls = self._callbacks(self.keyboards.main_menu("user"))
        self.assertIn("usr:invite", calls)

    def test_main_menu_no_duplicates(self):
        for role in ("user", "moderator", "admin", "superadmin"):
            calls = self._callbacks(self.keyboards.main_menu(role))
            self.assertEqual(len(calls), len(set(calls)), role)


class TestWeatherFormat(unittest.TestCase):
    """Переключатель вида сводки погоды."""

    def setUp(self):
        from radar import features, keyboards

        self.keyboards = keyboards
        self.features = features

    def tearDown(self):
        self.features.apply({})

    def _callbacks(self, markup) -> list[str]:
        return [
            button.callback_data
            for row in markup.inline_keyboard
            for button in row
            if getattr(button, "callback_data", None)
        ]

    def test_hidden_when_flag_off(self):
        self.features.apply({})
        calls = self._callbacks(self.keyboards.settings_menu({"settings": {}}))
        self.assertNotIn("set:wformat", calls)

    def test_shown_when_flag_on(self):
        self.features.apply({"weather_image": True})
        calls = self._callbacks(self.keyboards.settings_menu({"settings": {}}))
        self.assertIn("set:wformat", calls)

    def test_quiet_hours_shown_when_enabled(self):
        self.features.apply({"quiet_hours": True})
        calls = self._callbacks(self.keyboards.settings_menu({"settings": {}}))
        self.assertIn("set:quiet", calls)

    def test_format_menu_offers_both(self):
        calls = self._callbacks(self.keyboards.weather_format_menu())
        self.assertIn("set:wfmt:text", calls)
        self.assertIn("set:wfmt:image", calls)

    def test_not_shown_for_other_user(self):
        """Администратор правит чужие настройки — вид сводки выбирает сам владелец."""
        self.features.apply({"weather_image": True})
        calls = self._callbacks(
            self.keyboards.settings_menu({"settings": {}}, target="42")
        )
        self.assertNotIn("set:wformat", calls)


if __name__ == "__main__":
    unittest.main(verbosity=2)
