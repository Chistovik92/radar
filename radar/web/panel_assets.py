# --------------------------------------------------------------------------
# Система «Радар» — мониторинг городских угроз и аварий ЖКХ
# Автор: SecretHero · https://github.com/Chistovik92/radar
# Лицензия: GPL-3.0
# --------------------------------------------------------------------------

from __future__ import annotations

"""Статические ассеты и защитные заголовки веб-панели.

Стили и скрипты вынесены из panel.py отдельным файлом: панель загружается
одним модулем, но редактировать темы и оформление удобнее без роутинга.
"""

PAGE_STYLE = """
/* Оформление панели. Две темы, один набор ролей у цвета: фон, поверхность,
   текст, приглушённый текст, рамка, ссылка и три состояния — хорошо,
   внимание, плохо. Правка цвета делается в одном месте, а не расползается
   по десятку правил.

   Насыщенность здесь не для красоты: администрация открывает панель
   в основном когда что-то пошло не так, и состояние должно читаться
   до чтения текста — цветом строки и полосой на карточке. */
:root {
  --bg: #141824; --surface: #1c2230; --surface-2: #232b3b; --surface-3: #2b3446;
  --text: #e9edf5; --muted: #93a1ba; --line: #2c3548;
  --link: #62a9ff; --link-dim: #a3b6d6;
  --accent: #4f8cff; --accent-2: #7b6bff;
  --ok: #5ed49a; --warn: #ffc861; --bad: #ff7d85;
  --ok-soft: rgba(94,212,154,.14); --warn-soft: rgba(255,200,97,.14);
  --bad-soft: rgba(255,125,133,.14); --accent-soft: rgba(79,140,255,.14);
  --shadow: 0 1px 2px rgba(0,0,0,.30), 0 8px 24px rgba(0,0,0,.22);
  --shadow-sm: 0 1px 2px rgba(0,0,0,.28);
  --radius: 14px;
  color-scheme: dark;
}
/* Светлая тема — не инверсия тёмной: на белом те же насыщенности выжигают
   глаза, поэтому акценты темнее, поверхности почти белые, а рамка заметная,
   иначе карточки сливаются с фоном. */
[data-theme="light"] {
  --bg: #eef1f7; --surface: #ffffff; --surface-2: #f4f6fb; --surface-3: #e9edf5;
  --text: #182031; --muted: #5b6880; --line: #d9dfeb;
  --link: #1a68ce; --link-dim: #44526a;
  --accent: #2f6fe0; --accent-2: #6a52e0;
  --ok: #157f47; --warn: #8a5a06; --bad: #c3302c;
  --ok-soft: rgba(21,127,71,.10); --warn-soft: rgba(138,90,6,.10);
  --bad-soft: rgba(195,48,44,.10); --accent-soft: rgba(47,111,224,.10);
  --shadow: 0 1px 2px rgba(16,24,40,.06), 0 10px 24px rgba(16,24,40,.07);
  --shadow-sm: 0 1px 2px rgba(16,24,40,.07);
  color-scheme: light;
}

* { box-sizing: border-box; }
body { margin:0; background:var(--bg); color:var(--text);
       font:15px/1.6 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;
       -webkit-font-smoothing:antialiased; }

/* --- шапка ------------------------------------------------------------ */
header { background:var(--surface); padding:10px 22px; display:flex;
         align-items:center; gap:14px; border-bottom:1px solid var(--line);
         position:sticky; top:0; z-index:5; flex-wrap:wrap;
         box-shadow:var(--shadow-sm); }
/* Тонкая цветная полоса сверху: единственное чисто декоративное место,
   зато панель ни с чем не спутаешь на скриншоте. */
header::before { content:""; position:absolute; inset:0 0 auto 0; height:3px;
                 background:linear-gradient(90deg,var(--accent),var(--accent-2)); }
header .brand { font-weight:700; font-size:17px; letter-spacing:.2px;
                display:flex; align-items:center; gap:8px; }
header .brand::before { content:""; width:9px; height:9px; border-radius:50%;
                        background:var(--ok);
                        box-shadow:0 0 0 4px var(--ok-soft); }
/* Версия рядом с названием: по скриншоту должно быть видно, какая версия
   установлена, иначе разбор начинается с лишнего вопроса. */
.version { color:var(--muted); font-size:12px; margin-left:-4px;
           padding:2px 8px; border-radius:999px; background:var(--surface-2);
           border:1px solid var(--line); }

nav { display:flex; gap:4px; flex-wrap:wrap; }
nav a { color:var(--link-dim); text-decoration:none; padding:7px 12px;
        border-radius:999px; white-space:nowrap; font-size:14px;
        transition:background .15s, color .15s; }
nav a:hover { color:var(--text); background:var(--surface-2); }
nav a.active { color:#fff; font-weight:600;
               background:linear-gradient(135deg,var(--accent),var(--accent-2));
               box-shadow:0 2px 10px var(--accent-soft); }
[data-theme="light"] nav a.active { color:#fff; }
.spacer { margin-left:auto; }
.site-link { color:var(--link); text-decoration:none; padding:7px 12px;
             border-radius:999px; font-size:14px; white-space:nowrap;
             border:1px solid var(--line); transition:background .15s, color .15s; }
.site-link:hover { color:var(--text); background:var(--surface-2); }
.who { color:var(--muted); font-size:14px; }
.who a { color:var(--link-dim); }

/* Второй ряд разделов: он часть шапки, поэтому липнет к ней, а не уезжает
   вверх при прокрутке длинного списка. */
.subnav { position:sticky; top:0; z-index:4; display:flex; gap:2px;
          padding:8px 22px; background:var(--surface-2);
          border-bottom:1px solid var(--line); flex-wrap:wrap; }
.subnav a { color:var(--muted); text-decoration:none; padding:5px 12px;
            border-radius:8px; font-size:13.5px; white-space:nowrap; }
.subnav a:hover { color:var(--text); background:var(--surface-3); }
.subnav a.active { color:var(--link); background:var(--surface);
                   box-shadow:inset 0 0 0 1px var(--line); font-weight:600; }

main { padding:24px 22px 40px; max-width:1100px; margin:0 auto; }
.back { display:inline-block; margin-bottom:10px; color:var(--muted);
        text-decoration:none; font-size:13.5px; padding:4px 10px;
        border-radius:8px; background:var(--surface-2);
        border:1px solid var(--line); }
.back:hover { color:var(--text); background:var(--surface-3); }
h1 { font-size:22px; margin:0 0 20px; letter-spacing:-.01em; }
h2 { font-size:16px; margin:0 0 12px; }
h3 { margin:0 0 12px; font-size:16px; }
a { color:var(--link); }
.panel-footer { max-width:1100px; margin:0 auto; padding:0 22px 28px;
                color:var(--muted); font-size:12px; letter-spacing:.04em; }
.shi-note { font-size:12px; letter-spacing:.05em; font-weight:600; }

/* --- таблицы ---------------------------------------------------------- */
table { width:100%; border-collapse:collapse; background:var(--surface);
        border-radius:var(--radius); overflow:hidden; box-shadow:var(--shadow-sm); }
th, td { padding:11px 14px; text-align:left; border-bottom:1px solid var(--line); }
th { color:var(--muted); font-weight:600; font-size:12px; text-transform:uppercase;
     letter-spacing:.04em; background:var(--surface-2); position:sticky; top:0; }
tbody tr:nth-child(even) td, tr:nth-child(even) td { background:var(--surface-2); }
tr:hover td { background:var(--surface-3); }
tr:last-child td { border-bottom:none; }
td code { font-size:13px; }

/* --- карточки --------------------------------------------------------- */
.card { background:var(--surface); border-radius:var(--radius); padding:18px 20px;
        margin-bottom:16px; box-shadow:var(--shadow-sm);
        border:1px solid var(--line); transition:box-shadow .18s, transform .18s; }
.card:hover { box-shadow:var(--shadow); }
.card table { box-shadow:none; background:transparent; }
.card th { position:static; }
.card > :first-child { margin-top:0; }
.card > :last-child { margin-bottom:0; }
/* Состояние карточки читается полосой слева — до чтения самого текста. */
.card.warn, .card.bad, .card.busy, .card.good {
  border-left:4px solid var(--line); }
.card.warn { border-left-color:var(--warn); background:
             linear-gradient(90deg,var(--warn-soft),transparent 240px), var(--surface);
             color:var(--text); }
.card.bad  { border-left-color:var(--bad); background:
             linear-gradient(90deg,var(--bad-soft),transparent 240px), var(--surface);
             color:var(--text); }
.card.good { border-left-color:var(--ok); background:
             linear-gradient(90deg,var(--ok-soft),transparent 240px), var(--surface); }
.card.busy { border-left-color:var(--accent); position:relative; overflow:hidden; }
/* Полоса «идёт работа»: без неё страница с журналом выглядит замершей. */
.card.busy::after { content:""; position:absolute; left:0; right:0; bottom:0;
  height:3px; background:linear-gradient(90deg,transparent,var(--accent),transparent);
  animation:slide 1.6s linear infinite; }
@keyframes slide { from { transform:translateX(-100%); }
                   to   { transform:translateX(100%); } }

.grid { display:grid; grid-template-columns:repeat(auto-fit,minmax(210px,1fr));
        gap:14px; margin-bottom:20px; }
.metric { position:relative; }
.metric b { display:block; font-size:28px; line-height:1.15; margin-bottom:4px;
            letter-spacing:-.02em; }
.metric span { color:var(--muted); font-size:13px; }

.ok { color:var(--ok); } .warn { color:var(--warn); } .bad { color:var(--bad); }
.muted { color:var(--muted); }
.msg { padding:8px 12px; border-left:3px solid var(--line); margin:8px 0;
       background:var(--surface-2); border-radius:6px; line-height:1.5; }
.msg.system { border-left-color:var(--muted); background:var(--surface); }
.hint { color:var(--muted); font-size:13px; }
.login { max-width:430px; margin:80px auto; text-align:center; }

/* Значок состояния — для мест, где слово «включено» тонет в тексте. */
.badge { display:inline-block; padding:2px 9px; border-radius:999px;
         font-size:12px; font-weight:600; border:1px solid transparent; }
.badge.ok { background:var(--ok-soft); border-color:var(--ok); }
.badge.warn { background:var(--warn-soft); border-color:var(--warn); }
.badge.bad { background:var(--bad-soft); border-color:var(--bad); }

/* --- формы ------------------------------------------------------------ */
form.inline { display:flex; gap:10px; margin-top:12px; flex-wrap:wrap; }
input[type=text], input[type=password], input[type=url], textarea, select {
  padding:10px 12px; border-radius:10px; border:1px solid var(--line);
  background:var(--bg); color:var(--text); font:inherit;
  transition:border-color .15s, box-shadow .15s; }
input:focus-visible, textarea:focus-visible, select:focus-visible {
  outline:none; border-color:var(--accent); box-shadow:0 0 0 3px var(--accent-soft); }
form.inline input[type=text], form.inline input[type=password],
form.inline input[type=url] { flex:1 1 240px; }
textarea { width:100%; min-height:70px; resize:vertical; }
/* Поле прямо в ячейке таблицы: ссылка приглашения правится там же,
   где показана, — отдельная страница ради одной строки была бы лишней. */
form.inline-form { display:flex; gap:6px; margin-top:6px; flex-wrap:wrap; }
form.inline-form input[type=url] { flex:1 1 180px; min-width:0;
                                   padding:6px 10px; font-size:13px; }
/* Показ объявления: рамка нужна, чтобы отделить чужой текст от нашего —
   иначе не видно, где кончается интерфейс и начинается сообщение. */
.preview { border:1px solid var(--line); border-radius:10px;
           padding:14px 16px; background:var(--surface-2);
           margin:12px 0; line-height:1.5; overflow-wrap:anywhere; }

button { padding:10px 18px; border-radius:10px; border:none; cursor:pointer;
         background:linear-gradient(135deg,var(--accent),var(--accent-2));
         color:#fff; font:inherit; font-weight:600;
         box-shadow:0 2px 10px var(--accent-soft);
         transition:transform .12s, filter .15s, box-shadow .15s; }
button:hover { filter:brightness(1.06); transform:translateY(-1px); }
button:active { transform:translateY(0); }
button:focus-visible { outline:none; box-shadow:0 0 0 3px var(--accent-soft); }
button.ghost { background:var(--surface-2); color:var(--text); box-shadow:none;
               border:1px solid var(--line); padding:6px 12px; font-size:13px;
               font-weight:500; }
button.ghost:hover { background:var(--surface-3); }
button.danger { background:linear-gradient(135deg,var(--bad),#d9534f);
                box-shadow:0 2px 10px var(--bad-soft); }
button.ghost.danger { background:var(--surface-2); color:var(--bad);
                      border-color:var(--bad); }

.note { padding:12px 15px; border-radius:10px; margin-bottom:16px;
        border:1px solid transparent; font-weight:500; }
.note.good { background:var(--ok-soft); color:var(--ok); border-color:var(--ok); }
.note.bad { background:var(--bad-soft); color:var(--bad); border-color:var(--bad); }

/* Спойлер: им свёрнуто то, что множится само и мешает читать главное
   (системные ссылки подборок). Оформлен карточкой, чтобы не выпадать
   из вида страницы ни в одной теме. */
details.card > summary { cursor:pointer; font-weight:600; list-style:none; }
details.card > summary::-webkit-details-marker { display:none; }
details.card > summary::before { content:"▸ "; color:var(--muted); }
details.card[open] > summary::before { content:"▾ "; }
details.card > summary:hover { color:var(--link); }
details.card > table, details.card > p { margin-top:12px; }

.keyrow { display:grid; grid-template-columns:1fr; gap:6px; padding:13px 0;
          border-bottom:1px solid var(--line); }
.keyrow:last-child { border-bottom:none; }
.keyrow .hint { color:var(--muted); font-size:13px; }

/* Журнал установки: моноширинный, со своей прокруткой — иначе длинные
   строки установщика растягивают страницу по горизонтали. */
pre.log { background:var(--bg); border:1px solid var(--line); border-radius:10px;
          padding:14px; max-height:420px; overflow:auto; font-size:12.5px;
          line-height:1.5; white-space:pre-wrap; word-break:break-word;
          margin:0; color:var(--text); }
code { background:var(--surface-2); padding:1px 6px; border-radius:6px;
       font-size:13px; }

/* Переключатель темы. Кнопка, а не хитрый ползунок: читается без
   объяснений и работает без мыши. */
#theme { background:var(--surface-2); color:var(--text); padding:7px 11px;
         font-size:14px; line-height:1; box-shadow:none;
         border:1px solid var(--line); font-weight:400; }
#theme:hover { background:var(--surface-3); transform:none; }

@media (max-width: 780px) {
  header { padding:10px 14px; gap:10px; }
  /* Разделов много, и на телефоне они не должны занимать пол-экрана:
     строка прокручивается вбок, а не переносится. Своя строка во всю
     ширину: иначе разделы зажаты между названием и кнопкой темы,
     и до дальних приходится возить пальцем через всю шапку. */
  nav { order:3; flex:1 0 100%; flex-wrap:nowrap; overflow-x:auto;
        max-width:100%; scrollbar-width:none; padding-bottom:2px; }
  nav::-webkit-scrollbar { display:none; }
  main { padding:16px 14px 32px; }
  .subnav { padding:7px 14px; flex-wrap:nowrap; overflow-x:auto;
            scrollbar-width:none; }
  .subnav::-webkit-scrollbar { display:none; }
  th, td { padding:9px 10px; }
  /* Роль и «выйти» уходят ПОСЛЕ разделов. Иначе они переносились первыми
     («Суперадминистратор · выйти» шире, чем остаток строки), и разделы
     оказывались третьей строкой — на телефоне это половина экрана
     до начала самой страницы. */
  .who { order:4; flex:1 0 100%; text-align:right; font-size:12px;
         margin-top:-2px; }

  /* Размер под палец. Кнопка «удалить» в строке таблицы была 28px —
     в неё попадали через раз. */
  nav a, .subnav a, button, #theme {
    min-height:40px; display:inline-flex; align-items:center; }
  button.ghost { min-height:36px; }

  /* Широкие таблицы прокручиваются вбок. Прокрутка задана ТАБЛИЦЕ,
     а не карточке: у «Реактора» карточка носит уголки-скобки
     псевдоэлементами за своей границей, и overflow на .card срезал бы
     их вместе с углами. Восстановление display:table у tbody нужно
     потому, что display:block на самой таблице отключает расчёт
     колонок, и они схлопываются в кашу. */
  table:not(.stack) { display:block; overflow-x:auto;
                      -webkit-overflow-scrolling:touch; }
  table:not(.stack) > tbody { display:table; width:100%; min-width:540px; }
  /* Липкая шапка внутри боковой прокрутки бессмысленна. */
  th { position:static; }

  /* Журнал установки занимал почти весь экран телефона. */
  pre.log { max-height:260px; }
  .login { margin:36px auto; }
}

/* Телефон, а не планшет: на 700px пять колонок ещё читаются,
   на 360px — уже нет. */
@media (max-width: 560px) {
  /* Строка таблицы разворачивается в карточку «поле: значение».
     Имя поля берётся из data-label самой разметки — иначе заголовок
     таблицы, который здесь скрыт, пришлось бы дублировать в CSS
     и чинить в двух местах при каждом изменении столбцов. */
  table.stack, table.stack > tbody, table.stack tr, table.stack td {
    display:block; width:auto; }
  table.stack { min-width:0; overflow:visible; }
  table.stack > thead { display:none; }
  table.stack tr { border:1px solid var(--line); border-radius:10px;
                   background:var(--surface-2); margin-bottom:10px;
                   padding:4px 0; }
  table.stack tr:last-child { margin-bottom:0; }
  /* Подпись и значение в одну строку, а не одно над другим: в столбик
     каждое поле занимало почти сто точек, и один пользователь выходил
     длиннее экрана — а их дюжина. */
  table.stack td { border:none; padding:6px 13px; display:flex;
                   flex-wrap:wrap; justify-content:space-between;
                   align-items:baseline; gap:10px; }
  table.stack td::before { content:attr(data-label); display:inline;
                           flex:0 0 auto; color:var(--muted);
                           font-size:11.5px; text-transform:uppercase;
                           letter-spacing:.05em; }
  /* Форма (пояс, время, кнопка) — на свою строку внутри ячейки. */
  table.stack td > form.inline { flex:1 0 100%; margin-top:6px; }
  table.stack td:empty { display:none; }

  /* Плитки сводки: в одну колонку три карточки занимали весь экран. */
  .grid { grid-template-columns:repeat(2, 1fr); gap:10px; }
  .metric b { font-size:22px; }
  .card { padding:14px 15px; }
  /* Подменю перестаёт липнуть: шапка на телефоне высокая, и второй
     липкий ряд с тем же top:0 просто уезжал под неё при прокрутке. */
  .subnav { position:static; }
  h1 { font-size:19px; }
}

/* Уважение к системной настройке: анимация полосы «идёт работа»
   выключается, если человек попросил меньше движения. */
@media (prefers-reduced-motion: reduce) {
  * { animation:none !important; transition:none !important; }
}
"""

