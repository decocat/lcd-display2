"""Tells when a Claude Code session needs the user, or finished a long task."""

import asyncio
import time

from ..apps.claude import Session, Watcher, duration
from . import Overlay, Show


class Tracker:
    def __init__(self, minimum: float) -> None:
        self.minimum = minimum  # seconds a task takes to be worth announcing
        self.status: dict[str, str] = {}
        self.began: dict[str, float] = {}  # when the current task started

    def feed(self, sessions: list[Session]) -> list[tuple[str, str]]:
        """The (project, message) pairs to announce."""
        news = []
        for s in sessions:
            before = self.status.get(s.id)
            if s.status == "waiting" and before not in ("waiting", None):
                news.append((s.project, "Needs you!"))
            if s.status == "idle":
                began = self.began.pop(s.id, s.since)
                if s.since - began >= self.minimum:
                    news.append((s.project, f"Done {duration(s.since - began)}"))
            else:  # a question in the middle does not start a new task
                self.began.setdefault(s.id, s.since)
        self.status = {s.id: s.status for s in sessions}
        self.began = {k: v for k, v in self.began.items() if k in self.status}
        return news


async def run(config: dict, show: Show) -> None:
    watcher = Watcher()
    tracker = Tracker(config["finished_after"])
    while True:
        for lines in tracker.feed(watcher.scan(transcripts=False)):
            icon = "claude-happy1" if lines[1].startswith("Done") else "claude1"
            show(Overlay(f"claude {lines[0]}", icon, lines, config["seconds"], priority=1))
        await asyncio.sleep(1)
