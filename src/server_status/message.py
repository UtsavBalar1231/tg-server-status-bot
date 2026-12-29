"""Turn a snapshot and its alerts into text."""

from collections.abc import Iterator
from datetime import datetime
from html import escape

from server_status.alerts import Changes
from server_status.collect import Snapshot, Usage

# Telegram takes 4096 characters, without the tags
LIMIT = 4000


def _usage(usage: Usage) -> tuple[str, str]:
    total, unit = float(usage.total), "B"
    while total >= 1024 and unit != "T":
        total, unit = total / 1024, "BKMGT"["BKMGT".index(unit) + 1]
    used = usage.used * total / usage.total if usage.total else 0
    digits = 1 if total < 100 else 0
    return f"{used:.{digits}f}/{total:.{digits}f}{unit}", f"{usage.percent:.0f}%"


def _duration(seconds: float) -> str:
    minutes = int(seconds) // 60
    days, hours, minutes = minutes // 1440, minutes // 60 % 24, minutes % 60
    if days:
        return f"{days}d {hours}h"
    return f"{hours}h {minutes}m" if hours else f"{minutes}m"


def _rows(now: Snapshot) -> Iterator[tuple[str, ...]]:
    if now.uptime is not None:
        yield "up", _duration(now.uptime) + (", restart needed" * now.restart_needed)
    if now.load:
        yield "load", " ".join(f"{load:.2f}" for load in now.load)
    if now.cpu is not None:
        yield "cpu", f"{now.cpu:.0f}%"
    if now.temperature is not None:
        yield "temp", f"{now.temperature:.0f} °C"
    if now.memory:
        yield "mem", *_usage(now.memory)
    if now.swap and now.swap.total:
        yield "swap", *_usage(now.swap)
    for disk in now.disks:
        yield disk.mount, *(_usage(disk.space) if disk.space else ("not mounted",))


def _cut(text: str) -> str:
    return text if len(text) <= LIMIT else text[:LIMIT].rsplit("\n", 1)[0] + "\n..."


def status(now: Snapshot) -> str:
    rows = list(_rows(now))
    label = max((len(row[0]) for row in rows), default=0)
    value = max((len(row[1]) for row in rows if len(row) > 2), default=0)
    clock = datetime.fromtimestamp(now.time).astimezone().strftime("%d %b %H:%M %Z")
    lines = [now.name, clock, ""]
    lines += [
        "  ".join(
            [row[0].ljust(label), row[1].ljust(value), *(p.rjust(4) for p in row[2:])]
        ).rstrip()
        for row in rows
    ]
    if now.failed_units:
        lines += ["", "failed", *now.failed_units]
    if now.addresses:
        lines += ["", *now.addresses]
    return _cut("\n".join(lines))


def alert(name: str, changes: Changes) -> str:
    return _cut("\n".join([name, *changes.new, *(f"ok again: {what}" for what in changes.gone)]))


def html(text: str) -> str:
    """Fixed width keeps the columns, and no path or unit becomes a link."""
    return f"<pre>{escape(text, quote=False)}</pre>"
