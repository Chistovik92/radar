# План мобильной адаптивности лендинга «Радар»

Ветка: `Version_MUSIC` (`main` не трогать).
Зона суб-агента: `landing/src/mobile.css` + импорт в `landing/src/main.tsx` + этот документ.
Канон: `docs/MARVEL_CANON.md` (Щ.И.Т. = легальная защита, Г.И.Д.Р.А. = скрытая угроза / секретный режим; отсылки к Мультивселенной, Хеликерьеру, Золе, Кваджету, Проекту «Инсайт», Протоколу «Зимний Солдат», Коду_17, уровням допуска 1..7).

Все новые отсылки (бейдж `SHIELD CLEARANCE LEVEL`, `hydra-ribbon`, руны `hydra-glyphs`, `nav-meta-line`, `footer-intelligence`, `footer-branch-tag`, `terminal-shell-hydra`, `hydra-notice-line`) должны оставаться читаемыми и не вылезать за экран на 360/390/768 px.

---

## 1. Аудит исходного состояния (найденные мобильные проблемы)

| # | Проблема | Файл / селектор | Что происходит на телефоне | Покрыто `mobile.css` |
|---|---|---|---|---|
| 1 | `100vh` в `.site-shell` и `.page-layout` | `styles.css:41, 332` | На iOS/Android при показе/скрытии адресной панели высота «прыгает», нижний контент уезжает под панель браузера | Да (`100dvh` с фолбэком `100vh`) |
| 2 | `min-width: 320px` на `body` + отсутствие `overflow-x` на внутренних контейнерах | `styles.css:33` | Горизонтальный скролл при длинных строках терминала, бейджа допуска, рун, названий городов / ссылок GitHub | Частично (`overflow-x: clip`, `overflow-wrap: anywhere`, `white-space: pre-wrap`); см. п. 12 в разделе 3 |
| 3 | Fixed `.topbar` 68 px с `gap: 34px`, `.main-nav` (`display: none` с 900 px), три `.entry-link` по `34 × 34 px` | `styles.css:52-78, 284-290`, `HudOverlay.tsx` | Кнопки 34 px < минимальной тап-цели 44 px; при добавлении `.clearance-cluster` шапка переполняется по высоте и перекрывает hero / якоря | Да (тап-цели 44 px, перенос бейджа на вторую строку, `--m-header-total`, `scroll-margin-top`) |
| 4 | Safe-area (`env(safe-area-inset-*)`) не учитывается вообще | `styles.css` целиком | На iPhone с вырезом / Home Indicator шапка, `.whisper-button`, `.scroll-cue`, `.telemetry-pop` и футер заходят под вырез и нижний индикатор | Да (`--m-safe-*` в padding/position всех fixed-элементов) |
| 5 | `.scene-layer { inset: -10% -35% 20% }` на `<= 680px`; `Canvas` с `frameloop="always"`, `dpr [1,1.55]`, `EffectComposer` + `Bloom` + `ChromaticAberration`, `OrbitControls` | `styles.css:296`, `RadarScene.tsx:50-59`, `App.tsx:137-146` | 3D-сцена постоянно рендерится на слабых телефонах (греет/разряжает), а `OrbitControls` перехватывает вертикальный свайп и мешает скроллу лендинга;отрицательный `inset` расширяет слой за экран | Частично (CSS отключает `pointer-events` и убирает отрицательный `inset`, но **не отключает WebGL** — см. раздел 3) |
| 6 | `.hero-terminal { display: none }` с 1180 px; `.scene-hud` скрыт с 900 px | `styles.css:262, 272` | Терминал Золы, телеметрия Хеликерьера и «Вариант Радара #6.0.5 · MULTIVERSE BRANCH» полностью недоступны на телефоне | Нет — требуется решение в компонентах (раздел 3, п. 1) |
| 7 | `.hydra-notice` (`width: min(460px, calc(100vw - 32px))`, `transform: translateX(-50%)`), `.telemetry-pop` (`width: 310px`), `.whisper-button` (`left: 18px; bottom: 18px`) | `styles.css:246-254`, `HudOverlay.tsx:99-139`, `PageLayout.tsx:151-160` | Оверлеи накладываются друг на друга, перекрывают hero-кнопки, а закрывающие `.icon-button` 28×28 px слишком мелкие | Да (адаптивная ширина, раскладка по столбцу, `icon-button` 44×44, `max-height` + `overflow-y`, учёт ленты) |
| 8 | `.hydra-ribbon`, `.clearance-badge`, `.page-nav-meta`, `.nav-meta-line`, `.footer-intelligence`, `.footer-branch-tag` не имеют адаптивных правил в `styles.css` | `HudOverlay.tsx:37-49, 86-93`, `PageLayout.tsx:71-97, 137-147` | Длинные строки «СОВЕТ Щ.И.Т. // УРОВЕНЬ 7», «АССИМИЛЯЦИЯ · ПРОТОКОЛ ЗИМНИЙ СОЛДАТ», руны `ᚼ ᚤ ᛞ ᚱ ᚨ` не переносятся и растягивают шапку | Да (перенос по строкам, `overflow-wrap: anywhere`, уменьшение шрифта, отдельный ряд бейджа) |
| 9 | `font: 8-9px` в `.orbital-label`, `.terminal-output code`, `.terminal-title`, `.footer-bottom`, `.news-list small` | `styles.css:112, 120-121, 243, 167` | Мелкий нечитаемый текст на телефоне | Да для терминала/футера/новостей (11–12 px); `.orbital-label` скрыт на мобильных |
| 10 | Тап-цели < 44 px: `.entry-link` 34 px, `.icon-button` 28 px, `.live-widget header button` 30 px, `.project-links a` `6px 12px`, `.site-footer a`, `.nav-links a`, `.contact-link` | `styles.css:154, 250, 288, 241, 375, 663, 1342` | Промах по кнопкам пальцем | Да (все перечисленные доведены до `min-height: 44px`) |
| 11 | `.live-grid` 4 колонки (2 с 1180 px), `.resilience-grid` 3 колонки, `.utility-list` 2 колонки, `.site-footer` 4 колонки, `.footer-columns` 4 колонки, `.vpn-plans--five` 5→3→2→1 | `styles.css:143, 188, 194, 234, 400, 1186-1273` | Узкие колонки, обрезка заголовков, горизонтальный скролл на 360 px | Да (`1fr` на `<= 768px`, футер `1fr` на `<= 480px`) |
| 12 | `.comparison-table`, `.terms-table` с фиксированным содержимым | `styles.css:680-708, 849-876` | Таблица шире экрана → горизонтальный скролл всей страницы | Частично (локальный `overflow-x: auto` у таблицы); при 5+ колонках желателен `min-width` на `thead/tbody` — см. раздел 3 |
| 13 | `.terminal-form input { font: 10px }` | `styles.css:116` | iOS Safari автоматически масштабирует страницу при фокусе в поле < 16 px | Да (`font-size: 16px` на `<= 768px`) |
| 14 | `index.html` viewport meta | `landing/index.html:5` | `width=device-width, initial-scale=1.0` — базовый viewport корректен, но нет `viewport-fit=cover` (без него `env(safe-area-inset-*)` всегда 0 на iOS) | **Нет** — правка в `index.html` передаётся основному агенту |
| 15 | `prefers-reduced-motion` | `styles.css:322-326` | Базовое правило есть, но не покрывает `scroll-behavior` на всех контейнерах и `scrollTo({ behavior: 'smooth' })` в `ZolaTerminal.tsx:61` | Да для CSS; JS-скролл — за основным агентом |

