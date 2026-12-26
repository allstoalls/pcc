"""A Darwin sample may group one task under several thread headings."""
from collections import Counter

import pytest

from scripts import pcc_profile as profiler


REPORT = """Call graph:
    345 Thread_1234: Main Thread
    + 338 start  (in dyld) + 0  [0x101100]
    + 7 unrelated_name  (in demo) + 8  [0x101008]
    247 Thread_1234   DispatchQueue_1: com.apple.main-thread (serial)
      247 wrong  (in demo) + 0  [0x101000]
      ! 236 different_name  (in demo) + 32  [0x101020]
      ! : 14 ???  (in demo)  load address 0x100000 + 0x1024
      ! 6 syscall  (in libSystem) + 4  [0x101024]
Total number in stack (recursive counted multiple, when >=5):
    592 start (in demo) + 0 [0x101000]
"""
SYMBOLS = [(0x1000, "start"), (0x1020, "compute")]


def test_total_includes_every_group_and_only_the_actual_application_pcs():
    counts, total, foreign = profiler._self_time(REPORT, "demo")
    assert total == 592 and foreign == 344
    assert counts == {0x101008: 7, 0x101000: 5, 0x101020: 222, 0x101024: 14}
    assert sum(counts.values()) + foreign == total


def test_folded_and_self_time_agree_with_each_other():
    from scripts import pcc_flamegraph as flame

    counts, total, foreign = profiler._self_time(REPORT, "demo", symbols=SYMBOLS, slide=0x100000)
    assert counts == {"start": 12, "compute": 236}
    assert sum(counts.values()) + foreign == total
    folded = flame._fold(REPORT, "demo", SYMBOLS, 0x100000)
    leaves = Counter()
    for stack, value in folded.items():
        leaves[stack.split(";")[-1]] += value
    assert leaves == counts + Counter({"start [dyld]": 338, "syscall [libSystem]": 6})


@pytest.mark.parametrize("size", [4, 16, 64])
def test_grouped_pcs_keep_ambiguous_weights_together(size):
    raw = ("Call graph:\n" +
           "   5 stale (in demo) + 0,8 [0x101000,0x101008]\n"
           "   6 stale (in demo) + 0,32 [0x101000, 0x101020]\n" * size)
    counts, total, foreign = profiler._self_time(raw, "demo", symbols=SYMBOLS, slide=0x100000)
    assert total == 11 * size and foreign == 0
    assert counts == {"start": 5 * size, "<multiple native symbols: compute | start>": 6 * size}


def test_truncated_pc_group_is_never_assigned_to_one_symbol():
    text = "Call graph:\n  12 guess  (in demo) + 0,32,...  [0x101000,0x101020,...]\n"
    counts, total, foreign = profiler._self_time(text, "demo", symbols=SYMBOLS, slide=0x100000)
    assert counts == {"<native frame without complete PCs>": 12}
    assert total == 12 and not foreign


@pytest.mark.parametrize("malformed", ["pid", "image", "multiple", "base", "missing", "no-load", "other"])
def test_image_header_must_match_the_live_process(malformed):
    header = "Process:    demo [73]\nLoad Address:    0x1100\n"
    table = "      0x1100 - 0x2000 +demo\n"
    assert profiler._process_load(header + table, 73, "demo") == 0x1100
    assert profiler._process_load(header, 73, "demo", checked_launch=True) == 0x1100
    bad = {
        "pid": header.replace("73", "7") + table,
        "image": header.replace("demo", "other") + table,
        "other": header + table.replace("demo", "other"),
        "multiple": header + table * 2,
        "base": header + table.replace("0x1100", "0x1101"),
        "missing": header,
        "no-load": "Process:    demo [73]\n" + table,
    }
    with pytest.raises(ValueError):
        profiler._process_load(bad[malformed], 73, "demo", checked_launch=malformed in ("base", "other"))


@pytest.mark.parametrize("problem", ["", "wrong", "output", "empty", "replaced", "wrong-pid"])
def test_profile_binds_launch_to_measured_program(tmp_path, monkeypatch, problem):
    from benchmarks import bench_pcc_user as bench
    from scripts import pcc_optimization_trials as trials

    program = tmp_path.resolve() / "demo"
    program.write_bytes(b"image")
    answer = ("42\n", "")
    sha = trials.sha(program)
    monkeypatch.setattr(bench.sys, "platform", "darwin")
    monkeypatch.setattr(bench, "check_native_linkage", lambda _: [])
    monkeypatch.setattr(profiler, "_text_vmaddr", lambda _: 0x1000)
    monkeypatch.setattr(profiler, "_symbols", lambda _: SYMBOLS)

    def launch(path, directory, env, timeout):
        assert path == program and env["PATH"] == "/nonexistent"
        report = directory / "demo.sample"
        header = "Process: demo [41]\nLoad Address: 0x101000\n"
        report.write_text(header + (REPORT if problem != "empty" else ""))
        if problem == "replaced":
            other = tmp_path / "other"
            other.write_bytes(program.read_bytes())
            other.replace(program)
        return 42 if problem == "wrong-pid" else 41, ("41\n", "") if problem == "output" else answer, report

    monkeypatch.setattr(profiler, "_capture_launch", launch)
    out = program.parent / "samples"

    def sample():
        return bench.profile_launches(
            program, out, program_sha256="0" * 64 if problem == "wrong" else sha,
            answer_sha256=trials.digest(answer), repeats=2,
        )

    if problem:
        with pytest.raises(ValueError):
            sample()
        assert not (out / "profile.json").exists()
    else:
        report = sample()
        assert report["application"] == 496
        assert dict(report["self_samples"]) == {"start": 24, "compute": 472}
        assert [row["outside"] for row in report["launches"]] == [344, 344]
