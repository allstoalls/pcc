"""Stdlib-only Linux/Darwin/Windows process-tree supervisor for qualification runs.

This is a host test driver, not a tool invoked by native pcc. It owns only
children it starts and retains durable output and resource samples.

Native-owner checks classify sampled executable names, not every execution.
Short-lived or renamed tools and in-process libraries need separate execution
evidence and source-route review; an empty denied list is not ownership proof.
"""

from __future__ import annotations

import contextlib
import ctypes
import json
import os
from pathlib import Path
import re
import signal
import subprocess
import sys
import tempfile
import time

from scripts import darwin_libproc


WINDOWS_GUARD_SCHEMA = "pcc.windows-direct-root-guard.v1"
WINDOWS_GUARD_ENV = "PCC_WINDOWS_DIRECT_ROOT_GUARD"


_FORBIDDEN_NATIVE_BASENAMES = {
    "python", "python3", "python3.15", "python.exe", "pythonw.exe",
    "cc", "gcc", "clang", "clang.exe", "cl.exe", "ld", "ld.lld", "link.exe",
    "ar", "ranlib", "make", "make.exe", "codesign",
    "sh", "bash", "zsh", "cmd.exe", "powershell.exe", "pwsh.exe",
    "ls", "rm", "mkdir", "find", "tar", "unzip", "nm", "objdump", "otool",
}
_NATIVE_PYTHON_NAME = re.compile(r"pythonw?(?:[0-9]+(?:\.[0-9]+)*[dmtu]*)?(?:_d)?")
_NATIVE_TOOL_NAME = re.compile(
    # Conventional target prefixes, not arbitrary substring matches. The
    # suffix covers gcc-14, clang++-20 and dotted tool release versions.
    r"(?:[a-z0-9_.]+-)*"
    r"(?:cc|c\+\+|cpp|gcc|g\+\+|clang(?:\+\+|-cl|-cpp)?|cl|cc1(?:plus)?|collect2|"
    r"as|ld(?:\.(?:bfd|gold|lld))?|lld(?:-link)?|link|ar|ranlib|nm|objdump|"
    r"llvm-(?:ar|ranlib|nm|objdump|as|link|mc|objcopy)|llc|opt)"
    r"(?:-[0-9]+(?:\.[0-9]+)*)?"
)


def is_forbidden_native_owner(image):
    """Recognize known host-tool name families in a Linux/Windows sample.

    A non-match is unknown, not an owned-artifact attestation. Normalize both
    path separators so Windows image names also have deterministic host tests.
    Linux /proc can append `` (deleted)`` to an unlinked executable's path.
    """
    name = image.replace("\\", "/").rsplit("/", 1)[-1].lower()
    if name.endswith(" (deleted)"):
        name = name[:-10]
    if name in _FORBIDDEN_NATIVE_BASENAMES:
        return True
    if name.endswith(".exe"):
        name = name[:-4]
    return (name in _FORBIDDEN_NATIVE_BASENAMES
            or _NATIVE_PYTHON_NAME.fullmatch(name) is not None
            or _NATIVE_TOOL_NAME.fullmatch(name) is not None)


def _direct_host_launch(command, environment, *, native):
    argv = list(command)
    child_env = dict(environment)
    if not native and sys.platform == "win32" and sys.implementation.name == "cpython":
        base = str(getattr(sys, "_base_executable", "") or "")
        executable = sys.executable
        if (argv and base and os.path.normcase(base) != os.path.normcase(executable)
                and os.path.normcase(argv[0]) == os.path.normcase(executable)):
            # The same CPython spawn protocol as worker_process_pool: avoid
            # a venv redirector PID while retaining sys.executable, sys.prefix
            # and the original environment's installed dependencies.
            argv = [base, *argv[1:]]
            child_env["__PYVENV_LAUNCHER__"] = executable
    return argv, child_env


def _windows_creation_time(handle):
    """Read the exact FILETIME identity of an already open process."""
    from ctypes import wintypes as w
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    query = kernel.GetProcessTimes
    query.argtypes = [w.HANDLE] + [ctypes.POINTER(w.FILETIME)] * 4
    query.restype = w.BOOL
    values = [w.FILETIME() for _ in range(4)]
    if not query(handle, *(ctypes.byref(value) for value in values)):
        raise ctypes.WinError(ctypes.get_last_error())
    return (values[0].dwHighDateTime << 32) | values[0].dwLowDateTime


