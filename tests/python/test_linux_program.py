"""Counting and sampling an ordinary program through the Linux kernel events."""
import hashlib
import json
import struct
import subprocess
import sys

import pytest

from scripts import linux_program, pcc_perf_linux as events

LOOP = "i=0; while [ $i -lt 300000 ]; do i=$((i+1)); done; "


def ring(*records, tail=0, capacity=512):
    data = b"".join(records)
    mapping = bytearray(4096 + capacity)
    struct.pack_into("=QQQQ", mapping, 1024, tail + len(data), tail, 4096, capacity)
    for index, byte in enumerate(data):
        mapping[4096 + (tail + index) % capacity] = byte
    return mapping


def record(pid, stack, markers=(events.PERF_CONTEXT_MAX + 3583,)):
    chain = [*markers, *stack]
    return struct.pack(f"=IHHQIIQQ{len(chain)}Q", 9, 2, 40 + 8 * len(chain), stack[0], pid, pid, 1_000_000,
                       len(chain), *chain)


@pytest.mark.parametrize("tail", (0, 500, 512 + 17))
def test_drained_stacks_leave_room_for_the_next(tail):
    mapping = ring(record(7, (0x30, 0x20, 0x10)), record(8, (0x40,)), tail=tail)
    assert events.drain_stacks(mapping) == [(7, (0x30, 0x20, 0x10)), (8, (0x40,))]
    assert events.drain_stacks(mapping) == []


def test_a_stack_that_starts_elsewhere_is_refused():
    broken = bytearray(record(7, (0x30, 0x20)))
    struct.pack_into("=Q", broken, 8, 0x31)
    with pytest.raises(ValueError, match="sampled address"):
        events.drain_stacks(ring(broken))
    with pytest.raises(ValueError, match="lost samples"):
        events.drain_stacks(ring(struct.pack("=IHH", 2, 0, 8)))


def written(tmp_path, rows, image=b"image", **changes):
    program = tmp_path / "program"
    program.write_bytes(image)
    head = dict(schema=linux_program.FUNCTIONS, image_sha256=hashlib.sha256(b"image").hexdigest(),
                function_count=len(rows))
    lines = [dict(head, **changes), *(dict(start=a, end=b, name=c) for a, b, c in rows)]
    (tmp_path / "program.functions.jsonl").write_text("".join(json.dumps(line) + "\n" for line in lines))
    return program


def test_names_come_from_the_map_of_the_same_image(tmp_path):
    rows = [(0x20, 0x30, "callee"), (0x10, 0x20, "caller")]
    assert linux_program.read_functions(written(tmp_path, rows)) == sorted(rows)
    with pytest.raises(ValueError, match="no function map of this image"):
        linux_program.read_functions(written(tmp_path, rows, image=b"rebuilt"))
    with pytest.raises(ValueError, match="incomplete"):
        linux_program.read_functions(written(tmp_path, rows, function_count=3))


def test_fold_names_callers_by_the_call_and_keeps_what_it_cannot_name():
    # 0x20 is the first byte after `caller`, where a call at its end returns.
    head = dict(schema=linux_program.SAMPLES, pid=9, period_ns=10, clock_ns=140, samples=9, other_processes=2)
    text = json.dumps(head) + "\n20;21 5\n20;20 3\n5;99 1\n"
    functions = [(0x10, 0x20, "caller"), (0x20, 0x30, "callee")]
    assert linux_program.fold(text, functions) == (9, {
        "caller;callee": 8, "[outside the program];[outside the program]": 1, "[kernel]": 3})
    with pytest.raises(ValueError, match="incomplete sample"):
        linux_program.fold(text.replace("21 5", "21 4"), functions)


def test_simulated_count_reads_one_total_and_keeps_the_output(tmp_path, monkeypatch):
    log, text = tmp_path / "log", ["==7== I refs:        1,234,567\n"]

    def run(command, **options):
        assert command[0] == "/valgrind" and command[-2:] == ["program", "argument"]
        log.write_text("==7== Cachegrind\n" + text[0])
        return subprocess.CompletedProcess(command, 0, "answer", "")

    monkeypatch.setattr(linux_program, "valgrind", lambda: "/valgrind")
    monkeypatch.setattr(linux_program.subprocess, "run", run)
    assert linux_program.simulated(["program", "argument"], {}, tmp_path, log, 5) == (1234567, ("answer", ""))
    text[0] = ""
    with pytest.raises(ValueError, match="one instruction count"):
        linux_program.simulated(["program", "argument"], {}, tmp_path, log, 5)


