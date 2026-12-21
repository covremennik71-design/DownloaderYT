"""URL validation and normalization for YouTube and X (Twitter)."""
from __future__ import annotations

import re
from typing import Optional
from urllib.parse import SplitResult, parse_qs, urlsplit, urlunsplit

_YOUTUBE_HOSTS = {
    "youtube.com",
    "www.youtube.com",
    "m.youtube.com",
    "music.youtube.com",
    "youtu.be",
    "www.youtu.be",
}
_X_HOSTS = {
    "x.com",
    "www.x.com",
    "m.x.com",
    "mobile.x.com",
    "twitter.com",
    "www.twitter.com",
    "m.twitter.com",
    "mobile.twitter.com",
}
_YOUTUBE_ID = re.compile(r"^[A-Za-z0-9_-]{11}$")
_X_STATUS_PATH = re.compile(
    r"^/(?P<user>i/web|[A-Za-z0-9_]{1,15})/status/(?P<id>\d{1,20})"
    r"(?:/(?P<media>video|photo)/(?P<index>\d+))?/?$"
)
_X_LEGACY_PATH = re.compile(r"^/statuses/(?P<id>\d{1,20})/?$")


def _parse_http_url(
    value: str, service: str
) -> tuple[SplitResult, str, Optional[int]]:
    if not isinstance(value, str) or not value.strip():
        raise ValueError("Введите ссылку на видео.")
    value = value.strip()
    if value.startswith("//"):
        raise ValueError(f"Некорректная ссылка {service}.")
    try:
        parsed = urlsplit(value if "://" in value else "https://" + value)
        port = parsed.port
    except ValueError as exc:
        raise ValueError("Некорректный адрес URL.") from exc
    if parsed.scheme.lower() not in {"http", "https"}:
        raise ValueError("Разрешены только HTTP и HTTPS.")
    host = (parsed.hostname or "").lower().rstrip(".")
    return parsed, host, port


def _netloc_with_port(host: str, scheme: str, port: Optional[int]) -> str:
    if port is None or (
        (scheme == "http" and port == 80)
        or (scheme == "https" and port == 443)
    ):
        return host
    return f"{host}:{port}"


def normalize_youtube_url(value: str) -> str:
    """Validate a YouTube URL and return its canonical form."""
    parsed, host, port = _parse_http_url(value, "YouTube")
    if host not in _YOUTUBE_HOSTS or parsed.username or parsed.password:
        raise ValueError("Разрешены только корректные ссылки YouTube.")
    if port is not None and port not in {80, 443}:
        raise ValueError("Нестандартный порт не поддерживается.")
    if host.endswith("youtu.be"):
        video_id = parsed.path.strip("/").split("/")[0]
        canonical_path = f"/{video_id}"
        canonical_query = ""
    elif parsed.path == "/watch":
        video_id = parse_qs(parsed.query).get("v", [""])[0]
        canonical_path = "/watch"
        canonical_query = f"v={video_id}"
    else:
        parts = [p for p in parsed.path.split("/") if p]
        video_id = (
            parts[1]
            if len(parts) == 2
            and parts[0] in {"embed", "shorts", "live", "v"}
            else ""
        )
        canonical_path = "/" + "/".join(parts)
        canonical_query = ""
    if not _YOUTUBE_ID.fullmatch(video_id):
        raise ValueError("Не удалось определить идентификатор видео YouTube.")
    scheme = parsed.scheme.lower()
    return urlunsplit(
        (
            scheme,
            _netloc_with_port(host, scheme, port),
            canonical_path,
            canonical_query,
            "",
        )
    )


def normalize_x_url(value: str) -> str:
    """Validate an X (Twitter) post URL and return its canonical form."""
    parsed, host, port = _parse_http_url(value, "X")
    if host not in _X_HOSTS or parsed.username or parsed.password:
        raise ValueError(
            "Разрешены только корректные ссылки X (x.com или twitter.com)."
        )
    if port is not None and port not in {80, 443}:
        raise ValueError("Нестандартный порт не поддерживается.")

    status_match = _X_STATUS_PATH.fullmatch(parsed.path)
    legacy_match = None if status_match else _X_LEGACY_PATH.fullmatch(parsed.path)
    if status_match:
        canonical_path = (
            f"/{status_match.group('user')}/status/{status_match.group('id')}"
        )
        media = status_match.group("media")
        if media:
            canonical_path += f"/{media}/{status_match.group('index')}"
    elif legacy_match:
        canonical_path = f"/statuses/{legacy_match.group('id')}"
    else:
        raise ValueError(
            "Разрешены только ссылки на публикации X "
            "(например, https://x.com/user/status/1234567890)."
        )

    scheme = parsed.scheme.lower()
    return urlunsplit(
        (scheme, _netloc_with_port("x.com", scheme, port), canonical_path, "", "")
    )


def normalize_media_url(value: str) -> str:
    """Validate and normalize a YouTube or X (Twitter) URL."""
    parsed, host, _port = _parse_http_url(value, "YouTube или X")
    if parsed.username or parsed.password:
        raise ValueError("Разрешены только корректные ссылки YouTube или X.")
    if host in _YOUTUBE_HOSTS:
        return normalize_youtube_url(value)
    if host in _X_HOSTS:
        return normalize_x_url(value)
    raise ValueError("Разрешены только корректные ссылки YouTube или X.")
