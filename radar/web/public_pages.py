"""Публичные страницы сервиса: Privacy, Terms, Support, Pricing.

Все страницы рендерятся без авторизации. Контент адаптирован из шаблонов telegra.ph
с данными проекта Radar.
"""

# --------------------------------------------------------------------------
# Система «Радар» — мониторинг городских угроз и аварий ЖКХ
# Автор: SecretHero · https://github.com/Chistovik92/radar
# Лицензия: GPL-3.0
# --------------------------------------------------------------------------

from __future__ import annotations

from .. import __version__ as VERSION

# PAGE_STYLE local

# Адрес сайта не вшит в код: хост может меняться, а документы обязанны
# ссылаться на тот же адрес, на котором их смотрит проверка платёжной
# системы. Берем WEB_PUBLIC_URL из .env (тот же источник, что и лендинг
# для Telegram Login Widget); SHORT_BASE_URL — запасной вариант на случай
# установки без публичной панели. Host из запроса не используем: он
# клиентский и позволяет подменить адрес авторизации.
from .. import secrets as _secrets


def site_display() -> str:
    """Домен сайта для текста документов, без схемы и завершающего слэша."""
    url = (_secrets.get("WEB_PUBLIC_URL") or "").strip()
    url = url or (_secrets.get("SHORT_BASE_URL") or "").strip()
    url = url.rstrip("/")
    if "://" in url:
        url = url.split("://", 1)[1]
    return url.split("/")[0]


def site_link() -> str:
    """Тот же адрес в виде ссылки на главную страницу."""
    domain = site_display()
    return f'<a href="/">{domain}</a>' if domain else '<a href="/">Сервис</a>'

