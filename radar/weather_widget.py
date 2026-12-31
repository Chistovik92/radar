"""Погодный виджет Telegram: HTML/CSS/SVG в стиле погодной картинки.

Вместо статичного PNG в сообщение уходит один раз HTML-шаблон, а каждая
сводка записывается в chat_data этого сообщения. Обновление меняет только
данные (editMessageWidgetData) — само сообщение не множится, уведомлений
и метки «изменено» нет, а клиент сам перерисовывает виджет.

Разметка повторяет radar/weather_image.py: градиент неба по местному
времени локации, крупная температура, ветер со стрелкой, фаза луны и
почасовая лента. Картинка сюда НЕ встраивается: у виджета лимит 4 КБ
после zlib уровня 9, а PNG весит ~38 КБ.

Если канал не поддерживает виджеты (не Telegram, группа, не включён
флаг weather_widget или Telegram отверг sendWidget), вызывающий код
честно откатывается на обычную картинку/текст через weather.deliver().
"""

# --------------------------------------------------------------------------
# Система «Радар» — мониторинг городских угроз и аварий ЖКХ
# Автор: SecretHero · https://github.com/Chistovik92/radar
# Лицензия: GPL-3.0
# --------------------------------------------------------------------------

from __future__ import annotations

import json
import logging
import time
import zlib
from typing import Any

from . import astro, i18n, weather

log = logging.getLogger("radar.weather_widget")

# Лимиты Bot API 10.4 для HTML виджета.
MAX_HTML_BYTES = 32768
MAX_ZLIB_BYTES = 4096
MAX_DATA_BYTES = 1024

# Фон по времени суток — сохранены цвета из weather_image.SKIES.
SKIES = {
    "night": ("#161a36", "#2c2c5c", "ночь"),
    "dawn": ("#483e74", "#d68274", "рассвет"),
    "day": ("#3a78c8", "#80baec", "день"),
    "dusk": ("#36346c", "#c46e6c", "закат"),
}

PALETTES = {
    "light": {
        "text": "#12223e",
        "muted": "#3a547c",
        "warm": "#c66a14",
        "cold": "#1a60a8",
        "rain": "#1868b4",
        "panel": "rgba(255,255,255,.52)",
    },
    "dark": {
        "text": "#ffffff",
        "muted": "#b7c0d6",
        "warm": "#ffba5c",
        "cold": "#8cc8ff",
        "rain": "#80beff",
        "panel": "rgba(16,18,38,.52)",
    },
}


def sky_for(data: weather.Weather) -> str:
    """Время суток в точке локации: ночь / рассвет / день / закат."""
    from . import weather_image

    return weather_image.sky_for(data)


def palette_for(sky: str) -> dict[str, str]:
    return PALETTES["light" if sky == "day" else "dark"]


def _temp(value: float | None) -> str:
    return f"{round(value):d}°" if value is not None else "—"


def _wind_arrow(degrees: float | None) -> str:
    """Поворот стрелки: метео-направление «откуда» → «куда дует»."""
    return f"rotate({(float(degrees or 0) + 180) % 360:.0f})"


def _moon_svg(moon: Any, radius: int = 8) -> str:
    """Фаза луны тем же приёмом, что и в картинке: диск + терминатор."""
    illum = max(0.0, min(1.0, float(moon.illumination)))
    if illum < 0.02:
        return ""
    cx = cy = radius + 1
    disc = "#eceef8"
    dark = "#222644"
    out = [f'<circle cx="{cx}" cy="{cy}" r="{radius}" fill="{disc}"/>']
    if illum <= 0.98:
        # Половина диска всегда в тени; сторона зависит от роста/убывания.
        sweep = 1 if moon.waxing else 0
        out.append(
            f'<path d="M {cx} {cy-radius} A {radius} {radius} 0 0 {sweep} '
            f'{cx} {cy+radius} Z" fill="{dark}"/>'
        )
        half = max(1, radius * abs(1 - 2 * illum))
        fill = dark if illum < 0.5 else disc
        out.append(
            f'<ellipse cx="{cx}" cy="{cy}" rx="{half:.1f}" ry="{radius}" '
            f'fill="{fill}"/>'
        )
    return f'<svg width="{2*(radius+1)}" height="{2*(radius+1)}">' + "".join(out) + "</svg>"


