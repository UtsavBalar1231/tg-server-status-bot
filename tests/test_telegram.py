import logging

import pytest

from server_status.telegram import Bot, MessageGoneError, TelegramError
from tests.conftest import TOKEN, FakeTelegram


@pytest.fixture
def waits() -> list[float]:
    return []


@pytest.fixture
def bot(telegram: FakeTelegram, waits: list[float]) -> Bot:
    return Bot(TOKEN, -5, api_url=telegram.url, sleep=waits.append)


def test_send(telegram: FakeTelegram, bot: Bot) -> None:
    assert bot.send("<b>x</b>", silent=True) == 101
    method, body = telegram.calls[0]
    assert method == "sendMessage"
    assert body["chat_id"] == -5
    assert body["disable_notification"] is True
    assert "message_thread_id" not in body


def test_topic(telegram: FakeTelegram) -> None:
    Bot(TOKEN, -5, thread_id=7, api_url=telegram.url).send("x", silent=False)
    assert telegram.calls[0][1]["message_thread_id"] == 7


def test_waits_as_long_as_telegram_asks(
    telegram: FakeTelegram, bot: Bot, waits: list[float]
) -> None:
    answer = {"ok": False, "description": "Too Many Requests", "parameters": {"retry_after": 23}}
    telegram.answers = [(429, answer)]
    bot.send("x", silent=True)
    assert waits == [23]


def test_gives_up_when_the_wait_is_too_long(
    telegram: FakeTelegram, bot: Bot, waits: list[float]
) -> None:
    answer = {"ok": False, "description": "Too Many Requests", "parameters": {"retry_after": 900}}
    telegram.answers = [(429, answer)]
    with pytest.raises(TelegramError) as error:
        bot.send("x", silent=True)
    assert not error.value.permanent
    assert waits == []


def test_server_errors_are_tried_again_with_longer_pauses(
    telegram: FakeTelegram, bot: Bot, waits: list[float]
) -> None:
    telegram.answers = [(502, b"<html>Bad Gateway</html>")] * 3
    bot.send("x", silent=True)
    assert waits == [2, 4, 8]


def test_no_network_ends_in_a_temporary_error_without_the_token(
    waits: list[float], caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    with pytest.raises(TelegramError) as error:
        Bot(TOKEN, 5, api_url="http://127.0.0.1:1", sleep=waits.append).send("x", silent=True)
    assert not error.value.permanent
    assert waits == [2, 4, 8, 16]
    assert TOKEN not in str(error.value) + caplog.text
    assert error.value.__suppress_context__ or error.value.__context__ is None


def test_a_wrong_token_is_permanent(telegram: FakeTelegram, waits: list[float]) -> None:
    wrong = "9:" + "b" * 35
    with pytest.raises(TelegramError, match="token is wrong") as error:
        Bot(wrong, 5, api_url=telegram.url, sleep=waits.append).send("x", silent=True)
    assert error.value.permanent
    assert waits == []
    assert wrong not in str(error.value)


def test_new_number_of_a_group(telegram: FakeTelegram, bot: Bot) -> None:
    description = "Bad Request: group chat was upgraded to a supergroup chat"
    answer = {"ok": False, "description": description, "parameters": {"migrate_to_chat_id": -1007}}
    telegram.answers = [(400, answer)]
    with pytest.raises(TelegramError, match="-1007"):
        bot.send("x", silent=True)


def test_edit(telegram: FakeTelegram, bot: Bot) -> None:
    same = {"ok": False, "description": "Bad Request: message is not modified: same content"}
    gone = {"ok": False, "description": "Bad Request: message to edit not found"}
    telegram.answers = [(400, same), (400, gone)]
    bot.edit(7, "x")
    with pytest.raises(MessageGoneError):
        bot.edit(7, "x")