# Общие стили для публичных страниц (оформление лендинга, 6.1.12).
# Палитра и каркас повторяют landing/src/styles.css + PageLayout; страницы
# остаются полностью серверными и с 6.1.14 служат резервным вариантом
# документов: текст доступен без JavaScript.
PUBLIC_STYLE = """
/* ============================================================
   PUBLIC PAGES (Privacy, Terms, Support, Pricing) — стиль лендинга
   ============================================================ */
:root {
  --bg: #05070a; --bg-soft: #090d12; --surface: #0d1218; --surface-raised: #121923;
  --text: #eef2f5; --muted: #8f9aa7;
  --line: rgba(182, 198, 214, 0.16); --line-strong: rgba(182, 198, 214, 0.3);
  --link: #63d5df; --accent: #f5a623; --accent-soft: #ffd58a; --cyan: #63d5df;
  --ok: #5ed49a; --radius: 6px;
  color-scheme: dark;
}
* { box-sizing: border-box; }
html { scroll-behavior: smooth; background: var(--bg); }
body.landing-doc { margin: 0; background: var(--bg); color: var(--text);
  font: 15px/1.7 "Segoe UI", "Arial Nova", Arial, sans-serif; -webkit-font-smoothing: antialiased; }
a { color: inherit; text-decoration: none; }
::selection { color: #05070a; background: var(--accent); }
:focus-visible { outline: 2px solid var(--accent); outline-offset: 4px; }

/* --- шапка лендинга ---------------------------------------------------- */
.page-header { background: var(--surface-raised); border-bottom: 1px solid var(--line);
  z-index: 100; padding: 16px 0; position: sticky; top: 0; }
.page-nav { justify-content: space-between; align-items: center; gap: 40px;
  max-width: 1200px; margin: 0 auto; padding: 0 24px; display: flex; }
.logo-link { color: var(--text); white-space: nowrap; align-items: center; gap: 10px;
  font-size: 16px; font-weight: 600; letter-spacing: 0.08em; display: flex; }
.logo-mark { display: grid; place-items: center; width: 30px; height: 30px;
  color: var(--accent); border: 1px solid var(--line-strong); border-radius: 50%; font-size: 18px; }
.page-nav-meta { justify-items: start; gap: 4px; margin-left: 16px; margin-right: auto; display: grid; }
.clearance-badge { display: inline-flex; align-items: center; gap: 6px; min-height: 26px;
  padding: 3px 9px; border: 1px solid color-mix(in srgb, var(--cyan) 38%, transparent);
  border-radius: 3px; color: #b7e2e7; background: rgba(12, 22, 28, 0.72);
  font: 9px/1.25 Consolas, monospace; letter-spacing: 0.08em; white-space: nowrap; }
.clearance-badge small { color: var(--muted); font-size: 8px; letter-spacing: 0.04em;
  padding-left: 6px; border-left: 1px solid var(--line); }
.nav-meta-line { color: var(--muted); letter-spacing: 0.08em; font: 8px/1.3 Consolas, monospace; }
.nav-links { flex: 1; justify-content: flex-end; align-items: center; gap: 24px; display: flex; flex-wrap: wrap; }
.nav-links a { color: var(--muted); font-size: 12px; transition: color 160ms ease; }
.nav-links a:hover { color: var(--accent); }

/* --- содержимое -------------------------------------------------------- */
.page-content { flex: 1; max-width: 1200px; margin: 0 auto; padding: 60px 24px; width: 100%; }
.doc-page { max-width: 900px; margin: 0 auto; }
.page-title { margin-bottom: 48px; }
.update-date { color: var(--muted); font-size: 12px; margin-bottom: 8px;
  text-transform: uppercase; letter-spacing: 0.05em; }
.page-title h1 { font-size: 48px; font-weight: 600; letter-spacing: -0.02em;
  margin: 12px 0 16px; line-height: 1.2; }
.page-subtitle { font-size: 18px; color: var(--muted); margin: 0; line-height: 1.6; }
.doc-intro { background: var(--surface-raised); border: 1px solid var(--line);
  border-radius: var(--radius); padding: 24px; margin-bottom: 48px; font-size: 14px; line-height: 1.8; }
.doc-intro p { margin: 12px 0; color: var(--muted); }
.doc-intro strong { color: var(--text); }
.doc-intro a, .public-content a { color: var(--accent); text-decoration: none; }
.doc-intro a:hover, .public-content a:hover { text-decoration: underline; }
.doc-banner { display: flex; align-items: flex-start; gap: 12px; padding: 14px 18px;
  border-left: 3px solid var(--accent); background: var(--surface);
  border-radius: 0 4px 4px 0; color: var(--muted); font-size: 13px; line-height: 1.7; }
.doc-banner strong { color: var(--accent-soft); }
.doc-section { margin-bottom: 48px; }
.doc-section h2 { font-size: 24px; font-weight: 600; margin: 0 0 16px;
  color: var(--text); border-bottom: 1px solid var(--line); padding-bottom: 12px; }
.doc-section h3 { font-size: 16px; font-weight: 600; margin: 20px 0 8px; color: var(--text); }
.public-content { line-height: 1.8; color: var(--text); }
.public-content p { font-size: 14px; color: var(--muted); line-height: 1.8; margin: 0 0 12px; }
.public-content ul, .public-content ol { list-style: none; padding: 0; margin: 0 0 16px; }
.public-content li { font-size: 14px; color: var(--muted); line-height: 1.8;
  margin-bottom: 8px; padding-left: 24px; position: relative; }
.public-content ul li::before { content: "→"; position: absolute; left: 0; color: var(--accent); }
.public-content ol { counter-reset: doc; }
.public-content ol li { padding-left: 28px; counter-increment: doc; }
.public-content ol li::before { content: counter(doc) "."; position: absolute; left: 0; color: var(--accent); }
.public-content code { background: var(--surface-raised); border: 1px solid var(--line);
  padding: 2px 6px; border-radius: 3px; font-family: Consolas, monospace;
  font-size: 12px; color: var(--accent); }
.public-content pre { background: var(--surface-raised); border: 1px solid var(--line);
  border-radius: 10px; padding: 16px; overflow-x: auto; margin: 16px 0; }
.public-content pre code { background: none; padding: 0; color: var(--text); }
.public-content blockquote { border-left: 3px solid var(--accent); padding-left: 16px;
  margin: 16px 0; color: var(--muted); font-style: italic; }
.public-content table { width: 100%; border-collapse: collapse; margin: 24px 0; font-size: 14px; }
.public-content th, .public-content td { border: 1px solid var(--line);
  padding: 12px 16px; text-align: left; }
.public-content th { background: var(--surface-raised); font-weight: 700; color: var(--text); }
.public-content tr:nth-child(even) td { background: var(--surface); }
.public-content strong { color: var(--text); }

/* --- подвал лендинга --------------------------------------------------- */
.page-footer { background: var(--surface); border-top: 1px solid var(--line); padding: 60px 24px; }
.footer-columns { display: grid; grid-template-columns: repeat(auto-fit, minmax(190px, 1fr));
  gap: 40px; max-width: 1200px; margin: 0 auto 40px; font-size: 13px; }
.footer-columns > div strong { display: block; margin-bottom: 12px; color: var(--text);
  font-size: 12px; font-weight: 600; text-transform: uppercase; letter-spacing: 0.05em; }
.footer-columns a { display: block; margin-bottom: 8px; color: var(--muted); transition: color 0.2s; }
.footer-columns a:hover { color: var(--accent); }
.footer-columns p { margin: 6px 0; color: var(--muted); line-height: 1.6; }
.footer-intelligence p { letter-spacing: 0.04em; font: 9px/1.55 Consolas, monospace; }
.footer-bottom { display: flex; justify-content: center; align-items: center;
  padding-top: 24px; border-top: 1px solid var(--line); font-size: 12px;
  color: var(--muted); text-align: center; gap: 6px; flex-wrap: wrap; }
.footer-bottom a { color: var(--accent); }
.footer-bottom a:hover { text-decoration: underline; }
.footer-branch-tag { color: var(--muted); letter-spacing: 0.08em; font: 9px Consolas, monospace; }

/* --- карточки вспомогательных страниц ---------------------------------- */
.pricing-grid, .contact-grid { display: grid;
  grid-template-columns: repeat(auto-fit, minmax(260px, 1fr)); gap: 20px; margin: 24px 0; }
.pricing-card, .contact-card { background: var(--surface-raised); border: 1px solid var(--line);
  border-radius: var(--radius); padding: 24px; display: flex; flex-direction: column; gap: 10px; }
.pricing-card.popular, .contact-card:hover { border-color: var(--accent); }
.pricing-name, .contact-title { font-size: 17px; font-weight: 600; color: var(--text); margin: 0; }
.pricing-price { font-size: 32px; font-weight: 700; color: var(--text); }
.pricing-period, .contact-desc { color: var(--muted); font-size: 13px; margin: 0; flex: 1; }
.pricing-features { list-style: none; padding: 0; margin: 0; }
.pricing-features li { font-size: 13px; color: var(--muted); padding-left: 20px; position: relative; }
.pricing-features li::before { content: "✓"; color: var(--ok); position: absolute; left: 0; }
.pricing-btn, .contact-link { display: inline-block; text-align: center; padding: 10px 20px;
  border-radius: 999px; border: 1px solid var(--line); background: var(--surface);
  color: var(--text); font-size: 13px; font-weight: 600; }
.pricing-btn-primary { background: var(--accent); color: #161006; border-color: var(--accent); }
.pricing-btn:hover, .contact-link:hover { border-color: var(--accent); color: var(--accent); text-decoration: none; }
.contact-icon { font-size: 30px; line-height: 1; }
.pricing-note { margin-top: 24px; padding-top: 24px; border-top: 1px solid var(--line);
  color: var(--muted); font-size: 13px; }
.last-updated { display: none; }

/* --- доступность и узкие экраны ---------------------------------------- */
@media (max-width: 900px) {
  .page-nav { gap: 16px; flex-wrap: wrap; }
  .page-nav-meta { display: none; }
  .nav-links { gap: 14px; }
  .page-title h1 { font-size: 34px; }
  .page-content { padding: 40px 20px; }
  .footer-bottom { flex-direction: column; align-items: flex-start; }
}
@media (prefers-reduced-motion: reduce) {
  *, *::before, *::after { animation-duration: 0.01ms !important;
    animation-iteration-count: 1 !important; transition-duration: 0.01ms !important;
    scroll-behavior: auto !important; }
}
"""

