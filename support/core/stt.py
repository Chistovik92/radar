"""Транскрибация голосовых сообщений в текст.

Telegram Bot API сам не отдаёт распознанный текст голосового сообщения:
``messages.transcribeAudio`` относится к клиентскому MTProto API и требует
пользовательского аккаунта (Premium или пробные квоты), а не токена бота.
Поэтому бот поддержки скачивает OGG/Opus через ``bot.download`` и отправляет
на OpenAI-совместимый endpoint ``/audio/transcriptions`` (AI Star:
``gpt-4o-transcribe``). Если ``ffmpeg`` доступен, аудио перекодируется
в моно-WAV 16 kHz; иначе передаётся исходный OGG/Opus.

Ключ и адрес берутся из ``SUPPORT_STT_API_URL`` / ``SUPPORT_STT_API_KEY``.
Если они не заданы, транскрибация отключена, а голосовое сообщение всё равно
принимается как вложение (без потери самого обращения).
"""

# --------------------------------------------------------------------------
# Система «Радар» — мониторинг городских угроз и аварий ЖКХ
# Автор: SecretHero · https://github.com/Chistovik92/radar
# Лицензия: GPL-3.0
# --------------------------------------------------------------------------

from __future__ import annotations

import logging
import shutil
import subprocess
from typing import Any

import aiohttp

log = logging.getLogger("support.stt")

SAMPLE_RATE = 16000
MAX_AUDIO_BYTES = 20 * 1024 * 1024


def audio_filename(data: bytes) -> str:
    return "voice.wav" if data[:4] == b"RIFF" else "voice.ogg"


def ogg_to_wav(data: bytes, sample_rate: int = SAMPLE_RATE) -> bytes:
    """Перекодирует OGG/Opus (или MP3) в моно-WAV 16 kHz, если есть ffmpeg.

    Если ffmpeg недоступен, возвращает исходные байты: AI Star
    ``gpt-4o-transcribe`` принимает OGG/Opus напрямую.
    """
    if not data or data[:4] == b"RIFF" and data[8:12] == b"WAVE":
        return data
    binary = shutil.which("ffmpeg")
    if not binary:
        return data
    completed = subprocess.run(
        [binary, "-v", "error", "-i", "pipe:0", "-ac", "1", "-ar", str(sample_rate),
         "-f", "wav", "pipe:1"],
        input=data, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False,
    )
    if completed.returncode == 0 and completed.stdout[:4] == b"RIFF":
        return completed.stdout
    return data


async def transcribe(bot: Any, file_id: str, api_url: str, api_key: str,
                     model: str = "gpt-4o-transcribe") -> str:
    """Скачивает голосовое из Telegram и возвращает распознанный текст."""
    if not api_url or not api_key:
        return ""
    telegram_file = await bot.get_file(file_id)
    data = await bot.download(telegram_file)
    if hasattr(data, "read"):
        data = data.read()
    if not data or len(data) > MAX_AUDIO_BYTES:
        return ""
    payload = ogg_to_wav(data)
    name = audio_filename(payload)
    url = api_url.rstrip("/")
    if not url.endswith("/audio/transcriptions"):
        url += "/audio/transcriptions"
    form = aiohttp.FormData()
    form.add_field("model", model)
    form.add_field("file", payload, filename=name,
                   content_type="audio/wav" if name.endswith(".wav") else "audio/ogg")
    try:
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=60)) as session:
            async with session.post(
                url, headers={"Authorization": f"Bearer {api_key}"}, data=form,
            ) as response:
                if response.status != 200:
                    log.warning("STT API вернул %s: %s", response.status,
                                (await response.text())[:300])
                    return ""
                result = await response.json(content_type=None)
        return " ".join(str(result.get("text") or "").split())
    except Exception as exc:  # noqa: BLE001 — сеть не должна ронять приём тикета
        log.warning("Транскрибация голосового сообщения не удалась: %s", exc)
        return ""