def _weather_icon(code: int | None, day: bool, lang: str) -> str:
    """SVG-значок погоды в стиле weather_image.weather_icon."""
    value = int(code) if code is not None else 0
    cloud = (
        '<path d="M7 24h26a6 6 0 0 0 0-12 9 9 0 0 0-17-2 7 7 0 0 0-9 14z" '
        'fill="#d6deee"/>'
    )
    cloud_fog = (
        '<path d="M7 22h26a6 6 0 0 0 0-12 9 9 0 0 0-17-2 7 7 0 0 0-9 14z" '
        'fill="#c4cde0"/>'
    )
    cloud_storm = (
        '<path d="M7 22h26a6 6 0 0 0 0-12 9 9 0 0 0-17-2 7 7 0 0 0-9 14z" '
        'fill="#96a0ba"/>'
    )
    rain = (
        '<path d="M13 27l-2 6M20 27l-2 6M27 27l-2 6" stroke="#80beff" '
        'stroke-width="2.5" stroke-linecap="round"/>'
    )
    snow = (
        '<path d="M13 30h4M15 28v4M20 30h4M22 28v4M27 30h4M29 28v4" '
        'stroke="#eef6ff" stroke-width="2" stroke-linecap="round"/>'
    )
    sun = '<circle cx="20" cy="19" r="7" fill="#ffce54"/>'
    moon = '<path d="M21 11a8 8 0 1 0 6 13 7 7 0 1 1-6-13z" fill="#e8ecfa"/>'
    light = sun if day else moon

    if value in (0, 1):
        body = light
    elif value == 2:
        body = light + cloud
    elif value == 3:
        body = cloud
    elif value in (45, 48):
        body = (
            cloud_fog
            + '<path d="M10 27h20M13 31h14" stroke="#c4cde0" '
              'stroke-width="2" stroke-linecap="round"/>'
        )
    elif 71 <= value <= 77 or value in (85, 86):
        body = cloud + snow
    elif value in (95, 96, 99):
        body = (
            cloud_storm
            + '<path d="M21 25l-4 9h5l-2 6 7-10h-5z" fill="#ffce54"/>'
        )
    else:
        body = cloud + rain

    return '<svg viewBox="0 0 40 40" width="40" height="40">' + body + "</svg>"


def state(
    data: weather.Weather,
    title: str = "",
    lang: str = "ru",
) -> dict[str, Any]:
    """Сжимает сводку до JSON для chat_data (≤ 1024 байта)."""
    from . import weather_image

    sky = sky_for(data)
    colors = palette_for(sky)
    top_color, bottom_color, sky_name = SKIES[sky]
    moon = astro.moon(lang=lang)
    clean_title = weather_image._strip_tags(title).lstrip("📍 ").strip()
    if not clean_title:
        clean_title = i18n.t("weather.image.title", lang, "Погода")
    name, _icon = weather.describe(data.code, data.is_day, lang)

    payload: dict[str, Any] = {
        "t": clean_title[:44],
        "s": sky,
        "sy": i18n.t(f"weather.sky.{sky}", lang, sky_name),
        "a": top_color,
        "b": bottom_color,
        "c": colors["text"],
        "p": colors["panel"],
        "r": colors["rain"],
        "warm": colors["warm"],
        "cold": colors["cold"],
        "k": data.code,
        "d": 1 if data.is_day else 0,
        "v": round(data.temp) if data.temp is not None else None,
        "desc": name.capitalize(),
        "w": round(data.wind) if data.wind is not None else None,
        "wd": data.wind_dir,
        "u": i18n.t("weather.image.ms", lang, "м/с"),
        "g": round(data.gusts) if data.gusts is not None else None,
        "h": data.humidity,
        "press": round(data.pressure * 0.75006) if data.pressure is not None else None,
        "st": data.sunrise,
        "ss": data.sunset,
        "mn": moon.name,
        "mi": round(moon.illumination * 100),
        "mw": 1 if moon.waxing else 0,
        "now": i18n.t("weather.image.now", lang, "сейчас"),
        "hr": [
            [h.label, round(h.temp), h.probability, h.code, 1 if h.day else 0]
            for h in (data.hourly or [])[:8]
        ],
    }
    return payload


