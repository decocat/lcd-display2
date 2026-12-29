"""Announces song changes of any MPRIS player."""

import asyncio
import logging

from . import Overlay, Show

log = logging.getLogger(__name__)

SEPARATOR = "\x1f"
FORMAT = SEPARATOR.join(["{{playerName}}", "{{status}}", "{{title}}", "{{artist}}"])


class Tracker:
    """Decides which playerctl lines are a new song."""

    def __init__(self, ignore: list[str]) -> None:
        self.ignore = {name.lower() for name in ignore}
        self.last: dict[str, tuple[str, str]] = {}

    def feed(self, line: str) -> tuple[str, str] | None:
        fields = line.rstrip("\n").split(SEPARATOR)
        if len(fields) != 4:  # playerctl prints an empty line when a player quits
            return None
        player, status, title, artist = fields
        if status != "Playing" or not title or player.lower() in self.ignore:
            return None
        if self.last.get(player) == (title, artist):
            return None
        self.last[player] = title, artist
        return title, artist


async def run(config: dict, show: Show) -> None:
    tracker = Tracker(config["ignore"])
    while True:
        process = await asyncio.create_subprocess_exec(
            "playerctl", "--all-players", "--follow", "metadata", "--format", FORMAT,
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL,
        )
        try:
            async for line in process.stdout:
                if song := tracker.feed(line.decode(errors="replace")):
                    show(Overlay("song", "song", song, config["seconds"]))
        finally:
            if process.returncode is None:
                try:
                    process.kill()
                except ProcessLookupError:
                    pass
        await process.wait()
        log.warning("playerctl stopped; restarting it")
        await asyncio.sleep(5)