linux = pytest.mark.skipif(sys.platform != "linux", reason="needs the Linux kernel")


def launch(mode, path, *program, env=None):
    return subprocess.run([*linux_program.command(mode, path), *program], capture_output=True, text=True,
                          env={"PATH": "/nonexistent"} if env is None else env, timeout=60)


@linux
def test_count_is_invisible_to_the_program(tmp_path):
    path = tmp_path / "costs"
    env = {"PATH": "/nonexistent", "ODD": "a=b"}  # no locale, which an interpreter would add
    # Its environment and the signals that it ignores.
    for program in (["/usr/bin/env"], ["/bin/grep", "SigIgn", "/proc/self/status"]):
        direct = subprocess.run(program, capture_output=True, text=True, env=env, check=True)
        timed = launch("count", path, *program, env=env)
        assert (timed.returncode, timed.stdout, timed.stderr) == (0, direct.stdout, "")
    costs = json.loads(path.read_text())
    assert costs["wall_s"] > 0 and costs["max_rss_bytes"] > 0
    assert ("instructions" in costs) is linux_program.has_counter()


@linux
def test_count_measures_the_program_and_passes_its_end_on(tmp_path):
    path = tmp_path / "costs"
    assert launch("count", path, "/bin/sh", "-c", LOOP + "exit 3").returncode == 3
    costs = json.loads(path.read_text())
    assert costs["cpu_s"] == pytest.approx(costs["user_s"] + costs["system_s"]) and costs["cpu_s"] > 0.02
    assert costs["elapsed_ns"] >= 1e9 * costs["cpu_s"] * 0.9
    assert launch("count", path, "/bin/sh", "-c", "kill -9 $$").returncode == 128 + 9
    missing = launch("count", path, str(tmp_path / "none"))
    assert missing.returncode == 127 and "No such file" in missing.stderr


@linux
def test_a_launch_is_timed_without_the_start_of_the_timer(tmp_path):
    from benchmarks import bench_pcc_user as user

    metrics, output = user.measure(["/bin/sh", "-c", "echo 1"], {"PATH": "/nonexistent"}, tmp_path, "launch", 30)
    assert output == ("1\n", "")
    assert metrics["elapsed_ns"] == json.loads((tmp_path / "launch.time").read_text())["elapsed_ns"]


@linux
def test_counters_follow_the_program_and_its_threads_from_its_exec(tmp_path, monkeypatch):
    # The task clock (software event 1) reads like a hardware counter, and
    # exists without one. Two threads that hash at once cost twice their time.
    hashing = ("import hashlib, threading; data = bytes(40_000_000);"
               "pool = [threading.Thread(target=hashlib.sha256, args=(data,)) for _ in range(2)];"
               "[t.start() for t in pool]; [t.join() for t in pool]")
    monkeypatch.setattr(events, "PERF_TYPE_HARDWARE", events.PERF_TYPE_SOFTWARE)
    monkeypatch.setattr(linux_program, "HARDWARE", {"instructions": 1})
    if not linux_program.has_counter():
        pytest.skip("the kernel refuses performance events")
    path = tmp_path / "costs"
    assert linux_program.count([sys.executable, "-I", "-S", "-c", hashing], path) == 0
    costs = json.loads(path.read_text())
    assert costs["instructions"] == pytest.approx(1e9 * costs["cpu_s"], rel=0.2)


@linux
def test_samples_cover_the_cpu_time_of_one_process(tmp_path):
    try:
        linux_program.check_sampling()
    except ValueError as refused:
        pytest.skip(str(refused))
    path, costs = tmp_path / "samples", tmp_path / "costs"
    run = launch("sample", path, "/bin/sh", "-c", LOOP + "echo $i")
    assert (run.returncode, run.stdout, run.stderr) == (0, "300000\n", "")
    head = json.loads(path.read_text().splitlines()[0])
    assert launch("count", costs, "/bin/sh", "-c", LOOP).returncode == 0
    milliseconds = 1000 * json.loads(costs.read_text())["user_s"]
    assert head["samples"] > milliseconds / 2 and head["other_processes"] == 0
    assert head["samples"] * head["period_ns"] <= head["clock_ns"] * 1.1
    # A child process is counted, but its addresses belong to another program.
    assert launch("sample", path, "/bin/sh", "-c", f"({LOOP}:); :").returncode == 0
    head = json.loads(path.read_text().splitlines()[0])
    assert head["other_processes"] > milliseconds / 2 > head["samples"]
