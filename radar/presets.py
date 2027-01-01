"""Наборы источников по городам.

Списки — стартовые, не исчерпывающие: каналы переименовываются, закрываются
и мигрируют на другие площадки. Актуальность проверяется командой
`python3 tools/check_sources.py`, которая опрашивает каждый источник
и показывает дату последней публикации.

Важное наблюдение (август 2026): часть государственных ведомств переносит
оперативные сводки в MAX, оставляя в Telegram только ссылки. Публичного
API у MAX нет, поэтому такие источники деградируют до заголовков —
следите за отчётом проверки и заменяйте их городскими СМИ.
"""

# --------------------------------------------------------------------------
# Система «Радар» — мониторинг городских угроз и аварий ЖКХ
# Автор: SecretHero · https://github.com/Chistovik92/radar
# Лицензия: GPL-3.0
# --------------------------------------------------------------------------

from __future__ import annotations

from dataclasses import dataclass, field

@dataclass
class CityPreset:
    key: str
    title: str
    region: str
    channels: list[str] = field(default_factory=list)
    rss: list[str] = field(default_factory=list)
    note: str = ""


# Федеральные источники: полезны всем городам.
FEDERAL = CityPreset(
    key="federal",
    title="Федеральные",
    region="Россия",
    channels=[
        "mchs_official",   # МЧС России
    ],
)

SARATOV = CityPreset(
    key="saratov",
    title="Саратов",
    region="Саратовская область",
    channels=[
        # службы
        "saratovvodokanal", "saratovzhkh", "tplus_saratov", "komgkhsar64",
        "m_u_p_saratovvodostok", "gjisar64", "minstroysaratov",
        # власть
        "saratovmer", "saratovmeriya", "adm_saratov", "sarobl", "busargin_r",
        "rada_saratov", "PavelSurkov_Saratov",
        # районные администрации
        "kir_admin", "len_admin", "admlenin", "okt_admin", "october_admin",
        "frunz_admin", "gagarin_admin", "volzhsky_admin", "zavadm_saratov",
        # МЧС и происшествия
        "mchs_saratov", "chp_saratov", "mysaratov_radar", "saratov_24",
        # БПЛА: молчит с сентября 2026, но канал жив — оставлен на случай
        # возвращения сводок (проверка источников покажет «затихший»).
        "bpla_inform",
    ],
    rss=[
        "https://www.sarbc.ru/rss",
        "https://www.vzsar.ru/rss",
        "https://nversia.ru/rss",
        "https://sarnovosti.ru/rss",
        "https://saratov.gov.ru/rss",
        "https://saratov24.tv/rss",
        "https://gtrk-saratov.ru/feed",
    ],
    note="Лента fn-volga.ru удалена: издание «Свободные новости» закрылось, "
         "сайт заблокирован.",
)

MOSCOW = CityPreset(
    key="moscow",
    title="Москва",
    region="Москва и область",
    channels=[
        "mchsmsk",        # МЧС Москвы
        "vodamoskvy",     # Вода Москвы / Мосводоканал
        "DtOperativno",   # Дептранс, оперативно
        "mos_sobyanin",   # мэр Москвы
        "mosgorzdrav",    # оперативные сообщения депздрава
    ],
    rss=[
        "https://www.mos.ru/rss/",
        "https://www.mskagency.ru/rss",
    ],
)

SPB = CityPreset(
    key="spb",
    title="Санкт-Петербург",
    region="Санкт-Петербург и Ленобласть",
    channels=[
        "VDKSPB",           # Водоканал Санкт-Петербурга
        "mchspetersburg",   # МЧС Санкт-Петербурга
        "mchs_spb",         # Уведомления МЧС СПб (экстренная информация РСЧС)
        "gov_spb",          # правительство города
        "spb_gorod",        # городские новости
    ],
    rss=[
        "https://www.fontanka.ru/fontanka.rss",
        "https://www.dp.ru/exportnews.xml",
    ],
    note="МЧС Петербурга с весны 2026 публикует полные сводки в MAX, "
         "в Telegram остаются преимущественно ссылки.",
)