# Базовый шаблон страницы: каркас PageLayout лендинга, но без JavaScript.
# С 6.1.14 /privacy и /terms отдают SPA-лендинг; этот HTML остаётся
# резервным вариантом (?fallback=1) для модерации платёжной системы.
PAGE_TEMPLATE = """<!DOCTYPE html>
<html lang="ru">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
  <meta name="theme-color" content="#05070a">
  <title>{title} — Радар v{VERSION}</title>
  <style>{PAGE_STYLE}{PUBLIC_STYLE}</style>
</head>
<body class="landing-doc">
  <div class="page-layout">
    <header class="page-header">
      <nav class="page-nav">
        <a href="/" class="logo-link" aria-label="Радар — Щ.И.Т. / Отдел городской разведки">
          <span class="logo-mark" aria-hidden="true">◎</span>
          <span>РАДАР</span>
        </a>
        <div class="page-nav-meta">
          <span class="clearance-badge">
            ◈ SHIELD CLEARANCE LEVEL 3
            <small>АНАЛИТИК · ДОПУСК К СВОДКАМ</small>
          </span>
          <span class="nav-meta-line">ХЕЛИКЕРЬЕР // СТАТУС ПОЛЁТА: ОРБИТА ПОДТВЕРЖДЕНА</span>
        </div>
        <div class="nav-links">
          <a href="/">Лендинг</a>
          <a href="/downloads">Загрузки</a>
          <a href="/projects">Проекты</a>
          <a href="/pricing">Тарифы</a>
          <a href="/support">Поддержка</a>
          <a href="/privacy">Политика</a>
          <a href="/terms">Соглашение</a>
          <a href="/login">Вход</a>
        </div>
      </nav>
    </header>

    <main class="page-content">
      <article class="doc-page">
        <header class="page-title">
          <p class="update-date">ДОКУМЕНТ Щ.И.Т. · ОБНОВЛЕНО: НОЯБРЬ 2026 · ВЕРСИЯ v{VERSION}</p>
          <h1>{title}</h1>
          <p class="page-subtitle">{subtitle}</p>
        </header>
        <div class="doc-banner"><span aria-hidden="true">◆</span><div><strong>ДОКУМЕНТ ДЛЯ ВСЕХ АГЕНТОВ.</strong> Текст доступен без авторизации и без JavaScript; актуальная редакция всегда публикуется на этой странице.</div></div>
        <div class="public-content" style="margin-top:48px">
{content}
        </div>
      </article>
    </main>

    <footer class="page-footer">
      <div class="footer-columns">
        <div>
          <strong>Проект</strong>
          <a href="https://github.com/Chistovik92/radar">GitHub репозиторий</a>
          <a href="https://github.com/Chistovik92/radar/releases">Релизы</a>
        </div>
        <div>
          <strong>Документы</strong>
          <a href="/privacy">Политика конфиденциальности</a>
          <a href="/terms">Пользовательское соглашение</a>
          <a href="/support">Поддержка</a>
          <a href="/pricing">Тарифы и цены</a>
        </div>
        <div>
          <strong>Приложения</strong>
          <a href="/downloads">Загрузки</a>
          <a href="/projects">Наши проекты</a>
          <a href="https://github.com/Chistovik92/HydraVPN">HydraVPN</a>
          <a href="https://github.com/Chistovik92/HydraVPNforRouters">HydraVPN for Routers</a>
        </div>
        <div>
          <strong>Бот и каналы</strong>
          <a href="https://t.me/SecretHeroBot">@SecretHeroBot</a>
          <a href="https://t.me/SecretHeroSupport">Поддержка (@SecretHeroSupport)</a>
        </div>
        <div>
          <strong>Технически</strong>
          <p>Python 3.11+ · aiohttp · aiogram</p>
          <p>SQLite / PostgreSQL (asyncpg)</p>
          <p>Docker · Caddy · systemd</p>
          <p>ARM (RK3318) / x64</p>
        </div>
        <div class="footer-intelligence">
          <strong>Архив веток</strong>
          <p>ВАРИАНТ РАДАРА #{VERSION} · MULTIVERSE BRANCH</p>
          <p>TVA / АРХИВ ВЕТОК · КВАДЖЕТ-КАНАЛ</p>
          <p>ПРОЕКТ: ИНСАЙТ · ХЕЛИКЕРЬЕР // СТАТУС ПОЛЁТА</p>
        </div>
      </div>
      <div class="footer-bottom">
        <span>Радар v{VERSION} · <a href="https://github.com/Chistovik92/radar/blob/main/LICENSE">GPL-3.0</a> · Автор: <a href="https://github.com/Chistovik92">SecretHero</a> · mekbuda</span>
        <span class="footer-branch-tag">Щ.И.Т. / RADAR INTELLIGENCE DIVISION · ВАРИАНТ #{VERSION}</span>
      </div>
    </footer>
  </div>
</body>
</html>"""