def _windows_job_own_cpu_times(kernel, handle, job):
    """Read optional identity and own CPU from the existing RSS handle.

    The PID from the Job snapshot could have exited before OpenProcess; an
    exact handle membership check prevents attributing a reused foreign PID.
    Windows FILETIME creation identity and kernel/user durations are 100 ns
    units. Exit and waited-child time are never aggregated. Optional query
    failure must not change the existing memory/enforcement observations.
    """
    from ctypes import wintypes as w
    try:
        member = w.BOOL()
        if not kernel.IsProcessInJob(handle, job, ctypes.byref(member)) or not member.value:
            return None, None, None
        creation, exit_time, kernel_time, user_time = (w.FILETIME() for _ in range(4))
        if not kernel.GetProcessTimes(handle, ctypes.byref(creation), ctypes.byref(exit_time),
                                      ctypes.byref(kernel_time), ctypes.byref(user_time)):
            return None, None, None
        def filetime(value):
            return (value.dwHighDateTime << 32) | value.dwLowDateTime
        return filetime(creation), filetime(user_time), filetime(kernel_time)
    except Exception:
        return None, None, None


def _publish_windows_root_guard(path, process, limit, deadline):
    # Called after assignment and before resume: the child cannot observe a
    # receipt for a launch that has not entered the actual enforcing Job.
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.GetCurrentProcess.restype = ctypes.c_void_p
    receipt = {
        "schema": WINDOWS_GUARD_SCHEMA,
        "root_pid": process.pid,
        "root_creation_time": _windows_creation_time(int(process._handle)),
        "supervisor_pid": os.getpid(),
        "supervisor_creation_time": _windows_creation_time(kernel.GetCurrentProcess()),
        "cap_bytes": limit,
        "deadline": deadline,
    }
    temporary = str(path) + ".tmp"
    with open(temporary, "w", encoding="utf-8") as stream:
        json.dump(receipt, stream, sort_keys=True)
        stream.write("\n")
    os.replace(temporary, path)


class _ProcessBasicInformation(ctypes.Structure):
    # PROCESS_BASIC_INFORMATION from winternl.h. Use the PID and parent
    # from the same process handle whose working set we just measured.
    _fields_ = [
        ("exit_status", ctypes.c_int32), ("peb", ctypes.c_void_p),
        ("affinity", ctypes.c_size_t), ("priority", ctypes.c_int32),
        ("pid", ctypes.c_size_t), ("parent", ctypes.c_size_t),
    ]


def _windows_parent_pid(kernel, ntdll, handle, job, pid):
    from ctypes import wintypes as w

    member = w.BOOL()
    if not kernel.IsProcessInJob(handle, job, ctypes.byref(member)) or not member.value:
        return None
    info = _ProcessBasicInformation()
    size = ctypes.sizeof(info)
    used = ctypes.c_uint32()
    status = ntdll.NtQueryInformationProcess(
        handle, 0, ctypes.byref(info), size, ctypes.byref(used),
    )
    if status != 0 or used.value != size or info.pid != pid:
        return None
    return info.parent


def _publish_worker_tree(path, sampled_at, budget, root, tree):
    # A disappearing process can invalidate a sample. Let the existing
    # freshness barrier wait for a complete snapshot, never publish a subset.
    if root not in tree or any(rss <= 0 for parent, rss in tree.values()):
        return
    temporary = path.with_suffix(".tmp")
    with temporary.open("w", encoding="utf-8", newline="\n") as stream:
        stream.write(f"pcc.worker-tree-rss.v1\n{sampled_at}\n{budget}\n")
        for pid, (parent, rss) in tree.items():
            stream.write(f"{pid}\t{parent}\t{rss}\n")
    try:
        os.replace(temporary, path)
    except PermissionError as exc:
        # A reader may hold the previous file without FILE_SHARE_DELETE.
        # Retry on the next tick without stalling the enclosing watchdog.
        if getattr(exc, "winerror", None) not in (5, 32):
            raise
        temporary.unlink()


