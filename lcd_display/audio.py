"""Audio capture through pw-record."""

import array
import asyncio
import logging
from collections.abc import AsyncIterator

log = logging.getLogger(__name__)


async def record(
    rate: int, block: int, *, output: bool = False, target: str = ""
) -> AsyncIterator[array.array]:
    """Yield blocks of mono samples from the default source.

    With `output`, capture what the default sink is playing instead. If
    recording breaks off, one empty block is yielded before it is retried.
    """
    properties = 'node.name = "lcd-display"'
    if output:
        # dont-move: EasyEffects would otherwise reconnect this to the mic.
        properties += ", stream.capture.sink = true, node.dont-move = true"
    command = ["pw-record", "--raw", "--format", "f32", "--channels", "1"]
    command += ["--rate", str(rate), "--latency", "20ms", "-P", f"{{ {properties} }}"]
    if target:
        command += ["--target", target]
    while True:
        process = await asyncio.create_subprocess_exec(
            *command, "-", stdout=asyncio.subprocess.PIPE
        )
        try:
            while True:
                yield array.array("f", await process.stdout.readexactly(block * 4))
        except asyncio.IncompleteReadError:
            log.warning("pw-record stopped; restarting it")
        finally:
            if process.returncode is None:
                try:
                    process.kill()
                except ProcessLookupError:
                    pass
        await process.wait()
        yield array.array("f")
        await asyncio.sleep(2)