# ============================================================
# POLICY — Политика конфиденциальности
# ============================================================

PRIVACY_CONTENT = """
<div class="doc-intro">
<p><strong>Проект:</strong> «Радар» — бот <a href="https://t.me/SecretHeroBot" target="_blank" rel="noopener">@SecretHeroBot</a> и веб-панель {SITE_LINK} (далее — «Сервис») для мониторинга городских угроз и аварий ЖКХ.</p>
<p><strong>Автор:</strong> SecretHero<br><strong>Версия:</strong> {VERSION} (ноябрь 2026)</p>
</div>

<div class="doc-section"><h2>1. Общие положения</h2>
<p>1.1. Настоящая Политика конфиденциальности (далее — «Политика») регулирует порядок обработки и защиты информации, которую Пользователь передаёт при использовании Сервиса.</p>
<p>1.2. Используя Сервис, Пользователь подтверждает своё согласие с условиями Политики. Если Пользователь не согласен с условиями — он обязан прекратить использование Сервиса.</p>
</div>

<div class="doc-section"><h2>2. Сбор информации</h2>
<p>2.1. Сервис может собирать следующие типы данных:</p>
<ul>
  <li><strong>идентификаторы аккаунта</strong> — Telegram ID (уникальный числовой идентификатор пользователя), никнейм, логин;</li>
  <li><strong>техническую информацию</strong> — IP-адрес и User-Agent при входе в веб-панель (для защиты от перебора паролей), время запросов;</li>
  <li><strong>историю взаимодействий с Сервисом</strong> — добавленные локации (город, улица, дом), настройки уведомлений, история оповещений.</li>
</ul>
<p>2.2. Сервис не требует от Пользователя предоставления паспортных данных, документов, фотографий или другой личной информации, кроме минимально необходимой для работы.</p>
<p>2.3. Техническая информация при входе в веб-панель хранится только в памяти процесса и не записывается в базу данных. Никаких tracking-куки, пикселей и сторонней аналитики (Google Analytics, Яндекс.Метрика и аналоги) Сервис не использует.</p>
</div>

<div class="doc-section"><h2>3. Использование информации</h2>
<p>3.1. Сервис может использовать полученную информацию исключительно для:</p>
<ul>
  <li><strong>обеспечения работы функционала</strong> — сопоставление входящих событий (МЧС, ЖКХ, БПЛА, погода) с локациями Пользователя и отправка релевантных оповещений, работа веб-панели и управление подписками;</li>
  <li><strong>связи с Пользователем</strong> — в том числе для уведомлений и поддержки;</li>
  <li><strong>анализа и улучшения работы Сервиса</strong> — модерация источников и пользователей.</li>
</ul>
</div>

<div class="doc-section"><h2>4. Передача информации третьим лицам</h2>
<p>4.1. Администрация не передаёт полученные данные третьим лицам, за исключением случаев:</p>
<ul>
  <li>если это требуется по закону;</li>
  <li>если это необходимо для исполнения обязательств перед Пользователем — например, при работе с платёжными системами (обрабатываются сумма, описание товара и идентификатор заказа);</li>
  <li>если Пользователь сам дал на это согласие.</li>
</ul>
<p>4.2. Для работы отдельных функций Сервис обращается к сторонним сервисам: Telegram (доставка оповещений, веб-виджеты, платежи через Telegram Stars), Open-Meteo (прогноз погоды по координатам), Google Gemini (извлечение структурированных событий из публичных постов). В эти сервисы передаётся только минимально необходимое: координаты или текст публикации, без персональных идентификаторов Пользователя.</p>
</div>

<div class="doc-section"><h2>5. Хранение и защита данных</h2>
<p>5.1. Данные хранятся в течение срока, необходимого для достижения целей обработки:</p>
<ul>
  <li>локации и настройки — до удаления аккаунта Пользователем;</li>
  <li>история оповещений — последние 500 сообщений на Пользователя (ротация);</li>
  <li>логи авторизации в панели — в памяти, очищаются при перезапуске;</li>
  <li>данные подписок и доступов — до истечения срока плюс 30 дней для поддержки.</li>
</ul>
<p>5.2. Администрация принимает разумные меры для защиты данных (основная БД — SQLite или PostgreSQL на стороне Пользователя, бэкапы в зашифрованном виде, сессии веб-панели с флагом <code>HttpOnly; Secure; SameSite=Lax</code>, вход без хранения паролей — через Telegram Login Widget), но не гарантирует абсолютную безопасность информации при передаче через интернет.</p>
</div>

<div class="doc-section"><h2>6. Отказ от ответственности</h2>
<p>6.1. Пользователь понимает и соглашается, что передача информации через интернет всегда сопряжена с рисками.</p>
<p>6.2. Администрация не несёт ответственности за утрату, кражу или раскрытие данных, если это произошло по вине третьих лиц или самого Пользователя.</p>
</div>

<div class="doc-section"><h2>7. Изменения в Политике</h2>
<p>7.1. Администрация вправе изменять условия Политики без предварительного уведомления.</p>
<p>7.2. Продолжение использования Сервиса после внесения изменений означает согласие Пользователя с новой редакцией Политики.</p>
<p>По вопросам конфиденциальности и управления своими данными (удаление аккаунта, экспорт данных, отказ от оповещений) Пользователь может обратиться в службу поддержки: <a href="https://t.me/SecretHeroSupportBot" target="_blank" rel="noopener">@SecretHeroSupportBot</a> или по email <a href="mailto:admin@hydravpsvpn.ru">admin@hydravpsvpn.ru</a>.</p>
</div>
"""