class WindowsJob:
    def __init__(self, limit):
        from ctypes import wintypes as w
        self.kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        self.ntdll = ctypes.WinDLL("ntdll", use_last_error=True)
        class BASIC(ctypes.Structure):
            _fields_ = [("process_time", ctypes.c_int64), ("job_time", ctypes.c_int64),
                        ("flags", w.DWORD), ("min_ws", ctypes.c_size_t), ("max_ws", ctypes.c_size_t),
                        ("active", w.DWORD), ("affinity", ctypes.c_size_t),
                        ("priority", w.DWORD), ("scheduling", w.DWORD)]
        class IO(ctypes.Structure):
            _fields_ = [(name, ctypes.c_uint64) for name in ("read_ops", "write_ops", "other_ops", "read_bytes", "write_bytes", "other_bytes")]
        class EXTENDED(ctypes.Structure):
            _fields_ = [("basic", BASIC), ("io", IO), ("process_memory", ctypes.c_size_t),
                        ("job_memory", ctypes.c_size_t), ("peak_process", ctypes.c_size_t),
                        ("peak_job", ctypes.c_size_t)]
        self.kernel.CreateJobObjectW.restype = w.HANDLE
        self.kernel.CreateJobObjectW.argtypes = [ctypes.c_void_p, w.LPCWSTR]
        self.kernel.SetInformationJobObject.argtypes = [w.HANDLE, ctypes.c_int, ctypes.c_void_p, w.DWORD]
        self.kernel.AssignProcessToJobObject.argtypes = [w.HANDLE, w.HANDLE]
        self.kernel.TerminateJobObject.argtypes = [w.HANDLE, w.UINT]
        self.kernel.QueryInformationJobObject.argtypes = [w.HANDLE, ctypes.c_int, ctypes.c_void_p, w.DWORD, ctypes.c_void_p]
        self.kernel.OpenProcess.argtypes = [w.DWORD, w.BOOL, w.DWORD]
        self.kernel.OpenProcess.restype = w.HANDLE
        self.kernel.CloseHandle.argtypes = [w.HANDLE]
        self.kernel.IsProcessInJob.argtypes = [w.HANDLE, w.HANDLE, ctypes.POINTER(w.BOOL)]
        self.kernel.IsProcessInJob.restype = w.BOOL
        self.kernel.GetProcessTimes.argtypes = [w.HANDLE] + [ctypes.POINTER(w.FILETIME)] * 4
        self.kernel.GetProcessTimes.restype = w.BOOL
        self.ntdll.NtResumeProcess.argtypes = [w.HANDLE]
        self.ntdll.NtQueryInformationProcess.argtypes = [
            w.HANDLE, ctypes.c_int, ctypes.c_void_p, ctypes.c_uint32, ctypes.POINTER(ctypes.c_uint32),
        ]
        self.ntdll.NtQueryInformationProcess.restype = ctypes.c_int32
        self.psapi = ctypes.WinDLL("psapi", use_last_error=True)
        self.psapi.GetProcessMemoryInfo.argtypes = [w.HANDLE, ctypes.c_void_p, w.DWORD]
        self.kernel.QueryFullProcessImageNameW.argtypes = [w.HANDLE, w.DWORD, w.LPWSTR, ctypes.POINTER(w.DWORD)]
        self.handle = self.kernel.CreateJobObjectW(None, None)
        if not self.handle:
            raise ctypes.WinError(ctypes.get_last_error())
        limits = EXTENDED()
        limits.basic.flags = 0x2200  # KILL_ON_JOB_CLOSE | JOB_MEMORY
        limits.job_memory = limit
        try:
            if not self.kernel.SetInformationJobObject(self.handle, 9, ctypes.byref(limits), ctypes.sizeof(limits)):
                raise ctypes.WinError(ctypes.get_last_error())
        except BaseException:
            self.close()
            raise

    def attach(self, process, before_resume=None):
        if not self.kernel.AssignProcessToJobObject(self.handle, int(process._handle)):
            process.kill()
            raise ctypes.WinError(ctypes.get_last_error())
        if before_resume is not None:
            before_resume()
        if self.ntdll.NtResumeProcess(int(process._handle)) < 0:
            self.kill()
            raise RuntimeError("NtResumeProcess failed")

    def sample(self, *, cpu_observations=None, worker_tree=None):
        from ctypes import wintypes as w
        capacity = 4096
        buffer = ctypes.create_string_buffer(8 + capacity * ctypes.sizeof(ctypes.c_size_t))
        if not self.kernel.QueryInformationJobObject(self.handle, 3, buffer, len(buffer), None):
            raise ctypes.WinError(ctypes.get_last_error())
        count = ctypes.c_uint32.from_buffer(buffer, 4).value
        if count > capacity:
            raise RuntimeError("job PID inventory exceeds watchdog capacity")
        class MEMORY(ctypes.Structure):
            _fields_ = [("size", w.DWORD), ("faults", w.DWORD)] + [
                (name, ctypes.c_size_t) for name in ("peak_ws", "working_set", "peak_paged", "paged",
                                                   "peak_nonpaged", "nonpaged", "pagefile", "peak_pagefile")]
        rows = []
        for index in range(count):
            pid = ctypes.c_size_t.from_buffer(buffer, 8 + index * ctypes.sizeof(ctypes.c_size_t)).value
            handle = self.kernel.OpenProcess(0x410, False, pid)
            if not handle:
                continue
            try:
                memory = MEMORY()
                memory.size = ctypes.sizeof(memory)
                if not self.psapi.GetProcessMemoryInfo(handle, ctypes.byref(memory), memory.size):
                    continue
                name = ctypes.create_unicode_buffer(32768)
                length = w.DWORD(len(name))
                self.kernel.QueryFullProcessImageNameW(handle, 0, name, ctypes.byref(length))
                rows.append((pid, memory.working_set, name.value))
                if worker_tree is not None:
                    parent = _windows_parent_pid(self.kernel, self.ntdll, handle, self.handle, pid)
                    if parent is not None:
                        worker_tree[pid] = (parent, memory.working_set)
                if cpu_observations is not None:
                    cpu_observations.append((pid, *_windows_job_own_cpu_times(self.kernel, handle, self.handle)))
            finally:
                self.kernel.CloseHandle(handle)
        if worker_tree is not None and len(worker_tree) != count:
            worker_tree.clear()
        return rows

    def kill(self):
        if self.handle:
            self.kernel.TerminateJobObject(self.handle, 124)

    def close(self):
        if self.handle:
            self.kernel.CloseHandle(self.handle)
            self.handle = None


