"""Turn a snapshot and its alerts into text for Telegram."""

import re
from collections.abc import Iterable
from datetime import UTC, datetime
from html import escape

from server_status.alerts import Changes
from server_status.collect import Snapshot, Usage

# Telegram takes 4096 characters, without the tags
LIMIT = 3500


def _size(size: float) -> str:
    units = ["B", "KiB", "MiB", "GiB", "TiB"]
    while size >= 1024 and len(units) > 1:
        size /= 1024
        units.pop(0)
    return f"{size:.0f} {units[0]}" if size >= 10 else f"{size:.1f} {units[0]}"


def _usage(usage: Usage) -> str:
    return f"{usage.percent:.0f}%, {_size(usage.used)} of {_size(usage.total)}"


def _duration(seconds: float) -> str:
    minutes = int(seconds) // 60
    days, hours, minutes = minutes // 1440, minutes // 60 % 24, minutes % 60
    if days:
        return f"{days} d {hours} h"
    return f"{hours} h {minutes} min" if hours else f"{minutes} min"


def _html(line: str) -> str:
    # Telegram would make a bot command of /boot and a user of getty@tty1
    return re.sub(r"(?<!\S)(/[^\s:]*|[^\s:]+@[^\s:]*)", r"<code>\1</code>", escape(line))


def _fit(lines: Iterable[str], room: int = LIMIT) -> list[str]:
    kept: list[str] = []
    rest = 0
    for line in lines:
        room -= len(line) + 1
        if room < 0:
            rest += 1
        else:
            kept.append(line)
    return [*kept, f"and {rest} more"] if rest else kept


def facts(now: Snapshot) -> tuple[list[str], list[str]]:
    """The general lines, and the longer lists."""
    lines = []
    if now.uptime is not None:
        lines.append(f"Up {_duration(now.uptime)}" + (", needs a restart" * now.restart_needed))
    processor = [f"CPU {now.cpu:.0f}%"] if now.cpu is not None else []
    if now.temperature is not None:
        processor.append(f"{now.temperature:.0f} °C")
    if now.load:
        processor.append(f"load {' '.join(f'{load:.2f}' for load in now.load)} on {now.cpus} CPUs")
    if processor:
        lines.append(", ".join(processor))
    if now.memory:
        lines.append(f"Memory {_usage(now.memory)}")
    if now.swap and now.swap.total:
        lines.append(f"Swap {_usage(now.swap)}")
    lists = [
        f"{disk.mount}: {_usage(disk.space) if disk.space else 'not available'}"
        for disk in now.disks
    ]
    lists += [f"{unit} has failed" for unit in now.failed_units or ()]
    lists += now.addresses
    return lines, lists


def status(now: Snapshot, problem: bool) -> str:
    lines, lists = facts(now)
    clock = datetime.fromtimestamp(now.time, UTC).strftime("%d %b %H:%M UTC")
    text = [f"{'🔴' if problem else '🟢'} <b>{escape(now.name)}</b>", *map(_html, lines)]
    if lists:
        text.append(f"<blockquote>{chr(10).join(map(_html, _fit(lists)))}</blockquote>")
    text.append(f'Updated <tg-time unix="{now.time:.0f}" format="r">{clock}</tg-time>')
    return "\n".join(text)


def plain(now: Snapshot) -> str:
    lines, lists = facts(now)
    return "\n".join([now.name, *lines, *lists])


def alert(name: str, changes: Changes) -> str:
    lines = [f"🔴 {text}" for text in changes.new]
    lines += [f"🟢 Over: {key}" for key in changes.gone]
    return "\n".join([f"<b>{escape(name)}</b>", *map(_html, _fit(lines))])
