# Changelog

This project follows [Semantic Versioning](https://semver.org).

## 1.0.0 - unreleased

Rewritten from scratch.

### Added

- Alerts for disks, memory, load, temperature, failed systemd units and restarts
- `server-status check` tests the configuration without posting, `server-status show` prints the status, also as JSON
- Uptime, swap, CPU temperature and inodes
- Groups with topics, and Bot API servers of your own

### Changed

- One message is updated in place. For a new message each time, as before, set `mode = "post"`
- Addresses are not shown any more, because anybody can read a public chat. To get them back, set `addresses = true`
- The configuration is `/etc/server-status/config.toml` and the token has its own file. `install` moves the values of `/etc/server-status.env` there and keeps the old file, readable by root only, as `/etc/server-status/server-status.env.old`
- The command is `server-status`, no longer `serverstatus`
- `uninstall` keeps the configuration, unless `--purge` is given

### Removed

- psutil and requests. Nothing has to be installed with pip any more
- "Active User". It was the user of the service, always root

### Fixed

- CPU usage was always 0.0%, or a random value of the last moment
- The used space of disks below 1 GB was the free space
- A run that failed counted as a success. It now fails in systemd too, and temporary errors are tried again

### Security

- The service ran as root. It now has a user of its own, no capabilities and a read-only system
- The token was in a file that everybody could read. **If other people have an account on the machine, get a new token from @BotFather**
- When Telegram could not be reached, the token was written to the system log. **Look for it with `journalctl -u server-status | grep api.telegram.org/bot`, and get a new token if you find it**

## 0.x

The first version, 2024 to 2025. It was never released with a number.
