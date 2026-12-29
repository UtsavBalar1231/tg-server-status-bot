"""Read the state of this machine. A value that cannot be read is None or left out."""

import json
import logging
import os
import re
import socket
import subprocess
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import TypeVar

from server_status.config import Report

log = logging.getLogger(__name__)

T = TypeVar("T")

# Images that are always full
_READ_ONLY_IMAGES = {"squashfs", "erofs", "iso9660", "udf"}
_CPU_SENSORS = {"coretemp", "k10temp", "zenpower", "cpu_thermal", "soc_thermal"}


@dataclass(frozen=True)
class Usage:
    used: int
    total: int

    @property
    def percent(self) -> float:
        return 100 * self.used / self.total if self.total else 0


@dataclass(frozen=True)
class Disk:
    mount: str
    space: Usage | None
    """None if it is not mounted or cannot be read"""
    inodes: float | None = None


@dataclass(frozen=True)
class Snapshot:
    name: str
    time: float
    boot_id: str | None
    uptime: float | None
    load: tuple[float, float, float] | None
    cpus: int
    cpu: float | None
    memory: Usage | None
    swap: Usage | None
    temperature: float | None
    disks: tuple[Disk, ...]
    failed_units: tuple[str, ...] | None
    restart_needed: bool
    addresses: tuple[str, ...]


class Machine:
    def __init__(self, root: Path = Path("/"), cpu_seconds: float = 1) -> None:
        self.root = root
        self.cpu_seconds = cpu_seconds

    def snapshot(self, report: Report) -> Snapshot:
        memory, swap = self._try(self.memory) or (None, None)
        return Snapshot(
            name=report.name or socket.gethostname(),
            time=time.time(),
            boot_id=self._try(self.boot_id),
            uptime=self._try(self.uptime),
            load=self._try(self.load),
            cpus=os.cpu_count() or 1,
            cpu=self._try(self.cpu),
            memory=memory,
            swap=swap,
            temperature=self._try(self.temperature),
            disks=self._try(lambda: self.disks(report.disks)) or (),
            failed_units=self._try(self.failed_units),
            restart_needed=(self.root / "run/reboot-required").exists(),
            addresses=(self._try(self.addresses) or ()) if report.addresses else (),
        )

    @staticmethod
    def _try(read: Callable[[], T]) -> T | None:
        try:
            return read()
        except FileNotFoundError:
            return None
        except (OSError, ValueError, LookupError, subprocess.SubprocessError) as error:
            log.warning("cannot read a value: %s", error)
            return None

    def _read(self, path: str) -> str:
        return (self.root / path).read_text(errors="replace")

    def boot_id(self) -> str:
        return self._read("proc/sys/kernel/random/boot_id").strip()

    def uptime(self) -> float:
        return float(self._read("proc/uptime").split()[0])

    def load(self) -> tuple[float, float, float]:
        one, five, fifteen = map(float, self._read("proc/loadavg").split()[:3])
        return one, five, fifteen

    def cpu(self) -> float:
        def ticks() -> tuple[int, int]:
            # user nice system idle iowait irq softirq steal, then guest time again
            values = [
                int(value) for value in self._read("proc/stat").split("\n", 1)[0].split()[1:9]
            ]
            return sum(values), values[3] + values[4]

        total, idle = ticks()
        time.sleep(self.cpu_seconds)
        total_after, idle_after = ticks()
        elapsed = total_after - total
        if elapsed <= 0:
            raise ValueError("the CPU counters did not move")
        return min(max(100 * (1 - (idle_after - idle) / elapsed), 0), 100)

    def memory(self) -> tuple[Usage, Usage]:
        lines = (line.split() for line in self._read("proc/meminfo").splitlines())
        kib = {line[0].rstrip(":"): int(line[1]) * 1024 for line in lines if len(line) > 1}
        memory = Usage(kib["MemTotal"] - kib["MemAvailable"], kib["MemTotal"])
        return memory, Usage(kib["SwapTotal"] - kib["SwapFree"], kib["SwapTotal"])

    def temperature(self) -> float | None:
        values = []
        for sensor in (self.root / "sys/class/hwmon").glob("hwmon*"):
            if (sensor / "name").read_text().strip() in _CPU_SENSORS:
                values += [int(file.read_text()) for file in sensor.glob("temp*_input")]
        if not values:
            for zone in (self.root / "sys/class/thermal").glob("thermal_zone*"):
                if re.search("cpu|pkg|soc", (zone / "type").read_text()):
                    values.append(int((zone / "temp").read_text()))
        return max(values) / 1000 if values else None

    def disks(self, wanted: Sequence[str] = ()) -> tuple[Disk, ...]:
        mounts = set()
        disks: dict[str, str] = {}
        for line in self._read("proc/self/mounts").splitlines():
            device, mount, kind = line.split()[:3]
            mount = re.sub(r"\\([0-7]{3})", lambda code: chr(int(code[1], 8)), mount)
            mounts.add(mount)
            if kind == "zfs" or (device.startswith("/dev/") and kind not in _READ_ONLY_IMAGES):
                # The same disk can be mounted in several places
                disks[device] = min(disks.get(device, mount), mount, key=lambda m: (len(m), m))
        if wanted:
            return tuple(
                self._disk(mount) if mount in mounts else Disk(mount, None) for mount in wanted
            )
        found = (self._disk(mount) for mount in sorted(disks.values()))
        return tuple(disk for disk in found if disk.space)

    @staticmethod
    def _disk(mount: str) -> Disk:
        try:
            info = os.statvfs(mount)
        except OSError as error:
            log.debug("cannot read %s: %s", mount, error.strerror)
            return Disk(mount, None)
        used = (info.f_blocks - info.f_bfree) * info.f_frsize
        # As df does it: the blocks that are reserved for root count as used up
        space = Usage(used, used + info.f_bavail * info.f_frsize)
        inodes = 100 * (1 - info.f_ffree / info.f_files) if info.f_files else None
        return Disk(mount, space if space.total else None, inodes)

    @staticmethod
    def _run(*command: str) -> str:
        return subprocess.run(
            command, capture_output=True, text=True, check=True, timeout=10
        ).stdout

    def failed_units(self) -> tuple[str, ...]:
        units = self._run(
            "systemctl", "list-units", "--failed", "--plain", "--no-legend", "--full", "--no-pager"
        )
        return tuple(sorted(line.split()[0] for line in units.splitlines() if line.strip()))

    def addresses(self) -> tuple[str, ...]:
        links = json.loads(self._run("ip", "-json", "address", "show", "up", "scope", "global"))
        return tuple(
            f"{link['ifname']}: {address['local']}"
            for link in links
            for address in link.get("addr_info", ())
            if not address.get("temporary")
        )
