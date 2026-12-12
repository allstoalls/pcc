"""Darwin libproc process reads shared by PCC's process-tree tools.

Stdlib-only. Structure layouts follow the public Darwin ABI in
https://github.com/apple-oss-distributions/xnu/blob/main/bsd/sys/proc_info.h
Every read is one kernel call on one pid; a short result (exited process,
permission denied, reused pid) is reported as None, never as zeros.
"""

from __future__ import annotations

import ctypes

PROC_PIDTBSDINFO = 3
PROC_PIDTASKINFO = 4
PROC_PIDPATHINFO_MAXSIZE = 4096


class BsdInfo(ctypes.Structure):
    """struct proc_bsdinfo, including both kernel start-time fields."""

    _fields_ = [
        (name, ctypes.c_uint32)
        for name in (
            "flags", "status", "xstatus", "pid", "ppid", "uid", "gid",
            "ruid", "rgid", "svuid", "svgid", "reserved",
        )
    ] + [
        ("comm", ctypes.c_char * 16),
        ("name", ctypes.c_char * 32),
        ("nfiles", ctypes.c_uint32),
        ("pgid", ctypes.c_uint32),
        ("jobc", ctypes.c_uint32),
        ("ttydev", ctypes.c_uint32),
        ("ttypgid", ctypes.c_uint32),
        ("nice", ctypes.c_int32),
        ("start_sec", ctypes.c_uint64),
        ("start_usec", ctypes.c_uint64),
    ]


class TaskInfo(ctypes.Structure):
    """struct proc_taskinfo. CPU totals are Mach absolute-time units."""

    _fields_ = [
        (name, ctypes.c_uint64)
        for name in (
            "virtual_size", "resident_size", "total_user", "total_system",
            "threads_user", "threads_system",
        )
    ] + [
        (name, ctypes.c_int32)
        for name in (
            "policy", "faults", "pageins", "cow_faults", "messages_sent",
            "messages_received", "syscalls_mach", "syscalls_unix", "csw",
            "threadnum", "numrunning", "priority",
        )
    ]


_LIBPROC = None
_PROC_PIDINFO = None


def _library():
    global _LIBPROC
    if _LIBPROC is None:
        library = ctypes.CDLL("/usr/lib/libproc.dylib")
        library.proc_listallpids.argtypes = [ctypes.c_void_p, ctypes.c_int]
        library.proc_listallpids.restype = ctypes.c_int
        library.proc_pidpath.argtypes = [
            ctypes.c_int, ctypes.c_void_p, ctypes.c_uint32,
        ]
        library.proc_pidpath.restype = ctypes.c_int
        _LIBPROC = library
    return _LIBPROC


def _pidinfo():
    global _PROC_PIDINFO
    if _PROC_PIDINFO is None:
        function = _library().proc_pidinfo
        function.argtypes = [
            ctypes.c_int, ctypes.c_int, ctypes.c_uint64,
            ctypes.c_void_p, ctypes.c_int,
        ]
        function.restype = ctypes.c_int
        _PROC_PIDINFO = function
    return _PROC_PIDINFO


def bsd_info(pid: int) -> BsdInfo | None:
    info = BsdInfo()
    size = ctypes.sizeof(info)
    if _pidinfo()(pid, PROC_PIDTBSDINFO, 0, ctypes.byref(info), size) != size:
        return None
    return info if info.pid == pid else None


def task_info(pid: int) -> TaskInfo | None:
    info = TaskInfo()
    size = ctypes.sizeof(info)
    if _pidinfo()(pid, PROC_PIDTASKINFO, 0, ctypes.byref(info), size) != size:
        return None
    return info


def all_pids() -> list[int]:
    """Every live pid; the buffer is re-sized until the kernel list fits."""
    library = _library()
    capacity = max(256, library.proc_listallpids(None, 0) + 64)
    while True:
        buffer = (ctypes.c_int * capacity)()
        count = library.proc_listallpids(buffer, ctypes.sizeof(buffer))
        if count < 0:
            raise OSError("proc_listallpids failed")
        if count < capacity:
            return [pid for pid in buffer[:count] if pid > 0]
        capacity *= 2


def executable_path(pid: int) -> str:
    buffer = ctypes.create_string_buffer(PROC_PIDPATHINFO_MAXSIZE)
    length = _library().proc_pidpath(pid, buffer, PROC_PIDPATHINFO_MAXSIZE)
    if length <= 0:
        return ""
    return buffer.raw[:length].decode("utf-8", "surrogateescape")