# ============================================================
# TERMS — Пользовательское соглашение
# ============================================================

TERMS_CONTENT = """
<div class="doc-intro">
<p><strong>Проект:</strong> «Радар» — бот <a href="https://t.me/SecretHeroBot" target="_blank" rel="noopener">@SecretHeroBot</a> и веб-панель {SITE_LINK} (далее — «Сервис»).<br>
<strong>Автор:</strong> SecretHero<br>
<strong>Версия:</strong> {VERSION} (ноябрь 2026)</p>
</div>

<div class="doc-section"><h2>1. Общие положения</h2>
<p>1.1. Настоящее Пользовательское соглашение (далее — «Соглашение») регулирует порядок использования онлайн-сервиса «Радар» — бота <a href="https://t.me/SecretHeroBot" target="_blank" rel="noopener">@SecretHeroBot</a> и веб-панели {SITE_LINK} (далее — «Сервис»), предоставляемого Администрацией.</p>
<p>1.2. Используя Сервис, включая запуск бота, ввод команды /start, регистрацию, оплату услуг или получение доступа к материалам, Пользователь подтверждает, что полностью ознакомился с условиями настоящего Соглашения и принимает их в полном объёме.</p>
<p>1.3. В случае несогласия с условиями Соглашения Пользователь обязан прекратить использование Сервиса.</p>
</div>

<div class="doc-section"><h2>2. Характер услуг и цифровых товаров</h2>
<p>2.1. Сервис предоставляет цифровые товары и услуги нематериального характера, включая, но не ограничиваясь: оповещения об угрозах и авариях ЖКХ, информационные материалы, новостные подборки, аналитические сводки, проверку ссылок, доступ к VPN, аренду приватного сервера и сервисные услуги.</p>
<p>2.2. Материалы, предоставляемые через Сервис, могут включать:</p>
<ul>
  <li>информацию из открытых источников;</li>
  <li>авторские материалы Администрации и/или третьих лиц;</li>
  <li>аналитические обзоры, подборки, рекомендации, структурированные данные.</li>
</ul>
<p>2.3. Пользователь осознаёт и соглашается, что ценность цифровых товаров и услуг Сервиса заключается в систематизации, анализе, форме подачи, сопровождении, поддержке и обновлениях, а не в эксклюзивности отдельных фрагментов информации.</p>
<p>2.4. Сервис не заявляет и не гарантирует уникальность, исключительность или недоступность отдельных элементов материалов вне Сервиса.</p>
</div>

<div class="doc-section"><h2>3. Отказ от гарантий и ответственности</h2>
<p>3.1. Сервис предоставляется на условиях «AS IS» («как есть»).</p>
<p>3.2. Администрация не гарантирует:</p>
<ul>
  <li>соответствие Сервиса ожиданиям Пользователя;</li>
  <li>достижение каких-либо финансовых, коммерческих, профессиональных или иных результатов;</li>
  <li>бесперебойную и безошибочную работу Сервиса.</li>
</ul>
<p>3.3. Администрация не несёт ответственности за:</p>
<ul>
  <li>любые прямые или косвенные убытки, включая упущенную выгоду;</li>
  <li>последствия применения Пользователем полученных материалов;</li>
  <li>действия или бездействие третьих лиц;</li>
  <li>временные технические сбои и ограничения доступа.</li>
</ul>
<p>3.4. Все решения о применении материалов, рекомендаций и услуг принимаются Пользователем самостоятельно и на его риск. Сервис не заменяет официальные каналы оповещения (МЧС, администрация, сирены, СМС-рассылки).</p>
</div>

<div class="doc-section"><h2>4. Законность использования</h2>
<p>4.1. Сервис не предназначен для поощрения, организации или содействия противоправной деятельности.</p>
<p>4.2. Пользователь обязуется использовать Сервис исключительно в рамках применимого законодательства и правил третьих сторон.</p>
<p>4.3. Ответственность за законность использования материалов и услуг Сервиса полностью возлагается на Пользователя.</p>
</div>

<div class="doc-section"><h2>5. Интеллектуальная собственность</h2>
<p>5.1. Все материалы, размещённые в Сервисе, охраняются законодательством об интеллектуальной собственности.</p>
<p>5.2. Пользователю запрещается копировать, распространять, перепродавать, передавать третьим лицам или иным образом использовать материалы Сервиса без разрешения правообладателя.</p>
<p>5.3. Нарушение прав интеллектуальной собственности может повлечь ограничение доступа к Сервису без компенсации.</p>
</div>

<div class="doc-section"><h2>6. Ограничение доступа</h2>
<p>6.1. Администрация вправе приостановить или ограничить доступ Пользователя к Сервису в случае:</p>
<ul>
  <li>нарушения условий настоящего Соглашения;</li>
  <li>выявления злоупотреблений;</li>
  <li>требований законодательства или платёжных провайдеров.</li>
</ul>
<p>6.2. Ограничение доступа не освобождает Пользователя от обязательств, возникших ранее.</p>
<p>6.3. Администрация оставляет за собой право отказывать в обслуживании Пользователям, чьи действия могут создавать повышенные риски для Сервиса, платёжных провайдеров или третьих лиц.</p>
</div>

<div class="doc-section"><h2>7. Платежи и возвраты</h2>
<p>7.1. Оплата услуг и цифровых товаров производится на условиях, указанных в Сервисе до момента оплаты.</p>
<p>7.2. В связи с нематериальным характером цифровых товаров и услуг, возврат денежных средств после предоставления доступа не осуществляется, за исключением случаев, указанных ниже.</p>
<p>7.3. Возврат средств возможен только если:</p>
<ul>
  <li>услуга не была оказана по технической вине Сервиса;</li>
  <li>доступ к цифровому товару фактически не был предоставлен.</li>
</ul>
<p>7.4. Для рассмотрения вопроса о возврате Пользователь обязан обратиться в службу поддержки в течение 24 часов с момента оплаты.</p>
<p>7.5. Решение о возврате принимается Администрацией индивидуально.</p>
<p>7.6. Пользователь подтверждает, что обязуется не инициировать возврат платежа (chargeback) через платёжные системы без предварительного обращения в службу поддержки Сервиса.</p>
</div>

<div class="doc-section"><h2>8. Конфиденциальность</h2>
<p>8.1. Администрация может собирать минимально необходимые технические данные для обеспечения работы Сервиса.</p>
<p>8.2. Администрация принимает разумные меры для защиты данных, однако не гарантирует абсолютную безопасность передаваемой информации.</p>
</div>

<div class="doc-section"><h2>9. Изменение условий</h2>
<p>9.1. Администрация вправе вносить изменения в настоящее Соглашение.</p>
<p>9.2. Актуальная версия Соглашения публикуется в Сервисе.</p>
<p>9.3. Продолжение использования Сервиса означает согласие Пользователя с обновлёнными условиями.</p>
</div>

<div class="doc-section"><h2>10. Контактная информация</h2>
<p>10.1. По всем вопросам Пользователь может обратиться в службу поддержки через <a href="https://t.me/SecretHeroSupportBot" target="_blank" rel="noopener">@SecretHeroSupportBot</a> (тикет-бот) или по email <a href="mailto:admin@hydravpsvpn.ru">admin@hydravpsvpn.ru</a>.</p>
</div>

<div class="doc-section"><p><strong>Используя Сервис (в том числе запуская бота и/или вводя команду /start), Пользователь подтверждает, что ознакомлен с настоящим Соглашением и принимает его условия в полном объёме.</strong></p></div>
"""


