"""Host RSS projections excluded from native worker dependency discovery."""


def coordinator_rss_bytes(sys, windows_rss) -> int:
    """Non-PCC conservative projection; never called by native pcc.

    Use the resident high water of the current process image. On Linux,
    getrusage(RUSAGE_SELF).ru_maxrss can retain the parent's pre-exec RSS
    after fork/exec: an otherwise tiny worker then appears as large as its
    compiler or pytest parent. VmHWM in /proc/self/status belongs to the
    current image. The independent tree guard still accounts pre-exec RSS.
    Other hosts and Linux without a readable procfs retain the conservative
    existing projection. No subprocess or third-party sampler is used.
    """
    if sys.platform == "win32":
        return windows_rss(True)
    if sys.platform == "linux":
        try:
            with open("/proc/self/status", "r", encoding="ascii") as stream:
                for line in stream:
                    if line.startswith("VmHWM:"):
                        fields = line.split()
                        if len(fields) == 3 and fields[2] == "kB":
                            value = int(fields[1])
                            if value > 0:
                                return value * 1024
                        break
        except (OSError, ValueError):
            pass
    try:
        import resource
        value = int(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
    except (ImportError, OSError, ValueError, AttributeError):
        return -1
    return value if sys.platform == "darwin" else value * 1024


def windows_rss_bytes(peak: bool) -> int:
    """Host-only Win32 projection of the same working-set API as pcc1."""
    try:
        import ctypes

        class Counters(ctypes.Structure):
            _fields_ = [("cb", ctypes.c_uint32), ("faults", ctypes.c_uint32)] + [
                (name, ctypes.c_size_t) for name in (
                    "peak_working_set", "working_set", "peak_paged", "paged",
                    "peak_nonpaged", "nonpaged", "pagefile", "peak_pagefile",
                )
            ]

        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.GetCurrentProcess.restype = ctypes.c_void_p
        kernel.K32GetProcessMemoryInfo.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint32]
        kernel.K32GetProcessMemoryInfo.restype = ctypes.c_int32
        counters = Counters()
        counters.cb = ctypes.sizeof(counters)
        if not kernel.K32GetProcessMemoryInfo(kernel.GetCurrentProcess(), ctypes.byref(counters), counters.cb):
            return -1
        return int(counters.peak_working_set if peak else counters.working_set)
    except (ImportError, OSError, ValueError, AttributeError):
        return -1
