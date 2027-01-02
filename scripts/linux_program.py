"""Count or sample one ordinary Linux program without perf, `time -l` or sample(1).

    count   run it and write its times, its peak RSS and, where the processor
            counts them, its retired instructions and cycles
    sample  write the call stack of every millisecond of its own CPU time
    fold    name the functions of a sample, for `pcc_flamegraph.py report`

To be counted or sampled, a program starts as the child of this file. It
waits until its kernel events exist. They begin with its exec, so no start-up
is missed. Linux keeps the largest RSS across an exec: a peak below the 12 MB
of this interpreter is not visible.

Most virtual machines have no hardware counter. `simulated` counts the same
instructions there, about thirty times slower and the same on every launch.
"""
from __future__ import annotations

import argparse
import bisect
import collections
from contextlib import ExitStack
import errno
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import signal
import struct
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
if __package__ in (None, ""):
    sys.path.insert(0, str(ROOT))

from scripts import pcc_perf_linux as events

SAMPLES = "pcc.linux-sample.v1"
FUNCTIONS = "pcc.owned-elf-function-map.v1"
FUNCTIONS_SUFFIX = ".functions.jsonl"
PERIOD_NS = 1_000_000
HARDWARE = {"instructions": 1, "cycles": 0}
# The event does not exist here, or this user must not open it.
NO_COUNTER = {errno.ENOENT, errno.ENODEV, errno.EOPNOTSUPP, errno.EACCES, errno.EPERM}


def command(mode, path):
    """The words in front of a program, as with `/usr/bin/time -lp -o PATH`."""
    return [sys.executable, "-I", "-S", "-B", str(Path(__file__).resolve()), mode, "-o", str(path), "--"]


def _start(argv):
    """Fork here, because the kernel events need the process before its exec."""
    # The interpreter may have added a locale to os.environ. The program gets
    # exactly what its caller passed.
    entries = Path("/proc/self/environ").read_bytes().split(b"\0")
    env = dict(entry.split(b"=", 1) for entry in entries if b"=" in entry)
    gate, release = os.pipe()
    pid = os.fork()
    if pid == 0:
        try:
            os.close(release)
            if os.read(gate, 1):
                for ignored in (signal.SIGPIPE, signal.SIGXFSZ):  # by this interpreter, not by the caller
                    signal.signal(ignored, signal.SIG_DFL)
                os.execve(argv[0], argv, env)
        except OSError as error:
            os.write(2, f"{argv[0]}: {error.strerror}\n".encode())
        finally:
            os._exit(127)
    os.close(gate)
    return pid, release


def _release(gate):
    os.write(gate, b"g")
    os.close(gate)


def _counters(pid, held):
    """One event for each hardware count, or none at all."""
    result = {}
    for name, number in HARDWARE.items():
        attributes = events.program_attributes(events.PERF_TYPE_HARDWARE, number)
        try:
            result[name] = events.open_event(attributes, pid)
        except OSError as error:
            if error.errno not in NO_COUNTER:
                raise
            return {}
        held.callback(os.close, result[name])
    return result


def has_counter():
    with ExitStack() as held:
        return bool(_counters(0, held))


def count(argv, path):
    with ExitStack() as held:
        pid, gate = _start(argv)
        counters = _counters(pid, held)
        start = time.perf_counter_ns()
        _release(gate)
        _, status, usage = os.wait4(pid, 0)
        elapsed = time.perf_counter_ns() - start
        counts = {name: events.read_count(fd) for name, fd in counters.items()} if status == 0 else {}
    path.write_text(json.dumps(dict(
        elapsed_ns=elapsed, wall_s=elapsed / 1e9, user_s=usage.ru_utime, system_s=usage.ru_stime, cpu_s=usage.ru_utime + usage.ru_stime,
        max_rss_bytes=usage.ru_maxrss * 1024, **counts)) + "\n")
    return status


def _clock():
    return events.program_attributes(
        events.PERF_TYPE_SOFTWARE, events.PERF_COUNT_SW_CPU_CLOCK, period=PERIOD_NS)


def check_sampling():
    try:
        os.close(events.open_event(_clock(), 0))
    except OSError as error:
        raise ValueError(f"the kernel refuses to sample a program ({error.strerror}). "
                         "It needs Linux 6.0 and kernel.perf_event_paranoid at 2 or lower") from error


