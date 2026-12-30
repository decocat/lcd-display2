"""Running Claude Code sessions: what they are doing, for how long, and tokens.

Reads the session registry and transcripts that Claude Code keeps in ~/.claude,
and the plan limits it caches in ~/.claude.json. Their format is internal to Claude Code, so anything missing is tolerated.
"""

import asyncio
import json
import logging
import os
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from .. import icons
from ..screen import redraw_interval
from . import App

log = logging.getLogger(__name__)

HOME = Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")
# Next to the default directory, but inside a custom one.
STATE = (HOME if "CLAUDE_CONFIG_DIR" in os.environ else Path.home()) / ".claude.json"
LIMITS = {"five_hour": "5h", "seven_day": "7d"}
STALE = 3600.0  # seconds after which cached limits are not worth showing
TEXT = 3  # column where the text starts, after the icon
PAGE = 3.0  # seconds per statistic
VERB = 12.0  # seconds per verb
STRIDE = 37  # verbs to move on by, as they are sorted; coprime to their number
VERBS = (  # at most 10 letters, so that they fit with the dots
    "Actioning", "Baking", "Beaming", "Beboppin'", "Befuddling", "Billowing",
    "Blanching", "Bloviating", "Boogieing", "Booping", "Brewing", "Bunning",
    "Burrowing", "Canoodling", "Cascading", "Channeling", "Churning", "Clauding",
    "Coalescing", "Cogitating", "Composing", "Computing", "Concocting", "Conjuring",
    "Cooking", "Crafting", "Creating", "Crunching", "Doing", "Doodling",
    "Drizzling", "Ebbing", "Effecting", "Enchanting", "Fermenting", "Finagling",
    "Flambéing", "Flowing", "Flummoxing", "Fluttering", "Forging", "Forming",
    "Frolicking", "Frosting", "Galloping", "Garnishing", "Generating", "Gitifying",
    "Grooving", "Gusting", "Hashing", "Hatching", "Herding", "Honking", "Ideating",
    "Imagining", "Incubating", "Inferring", "Infusing", "Ionizing", "Levitating",
    "Marinating", "Meandering", "Misting", "Moseying", "Mulling", "Musing",
    "Mustering", "Nebulizing", "Nesting", "Noodling", "Nucleating", "Orbiting",
    "Osmosing", "Perusing", "Pondering", "Pouncing", "Processing", "Proofing",
    "Puttering", "Puzzling", "Roosting", "Ruminating", "Sautéing", "Scampering",
    "Scheming", "Schlepping", "Scurrying", "Simmering", "Sketching", "Slithering",
    "Smooshing", "Spelunking", "Spinning", "Sprouting", "Stewing", "Swirling",
    "Swooping", "Symbioting", "Tempering", "Thinking", "Thundering", "Tinkering",
    "Twisting", "Undulating", "Unfurling", "Vibing", "Waddling", "Wandering",
    "Warping", "Whirring", "Whisking", "Wibbling", "Working", "Wrangling",
    "Zesting", "Zigzagging",
)


def tokens(n: int) -> str:
    if n < 1000:
        return str(n)
    if n < 99_950:
        return f"{n / 1000:.1f}k"
    return f"{n / 1000:.0f}k" if n < 999_500 else f"{n / 1e6:.1f}M"


def duration(seconds: float) -> str:
    minutes, seconds = divmod(max(0, int(seconds)), 60)
    hours, minutes = divmod(minutes, 60)
    if hours >= 24:
        return f"{hours // 24}d{hours % 24:02}h"
    return f"{hours}h{minutes:02}m" if hours else f"{minutes}m{seconds:02}s"


def describe(name: str, arguments: dict) -> str:
    """A tool call in a few words."""
    if description := arguments.get("description"):
        return str(description)
    name = name.split("__")[-1]
    if path := arguments.get("file_path"):
        return f"{name} {Path(str(path)).name}"
    return name