# ============================================================
# SUPPORT — Поддержка
# ============================================================

SUPPORT_CONTENT = """
<p><strong>Радар v{VERSION}</strong> — бот мониторинга городских угроз и аварий ЖКХ.<br>
Мы отвечаем на вопросы по установке, настройке, оплате, багам и предложениям.</p>

<h2>Каналы поддержки</h2>
<div class="contact-grid">
  <article class="contact-card">
    <div class="contact-icon">🎫</div>
    <h3 class="contact-title">Тикет-бот (рекомендуется)</h3>
    <p class="contact-desc">Создайте тикет — получите номер, статус и ответ в личку. История сохраняется.</p>
    <a href="https://t.me/SecretHeroSupportBot" target="_blank" rel="noopener" class="contact-link">Открыть @SecretHeroSupportBot</a>
  </article>
  <article class="contact-card">
    <div class="contact-icon">👤</div>
    <h3 class="contact-title">Прямой контакт автора</h3>
    <p class="contact-desc">Для срочных вопросов, безопасности, партнёрства. Отвечаю в рабочее время.</p>
    <a href="https://t.me/SecretHeroSupport" target="_blank" rel="noopener" class="contact-link">Написать @SecretHeroSupport</a>
  </article>
  <article class="contact-card">
    <div class="contact-icon">📧</div>
    <h3 class="contact-title">Email</h3>
    <p class="contact-desc">Для официальных обращений, договоров, претензий, GDPR-запросов.</p>
    <a href="mailto:admin@hydravpsvpn.ru" class="contact-link">admin@hydravpsvpn.ru</a>
  </article>
</div>

<h2>SLA — время ответа</h2>
<ul>
  <li><strong>Рабочее время:</strong> пн–пт 09:00–20:00 (МСК).</li>
  <li><strong>Первичный ответ:</strong> до 4 часов в рабочее время, до 24 часов — в нерабочее.</li>
  <li><strong>Решение типовых вопросов:</strong> 1–2 рабочих дня.</li>
  <li><strong>Сложные баги / установка:</strong> до 5 рабочих дней.</li>
</ul>

<h2>Что ускорит помощь</h2>
<ol>
  <li>Версия бота/панели (<code>/version</code> в боте или футер панели).</li>
  <li>Способ установки: Docker (install.sh) / Docker Compose / ручная.</li>
  <li>ОС и архитектура сервера (ARM / x64).</li>
  <li>Логи: <code>docker logs radar_container --tail 100</code> или <code>journalctl -u radar -n 100</code>.</li>
  <li>Скриншот ошибки или полный текст traceback.</li>
  <li>Что уже пробовали исправить.</li>
</ol>

<h2>Частые вопросы (FAQ)</h2>
<h3>Бот не присылает оповещения</h3>
<p>Проверьте: локации добавлены верно (город/улица/дом)? Включены ли нужные категории в настройках? Не включены ли «тихие часы»? Бот не заблокирован? Источники в городе настроены админом (команда <code>/sources</code> в панели)?</p>

<h3>Погода не работает / «нет координат»</h3>
<p>Удалите локацию и добавьте заново — координаты определяются при добавлении. Если город не находится — напишите в поддержку, добавим в геокодер.</p>

<h3>Как купить подписку / арендовать сервер</h3>
<p>В боте: Меню → Подписки / Сервер → выбрать тариф → оплатить Stars или через платёжную систему. Доступ придёт автоматически.</p>

<h3>Хочу установить у себя (self-hosted)</h3>
<p>Требования: Docker, Docker Compose, порт 80/443, домен (для HTTPS и TG Login Widget).</p>
<p>По вопросам установки и настройки обращайтесь к администрации: <a href="https://t.me/SecretHeroSupportBot" target="_blank" rel="noopener">@SecretHeroSupportBot</a> (тикет-бот) или по email <a href="mailto:admin@hydravpsvpn.ru">admin@hydravpsvpn.ru</a>.</p>

<h2>Как отправить обращение</h2>
<p>Откройте <a href="https://t.me/SecretHeroSupportBot" target="_blank" rel="noopener">тикет-бота</a> и опишите вопрос там — он создаст обращение и покажет его номер. Если бот недоступен, напишите <a href="https://t.me/SecretHeroSupport" target="_blank" rel="noopener">@SecretHeroSupport</a>.</p>
"""