def sample(argv, path):
    """Interrupt the program and its threads. Its child processes only get counted."""
    stacks, foreign = collections.Counter(), 0
    with ExitStack() as held:
        pid, gate = _start(argv)
        # Threads share a ring only on the same processor.
        rings = [held.enter_context(events.program_ring(_clock(), pid, cpu))
                 for cpu in sorted(os.sched_getaffinity(0))]
        _release(gate)
        status = None
        while status is None:
            finished, code = os.waitpid(pid, os.WNOHANG)
            if finished:
                status = code
            else:
                time.sleep(0.02)
            for _, mapping in rings:
                for owner, stack in events.drain_stacks(mapping):
                    if owner == pid:
                        stacks[stack] += 1
                    else:
                        foreign += 1
        clock = sum(events.read_clock(fd) for fd, _ in rings)
    head = dict(schema=SAMPLES, pid=pid, period_ns=PERIOD_NS, clock_ns=clock,
                samples=sum(stacks.values()), other_processes=foreign)
    rows = sorted((";".join(f"{pc:x}" for pc in reversed(stack)), n) for stack, n in stacks.items())
    path.write_text(json.dumps(head) + "\n" + "".join(f"{stack} {n}\n" for stack, n in rows))
    return status


def read_functions(image):
    """The map that pcc wrote beside this image (PCC_OWNED_ELF_FUNCTION_MAP_FOR)."""
    path = image.with_name(image.name + FUNCTIONS_SUFFIX)
    with image.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    with path.open(encoding="utf-8") as stream:
        head = json.loads(stream.readline())
        if head["schema"] != FUNCTIONS or head["image_sha256"] != digest:
            raise ValueError(f"{path} is no function map of this image")
        rows = [(row["start"], row["end"], row["name"]) for row in map(json.loads, stream)]
    if not rows or len(rows) != head["function_count"]:
        raise ValueError(f"incomplete function map {path}")
    return sorted(rows)


def fold(text, functions):
    """The process, and its stacks from the outermost caller to the running function."""
    lines = text.splitlines()
    head = json.loads(lines[0])
    starts = [row[0] for row in functions]

    def name(pc):
        index = bisect.bisect_right(starts, pc) - 1
        if index >= 0 and pc < functions[index][1]:
            return functions[index][2]
        return "[outside the program]"

    folded = collections.Counter()
    for line in lines[1:]:
        stack, _, weight = line.rpartition(" ")
        *callers, running = (int(pc, 16) for pc in stack.split(";"))
        # A return address can be the first byte after the calling function.
        folded[";".join([*(name(pc - 1) for pc in callers), name(running)])] += int(weight)
    if head["schema"] != SAMPLES or sum(folded.values()) != head["samples"]:
        raise ValueError("incomplete sample")
    # The clock also runs in the kernel, where nothing interrupts the program.
    kernel = head["clock_ns"] // head["period_ns"] - head["samples"] - head["other_processes"]
    if kernel > 0:
        folded["[kernel]"] = kernel
    return head["pid"], folded


def simulated(argv, env, cwd, log, timeout):
    """Run the program in Cachegrind. Returns its instructions and its output."""
    run = subprocess.run(
        [valgrind(), "--tool=cachegrind", "--cache-sim=no", "--cachegrind-out-file=/dev/null",
         "--trace-children=no", "--log-file=" + str(log), *argv],
        env=env, cwd=cwd, capture_output=True, text=True, timeout=timeout, stdin=subprocess.DEVNULL)
    if run.returncode:
        raise RuntimeError(f"{argv[0]} exited {run.returncode} in Cachegrind: {run.stderr[-600:]}")
    found = re.findall(r"^==\d+== I\s+refs:\s+([0-9,]+)\s*$", log.read_text(errors="replace"), re.MULTILINE)
    if len(found) != 1:
        raise ValueError(f"expected one instruction count in {log}")
    return int(found[0].replace(",", "")), (run.stdout, run.stderr)


def valgrind():
    path = shutil.which("valgrind")
    if path is None:
        raise OSError("this processor has no instruction counter for us and valgrind is not installed")
    return path


def simulator():
    """Counts of two simulator versions are two different counters."""
    version = subprocess.run([valgrind(), "--version"], check=True, capture_output=True, text=True, timeout=30)
    return version.stdout.strip().replace("valgrind", "cachegrind")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    modes = parser.add_subparsers(dest="mode", required=True)
    for name in ("count", "sample"):
        mode = modes.add_parser(name)
        mode.add_argument("-o", dest="path", type=Path, required=True)
        mode.add_argument("program", nargs="+")
    mode = modes.add_parser("fold")
    mode.add_argument("path", type=Path)
    mode.add_argument("image", type=Path, help="the sampled program, with its function map beside it")
    args = parser.parse_args(argv)
    if args.mode == "fold":
        for stack, weight in sorted(fold(args.path.read_text(), read_functions(args.image))[1].items()):
            print(stack, weight)
        return 0
    status = os.waitstatus_to_exitcode(dict(count=count, sample=sample)[args.mode](args.program, args.path))
    return status if status >= 0 else 128 - status  # as a shell reports a signal


if __name__ == "__main__":
    sys.exit(main())
