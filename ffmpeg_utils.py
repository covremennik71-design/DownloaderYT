"""FFmpeg discovery and automatic Windows installation."""
from __future__ import annotations

import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
import zipfile
from typing import Callable, Optional
from urllib.parse import urlparse

USER_AGENT = "YouTubeDownloader/1.0"
FFMPEG_DOWNLOAD_SIZE_MB = 120

# Primary source: gyan.dev release essentials (~119 MB).
# Fallback: BtbN FFmpeg-Builds GitHub release (~206 MB).
FFMPEG_DOWNLOAD_SOURCES = (
    {
        "name": "gyan.dev",
        "url": "https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip",
        "checksum_url": (
            "https://www.gyan.dev/ffmpeg/builds/"
            "ffmpeg-release-essentials.zip.sha256"
        ),
    },
    {
        "name": "BtbN FFmpeg-Builds",
        "url": (
            "https://github.com/BtbN/FFmpeg-Builds/releases/download/latest/"
            "ffmpeg-master-latest-win64-gpl.zip"
        ),
        "checksum_url": (
            "https://github.com/BtbN/FFmpeg-Builds/releases/download/latest/"
            "checksums.sha256"
        ),
    },
)

# progress_callback(stage, downloaded_bytes, total_bytes)
# stages: "download", "extract", "verify"
ProgressCallback = Callable[[str, int, int], None]


def get_base_dir() -> str:
    """Return the directory of the script or frozen executable."""
    if getattr(sys, "frozen", False):
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.abspath(__file__))


def _common_windows_candidates() -> list[str]:
    candidates: list[str] = []
    local_app_data = os.environ.get("LOCALAPPDATA")
    program_files = os.environ.get("ProgramFiles")
    program_data = os.environ.get("ProgramData")
    user_profile = os.environ.get("USERPROFILE")

    if local_app_data:
        candidates.extend(
            [
                os.path.join(
                    local_app_data,
                    "Microsoft",
                    "WinGet",
                    "Links",
                    "ffmpeg.exe",
                ),
                os.path.join(
                    local_app_data, "Programs", "ffmpeg", "bin", "ffmpeg.exe"
                ),
            ]
        )
    if program_files:
        candidates.append(
            os.path.join(program_files, "ffmpeg", "bin", "ffmpeg.exe")
        )
    if program_data:
        candidates.append(
            os.path.join(program_data, "chocolatey", "bin", "ffmpeg.exe")
        )
    if user_profile:
        candidates.append(
            os.path.join(user_profile, "scoop", "shims", "ffmpeg.exe")
        )
    candidates.append(os.path.join("C:\\", "ffmpeg", "bin", "ffmpeg.exe"))
    return candidates


def find_ffmpeg(base_dir: Optional[str] = None) -> Optional[str]:
    """Search ffmpeg in bundled, local, PATH, and common Windows locations."""
    base = os.path.abspath(base_dir or get_base_dir())

    if getattr(sys, "frozen", False):
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            for path in (
                os.path.join(meipass, "ffmpeg", "bin", "ffmpeg.exe"),
                os.path.join(meipass, "ffmpeg", "ffmpeg.exe"),
                os.path.join(meipass, "ffmpeg.exe"),
            ):
                if os.path.isfile(path):
                    return path

    local_names = (
        ("ffmpeg.exe", "ffmpeg")
        if os.name == "nt"
        else ("ffmpeg", "ffmpeg.exe")
    )
    for name in local_names:
        for path in (
            os.path.join(base, "ffmpeg", "bin", name),
            os.path.join(base, name),
        ):
            if os.path.isfile(path):
                return path

    try:
        ffmpeg_in_path = shutil.which("ffmpeg")
    except OSError:
        ffmpeg_in_path = None
    if ffmpeg_in_path and os.path.isfile(ffmpeg_in_path):
        return ffmpeg_in_path

    for path in _common_windows_candidates():
        if os.path.isfile(path):
            return path
    return None


def _download_file(
    url: str,
    destination: str,
    progress: Optional[ProgressCallback],
    timeout: float,
) -> str:
    request = urllib.request.Request(
        url,
        headers={"User-Agent": USER_AGENT, "Accept": "*/*"},
    )
    hasher = hashlib.sha256()
    downloaded = 0
    last_report = 0.0

    with urllib.request.urlopen(request, timeout=timeout) as response:
        content_length = response.headers.get("Content-Length")
        total = (
            int(content_length)
            if content_length and content_length.isdigit()
            else 0
        )
        with open(destination, "wb") as output:
            while True:
                chunk = response.read(256 * 1024)
                if not chunk:
                    break
                output.write(chunk)
                hasher.update(chunk)
                downloaded += len(chunk)
                now = time.monotonic()
                if progress and (
                    now - last_report >= 0.2
                    or (total and downloaded >= total)
                ):
                    progress("download", downloaded, total)
                    last_report = now

    if progress:
        progress("download", downloaded, total or downloaded)
    if total and downloaded != total:
        raise IOError(
            f"загрузка прервана: получено {downloaded} из {total} байт"
        )
    if downloaded == 0:
        raise IOError("сервер вернул пустой файл")
    return hasher.hexdigest()


