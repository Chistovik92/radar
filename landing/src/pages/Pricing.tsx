import PageLayout from '../components/PageLayout';
import { Link } from 'react-router-dom';
import { Check } from 'lucide-react';
import { pageContent, readConfig } from '../content';
import { dualPrice, formatRub, rateWarning, rubPerStar } from '../money';

type Card = { icon: string; name: string; price: string; period: string; features: string[]; button: string };
const FREE: Card = { icon: '🛡', name: 'Оповещения об угрозах · Уровень допуска 1 / Щ.И.Т. Агент', price: '0 ₽', period: 'бесплатно навсегда', features: ['БПЛА / ракетная опасность / воздушная тревога / отбой', 'МЧС: ЧС, штормовые предупреждения, эвакуация', 'ЖКХ: вода, свет, газ, отопление — адресно', 'Базовая погода (текст): текущая, 8 ч, 3 дня', 'Проверка ссылок — 200/сутки', 'ИИ-ассистент — базовый лимит', 'Без рекламы, без трекинга'], button: 'Запустить бота' };
const DIGEST: Card = { icon: '📰', name: 'Новостные подборки · Уровень допуска 3 / Щ.И.Т. Аналитик', price: '', period: '', features: ['18 тематик в одной подписке', 'ИИ-сводки и доставка по расписанию', 'Погода картинкой', 'Скачивание видео без дневного лимита подписчика'], button: 'Подключить отдельно' };
const VPN: Card = { icon: '🔐', name: 'Подписка на VPN · Уровень допуска 7 / Щ.И.Т. Директор', price: 'Тарифы VPN', period: 'срок и цена до оплаты', features: ['Новостные подборки входят в подписку на VPN', 'Приватный сервер и доступ к VPN по тарифу', 'Срок, трафик и число устройств зависят от тарифа', 'Управление заказом в боте'], button: 'Тарифы VPN и загрузка' };