THEME_STYLE = """
/* --------------------------------------------------------------------------
   Темы оформления (с 4.9.7)

   Светлая и тёмная — рабочие: их задача не мешать. «Матрица» и «Реактор» —
   для тех, кто держит панель открытой на втором экране: там важнее, чтобы
   состояние было видно от двери, чем плотность текста.

   Тема меняет ТОЛЬКО оформление: те же переменные, та же разметка, никакой
   отдельной вёрстки. Иначе каждая новая страница панели требовала бы
   правки в четырёх местах, и темы разъехались бы к третьему выпуску.
   -------------------------------------------------------------------------- */

/* ===== Матрица =========================================================== */
[data-theme="matrix"] {
  --bg: #000; --surface: #04140a; --surface-2: #062112; --surface-3: #0a3018;
  --text: #b9ffcf; --muted: #4fbf7d; --line: #0d4a24;
  --link: #46ff9c; --link-dim: #2fd47e;
  --accent: #22ff88; --accent-2: #0aff5a;
  --ok: #37ff8b; --warn: #d8ff4a; --bad: #ff5f5f;
  --ok-soft: rgba(55,255,139,.12); --warn-soft: rgba(216,255,74,.12);
  --bad-soft: rgba(255,95,95,.14); --accent-soft: rgba(34,255,136,.16);
  --shadow: 0 0 0 1px rgba(34,255,136,.12), 0 0 28px rgba(34,255,136,.10);
  --shadow-sm: 0 0 0 1px rgba(34,255,136,.10);
  --radius: 4px;
  color-scheme: dark;
}
[data-theme="matrix"] body {
  font-family: "JetBrains Mono", "Fira Code", "Cascadia Mono", Consolas,
               "Liberation Mono", monospace;
  text-shadow: 0 0 6px rgba(34,255,136,.25);
}
/* Дождь символов рисуется на canvas за содержимым: разметку он не трогает
   и снимается вместе с темой. */
#rain { position:fixed; inset:0; z-index:0; opacity:.16; pointer-events:none; }
[data-theme="matrix"] header, [data-theme="matrix"] main { position:relative; z-index:1; }
[data-theme="matrix"] header { background:rgba(4,20,10,.86);
  backdrop-filter:blur(2px); border-bottom:1px solid var(--line); }
[data-theme="matrix"] .card { border:1px solid var(--line); background:rgba(4,20,10,.82); }
[data-theme="matrix"] .card:hover { border-color:var(--accent); }
[data-theme="matrix"] h1::before { content:"> "; color:var(--accent); }
[data-theme="matrix"] h1::after {
  content:"_"; animation:blink 1.1s step-end infinite; color:var(--accent); }
@keyframes blink { 50% { opacity:0; } }
[data-theme="matrix"] nav a.active { background:var(--surface-3); color:var(--accent);
  box-shadow:inset 0 0 0 1px var(--accent); }
[data-theme="matrix"] .subnav { background:rgba(4,20,10,.9); }
[data-theme="matrix"] .subnav a.active { color:var(--accent);
  box-shadow:inset 0 0 0 1px var(--line); }
[data-theme="matrix"] th { text-transform:uppercase; letter-spacing:.12em;
  color:var(--accent); background:rgba(10,48,24,.6); }
[data-theme="matrix"] a { text-decoration:underline dotted; }
[data-theme="matrix"] .metric b { color:var(--accent);
  text-shadow:0 0 12px rgba(34,255,136,.5); }
[data-theme="matrix"] table, [data-theme="matrix"] pre.log {
  border:1px solid var(--line); }
[data-theme="matrix"] button { background:transparent; color:var(--accent);
  border:1px solid var(--accent); box-shadow:none; text-transform:uppercase;
  letter-spacing:.08em; font-size:13px; }
[data-theme="matrix"] button:hover { background:var(--accent-soft);
  box-shadow:0 0 14px var(--accent-soft); }
[data-theme="matrix"] .badge { border-radius:2px; }
/* Тонкая полоса развёртки — как на старом мониторе, но без мельтешения. */
[data-theme="matrix"] main::after {
  content:""; position:fixed; left:0; right:0; height:120px; z-index:2;
  pointer-events:none; background:linear-gradient(180deg,
    transparent, rgba(34,255,136,.05), transparent);
  animation:sweep 7s linear infinite; }
@keyframes sweep { from { top:-120px; } to { top:100%; } }

/* ===== Реактор =========================================================== */
[data-theme="ark"] {
  --bg: #060d16; --surface: rgba(12,24,38,.86); --surface-2: rgba(18,34,52,.9);
  --surface-3: rgba(24,44,66,.95);
  --text: #dff2ff; --muted: #7fa6c4; --line: rgba(94,214,255,.22);
  --link: #5ed6ff; --link-dim: #8fc6e6;
  --accent: #37c8ff; --accent-2: #ffb648;
  --ok: #4ce0b0; --warn: #ffb648; --bad: #ff6b7a;
  --ok-soft: rgba(76,224,176,.14); --warn-soft: rgba(255,182,72,.14);
  --bad-soft: rgba(255,107,122,.14); --accent-soft: rgba(55,200,255,.16);
  --shadow: 0 0 0 1px rgba(55,200,255,.16), 0 10px 40px rgba(0,0,0,.5);
  --shadow-sm: 0 0 0 1px rgba(55,200,255,.14);
  --radius: 2px;
  color-scheme: dark;
}
/* Сетка под интерфейсом: она даёт ощущение приборной панели и при этом
   ничего не весит — два повторяющихся градиента. */
[data-theme="ark"] body {
  background-image:
    linear-gradient(rgba(55,200,255,.05) 1px, transparent 1px),
    linear-gradient(90deg, rgba(55,200,255,.05) 1px, transparent 1px),
    radial-gradient(circle at 50% -10%, rgba(55,200,255,.16), transparent 60%);
  background-size: 44px 44px, 44px 44px, 100% 100%;
}
[data-theme="ark"] header { background:rgba(6,13,22,.9); backdrop-filter:blur(6px); }
[data-theme="ark"] .card { backdrop-filter:blur(4px); border:1px solid var(--line);
  position:relative; }
/* Уголки-скобки: та самая деталь, из-за которой интерфейс читается
   как приборный, а не как сайт. */
[data-theme="ark"] .card::before, [data-theme="ark"] .card::after {
  content:""; position:absolute; width:14px; height:14px; pointer-events:none;
  border:1px solid var(--accent); opacity:.7; }
[data-theme="ark"] .card::before { top:-1px; left:-1px;
  border-right:none; border-bottom:none; }
[data-theme="ark"] .card::after { bottom:-1px; right:-1px;
  border-left:none; border-top:none; }
[data-theme="ark"] .metric b { color:var(--accent);
  text-shadow:0 0 18px rgba(55,200,255,.45); font-variant-numeric:tabular-nums;
  font-family:"JetBrains Mono",Consolas,monospace; }
/* Полоска под метрикой — «шкала прибора»: заполняется при появлении. */
[data-theme="ark"] .metric::after { content:""; position:absolute; left:20px;
  right:20px; bottom:12px; height:2px; background:var(--accent); opacity:.5;
  transform-origin:left; animation:fill .8s ease-out both; }
@keyframes fill { from { transform:scaleX(0); } to { transform:scaleX(1); } }
[data-theme="ark"] h1 { text-transform:uppercase; letter-spacing:.08em;
  font-size:19px; }
[data-theme="ark"] h1::before { content:"// "; color:var(--accent); opacity:.7; }
[data-theme="ark"] .card:hover { transform:translateY(-2px);
  border-color:var(--accent); }
[data-theme="ark"] th { color:var(--accent); letter-spacing:.1em; }
[data-theme="ark"] nav a.active { background:transparent; color:var(--accent);
  box-shadow:inset 0 0 0 1px var(--accent), 0 0 16px var(--accent-soft); }
[data-theme="ark"] .subnav { background:rgba(6,13,22,.7); backdrop-filter:blur(6px); }
[data-theme="ark"] .subnav a.active { color:var(--accent); background:transparent;
  box-shadow:inset 0 0 0 1px var(--line); }
[data-theme="ark"] button { background:linear-gradient(135deg,
  rgba(55,200,255,.18), rgba(255,182,72,.14)); color:var(--text);
  border:1px solid var(--accent); text-transform:uppercase; letter-spacing:.06em;
  font-size:13px; }
[data-theme="ark"] button.danger { border-color:var(--bad);
  background:linear-gradient(135deg, rgba(255,107,122,.2), transparent); }
[data-theme="ark"] .brand::before { animation:pulse 2.4s ease-in-out infinite; }
@keyframes pulse {
  0%,100% { box-shadow:0 0 0 4px var(--accent-soft); }
  50% { box-shadow:0 0 0 9px rgba(55,200,255,.05); } }
[data-theme="ark"] header::before {
  background:linear-gradient(90deg,var(--accent),var(--accent-2),var(--accent));
  background-size:200% 100%; animation:slide-x 6s linear infinite; }
@keyframes slide-x { to { background-position:200% 0; } }

/* ===== Общее для «живых» тем ============================================ */
/* Карточки проявляются по очереди: на длинной странице это показывает
   порядок чтения, а не просто украшает. */
[data-theme="matrix"] .card, [data-theme="ark"] .card {
  animation:rise .45s ease-out both; }
[data-theme="matrix"] .card:nth-child(2), [data-theme="ark"] .card:nth-child(2) { animation-delay:.05s; }
[data-theme="matrix"] .card:nth-child(3), [data-theme="ark"] .card:nth-child(3) { animation-delay:.1s; }
[data-theme="matrix"] .card:nth-child(4), [data-theme="ark"] .card:nth-child(4) { animation-delay:.15s; }
[data-theme="matrix"] .grid .card, [data-theme="ark"] .grid .card { animation-delay:.05s; }
@keyframes rise { from { opacity:0; transform:translateY(10px); }
                  to   { opacity:1; transform:none; } }
[data-theme="matrix"] tr:hover td, [data-theme="ark"] tr:hover td {
  box-shadow:inset 2px 0 0 var(--accent); }

@media (prefers-reduced-motion: reduce) {
  #rain { display:none; }
  [data-theme="matrix"] main::after { display:none; }
}
"""

