import PageLayout from '../components/PageLayout';
import { pageContent } from '../content';

export default function Support() {
  const content = pageContent('support', {
    updated: 'Обновлено: ноябрь 2026', title: 'Поддержка', subtitle: 'Кваджет-канал поддержки, тикеты, SLA и ответы на частые вопросы',
    intro: 'Радар — бот мониторинга городских угроз и аварий ЖКХ, Щ.И.Т.-подобная аналитическая служба городской безопасности. Мы отвечаем на вопросы по установке, настройке, оплате, багам и предложениям. Архив Г.И.Д.Р.А. и прочие отсылки — безобидные пасхалки, данные никуда не отправляются.', channels_title: 'Кваджет-каналы поддержки',
    channels: [
      { icon: '🎫', title: 'Тикет-бот · Кваджет-канал (рекомендуется)', description: 'Создайте тикет — получите номер, статус и ответ в личку. История сохраняется в досье агента.', button: 'Открыть @SecretHeroSupportBot', href: 'https://t.me/SecretHeroSupportBot' },
      { icon: '👤', title: 'Прямой контакт автора · Дежурный офицер Щ.И.Т.', description: 'Для срочных вопросов, безопасности, партнёрства. Отвечаю в рабочее время.', button: 'Написать @SecretHeroSupport', href: 'https://t.me/SecretHeroSupport' },
      { icon: '📧', title: 'Email · Архив Г.И.Д.Р.А. обращений', description: 'Для официальных обращений, договоров, претензий, GDPR-запросов.', button: 'admin@hydravpsvpn.ru', href: 'mailto:admin@hydravpsvpn.ru' },
    ],
    sla_title: 'SLA — время ответа Кваджет-канала', sla: ['Рабочее время: пн–пт 09:00–20:00 (МСК).', 'Первичный ответ: до 4 часов в рабочее время, до 24 часов — в нерабочее.', 'Решение типовых вопросов: 1–2 рабочих дня.', 'Сложные баги / установка: до 5 рабочих дней.'],
    speed_up_title: 'Что ускорит помощь', speed_up: ['Версия бота/панели (/version в боте или футер панели).', 'Способ установки: Docker (install.sh) / Docker Compose / ручная.', 'ОС и архитектура сервера (ARM / x64).', 'Логи: docker logs radar_container --tail 100 или journalctl -u radar -n 100.', 'Скриншот ошибки или полный текст traceback.', 'Что уже пробовали исправить.'], faq_title: 'Частые вопросы (FAQ) · Досье агента',
    faq: [
      { question: 'Бот не присылает оповещения', answer: 'Проверьте: локации добавлены верно (город/улица/дом)? Включены ли нужные категории в настройках? Не включены ли «тихие часы»? Бот не заблокирован? Источники в городе настроены админом (команда /sources в панели)? Сверьтесь с досье агента в /profile.' },
      { question: 'Погода не работает / «нет координат»', answer: 'Удалите локацию и добавьте заново — координаты определяются при добавлении. Если город не находится — напишите в поддержку, добавим в геокодер.' },
      { question: 'Как купить подписку / арендовать сервер', answer: 'В боте: Меню → Подписки / Сервер → выбрать тариф → оплатить Stars или через платёжную систему. Доступ придёт автоматически. Уровень допуска в названии тарифа — только кодовое имя, цены и планы не меняются.' },
      { question: 'Хочу установить у себя (self-hosted)', answer: 'Требования: Docker, Docker Compose, порт 80/443, домен (для HTTPS и TG Login Widget). По вопросам установки и настройки обращайтесь к @SecretHeroSupportBot или admin@hydravpsvpn.ru. Хеликерьер-сборки собираются из открытого репозитория GPL-3.0.' },
      { question: 'Что такое Г.И.Д.Р.А. (H.Y.D.R.A.) в интерфейсе Радара?', answer: 'Это пасхалка и шпионский флёр, а не реальная организация и не функция слежки. В «Архиве Г.И.Д.Р.А.» и терминале Золы выводятся вымышленные строки в духе шпионских фильмов; Радар остаётся легальным сервисом мониторинга, данные не передаются третьим лицам.' },
      { question: 'Почему логотип реагирует на 5 кликов?', answer: 'Пять кликов по логотипу (в панели — три быстрых клика) включают секретный красный режим и «Архив Г.И.Д.Р.А.» — это пасхалка про скрытую фракцию внутри систем. Никаких запросов к серверу, активаций или передач данных при этом не происходит; вернуть обычный режим можно повторным нажатием.' },
      { question: 'Что такое код 17 и «Зимний Солдат»?', answer: '«Код 17» и «Протокол Зимний Солдат» — отсылки к киновселенной и кодовым словам из терминала Золы, встроенным как пасхалка. Они не активируют никаких скрытых функций и не затрагивают ваши данные: просто текстовые строки в интерфейсе, доступные через Ctrl+`.' },
      { question: 'Как устроена Мультивселенная версий Радара?', answer: 'Мультивселенная — это игривое название веток и релизов 6.1.x: каждая версия Радара ведёт себя как альтернативная реальность со своими узлами и пасхалками. Никаких параллельных копий ваших данных не создаётся, всё хранится в одной базе, которую вы контролируете.' },
    ],
    contact_title: 'Как отправить обращение в Кваджет-канал', contact_text: 'Откройте тикет-бота @SecretHeroSupportBot (Кваджет-канал поддержки) и опишите вопрос там — он создаст обращение и покажет его номер. Если бот недоступен, напишите @SecretHeroSupport.',
  });
  return (
    <PageLayout><div className="doc-page">
      <header className="page-title"><p className="update-date">{content.updated}</p><h1>{content.title}</h1><p className="page-subtitle">{content.subtitle}</p></header>
      <section className="doc-intro"><p>{content.intro}</p></section>
      <section className="doc-section"><h2>{content.channels_title}</h2><div className="contact-grid">{content.channels.map((channel) => <article className="contact-card" key={channel.title}><div className="contact-icon">{channel.icon}</div><h3 className="contact-title">{channel.title}</h3><p className="contact-desc">{channel.description}</p><a href={channel.href} target="_blank" rel="noreferrer noopener" className="contact-link">{channel.button}</a></article>)}</div></section>
      <section className="doc-section"><h2>{content.sla_title}</h2><ul>{content.sla.map((line) => <li key={line}>{line}</li>)}</ul></section>
      <section className="doc-section"><h2>{content.speed_up_title}</h2><ol>{content.speed_up.map((line) => <li key={line}>{line}</li>)}</ol></section>
      <section className="doc-section"><h2>{content.faq_title}</h2>{content.faq.map((item) => <div key={item.question}><h3>{item.question}</h3><p>{item.answer}</p></div>)}</section>
      <section className="doc-section"><h2>{content.contact_title}</h2><p>{content.contact_text}</p></section>
    </div></PageLayout>
  );
}
