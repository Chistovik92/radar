"""Объявления в группы от имени бота: правила отдельно от отправки.

Суперадминистратор пишет в администрируемую группу прямо из раздела
«Чаты». Сообщение уходит **от имени бота** — для участников это голос
системы, а не частное письмо, и цена ошибки соответствующая: опечатку
уже не отозвать, а прочитают её все.

Поэтому здесь, без сети и aiogram, живёт всё, что можно проверить
до отправки: длина, пустота, разметка и итоговый вид объявления. Сама
отправка и разбор отказов Telegram — в `radar/handlers/chats.py`.

Что намеренно НЕ делается:

* объявление не уходит без подтверждения — сначала показывается так,
  как его увидят в группе;
* текст не переписывается за автора: правится только то, что иначе
  не дойдёт (пустая строка, перебор длины, сломанная разметка).
"""

# --------------------------------------------------------------------------
# Система «Радар» — мониторинг городских угроз и аварий ЖКХ
# Автор: SecretHero · https://github.com/Chistovik92/radar
# Лицензия: GPL-3.0
# --------------------------------------------------------------------------

from __future__ import annotations

import html
import time
from dataclasses import dataclass, field
from html.parser import HTMLParser

# Предел Telegram на текст сообщения — 4096 символов. Берём с запасом:
# к тексту добавляется подпись, а разметка считается вместе с тегами.
MAX_LENGTH = 3500

# Сколько ждать подтверждения. Забытый черновик не должен уйти в группу
# через сутки, когда автор уже не помнит, что писал.
DRAFT_TTL = 600

# Теги, которые Telegram понимает в HTML. Остальное экранируется:
# неизвестный тег — это не разметка, а «Bad Request» на отправке,
# то есть объявление, не ушедшее никуда.
ALLOWED_TAGS = frozenset({
    "b", "strong", "i", "em", "u", "s", "strike", "del",
    "a", "code", "pre", "blockquote", "span", "tg-spoiler",
})

# Разбор тегов доверяем стандартному HTMLParser: он понимает и «<svg/onload=…>»,
# и «<a href="…"/onclick=…>», и атрибуты без пробела после кавычки. Своя
# регулярка пропускала такие варианты, и обработчик уходил в превью панели
# и в сообщение группы.
class _TagScanner(HTMLParser):
    """Собирает (имя тега, атрибуты) для всех открывающих и закрывающих тегов."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=False)
        self.tags: list[tuple[str, list[tuple[str, str]]]] = []

    def handle_starttag(self, tag, attrs):
        self.tags.append((tag.lower(), [(k.lower(), v or "") for k, v in attrs]))

    def handle_endtag(self, tag):
        self.tags.append((tag.lower(), []))


def _scan_tags(text: str) -> list[tuple[str, list[tuple[str, str]]]]:
    scanner = _TagScanner()
    scanner.feed(text or "")
    scanner.close()
    return scanner.tags


# Разрешён только href у ссылки и class=tg-spoiler у span: атрибуты вроде
# onmouseover проходили старой проверке по именам тегов и давали XSS
# в превью панели и в самом сообщении группы.
_ALLOWED_ATTRS = {
    "a": frozenset({"href"}),
    "span": frozenset({"class"}),
}
_SAFE_SCHEMES = frozenset({"http", "https", "tg", "mailto"})
_SPAN_CLASSES = frozenset({"tg-spoiler"})


def _safe_href(value: str) -> bool:
    """Ссылка только на внешний сайт или tg-адрес; javascript: не проходит."""
    candidate = (value or "").strip()
    scheme = candidate.split(":", 1)[0].lower() if ":" in candidate else ""
    return scheme in _SAFE_SCHEMES


def _bad_attributes(text: str) -> list[str]:
    """Атрибуты и значения, которых Telegram и безопасность не допускают."""
    bad: list[str] = []
    for tag, attrs in _scan_tags(text or ""):
        allowed = _ALLOWED_ATTRS.get(tag, frozenset())
        for name, value in attrs:
            if name not in allowed:
                bad.append(name)
            elif tag == "a" and not _safe_href(value):
                bad.append("href")
            elif tag == "span" and value.strip() not in _SPAN_CLASSES:
                bad.append("class")
    return sorted(set(bad))


@dataclass
class Draft:
    """Подготовленное объявление, ждущее подтверждения."""

    chat_id: int
    title: str
    text: str
    created: float = field(default_factory=time.time)

    def expired(self, now: float | None = None) -> bool:
        moment = now if now is not None else time.time()
        return moment - self.created > DRAFT_TTL


def unsupported_tags(text: str) -> list[str]:
    """Теги, которых Telegram не знает. Пустой список — разметка годная."""
    found = {tag.lower() for tag, _attrs in _scan_tags(text or "")}
    return sorted(found - ALLOWED_TAGS)


def validate(text: str) -> tuple[bool, str]:
    """Годится ли текст к отправке. Возвращает (годится, объяснение)."""
    body = (text or "").strip()
    if not body:
        return False, "Пустое сообщение отправлять некуда."
    if len(body) > MAX_LENGTH:
        return False, (
            f"Слишком длинно: {len(body)} символов при пределе {MAX_LENGTH}. "
            f"Разбейте на два объявления."
        )
    extra = unsupported_tags(body)
    if extra:
        listed = ", ".join(f"&lt;{tag}&gt;" for tag in extra[:5])
        return False, (
            f"Telegram не поймёт разметку: {listed}. Уберите её — иначе "
            f"сообщение не уйдёт совсем."
        )
    bad_attrs = _bad_attributes(body)
    if bad_attrs:
        listed = ", ".join(html.escape(name) for name in bad_attrs[:5])
        return False, (
            f"В разметке недопустимые атрибуты: {listed}. "
            f"Оставьте только <code>&lt;a href=…&gt;</code> "
            f"с адресом http/https/tg или mailto."
        )
    return True, ""


def preview(draft: Draft) -> str:
    """Как объявление покажут перед отправкой.

    Название чата приходит из Telegram/БД и не должно разбираться как HTML;
    текст проходит validate(), поэтому разрешённая разметка остаётся,
    а всё, что не прошло проверку, экранируется и не станет обработчиком.
    """
    ok, _reason = validate(draft.text or "")
    body = html.escape(draft.text or "", quote=True) if not ok else (draft.text or "")
    return (
        "✍️ <b>Объявление в группу</b>\n"
        f"Получатель: <b>{html.escape(draft.title or '', quote=True)}</b>\n\n"
        "Так его увидят участники:\n\n"
        "———\n"
        f"{body}\n"
        "———\n\n"
        "<i>Отправляется от имени бота и не отзывается. Проверьте текст.</i>"
    )