# Тема выбирается до отрисовки, иначе страница мигает тёмной и лишь потом
# становится светлой. Скрипт крошечный и стоит в head намеренно.
THEME_SCRIPT = """
(function () {
  try {
    var known = ['light', 'dark', 'matrix', 'ark'];
    var saved = localStorage.getItem('radar-theme');
    if (known.indexOf(saved) < 0) {
      saved = window.matchMedia &&
              window.matchMedia('(prefers-color-scheme: light)').matches
              ? 'light' : 'dark';
    }
    document.documentElement.setAttribute('data-theme', saved);
  } catch (e) { /* приватный режим: остаётся тема по умолчанию */ }
})();
"""

THEME_TOGGLE = """
(function () {
  var button = document.getElementById('theme');
  if (!button) { return; }
  var root = document.documentElement;
  var themes = [
    { key: 'light',  icon: '\u2600', name: 'Светлая' },
    { key: 'dark',   icon: '\u263e', name: 'Тёмная' },
    { key: 'matrix', icon: '\u2593', name: 'Матрица' },
    { key: 'ark',    icon: '\u25cf', name: 'Реактор' }
  ];
  function index() {
    var now = root.getAttribute('data-theme');
    for (var i = 0; i < themes.length; i++) {
      if (themes[i].key === now) { return i; }
    }
    return 1;
  }
  function paint() {
    var item = themes[index()];
    button.textContent = item.icon;
    button.title = 'Тема: ' + item.name + ' — нажмите, чтобы сменить';
    document.dispatchEvent(new CustomEvent('radar-theme', { detail: item.key }));
  }
  paint();
  button.addEventListener('click', function () {
    var next = themes[(index() + 1) % themes.length].key;
    root.setAttribute('data-theme', next);
    try { localStorage.setItem('radar-theme', next); } catch (e) {}
    paint();
  });
})();
"""

