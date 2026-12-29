"""The output volume, while it is being changed."""

from contextlib import aclosing
from dataclasses import dataclass

from .. import icons
from ..audio import SINK, Volume, volumes
from ..screen import COLS
from . import Overlay, Show


@dataclass
class VolumeOverlay(Overlay):
    volume: Volume = Volume(0, False)

    def draw(self, frame, now: float) -> None:
        percent = "MUTE" if self.volume.muted else f"{100 * self.volume.level:.0f}%"
        frame.icon(0, 0, icons.load(self.icon))
        frame.text(0, 2, "VOLUME")
        frame.text(0, COLS - len(percent), percent)
        frame.bar(1, 0 if self.volume.muted else self.volume.level)


async def run(config: dict, show: Show) -> None:
    changes = volumes(SINK)
    last = None
    async with aclosing(changes):
        async for volume in changes:
            if last not in (None, volume):
                # Above everything else, as it answers a key press.
                show(VolumeOverlay("volume", "speaker", ("", ""), config["seconds"],
                                   priority=3, volume=volume))
            last = volume