# ============================================================
# PRICING — Тарифы и цены
# ============================================================

PRICING_CONTENT = """
<p><strong>Радар v{VERSION}</strong> — честные цены, без скрытых платежей. Все оповещения об угрозах — <strong>бесплатно навсегда</strong>.</p>
<p>Подписка на подборки оплачивается через Telegram Stars. Способы оплаты аренды приватного сервера и итоговая сумма показываются в боте до подтверждения заказа.</p>

<div class="pricing-grid">
  <article class="pricing-card">
    <div class="pricing-name">🛡 Оповещения об угрозах</div>
    <div class="pricing-price">0 ₽</div>
    <div class="pricing-period">бесплатно навсегда</div>
    <ul class="pricing-features">
      <li>БПЛА / ракетная опасность / воздушная тревога / отбой</li>
      <li>МЧС: ЧС, штормовые предупреждения, эвакуация</li>
      <li>ЖКХ: вода, свет, газ, отопление — адресно</li>
      <li>Базовая погода (текст): текущая, 8 ч, 3 дня</li>
      <li>Проверка ссылок — 200/сутки</li>
      <li>ИИ-ассистент — базовый лимит</li>
      <li>Без рекламы, без трекинга</li>
    </ul>
    <a href="https://t.me/SecretHeroBot" target="_blank" rel="noopener" class="pricing-btn pricing-btn-primary">Запустить бота</a>
  </article>

  {DIGEST_PLAN_CARDS}

  <article class="pricing-card">
    <div class="pricing-name">🔐 Аренда приватного сервера</div>
    <div class="pricing-price">Тарифы в боте</div>
    <div class="pricing-period">срок и цена до оплаты</div>
    <ul class="pricing-features">
      <li>Аренда приватного сервера</li>
      <li>Срок, трафик и число устройств зависят от тарифа</li>
      <li>Управление заказом в боте</li>
    </ul>
    <a href="https://t.me/SecretHeroBot" target="_blank" rel="noopener" class="pricing-btn pricing-btn-ghost">Узнать тарифы в боте</a>
  </article>
</div>

<div class="pricing-note">
  <p><strong>Важные замечания:</strong></p>
  <ul>
    <li>Цены подписки указаны в Telegram Stars (⭐); стоимость аренды сервера показывается в выбранном тарифе.</li>
    <li>Приватный сервер предоставляется для законного использования по назначению.</li>
    <li>Подписка на подборки оплачивается Stars; доступные способы оплаты аренды зависят от настроек бота.</li>
    <li>Возврат средств: заявка в поддержку в течение 14 дней, если сервис не предоставлен.</li>
    <li>Сам-хостинг (установка на свой сервер) — полностью бесплатно, код открыт (GPL-3.0).</li>
  </ul>
</div>

<h2>Сравнение: бесплатно vs подписка</h2>
<table>
  <thead>
    <tr><th>Функция</th><th>Бесплатно</th><th>Подписка (Stars)</th></tr>
  </thead>
  <tbody>
    <tr><td>Тревоги БПЛА / МЧС / ЖКХ</td><td>✅ Полностью</td><td>✅ Полностью</td></tr>
    <tr><td>Погода (текст)</td><td>✅ Текущая, 8ч, 3 дня</td><td>✅ + картинка, вектор ветра, луна</td></tr>
    <tr><td>Новостные подборки</td><td>❌</td><td>✅ 18 тем, ИИ-сводки, расписание</td></tr>
    <tr><td>Проверка ссылок</td><td>200/сутки</td><td>Без лимита</td></tr>
    <tr><td>ИИ-ассистент</td><td>Базовый лимит</td><td>Расширенный лимит</td></tr>
    <tr><td>Аренда приватного сервера</td><td>❌</td><td>Отдельно (₽)</td></tr>
  </tbody>
</table>

<h2>Как оплатить</h2>
<ol>
  <li>Откройте бота: <a href="https://t.me/SecretHeroBot" target="_blank" rel="noopener">@SecretHeroBot</a></li>
  <li>Меню → «Подписки» или «Сервер»</li>
  <li>Выберите тариф и один из доступных способов оплаты</li>
  <li>Доступ активируется автоматически</li>
</ol>

<p style="text-align:center; margin-top:32px; color:var(--muted);">
  Вопросы по оплате? <a href="/support">Напишите в поддержку</a>
</p>
"""


