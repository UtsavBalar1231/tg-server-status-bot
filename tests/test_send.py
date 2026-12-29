from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from server_status import cli
from server_status.cli import send
from server_status.collect import Disk, Snapshot, Usage
from server_status.config import Alerts, Config, Report, Telegram
from server_status.telegram import Bot, TelegramError
from tests.conftest import TOKEN, FakeTelegram

Make = Callable[..., Snapshot]


class Runner:
    def __init__(self, telegram: FakeTelegram, path: Path) -> None:
        self.telegram = telegram
        self.path = path
        self.bot = Bot(TOKEN, 5, api_url=telegram.url, sleep=lambda _: None)

    def __call__(self, now: Snapshot, **config: Any) -> list[tuple[str, str]]:
        """One run, and what it sent."""
        self.telegram.calls.clear()
        send(Config(telegram=Telegram(chat_id=5), **config), self.bot, now, self.path)
        return self.telegram.sent()


@pytest.fixture
def run(telegram: FakeTelegram, tmp_path: Path) -> Runner:
    return Runner(telegram, tmp_path / "state" / "state.json")


def full(percent: int) -> tuple[Disk, ...]:
    return (Disk("/", Usage(percent, 100)),)


def test_the_live_message_is_updated_in_place(run: Runner, snapshot: Make) -> None:
    [(method, text)] = run(snapshot())
    assert method == "sendMessage"
    assert text.startswith("🟢 <b>web-1</b>\nUp 1 d 1 h\nCPU 12%, 41 °C, load 0.50 0.25 0.12")
    assert [method for method, _ in run(snapshot(cpu=50))] == ["editMessageText"]
    assert run.telegram.calls[0][1]["message_id"] == 101


def test_a_deleted_live_message_is_posted_again(run: Runner, snapshot: Make) -> None:
    run(snapshot())
    gone = {"ok": False, "description": "Bad Request: message to edit not found"}
    run.telegram.answers = [(400, gone)]
    assert [method for method, _ in run(snapshot())] == ["editMessageText", "sendMessage"]
    run(snapshot())
    assert run.telegram.calls[0][1]["message_id"] == 102


def test_a_new_message_each_time(run: Runner, snapshot: Make) -> None:
    for _ in range(2):
        assert [method for method, _ in run(snapshot(), report=Report(mode="post"))] == [
            "sendMessage"
        ]


def test_an_alert_is_told_once_and_again_when_it_is_over(run: Runner, snapshot: Make) -> None:
    only = Report(mode="alerts")
    assert run(snapshot(disks=full(95)), report=only) == []
    [(_, text)] = run(snapshot(disks=full(95)), report=only)
    assert text == "<b>web-1</b>\n🔴 Disk <code>/</code> is 95% full"
    assert run.telegram.calls[0][1]["disable_notification"] is False
    assert run(snapshot(disks=full(96)), report=only) == []
    assert run(snapshot(disks=full(50)), report=only) == []
    assert run(snapshot(disks=full(50)), report=only) == [
        ("sendMessage", "<b>web-1</b>\n🟢 Over: disk <code>/</code>")
    ]
    assert run(snapshot(disks=full(50)), report=only) == []


def test_a_short_peak_is_no_alert(run: Runner, snapshot: Make) -> None:
    for percent in (95, 50, 95, 50):
        assert run(snapshot(disks=full(percent)), report=Report(mode="alerts")) == []


def test_an_alert_that_could_not_be_sent_is_sent_later(run: Runner, snapshot: Make) -> None:
    only, once = Report(mode="alerts"), Alerts(confirm=1)
    run.telegram.answers = [(400, {"ok": False, "description": "Bad Request: chat not found"})]
    with pytest.raises(TelegramError):
        run(snapshot(disks=full(95)), report=only, alerts=once)
    assert len(run(snapshot(disks=full(95)), report=only, alerts=once)) == 1
    assert run(snapshot(disks=full(95)), report=only, alerts=once) == []


def test_a_source_that_is_gone_is_no_good_news(run: Runner, snapshot: Make) -> None:
    only, once = Report(mode="alerts"), Alerts(confirm=1)
    bad = snapshot(failed_units=("nginx.service",), memory=Usage(95, 100))
    assert len(run(bad, report=only, alerts=once)) == 1
    assert run(snapshot(failed_units=None, memory=None), report=only, alerts=once) == []
    [(_, text)] = run(snapshot(), report=only, alerts=once)
    assert text.splitlines()[1:] == ["🟢 Over: memory", "🟢 Over: unit nginx.service"]