# Оживление интерфейса. Всё здесь необязательное: если скрипт не выполнится,
# панель останется полностью рабочей — цифры просто не будут набегать,
# а фон останется без дождя. Поэтому ни одна проверка прав, ни одна форма
# на этот код не опирается.
LIVE_SCRIPT = """
(function () {
  var root = document.documentElement;
  var calm = window.matchMedia &&
             window.matchMedia('(prefers-reduced-motion: reduce)').matches;

  /* Счётчики: цифра набегает от нуля. Только там, где это действительно
     число, — иначе «4.9.7» превратилось бы в мусор. */
  function count() {
    if (calm) { return; }
    var nodes = document.querySelectorAll('.metric b');
    for (var i = 0; i < nodes.length; i++) {
      (function (node) {
        var raw = (node.textContent || '').trim();
        if (!/^[0-9\u00a0 ]+$/.test(raw)) { return; }
        var target = parseInt(raw.replace(/[^0-9]/g, ''), 10);
        if (!target || target > 1000000) { return; }
        var started = null;
        var grouped = /[\u00a0 ]/.test(raw);
        function step(now) {
          if (!started) { started = now; }
          var part = Math.min(1, (now - started) / 700);
          var value = Math.floor(target * (1 - Math.pow(1 - part, 3)));
          node.textContent = grouped ? value.toLocaleString('ru-RU') : String(value);
          if (part < 1) { requestAnimationFrame(step); }
        }
        node.textContent = '0';
        requestAnimationFrame(step);
      })(nodes[i]);
    }
  }

  /* Дождь символов — только в теме «Матрица». Рисуется на canvas позади
     содержимого: разметку не трогает и снимается вместе с темой. */
  var canvas = null, timer = null, onResize = null;
  function stopRain() {
    if (timer) { cancelAnimationFrame(timer); timer = null; }
    if (onResize) { window.removeEventListener('resize', onResize); onResize = null; }
    if (canvas) { canvas.remove(); canvas = null; }
  }
  function startRain() {
    if (calm || canvas) { return; }
    canvas = document.createElement('canvas');
    canvas.id = 'rain';
    document.body.appendChild(canvas);
    var context = canvas.getContext('2d');
    if (!context) { stopRain(); return; }
    var glyphs = '01\u0410\u0411\u0412\u0413\u0414ABCDEF<>[]{}/|=+*';
    var columns = [], step = 16, last = 0;
    onResize = function () {
      canvas.width = window.innerWidth;
      canvas.height = window.innerHeight;
      columns = [];
      for (var x = 0; x < canvas.width / step; x++) {
        columns.push(Math.random() * canvas.height);
      }
    };
    onResize();
    window.addEventListener('resize', onResize);
    function frame(now) {
      timer = requestAnimationFrame(frame);
      if (now - last < 55) { return; }   /* ~18 кадров: дождь, а не мельтешение */
      last = now;
      context.fillStyle = 'rgba(0,0,0,.10)';
      context.fillRect(0, 0, canvas.width, canvas.height);
      context.fillStyle = '#22ff88';
      context.font = step + 'px monospace';
      for (var i = 0; i < columns.length; i++) {
        var glyph = glyphs.charAt(Math.floor(Math.random() * glyphs.length));
        context.fillText(glyph, i * step, columns[i]);
        columns[i] = (columns[i] > canvas.height && Math.random() > 0.975)
          ? 0 : columns[i] + step;
      }
    }
    timer = requestAnimationFrame(frame);
  }

  function sync(theme) {
    if (theme === 'matrix') { startRain(); } else { stopRain(); }
  }
  document.addEventListener('radar-theme', function (event) { sync(event.detail); });
  /* Вкладку убрали из виду — гасим анимацию: панель часто висит фоном,
     и жечь батарею ради невидимого дождя незачем. */
  document.addEventListener('visibilitychange', function () {
    if (document.hidden) { stopRain(); }
    else { sync(root.getAttribute('data-theme')); }
  });
  sync(root.getAttribute('data-theme'));
  count();
})();
"""

