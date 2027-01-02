"""Settings: the defaults, overridden by a TOML file."""

import os
import tomllib
from pathlib import Path

DEFAULTS = {
    "port": "/dev/serial/by-id/usb-1a86_USB2.0-Ser_-if00-port0",
    "app": "clock",  # shown at startup, and when nothing below is going on
    "greet": True,  # HELLO and GOOD BYE, also around suspending
    "auto": {
        "enable": True,
        # The first of these with something to show: an application records the
        # mic, Claude Code works or waits, music plays.
        "order": ["vu", "claude", "music"],
        "linger": 10,  # seconds an app stays after its reason ended
        "override": 600,  # seconds a manual switch lasts
    },
    "katakana": True,  # the LCD has the Japanese (A00) character ROM
    "vu": {
        "source": "",  # PipeWire node name; empty follows the default source
        "min_db": -60,
    },
    "song": {
        "enable": True,
        "seconds": 5,
        "ignore": [],  # player names, e.g. ["firefox"]
    },
    "resources": {
        "enable": True,
        "seconds": 5,
        "cpu": 90,  # percent
        "memory": 90,  # percent
        "sustain": 10,  # seconds over the limit before warning
        "repeat": 60,  # seconds between warnings while it stays high
    },
    "claude": {
        "enable": True,
        "seconds": 5,
        "finished_after": 30,  # seconds a task took to be worth announcing
        "window": 1_000_000,  # tokens the context can hold; Clawd sweats from 80%
    },
    "volume": {
        "enable": True,
        "seconds": 1.5,
    },
}


def default_path() -> Path:
    base = os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config"
    return Path(base) / "lcd-display/config.toml"


def _merge(defaults: dict, given: dict, where: str = "") -> dict:
    out = dict(defaults)
    for key, value in given.items():
        if key not in defaults:
            raise ValueError(f"unknown setting {where + key!r}")
        want = defaults[key]
        if isinstance(want, dict) and isinstance(value, dict):
            value = _merge(want, value, f"{where}{key}.")
        else:
            # bool is an int in Python, but not in a config file
            number = type(want) is int and type(value) in (int, float)
            if type(value) is not type(want) and not number:
                raise ValueError(f"{where + key!r} should be a {type(want).__name__}")
        out[key] = value
    return out


def load(path: str | None) -> dict:
    file = Path(path) if path else default_path()
    if not path and not file.exists():
        return DEFAULTS
    with file.open("rb") as f:
        return _merge(DEFAULTS, tomllib.load(f))