def _fetch_expected_sha256(
    checksum_url: str, archive_name: str, timeout: float
) -> Optional[str]:
    """Return expected archive hash or None when checksum is unavailable."""
    try:
        request = urllib.request.Request(
            checksum_url,
            headers={"User-Agent": USER_AGENT, "Accept": "text/plain"},
        )
        with urllib.request.urlopen(
            request, timeout=min(timeout, 15.0)
        ) as response:
            text = response.read(512 * 1024).decode("utf-8", "replace")
    except Exception:
        return None

    lines = [line.strip() for line in text.splitlines() if line.strip()]
    if len(lines) == 1:
        digest = lines[0].split()[0].lower()
        if len(digest) == 64 and all(c in "0123456789abcdef" for c in digest):
            return digest

    for line in lines:
        parts = line.split()
        if len(parts) < 2:
            continue
        digest = parts[0].lower()
        filename = parts[-1].lstrip("*")
        if (
            os.path.basename(filename) == archive_name
            and len(digest) == 64
            and all(c in "0123456789abcdef" for c in digest)
        ):
            return digest
    return None


def _extract_ffmpeg(
    archive_path: str,
    target_dir: str,
    progress: Optional[ProgressCallback] = None,
) -> str:
    """Extract ffmpeg.exe and ffprobe.exe from the downloaded zip."""
    os.makedirs(target_dir, exist_ok=True)
    if progress:
        progress("extract", 0, 0)

    wanted: dict[str, zipfile.ZipInfo] = {}
    with zipfile.ZipFile(archive_path) as archive:
        for info in archive.infolist():
            if info.is_dir():
                continue
            member = info.filename.replace("\\", "/")
            base = member.rsplit("/", 1)[-1].lower()
            if base not in {"ffmpeg.exe", "ffprobe.exe"}:
                continue
            # Prefer the bin/ copy when the archive contains duplicates.
            if base not in wanted or "/bin/" in member.lower():
                wanted[base] = info

        if "ffmpeg.exe" not in wanted:
            raise ValueError("в архиве не найден ffmpeg.exe")

        extracted: dict[str, str] = {}
        try:
            for base, info in wanted.items():
                part_path = os.path.join(target_dir, base + ".part")
                with archive.open(info) as source, open(
                    part_path, "wb"
                ) as destination:
                    shutil.copyfileobj(source, destination, 1024 * 1024)
                if os.path.getsize(part_path) == 0:
                    raise ValueError(f"пустой файл {base}")
                extracted[base] = part_path
        except Exception:
            for part_path in extracted.values():
                try:
                    os.remove(part_path)
                except OSError:
                    pass
            for base in wanted:
                try:
                    os.remove(os.path.join(target_dir, base + ".part"))
                except OSError:
                    pass
            raise

    for base, part_path in extracted.items():
        os.replace(part_path, os.path.join(target_dir, base))
    return os.path.join(target_dir, "ffmpeg.exe")


def _verify_ffmpeg(ffmpeg_path: str, timeout: float = 20.0) -> tuple[bool, str]:
    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        result = subprocess.run(
            [ffmpeg_path, "-version"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            creationflags=creationflags,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return False, f"не удалось запустить ffmpeg.exe: {exc}"
    if result.returncode != 0:
        details = (result.stderr or result.stdout or "").strip()
        return (
            False,
            f"ffmpeg.exe завершился с кодом {result.returncode}: "
            f"{details[:200]}",
        )
    lines = (result.stdout or "").strip().splitlines()
    return True, (lines[0] if lines else "ffmpeg -version OK")[:120]


def download_and_install_ffmpeg(
    base_dir: Optional[str] = None,
    progress: Optional[ProgressCallback] = None,
    timeout: float = 30.0,
) -> tuple[bool, str]:
    """Download a portable FFmpeg build and install it into ffmpeg/bin."""
    base = os.path.abspath(base_dir or get_base_dir())
    existing = find_ffmpeg(base)
    if existing:
        return True, f"FFmpeg уже найден: {existing}"

    if os.name != "nt":
        return (
            False,
            "Автоматическая загрузка FFmpeg поддерживается только в Windows. "
            "Установите FFmpeg через пакетный менеджер системы.",
        )

    target_dir = os.path.join(base, "ffmpeg", "bin")
    try:
        os.makedirs(target_dir, exist_ok=True)
    except OSError as exc:
        return (
            False,
            f"Нет доступа для записи в {target_dir}: {exc}\n"
            "Запустите приложение из папки с правами на запись или "
            "установите FFmpeg вручную и добавьте его в PATH.",
        )

    errors: list[str] = []
    with tempfile.TemporaryDirectory(prefix="ffmpeg_download_") as temp_dir:
        for source in FFMPEG_DOWNLOAD_SOURCES:
            archive_url = str(source["url"])
            archive_name = os.path.basename(urlparse(archive_url).path)
            archive_path = os.path.join(temp_dir, archive_name)
            try:
                if progress:
                    progress("download", 0, 0)
                digest = _download_file(
                    archive_url, archive_path, progress, timeout
                )
                expected = _fetch_expected_sha256(
                    str(source["checksum_url"]), archive_name, timeout
                )
                if expected and digest != expected:
                    raise ValueError(
                        "контрольная сумма архива не совпадает"
                    )
                ffmpeg_path = _extract_ffmpeg(
                    archive_path, target_dir, progress
                )
                if progress:
                    progress("verify", 0, 0)
                verified, details = _verify_ffmpeg(ffmpeg_path)
                if not verified:
                    for name in ("ffmpeg.exe", "ffprobe.exe"):
                        try:
                            os.remove(os.path.join(target_dir, name))
                        except OSError:
                            pass
                    raise RuntimeError(details)
                return True, f"FFmpeg установлен: {ffmpeg_path}"
            except Exception as exc:
                errors.append(f"{source['name']}: {exc}")
            finally:
                try:
                    if os.path.exists(archive_path):
                        os.remove(archive_path)
                except OSError:
                    pass

    details = "\n".join(errors[-2:])
    return (
        False,
        "Не удалось скачать FFmpeg автоматически.\n"
        f"{details}\n"
        "Проверьте интернет-соединение или установите FFmpeg вручную "
        "и добавьте его в PATH.",
    )
