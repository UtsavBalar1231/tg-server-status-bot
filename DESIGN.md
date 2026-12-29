# Design

Why things are as they are. How to use them is in the README.

- **A timer and a short run, no daemon.** Nothing leaks, nothing hangs for long, and systemd shows a failure. The state between two runs is one small JSON file.
- **No dependencies.** The values are in `/proc` and `/sys`, and Telegram needs four calls. Without pip, installing is copying one file, also where the system's Python refuses pip.
- **One file as the program.** `install` packs the package with `zipapp`.
- **The token is a systemd credential.** The service cannot run as an unprivileged user and read a file of root otherwise. It is refused in `config.toml`, because that file has to be readable for the service.
- **Errors never hold the address of the request.** It has the token in it, and Python's own messages would put it into the log.
- **A missing source is no error.** A virtual machine has no temperature, a container has no systemd. The line is left out. Only a disk that is named in the configuration has to be there.
- **Changes count after `confirm` runs.** A value around its limit would send alerts all day.
- **An alert counts as told only after Telegram took it.** If Telegram cannot be reached, it comes with a later run.
- **Network disks are found only if you name them.** Asking a dead NFS server blocks. The time limit of the service ends that.
- **The temperature alert is off.** Some CPUs work at 95 °C all day, others are broken at 80 °C.

Not planned: commands from the chat, because they would turn a bot token into access to the server. Graphs and history, because Prometheus and Grafana do that better.