def _own_cpu_ticks(stat_fields):
    """Optional own-process fields; never include waited-child CPU twice."""
    try:
        user, system = int(stat_fields[11]), int(stat_fields[12])
        if user >= 0 and system >= 0:
            return user, system
    except (IndexError, TypeError, ValueError):
        pass
    return None, None


def _stage1_observation(environment, platform):
    """Bounded supplied-environment claims, not a host-capacity query."""
    image = {}
    for name in ("RUNNER_OS", "RUNNER_ARCH", "ImageOS", "ImageVersion",
                 "PCC_PY_FRONTEND_JOBS", "PCC_SELF_BACKEND_JOBS"):
        value = environment.get(name)
        valid = (type(value) is str and 0 < len(value) <= 128
                 and all(character.isascii() and
                         (character.isalnum() or character in "._+-")
                         for character in value))
        image[name] = {"value": value if valid else None,
                       "status": "supplied_environment" if valid else "unavailable"}
    linux = platform.startswith("linux")
    windows = platform == "win32"
    tick_frequency = None
    tick_frequency_source = None
    if windows:
        tick_frequency = 10_000_000
        tick_frequency_source = "Windows FILETIME (100 ns)"
    if linux:
        try:
            value = os.sysconf("SC_CLK_TCK")
            if type(value) is int and value > 0:
                tick_frequency = value
                tick_frequency_source = "os.sysconf(SC_CLK_TCK)"
        except Exception:
            # Optional unit metadata cannot become an admission requirement.
            pass
    return {
        "schema": "pcc.stage1-cpu-observation.v1",
        "cpu_status": "sampled" if linux or windows else "unavailable",
        "cpu_source": ("same_linux_proc_stat_read" if linux else
                       "same_windows_job_process_handle_GetProcessTimes" if windows else None),
        "unavailable_reason": None if linux or windows else "recurring_observer_does_not_read_cpu_time",
        "cpu_columns": (["pid", "creation_filetime_100ns", "own_user_100ns", "own_kernel_100ns"]
                        if windows else ["pid", "start_time_ticks", "own_user_ticks", "own_system_ticks"]),
        "cpu_unit": "filetime_100ns" if windows else "clock_ticks",
        "ticks_per_second": tick_frequency,
        "tick_frequency_source": tick_frequency_source,
        "tick_frequency_status": "available" if tick_frequency is not None else "unavailable",
        "null_cpu_fields": "unavailable_or_malformed_own_cpu_fields",
        "coverage": "sampled_owned_processes_only_not_complete_tree_cpu",
        "effective_cpu_quota": None,
        "affinity_cpu_count": None,
        "capacity_status": "unavailable_not_observed",
        "runner_environment": image,
    }


