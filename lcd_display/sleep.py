"""Suspend and resume, as announced by systemd-logind."""

import asyncio
import json
import logging
from collections.abc import Awaitable, Callable
from contextlib import asynccontextmanager

log = logging.getLogger(__name__)


async def _signal() -> bool | None:
    """Wait for the next announcement: True before sleeping, False after."""
    # One at a time, as busctl only passes signals on when it exits.
    process = await asyncio.create_subprocess_exec(
        "busctl", "wait", "--system", "--json=short", "org.freedesktop.login1",
        "/org/freedesktop/login1", "org.freedesktop.login1.Manager", "PrepareForSleep",
        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL,
    )
    try:
        output, _ = await process.communicate()
        return bool(json.loads(output)["data"][0])
    except (ValueError, KeyError, IndexError, TypeError):
        return None
    finally:
        if process.returncode is None:
            process.kill()


@asynccontextmanager
async def _delay():
    """Hold up suspending; logind allows 5 seconds by default."""
    process = await asyncio.create_subprocess_exec(
        "systemd-inhibit", "--what=sleep", "--mode=delay", "--who=lcd-display",
        "--why=Turn off the LCD", "cat",
        stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.DEVNULL,
        stderr=asyncio.subprocess.DEVNULL,
    )
    try:
        yield
    finally:
        process.stdin.close()  # ends cat, and with it the delay
        await process.wait()


async def watch(before: Callable[[], Awaitable], after: Callable[[], Awaitable]) -> None:
    """Call `before` ahead of every suspend, which waits for it, and `after` it."""
    while True:
        async with _delay():
            sleeping = await _signal()
            if sleeping:
                # Listen for the end before allowing the start.
                waking = asyncio.create_task(_signal())
                await before()
        if sleeping:
            await waking
            await after()
        elif sleeping is None:
            log.warning("cannot hear about suspending; trying again in a minute")
            await asyncio.sleep(60)