@dataclass
class Transcript:
    """Follows one session's log, reading only what was added."""

    path: Path
    offset: int = 0
    context: int = 0
    outputs: dict[str, int] = field(default_factory=dict)  # by message
    calls: dict[str, str] = field(default_factory=dict)  # tool calls in progress

    @property
    def output(self) -> int:
        return sum(self.outputs.values())

    def read(self) -> None:
        with self.path.open("rb") as f:
            f.seek(self.offset)
            for line in f:
                if not line.endswith(b"\n"):
                    break  # still being written
                self.offset += len(line)
                if b'"assistant"' in line or b'"user"' in line:
                    try:
                        self.feed(json.loads(line))
                    except (ValueError, TypeError, AttributeError, KeyError):
                        continue

    def feed(self, entry: dict) -> None:
        kind = entry.get("type")
        if kind not in ("assistant", "user") or entry.get("isSidechain"):
            return
        message = entry["message"]
        content = message.get("content")
        blocks = content if isinstance(content, list) else []
        if kind == "user":
            results = [b["tool_use_id"] for b in blocks if b.get("type") == "tool_result"]
            for call in results:
                self.calls.pop(call, None)
            if not results:  # a new prompt
                self.calls.clear()
            return
        for block in blocks:
            if block.get("type") == "tool_use":
                self.calls[block["id"]] = describe(block["name"], block.get("input") or {})
        if usage := message.get("usage"):
            # A message is logged once per block, each time with its usage.
            self.outputs[message["id"]] = usage.get("output_tokens", 0)
            self.context = sum(
                usage.get(k) or 0
                for k in ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")
            )