def _owned_pids(root, known, records):
    """Descendants of root whose recorded start identity still matches.

    ``records`` maps pid -> (parent pid, rss, start identity). A pid seen
    earlier with a different start is a reused pid and is not owned.
    """
    owned = {pid for pid, start in known.items() if pid in records and records[pid][2] == start}
    if root in records and (root not in known or records[root][2] == known[root]):
        owned.add(root)
    changed = True
    while changed:
        changed = False
        for pid, (parent, rss, start) in records.items():
            if parent in owned and pid not in owned:
                owned.add(pid)
                changed = True
    for pid in owned:
        known[pid] = records[pid][2]
    return owned


def darwin_sample(root, known):
    """One libproc snapshot of the owned tree: (pid, resident bytes, executable)."""
    records = {}
    for pid in darwin_libproc.all_pids():
        info = darwin_libproc.bsd_info(pid)
        if info is not None:
            records[pid] = (info.ppid, 0, info.start_sec * 1_000_000 + info.start_usec)
    rows = []
    for pid in _owned_pids(root, known, records):
        task = darwin_libproc.task_info(pid)
        if task is None:
            # Exited between the inventory and this read.
            continue
        rows.append((pid, task.resident_size, darwin_libproc.executable_path(pid)))
    return rows


def _tree_sample(root, known, *, cpu_observations=None):
    """Sample the owned POSIX tree with this host's kernel interface."""
    if sys.platform == "darwin":
        if cpu_observations is not None:
            # _stage1_observation reports Darwin CPU as unavailable.
            raise RuntimeError("Darwin process-tree CPU time is not sampled")
        return darwin_sample(root, known)
    if not sys.platform.startswith("linux"):
        raise RuntimeError("no process-tree sampler for " + sys.platform)
    return linux_sample(root, known, cpu_observations=cpu_observations)


def linux_sample(root, known, *, cpu_observations=None):
    records = {}
    cpu_records = {} if cpu_observations is not None else None
    for entry in Path("/proc").iterdir():
        if not entry.name.isdigit():
            continue
        try:
            fields = {}
            for line in (entry / "status").read_text().splitlines():
                key, _, value = line.partition(":")
                fields[key] = value.strip()
            stat_fields = (entry / "stat").read_text().rsplit(")", 1)[1].split()
            start = stat_fields[19]
            records[int(entry.name)] = (int(fields["PPid"]), int(fields.get("VmRSS", "0").split()[0]) * 1024, start)
        except (OSError, KeyError, ValueError):
            continue
        # Keep optional parsing outside the enforcing RSS/identity try block:
        # malformed CPU fields must not discard an otherwise valid process.
        if cpu_records is not None:
            cpu_records[int(entry.name)] = _own_cpu_ticks(stat_fields)
    owned = _owned_pids(root, known, records)
    rows = []
    for pid in owned & set(records):
        try:
            executable = os.readlink(f"/proc/{pid}/exe")
        except OSError:
            executable = ""
        rows.append((pid, records[pid][1], executable))
        if cpu_observations is not None:
            cpu_observations.append((pid, records[pid][2], *cpu_records[pid]))
    return rows


