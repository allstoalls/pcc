"""Account for background CPU across a complete, synchronous benchmark.

Read whole-host counters outside the timed region and subtract the driver
and its reaped children. Each window must start before the workers launch
and end after they exit. Persistent servers need separate PID accounting.
"""
from __future__ import annotations

import functools
import os
from pathlib import Path
import sys
import time


@functools.cache
def _mach_host():
    import ctypes

    system = ctypes.CDLL(None)
    system.mach_host_self.restype = ctypes.c_uint
    return system, system.mach_host_self()


def _cpu_ticks():
    if sys.platform == "darwin":
        import ctypes

        system, host = _mach_host()
        # host_statistics can return cached ticks across adjacent runs.
        # PROCESSOR_CPU_LOAD_INFO supplies user, system, idle and nice per CPU.
        cpus = ctypes.c_uint()
        count = ctypes.c_uint()
        info = ctypes.POINTER(ctypes.c_uint)()
        if system.host_processor_info(host, 2, ctypes.byref(cpus), ctypes.byref(info),
                                      ctypes.byref(count)):
            raise OSError("host_processor_info failed")
        try:
            if not cpus.value or count.value != 4 * cpus.value:
                raise ValueError("unexpected processor counter layout")
            ticks = info[:count.value]
            return sum(ticks) - sum(ticks[2::4]), sum(ticks)
        finally:
            task = ctypes.c_uint.in_dll(system, "mach_task_self_").value
            size = ctypes.c_size_t(count.value * ctypes.sizeof(ctypes.c_uint))
            if system.vm_deallocate(task, ctypes.cast(info, ctypes.c_void_p), size):
                raise OSError("could not release processor counters")
    if sys.platform.startswith("linux"):
        with Path("/proc/stat").open() as stream:
            fields = stream.readline().split()
        if len(fields) < 9 or fields[0] != "cpu":
            raise ValueError("missing aggregate CPU counters")
        # guest and guest_nice are already included in user and nice.
        ticks = list(map(int, fields[1:9]))
        return sum(ticks) - ticks[3] - ticks[4], sum(ticks)
    raise OSError("unsupported host CPU counters")


def sample():
    try:
        import resource

        busy, total = _cpu_ticks()
        used = 0.0
        for kind in (resource.RUSAGE_SELF, resource.RUSAGE_CHILDREN):
            usage = resource.getrusage(kind)
            used += usage.ru_utime + usage.ru_stime
        return time.monotonic(), busy, total, used
    except (ImportError, OSError, AttributeError, ValueError):
        return None


def window(before, after, cores):
    if before is not None and after is not None and cores:
        elapsed, busy, total, used = (b - a for a, b in zip(before, after))
        if elapsed >= 0.1 and 0 <= busy <= total and total > 0 and used >= 0:
            active = busy / total * cores
            own = used / elapsed
            return {"seconds": elapsed, "busy_cores": active, "benchmark_cores": own,
                    "background_percent": max(0.0, active - own) * 100 / cores}
    return {"background_percent": None}


class HostLoad:
    """Keep every observation. One busy or missing window marks the series."""

    def __init__(self, limit=20.0):
        if not 0 <= limit <= 100:
            raise ValueError("background CPU limit must be between 0 and 100 percent")
        self.limit = limit
        self.cores = os.cpu_count()
        self.windows = []

    def start(self):
        before = sample()
        time.sleep(1)
        self.record(before, "before")

    def record(self, before, label):
        self.windows.append(dict(window(before, sample(), self.cores), case=label))

    def report(self):
        values = [w["background_percent"] for w in self.windows]
        known = [v for v in values if v is not None]
        peak = max(known, default=None)
        status = "ok"
        if peak is not None and peak > self.limit:
            status = "busy"
        elif len(known) != len(values) or len(values) < 2:
            status = "unknown"
        return {"status": status, "logical_cpus": self.cores,
                "max_background_percent": peak, "limit_percent": self.limit,
                "windows": self.windows}