export default function Pricing() {
  const config = readConfig();
  const rate = rubPerStar(config);
  const content = pageContent('pricing', {
    updated: 'Обновлено: ноябрь 2026 · Мультивселенная веток 6.1.x', title: 'Тарифы и цены · Уровни допуска',
    subtitle: 'Оповещения бесплатно навсегда. Кодовые названия тарифов: «Уровень допуска 1 / 3 / 7» («Щ.И.Т. Агент / Аналитик / Директор») — цены и планы не меняются',
    intro: 'Радар — честные цены, без скрытых платежей и без «Проекта Инсайт». Все оповещения об угрозах — бесплатно навсегда. Новостные подборки входят в подписку на VPN и подключаются вместе с ней; при желании их можно оформить отдельно. Уровни допуска в названиях тарифов — только шпионская пасхалка Щ.И.Т.',
    payment_intro: 'Новостные подборки входят в подписку на VPN и подключаются вместе с ней; отдельную подписку на подборки можно оформить дополнительно. Все цены указаны сразу в рублях и в Telegram Stars (⭐): цена в одной валюте автоматически пересчитывается в другую по среднему расчётному курсу 1 ⭐ ≈ 1,76 ₽; реальная цена зависит от площадки покупки звёзд (от 1,39 ₽ до 2,13 ₽ за 1 ⭐). Оплата в боте: Stars или платёжная система; итоговая сумма показывается до подтверждения заказа.',
    free_card: [FREE], digest_card: [DIGEST], vpn_card: [VPN], notes_title: 'Важные замечания · Досье агента:',
    notes: [
      'Новостные подборки входят в подписку на VPN и доступны без отдельной оплаты; отдельную подписку на подборки можно подключить по желанию.',
      'Любая стоимость показана рядом в рублях и в Telegram Stars (⭐). Поле в звёздах автоматически пересчитывается в рубли и наоборот по среднему курсу 1 ⭐ ≈ ' + formatRub(rate) + ' (реальная цена зависит от площадки: от 1,39 ₽ до 2,13 ₽ за 1 ⭐).',
      'Кодовые названия «Уровень допуска 1 / 3 / 7» («Щ.И.Т. Агент / Аналитик / Директор») — пасхалка, на цены не влияют.',
      'Приватный сервер предоставляется для законного использования по назначению; «Проект Инсайт» в Радаре не строится.',
      'Способы оплаты аренды сервера и подписки зависят от настроек бота; досье агента хранится только у вас.',
      'Возврат средств: заявка в Кваджет-канал поддержки в течение 14 дней, если сервис не предоставлен.',
      'Сам-хостинг (установка на свой сервер) — полностью бесплатно, код открыт (GPL-3.0); Хеликерьер в облаке остаётся опцией.',
    ],
    rate_note: config.starRateNote || '',
    comparison_title: 'Сравнение: бесплатно vs подписка', comparison_headers: ['Функция', 'Бесплатно', 'Подписка (₽ / ⭐)'],
    comparison: [{ cells: ['Тревоги БПЛА / МЧС / ЖКХ', '✅ Полностью', '✅ Полностью'] }, { cells: ['Погода (текст)', '✅ Текущая, 8ч, 3 дня', '✅ + картинка, вектор ветра, луна'] }, { cells: ['Новостные подборки', '❌', '✅ 18 тем, ИИ-сводки, расписание (входят в VPN)'] }, { cells: ['Проверка ссылок', '200/сутки', 'Без лимита'] }, { cells: ['ИИ-ассистент', 'Базовый лимит', 'Расширенный лимит'] }, { cells: ['Аренда приватного сервера', '❌', 'Отдельно по тарифу'] }],
    pay_title: 'Как оплатить · Кваджет-канал', pay_steps: ['Откройте бота: @SecretHeroBot', 'Меню → «Подписки», «VPN» или «Сервер»', 'Выберите тариф; сумма показана в рублях и в ⭐ до подтверждения', 'Доступ активируется автоматически'],
    support_question: 'Вопросы по оплате? Откройте досье агента или напишите в Кваджет-канал поддержки.', support_link: 'Напишите в поддержку',
  });
  const botUrl = `https://t.me/${config.botUsername || 'SecretHeroBot'}`;
  const price = (value: string | number, unit: 'rub' | 'stars') => dualPrice(value, unit, config);
  const card = (item: Card, key: string, to?: string) => (
    <div className={`pricing-card ${key === 'free' ? 'free' : ''}`} key={key}>
      <div className="card-icon">{item.icon}</div><h3>{item.name}</h3>
      <div className="price"><span className="amount">{item.price}</span><span className="period">{item.period}</span></div>
      <ul className="features">{item.features.map((feature) => <li key={feature}><Check size={16} /> {feature}</li>)}</ul>
      {to ? <Link to={to} className="cta-button">{item.button}</Link> : <a href={botUrl} target="_blank" rel="noreferrer noopener" className="cta-button">{item.button}</a>}
    </div>
  );
  const digest = content.digest_card[0] || DIGEST;
  return (
    <PageLayout><div className="pricing-page">
      <header className="page-title"><p className="update-date">{content.updated}</p><h1>{content.title}</h1><p className="page-subtitle">{content.subtitle}</p></header>
      <section className="intro-section"><p><strong>{content.intro}</strong></p><p>{content.payment_intro}</p></section>
      <section className="pricing-grid">
        {card(content.free_card[0] || FREE, 'free')}
        {config.plans.map(([days, stars]) => card({ ...digest, price: price(stars, 'stars'), period: `${days} дней · отдельно` }, `digest-${days}`))}
        {card(content.vpn_card[0] || VPN, 'vpn', '/downloads')}
      </section>
      {content.rate_note && <section className="notes-section rate-warning"><p className="doc-hint">{content.rate_note || rateWarning()}</p></section>}
      <section className="notes-section"><p><strong>{content.notes_title}</strong></p><ul>{content.notes.map((note) => <li key={note}>{note}</li>)}</ul></section>
      <section className="comparison-section"><h2>{content.comparison_title}</h2><table className="comparison-table">
        <thead><tr>{content.comparison_headers.map((heading) => <th key={heading}>{heading}</th>)}</tr></thead>
        <tbody>{content.comparison.map((row, index) => <tr key={index}>{row.cells.map((cell, cellIndex) => <td key={cellIndex}>{cell}</td>)}</tr>)}</tbody>
      </table></section>
      <section className="how-to-pay"><h2>{content.pay_title}</h2><ol>{content.pay_steps.map((step) => <li key={step}>{step}</li>)}</ol><p>{content.support_question} <Link to="/support">{content.support_link}</Link></p></section>
    </div></PageLayout>
  );
}
