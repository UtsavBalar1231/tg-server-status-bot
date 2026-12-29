"""Find out what is wrong, and tell only what changed."""

from collections.abc import Iterator
from dataclasses import dataclass

from server_status.collect import Snapshot
from server_status.config import Alerts


@dataclass(frozen=True)
class Problem:
    key: str
    text: str


@dataclass
class Track:
    """How long something is wrong or right again, and if that was told already."""

    text: str
    wrong: int = 0
    right: int = 0
    told: bool = False


@dataclass(frozen=True)
class Changes:
    new: tuple[str, ...]
    gone: tuple[str, ...]

    def __bool__(self) -> bool:
        return bool(self.new or self.gone)


def find(now: Snapshot, limits: Alerts) -> Iterator[Problem]:
    for disk in now.disks:
        if not disk.space:
            yield Problem(f"disk {disk.mount}", f"Disk {disk.mount} is not available")
            continue
        if limits.disk and disk.space.percent >= limits.disk:
            yield Problem(
                f"disk {disk.mount}", f"Disk {disk.mount} is {disk.space.percent:.0f}% full"
            )
        if limits.disk and disk.inodes is not None and disk.inodes >= limits.disk:
            yield Problem(
                f"inodes {disk.mount}",
                f"Disk {disk.mount} has {disk.inodes:.0f}% of its inodes in use",
            )
    if limits.memory and now.memory and now.memory.percent >= limits.memory:
        yield Problem("memory", f"Memory is {now.memory.percent:.0f}% full")
    if limits.load and now.load and now.load[1] >= limits.load * now.cpus:
        yield Problem("load", f"Load is {now.load[1]:.1f} on {now.cpus} CPUs")
    if limits.temperature and now.temperature and now.temperature >= limits.temperature:
        yield Problem("temperature", f"CPU temperature is {now.temperature:.0f} °C")
    if limits.units:
        for unit in now.failed_units or ():
            yield Problem(f"unit {unit}", f"{unit} has failed")


def unknown(now: Snapshot) -> set[str]:
    """The kinds of problems that could not be looked at, so they are not over either."""
    sources = {
        "memory": now.memory,
        "load": now.load,
        "temperature": now.temperature,
        "unit": now.failed_units,
    }
    return {kind for kind, value in sources.items() if value is None}


def follow(tracks: dict[str, Track], now: Snapshot, limits: Alerts) -> Changes:
    """Update the tracks. A change counts after it was seen `confirm` times in a row."""
    problems, blind, confirm = find(now, limits), unknown(now), limits.confirm
    present = {problem.key: problem.text for problem in problems}
    for key, text in present.items():
        track = tracks.setdefault(key, Track(text))
        track.text, track.wrong, track.right = text, track.wrong + 1, 0
    for key in tracks.keys() - present.keys():
        if key.split()[0] in blind:
            continue
        tracks[key].wrong, tracks[key].right = 0, tracks[key].right + 1
        if not tracks[key].told:
            del tracks[key]
    return Changes(
        new=tuple(t.text for _, t in sorted(tracks.items()) if not t.told and t.wrong >= confirm),
        gone=tuple(key for key, t in sorted(tracks.items()) if t.told and t.right >= confirm),
    )


def told(tracks: dict[str, Track], confirm: int) -> None:
    """Remember that the changes were sent."""
    for key, track in list(tracks.items()):
        if track.wrong >= confirm:
            track.told = True
        elif track.right >= confirm:
            del tracks[key]
