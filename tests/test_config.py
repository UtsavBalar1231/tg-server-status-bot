import re
import tomllib
from pathlib import Path

import pytest

from server_status import config
from server_status.config import Alerts, ConfigError

TOKEN = "123456:" + "a" * 35


def write(tmp_path: Path, text: str) -> Path:
    path = tmp_path / "config.toml"
    path.write_text(text)
    return path


def test_only_the_chat_is_required(tmp_path: Path) -> None:
    loaded = config.load(write(tmp_path, "[telegram]\nchat_id = -1001234567890"))
    assert loaded.telegram.chat_id == -1001234567890
    assert loaded.report.mode == "live"
    assert loaded.alerts == Alerts()


def test_the_example_shows_every_setting_with_its_default() -> None:
    text = (Path(__file__).parent.parent / "config.example.toml").read_text()
    text = re.sub(r"^# (\w+ = )", r"\1", text, flags=re.M)
    text = text.replace("chat_id = 0", "chat_id = 1")
    parsed = config.parse(tomllib.loads(text))
    assert parsed.alerts == Alerts()
    for section, (_, settings) in config._SECTIONS.items():
        for name in settings:
            assert re.search(rf"^{name} = ", text, re.M), (
                f"[{section}] {name} is not in the example"
            )


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("[telegram]\nchat_id = 0", "chat_id must be a chat number"),
        ("[telegram]\nchat_id = 'me'", "chat_id must be a chat number"),
        ("[telegram]\nchat = 5", "did you mean 'chat_id'?"),
        ("[alert]\ndisk = 5", "did you mean 'alerts'?"),
        ("[alerts]\ndisk = 101", "disk must be between 0 and 100"),
        ("[alerts]\ndisk = '90%'", "disk must be a number"),
        ("[alerts]\nunits = 1", "units must be true or false"),
        ("[alerts]\nconfirm = 0", "confirm must be a whole number, 1 or more"),
        ("[report]\nmode = 'often'", "mode must be one of live, post, alerts"),
        ("[report]\ndisks = '/'", "disks must be a list of mount points"),
        ("[telegram]\napi_url = 'http://example.org'", "api_url must start with https://"),
        ("report = 5", "[report] must be a section"),
        ("[telegram]\ntoken = 'secret'", "the token does not belong into this file"),
        ("[telegram", "cannot read"),
    ],
)
def test_mistakes_are_explained(tmp_path: Path, text: str, message: str) -> None:
    with pytest.raises(ConfigError, match=re.escape(message)) as error:
        config.load(write(tmp_path, text))
    assert "config.toml" in str(error.value)
    assert "secret" not in str(error.value)


def test_missing_file(tmp_path: Path) -> None:
    with pytest.raises(ConfigError, match="does not exist"):
        config.load(tmp_path / "none.toml")


def test_token_from_systemd(tmp_path: Path) -> None:
    (tmp_path / "token").write_text(TOKEN + "\n")
    assert config.load_token({"CREDENTIALS_DIRECTORY": str(tmp_path)}) == TOKEN


def test_token_from_the_environment() -> None:
    assert config.load_token({"SERVER_STATUS_TOKEN": TOKEN}) == TOKEN


def test_a_wrong_token_is_not_repeated() -> None:
    with pytest.raises(ConfigError) as error:
        config.load_token({"SERVER_STATUS_TOKEN": "12345:tooshort"})
    assert "tooshort" not in str(error.value)


def test_no_token(tmp_path: Path) -> None:
    with pytest.raises(ConfigError, match="No such file"):
        config.load_token({"CREDENTIALS_DIRECTORY": str(tmp_path)})