def run(command, *, cwd, env, log_path, timeout, rss_limit, native=False, cancel=None,
        observe_stage1=False, observe_stage2_launch=None, publish_worker_tree=False):
    log_path = Path(log_path)
    log_path.parent.mkdir(parents=True, exist_ok=True)
    started = time.monotonic()
    if cancel is not None and cancel.is_set():
        raise RuntimeError("qualification cancelled after a peer failure")
    child_env = dict(env)
    # Never inherit evidence for a different guard or a POSIX invocation.
    child_env.pop(WINDOWS_GUARD_ENV, None)
    guard_path = log_path.with_suffix(".windows-job.json")
    if os.name == "nt":
        child_env[WINDOWS_GUARD_ENV] = str(guard_path.absolute())
        if publish_worker_tree:
            if not native or child_env.get("PCC_WORKER_TREE_BUDGET_BYTES") != str(rss_limit):
                raise ValueError("native worker tree must match the enclosing Windows Job budget")
    launch_command, child_env = _direct_host_launch(command, child_env, native=native)
    observation = _stage1_observation(child_env, sys.platform) if observe_stage1 and not native else None
    observation_written = False
    known = {}
    peak = 0
    # The live scheduler snapshot belongs to this Job only. Keep the
    # resource log and guard receipt as the durable evidence for this stage.
    with (
        log_path.open("wb") as log,
        log_path.with_suffix(".resources.jsonl").open("w") as samples,
        (tempfile.TemporaryDirectory(prefix="pcc-worker-")
         if os.name == "nt" and publish_worker_tree else contextlib.nullcontext()) as state_dir,
    ):
        worker_state = None
        if state_dir is not None:
            worker_state = Path(state_dir).absolute() / "tree.tsv"
            child_env["PCC_WORKER_TREE_STATE_PATH"] = str(worker_state)
        # Acquire the Job only after all pure preparation/file opens. Popen
        # failures must close it too; no suspended child may escape cleanup.
        job = WindowsJob(rss_limit) if os.name == "nt" else None
        process = None
        try:
            process = subprocess.Popen(launch_command, cwd=cwd, env=child_env, stdout=log, stderr=subprocess.STDOUT,
                                       creationflags=0x204 if job else 0,
                                       start_new_session=job is None)
            if observe_stage2_launch is not None:
                try:
                    observe_stage2_launch(process.pid, launch_command)
                except Exception:
                    # Optional ownership evidence cannot replace the actual
                    # process launch, guard or eventual ordinary result.
                    pass
            if job:
                job.attach(process, before_resume=lambda: _publish_windows_root_guard(
                    guard_path, process, rss_limit, started + timeout,
                ))
            while process.poll() is None:
                if cancel is not None and cancel.is_set():
                    raise RuntimeError("qualification cancelled after a peer failure")
                cpu_rows = [] if observation is not None and observation["cpu_status"] == "sampled" else None
                if worker_state is not None:
                    sampled_at = time.monotonic()
                    tree = {}
                    rows = job.sample(worker_tree=tree)
                elif cpu_rows is None:
                    rows = job.sample() if job else _tree_sample(process.pid, known)
                elif job:
                    rows = job.sample(cpu_observations=cpu_rows)
                else:
                    rows = _tree_sample(process.pid, known, cpu_observations=cpu_rows)
                rss = sum(row[1] for row in rows)
                peak = max(peak, rss)
                sample = {"elapsed": time.monotonic() - started, "rss": rss, "processes": rows}
                if observation is not None:
                    sample["cpu_time"] = cpu_rows
                    if not observation_written:
                        sample["stage1_observation"] = observation
                        observation_written = True
                samples.write(json.dumps(sample) + "\n")
                samples.flush()
                if native:
                    denied = [row[2] for row in rows if is_forbidden_native_owner(row[2])]
                    if denied:
                        raise RuntimeError("native stage invoked external execution owners: " + repr(denied))
                if rss > rss_limit:
                    raise RuntimeError("process-tree RSS cap exceeded")
                if time.monotonic() - started > timeout:
                    raise TimeoutError("stage deadline exceeded")
                if worker_state is not None:
                    _publish_worker_tree(worker_state, sampled_at, rss_limit, process.pid, tree)
                time.sleep(0.2)
            if process.returncode:
                error = subprocess.CalledProcessError(process.returncode, command)
                # A test report shows the exception, not the log file.
                error.add_note(log_path.read_bytes()[-3000:].decode("utf-8", "replace"))
                raise error
        finally:
            try:
                if job:
                    try:
                        job.kill()
                    finally:
                        job.close()
                elif process is not None:
                    live_owned = _tree_sample(process.pid, known)
                    for pid, _rss, _image in live_owned:
                        try:
                            os.kill(pid, signal.SIGKILL)
                        except ProcessLookupError:
                            pass
                    if process.poll() is None:
                        try:
                            os.killpg(process.pid, signal.SIGKILL)
                        except (ProcessLookupError, PermissionError):
                            # macOS refuses a group whose processes have all
                            # ended; the wait below reports one that has not.
                            pass
            finally:
                if process is not None:
                    process.wait(timeout=10)
    result = {"seconds": time.monotonic() - started, "peak_tree_rss": peak,
              "log": str(log_path), "command": list(command), "launched_command": launch_command}
    if observation is not None:
        result["stage1_observation"] = observation
    return result
