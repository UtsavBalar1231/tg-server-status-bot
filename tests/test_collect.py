import os
import subprocess
from pathlib import Path
from typing import Any

import pytest

from server_status.collect import Machine
from server_status.config import Report


@pytest.fixture
def root(tmp_path: Path) -> Path:
    files = {
        "proc/uptime": "3661.5 100.0\n",
        "proc/loadavg": "0.10 0.20 0.30 1/234 5678\n",
        "proc/meminfo": "MemTotal: 1000 kB\nMemFree: 100 kB\nMemAvailable: 400 kB\n"
        "SwapTotal: 0 kB\nSwapFree: 0 kB\nHugePages_Total: 0\n",
        "proc/sys/kernel/random/boot_id": "abc\n",
        "proc/self/mounts": "/dev/sda1 / ext4 rw 0 0\n"
        "/dev/sda1 /var/snap/bind ext4 rw 0 0\n"
        "proc /proc proc rw 0 0\n"
        "tmpfs /run tmpfs rw 0 0\n"
        "/dev/loop0 /snap/core squashfs ro 0 0\n"
        "nas:/export /mnt/nas nfs4 rw 0 0\n"
        "tank/data /tank zfs rw 0 0\n"
        "/dev/sdb1 /mnt/my\\040disk ext4 rw 0 0\n",
        "sys/class/hwmon/hwmon0/name": "nvme\n",
        "sys/class/hwmon/hwmon0/temp1_input": "70000\n",
        "sys/class/hwmon/hwmon1/name": "coretemp\n",
        "sys/class/hwmon/hwmon1/temp1_input": "45000\n",
        "sys/class/hwmon/hwmon1/temp2_input": "51000\n",
    }
    for name, text in files.items():
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    return tmp_path


@pytest.fixture
def statvfs(monkeypatch: pytest.MonkeyPatch) -> None:
    def fake(path: str) -> Any:
        if path == "/tank":
            raise PermissionError(13, "Permission denied")
        # 100 blocks of 1 KiB, 20 free, 10 of them for root only
        return os.statvfs_result((1024, 1024, 100, 20, 10, 50, 5, 5, 0, 255))

    monkeypatch.setattr(os, "statvfs", fake)


def test_values(root: Path) -> None:
    machine = Machine(root)
    memory, swap = machine.memory()
    assert (memory.used, memory.total, memory.percent) == (600 * 1024, 1000 * 1024, 60)
    assert swap.percent == 0
    assert machine.uptime() == 3661.5
    assert machine.load() == (0.1, 0.2, 0.3)
    assert machine.temperature() == 51


def test_cpu_is_measured_between_two_readings(root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    stat = root / "proc/stat"
    stat.write_text("cpu  100 0 100 700 100 0 0 0 50 0\ncpu0 1 2 3 4\n")
    later = "cpu  125 0 100 760 115 0 0 0 75 0\ncpu0 1 2 3 4\n"
    monkeypatch.setattr("time.sleep", lambda _: stat.write_text(later))
    assert Machine(root).cpu() == 25


@pytest.mark.usefixtures("statvfs")
def test_disks_are_found_once_and_without_images_and_network(root: Path) -> None:
    disks = Machine(root).disks()
    assert [disk.mount for disk in disks] == ["/", "/mnt/my disk"]
    space = disks[0].space
    assert space
    assert (space.used, space.total) == (80 * 1024, 90 * 1024)
    assert disks[0].inodes == 90


@pytest.mark.usefixtures("statvfs")
def test_a_wanted_disk_that_is_missing_is_reported(root: Path) -> None:
    disks = Machine(root).disks(["/", "/backup", "/tank"])
    assert [(disk.mount, disk.space is not None) for disk in disks] == [
        ("/", True),
        ("/backup", False),
        ("/tank", False),
    ]


def test_an_empty_machine_still_gives_a_snapshot(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PATH", str(tmp_path))
    now = Machine(tmp_path, cpu_seconds=0).snapshot(Report(name="empty", addresses=True))
    assert now.name == "empty"
    assert (now.cpu, now.memory, now.load, now.temperature, now.failed_units) == (None,) * 5
    assert now.disks == ()
    assert now.addresses == ()


def test_nonsense_in_one_file_does_not_stop_the_rest(
    root: Path, caplog: pytest.LogCaptureFixture
) -> None:
    (root / "proc/meminfo").write_text("nothing useful\n")
    now = Machine(root, cpu_seconds=0).snapshot(Report())
    assert now.memory is None
    assert now.uptime == 3661.5
    assert "cannot read a value" in caplog.text


def test_failed_units(root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    text = "nginx.service loaded failed failed Web server\nbackup.timer loaded failed failed x\n"
    monkeypatch.setattr(
        subprocess, "run", lambda *_, **__: subprocess.CompletedProcess([], 0, text, "")
    )
    assert Machine(root).failed_units() == ("backup.timer", "nginx.service")


def test_addresses(root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    text = """[{"ifname": "eth0", "addr_info": [{"local": "192.0.2.5"},
        {"local": "2001:db8::1", "temporary": true}]}, {}, {"ifname": "wg0", "addr_info": []}]"""
    monkeypatch.setattr(
        subprocess,
        "run",
        lambda *_, **__: subprocess.CompletedProcess([], 0, text, ""),
    )
    assert Machine(root).addresses() == ("eth0: 192.0.2.5",)
