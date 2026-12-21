#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Auto-find FFmpeg and download it into ffmpeg/bin when missing."""
from __future__ import annotations

import sys

from ffmpeg_utils import download_and_install_ffmpeg, find_ffmpeg

_line_open = False


def _format_mb(value: int) -> str:
    return f"{value / (1024 * 1024):.1f} МБ"


def _progress(stage: str, downloaded: int, total: int) -> None:
    global _line_open
    if stage == "download":
        _line_open = True
        if total > 0:
            percent = min(100, int(downloaded * 100 / total))
            print(
                f"\rСкачивание FFmpeg: {percent}% "
                f"({_format_mb(downloaded)} / {_format_mb(total)})",
                end="",
                flush=True,
            )
        else:
            print(
                f"\rСкачивание FFmpeg: {_format_mb(downloaded)}",
                end="",
                flush=True,
            )
    elif stage == "extract":
        print("\nРаспаковка FFmpeg...", flush=True)
        _line_open = False
    elif stage == "verify":
        print("Проверка FFmpeg...", flush=True)
        _line_open = False


def main() -> int:
    path = find_ffmpeg()
    if path:
        print(f"FFmpeg найден: {path}")
        return 0

    print("FFmpeg не найден. Запускаю автоматическую загрузку...")
    try:
        success, message = download_and_install_ffmpeg(progress=_progress)
    except KeyboardInterrupt:
        print("\nЗагрузка отменена.")
        return 130

    if _line_open:
        print()
    print(message)
    if not success:
        return 1

    path = find_ffmpeg()
    if not path:
        print("Ошибка: после установки FFmpeg не найден.")
        return 1
    print(f"Готово. FFmpeg доступен: {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
