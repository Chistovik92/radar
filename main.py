#!/usr/bin/env python3
"""Точка входа системы «Радар»."""

# --------------------------------------------------------------------------
# Система «Радар» — мониторинг городских угроз и аварий ЖКХ
# Автор: SecretHero · https://github.com/Chistovik92/radar
# Лицензия: GPL-3.0
# --------------------------------------------------------------------------

from __future__ import annotations

# Логи и проверка конфигурации выполняются до импорта aiogram-слоя:
# без валидного BOT_TOKEN экземпляр Bot создать нельзя.
from radar import config

log = config.setup_logging()
config.validate()

from radar import ai, features, handlers, logs as logstore, monitor, roles, storage  # noqa: E402
from radar.db import engine as db_engine  # noqa: E402
from radar.db import importer, repo  # noqa: E402
from radar.middlewares import AccessMiddleware  # noqa: E402
from radar.releases import RELEASES, build_changelog  # noqa: E402
from radar.supervisor import (  # noqa: E402
    WATCHDOG_INTERVAL,
    WATCHDOG_REVIVALS,
    _background,
    _monitor_task,
    _task_finished,
    get_monitor_task,
    notify_admins,
    run,
    set_monitor_task,
    shutdown,
    spawn,
    watchdog,
)
from radar.startup import (  # noqa: E402
    announce,
    main,
    notify_restart_missed,
    prepare_database,
    setup_commands,
    setup_dispatcher,
    start_workers,
)
from radar.tg import bot, dp, send_html  # noqa: E402

if __name__ == "__main__":
    run()