def encode_state(data: weather.Weather, title: str = "", lang: str = "ru") -> str:
    """Готовое значение chat_data; при переполнении урезает почасовую ленту."""
    payload = state(data, title, lang)
    for limit in (8, 6, 4, 2, 0):
        payload["hr"] = payload["hr"][:limit]
        raw = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
        if len(raw.encode("utf-8")) <= MAX_DATA_BYTES:
            return raw
    # Крайний случай: оставляем только самое важное.
    for key in ("hr", "mn", "st", "ss", "press", "h", "g", "lt"):
        payload.pop(key, None)
    return json.dumps(payload, ensure_ascii=False, separators=(",", ":"))[:MAX_DATA_BYTES // 2]


# HTML-шаблон: фиксированный код, меняется только chat_data.
# Вписывает данные через текстовые узлы (textContent), без innerHTML из state,
# чтобы пользовательский заголовок локации не мог стать разметкой.
HTML = """<!doctype html><html><head><meta charset="utf-8"><style>
*{box-sizing:border-box}body{margin:0;font-family:system-ui,sans-serif;color:var(--c,#12223e)}
.w{padding:10px 12px 12px;background:linear-gradient(180deg,var(--a,#3a78c8),var(--b,#80baec));border-radius:14px}
.h{display:flex;align-items:center;gap:6px;font-size:15px;font-weight:700}
.pin{width:12px;height:12px;display:inline-block;background:currentColor;clip-path:polygon(50% 100%,0 38%,0 30%,15% 8%,35% 0,65% 0,85% 8%,100% 30%,100% 38%)}
.sub{font-size:11px;opacity:.76;margin:2px 0 4px 18px}
.top{display:flex;justify-content:space-between;align-items:flex-start;padding:2px 0 6px}
.big{font-size:62px;font-weight:700;line-height:1;letter-spacing:-2px}
.desc{font-size:13px;margin-top:4px}
.meted{font-size:11px;line-height:1.5;opacity:.85;margin-top:4px}
.right{text-align:right;min-width:110px}
.ic{display:flex;justify-content:flex-end}
.sun{font-size:11px;opacity:.8;margin-top:4px}
.moon{display:flex;align-items:center;justify-content:flex-end;gap:4px;font-size:10px;opacity:.8}
.panel{background:var(--p,rgba(255,255,255,.5));border-radius:16px;padding:8px 4px;margin-top:6px;display:flex}
.col{flex:1;text-align:center;font-size:11px}
.tm{opacity:.72;font-size:10px}
.ci{height:28px;display:flex;align-items:center;justify-content:center}
.tp{font-weight:700;font-size:13px}
.pr{color:var(--r,#1868b4);font-size:10px;min-height:13px}
</style></head><body><div class="w" id="w"></div><script>
var W=window.TelegramWidget;
function el(tag,cls,txt){var n=document.createElement(tag);if(cls)n.className=cls;if(txt!=null)n.textContent=txt;return n}
function icon(code,day){
 var ns='http://www.w3.org/2000/svg',s=document.createElementNS(ns,'svg');
 s.setAttribute('viewBox','0 0 40 40');s.setAttribute('width','36');s.setAttribute('height','36');
 var c='#d6deee',rain='#80beff';
 function path(d,fill,stroke,sw){var p=document.createElementNS(ns,'path');p.setAttribute('d',d);
  if(fill)p.setAttribute('fill',fill);if(stroke){p.setAttribute('stroke',stroke);p.setAttribute('stroke-width',sw||'2.5');p.setAttribute('stroke-linecap','round')}s.appendChild(p)}
 function circle(x,y,r,f){var o=document.createElementNS(ns,'circle');o.setAttribute('cx',x);o.setAttribute('cy',y);o.setAttribute('r',r);o.setAttribute('fill',f);s.appendChild(o)}
 var cloud='M7 24h26a6 6 0 0 0 0-12 9 9 0 0 0-17-2 7 7 0 0 0-9 14z';
 if(code==0||code==1){if(day)circle(20,19,7,'#ffce54');else path('M21 11a8 8 0 1 0 6 13 7 7 0 1 1-6-13z','#e8ecfa')}
 else if(code==2){if(day)circle(20,19,7,'#ffce54');else path('M21 11a8 8 0 1 0 6 13 7 7 0 1 1-6-13z','#e8ecfa');path(cloud,c)}
 else if(code==3)path(cloud,c);
 else if(code==45||code==48){path('M7 22h26a6 6 0 0 0 0-12 9 9 0 0 0-17-2 7 7 0 0 0-9 14z','#c4cde0');path('M10 27h20M13 31h14',null,'#c4cde0','2')}
 else if((code>=71&&code<=77)||code==85||code==86){path(cloud,c);path('M13 30h4M15 28v4M20 30h4M22 28v4M27 30h4M29 28v4',null,'#eef6ff','2')}
 else if(code==95||code==96||code==99){path('M7 22h26a6 6 0 0 0 0-12 9 9 0 0 0-17-2 7 7 0 0 0-9 14z','#96a0ba');path('M21 25l-4 9h5l-2 6 7-10h-5z','#ffce54')}
 else{path(cloud,c);path('M13 27l-2 6M20 27l-2 6M27 27l-2 6',null,rain,'2.5')}
 return s}
function moonSvg(i,w){var ns='http://www.w3.org/2000/svg',r=7,s=document.createElementNS(ns,'svg');
 s.setAttribute('width','16');s.setAttribute('height','16');
 var g=document.createElementNS(ns,'circle');g.setAttribute('cx','8');g.setAttribute('cy','8');g.setAttribute('r',r);g.setAttribute('fill','#eceef8');s.appendChild(g);
 if(i<=2)return '';
 var p=document.createElementNS(ns,'path');p.setAttribute('d','M8 1 A 7 7 0 0 '+(w?1:0)+' 8 15 Z');p.setAttribute('fill','#222644');s.appendChild(p);
 var e=document.createElementNS(ns,'ellipse');e.setAttribute('cx','8');e.setAttribute('cy','8');
 e.setAttribute('rx',Math.max(1,r*Math.abs(1-2*i/100)).toFixed(1));e.setAttribute('ry',r);
 e.setAttribute('fill',i<50?'#222644':'#eceef8');s.appendChild(e);return s}
function render(){var root=document.getElementById('w'),d=null;
 try{d=JSON.parse(W.chatData)}catch(e){}
 if(!d){root.textContent='…';return}
 root.style.setProperty('--a',d.a);root.style.setProperty('--b',d.b);
 root.style.setProperty('--c',d.c);root.style.setProperty('--p',d.p);root.style.setProperty('--r',d.r);
 root.textContent='';
 var h=el('div','h');h.appendChild(el('span','pin'));h.appendChild(el('span','',d.t));root.appendChild(h);
 root.appendChild(el('div','sub',(d.lt||'')+' · '+d.sy));
 var top=el('div','top'),left=el('div');
 var big=el('div','big',(d.v==null?'—':d.v)+'°');big.style.color=d.v!=null&&d.v>=20?d.warm:d.v!=null&&d.v<=0?d.cold:d.c;
 left.appendChild(big);left.appendChild(el('div','desc',d.desc||''));
 if(d.w!=null){var arrow=el('span','','➤ ');arrow.style.display='inline-block';arrow.style.transform='rotate('+((d.wd||0)+180)%360+'deg)';
  var met=el('div','meted');met.appendChild(arrow);met.appendChild(document.createTextNode(d.w+' '+d.u+(d.g!=null?' · порывы '+d.g+' '+d.u:'')+(d.h!=null?' · '+d.h+'%':'')+(d.press!=null?' · '+d.press+' мм':'')));
  left.appendChild(met)}
 top.appendChild(left);
 var right=el('div','right'),ic=el('div','ic');ic.appendChild(icon(d.k,d.d));right.appendChild(ic);
 right.appendChild(el('div','sun','↑ '+(d.sr||'—')+'   ↓ '+(d.ss||'—')));
 var mn=el('div','moon');mn.appendChild(moonSvg(d.mi,d.mw));mn.appendChild(el('span','',d.mn+' '+d.mi+'%'));right.appendChild(mn);
 top.appendChild(right);root.appendChild(top);
 var panel=el('div','panel');
 (d.hr||[]).forEach(function(x,i){var col=el('div','col');
  col.appendChild(el('div','tm',i==0?d.now:x[0]));var ci=el('div','ci');ci.appendChild(icon(x[3],x[4]));col.appendChild(ci);
  var tp=el('div','tp',x[1]+'°');tp.style.color=x[1]>=20?d.warm:x[1]<=0?d.cold:d.c;col.appendChild(tp);
  col.appendChild(el('div','pr',x[2]>=20?x[2]+'%':''));panel.appendChild(col)});
 root.appendChild(panel);
 if(typeof W.ready==='function')W.ready()}
W.onEvent('chatDataChanged',render);render();
</script></body></html>"""


def html_size() -> tuple[int, int]:
    """(байты HTML, байты после zlib 9) — для проверки лимита Bot API."""
    raw = HTML.encode("utf-8")
    return len(raw), len(zlib.compress(raw, 9))


def pack(data: weather.Weather, title: str = "", lang: str = "ru") -> str:
    """chat_data, готовый к отправке/обновлению (синоним encode_state)."""
    return encode_state(data, title, lang)


# --- привязка виджета к сообщению ------------------------------------------
# Одна запись на (пользователь, индекс кластера локаций): при следующей
# сводке обновляем chat_data существующего сообщения вместо нового поста.
# Хранится в таблице meta, поэтому переживает перезапуск контейнера.

META_PREFIX = "weather_widget:"
# Неудачная привязка (например, старый клиент без виджетов) не должна
# заставлять каждый цикл рассылки лезть в БД и получать новый отказ.
FAIL_COOLDOWN = 3600

_BINDINGS: dict[tuple[str, int], tuple[int, int, float]] = {}
_FAILED: dict[tuple[str, int], float] = {}


def _key(chat_id: int | str, cluster: int) -> str:
    return f"{META_PREFIX}{chat_id}:{cluster}"


def _index(chat_id: int | str, cluster: int) -> tuple[str, int]:
    return str(chat_id), cluster


def forget_bindings() -> None:
    """Сброс кэша (в тестах и при смене базы)."""
    _BINDINGS.clear()
    _FAILED.clear()


async def get_binding(chat_id: int | str, cluster: int = 0) -> tuple[int, int] | None:
    """Возвращает (chat_id, message_id) ранее отправленного виджета."""
    idx = _index(chat_id, cluster)
    cached = _BINDINGS.get(idx)
    if cached is not None:
        return cached[0], cached[1]

    from . import storage

    try:
        raw = await storage.meta_get(_key(chat_id, cluster))
    except Exception:  # noqa: BLE001
        log.debug("Привязка виджета не прочитана", exc_info=True)
        return None
    if not isinstance(raw, dict):
        return None
    try:
        result = int(raw["chat_id"]), int(raw["message_id"])
    except (KeyError, TypeError, ValueError):
        return None
    _BINDINGS[idx] = (result[0], result[1], time.monotonic())
    return result


async def set_binding(
    chat_id: int | str, cluster: int, message_id: int
) -> None:
    from . import storage

    idx = _index(chat_id, cluster)
    _FAILED.pop(idx, None)
    _BINDINGS[idx] = (int(chat_id), int(message_id), time.monotonic())
    try:
        await storage.meta_set(
            _key(chat_id, cluster),
            {"chat_id": int(chat_id), "message_id": int(message_id)},
        )
    except Exception:  # noqa: BLE001
        log.debug("Привязка виджета не сохранена", exc_info=True)


async def clear_binding(chat_id: int | str, cluster: int = 0) -> None:
    from . import storage

    idx = _index(chat_id, cluster)
    _BINDINGS.pop(idx, None)
    _FAILED[idx] = time.monotonic()
    try:
        await storage.meta_set(_key(chat_id, cluster), None)
    except Exception:  # noqa: BLE001
        log.debug("Привязка виджета не очищена", exc_info=True)


def enabled(user: dict[str, Any] | None) -> bool:
    """Виджет включён, если пользователь его не отключил личным выбором."""
    return (user or {}).get("weather_widget", "on") != "off"


async def user_enabled(chat_id: int | str, user: dict[str, Any] | None) -> bool:
    """Учитывает и выбор в настройках, сохранённый отдельно от колонок User."""
    if not enabled(user):
        return False
    from . import storage

    try:
        pref = await storage.meta_get(f"weather_widget:pref:{chat_id}")
    except Exception:  # noqa: BLE001
        log.debug("Настройка виджета не прочитана", exc_info=True)
        return True
    return pref != "off"


async def upsert(
    chat_id: int | str,
    data: weather.Weather,
    title: str,
    lang: str,
    user: dict[str, Any] | None = None,
    cluster: int = 0,
    markup: Any = None,
) -> bool:
    """Отправить виджет или обновить существующий. True — успех, False — откат.

    Не плодит сообщений при первом запуске: если привязки ещё нет,
    отправляет sendWidget и запоминает message_id. Далее вызывает
    editMessageWidgetData (без уведомления и метки «изменено»).
    Любая ошибка Telegram (включая INPUT_MEDIA_WIDGET_NOT_ALLOWED,
    message is not modified, MESSAGE_ID_INVALID) означает «виджет
    недоступен»: привязка сбрасывается, вызывающий переходит на
    картинку/текст.
    """
    from . import tg

    try:
        from aiogram.exceptions import TelegramAPIError
        from aiogram.methods import EditMessageWidgetData, SendWidget
    except (ImportError, TypeError):
        # Заглушки тестов или старая версия aiogram без виджетов.
        log.debug("В этой среде нет Bot API виджетов — откат на обычную сводку")
        return False

    idx = _index(chat_id, cluster)
    failed_at = _FAILED.get(idx)
    if failed_at is not None and time.monotonic() - failed_at < FAIL_COOLDOWN:
        return False

    payload = pack(data, title, lang)
    bound = await get_binding(chat_id, cluster)
    try:
        if bound is None:
            msg = await tg.bot(
                SendWidget(
                    chat_id=int(chat_id),
                    html=HTML,
                    chat_data=payload,
                    allow_queries=False,
                    caption=title or None,
                    reply_markup=markup,
                )
            )
            await set_binding(chat_id, cluster, msg.message_id)
        else:
            await tg.bot(
                EditMessageWidgetData(
                    chat_id=bound[0],
                    message_id=bound[1],
                    chat_data=payload,
                )
            )
        return True
    except TelegramAPIError as exc:
        log.info("Виджет погоды недоступен (%s): откат на обычную сводку", exc)
        await clear_binding(chat_id, cluster)
        return False
    except Exception:  # noqa: BLE001
        log.exception("Сбой виджета погоды — откат на обычную сводку")
        await clear_binding(chat_id, cluster)
        return False
