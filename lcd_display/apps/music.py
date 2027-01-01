"""What is playing, in the style of an old car stereo."""

import asyncio
import math
import time
from contextlib import aclosing
from dataclasses import dataclass

from .. import icons
from ..audio import record
from ..screen import redraw_interval
from . import App

SEPARATOR = "\x1f"
FORMAT = SEPARATOR.join(
    ["{{playerName}}", "{{status}}", "{{xesam:trackNumber}}", "{{position}}",
     "{{title}}", "{{artist}}"]
)


@dataclass
class Track:
    player: str
    status: str
    number: int
    position: float  # seconds, at the time of polling
    title: str
    artist: str

    @property
    def text(self) -> str:
        return f"{self.title} - {self.artist}" if self.artist else self.title


def parse(output: str, ignore: list[str]) -> list[Track]:
    tracks = []
    ignored = {name.lower() for name in ignore}
    for line in output.split("\n"):
        fields = line.split(SEPARATOR)
        if len(fields) != 6:
            continue
        player, status, number, position, title, artist = fields
        if status not in ("Playing", "Paused") or not title or player.lower() in ignored:
            continue
        # Numbers can be missing, and some players send them as "3.0".
        number, position = (float(x) if x else 0.0 for x in (number, position))
        tracks.append(Track(player, status, int(number), position / 1e6, title, artist))
    return tracks


def choose(tracks: list[Track], current: Track | None) -> Track | None:
    """Prefer a playing player, then the one already shown."""
    player = current.player if current else None
    return max(
        tracks, key=lambda t: (t.status == "Playing", t.player == player), default=None
    )


async def control(action: str, ignore: list[str]) -> None:
    """Send a playerctl command to the player this app would show."""
    process = await asyncio.create_subprocess_exec(
        "playerctl", "--all-players", "metadata", "--format", FORMAT,
        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL,
    )
    output, _ = await process.communicate()
    if track := choose(parse(output.decode(errors="replace"), ignore), None):
        process = await asyncio.create_subprocess_exec(
            "playerctl", "--player", track.player, action
        )
        await process.wait()


class Spectrum:
    """Bar heights from 1 to 8, from one band-pass filter per bar."""

    RATE = 16000
    BANDS = (70, 120, 210, 370, 640, 1100, 1900, 3300, 5800)  # Hz
    Q = 1.8  # sharpness of the filters; neighbours meet about halfway
    RANGE = 24.0  # dB between the lowest and highest bar
    FLOOR = -65.0  # dB; quieter than this is silence
    FALL = 1.2  # steps a bar drops per block
    FORGET = 0.05  # dB the reference level drops per block

    def __init__(self) -> None:
        self.filters = []
        for frequency in self.BANDS:
            w = 2 * math.pi * frequency / self.RATE
            alpha = math.sin(w) / (2 * self.Q)
            a0 = 1 + alpha
            self.filters.append((alpha / a0, -2 * math.cos(w) / a0, (1 - alpha) / a0))
        self.state = [(0.0, 0.0)] * len(self.BANDS)
        # Each bar is relative to its own recent maximum, so that treble moves
        # as much as bass, at any volume.
        self.reference = [self.FLOOR + self.RANGE] * len(self.BANDS)
        self.heights = [1.0] * len(self.BANDS)

    def feed(self, samples) -> None:
        for i, (b, a1, a2) in enumerate(self.filters):
            s1, s2 = self.state[i]
            energy = 0.0
            for x in samples:
                y = b * x + s1
                s1 = s2 - a1 * y
                s2 = -b * x - a2 * y
                energy += y * y
            self.state[i] = s1, s2
            db = 10 * math.log10(energy / len(samples) + 1e-12) if samples else -120.0
            lowest = self.FLOOR + self.RANGE
            self.reference[i] = max(lowest, db, self.reference[i] - self.FORGET)
            height = 8 + 7 * (db - self.reference[i]) / self.RANGE
            self.heights[i] = max(1.0, height, self.heights[i] - self.FALL)

    def cells(self) -> list[bytes]:
        """Three bars per character, each one pixel wide.

        The gap between two characters is about one pixel wide too, so the bars
        are evenly spaced.
        """
        cells = []
        for i in range(0, len(self.heights), 3):
            bars = [round(height) for height in self.heights[i : i + 3]]
            cells.append(bytes(
                sum((bar >= 8 - row) << (4 - 2 * x) for x, bar in enumerate(bars))
                for row in range(8)
            ))
        return cells


class Music(App):
    SPEED = 5.0  # characters per second the title scrolls
    REST = 1.5  # seconds it stops at either end
    interval = redraw_interval(SPEED)
    covers = {"song"}

    def __init__(self, config: dict) -> None:
        super().__init__(config)
        self.track: Track | None = None
        self.polled = self.started = 0.0
        self.spectrum = Spectrum()

    def update(self, tracks: list[Track]) -> None:
        now = time.monotonic()
        new = choose(tracks, self.track)
        if new and (not self.track or new.text != self.track.text):
            self.started = now  # scroll from the beginning
        self.track, self.polled = new, now

    async def _poll(self) -> None:
        # Not --follow: with several players that reports only one at first,
        # which can be a paused one.
        while True:
            process = await asyncio.create_subprocess_exec(
                "playerctl", "--all-players", "metadata", "--format", FORMAT,
                stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL,
            )
            output, _ = await process.communicate()
            self.update(parse(output.decode(errors="replace"), self.config["song"]["ignore"]))
            await asyncio.sleep(1)

    async def _listen(self) -> None:
        blocks = record(Spectrum.RATE, Spectrum.RATE // 20, output=True)
        async with aclosing(blocks):
            async for samples in blocks:
                self.spectrum.feed(samples)

    async def run(self) -> None:
        async with asyncio.TaskGroup() as group:
            group.create_task(self._poll())
            group.create_task(self._listen())

    def draw(self, frame) -> None:
        now = time.monotonic()
        track = self.track
        if track is None:
            frame.icon(0, 0, icons.load("disc"))
            frame.text(0, 5, "NO DISC")
            frame.text(1, 5, time.strftime("%H:%M"))
            return
        playing = track.status == "Playing"
        frame.icon(0, 0, icons.load("play" if playing else "pause"))
        seconds = int(track.position + (now - self.polled if playing else 0))
        minutes, seconds = divmod(seconds, 60)
        hours, minutes = divmod(minutes, 60)
        clock = f"{hours}:{minutes:02}:{seconds:02}" if hours else f"{minutes}:{seconds:02}"
        if track.number:
            # From an hour on the time needs the room of "TR", or of it all.
            for label in (f"TR{track.number:02}", f"{track.number:02}"):
                if 2 + len(label) < 12 - len(clock):  # with a space between
                    frame.text(0, 2, label)
                    break
        if playing or now % 1 < 0.6:  # blinks while paused
            frame.text(0, 12 - len(clock), clock)
        frame.put(0, 13, self.spectrum.cells())
        frame.loop(1, track.text, self.started, now, self.SPEED, rest=self.REST)
