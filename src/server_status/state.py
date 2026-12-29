"""What has to be remembered between two runs."""

import json
import logging
import os
from collections.abc import Mapping
from dataclasses import asdict, dataclass, field
from pathlib import Path

from server_status.alerts import Track

log = logging.getLogger(__name__)


@dataclass
class State:
    chat_id: int | str | None = None
    message_id: int | None = None
    boot_id: str | None = None
    tracks: dict[str, Track] = field(default_factory=dict)


def directory(environ: Mapping[str, str] = os.environ) -> Path:
    if "STATE_DIRECTORY" in environ:
        return Path(environ["STATE_DIRECTORY"].split(":")[0])
    home = environ.get("XDG_STATE_HOME") or Path.home() / ".local/state"
    return Path(home) / "server-status"


def load(path: Path) -> State:
    try:
        data = json.loads(path.read_text())
        data["tracks"] = {key: Track(**track) for key, track in data["tracks"].items()}
        return State(**data)
    except FileNotFoundError:
        return State()
    except (OSError, ValueError, TypeError, LookupError, AttributeError) as error:
        log.warning("start over without %s: %s", path, error)
        return State()


def save(path: Path, state: State) -> None:
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    new = path.with_suffix(".new")
    new.write_text(json.dumps(asdict(state)))
    new.replace(path)