def test_every_kind_of_alert(run: Runner, snapshot: Make) -> None:
    bad = snapshot(
        disks=(Disk("/", Usage(95, 100), 99), Disk("/data", None)),
        memory=Usage(95, 100),
        load=(1, 8, 1),
        temperature=92.0,
        failed_units=("nginx.service",),
    )
    limits = Alerts(confirm=1, temperature=90)
    (_, alert), (_, status) = run(bad, alerts=limits)
    assert alert.splitlines()[1:] == [
        "🔴 Disk <code>/</code> is 95% full",
        "🔴 Disk <code>/data</code> is not available",
        "🔴 Disk <code>/</code> has 99% of its inodes in use",
        "🔴 Load is 8.0 on 4 CPUs",
        "🔴 Memory is 95% full",
        "🔴 CPU temperature is 92 °C",
        "🔴 nginx.service has failed",
    ]
    assert status.startswith("🔴")
    off = Alerts(disk=0, memory=0, load=0, temperature=0, units=False, confirm=1)
    run.path.unlink()
    calm = snapshot(disks=full(100), memory=bad.memory, load=bad.load, failed_units=("x",))
    assert len(run(calm, alerts=off)) == 1


def test_a_restart_is_told_once(run: Runner, snapshot: Make) -> None:
    only = Report(mode="alerts")
    assert run(snapshot(), report=only) == []
    assert "The machine was restarted" in run(snapshot(boot_id="second"), report=only)[0][1]
    assert run(snapshot(boot_id="second"), report=only) == []
    assert run(snapshot(boot_id=None), report=only) == []


def test_another_chat_gets_its_own_message(run: Runner, snapshot: Make) -> None:
    run(snapshot())
    run.telegram.calls.clear()
    send(Config(telegram=Telegram(chat_id=6)), run.bot, snapshot(), run.path)
    assert [method for method, _ in run.telegram.sent()] == ["sendMessage"]


def test_a_broken_state_file_is_replaced(run: Runner, snapshot: Make) -> None:
    run(snapshot())
    run.path.write_text('{"message_id": 5, "surprise": 1}')
    assert [method for method, _ in run(snapshot())] == ["sendMessage"]
    assert [method for method, _ in run(snapshot())] == ["editMessageText"]


def test_names_are_escaped_and_long_lists_are_cut(run: Runner, snapshot: Make) -> None:
    units = tuple(f"unit-{number:04}-<{'x' * 40}>.service" for number in range(200))
    messages = run(snapshot(name="<a&b>", failed_units=units), alerts=Alerts(confirm=1))
    for _, text in messages:
        assert "<b>&lt;a&amp;b&gt;</b>" in text
        assert " more" in text
        assert len(text.replace("&lt;", "<").replace("&gt;", ">")) < 4096


def test_paths_and_units_do_not_become_commands_and_users(run: Runner, snapshot: Make) -> None:
    disks = (Disk("/boot", Usage(50, 100)),)
    [(_, text)] = run(snapshot(disks=disks, failed_units=("getty@tty1.service",)))
    assert "<code>/boot</code>: 50%" in text
    assert "<code>getty@tty1.service</code> has failed" in text


def configure(tmp_path: Path, telegram: FakeTelegram, extra: str = "") -> str:
    path = tmp_path / "config.toml"
    path.write_text(f'[telegram]\nchat_id = 5\napi_url = "{telegram.url}"\n{extra}')
    return str(path)


def test_check_posts_nothing(
    telegram: FakeTelegram,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv("SERVER_STATUS_TOKEN", TOKEN)
    path = configure(tmp_path, telegram, "[report]\naddresses = true")
    assert cli.main(["--config", path, "check"]) == cli.OK
    assert [method for method, _ in telegram.calls] == ["getMe", "getChat"]
    output = capsys.readouterr().out
    assert "@status_bot" in output
    assert "public, everybody can read the addresses" in output


def test_exit_codes(
    telegram: FakeTelegram, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    arguments = ["--config", configure(tmp_path, telegram), "check"]
    monkeypatch.setenv("SERVER_STATUS_TOKEN", "9:" + "b" * 35)
    assert cli.main(arguments) == cli.PERMANENT
    telegram.answers = [(500, {})]
    hasty = Bot(TOKEN, 5, api_url=telegram.url, patience=0)
    monkeypatch.setattr(cli, "make_bot", lambda _: hasty)
    assert cli.main(arguments) == cli.TEMPORARY
    assert cli.main(["--config", str(tmp_path / "none"), "check"]) == cli.PERMANENT
