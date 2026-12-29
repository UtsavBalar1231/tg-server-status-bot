# server-status

Reports the state of a Linux machine to a Telegram chat. It keeps **one message** up to date instead of filling the chat, and sends an **alert** when something is wrong and when it is over.

```
🟢 web-1
Up 12 d 3 h
CPU 12%, 54 °C, load 0.51 0.62 0.70 on 8 CPUs
Memory 34%, 5.3 GiB of 16 GiB
┃ /: 61%, 270 GiB of 439 GiB
┃ /data: 88%, 3.2 TiB of 3.6 TiB
Updated 2 minutes ago
```

```
web-1
🔴 Disk /data is 91% full
🔴 nginx.service has failed
```

- Alerts for disks (space, inodes, not mounted), memory, load, temperature, failed systemd units and restarts
- Runs from a systemd timer as an unprivileged, sandboxed service. Only root can read the bot token
- Needs Python 3.11 or newer and nothing else

It cannot tell you that the machine is off or offline. "Updated" then stops moving.

## Install

You need a bot and a chat:

1. Talk to [@BotFather](https://t.me/BotFather), send `/newbot` and copy the token.
2. Write a message to your new bot, or add it to a group, or make it an administrator of a channel that may post messages.
3. For a public channel or group the chat is its `@name`. Otherwise open `https://api.telegram.org/bot<token>/getUpdates` in a browser after step 2 and copy the number at `"chat":{"id":`.

Then:

```bash
git clone https://github.com/UtsavBalar1231/tg-server-status-bot.git
cd tg-server-status-bot
sudo ./install                                      # creates the files below and stops
sudo nano /etc/server-status/token                  # the token, nothing else
sudo nano /etc/server-status/config.toml            # set chat_id
sudo ./install                                      # tests both, then starts the timer
```

To update, run `git pull` and `sudo ./install` again. Your configuration stays.

## Configure

Everything is explained in [`config.example.toml`](config.example.toml), which is also what `install` puts in `/etc/server-status/config.toml`. Only `chat_id` is required. The next run uses a change, there is nothing to restart.

| Command | |
|---|---|
| `sudo server-status check` | Test the configuration, the token and the chat. Posts nothing |
| `sudo systemctl start server-status` | Send now |
| `server-status show` | Print the status here. `--json` for other programs |
| `journalctl -u server-status` | What happened, if something fails |

The status is sent every 10 minutes. To change that, run `sudo systemctl edit server-status.timer` and add:

```ini
[Timer]
OnUnitActiveSec=
OnUnitActiveSec=5min
```

An alert is sent when a problem was seen twice in a row, so after 10 to 20 minutes. Set `confirm = 1` to hear of it the first time.

Anybody can read a public channel. The status then shows them the name of the machine, its disks and its failed units. Addresses are off by default for that reason.

## Without systemd

Install the command with `uv tool install git+https://github.com/UtsavBalar1231/tg-server-status-bot` or `pipx`, and run it from cron as a normal user:

```
*/10 * * * * SERVER_STATUS_TOKEN=$(cat ~/.config/server-status-token) ~/.local/bin/server-status -c ~/.config/server-status.toml send
```

It exits with 1 if Telegram could not be reached, and with 2 if the configuration, the token or the chat is wrong.

## Uninstall

`sudo ./uninstall` keeps the configuration, `sudo ./uninstall --purge` removes it too. The last message stays in the chat.

## Update from version 0

`sudo ./install` takes the token and the chat from `/etc/server-status.env`. See the [changelog](CHANGELOG.md) for what is different.

## Development

```bash
uv sync
uv run pytest
uv run ruff check && uv run ruff format --check && uv run mypy
```

The tests use a small Telegram server of their own, so they need neither a token nor the network. [`DESIGN.md`](DESIGN.md) has the reasons behind the design.

## License

[MIT](LICENSE)