---

## 2. Что уже покрыто `landing/src/mobile.css`

Файл подключён в `landing/src/main.tsx` **после** `./styles.css`, поэтому перекрывает базовые правила только внутри медиазапросов; десктоп (`> 768px`) не затрагивается.

- **Media queries**: `<= 768px`, `<= 480px`, `<= 360px`, плюс альбомная ориентация телефона (`<= 900px and <= 500px and (orientation: landscape)`), сенсорные устройства (`(hover: none) and (pointer: coarse)`) и `prefers-reduced-motion: reduce`.
- **Viewport / переполнение**: `100dvh` (фолбэк `100vh`), `overflow-x: clip` на `html/body/#root/.site-shell/.page-layout`, `max-width: 100%` на `img/video/iframe/canvas/svg`, `scroll-margin-top` для якорей `#capabilities/#live/#pricing/#login`, `scroll-padding-top`.
- **Safe-area**: переменные `--m-safe-top/bottom/left/right` на `env(safe-area-inset-*)`, применяются к `.topbar`, `.page-header`, `.hero-copy`, `.scroll-cue`, `.hydra-notice`, `.telemetry-pop`, `.whisper-button`, `.site-footer`, `.page-footer`, `.page-nav`, `.page-content`, модальным окнам; `--m-header-total` учитывает высоту бейджа допуска и вырез.
- **HUD / шапка / навигация**: скрытие `.main-nav`/`.scene-hud`/`.orbital-label`/`.hero-terminal`, `.topbar` с переносом, `.clearance-cluster` на отдельную строку, читаемый `.clearance-badge`/`.hydra-glyphs`/`.hydra-ribbon`, тап-цели `min-height: 44px` у `.brand-button`, `.entry-link`, `.nav-links a`, `.logo-link`.
- **Hero / 3D**: `.scene-layer` без отрицательного `inset` и с `pointer-events: none` (свайп не блокируется), усиленная тёмная виньетка под текст, адаптивный `h1`, кнопки во всю ширину на `<= 480px`, `scroll-cue` над safe-area.
- **Карточки / виджеты / таблицы**: все сетки в один столбец, `.hero-copy h1`/`.location-result strong`/`.news-list strong`/`.terminal-title span` переносятся, `.terminal-output code` с `white-space: pre-wrap`, таблицы прокручиваются внутри собственного блока.
- **Терминал Золы**: `.terminal-title` 44 px, `.terminal-output` `max-height: 34dvh`, `.terminal-form` 48 px, `input` 16 px (нет зума на iOS), `terminal-shell-hydra` с читаемым моноширинным текстом.
- **Модальные окна**: `[role="dialog"]`, `[role="alertdialog"]`, `.modal`, `.dialog`, `.popup` — ограничение по `100dvh` и safe-area, `overscroll-behavior: contain`, кнопки >= 44 px.
- **ГИДРА-режим**: `:root[data-hydra="active"] .clearance-badge` и `.hydra-mode .clearance-badge` усиливают контраст, оверлеи не перекрывают друг друга (`:has(> .hydra-ribbon)` сдвигает `.hydra-notice` ниже ленты).
- **Уважение к `prefers-reduced-motion`**: отключение анимаций и плавного скролла.