def _with_plans(content: str) -> str:
    """Публичные цены берутся из того же списка, что и счета в боте."""
    from ..digest import TOPICS
    from ..handlers.digest import _plans

    plans = _plans()
    rows = "".join(
        f'<tr><td>Новостные подборки — {days} дней</td>'
        f'<td>{stars} ⭐</td><td>{len(TOPICS)} тематик, ИИ-сводки, '
        'доставка по расписанию</td></tr>'
        for days, stars in plans
    )
    cards = "".join(
        f'<article class="pricing-card{" popular" if index == 0 else ""}">'
        f'<div class="pricing-name">📰 Новостные подборки</div>'
        f'<div class="pricing-price">{stars} ⭐</div>'
        f'<div class="pricing-period">{days} дней</div>'
        '<ul class="pricing-features">'
        f'<li>{len(TOPICS)} тематик в одной подписке</li>'
        '<li>ИИ-сводки и доставка по расписанию</li>'
        '<li>Погода картинкой</li>'
        '<li>Скачивание видео без дневного лимита подписчика</li>'
        '</ul>'
        '<a href="https://t.me/SecretHeroBot" target="_blank" rel="noopener" '
        'class="pricing-btn pricing-btn-primary">Оформить в боте за Stars</a>'
        '</article>'
        for index, (days, stars) in enumerate(plans)
    )
    return (content
            .replace("{DIGEST_PLAN_ROWS}", rows)
            .replace("{DIGEST_PLAN_CARDS}", cards))


def _render_page(title: str, subtitle: str, content: str,
                 *, fallback: bool = False) -> str:
    """Рендерит страницу по шаблону.

    ``fallback=True`` помечает серверную страницу как резервную: её тексты
    остаются в HTML для модерации платёжной системы, но на живой сайт
    отдаётся SPA-лендинг (6.1.14), а этот вариант доступен по ?fallback=1.
    """
    # Базовые стили панели — лениво (panel импортирует public_pages наверху,
    # import на уровне модуля замкнул бы цикл).
    from .panel import PAGE_STYLE  # noqa: F401  (подстановка ниже)

    # Адрес сайта подставляем при каждом рендере, а не при импорте модуля:
    # .env правится из панели, и документы должны увидеть новый адрес
    # без перезапуска. Юридические тексты при этом остаются без отсылок
    # к МАРВЕЛ — оформление страницы меняется отдельно от содержания.
    content = (content
               .replace("{SITE_LINK}", site_link())
               .replace("{SITE}", site_display())
               .replace("{VERSION}", VERSION))
    # Нельзя применять str.format ко всему HTML: фигурные скобки в JS и CSS
    # являются кодом, а не placeholders. Подставляем только известные имена.
    page = PAGE_TEMPLATE
    for key, value in {
        "title": title,
        "subtitle": subtitle,
        "content": content,
        "VERSION": VERSION,
        "PAGE_STYLE": PAGE_STYLE,
        "PUBLIC_STYLE": PUBLIC_STYLE,
    }.items():
        page = page.replace("{" + key + "}", value)
    if fallback:
        page = page.replace(
            '<div class="doc-banner">',
            '<div class="doc-banner doc-banner-fallback">', 1,
        ).replace(
            "Текст доступен без авторизации и без JavaScript; актуальная редакция всегда публикуется на этой странице.",
            "Резервная версия документа без JavaScript: актуальная редакция "
            "всегда публикуется на этой странице.", 1,
        )
    return page


def render_privacy_page() -> str:
    return _render_page(
        "Политика конфиденциальности",
        "ДОКУМЕНТ Щ.И.Т. // УРОВЕНЬ ДОПУСКА: ВСЕ АГЕНТЫ · "
        "Сбор, использование и защита информации пользователей сервиса",
        PRIVACY_CONTENT,
    )


def render_terms_page() -> str:
    return _render_page(
        "Пользовательское соглашение",
        "ДОКУМЕНТ Щ.И.Т. // УРОВЕНЬ ДОПУСКА: ВСЕ АГЕНТЫ · "
        "Правила использования, бесплатные и платные функции, ограничения ответственности",
        _with_plans(TERMS_CONTENT),
    )


def render_support_page() -> str:
    return _render_page(
        "Поддержка",
        "Тикет-система, контакты, SLA и ответы на частые вопросы",
        SUPPORT_CONTENT,
    )


def render_pricing_page() -> str:
    return _render_page(
        "Тарифы и цены",
        "Оповещения бесплатно навсегда. Актуальные тарифы подписки и порядок оформления",
        _with_plans(PRICING_CONTENT),
    )
