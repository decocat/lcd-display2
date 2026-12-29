"""What was changed in the menu, kept across restarts."""

import json
import logging
import os
from pathlib import Path

log = logging.getLogger(__name__)


def _path() -> Path:
    base = os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state"
    return Path(base) / "lcd-display/state.json"


def load() -> dict:
    try:
        state = json.loads(_path().read_text())
        return state if isinstance(state, dict) else {}
    except (OSError, ValueError):
        return {}


def update(key: str, value) -> None:
    state = load() | {key: value}
    path = _path()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        new = path.with_suffix(".new")
        new.write_text(json.dumps(state))
        new.replace(path)
    except OSError as e:
        log.warning("could not save %s: %s", path, e)
