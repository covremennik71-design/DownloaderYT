#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
YOUTUBE/X_DOWNLOADER_TERMINAL_V1.0
Amber CRT Terminal UI on Tkinter with explicit Start/Path/End animation model.
Integrates real yt_dlp backend for YouTube and X (Twitter), ffmpeg merge,
and url_utils normalization.
"""

from __future__ import annotations

import json
import os
import queue
import sys
import threading
import tkinter as tk
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from typing import Any, Callable, Optional, Sequence

from dependency_utils import (
    DependencyStatus,
    check_dependencies,
    load_requirement_names,
    summarize_updates,
    update_packages,
)
from ffmpeg_utils import (
    FFMPEG_DOWNLOAD_SIZE_MB,
    download_and_install_ffmpeg,
    find_ffmpeg as _find_ffmpeg,
)
from url_utils import normalize_media_url


# ============================================================
# 0. BASE DIR (for frozen exe and script)
# ============================================================
def get_base_dir() -> str:
    """Get base directory (for exe and script)."""
    if getattr(sys, "frozen", False):
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.abspath(__file__))


BASE_DIR = get_base_dir()
CONFIG_PATH = os.path.join(BASE_DIR, "config.json")
DOWNLOADS_DIR = os.path.join(BASE_DIR, "downloads")


# ============================================================
# 1. FFMPEG SEARCH
# ============================================================
def find_ffmpeg() -> Optional[str]:
    """Search ffmpeg in bundled, local, PATH, and common locations."""
    return _find_ffmpeg(BASE_DIR)


FFMPEG_PATH = find_ffmpeg()


# ============================================================
# 2. PALETTE & FONTS
# ============================================================
COLORS = {
    "bg":           "#07090C",
    "panel":        "#0F1319",
    "panel_alt":    "#141A22",
    "border":       "#2A3342",
    "border_focus": "#FFB000",
    "amber":        "#FFB000",
    "amber_dim":    "#A86F00",
    "amber_hover":  "#FFC640",
    "text":         "#E6EDF3",
    "muted":        "#7D8896",
    "green":        "#3FB950",
    "red":          "#F85149",
    "danger_bg":    "#2A1518",
    "danger_hover": "#4A1F24",
}

FONT_MONO = ("Consolas", 10)
FONT_MONO_SM = ("Consolas", 9)
FONT_MONO_BOLD = ("Consolas", 10, "bold")
FONT_HEADER = ("Consolas", 14, "bold")

QUALITY_VALUES = ["BEST_QUALITY", "1080P", "720P", "480P", "360P", "240P", "144P", "AUDIO_ONLY_MP3"]
QUALITY_HEIGHTS = {
    "2160P_4K": 2160,
    "1440P_2K": 1440,
    "1080P": 1080,
    "720P": 720,
    "480P": 480,
    "360P": 360,
    "240P": 240,
    "144P": 144,
}


def build_format_selector(quality: str, has_ffmpeg: bool) -> str:
    """Build a yt-dlp format selector for the chosen quality."""
    if quality == "AUDIO_ONLY_MP3":
        return "bestaudio/best"
    if quality == "BEST_QUALITY":
        if has_ffmpeg:
            return "bestvideo+bestaudio[ext=m4a]/bestvideo+bestaudio/best"
        return "best"
    height = QUALITY_HEIGHTS.get(quality)
    if height is None:
        return "bestvideo+bestaudio/best" if has_ffmpeg else "best"
    if has_ffmpeg:
        return (
            f"bestvideo[height<={height}]+bestaudio[ext=m4a]/"
            f"bestvideo[height<={height}]+bestaudio/"
            f"best[height<={height}]/best"
        )
    return f"best[height<={height}]/best"


def _info_entries(info: dict) -> list[dict]:
    """Return playlist entries, or the single info dict as one entry."""
    entries = info.get("entries")
    if isinstance(entries, dict):
        return [entries]
    if entries:
        found = [entry for entry in entries if isinstance(entry, dict)]
        if found:
            return found
    return [info]


def _format_duration(duration: Any) -> str:
    """Format seconds as HH:MM:SS, including float durations from X."""
    try:
        raw_seconds = float(duration)
        if not raw_seconds > 0:
            return "N/A"
        seconds = int(raw_seconds + 0.5)
    except (TypeError, ValueError, OverflowError):
        return "N/A"
    if seconds <= 0:
        return "N/A"
    return str(timedelta(seconds=seconds))


def _display_text(value: Any, limit: int = 100) -> str:
    """Collapse whitespace and trim long titles for the terminal UI."""
    text = " ".join(str(value or "").split())
    if not text:
        return "UNKNOWN"
    if len(text) > limit:
        text = text[: max(1, limit - 1)].rstrip() + "…"
    return text


def _friendly_error(exc: Exception) -> str:
    """Map common X (Twitter) extractor errors to short Russian messages."""
    message = str(exc)
    lower = message.lower()
    if "no video could be found in this tweet" in lower:
        return "В публикации X нет видео (поддерживаются видео и GIF)."
    if "nsfw tweet requires authentication" in lower:
        return "Публикация X помечена как NSFW и требует авторизации."
    if (
        "protected tweet" in lower
        or "not authorized to view this protected tweet" in lower
    ):
        return "Публикация X защищена и требует авторизации."
    if "unable to download json metadata" in lower and "twitter" in lower:
        return "Не удалось получить данные X. Проверьте интернет и повторите попытку."
    return message[:80] or "UNKNOWN_ERROR"


def _find_downloaded_file(
    ydl: Any, entry: dict, is_audio_only: bool
) -> Optional[str]:
    """Resolve the final file path after yt-dlp post-processing."""
    try:
        base = ydl.prepare_filename(entry)
    except Exception:
        return None
    if not base:
        return None

    stem = os.path.splitext(base)[0]
    if is_audio_only:
        candidates = [".mp3", ".m4a", ".opus", ".ogg", ".wav", ".aac", ".webm"]
    else:
        candidates = [".mp4", ".mkv", ".webm", ".m4a", ".mov", ".m4v", ".ts"]
    for ext in candidates:
        path = stem + ext
        if os.path.isfile(path):
            return path
    return None


# ============================================================
# 3. CONFIGURATION
# ============================================================
DEFAULT_CONFIG = {
    "youtube_api_key": "",
    "default_quality": "1080P",
    "download_path": DOWNLOADS_DIR,
    "video_format": "mp4",
    "audio_format": "mp3",
}


class ConfigManager:
    """JSON config storage near the script or in %APPDATA%."""

    def __init__(self, path: str = CONFIG_PATH):
        self.path = Path(path)
        self.data: dict[str, Any] = DEFAULT_CONFIG.copy()
        self.load()

    def load(self) -> None:
        try:
            if self.path.exists():
                loaded = json.loads(self.path.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    self.data.update(loaded)
        except Exception:
            pass

        # Normalize download_path
        configured_path = self.data.get("download_path") or DOWNLOADS_DIR
        if not isinstance(configured_path, str):
            configured_path = DOWNLOADS_DIR
        if not os.path.isabs(configured_path):
            configured_path = os.path.join(BASE_DIR, configured_path)
        self.data["download_path"] = os.path.normpath(configured_path)

        if self.data.get("default_quality") not in QUALITY_VALUES:
            self.data["default_quality"] = DEFAULT_CONFIG["default_quality"]

    def save(self) -> None:
        try:
            self.path.write_text(
                json.dumps(self.data, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
        except Exception:
            pass

    def get(self, key: str, default: Any = None) -> Any:
        return self.data.get(key, default)

    def set(self, key: str, value: Any) -> None:
        self.data[key] = value


# ============================================================
# 4. TK / TTK THEME
# ============================================================
def apply_terminal_style(root: tk.Tk) -> ttk.Style:
    style = ttk.Style(root)
    try:
        style.theme_use("clam")
    except tk.TclError:
        pass

    root.configure(bg=COLORS["bg"])

    # Combobox dropdown
    root.option_add("*TCombobox*Listbox.background", COLORS["panel_alt"])
    root.option_add("*TCombobox*Listbox.foreground", COLORS["text"])
    root.option_add("*TCombobox*Listbox.selectBackground", COLORS["amber"])
    root.option_add("*TCombobox*Listbox.selectForeground", COLORS["bg"])
    root.option_add("*TCombobox*Listbox.font", FONT_MONO)

    # Combobox
    style.configure(
        "Terminal.TCombobox",
        fieldbackground=COLORS["panel_alt"],
        background=COLORS["panel_alt"],
        foreground=COLORS["text"],
        arrowcolor=COLORS["amber"],
        bordercolor=COLORS["border"],
        lightcolor=COLORS["border"],
        darkcolor=COLORS["border"],
        relief="flat",
        padding=6,
        font=FONT_MONO,
    )
    style.map(
        "Terminal.TCombobox",
        fieldbackground=[("readonly", COLORS["panel_alt"])],
        foreground=[("readonly", COLORS["text"])],
        bordercolor=[("focus", COLORS["border_focus"])],
        arrowcolor=[("active", COLORS["amber"])],
    )

    # Entry
    style.configure(
        "Terminal.TEntry",
        fieldbackground=COLORS["panel_alt"],
        foreground=COLORS["text"],
        insertcolor=COLORS["amber"],
        bordercolor=COLORS["border"],
        lightcolor=COLORS["border"],
        darkcolor=COLORS["border"],
        relief="flat",
        padding=6,
        font=FONT_MONO,
    )
    style.map(
        "Terminal.TEntry",
        bordercolor=[("focus", COLORS["border_focus"])],
    )

    # Progressbar
    style.configure(
        "Terminal.Horizontal.TProgressbar",
        troughcolor=COLORS["panel_alt"],
        background=COLORS["amber"],
        bordercolor=COLORS["border"],
        lightcolor=COLORS["amber"],
        darkcolor=COLORS["amber_dim"],
        thickness=12,
    )

    # Scrollbar (future)
    style.configure(
        "Terminal.Vertical.TScrollbar",
        troughcolor=COLORS["panel"],
        background=COLORS["border"],
        bordercolor=COLORS["panel"],
        arrowcolor=COLORS["amber"],
        relief="flat",
    )
    return style


# ============================================================
# 5. ANIMATION ENGINE (START / PATH / END)
# ============================================================
@dataclass
class AnimationSpec:
    name: str
    start: Any
    path: Sequence[Any]
    end: Any
    duration_ms: int = 250
    interval_ms: int = 20

    def validate(self) -> None:
        if self.start is None or self.end is None:
            raise ValueError(f"Animation '{self.name}': start/end must not be None")
        if self.path is None or len(self.path) == 0:
            raise ValueError(f"Animation '{self.name}': path must be non-empty")
        if self.duration_ms <= 0 or self.interval_ms <= 0:
            raise ValueError(f"Animation '{self.name}': invalid timing")

    @property
    def frames(self) -> list[Any]:
        return [self.start, *self.path, self.end]


def lerp_color(c1: str, c2: str, t: float) -> str:
    """Linear interpolation between two hex colors, t in [0..1]."""
    t = max(0.0, min(1.0, t))

    def to_rgb(h: str) -> tuple[int, int, int]:
        h = h.lstrip("#")
        return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)

    r1, g1, b1 = to_rgb(c1)
    r2, g2, b2 = to_rgb(c2)
    r = round(r1 + (r2 - r1) * t)
    g = round(g1 + (g2 - g1) * t)
    b = round(b1 + (b2 - b1) * t)
    return f"#{r:02x}{g:02x}{b:02x}"


def build_color_path(c1: str, c2: str, steps: int = 8) -> list[str]:
    return [lerp_color(c1, c2, i / steps) for i in range(1, steps)]


class Animator:
    """Animation manager with cancellation and destroyed-widget protection."""

    def __init__(self, widget: tk.Misc):
        self.widget = widget
        self._jobs: dict[str, str] = {}

    def cancel(self, name: str) -> None:
        job = self._jobs.pop(name, None)
        if job:
            try:
                self.widget.after_cancel(job)
            except tk.TclError:
                pass

    def cancel_all(self) -> None:
        for name in list(self._jobs.keys()):
            self.cancel(name)

    def run(
        self,
        spec: AnimationSpec,
        apply_frame: Callable[[Any], None],
        on_done: Optional[Callable[[], None]] = None,
    ) -> None:
        spec.validate()
        self.cancel(spec.name)

        frames = spec.frames
        total = len(frames)
        step_delay = max(spec.interval_ms, spec.duration_ms // total)
        idx = 0

        def tick() -> None:
            nonlocal idx
            try:
                if not self.widget.winfo_exists():
                    self._jobs.pop(spec.name, None)
                    return
            except tk.TclError:
                self._jobs.pop(spec.name, None)
                return

            if idx >= total:
                self._jobs.pop(spec.name, None)
                if on_done:
                    try:
                        on_done()
                    except tk.TclError:
                        pass
                return

            frame_val = frames[idx]
            idx += 1
            try:
                apply_frame(frame_val)
            except tk.TclError:
                self._jobs.pop(spec.name, None)
                return

            try:
                self._jobs[spec.name] = self.widget.after(step_delay, tick)
            except tk.TclError:
                self._jobs.pop(spec.name, None)

        tick()


# ============================================================
# 6. CUSTOM WIDGETS
# ============================================================
class Panel(tk.Frame):
    """Card with thin border and ┌─ TITLE header."""

    def __init__(self, parent: tk.Misc, title: str, **kwargs):
        super().__init__(
            parent,
            bg=COLORS["panel"],
            highlightbackground=COLORS["border"],
            highlightthickness=1,
            **kwargs,
        )
        tk.Label(
            self,
            text=f"┌─ {title}",
            bg=COLORS["panel"],
            fg=COLORS["amber_dim"],
            font=("Consolas", 9, "bold"),
            anchor="w",
        ).pack(fill="x", padx=8, pady=(4, 0))

        self.body = tk.Frame(self, bg=COLORS["panel"])
        self.body.pack(fill="both", expand=True, padx=10, pady=(4, 10))


class TerminalButton(tk.Button):
    """Terminal-style button with hover animation start/path/end."""

    def __init__(
        self,
        parent: tk.Misc,
        text: str,
        command: Optional[Callable[[], None]] = None,
        accent: bool = False,
        danger: bool = False,
        small: bool = False,
        **kwargs,
    ):
        self._accent = accent
        self._danger = danger

        if accent:
            base_bg = COLORS["amber"]
            hover_bg = COLORS["amber_hover"]
            fg = COLORS["bg"]
        elif danger:
            base_bg = COLORS["danger_bg"]
            hover_bg = COLORS["danger_hover"]
            fg = COLORS["red"]
        else:
            base_bg = COLORS["panel_alt"]
            hover_bg = "#1E2733"
            fg = COLORS["amber"]

        self._base_bg = base_bg
        self._hover_bg = hover_bg
        self._fg = fg

        super().__init__(
            parent,
            text=text,
            command=command,
            bg=base_bg,
            fg=fg,
            activebackground=hover_bg,
            activeforeground=fg,
            disabledforeground=COLORS["muted"],
            relief="flat",
            bd=0,
            highlightthickness=1,
            highlightbackground=COLORS["border"],
            highlightcolor=COLORS["amber"],
            font=FONT_MONO_BOLD,
            padx=10 if small else 14,
            pady=6 if small else 8,
            cursor="hand2",
            **kwargs,
        )

        self._animator = Animator(self)
        self.bind("<Enter>", self._on_enter)
        self.bind("<Leave>", self._on_leave)

    def _animate_bg(self, name: str, start: str, end: str) -> None:
        if str(self["state"]) == "disabled":
            return
        spec = AnimationSpec(
            name=name,
            start=start,
            path=build_color_path(start, end, steps=4),
            end=end,
            duration_ms=90,
            interval_ms=20,
        )
        self._animator.run(spec, lambda c: self.configure(bg=c))

    def _on_enter(self, _event=None) -> None:
        # Cancel any pending hover_out to avoid race
        self._animator.cancel("hover_out")
        self._animate_bg("hover_in", self._base_bg, self._hover_bg)

    def _on_leave(self, _event=None) -> None:
        # Cancel any pending hover_in to avoid race
        self._animator.cancel("hover_in")
        self._animate_bg("hover_out", self._hover_bg, self._base_bg)

    def destroy(self) -> None:
        self._animator.cancel_all()
        super().destroy()


# ============================================================
# 7. BACKGROUND WORKER (real yt_dlp + ffmpeg)
# ============================================================
class DownloadWorker:
    """
    Background thread. Uses real yt_dlp + ffmpeg integration.
    Communicates with UI via queue.Queue.
    """

    def __init__(self, ui_queue: queue.Queue, abort_event: threading.Event):
        self.ui_queue = ui_queue
        self.abort_event = abort_event
        self._thread: Optional[threading.Thread] = None

    def is_running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def start_get_info(self, url: str) -> None:
        self.abort_event.clear()
        self._thread = threading.Thread(
            target=self._run_get_info, args=(url,), daemon=True
        )
        self._thread.start()

    def start_download(self, url: str, quality: str, save_path: str) -> None:
        self.abort_event.clear()
        self._thread = threading.Thread(
            target=self._run_download,
            args=(url, quality, save_path),
            daemon=True,
        )
        self._thread.start()

    # ---------- INFO ----------
    def _run_get_info(self, url: str) -> None:
        try:
            self.ui_queue.put(("status", "FETCHING_METADATA...", "FETCHING"))
            url = normalize_media_url(url)

            import yt_dlp  # type: ignore

            ydl_opts = {"quiet": True, "no_warnings": True, "extract_flat": False}

            with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                info = ydl.extract_info(url, download=False)

            if self.abort_event.is_set():
                self.ui_queue.put(("info_aborted", None))
                return

            entries = _info_entries(info)
            title = info.get("title") or next(
                (entry.get("title") for entry in entries if entry.get("title")),
                "UNKNOWN",
            )
            uploader = info.get("uploader") or next(
                (entry.get("uploader") for entry in entries if entry.get("uploader")),
                "UNKNOWN",
            )
            duration = info.get("duration")
            if not isinstance(duration, (int, float)) or duration <= 0:
                durations = [
                    entry.get("duration")
                    for entry in entries
                    if isinstance(entry.get("duration"), (int, float))
                ]
                duration = sum(durations) if durations else 0

            # Get available qualities from all entries (X threads may be playlists)
            qualities = set()
            for entry in entries:
                for f in entry.get("formats") or []:
                    try:
                        height = int(f.get("height"))
                    except (TypeError, ValueError):
                        continue
                    if height and f.get("vcodec") != "none":
                        if height <= 144:
                            qualities.add("144P")
                        elif height <= 240:
                            qualities.add("240P")
                        elif height <= 360:
                            qualities.add("360P")
                        elif height <= 480:
                            qualities.add("480P")
                        elif height <= 720:
                            qualities.add("720P")
                        elif height <= 1080:
                            qualities.add("1080P")
                        elif height <= 1440:
                            qualities.add("1440P_2K")
                        elif height <= 2160:
                            qualities.add("2160P_4K")

            quality_order = [
                "144P", "240P", "360P", "480P", "720P", "1080P",
                "1440P_2K", "2160P_4K",
            ]
            available = [q for q in quality_order if q in qualities]
            available.append("BEST_QUALITY")
            available.append("AUDIO_ONLY_MP3")

            self.ui_queue.put(
                ("info_done", {
                    "title": title,
                    "duration": _format_duration(duration),
                    "uploader": uploader,
                    "qualities": available,
                    "url": url,
                })
            )
        except Exception as exc:
            self.ui_queue.put(("error", _friendly_error(exc)))

    # ---------- DOWNLOAD ----------
    def _run_download(self, url: str, quality: str, save_path: str) -> None:
        try:
            url = normalize_media_url(url)
            save_path = os.path.abspath(os.path.expanduser(save_path))
            os.makedirs(save_path, exist_ok=True)

            import yt_dlp  # type: ignore

            ffmpeg_path = find_ffmpeg()
            has_ffmpeg = ffmpeg_path is not None

            is_audio_only = quality == "AUDIO_ONLY_MP3"
            if is_audio_only and not has_ffmpeg:
                raise RuntimeError(
                    "FFmpeg не найден: извлечение MP3 недоступно. "
                    "Запустите AUTO_FFMPEG.bat или установите FFmpeg."
                )

            format_str = build_format_selector(quality, has_ffmpeg)
            outtmpl = os.path.join(save_path, "%(title)s.%(ext)s")

            def progress_hook(d: dict) -> None:
                if self.abort_event.is_set():
                    raise Exception("ABORTED_BY_USER")
                if d.get("status") == "downloading":
                    total = d.get("total_bytes") or d.get("total_bytes_estimate", 0)
                    downloaded = d.get("downloaded_bytes", 0)
                    speed = d.get("speed", 0)
                    eta = d.get("eta", 0)
                    percent = (downloaded / total) * 100 if total > 0 else 0
                    self.ui_queue.put(("progress", percent, speed, eta))
                elif d.get("status") == "finished":
                    self.ui_queue.put(("progress", 100, 0, 0))

            ydl_opts = {
                "format": format_str,
                "outtmpl": outtmpl,
                "progress_hooks": [progress_hook],
                "quiet": False,
                "no_warnings": False,
            }

            if has_ffmpeg:
                ydl_opts["ffmpeg_location"] = os.path.dirname(ffmpeg_path)
                ydl_opts["merge_output_format"] = "mp4"

            if is_audio_only:
                ydl_opts["postprocessors"] = [
                    {
                        "key": "FFmpegExtractAudio",
                        "preferredcodec": "mp3",
                        "preferredquality": "320",
                    }
                ]
                ydl_opts.pop("merge_output_format", None)
            elif has_ffmpeg:
                ydl_opts["postprocessors"] = [
                    {"key": "FFmpegVideoConvertor", "preferedformat": "mp4"}
                ]

            ydl_opts = {k: v for k, v in ydl_opts.items() if v is not None}

            self.ui_queue.put(("status", "INITIATING_TRANSFER...", "DOWNLOADING"))

            with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                info = ydl.extract_info(url, download=False)
                entries = _info_entries(info)
                title = info.get("title") or next(
                    (entry.get("title") for entry in entries if entry.get("title")),
                    "VIDEO",
                )
                self.ui_queue.put(
                    ("info_msg", f"TARGET: {_display_text(title)}")
                )

                ydl.download([url])

                files = []
                for entry in entries:
                    path = _find_downloaded_file(ydl, entry, is_audio_only)
                    if path:
                        files.append(path)

                if not files:
                    try:
                        fallback = ydl.prepare_filename(info)
                    except Exception:
                        fallback = os.path.join(save_path, "output")
                    raise FileNotFoundError(f"FILE_NOT_FOUND: {fallback}")

                self.ui_queue.put(("download_done", files[0], title))

        except Exception as exc:
            if self.abort_event.is_set() or "ABORTED_BY_USER" in str(exc):
                self.ui_queue.put(("download_aborted", None))
            else:
                self.ui_queue.put(("error", _friendly_error(exc)))


# ============================================================
# 8. SETTINGS WINDOW
# ============================================================
class SettingsWindow(tk.Toplevel):
    def __init__(
        self,
        parent: tk.Misc,
        config: ConfigManager,
        on_save: Callable[[], None],
        app: "YouTubeDownloaderApp",
    ):
        super().__init__(parent)
        self.config = config
        self.on_save = on_save
        self.app = app

        self.title("CONFIGURATION_PANEL")
        self.configure(bg=COLORS["bg"])
        self.resizable(False, False)
        self.transient(parent)
        self.geometry("560x640")

        self._animator = Animator(self)

        self.api_var = tk.StringVar(value=str(self.config.get("youtube_api_key", "")))
        self.show_key_var = tk.BooleanVar(value=False)
        self.quality_var = tk.StringVar(
            value=str(self.config.get("default_quality", "1080P"))
        )
        ffmpeg_text, self._ffmpeg_color = self.app.get_ffmpeg_display()
        self.ffmpeg_var = tk.StringVar(value=ffmpeg_text)
        self.deps_var = tk.StringVar(
            value=self.app.get_dependency_summary()
        )

        self._build()
        self._center(parent)
        self.protocol("WM_DELETE_WINDOW", self._close)

    def _build(self) -> None:
        header = tk.Frame(self, bg=COLORS["bg"])
        header.pack(fill="x", padx=16, pady=(14, 8))
        tk.Label(
            header,
            text="> CONFIGURATION_PANEL",
            bg=COLORS["bg"],
            fg=COLORS["amber"],
            font=FONT_HEADER,
        ).pack(anchor="w")

        panel = Panel(self, "SETTINGS")
        panel.pack(fill="x", padx=16, pady=(0, 8))

        body = panel.body
        body.columnconfigure(0, weight=1)

        # API KEY
        tk.Label(
            body,
            text="YOUTUBE_API_KEY:",
            bg=COLORS["panel"],
            fg=COLORS["amber"],
            font=FONT_MONO_BOLD,
        ).grid(row=0, column=0, sticky="w")

        self.api_entry = ttk.Entry(
            body,
            textvariable=self.api_var,
            style="Terminal.TEntry",
            show="•",
        )
        self.api_entry.grid(row=1, column=0, sticky="ew", pady=(4, 0))

        # SHOW_API_KEY — shifted down
        tk.Checkbutton(
            body,
            text="SHOW_API_KEY",
            variable=self.show_key_var,
            command=self._toggle_key,
            bg=COLORS["panel"],
            fg=COLORS["muted"],
            selectcolor=COLORS["panel_alt"],
            activebackground=COLORS["panel"],
            activeforeground=COLORS["amber"],
            font=FONT_MONO_SM,
            highlightthickness=0,
            bd=0,
            anchor="w",
        ).grid(row=2, column=0, sticky="w", pady=(10, 14))

        # DEFAULT QUALITY
        tk.Label(
            body,
            text="DEFAULT_QUALITY:",
            bg=COLORS["panel"],
            fg=COLORS["amber"],
            font=FONT_MONO_BOLD,
        ).grid(row=3, column=0, sticky="w")

        self.quality_cb = ttk.Combobox(
            body,
            textvariable=self.quality_var,
            values=QUALITY_VALUES,
            state="readonly",
            style="Terminal.TCombobox",
        )
        self.quality_cb.grid(row=4, column=0, sticky="ew", pady=(4, 0))

        # DIAGNOSTICS / UPDATES
        diagnostics = Panel(self, "SYSTEM_DIAGNOSTICS")
        diagnostics.pack(fill="both", expand=True, padx=16, pady=(0, 8))
        diag = diagnostics.body

        tk.Label(
            diag,
            text="FFMPEG:",
            bg=COLORS["panel"],
            fg=COLORS["amber"],
            font=FONT_MONO_BOLD,
        ).pack(anchor="w")

        self.ffmpeg_lbl = tk.Label(
            diag,
            textvariable=self.ffmpeg_var,
            bg=COLORS["panel"],
            fg=COLORS[self._ffmpeg_color],
            font=FONT_MONO_SM,
            justify="left",
            anchor="w",
            wraplength=500,
        )
        self.ffmpeg_lbl.pack(fill="x", pady=(2, 6))

        TerminalButton(
            diag,
            text="[ AUTO_SEARCH_FFMPEG ]",
            command=self._search_ffmpeg,
            small=True,
        ).pack(anchor="w", pady=(0, 10))

        tk.Label(
            diag,
            text="DEPENDENCIES:",
            bg=COLORS["panel"],
            fg=COLORS["amber"],
            font=FONT_MONO_BOLD,
        ).pack(anchor="w")

        self.deps_lbl = tk.Label(
            diag,
            textvariable=self.deps_var,
            bg=COLORS["panel"],
            fg=COLORS["muted"],
            font=FONT_MONO_SM,
            justify="left",
            anchor="w",
            wraplength=500,
        )
        self.deps_lbl.pack(fill="x", pady=(2, 6))

        deps_actions = tk.Frame(diag, bg=COLORS["panel"])
        deps_actions.pack(fill="x")

        TerminalButton(
            deps_actions,
            text="[ CHECK_UPDATES ]",
            command=self._check_updates,
            small=True,
        ).pack(side="left")

        TerminalButton(
            deps_actions,
            text="[ UPDATE_ALL ]",
            command=self._update_dependencies,
            accent=True,
            small=True,
        ).pack(side="left", padx=(8, 0))

        # FOOTER
        footer = tk.Frame(self, bg=COLORS["bg"])
        footer.pack(fill="x", padx=16, pady=(0, 14))

        TerminalButton(
            footer, text="[ CANCEL ]", command=self._close
        ).pack(side="right", padx=(8, 0))

        TerminalButton(
            footer, text="[ SAVE_AND_EXIT ]", command=self._save, accent=True
        ).pack(side="right")

    def _toggle_key(self) -> None:
        self.api_entry.configure(show="" if self.show_key_var.get() else "•")

    def _search_ffmpeg(self) -> None:
        self.app.search_ffmpeg(manual=True)
        self.refresh_diagnostics()

    def refresh_ffmpeg(self) -> None:
        try:
            text, color = self.app.get_ffmpeg_display()
            self.ffmpeg_var.set(text)
            self.ffmpeg_lbl.configure(fg=COLORS[color])
        except tk.TclError:
            pass

    def _check_updates(self) -> None:
        self.app.check_dependencies(manual=True)
        self.refresh_diagnostics()

    def _update_dependencies(self) -> None:
        self.app.update_dependencies()
        self.refresh_diagnostics()

    def refresh_diagnostics(self) -> None:
        self.refresh_ffmpeg()
        try:
            self.deps_var.set(self.app.get_dependency_summary())
        except tk.TclError:
            pass

    def _save(self) -> None:
        self.config.set("youtube_api_key", self.api_var.get().strip())
        self.config.set("default_quality", self.quality_var.get())
        self.config.save()
        self.on_save()
        self._close()

    def _close(self) -> None:
        self._animator.cancel_all()
        try:
            self.grab_release()
        except tk.TclError:
            pass
        self.destroy()

    def _center(self, parent: tk.Misc) -> None:
        self.update_idletasks()
        pw, ph = parent.winfo_width(), parent.winfo_height()
        px, py = parent.winfo_rootx(), parent.winfo_rooty()
        w, h = self.winfo_width(), self.winfo_height()
        x = px + (pw - w) // 2
        y = py + (ph - h) // 2
        self.geometry(f"+{max(x, 0)}+{max(y, 0)}")

    def grab(self) -> None:
        try:
            self.grab_set()
        except tk.TclError:
            pass


# ============================================================
# 9. MAIN APPLICATION
# ============================================================
class YouTubeDownloaderApp:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title("YOUTUBE/X_DOWNLOADER_TERMINAL_V1.0")
        self.root.geometry("860x500")
        self.root.minsize(720, 470)
        self.root.configure(bg=COLORS["bg"])

        apply_terminal_style(self.root)

        self.config = ConfigManager()
        self.animator = Animator(self.root)

        self.ui_queue: queue.Queue = queue.Queue()
        self.abort_event = threading.Event()
        self.worker = DownloadWorker(self.ui_queue, self.abort_event)

        self.is_downloading = False
        self.is_fetching = False
        self._pulse_running = False
        self._settings_win: Optional[SettingsWindow] = None
        self._current_info_url: Optional[str] = None

        self.dependency_report: Optional[list[DependencyStatus]] = None
        self.dependency_check_running = False
        self.dependency_update_running = False
        self._dependency_error: Optional[str] = None
        self._dependency_updated = False
        self._auto_check_job: Optional[str] = None

        self.ffmpeg_install_running = False
        self._ffmpeg_progress_text = ""
        self._ffmpeg_error: Optional[str] = None
        self._ffmpeg_install_percent = -1
        self._pending_download_after_ffmpeg: Optional[
            tuple[str, str, str]
        ] = None

        self._build_vars()
        self._build_header()
        self._build_update_banner()
        self._build_input_panel()
        self._build_params_panel()
        self._build_actions()
        self._build_progress_row()  # created but NOT packed
        self._build_statusbar()

        self.root.protocol("WM_DELETE_WINDOW", self._on_close)

        # Apply saved settings
        self.quality_var.set(
            str(self.config.get("default_quality", "1080P"))
        )
        self.path_var.set(str(self.config.get("download_path", DOWNLOADS_DIR)))

        self._pulse_running = True
        self._start_status_pulse()
        self._poll_queue()
        self._auto_check_job = self.root.after(
            300, self._run_startup_dependency_check
        )

    # ---------- VARS ----------
    def _build_vars(self) -> None:
        self.url_var = tk.StringVar()
        self.quality_var = tk.StringVar(value="1080P")
        self.path_var = tk.StringVar(
            value=str(self.config.get("download_path", DOWNLOADS_DIR))
        )
        self.status_var = tk.StringVar(value="SYSTEM_READY")
        self.pill_var = tk.StringVar(value="● READY")
        self.info_text_var = tk.StringVar(value="")

    # ---------- HEADER ----------
    def _build_header(self) -> None:
        bar = tk.Frame(self.root, bg=COLORS["bg"])
        bar.pack(fill="x", padx=14, pady=(12, 10))

        tk.Label(
            bar,
            text="> YOUTUBE/X_DOWNLOADER_TERMINAL_V1.0",
            bg=COLORS["bg"],
            fg=COLORS["amber"],
            font=FONT_HEADER,
        ).pack(side="left")

        self.pill_lbl = tk.Label(
            bar,
            textvariable=self.pill_var,
            bg=COLORS["panel"],
            fg=COLORS["green"],
            font=FONT_MONO_BOLD,
            padx=10,
            pady=4,
            highlightbackground=COLORS["border"],
            highlightthickness=1,
        )
        self.pill_lbl.pack(side="right", padx=(8, 0))

        TerminalButton(
            bar,
            text="[SETTINGS]",
            command=self.open_settings,
            small=True,
        ).pack(side="right")

    # ---------- UPDATE BANNER ----------
    def _build_update_banner(self) -> None:
        self.update_banner_text = tk.StringVar(value="")
        self.update_banner = tk.Frame(
            self.root,
            bg=COLORS["panel_alt"],
            highlightbackground=COLORS["amber"],
            highlightthickness=1,
        )

        tk.Label(
            self.update_banner,
            textvariable=self.update_banner_text,
            bg=COLORS["panel_alt"],
            fg=COLORS["text"],
            font=FONT_MONO_SM,
            justify="left",
            anchor="w",
            wraplength=620,
        ).pack(fill="x", padx=10, pady=(8, 4))

        banner_actions = tk.Frame(self.update_banner, bg=COLORS["panel_alt"])
        banner_actions.pack(fill="x", padx=10, pady=(0, 8))

        self.update_banner_btn = TerminalButton(
            banner_actions,
            text="[ UPDATE_ALL ]",
            command=self.update_dependencies,
            accent=True,
            small=True,
        )
        self.update_banner_btn.pack(side="right", padx=(8, 0))

        TerminalButton(
            banner_actions,
            text="[ LATER ]",
            command=self.hide_update_banner,
            small=True,
        ).pack(side="right")

    def _show_update_banner(self) -> None:
        if not self.update_banner.winfo_manager():
            self.update_banner.pack(
                fill="x",
                padx=14,
                pady=(0, 8),
                before=self.input_panel,
            )

    def hide_update_banner(self) -> None:
        if self.update_banner.winfo_manager():
            self.update_banner.pack_forget()

    # ---------- URL ----------
    def _build_input_panel(self) -> None:
        panel = Panel(self.root, "INPUT_SOURCE")
        panel.pack(fill="x", padx=14, pady=(0, 10))
        self.input_panel = panel

        tk.Label(
            panel.body,
            text="URL_INPUT (YouTube / X):",
            bg=COLORS["panel"],
            fg=COLORS["amber"],
            font=FONT_MONO_BOLD,
        ).pack(anchor="w")

        self.url_entry = ttk.Entry(
            panel.body,
            textvariable=self.url_var,
            style="Terminal.TEntry",
        )
        self.url_entry.pack(fill="x", pady=(4, 0))
        self.url_entry.focus_set()

        # Info text (title / channel / duration)
        self.info_label = tk.Label(
            panel.body,
            textvariable=self.info_text_var,
            bg=COLORS["panel"],
            fg=COLORS["text"],
            font=FONT_MONO_SM,
            justify="left",
            anchor="w",
        )
        self.info_label.pack(fill="x", pady=(8, 0))

        # Invalidate info on URL change
        self.url_var.trace_add("write", self._invalidate_video_info)

    def _invalidate_video_info(self, *_args: Any) -> None:
        self.info_text_var.set("")
        self._current_info_url = None

    # ---------- PARAMS ----------
    def _build_params_panel(self) -> None:
        panel = Panel(self.root, "DOWNLOAD_PARAMETERS")
        panel.pack(fill="x", padx=14, pady=(0, 12))

        grid = tk.Frame(panel.body, bg=COLORS["panel"])
        grid.pack(fill="x")
        grid.columnconfigure(0, weight=1)
        grid.columnconfigure(1, weight=2)

        # QUALITY
        tk.Label(
            grid,
            text="QUALITY_SELECT:",
            bg=COLORS["panel"],
            fg=COLORS["amber"],
            font=FONT_MONO_BOLD,
        ).grid(row=0, column=0, sticky="w")

        self.quality_cb = ttk.Combobox(
            grid,
            textvariable=self.quality_var,
            values=QUALITY_VALUES,
            state="readonly",
            style="Terminal.TCombobox",
        )
        self.quality_cb.grid(
            row=1, column=0, sticky="ew", padx=(0, 12), pady=(4, 0)
        )

        # SAVE PATH
        tk.Label(
            grid,
            text="SAVE_PATH:",
            bg=COLORS["panel"],
            fg=COLORS["amber"],
            font=FONT_MONO_BOLD,
        ).grid(row=0, column=1, sticky="w")

        path_row = tk.Frame(grid, bg=COLORS["panel"])
        path_row.grid(row=1, column=1, sticky="ew", pady=(4, 0))
        path_row.columnconfigure(0, weight=1)

        ttk.Entry(
            path_row,
            textvariable=self.path_var,
            style="Terminal.TEntry",
        ).grid(row=0, column=0, sticky="ew")

        TerminalButton(
            path_row,
            text="[...]",
            command=self._browse_folder,
            small=True,
        ).grid(row=0, column=1, padx=(6, 0))

    # ---------- ACTION BUTTONS ----------
    def _build_actions(self) -> None:
        row = tk.Frame(self.root, bg=COLORS["bg"])
        row.pack(fill="x", padx=14, pady=(0, 10))

        self.btn_info = TerminalButton(
            row, text="[ GET_INFO ]", command=self.on_get_info
        )
        self.btn_info.pack(side="left")

        self.btn_start = TerminalButton(
            row, text="[ START_DL ]", command=self.on_start_dl, accent=True
        )
        self.btn_start.pack(side="left", padx=10)

        self.btn_abort = TerminalButton(
            row, text="[ ABORT ]", command=self.on_abort, danger=True
        )
        self.btn_abort.pack(side="left")
        self.btn_abort.configure(state="disabled")

    # ---------- PROGRESS (HIDDEN BY DEFAULT) ----------
    def _build_progress_row(self) -> None:
        self.progress_row = tk.Frame(self.root, bg=COLORS["bg"])
        # IMPORTANT: do NOT pack here — panel is hidden.

        self.progress_bar = ttk.Progressbar(
            self.progress_row,
            mode="determinate",
            maximum=100,
            style="Terminal.Horizontal.TProgressbar",
        )
        self.progress_bar.pack(side="left", fill="x", expand=True)

        self.progress_lbl = tk.Label(
            self.progress_row,
            text="0%",
            bg=COLORS["bg"],
            fg=COLORS["amber"],
            font=FONT_MONO_BOLD,
            width=6,
            anchor="e",
        )
        self.progress_lbl.pack(side="right", padx=(10, 0))

        # Status line under progress
        self.progress_status_lbl = tk.Label(
            self.progress_row,
            text="PROG: 0.0% | SPD: 0 MB/S",
            bg=COLORS["bg"],
            fg=COLORS["amber_dim"],
            font=FONT_MONO_SM,
            anchor="w",
        )
        # Will be packed below progress_bar in _show_progress

    # ---------- STATUS BAR ----------
    def _build_statusbar(self) -> None:
        bar = tk.Frame(
            self.root,
            bg=COLORS["panel"],
            height=28,
            highlightbackground=COLORS["border"],
            highlightthickness=1,
        )
        bar.pack(fill="x", side="bottom")
        bar.pack_propagate(False)

        self.status_dot = tk.Label(
            bar,
            text="●",
            bg=COLORS["panel"],
            fg=COLORS["amber"],
            font=FONT_MONO,
        )
        self.status_dot.pack(side="left", padx=(12, 6))

        tk.Label(
            bar,
            textvariable=self.status_var,
            bg=COLORS["panel"],
            fg=COLORS["text"],
            font=FONT_MONO,
        ).pack(side="left")

        tk.Label(
            bar,
            text=f"PID: {os.getpid()}  |  v1.0",
            bg=COLORS["panel"],
            fg=COLORS["muted"],
            font=FONT_MONO_SM,
        ).pack(side="right", padx=12)

    # ---------- ANIMATIONS ----------
    def _start_status_pulse(self) -> None:
        if not self._pulse_running:
            return
        spec = AnimationSpec(
            name="status_pulse",
            start=COLORS["amber_dim"],
            path=build_color_path(COLORS["amber_dim"], COLORS["amber"], steps=8)
                 + build_color_path(COLORS["amber"], COLORS["amber_dim"], steps=8),
            end=COLORS["amber_dim"],
            duration_ms=1600,
            interval_ms=80,
        )
        self.animator.run(
            spec,
            apply_frame=lambda c: self.status_dot.configure(fg=c),
            on_done=self._start_status_pulse,
        )

    def _flash_status_dot(self, target_color: str) -> None:
        try:
            current = self.status_dot.cget("fg")
        except tk.TclError:
            return
        spec = AnimationSpec(
            name="status_flash",
            start=current,
            path=build_color_path(current, target_color, steps=6),
            end=target_color,
            duration_ms=300,
            interval_ms=40,
        )
        self.animator.run(
            spec, apply_frame=lambda c: self.status_dot.configure(fg=c)
        )

    def _show_progress(self) -> None:
        """Animate progress row appearance: height 0 → target."""
        if self.progress_row.winfo_manager():
            return  # already shown

        target_height = 50  # px, enough for bar + label

        # Pack but hidden (height=0, propagate=False)
        self.progress_row.pack(
            fill="x",
            padx=14,
            pady=(0, 10),
            before=self.status_dot.master,
        )
        self.progress_row.pack_propagate(False)
        self.progress_row.configure(height=0)

        # Pack internal widgets after container has height
        self.progress_bar.pack(side="top", fill="x", padx=0, pady=(0, 4))
        self.progress_status_lbl.pack(side="left", fill="x", expand=True)
        self.progress_lbl.pack(side="right")

        # Animate height
        steps = 8
        path = [int(target_height * (i / steps)) for i in range(1, steps)]
        spec = AnimationSpec(
            name="progress_reveal",
            start=0,
            path=path,
            end=target_height,
            duration_ms=200,
            interval_ms=25,
        )

        def apply(v: int) -> None:
            try:
                self.progress_row.configure(height=v)
            except tk.TclError:
                pass

        self.animator.run(spec, apply_frame=apply)

    def _hide_progress(self) -> None:
        """Animate progress row disappearance: height → 0, then pack_forget."""
        if not self.progress_row.winfo_manager():
            return

        try:
            current_height = self.progress_row.winfo_height()
        except tk.TclError:
            current_height = 50

        steps = 8
        path = [int(current_height * (1 - i / steps)) for i in range(1, steps)]

        spec = AnimationSpec(
            name="progress_hide",
            start=current_height,
            path=path,
            end=0,
            duration_ms=180,
            interval_ms=22,
        )

        def apply(v: int) -> None:
            try:
                self.progress_row.configure(height=v)
            except tk.TclError:
                pass

        def on_done() -> None:
            try:
                if self.progress_row.winfo_exists():
                    self.progress_row.pack_forget()
                # Reset internal widgets
                for child in self.progress_row.winfo_children():
                    child.pack_forget()
                self.progress_bar["value"] = 0
                self.progress_lbl.configure(text="0%")
                self.progress_status_lbl.configure(
                    text="PROG: 0.0% | SPD: 0 MB/S"
                )
            except tk.TclError:
                pass

        self.animator.run(
            spec, apply_frame=apply, on_done=on_done
        )

    def _animate_progress_to(
        self, target: int, duration_ms: int = 300
    ) -> None:
        try:
            current = int(float(self.progress_bar["value"]))
        except (tk.TclError, ValueError):
            current = 0
        steps = 12
        path = [
            int(current + (target - current) * (i / steps))
            for i in range(1, steps)
        ]
        spec = AnimationSpec(
            name="progress_slide",
            start=current,
            path=path,
            end=target,
            duration_ms=duration_ms,
            interval_ms=max(10, duration_ms // (steps + 1)),
        )

        def apply(v: int) -> None:
            self.progress_bar["value"] = v
            self.progress_lbl.configure(text=f"{int(v)}%")

        self.animator.run(spec, apply_frame=apply)

    # ---------- STATE ----------
    def _set_status(
        self,
        text: str,
        pill: Optional[str] = None,
        color: Optional[str] = None,
    ) -> None:
        self.status_var.set(text)
        if pill is not None:
            self.pill_var.set(f"● {pill}")
        if color:
            self.pill_lbl.configure(fg=color)

    # ---------- USER ACTIONS ----------
    def _browse_folder(self) -> None:
        initial = self.path_var.get() or str(Path.home())
        chosen = filedialog.askdirectory(initialdir=initial)
        if chosen:
            self.path_var.set(chosen)
            self.config.set("download_path", chosen)
            self.config.save()

    def on_get_info(self) -> None:
        if self.dependency_update_running:
            self._set_status(
                "DEPENDENCY_UPDATE_IN_PROGRESS", "WAIT", COLORS["amber"]
            )
            return
        if self.ffmpeg_install_running:
            self._set_status(
                "FFMPEG_INSTALL_IN_PROGRESS", "WAIT", COLORS["amber"]
            )
            return
        if self.is_downloading or self.is_fetching:
            return
        url = self.url_var.get().strip()
        if not url:
            self._set_status("URL_INPUT_EMPTY", "URL_EMPTY", COLORS["red"])
            return

        # Validate URL format first
        try:
            normalize_media_url(url)
        except ValueError as exc:
            self._set_status(f"URL_INVALID: {exc}", "ERROR", COLORS["red"])
            self._flash_status_dot(COLORS["red"])
            return

        self.is_fetching = True
        self.btn_info.configure(state="disabled")
        self._set_status("FETCHING_METADATA...", "FETCHING", COLORS["amber"])
        self._flash_status_dot(COLORS["amber"])
        self.worker.start_get_info(url)

    def on_start_dl(self) -> None:
        if self.dependency_update_running:
            self._set_status(
                "DEPENDENCY_UPDATE_IN_PROGRESS", "WAIT", COLORS["amber"]
            )
            return
        if self.ffmpeg_install_running:
            self._set_status(
                "FFMPEG_INSTALL_IN_PROGRESS", "WAIT", COLORS["amber"]
            )
            return
        if self.is_downloading or self.is_fetching:
            return
        url = self.url_var.get().strip()
        if not url:
            self._set_status("URL_INPUT_EMPTY", "URL_EMPTY", COLORS["red"])
            return

        # Validate URL format first
        try:
            normalize_media_url(url)
        except ValueError as exc:
            self._set_status(f"URL_INVALID: {exc}", "ERROR", COLORS["red"])
            self._flash_status_dot(COLORS["red"])
            return

        quality = self.quality_var.get()
        save_path = self.path_var.get()
        if quality == "AUDIO_ONLY_MP3" and find_ffmpeg() is None:
            self._ffmpeg_error = None
            if os.name != "nt":
                self._set_status("FFMPEG_NOT_FOUND", "ERROR", COLORS["red"])
                self._flash_status_dot(COLORS["red"])
                messagebox.showwarning(
                    "FFmpeg",
                    "FFmpeg не найден: извлечение MP3 недоступно.\n"
                    "Установите FFmpeg через пакетный менеджер системы.",
                    parent=self.root,
                )
                return
            if messagebox.askyesno(
                "FFmpeg",
                "FFmpeg не найден.\n"
                "Для извлечения MP3 нужен FFmpeg.\n"
                f"Скачать автоматически (~{FFMPEG_DOWNLOAD_SIZE_MB} МБ)?",
                parent=self.root,
            ):
                self.start_ffmpeg_install(
                    pending_download=(url, quality, save_path)
                )
            else:
                self._set_status("FFMPEG_NOT_FOUND", "ERROR", COLORS["red"])
                self._flash_status_dot(COLORS["red"])
                messagebox.showwarning(
                    "FFmpeg",
                    "FFmpeg не найден: извлечение MP3 недоступно.\n"
                    "Запустите AUTO_FFMPEG.bat или установите FFmpeg вручную.",
                    parent=self.root,
                )
            return

        self._begin_download(url, quality, save_path)

    def _begin_download(
        self, url: str, quality: str, save_path: str
    ) -> None:
        self.is_downloading = True
        self.abort_event.clear()

        self.btn_start.configure(state="disabled")
        self.btn_info.configure(state="disabled")
        self.btn_abort.configure(state="normal")

        self._set_status("DOWNLOADING...", "DOWNLOADING", COLORS["amber"])
        self._flash_status_dot(COLORS["amber"])

        self.progress_bar["value"] = 0
        self.progress_lbl.configure(text="0%")
        self._show_progress()

        self.worker.start_download(url, quality, save_path)

    def on_abort(self) -> None:
        if not self.is_downloading and not self.is_fetching:
            return
        self.abort_event.set()
        self._set_status("ABORTING...", "ABORTING", COLORS["red"])

    # ---------- QUEUE POLLING ----------
    def _poll_queue(self) -> None:
        try:
            while True:
                item = self.ui_queue.get_nowait()
                self._handle_worker_message(item)
        except queue.Empty:
            pass

        if self.root.winfo_exists():
            self.root.after(50, self._poll_queue)

    def _handle_worker_message(self, item: tuple) -> None:
        kind = item[0]
        payload = item[1] if len(item) > 1 else None

        if kind == "status":
            pill = str(payload).replace("...", "")
            self._set_status(str(payload), pill, COLORS["amber"])

        elif kind == "info_msg":
            # Informational message during download
            self.progress_status_lbl.configure(text=str(payload))

        elif kind == "info_done":
            data = payload
            self.is_fetching = False
            self.btn_info.configure(state="normal")
            self._current_info_url = data.get("url")

            title = _display_text(data.get("title", "UNKNOWN"), 100)
            duration = data.get("duration", "N/A")
            uploader = _display_text(data.get("uploader", "UNKNOWN"), 60)
            qualities = data.get("qualities", QUALITY_VALUES)

            self.quality_cb.configure(values=qualities)
            self.info_text_var.set(
                f"TITLE: {title}\nCH: {uploader}\nDUR: {duration}"
            )

            self._set_status(
                "METADATA_ACQUIRED",
                "READY",
                COLORS["green"],
            )
            self._flash_status_dot(COLORS["green"])

        elif kind == "info_aborted":
            self.is_fetching = False
            self.btn_info.configure(state="normal")
            self._set_status("SYSTEM_READY", "READY", COLORS["green"])
            self._flash_status_dot(COLORS["green"])

        elif kind == "progress":
            # payload is percent, but we receive (percent, speed, eta) from worker
            if len(item) >= 4:
                percent, speed, eta = item[1], item[2], item[3]
            else:
                percent = int(payload)
                speed = 0
                eta = 0

            self._animate_progress_to(int(percent), duration_ms=180)

            speed_str = (
                f"{speed / (1024 * 1024):.1f} MB/S" if speed else "0 MB/S"
            )
            try:
                self.progress_status_lbl.configure(
                    text=f"PROG: {percent:.1f}% | SPD: {speed_str}"
                )
            except tk.TclError:
                pass

        elif kind == "download_done":
            self.is_downloading = False
            filename = payload if payload else "UNKNOWN"
            title = item[2] if len(item) > 2 else "VIDEO"
            self._animate_progress_to(100, duration_ms=200)
            self.root.after(
                220, lambda: self._finish_download(True, filename, title)
            )

        elif kind == "download_aborted":
            self.is_downloading = False
            self._finish_download(False, None, None)

        elif kind == "deps_checked":
            report = item[1] if len(item) > 1 and item[1] is not None else []
            manual = bool(item[2]) if len(item) > 2 else False
            error = item[3] if len(item) > 3 else None
            self.dependency_check_running = False
            self.dependency_report = report
            self._dependency_error = error
            self._refresh_settings_diagnostics()

            updates = [entry for entry in report if entry.needs_update]
            unknown = [entry for entry in report if entry.status == "unknown"]
            if updates:
                self.update_banner_text.set(summarize_updates(report))
                self._show_update_banner()
                if manual:
                    self._set_status(
                        "UPDATES_AVAILABLE", "UPDATE", COLORS["amber"]
                    )
            else:
                self.hide_update_banner()
                if manual:
                    if unknown:
                        self._set_status(
                            "DEPENDENCY_CHECK_FAILED", "ERROR", COLORS["red"]
                        )
                    else:
                        self._set_status(
                            "DEPENDENCIES_UP_TO_DATE",
                            "READY",
                            COLORS["green"],
                        )

        elif kind == "deps_update_done":
            success = bool(item[1]) if len(item) > 1 else False
            message = str(item[2]) if len(item) > 2 else ""
            self.dependency_update_running = False
            self.update_banner_btn.configure(state="normal")
            if success:
                self._dependency_updated = True
                self.dependency_report = None
                self.hide_update_banner()
                self._set_status(
                    "DEPENDENCIES_UPDATED", "DONE", COLORS["green"]
                )
                self._flash_status_dot(COLORS["green"])
            else:
                self._set_status(
                    "DEPENDENCY_UPDATE_FAILED", "ERROR", COLORS["red"]
                )
                self._flash_status_dot(COLORS["red"])
            self._refresh_settings_diagnostics()
            if success:
                messagebox.showinfo("Dependencies", message)
            else:
                messagebox.showerror("Dependencies", message)

        elif kind == "ffmpeg_install_progress":
            stage = str(item[1]) if len(item) > 1 else ""
            done = int(item[2]) if len(item) > 2 else 0
            total = int(item[3]) if len(item) > 3 else 0
            self._handle_ffmpeg_progress(stage, done, total)

        elif kind == "ffmpeg_install_done":
            success = bool(item[1]) if len(item) > 1 else False
            message = str(item[2]) if len(item) > 2 else ""
            pending = self._pending_download_after_ffmpeg
            self._pending_download_after_ffmpeg = None
            self.ffmpeg_install_running = False
            self._ffmpeg_progress_text = ""
            if success:
                self._ffmpeg_error = None
            else:
                self._ffmpeg_error = message
            self._refresh_settings_diagnostics()

            if success:
                self._set_status("FFMPEG_READY", "READY", COLORS["green"])
                self._flash_status_dot(COLORS["green"])
                if pending is not None:
                    url, quality, save_path = pending
                    self._begin_download(url, quality, save_path)
                else:
                    self.btn_info.configure(state="normal")
                    self.btn_start.configure(state="normal")
                    self.btn_abort.configure(state="disabled")
                    self._hide_progress()
                    messagebox.showinfo(
                        "FFmpeg", message, parent=self._dialog_parent()
                    )
            else:
                self.btn_info.configure(state="normal")
                self.btn_start.configure(state="normal")
                self.btn_abort.configure(state="disabled")
                self._hide_progress()
                self._set_status(
                    "FFMPEG_INSTALL_FAILED", "ERROR", COLORS["red"]
                )
                self._flash_status_dot(COLORS["red"])
                messagebox.showerror(
                    "FFmpeg", message, parent=self._dialog_parent()
                )

        elif kind == "error":
            self.is_downloading = False
            self.is_fetching = False
            self._finish_download(False, None, None)
            self._set_status(f"ERROR: {payload}", "ERROR", COLORS["red"])
            self._flash_status_dot(COLORS["red"])
            messagebox.showerror("Error", str(payload))

    def _finish_download(
        self,
        success: bool,
        filename: Optional[str],
        title: Optional[str],
    ) -> None:
        self.btn_start.configure(state="normal")
        self.btn_info.configure(state="normal")
        self.btn_abort.configure(state="disabled")
        self._hide_progress()

        if success:
            self._set_status(
                f"SUCCESS: {os.path.basename(str(filename))}",
                "DONE",
                COLORS["green"],
            )
        else:
            self._set_status(
                "ABORTED" if self.abort_event.is_set() else "SYSTEM_READY",
                "READY",
                COLORS["red"] if self.abort_event.is_set() else COLORS["green"],
            )
        self._flash_status_dot(
            COLORS["green"] if not self.abort_event.is_set() else COLORS["red"]
        )

    # ---------- SETTINGS ----------
    def open_settings(self) -> None:
        if (
            self._settings_win is not None
            and self._settings_win.winfo_exists()
        ):
            self._settings_win.lift()
            self._settings_win.focus_force()
            return
        self._settings_win = SettingsWindow(
            self.root, self.config, self._apply_settings, self
        )
        self._settings_win.grab()

    def _apply_settings(self) -> None:
        self.quality_var.set(
            str(self.config.get("default_quality", "1080P"))
        )
        self.path_var.set(str(self.config.get("download_path", DOWNLOADS_DIR)))
        self._set_status("CONFIG_SAVED", "READY", COLORS["green"])
        self._flash_status_dot(COLORS["green"])

    # ---------- FFMPEG ----------
    def _dialog_parent(self) -> tk.Misc:
        """Return the active settings window or the main window."""
        win = self._settings_win
        if win is not None:
            try:
                if win.winfo_exists():
                    return win
            except tk.TclError:
                pass
        return self.root

    def get_ffmpeg_display(self) -> tuple[str, str]:
        """Return FFmpeg status text and palette color key for settings."""
        if self.ffmpeg_install_running:
            text = self._ffmpeg_progress_text or "Подготовка FFmpeg..."
            return text, "amber"
        path = find_ffmpeg()
        if path:
            return path, "green"
        if self._ffmpeg_error:
            first_line = self._ffmpeg_error.splitlines()[0]
            return f"NOT FOUND: {first_line[:200]}", "red"
        return (
            "NOT FOUND: нажмите AUTO_SEARCH_FFMPEG для поиска и загрузки",
            "red",
        )

    def search_ffmpeg(self, manual: bool = True) -> Optional[str]:
        """Find FFmpeg and offer automatic download when it is missing."""
        if self.ffmpeg_install_running:
            if manual:
                self._set_status(
                    "FFMPEG_INSTALL_IN_PROGRESS", "WAIT", COLORS["amber"]
                )
            return None

        path = find_ffmpeg()
        if path:
            self._ffmpeg_error = None
            if manual:
                self._set_status("FFMPEG_FOUND", "READY", COLORS["green"])
                self._flash_status_dot(COLORS["green"])
            self._refresh_settings_diagnostics()
            return path

        self._ffmpeg_error = None
        self._refresh_settings_diagnostics()
        if not manual:
            return None

        if os.name != "nt":
            self._set_status("FFMPEG_NOT_FOUND", "ERROR", COLORS["red"])
            self._flash_status_dot(COLORS["red"])
            messagebox.showwarning(
                "FFmpeg",
                "FFmpeg не найден.\n"
                "Автоматическая установка доступна только в Windows.\n"
                "Установите FFmpeg через пакетный менеджер системы.",
                parent=self._dialog_parent(),
            )
            return None

        if messagebox.askyesno(
            "FFmpeg",
            "FFmpeg не найден.\n"
            f"Скачать автоматически (~{FFMPEG_DOWNLOAD_SIZE_MB} МБ)?\n"
            "Он нужен для извлечения MP3 и объединения видео.",
            parent=self._dialog_parent(),
        ):
            self.start_ffmpeg_install()
        else:
            self._set_status("FFMPEG_NOT_FOUND", "ERROR", COLORS["red"])
            self._flash_status_dot(COLORS["red"])
        return None

    def start_ffmpeg_install(
        self, pending_download: Optional[tuple[str, str, str]] = None
    ) -> None:
        if self.ffmpeg_install_running:
            return
        if self.dependency_update_running:
            messagebox.showinfo(
                "FFmpeg",
                "Дождитесь завершения обновления зависимостей.",
                parent=self._dialog_parent(),
            )
            return
        if self.is_downloading or self.is_fetching:
            messagebox.showinfo(
                "FFmpeg",
                "Дождитесь завершения текущей загрузки или получения метаданных.",
                parent=self._dialog_parent(),
            )
            return

        self.ffmpeg_install_running = True
        self._ffmpeg_error = None
        self._ffmpeg_progress_text = "Подготовка загрузки FFmpeg..."
        self._ffmpeg_install_percent = -1
        self._pending_download_after_ffmpeg = pending_download

        self._set_status(
            "DOWNLOADING_FFMPEG...", "FFMPEG", COLORS["amber"]
        )
        self._flash_status_dot(COLORS["amber"])
        self.btn_info.configure(state="disabled")
        self.btn_start.configure(state="disabled")
        self.btn_abort.configure(state="disabled")
        self.progress_bar["value"] = 0
        self.progress_lbl.configure(text="0%")
        self.progress_status_lbl.configure(text="FFMPEG: подготовка...")
        self._show_progress()
        self._refresh_settings_diagnostics()

        threading.Thread(
            target=self._run_ffmpeg_install,
            daemon=True,
        ).start()

    def _run_ffmpeg_install(self) -> None:
        def progress(stage: str, done: int, total: int) -> None:
            self.ui_queue.put(
                ("ffmpeg_install_progress", stage, done, total)
            )

        try:
            success, message = download_and_install_ffmpeg(
                BASE_DIR, progress=progress
            )
        except Exception as exc:
            success, message = False, str(exc)
        self.ui_queue.put(("ffmpeg_install_done", success, message))

    def _handle_ffmpeg_progress(
        self, stage: str, done: int, total: int
    ) -> None:
        if not self.ffmpeg_install_running:
            return
        mb_done = done / (1024 * 1024)

        if stage == "download":
            if total > 0:
                percent = min(100, int(done * 100 / total))
                mb_total = total / (1024 * 1024)
                text = (
                    f"Скачивание FFmpeg... {percent}% "
                    f"({mb_done:.1f} / {mb_total:.1f} МБ)"
                )
                if percent != self._ffmpeg_install_percent:
                    self._ffmpeg_install_percent = percent
                    self._set_status(
                        f"DOWNLOADING_FFMPEG... {percent}%",
                        "FFMPEG",
                        COLORS["amber"],
                    )
                    try:
                        self.progress_bar["value"] = percent
                        self.progress_lbl.configure(text=f"{percent}%")
                        self.progress_status_lbl.configure(
                            text=f"FFMPEG: {percent}%"
                        )
                    except tk.TclError:
                        pass
            else:
                text = f"Скачивание FFmpeg... {mb_done:.1f} МБ"
                try:
                    self.progress_status_lbl.configure(
                        text=f"FFMPEG: {mb_done:.1f} МБ"
                    )
                except tk.TclError:
                    pass
        elif stage == "extract":
            text = "Распаковка FFmpeg..."
            self._set_status(
                "EXTRACTING_FFMPEG...", "FFMPEG", COLORS["amber"]
            )
            try:
                self.progress_bar["value"] = 100
                self.progress_lbl.configure(text="100%")
                self.progress_status_lbl.configure(
                    text="FFMPEG: распаковка..."
                )
            except tk.TclError:
                pass
        elif stage == "verify":
            text = "Проверка FFmpeg..."
            self._set_status(
                "CHECKING_FFMPEG...", "FFMPEG", COLORS["amber"]
            )
            try:
                self.progress_status_lbl.configure(
                    text="FFMPEG: проверка..."
                )
            except tk.TclError:
                pass
        else:
            return

        self._ffmpeg_progress_text = text
        self._refresh_settings_diagnostics()

    # ---------- DEPENDENCIES ----------
    def _dependency_packages(self) -> list[str]:
        return load_requirement_names(
            os.path.join(BASE_DIR, "requirements.txt")
        )

    def _run_startup_dependency_check(self) -> None:
        self._auto_check_job = None
        self.check_dependencies(manual=False)

    def check_dependencies(self, manual: bool = False) -> None:
        if getattr(sys, "frozen", False):
            if manual:
                messagebox.showinfo(
                    "Dependencies",
                    "В EXE-сборке проверка и обновление зависимостей недоступны.\n"
                    "Запустите приложение из исходников или пересоберите EXE.",
                )
            return
        if self.dependency_update_running:
            if manual:
                self._set_status(
                    "DEPENDENCY_UPDATE_IN_PROGRESS", "WAIT", COLORS["amber"]
                )
            return
        if self.dependency_check_running:
            if manual:
                self._set_status(
                    "DEPENDENCY_CHECK_IN_PROGRESS", "WAIT", COLORS["amber"]
                )
            return
        if self.ffmpeg_install_running:
            if manual:
                self._set_status(
                    "FFMPEG_INSTALL_IN_PROGRESS", "WAIT", COLORS["amber"]
                )
            return

        self.dependency_check_running = True
        self._dependency_error = None
        self._dependency_updated = False
        if manual:
            self._set_status(
                "CHECKING_DEPENDENCIES...", "CHECKING", COLORS["amber"]
            )
        self._refresh_settings_diagnostics()
        threading.Thread(
            target=self._run_dependency_check,
            args=(self._dependency_packages(), manual),
            daemon=True,
        ).start()

    def _run_dependency_check(
        self, packages: list[str], manual: bool
    ) -> None:
        error: Optional[str] = None
        try:
            report = check_dependencies(packages)
        except Exception as exc:
            report = []
            error = str(exc)
        self.ui_queue.put(("deps_checked", report, manual, error))

    def update_dependencies(self) -> None:
        if self.dependency_update_running:
            return
        if self.dependency_check_running:
            self._set_status(
                "DEPENDENCY_CHECK_IN_PROGRESS", "WAIT", COLORS["amber"]
            )
            return
        if self.ffmpeg_install_running:
            self._set_status(
                "FFMPEG_INSTALL_IN_PROGRESS", "WAIT", COLORS["amber"]
            )
            return
        if getattr(sys, "frozen", False):
            messagebox.showinfo(
                "Dependencies",
                "Встроенная EXE-сборка не может обновлять зависимости через pip.\n"
                "Обновите исходники и пересоберите приложение.",
            )
            return
        if self.is_downloading or self.is_fetching:
            messagebox.showinfo(
                "Dependencies",
                "Дождитесь завершения текущей загрузки или получения метаданных.",
            )
            return

        self.dependency_update_running = True
        self._dependency_updated = False
        self._set_status(
            "UPDATING_DEPENDENCIES...", "UPDATING", COLORS["amber"]
        )
        self.update_banner_btn.configure(state="disabled")
        self._refresh_settings_diagnostics()
        threading.Thread(
            target=self._run_dependency_update,
            args=(self._dependency_packages(),),
            daemon=True,
        ).start()

    def _run_dependency_update(self, packages: list[str]) -> None:
        try:
            success, message = update_packages(packages)
            self.ui_queue.put(("deps_update_done", success, message))
        except Exception as exc:
            self.ui_queue.put(("deps_update_done", False, str(exc)))

    def get_dependency_summary(self) -> str:
        if getattr(sys, "frozen", False):
            return (
                "EXE-сборка: проверка и обновление зависимостей "
                "недоступны."
            )
        if self.dependency_update_running:
            return "Обновление зависимостей..."
        if self.dependency_check_running:
            return "Проверка версий..."
        if self._dependency_updated:
            return (
                "Обновление зависимостей завершено. "
                "Перезапустите приложение."
            )
        report = self.dependency_report
        if report is None:
            return "Проверка ещё не выполнялась."
        if self._dependency_error:
            return f"Ошибка проверки: {self._dependency_error[:160]}"

        updates = [item for item in report if item.needs_update]
        unknown = [item for item in report if item.status == "unknown"]
        if updates:
            lines = []
            for item in updates[:6]:
                if item.installed:
                    lines.append(
                        f"{item.name}: {item.installed} -> {item.latest}"
                    )
                else:
                    lines.append(
                        f"{item.name}: не установлено -> {item.latest}"
                    )
            if len(updates) > 6:
                lines.append(f"... и ещё {len(updates) - 6}")
            return "Доступны обновления:\n" + "\n".join(lines)
        if unknown:
            return f"Не удалось проверить {len(unknown)} пакет(ов)."
        return f"Все зависимости актуальны ({len(report)})."

    def _refresh_settings_diagnostics(self) -> None:
        if (
            self._settings_win is not None
            and self._settings_win.winfo_exists()
        ):
            self._settings_win.refresh_diagnostics()

    # ---------- CLOSE ----------
    def _on_close(self) -> None:
        if self.dependency_update_running:
            if not messagebox.askyesno(
                "Dependencies",
                "Обновление зависимостей ещё выполняется. Закрыть приложение?",
            ):
                return
        if self.ffmpeg_install_running:
            if not messagebox.askyesno(
                "FFmpeg",
                "Загрузка FFmpeg ещё выполняется. Закрыть приложение?",
            ):
                return
        if self._auto_check_job is not None:
            try:
                self.root.after_cancel(self._auto_check_job)
            except tk.TclError:
                pass
            self._auto_check_job = None
        self._pulse_running = False
        self.abort_event.set()
        self.animator.cancel_all()
        if (
            self._settings_win is not None
            and self._settings_win.winfo_exists()
        ):
            self._settings_win._close()
        try:
            self.root.destroy()
        except tk.TclError:
            pass


# ============================================================
# 10. ENTRY POINT
# ============================================================
def main() -> None:
    root = tk.Tk()
    app = YouTubeDownloaderApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
