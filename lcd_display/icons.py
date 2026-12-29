"""Icons, drawn as text files.

`#` is a lit pixel and anything else is dark. Characters are 5x8 pixels, so an
icon is a multiple of 5 wide and 8 or 16 tall.
"""

import os
from functools import cache
from pathlib import Path

Glyph = bytes  # 8 rows of 5 pixels, leftmost pixel is bit 4
Icon = list[list[int | Glyph]]  # rows of cells

BUILTIN = Path(__file__).parent / "icons"
USER = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "lcd-display/icons"


def parse(art: str) -> Icon:
    lines = art.splitlines()
    width = max(map(len, lines), default=0)
    if len(lines) not in (8, 16) or width % 5 or not width:
        raise ValueError(f"icon is {width}x{len(lines)}, need a multiple of 5 by 8 or 16")
    pixels = [line.ljust(width) for line in lines]
    icon: Icon = []
    for top in range(0, len(lines), 8):
        row: list[int | Glyph] = []
        for left in range(0, width, 5):
            glyph = bytes(
                sum((ch == "#") << (4 - i) for i, ch in enumerate(line[left : left + 5]))
                for line in pixels[top : top + 8]
            )
            row.append(glyph if any(glyph) else 0x20)
        icon.append(row)
    return icon


@cache
def load(name: str) -> Icon:
    """An icon by name; files in ~/.config/lcd-display/icons come first."""
    if "/" in name:
        raise ValueError(f"bad icon name {name!r}")
    for directory in (USER, BUILTIN):
        path = directory / f"{name}.txt"
        if path.is_file():
            try:
                return parse(path.read_text())
            except ValueError as e:
                raise ValueError(f"{path}: {e}") from e
    raise ValueError(f"no icon named {name!r}")
