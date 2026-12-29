"""A menu for six keys: the arrows, Insert (choose) and Delete (back)."""

import time
from collections.abc import Callable
from dataclasses import dataclass

from .screen import COLS, Frame

KEYS = ("up", "down", "left", "right", "ins", "del")
TIMEOUT = 10.0  # seconds without a key until the menu closes
ARROW = 0x7E  # a right arrow in the LCD's ROM


@dataclass
class Item:
    label: str
    action: Callable[[], None] | None = None
    children: list["Item"] | None = None
    value: Callable[[], str] | None = None  # shown at the right
    closes: bool = False  # whether choosing it closes the menu


class Menu:
    def __init__(self, title: str, items: list[Item]) -> None:
        self.root = title, items
        self.path: list[tuple[str, list[Item], int]] = []  # title, items, position
        self.pressed = 0.0

    @property
    def is_open(self) -> bool:
        if self.path and time.monotonic() - self.pressed > TIMEOUT:
            self.path = []
        return bool(self.path)

    def open(self) -> None:
        self.path = [(*self.root, 0)]
        self.pressed = time.monotonic()

    def key(self, key: str) -> None:
        self.pressed = time.monotonic()
        title, items, position = self.path[-1]
        item = items[position]
        if key in ("up", "down"):
            step = 1 if key == "down" else -1
            self.path[-1] = title, items, (position + step) % len(items)
        elif key in ("left", "del"):
            self.path.pop()
        elif item.children:
            self.path.append((item.label, item.children, 0))
        else:
            item.action()
            if item.closes:
                self.path = []

    def draw(self, frame: Frame) -> None:
        title, items, position = self.path[-1]
        item = items[position]
        count = f"{position + 1}/{len(items)}"
        frame.text(0, 0, title)
        frame.text(0, COLS - len(count), count)
        frame.put(1, 0, [ARROW])
        frame.text(1, 1, item.label)
        if item.children:
            frame.put(1, COLS - 1, [ARROW])
        elif item.value:
            value = item.value()
            frame.text(1, COLS - len(value), value)
