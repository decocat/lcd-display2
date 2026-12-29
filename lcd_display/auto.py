"""Decides which app fits what is going on."""

import asyncio
import json
import logging

from .apps import APPS, claude, music

log = logging.getLogger(__name__)


async def _output(*command: str) -> str:
    process = await asyncio.create_subprocess_exec(
        *command, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL
    )
    output, _ = await process.communicate()
    return output.decode(errors="replace")


def records_mic(dump: list[dict]) -> bool:
    """Whether an application records from a source, given pw-dump's output.

    EasyEffects' own processing is not a recording stream, and streams that
    capture a sink are not linked to a source, so neither counts.
    """
    properties = {
        o["id"]: (o.get("info") or {}).get("props") or {}
        for o in dump if o.get("type", "").endswith(":Node")
    }
    for o in dump:
        if not o.get("type", "").endswith(":Link") or not o.get("info"):
            continue
        source = properties.get(o["info"].get("output-node-id"), {})
        sink = properties.get(o["info"].get("input-node-id"), {})
        if (
            str(source.get("media.class", "")).startswith("Audio/Source")
            and sink.get("media.class") == "Stream/Input/Audio"
            and sink.get("node.name") != "lcd-display"
        ):
            return True
    return False


class Detector:
    def __init__(self, config: dict) -> None:
        self.ignore = config["song"]["ignore"]
        self.watcher = claude.Watcher()
        self.checks = {"vu": self.vu, "music": self.music, "claude": self.claude}

    async def vu(self) -> bool:
        return records_mic(json.loads(await _output("pw-dump")))

    async def music(self) -> bool:
        output = await _output("playerctl", "--all-players", "metadata", "--format", music.FORMAT)
        return any(t.status == "Playing" for t in music.parse(output, self.ignore))

    async def claude(self) -> bool:
        return any(s.status != "idle" for s in self.watcher.scan(transcripts=False))

    async def active(self, names: list[str]) -> set[str]:
        found = set()
        for name in names:
            try:
                if await self.checks[name]():
                    found.add(name)
            except (OSError, ValueError) as e:
                log.debug("checking for %s: %s", name, e)
        return found


class Chooser:
    """The first app in `order` that has something to show.

    It stays for `linger` seconds after that ends, so short gaps do not make
    the display jump back and forth.
    """

    def __init__(self, order: list[str], fallback: str, linger: float) -> None:
        self.order, self.fallback, self.linger = order, fallback, linger
        self.seen: dict[str, float] = {}

    def choose(self, active: set[str], now: float) -> str:
        self.seen.update(dict.fromkeys(active, now))
        for name in self.order:
            if name in self.seen and now - self.seen[name] <= self.linger:
                return name
        return self.fallback


def check(config: dict) -> None:
    known = Detector(config).checks
    for name in config["auto"]["order"]:
        if name not in known:
            raise ValueError(f"auto.order: {name!r} is not one of {', '.join(known)}")
    if config["app"] not in APPS:
        raise ValueError(f"app: {config['app']!r} is not one of {', '.join(APPS)}")