KAZAN = CityPreset(
    key="kazan",
    title="Казань",
    region="Татарстан",
    channels=[
        "vodokanalkzn",    # Казанский Водоканал — публикует адреса отключений
        "kzn_official",    # мэрия Казани
        "tatarstansos",    # происшествия в РТ
        "mchs_tatarstan",  # МЧС Татарстана
        "kznonline",       # городской паблик
    ],
    rss=[
        "https://www.business-gazeta.ru/rss",
        "https://inkazan.ru/rss",
    ],
    note="Казанский Водоканал даёт самые подробные адресные списки отключений.",
)

SAMARA = CityPreset(
    key="samara",
    title="Самара",
    region="Самарская область",
    channels=[
        "mchs_samara",     # МЧС Самарской области
        "SamarOblast",     # правительство области
        "chp_samara",      # происшествия, публикует отбои
        "samara_gov",      # администрация Самары
        "rks_samara",      # РКС-Самара, водоснабжение
    ],
    rss=[
        "https://63.ru/rss/",
        "https://volga.news/rss",
    ],
)

# --------------------------------------------------------------------------
#  Крупные города РФ (с 6.1.14)
# --------------------------------------------------------------------------
# Все списки ниже проверены живым опросом `sourcecheck.check_all` 1 января
# 2027: в пресет попадают только каналы и ленты, ответившие публикациями
# за последние дни. Мёртвые и годами молчащие варианты в код не внесены —
# ровно та ошибка, которую вычищаем из базы живого сервера в этом выпуске.

EKB = CityPreset(
    key="ekb",
    title="Екатеринбург",
    region="Свердловская область",
    channels=["e1_news", "mchs66"],
    rss=["https://www.e1.ru/rss/", "https://ura.news/rss"],
    note="Екатеринбург и область: городские новости и сводки ГУ МЧС.",
)

KRASNODAR = CityPreset(
    key="krasnodar",
    title="Краснодар",
    region="Краснодарский край",
    channels=["kuban24", "mchs_kuban"],
    rss=["https://www.yuga.ru/rss/", "https://kuban24.ru/rss/"],
    note="Край и города: «Кубань 24», «Юга.ру», сводки ГУ МЧС по краю.",
)

SOCHI = CityPreset(
    key="sochi",
    title="Сочи",
    region="Краснодарский край",
    channels=["sochi_today", "mchs_sochi"],
    rss=["https://www.yuga.ru/rss/", "https://sochi.mk.ru/rss/"],
    note="Сочи: городской паблик и сводки МЧС, краевые ленты в придачу.",
)

NOVOSIBIRSK = CityPreset(
    key="novosibirsk",
    title="Новосибирск",
    region="Новосибирская область",
    channels=["ngs_news"],
    rss=["https://news.ngs.ru/rss/", "https://www.nsk.kp.ru/rss/"],
)

NIZHNY = CityPreset(
    key="nizhny",
    title="Нижний Новгород",
    region="Нижегородская область",
    channels=["nizhny800", "nn_now"],
    rss=["https://www.nn.ru/rss/", "https://newsnt.ru/rss/"],
)

CHELYABINSK = CityPreset(
    key="chelyabinsk",
    title="Челябинск",
    region="Челябинская область",
    channels=[],
    rss=["https://www.chel.kp.ru/rss/", "https://chel.dk.ru/rss/"],
    note="Для Челябинска пока найдены только живые RSS: телеграм-каналы "
         "этого города в проверке 2027-01-01 не ответили.",
)

UFA = CityPreset(
    key="ufa",
    title="Уфа",
    region="Башкортостан",
    channels=["realnoevremya"],
    rss=["https://www.ufa1.ru/rss", "https://www.bashinform.ru/rss/"],
    note="«Реальное время» и республиканские ленты; канал освещает "
         "Башкортостан и Татарстан.",
)