@dataclass
class Session:
    id: str
    project: str
    status: str
    started: float  # Unix time
    since: float  # when the status last changed
    transcript: Transcript | None = None

    def message(self, now: float) -> str:
        if self.status == "waiting":
            return "Needs you!"
        if self.status == "idle":
            return f"Idle {duration(now - self.since)}"
        if self.status != "busy":  # one we do not know
            return self.status.capitalize()
        if self.transcript and self.transcript.calls:
            return list(self.transcript.calls.values())[-1]
        return VERBS[int(self.since + (now - self.since) // VERB * STRIDE) % len(VERBS)] + "..."

    def pages(self, now: float) -> list[str]:
        pages = [self.project, f"Up {duration(now - self.started)}"]
        if self.transcript and self.transcript.outputs:
            pages.append(f"Tokens {tokens(self.transcript.output)}")
            pages.append(f"Context {tokens(self.transcript.context)}")
        return pages


@dataclass
class Limit:
    label: str
    percent: float
    resets: float  # Unix time
    fetched: float

    def text(self, now: float) -> str | None:
        """Percent used and time until the reset, or None if outdated."""
        if now >= self.resets or now - self.fetched > STALE:
            return None
        left = duration(self.resets - now)
        if self.resets - now < 3600:
            left = left.partition("m")[0] + "m"
        return f"{self.label} {self.percent:.0f}% {left}"


def parse_limits(state: dict) -> list[Limit]:
    try:
        cached = state["cachedUsageUtilization"]
        fetched = cached["fetchedAtMs"] / 1000
        windows = cached["utilization"]
    except (KeyError, TypeError):
        return []
    limits = []
    for key, label in LIMITS.items():
        try:
            window = windows[key]
            resets = datetime.fromisoformat(window["resets_at"]).timestamp()
            limits.append(Limit(label, float(window["utilization"]), resets, fetched))
        except (KeyError, TypeError, ValueError):
            continue  # not every plan has every window
    return limits


def alive(pid: int, start: str | None) -> bool:
    """Whether the process still runs, and is not a new one with an old PID."""
    try:
        stat = Path(f"/proc/{pid}/stat").read_text()
    except OSError:
        return False
    return start is None or stat.rpartition(")")[2].split()[19] == str(start)


class Watcher:
    def __init__(self, home: Path = HOME, state: Path = STATE) -> None:
        self.home, self.state = home, state
        self.state_mtime = 0
        self._limits: list[Limit] = []
        self.transcripts: dict[str, Transcript] = {}

    def scan(self, transcripts: bool = True) -> list[Session]:
        sessions = []
        for path in sorted(self.home.glob("sessions/*.json")):
            try:
                d = json.loads(path.read_text())
                if not alive(int(d["pid"]), d.get("procStart")):
                    continue
                started = d["startedAt"] / 1000
                status = d.get("status", "busy")
                if status == "shell":  # done, but a background command still runs
                    status = "idle"
                session = Session(
                    d["sessionId"], Path(d["cwd"]).name or "/", status,
                    started, d.get("statusUpdatedAt", d["startedAt"]) / 1000,
                )
            except (OSError, ValueError, KeyError, TypeError):
                continue  # half-written, or a format we do not know
            if transcripts:
                session.transcript = self._transcript(session.id)
            sessions.append(session)
        ids = {s.id for s in sessions}
        self.transcripts = {k: v for k, v in self.transcripts.items() if k in ids}
        return sessions

    def limits(self) -> list[Limit]:
        try:
            mtime = self.state.stat().st_mtime_ns
            if mtime != self.state_mtime:
                self._limits = parse_limits(json.loads(self.state.read_text()))
                self.state_mtime = mtime
        except (OSError, ValueError):
            pass  # keep the previous ones
        return self._limits

    def _transcript(self, session: str) -> Transcript | None:
        if session not in self.transcripts:
            path = next(self.home.glob(f"projects/*/{session}.jsonl"), None)
            if path is None:
                return None
            self.transcripts[session] = Transcript(path)
        transcript = self.transcripts[session]
        try:
            transcript.read()
        except OSError:
            return None
        return transcript


class Claude(App):
    SPEED = 10.0  # characters per second the message scrolls
    interval = redraw_interval(SPEED)

    def __init__(self, config: dict) -> None:
        super().__init__(config)
        self.sessions: list[Session] = []
        self.limits: list[Limit] = []
        self.index = self.page = 0
        self.page_at = time.monotonic()
        self.shown = ""
        self.shown_at = 0.0

    async def run(self) -> None:
        watcher = Watcher()
        while True:
            # In a thread, as the first read of a long transcript takes a while.
            self.sessions = await asyncio.to_thread(watcher.scan)
            self.limits = await asyncio.to_thread(watcher.limits)
            await asyncio.sleep(1)

    def pages(self, session: Session, now: float) -> list[str]:
        limits = [text for limit in self.limits if (text := limit.text(now))]
        return session.pages(now) + limits

    def draw(self, frame) -> None:
        now, wall = time.monotonic(), time.time()
        # Sessions that want something hide the others; equals take turns.
        order = {"busy": 1, "idle": 2}  # anything else comes first
        first = min((order.get(s.status, 0) for s in self.sessions), default=0)
        group = [s for s in self.sessions if order.get(s.status, 0) == first]
        asleep = "claude-zzz" if now % 1.5 < 1 else "claude-idle"
        if not group:
            frame.icon(0, 0, icons.load(asleep))
            frame.text(0, TEXT, "Claude")
            frame.text(1, TEXT, "not running")
            return

        session = group[self.index % len(group)]
        if now - self.page_at >= PAGE:
            self.page_at = now
            self.page += 1
            if self.page >= len(self.pages(session, wall)):
                self.page = 0
                self.index = (self.index + 1) % len(group)
                session = group[self.index]
        pages = self.pages(session, wall)
        frame.text(0, TEXT, pages[self.page % len(pages)])

        if session.status == "idle":
            icon = asleep
        else:
            icon = f"claude{1 + int(now * 2) % 2}"
        frame.icon(0, 0, icons.load(icon))

        message = session.message(wall)
        if message != self.shown:
            self.shown, self.shown_at = message, now
        if session.status != "waiting" or now % 1 < 0.7:
            frame.loop(1, message, self.shown_at, now, self.SPEED, TEXT)