PANEL_SECURITY_HEADERS = (
    ("X-Content-Type-Options", "nosniff"),
    ("X-Frame-Options", "DENY"),
    ("Referrer-Policy", "strict-origin-when-cross-origin"),
)

PANEL_CSP = (
    "default-src 'self'; "
    "script-src 'self' 'unsafe-inline' https://telegram.org; "
    "style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data:; "
    "font-src 'self' data:; "
    "connect-src 'self'; "
    "frame-src 'self' https://oauth.telegram.org; "
    "object-src 'none'; "
    "base-uri 'self'; "
    "form-action 'self'"
)

HSTS_MAX_AGE = 31536000


def panel_headers(*, https: bool = False, csp: bool = True) -> dict[str, str]:
    """Базовые защитные заголовки ответов веб-панели.

    CSP разрешает встроенные стили и скрипты самой панели (темы, счётчики,
    анимация «Матрицы», формы) и виджет входа Telegram; всё прочее остаётся
    в пределах origin. HSTS добавляется только при HTTPS.
    """
    headers = dict(PANEL_SECURITY_HEADERS)
    if csp:
        headers["Content-Security-Policy"] = PANEL_CSP
    if https:
        headers["Strict-Transport-Security"] = (
            f"max-age={HSTS_MAX_AGE}; includeSubDomains"
        )
    return headers
