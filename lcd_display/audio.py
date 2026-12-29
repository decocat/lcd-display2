"""Audio capture and volumes, through PipeWire's command line tools."""

import array
import asyncio
import logging
from collections.abc import AsyncIterator
from dataclasses import dataclass

log = logging.getLogger(__name__)


def _kill(process: asyncio.subprocess.Process) -> None:
    if process.returncode is None:
        try:
            process.kill()
        except ProcessLookupError:
            pass


async def record(
    rate: int, block: int, *, output: bool = False, target: str = ""
) -> AsyncIterator[array.array]:
    """Yield blocks of mono samples from the default source.

    With `output`, capture what the default sink is playing instead. If
    recording breaks off, one empty block is yielded before it is retried.
    """
    # restore-props: WirePlumber would otherwise apply the volume last given to
    # any pw-record stream, and the levels would be off by that much.
    properties = 'node.name = "lcd-display", state.restore-props = false'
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
            _kill(process)
        await process.wait()
        yield array.array("f")
        await asyncio.sleep(2)


SINK, SOURCE = "@DEFAULT_SINK@", "@DEFAULT_SOURCE@"


@dataclass(frozen=True)
class Volume:
    level: float  # 1 is 100%
    muted: bool


async def _volume(node: str) -> Volume | None:
    process = await asyncio.create_subprocess_exec(
        "wpctl", "get-volume", node,
        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL,
    )
    output, _ = await process.communicate()
    try:
        return Volume(float(output.split()[1]), b"MUTED" in output)
    except (IndexError, ValueError):
        return None  # there is no such device right now


async def volumes(node: str) -> AsyncIterator[Volume]:
    """Yield the volume of SINK or SOURCE, now and after changes.

    PipeWire's monitor only tells when to look, as finding the default device
    and its state in there would take a lot more code than asking wpctl.
    """
    while True:
        process = await asyncio.create_subprocess_exec(
            "pw-dump", "--monitor", "--no-colors",
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL,
        )
        try:
            if volume := await _volume(node):
                yield volume
            tail = b""
            while data := await process.stdout.read(1 << 16):
                data = tail + data
                tail = data[-32:]  # a word can be split between two reads
                if b'"mute"' in data or b'"default.audio.' in data:
                    tail = b""
                    if volume := await _volume(node):
                        yield volume
        finally:
            _kill(process)
        await process.wait()
        await asyncio.sleep(2)
