"""Run a program and read its peak resident memory on every platform."""

import os
import subprocess
import sys
import tempfile
from pathlib import Path

# Linux counts the memory of the process that called exec in the program's own
# peak, so a small process starts the program instead of the test runner.
_LAUNCHER = """
import os, sys
report, command = sys.argv[1], sys.argv[2:]
process = os.posix_spawn(command[0], command, os.environ)
_pid, status, usage = os.wait4(process, 0)
with open(report, "w") as stream:
    stream.write(str(usage.ru_maxrss * (1 if sys.platform == "darwin" else 1024)))
code = os.waitstatus_to_exitcode(status)
os._exit(code if code >= 0 else 128 - code)
"""


def _windows_peak_bytes(process):
    import ctypes
    from ctypes import wintypes

    class Counters(ctypes.Structure):
        _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD),
                    ("PeakWorkingSetSize", ctypes.c_size_t),
                    *((name, ctypes.c_size_t) for name in (
                        "WorkingSetSize", "QuotaPeakPagedPoolUsage", "QuotaPagedPoolUsage",
                        "QuotaPeakNonPagedPoolUsage", "QuotaNonPagedPoolUsage",
                        "PagefileUsage", "PeakPagefileUsage"))]

    read = ctypes.WinDLL("kernel32", use_last_error=True).K32GetProcessMemoryInfo
    read.argtypes = [wintypes.HANDLE, ctypes.POINTER(Counters), wintypes.DWORD]
    counters = Counters(cb=ctypes.sizeof(Counters))
    if not read(int(process._handle), ctypes.byref(counters), counters.cb):
        raise ctypes.WinError(ctypes.get_last_error())
    return counters.PeakWorkingSetSize


def run_with_peak_memory(executable, *, timeout, env=None):
    """Return the finished program and its peak resident memory in bytes."""
    command = [str(executable)]
    if os.name == "nt":
        with subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=env) as process:
            try:
                stdout, stderr = process.communicate(timeout=timeout)
            except BaseException:
                process.kill()
                raise
            peak = _windows_peak_bytes(process)
        return subprocess.CompletedProcess(command, process.returncode, stdout, stderr), peak
    with tempfile.TemporaryDirectory(prefix="pcc-peak-memory-") as directory:
        report = Path(directory) / "peak"
        done = subprocess.run([sys.executable, "-I", "-S", "-c", _LAUNCHER, str(report), *command],
                              capture_output=True, text=True, timeout=timeout, env=env)
        return (subprocess.CompletedProcess(command, done.returncode, done.stdout, done.stderr),
                int(report.read_text()))