ROSTOV = CityPreset(
    key="rostov",
    title="Ростов-на-Дону",
    region="Ростовская область",
    channels=["rostov_news"],
    rss=["https://www.donnews.ru/rss/", "https://rostov.mk.ru/rss/"],
)

PERM = CityPreset(
    key="perm",
    title="Пермь",
    region="Пермский край",
    channels=[],
    rss=["https://www.newsko.ru/rss/", "https://perm.mk.ru/rss/"],
    note="Живых городских Telegram-каналов в проверке не нашлось, "
         "пресет опирается на ленты.",
)

VORONEZH = CityPreset(
    key="voronezh",
    title="Воронеж",
    region="Воронежская область",
    channels=["voronezh_today", "riavoronezh"],
    rss=["https://riavrn.ru/rss/", "https://vrn.mk.ru/rss/"],
)

VOLGOGRAD = CityPreset(
    key="volgograd",
    title="Волгоград",
    region="Волгоградская область",
    channels=[],
    rss=["https://www.v1.ru/rss/news.xml", "https://www.v1.ru/rss/"],
    note="Городские и региональные новости «В1»; живых Telegram-каналов "
         "в проверке не найдено.",
)

KRASNOYARSK = CityPreset(
    key="krasnoyarsk",
    title="Красноярск",
    region="Красноярский край",
    channels=["newslab"],
    rss=["https://www.newslab.ru/rss/", "https://www.dela.ru/rss/"],
    note="Канал «Newslab» затих в октябре 2026, но остаётся живым: "
         "проверка покажет «затихший», а не «недоступный».",
)

ALL: list[CityPreset] = [
    FEDERAL, SARATOV, MOSCOW, SPB, KAZAN, SAMARA,
    EKB, KRASNODAR, SOCHI, NOVOSIBIRSK, NIZHNY, CHELYABINSK,
    UFA, ROSTOV, PERM, VORONEZH, VOLGOGRAD, KRASNOYARSK,
]
BY_KEY = {preset.key: preset for preset in ALL}


def for_city(name: str) -> CityPreset | None:
    """Подбор пресета по названию города (в том числе из DEFAULT_CITY)."""
    needle = (name or "").strip().lower()
    if not needle:
        return None
    for preset in ALL:
        if preset.key == needle or preset.title.lower() == needle:
            return preset
        if needle in preset.title.lower() or preset.title.lower() in needle:
            return preset
    return None


def channels_for(cities: list[str]) -> list[str]:
    result: list[str] = list(FEDERAL.channels)
    for name in cities:
        preset = for_city(name)
        if preset and preset.key != "federal":
            result.extend(preset.channels)
    return list(dict.fromkeys(result))


def rss_for(cities: list[str]) -> list[str]:
    result: list[str] = list(FEDERAL.rss)
    for name in cities:
        preset = for_city(name)
        if preset and preset.key != "federal":
            result.extend(preset.rss)
    return list(dict.fromkeys(result))


# --------------------------------------------------------------------------
#  Тематические источники (с 4.6.1)
# --------------------------------------------------------------------------
#
# Городские каналы про игры, науку или спорт не пишут — эти тематики
# кормятся отдельными лентами. Наборы общие для всех городов и включаются
# по тематикам, на которые подписан человек, а не по его местоположению.
#
# Подключаются только те наборы, чьи тематики кому-то нужны: опрашивать
# ленту про кино, когда на неё никто не подписан, — впустую тратить
# запросы на слабом сервере.

@dataclass
class ThematicPreset:
    """Источники одной тематики подборок."""

    topic: str                                   # ключ из digest.TOPICS
    title: str
    channels: list[str] = field(default_factory=list)
    rss: list[str] = field(default_factory=list)
    vk: list[str] = field(default_factory=list)
    note: str = ""