---

## 3. Что НЕЛЬЗЯ решить одним CSS — передать основному агенту

| # | Файл / селектор | Задача |
|---|---|---|
| 1 | `landing/index.html:5` | Добавить `viewport-fit=cover` в `<meta name="viewport" content="width=device-width, initial-scale=1.0, viewport-fit=cover" />` — без этого `env(safe-area-inset-*)` на iOS всегда равен `0`, и вырез/ Home Indicator не обходятся. Заодно можно добавить `<meta name="theme-color" content="#05070a" />`. |
| 2 | `landing/src/App.tsx:137-146`, `landing/src/components/RadarScene.tsx:49-60` | **Conditional render 3D-сцены на small screens**: на `<= 480px` (или при `navigator.hardwareConcurrency <= 4` / `deviceMemory <= 4` / `saveData`) не монтировать `<Canvas>` с `EffectComposer`/`Bloom`/`ChromaticAberration`, а показывать лёгкий CSS-фон (градиент + сетка радара) или упрощённый `<Canvas dpr={1} frameloop="demand">` без постобработки. CSS может скрыть/заблокировать слой, но WebGL-контекст и рендер-цикл продолжают работать. |
| 3 | `landing/src/App.tsx:164`, `HudOverlay.tsx:72-84`, `ZolaTerminal.tsx` | **Доступ к отсылкам на телефоне**: `.hero-terminal`, `.scene-hud`, `.orbital-label` скрыты CSS с 1180/900 px. Нужна мобильная точка входа (кнопка «ТЕРМИНАЛ ЗОЛЫ / КВАДЖЕТ» в hero или нижней панели, раскрывающая `ZolaTerminal` как bottom-sheet), иначе ГИДРА-пасхалка через `/status`, `/branch`, `/clearance` и фразы активации недоступна с телефона. |
| 4 | `HudOverlay.tsx:110-138` | Ограничить количество одновременно открытых `.telemetry-pop` на мобильных (сейчас до 4 штук + `.hydra-notice` + `.whisper-button` перекрывают весь экран) и закрывать их по тапу вне окна / по `Escape`. |
| 5 | `ZolaTerminal.tsx:60-62` | При `prefers-reduced-motion` использовать `behavior: 'auto'` в `scrollTo` (CSS не влияет на JS-скролл). |
| 6 | `PageLayout.tsx:61-70` | 3 клика по логотипу Щ.И.Т. привязаны к `<Radar size={24}>` (24×24 px); для тач-устройств нужно расширить область клика (обернуть весь `.logo-link` или дать `min-width/min-height: 44px` самому SVG через инлайн-стиль/класс), иначе пасхалка «5 кликов → Г.И.Д.Р.А.» плохо нажимается на телефоне. |
| 7 | `PageLayout.tsx:44-53` | Горячая клавиша `Ctrl+`` не работает на мобильных — дублировать открытие терминала Золы кнопкой (см. п. 3). |
| 8 | `styles.css` (другой суб-агент) | Новые классы `clearance-badge`, `hydra-ribbon`, `hydra-glyphs`, `page-nav-meta`, `nav-meta-line`, `footer-intelligence`, `footer-branch-tag`, `terminal-shell-hydra`, `hydra-notice-line` **отсутствуют в `styles.css`** на момент написания. `mobile.css` задаёт им мобильную раскладку, но базовый вид (цвет, рамка, фон) должен быть добавлен в `styles.css` основным/параллельным агентом, иначе на десктопе эти элементы будут без стилей. |
| 9 | `styles.css:1186-1273` + `Pricing.tsx:45-49` | При узком экране и 5+ столбцах `.comparison-table` / `.terms-table` всё равно может требовать `min-width` на `tbody` и визуальную подсказку о прокрутке (;font-size, градиент справа) — проверить на реальном контенте тарифов. |

---

## 4. Чек-лист проверки (включая отсылки Щ.И.Т. / Г.И.Д.Р.А. / Мультивселенная)

Проводить после финальной сборки (`cd landing && npm run build`) и склейки правок всех суб-агентов. DevTools → Device Toolbar, `DPR 2–3`, touch emulation.

### Ширины: 360 / 390 / 768 / 1280 px
- [ ] **Нет горизонтального скролла** (`document.documentElement.scrollWidth <= window.innerWidth`) на `/`, `/pricing`, `/support`, `/downloads`, `/projects` — в обычном режиме и в режиме Г.И.Д.Р.А.
- [ ] **360 px**: бейдж `SHIELD CLEARANCE LEVEL 3 · АНАЛИТИК` целиком читается в шапке; три кнопки `.entry-link` не перекрывают логотип; `h1` «Город под наблюдением. Вы — в курсе.» не обрезается; в ГИДРА-режиме заголовок `HAIL HYDRA. / INSIGHT IS INEVITABLE.` переносится по словам.
- [ ] **390 px (iPhone 14, notch + Home Indicator)**: `viewport-fit=cover`, шапка не под вырезом, `.whisper-button` и `.scroll-cue` не под Home Indicator; `env(safe-area-inset-bottom)` работает.
- [ ] **768 px (планшет, портрет)**: секции в один столбец, `.hero-terminal` скрыт, `.scene-hud` скрыт, читаемость `h2`/`p` не падает; нет «дыр» в сетке `.resilience-grid`.
- [ ] **1280 px (десктоп, регрессия)**: шапка 68 px, `.main-nav` и `.scene-hud` видны, `.hero-terminal` (Зола) на месте, `.site-footer` 4 колонки, `.footer-columns` 4 колонки — `mobile.css` ничего не перекрывает.

### Интерактив и отсылки
- [ ] Тап-цели всех кнопок/ссылок в шапке, навигации, виджетах, футере и оверлеях >= 44×44 px.
- [ ] Якоря `#capabilities`, `#live`, `#pricing`, `#login` приводят к заголовку секции, а не под фиксированную шапку (`scroll-margin-top`).
- [ ] 3 (по канону — 5) клика по логотипу Щ.И.Т. на телефоне активируют `data-hydra="active"` и `.hydra-mode`.
- [ ] В режиме Г.И.Д.Р.А.: `.hydra-ribbon` не перекрывает бейдж допуска; `.hydra-notice`, `.telemetry-pop`, `.whisper-button` не накладываются друг на друга и читаются; `H.Y.D.R.A. // АССИМИЛЯЦИЯ`, `ПРОТОКОЛ ЗИМНИЙ СОЛДАТ · КОД_17`, `ᚼ ᚤ ᛞ ᚱ ᚨ`, `SHIELD CLEARANCE LEVEL 7`, `ХЕЛИКЕРЬЕР // ПЕРЕХВАТ`, `ВАРИАНТ РАДАРА #6.0.5 · MULTIVERSE BRANCH` не обрезаются.
- [ ] Кнопка `// WHISPER: ELEVATOR_PROTOCOL` возвращает `data-hydra="inactive"` иAccessible по тапу.
- [ ] Терминал Золы на внутренних страницах (`Ctrl+`` → теперь и кнопка): вывод `/status`, `/clearance`, `/branch`, `/hydra` переносится по строкам, ввод не вызывает зум iOS.
- [ ] Футер внутренних страниц: `Щ.И.Т. / RADAR INTELLIGENCE DIVISION · ВАРИАНТ #6.0.5` и `АРХИВ ВЕТОК · TVA · ПРОЕКТ: ИНСАЙТ · ХЕЛИКЕРЬЕР` читаемы и не растягивают страницу.
- [ ] Таблица `/pricing` прокручивается внутри себя, страница при этом не двигается горизонтально.
- [ ] `prefers-reduced-motion: reduce`: нет анимаций, нет автоповорота сцены, плавный скролл отключён.
- [ ] Альбомная ориентация (390×844 → 844×390): hero не перекрывает контент, `.hydra-notice` помещается.
- [ ] Консоль браузера: нет ошибок, нет предупреждений о невалидном CSS; `document.documentElement.dataset.hydra` синхронизируется между главной и внутренними страницами.

### Что проверять после правки компонентов
1. `index.html` — `viewport-fit=cover`.
2. `App.tsx` / `RadarScene.tsx` — conditional render или облегчённый режим WebGL на телефонах.
3. `HudOverlay.tsx` + `ZolaTerminal.tsx` — мобильная кнопка терминала Золы и ограничение телеметрии.
4. `HudOverlay.tsx` + `styles.css` — базовые стили новых бейджей/ленты/рун для десктопа.
