"""The configuration file and the bot token."""

import difflib
import os
import re
import tomllib
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

CONFIG_DIR = Path("/etc/server-status")
MODES = ("live", "post", "alerts")


class ConfigError(Exception):
    """The configuration is missing or wrong. The text tells how to fix it."""


@dataclass(frozen=True)
class Telegram:
    chat_id: int | str = ""
    thread_id: int = 0
    api_url: str = "https://api.telegram.org"


@dataclass(frozen=True)
class Report:
    mode: str = "live"
    name: str = ""
    disks: tuple[str, ...] = ()
    addresses: bool = False


@dataclass(frozen=True)
class Alerts:
    disk: float = 90
    memory: float = 90
    load: float = 2
    temperature: float = 0
    units: bool = True
    restart: bool = True
    confirm: int = 2


@dataclass(frozen=True)
class Config:
    telegram: Telegram = field(default_factory=Telegram)
    report: Report = field(default_factory=Report)
    alerts: Alerts = field(default_factory=Alerts)


def _bool(value: Any) -> bool:
    if not isinstance(value, bool):
        raise ValueError("must be true or false")
    return value


def _number(low: float, high: float) -> Callable[[Any], float]:
    def check(value: Any) -> float:
        if isinstance(value, bool) or not isinstance(value, int | float):
            raise ValueError("must be a number")
        if not low <= value <= high:
            raise ValueError(f"must be between {low:g} and {high:g}")
        return value

    return check


def _integer(low: int) -> Callable[[Any], int]:
    def check(value: Any) -> int:
        if isinstance(value, bool) or not isinstance(value, int) or value < low:
            raise ValueError(f"must be a whole number, {low} or more")
        return value

    return check


def _text(value: Any) -> str:
    if not isinstance(value, str):
        raise ValueError("must be text in quotes")
    return value


def _mode(value: Any) -> str:
    if value not in MODES:
        raise ValueError(f"must be one of {', '.join(MODES)}")
    return str(value)


def _chat_id(value: Any) -> int | str:
    if isinstance(value, int) and not isinstance(value, bool) and value != 0:
        return value
    if isinstance(value, str) and re.fullmatch(r"-?[1-9]\d*", value):
        return int(value)
    if isinstance(value, str) and re.fullmatch(r"@\w{4,}", value):
        return value
    raise ValueError("must be a chat number such as -1001234567890, or a public @name")


def _disks(value: Any) -> tuple[str, ...]:
    if not isinstance(value, list) or not all(
        isinstance(path, str) and path.startswith("/") for path in value
    ):
        raise ValueError('must be a list of mount points such as ["/", "/data"]')
    return tuple(os.path.normpath(path) for path in value)


def _api_url(value: Any) -> str:
    url = urlsplit(_text(value))
    local = url.scheme == "http" and url.hostname in ("localhost", "127.0.0.1", "::1")
    if not url.hostname or not (url.scheme == "https" or local):
        raise ValueError("must start with https:// (http:// only for localhost)")
    return url.geturl().rstrip("/")


_PERCENT = _number(0, 100)
_SECTIONS: dict[str, tuple[type, dict[str, Callable[[Any], Any]]]] = {
    "telegram": (
        Telegram,
        {"chat_id": _chat_id, "thread_id": _integer(0), "api_url": _api_url},
    ),
    "report": (
        Report,
        {"mode": _mode, "name": _text, "disks": _disks, "addresses": _bool},
    ),
    "alerts": (
        Alerts,
        {
            "disk": _PERCENT,
            "memory": _PERCENT,
            "load": _number(0, 1000),
            "temperature": _number(0, 200),
            "units": _bool,
            "restart": _bool,
            "confirm": _integer(1),
        },
    ),
}


def _reject_unknown(given: Mapping[str, Any], known: Mapping[str, Any], where: str) -> None:
    for key in given:
        if key not in known:
            close = difflib.get_close_matches(key, known, 1)
            hint = f", did you mean {close[0]!r}?" if close else ""
            raise ConfigError(f"unknown {where} {key!r}{hint}")


def parse(data: Mapping[str, Any]) -> Config:
    if "token" in data or "token" in data.get("telegram", {}):
        raise ConfigError(
            f"the token does not belong into this file, everybody can read it: "
            f"put it into {CONFIG_DIR / 'token'}"
        )
    _reject_unknown(data, _SECTIONS, "section")
    sections = {}
    for name, (kind, checks) in _SECTIONS.items():
        given = data.get(name, {})
        if not isinstance(given, dict):
            raise ConfigError(f"[{name}] must be a section")
        _reject_unknown(given, checks, f"setting in [{name}]:")
        values = {}
        for key, value in given.items():
            try:
                values[key] = checks[key](value)
            except ValueError as error:
                raise ConfigError(f"[{name}] {key} {error}") from None
        sections[name] = kind(**values)
    return Config(**sections)


def load(path: Path) -> Config:
    try:
        with path.open("rb") as file:
            return parse(tomllib.load(file))
    except FileNotFoundError:
        raise ConfigError(f"{path} does not exist") from None
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as error:
        raise ConfigError(f"cannot read {path}: {error}") from None
    except ConfigError as error:
        raise ConfigError(f"{path}: {error}") from None


def load_token(environ: Mapping[str, str] = os.environ) -> str:
    """The token from systemd, from SERVER_STATUS_TOKEN or from the token file."""
    path = Path(environ.get("CREDENTIALS_DIRECTORY", CONFIG_DIR)) / "token"
    token = environ.get("SERVER_STATUS_TOKEN", "")
    source = "SERVER_STATUS_TOKEN"
    if not token:
        source = str(path)
        try:
            token = path.read_text()
        except (OSError, UnicodeDecodeError) as error:
            reason = getattr(error, "strerror", None) or "not a text file"
            raise ConfigError(f"no bot token: {path}: {reason}") from None
    token = token.strip()
    if not re.fullmatch(r"\d+:[\w-]{30,}", token, re.ASCII):
        raise ConfigError(f"{source} does not hold a bot token as BotFather gives it")
    return token