THEMATIC: tuple[ThematicPreset, ...] = (
    ThematicPreset(
        topic="it",
        title="IT и игры",
        channels=["ixbtgames", "ixbtnocomments", "makarenkoff_games"],
        rss=[
            "https://www.ixbt.com/export/news.rss",
            "https://ixbt.games/export/news/rss.xml",
            "https://4pda.to/feed/",
            "https://cnews.ru/inc/rss/news.xml",
            # Именно новостная лента Хабра, а не all/all: полная включает
            # блоги и комментарии — на слабом сервере это тонны шума,
            # который всё равно отсеется, но уже после разбора.
            "https://habr.com/ru/rss/news/?fl=ru",
            "https://3dnews.ru/news/rss/",
        ],
        vk=["makarenkoff_games"],
        note="Каналы ixbt дают и игры, и железо; makarenkoff_games "
             "продублирован в VK — заодно проверка источника ВКонтакте.",
    ),
    ThematicPreset(
        topic="science",
        title="Наука и техника",
        rss=[
            "https://naked-science.ru/feed",
            "https://nplus1.ru/rss",
        ],
    ),
    ThematicPreset(
        topic="sport",
        title="Спорт",
        rss=[
            "https://www.sports.ru/rss/all_news.xml",
            "https://www.championat.com/rss/news/",
            "https://rsport.ria.ru/export/rss2/archive/index.xml",
        ],
    ),
    ThematicPreset(
        topic="hobby",
        title="Хобби и авто",
        rss=[
            "https://www.drive2.ru/export/rss/",
            "https://motor.ru/exports/rss.xml",
        ],
    ),
    ThematicPreset(
        topic="cinema",
        title="Кино и сериалы",
        rss=[
            "https://dtf.ru/rss/cinema",
            "https://www.mirf.ru/feed/",
            "https://tass.ru/rss/kultura.xml",
        ],
    ),
    ThematicPreset(
        topic="finance",
        title="Деньги и рынки",
        rss=[
            "https://rssexport.rbc.ru/rbcnews/news/30/full.rss",
            "https://www.kommersant.ru/RSS/section-finance.xml",
            "https://www.cbr.ru/rss/eventrss/",
            "https://www.moex.com/export/news.aspx?cat=101",
        ],
    ),
    ThematicPreset(
        topic="federal",
        title="Федеральное",
        rss=[
            "https://tass.ru/rss/v2.xml",
            "https://ria.ru/export/rss2/archive/index.xml",
            "https://www.interfax.ru/rss.asp",
            "https://lenta.ru/rss/news",
        ],
        note="Самый плотный поток из всех наборов: ленты информагентств "
             "дают сотни сообщений в сутки. Подключается только тем, кто "
             "подписан на тематику «Федеральное».",
    ),
    ThematicPreset(
        topic="weather_nature",
        title="Погода и природа",
        rss=["https://meteoinfo.ru/rss/forecasts/"],
        note="Прогнозы Гидрометцентра. Личная погода по локациям берётся "
             "не отсюда, а из Open-Meteo — эта лента для новостей "
             "о паводках, штормовых предупреждениях и погоде в целом.",
    ),
)

BY_TOPIC = {preset.topic: preset for preset in THEMATIC}


def thematic_for(topics: list[str]) -> ThematicPreset | None:
    """Набор для одной тематики. None, если тематика городская."""
    for key in topics:
        preset = BY_TOPIC.get(key)
        if preset:
            return preset
    return None


def thematic_sources(topics: set[str]) -> tuple[list[str], list[str], list[str]]:
    """Каналы, ленты и группы VK для набора тематик.

    Возвращает только то, что нужно перечисленным тематикам: опрос лент,
    на которые никто не подписан, — лишняя нагрузка без адресата.
    """
    channels: list[str] = []
    feeds: list[str] = []
    groups: list[str] = []
    for key in topics:
        preset = BY_TOPIC.get(key)
        if not preset:
            continue
        channels.extend(preset.channels)
        feeds.extend(preset.rss)
        groups.extend(preset.vk)
    return (
        list(dict.fromkeys(channels)),
        list(dict.fromkeys(feeds)),
        list(dict.fromkeys(groups)),
    )
