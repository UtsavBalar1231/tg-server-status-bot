"""The server-status command."""

import argparse
import json
import logging
import sys
from collections.abc import Sequence
from dataclasses import asdict
from pathlib import Path

from server_status import __version__, alerts, message, state
from server_status.collect import Machine, Snapshot
from server_status.config import CONFIG_DIR, Config, ConfigError, Report, load, load_token
from server_status.telegram import Bot, MessageGoneError, TelegramError

OK, TEMPORARY, PERMANENT = 0, 1, 2


def make_bot(config: Config) -> Bot:
    if not config.telegram.chat_id:
        raise ConfigError("[telegram] chat_id is missing")
    telegram = config.telegram
    return Bot(
        load_token(),
        telegram.chat_id,
        thread_id=telegram.thread_id,
        api_url=telegram.api_url,
    )


def send(config: Config, bot: Bot, now: Snapshot, path: Path) -> None:
    """Send what is due. The state is saved after each step, so that nothing is told twice."""
    memory = state.load(path)
    if memory.chat_id != config.telegram.chat_id:
        memory = state.State(chat_id=config.telegram.chat_id)

    restarted = memory.boot_id is not None and now.boot_id not in (None, memory.boot_id)
    changes = alerts.follow(memory.tracks, now, config.alerts)
    if restarted and config.alerts.restart:
        changes = alerts.Changes((*changes.new, "The machine was restarted"), changes.gone)
    state.save(path, memory)

    if changes:
        bot.send(message.alert(now.name, changes), silent=False)
    alerts.told(memory.tracks, config.alerts.confirm)
    memory.boot_id = now.boot_id or memory.boot_id
    state.save(path, memory)

    if config.report.mode == "alerts":
        return
    text = message.status(now, problem=any(track.told for track in memory.tracks.values()))
    if config.report.mode == "live" and memory.message_id:
        try:
            bot.edit(memory.message_id, text)
            return
        except MessageGoneError:
            logging.info("the status message is gone, posting a new one")
    memory.message_id = bot.send(text, silent=True)
    state.save(path, memory)


def check(config: Config, bot: Bot) -> None:
    """Test the configuration with Telegram, without posting anything."""
    print(f"Bot:  @{bot.me().get('username')}")
    chat = bot.chat()
    public = chat.get("username")
    print(
        f"Chat: {chat.get('title') or chat.get('first_name')} ({chat.get('type')}"
        f"{', public' if public else ''})"
    )
    if public and config.report.addresses:
        print("Warning: this chat is public, everybody can read the addresses of this machine")
    print("The configuration works.")


def show(now: Snapshot, as_json: bool) -> None:
    print(json.dumps(asdict(now), indent=2) if as_json else message.plain(now))


def main(arguments: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="server-status", description="Report the state of this machine to Telegram."
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    parser.add_argument(
        "-c", "--config", type=Path, metavar="FILE", help=f"default: {CONFIG_DIR / 'config.toml'}"
    )
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("send", help="send the status and the alerts, this is what the timer does")
    commands.add_parser(
        "check", help="test the configuration, the token and the chat, post nothing"
    )
    show_parser = commands.add_parser("show", help="print the status here, without Telegram")
    show_parser.add_argument("--json", action="store_true", help="for other programs")
    options = parser.parse_args(arguments)
    logging.basicConfig(level=logging.INFO, format="%(message)s")

    default = CONFIG_DIR / "config.toml"
    try:
        if options.command == "show" and not options.config and not default.exists():
            config = Config(report=Report(addresses=True))
        else:
            config = load(options.config or default)
        if options.command == "show":
            show(Machine().snapshot(config.report), options.json)
            return OK
        bot = make_bot(config)
        if options.command == "check":
            check(config, bot)
        else:
            send(config, bot, Machine().snapshot(config.report), state.directory() / "state.json")
    except ConfigError as error:
        logging.error("server-status: %s", error)
        return PERMANENT
    except TelegramError as error:
        logging.error("server-status: %s", error)
        return PERMANENT if error.permanent else TEMPORARY
    except OSError as error:
        logging.error("server-status: %s", error)
        return TEMPORARY
    return OK


def run() -> None:
    sys.exit(main())
