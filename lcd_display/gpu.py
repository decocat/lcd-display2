"""NVIDIA GPU use, from the driver's own library (NVML)."""

import ctypes
from ctypes import byref, c_uint, c_ulonglong, c_void_p
from dataclasses import dataclass

# The second is where NixOS keeps it.
LIBRARIES = "libnvidia-ml.so.1", "/run/opengl-driver/lib/libnvidia-ml.so.1"


class _Utilization(ctypes.Structure):
    _fields_ = [("gpu", c_uint), ("memory", c_uint)]


class _Memory(ctypes.Structure):  # nvmlMemory_v2_t; the first version counts
    # memory reserved by the driver as used
    _fields_ = [("version", c_uint)] + [
        (name, c_ulonglong) for name in ("total", "reserved", "free", "used")
    ]


@dataclass
class Usage:
    percent: float
    temperature: float
    memory: float  # percent


class Gpu:
    """The first GPU. Raises OSError if there is none."""

    def __init__(self) -> None:
        for name in LIBRARIES:
            try:
                self.nvml = ctypes.CDLL(name)
                break
            except OSError:
                continue
        else:
            raise OSError("no NVIDIA driver")
        self.device = c_void_p()
        self._call("nvmlInit_v2")
        self._call("nvmlDeviceGetHandleByIndex_v2", c_uint(0), byref(self.device))

    def _call(self, name: str, *arguments) -> None:
        if error := getattr(self.nvml, name)(*arguments):
            raise OSError(f"{name}: error {error}")

    def read(self) -> Usage:
        utilization, temperature = _Utilization(), c_uint()
        memory = _Memory(version=ctypes.sizeof(_Memory) | 2 << 24)
        self._call("nvmlDeviceGetUtilizationRates", self.device, byref(utilization))
        self._call("nvmlDeviceGetTemperature", self.device, c_uint(0), byref(temperature))
        self._call("nvmlDeviceGetMemoryInfo_v2", self.device, byref(memory))
        return Usage(utilization.gpu, temperature.value, 100 * memory.used / memory.total)
