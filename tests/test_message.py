from collections.abc import Callable

from server_status import message
from server_status.collect import Disk, Snapshot, Usage

GIB = 1024**3


def test_the_columns_line_up(snapshot: Callable[..., Snapshot]) -> None:
    now = snapshot(
        memory=Usage(5 * GIB, 16 * GIB),
        swap=Usage(0, 8 * GIB),
        disks=(Disk("/", Usage(270 * GIB, 439 * GIB)), Disk("/data", None)),
        failed_units=("nginx.service",),
        addresses=("eth0 192.0.2.7/24",),
    )
    text = message.status(now)
    assert text.splitlines()[0] == "web-1"
    assert (
        text.split("\n", 3)[3]
        == """\
up     1d 1h
load   0.50 0.25 0.12
cpu    12%
temp   41 °C
mem    5.0/16.0G   31%
swap   0.0/8.0G     0%
/      270/439G    62%
/data  not mounted

failed
nginx.service

eth0 192.0.2.7/24"""
    )


def test_what_is_not_known_is_left_out(snapshot: Callable[..., Snapshot]) -> None:
    now = snapshot(
        uptime=None,
        load=None,
        cpu=None,
        temperature=None,
        memory=None,
        swap=None,
        disks=(),
        failed_units=None,
    )
    assert len(message.status(now).splitlines()) == 2


def test_messages_are_plain_text(snapshot: Callable[..., Snapshot]) -> None:
    now = snapshot(failed_units=("a.service",))
    assert not [c for c in message.status(now) if ord(c) > 0xFF]
