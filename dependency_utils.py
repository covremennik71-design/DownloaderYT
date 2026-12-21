"""Dependency version checks and updates for YouTube Downloader."""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from importlib import metadata
from pathlib import Path
from typing import Iterable, Optional

try:
    from packaging.version import Version
except ImportError:  # pragma: no cover - packaging is part of requirements.txt
    Version = None

PYPI_URL = "https://pypi.org/pypi/{name}/json"
USER_AGENT = "YouTubeDownloader/1.0"

# Used when requirements.txt is unavailable (for example in a frozen build).
FALLBACK_PACKAGES = (
    "yt-dlp",
    "yt-dlp-ejs",
    "packaging",
    "pycryptodomex",
    "brotli",
    "mutagen",
    "websockets",
    "certifi",
    "requests",
)


@dataclass(frozen=True)
class DependencyStatus:
    """Version state of a single dependency."""

    name: str
    installed: Optional[str]
    latest: Optional[str]
    status: str  # current, outdated, missing, unknown
    error: str = ""

    @property
    def needs_update(self) -> bool:
        return self.status in {"outdated", "missing"}


def load_requirement_names(requirements_path: str | os.PathLike[str]) -> list[str]:
    """Extract distribution names from requirements.txt, ignoring version pins."""
    try:
        lines = Path(requirements_path).read_text(encoding="utf-8-sig").splitlines()
    except OSError:
        return list(FALLBACK_PACKAGES)

    names: list[str] = []
    seen: set[str] = set()
    for raw_line in lines:
        line = raw_line.split("#", 1)[0].strip()
        if not line or line.startswith("-") or "://" in line:
            continue
        line = line.split(";", 1)[0].strip()
        match = re.match(r"^([A-Za-z0-9][A-Za-z0-9._-]*)", line)
        if not match:
            continue
        name = match.group(1)
        key = name.lower()
        if key not in seen:
            seen.add(key)
            names.append(name)
    return names or list(FALLBACK_PACKAGES)


def get_installed_version(name: str) -> Optional[str]:
    """Return the installed version or None when the package is missing."""
    try:
        return metadata.version(name)
    except metadata.PackageNotFoundError:
        return None


def get_latest_version(name: str, timeout: float = 4.0) -> str:
    """Return the latest stable version from PyPI."""
    request = urllib.request.Request(
        PYPI_URL.format(name=name),
        headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        data = json.load(response)
    return str(data["info"]["version"])


def is_newer_version(latest: str, installed: Optional[str]) -> bool:
    """Compare versions, with a numeric fallback when packaging is unavailable."""
    if installed is None:
        return True
    if Version is not None:
        try:
            return Version(latest) > Version(installed)
        except Exception:
            pass

    def numeric_parts(value: str) -> tuple[int, ...]:
        return tuple(int(part) for part in re.findall(r"\d+", value)) or (0,)

    return numeric_parts(latest) > numeric_parts(installed)


def check_dependencies(
    packages: Optional[Iterable[str]] = None, timeout: float = 4.0
) -> list[DependencyStatus]:
    """Compare installed package versions with the latest versions on PyPI."""
    names = list(dict.fromkeys(packages or FALLBACK_PACKAGES))
    latest_versions: dict[str, str] = {}
    errors: dict[str, str] = {}

    if names:
        workers = min(6, len(names))
        with ThreadPoolExecutor(max_workers=workers) as pool:
            futures = {
                pool.submit(get_latest_version, name, timeout): name
                for name in names
            }
            for future in as_completed(futures):
                name = futures[future]
                try:
                    latest_versions[name] = future.result()
                except Exception as exc:
                    errors[name] = str(exc)[:160]

    report: list[DependencyStatus] = []
    for name in names:
        installed = get_installed_version(name)
        latest = latest_versions.get(name)
        if latest is None:
            report.append(
                DependencyStatus(
                    name,
                    installed,
                    None,
                    "unknown",
                    errors.get(name, "Не удалось получить версию с PyPI"),
                )
            )
        elif installed is None:
            report.append(DependencyStatus(name, None, latest, "missing"))
        elif is_newer_version(latest, installed):
            report.append(DependencyStatus(name, installed, latest, "outdated"))
        else:
            report.append(DependencyStatus(name, installed, latest, "current"))
    return report


def summarize_updates(report: Iterable[DependencyStatus], limit: int = 3) -> str:
    """Build a short banner text for available updates."""
    updates = [item for item in report if item.needs_update]
    if not updates:
        return ""
    parts = []
    for item in updates[:limit]:
        if item.installed:
            parts.append(f"{item.name} {item.installed} -> {item.latest}")
        else:
            parts.append(f"{item.name} (не установлено) -> {item.latest}")
    if len(updates) > limit:
        parts.append(f"и ещё {len(updates) - limit}")
    return "Доступны обновления: " + ", ".join(parts)


def get_python_executable() -> str:
    """Use python.exe instead of pythonw.exe so pip output can be captured."""
    executable = sys.executable
    if executable.lower().endswith("pythonw.exe"):
        candidate = executable[: -len("pythonw.exe")] + "python.exe"
        if os.path.exists(candidate):
            return candidate
    return executable


def update_packages(packages: Iterable[str], timeout: float = 600.0) -> tuple[bool, str]:
    """Install the latest versions of the given packages with pip."""
    targets = list(dict.fromkeys(packages))
    if getattr(sys, "frozen", False):
        return (
            False,
            "Встроенная EXE-сборка не может обновлять зависимости через pip. "
            "Обновите исходники и пересоберите приложение.",
        )
    if not targets:
        return True, "Все зависимости уже актуальны."

    command = [
        get_python_executable(),
        "-m",
        "pip",
        "install",
        "--upgrade",
        "--disable-pip-version-check",
        "--no-input",
        *targets,
    ]
    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUTF8"] = "1"
    try:
        process = subprocess.run(
            command,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            creationflags=creationflags,
            env=env,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return False, f"Не удалось запустить pip: {exc}"

    if process.returncode == 0:
        return (
            True,
            "Обновление зависимостей завершено. Перезапустите приложение.",
        )

    output = "\n".join(
        line
        for line in (
            (process.stdout or "") + "\n" + (process.stderr or "")
        ).splitlines()
        if line.strip()
    )
    tail = "\n".join(output.splitlines()[-8:])
    return False, f"pip завершился с кодом {process.returncode}.\n{tail}"
