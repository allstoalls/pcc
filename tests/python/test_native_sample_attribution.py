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


def test_verified_abbreviated_function_has_one_weight_in_both_views():
    from scripts import pcc_flamegraph as flame

    # Darwin sample abbreviates both lists, even for a parent with children.
    raw = """Call graph:
    17 enter  (in demo) + 12,4,...  [0x10100c,0x101004,...]
    + 10 target.slow.0  (in demo) + 0, 8, 12, ...  [0x101020, 0x101028, 0x10102C, ...]
    + 2 target.slow.0  (in other) + 0,8,...  [0x101020,0x101028,...]
"""
    symbols = [(0x1000, "_enter"), (0x1020, "_target.slow.0"), (0x1030, "")]
    counts, total, foreign = profiler._self_time(raw, "demo", symbols=symbols, slide=0x100000)
    assert (counts, total, foreign) == ({"_enter": 5, "_target.slow.0": 10}, 17, 2)
    assert flame._fold(raw, "demo", symbols, 0x100000) == {
        "_enter": 5, "_enter;_target.slow.0": 10, "_enter;target.slow.0 [other]": 2,
    }
    # No individual address or share of the weight can be recovered.
    assert profiler._self_time(raw, "demo") == ({(): 15}, 17, 2)


@pytest.mark.parametrize("row", [
    "stale (in demo) + 0,4,... [0x101000,0x101004,...]",
    "enter (in demo) + 0,8,... [0x101000,0x101004,...]",
    "enter (in demo) + 0,4,8,... [0x101000,0x101004,...]",
    "enter (in demo) + 0,4,... [0x101000,0x101024,...]",
    "enter (in demo) + 0,0,... [0x101000,0x101000,...]",
    "enter (in demo) + 0,... [0x101000,...]",
    "enter (in demo) + 0,4,... [0x101000,0x101004,...] trailing",
    "??? (in demo) + 0,4,... [0x101000,0x101004,...]",
    "<__TEXT,__stubs> (in demo) + 0,4,... [0x101030,0x101034,...]",
])
def test_ambiguous_abbreviated_groups_keep_all_their_weight_unknown(row):
    from scripts import pcc_flamegraph as flame

    symbols = [(0x1000, "_enter"), (0x1020, "_enter"), (0x1030, "<__TEXT,__stubs>")]
    text = "Call graph:\n  12 " + row + "\n"
    unknown = {"<native frame without complete PCs>": 12}
    assert profiler._self_time(text, "demo", symbols=symbols, slide=0x100000) == (unknown, 12, 0)
    assert flame._fold(text, "demo", symbols, 0x100000) == unknown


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


@pytest.mark.parametrize("problem", [
    "", "compiler", "archive", "sources", "script", "image", "republished",
    "same-name", "wrong-pid", "answer", "changed-source", "changed-archive",
])
def test_profile_replays_the_measured_script_without_rebuilding(tmp_path, monkeypatch, problem):
    from benchmarks import bench_pcc_user as bench
    from scripts import pcc_optimization_trials as trials

    home = tmp_path.resolve()
    compiler = home / "demo"
    archive = home / "runtime.a"
    root = home / "root"
    job = home / "measurement"
    cache = job / "trial"
    image = cache / "scripts/hash" / ("demo" if problem == "same-name" else "work")
    program = job / "src/work.py"
    source = root / "entry.py"
    for path in (program, image, source, compiler, archive):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"input/" + path.name.encode())
    original_env = bench.environment(home / "reference", root, archive, host=False)
    (cache / "tmp").mkdir()
    answer = ("42\n", "")
    identity = {
        "compiler": trials.sha(compiler), "image": trials.sha(image),
        "sources": trials.digest({"entry.py": trials.sha(source)}), "archive": trials.sha(archive),
    }
    measured = dict(schema="pcc.cached-script.v1", source=trials.sha(program),
                    answer=trials.digest(answer), builds={"trial": identity})
    if problem in identity:
        identity[problem] = "0" * 64
    if problem == "script":
        program.write_text("print(43)")
    trials._save(job / "report.json", measured)
    monkeypatch.setattr(bench.sys, "platform", "darwin")
    monkeypatch.setattr(bench, "check_native_linkage", lambda _: [])
    monkeypatch.setattr(bench.ab, "build_source_files", lambda _: [source])
    monkeypatch.setattr("scripts.run_pcc_stage1_build._require_immutable_source", lambda *_: None)
    monkeypatch.setattr(profiler, "_text_vmaddr", lambda _: 0x1000)
    monkeypatch.setattr(profiler, "_symbols", lambda _: SYMBOLS)
    calls = []

    def launch(path, directory, env, timeout, *, arguments, cwd):
        calls.append(path)
        assert path == compiler and arguments == (str(program),) and cwd == job
        assert env == {k: v.replace(str(home / "reference"), str(cache)) for k, v in original_env.items()}
        target = directory / "startup.sample"
        target.write_text("Process: demo [41]\nLoad Address: 0x101000\n" + REPORT)
        if problem == "republished":
            fresh = home / "fresh"
            fresh.write_bytes(image.read_bytes())
            fresh.replace(image)
        if problem == "changed-source":
            source.write_text("pass")
        if problem == "changed-archive":
            archive.write_bytes(b"changed")
        return (73 if problem == "wrong-pid" else 41,
                ("43\n", "") if problem == "answer" else answer, target)

    monkeypatch.setattr(profiler, "_capture_launch", launch)
    out = home / "observed"

    def sample():
        return bench.profile_cached(
            compiler, root, archive, program, out, arm="trial", repeats=2,
        )

    if problem:
        with pytest.raises(ValueError):
            sample()
        if problem in identity or problem in ("script", "same-name"):
            assert calls == []
        assert not (out / "profile.json").exists()
    else:
        result = sample()
        assert calls == [compiler, compiler]
        assert result["compiler_samples"] == 496
        assert result["image_sha256"] == trials.sha(image)
        assert result["source_sha256"] == trials.sha(program)
        assert dict(result["self_samples"]) == {"start": 24, "compute": 472}


def _split_text_image(path):
    from pcc.backend import macho_obj as obj

    def code(section, name=None):
        symbols = () if name is None else (obj.TextSymbol(name, 0),)
        return obj.Section(section, "__TEXT", data=bytes(16), flags=obj.TEXT_SECTION_FLAGS,
                           symbols=symbols)

    # Relocatable objects require unique section names. A linked executable
    # can contain several islands of the same name between numbered chunks.
    image = obj.emit_object([
        code("__text", "_finish"), code("__veneer1"), code("__text3", "_emit"),
        code("__veneer2"), code("__stubs"), obj.Section("__const", "__TEXT", data=bytes(16)),
        code("__text4", "_worker"),
    ])
    path.write_bytes(image.replace(b"__veneer1", b"__veneers").replace(b"__veneer2", b"__veneers"))


def test_symbols_cannot_cross_thunk_islands_or_non_code(tmp_path, monkeypatch):
    from scripts import pcc_flamegraph as flame

    binary = tmp_path / "demo"
    _split_text_image(binary)
    monkeypatch.setenv("PATH", "/nonexistent")
    symbols = profiler._symbols(binary)
    with pytest.raises(SystemExit, match="__TEXT"):
        profiler._text_vmaddr(binary)  # A relocatable object has no load base.
    assert profiler._resolve(symbols, 15) == ("_finish", 15)
    assert profiler._resolve(symbols, 16) == ("<__TEXT,__veneers>", 0)
    assert profiler._resolve(symbols, 32) == ("_emit", 0)
    assert profiler._resolve(symbols, 60) == ("<__TEXT,__veneers>", 12)
    assert profiler._resolve(symbols, 64) == ("<__TEXT,__stubs>", 0)
    assert profiler._resolve(symbols, 80) == ("<outside main>", 0)
    assert profiler._resolve(symbols, 100) == ("_worker", 4)
    assert profiler._resolve(symbols, 112) == ("<outside main>", 0)
    raw = ("Call graph:\n"
           "   3 finish  (in demo) + 20 [0x1014]\n"
           "   2 emit  (in demo) + 20 [0x1034]\n"
           "   1 finish  (in demo) + 0 [0x1000]\n")
    counts, total, other = profiler._self_time(raw, "demo", symbols=symbols, slide=0x1000)
    assert (counts, total, other) == ({"<__TEXT,__veneers>": 5, "_finish": 1}, 6, 0)
    assert flame._fold(raw, "demo", symbols, 0x1000) == counts


def test_raw_main_thread_samples_use_the_same_section_bounds(tmp_path):
    from scripts import pcc_inprocess_profile as raw

    binary, samples, observer = (tmp_path / name for name in ("demo", "raw", "observer"))
    _split_text_image(binary)
    observer.write_bytes(b"fixture")
    samples.write_bytes(raw.HEADER.pack(raw.MAGIC, 0x1000, 7, 1000) + b"".join(
        raw.RECORD.pack(0x1000 + pc, 0x1020, 1, 10 * i, 0)
        for i, pc in enumerate((16, 48, 64, 84, 100, 112))
    ))
    report = raw.report(binary, samples, observer)
    assert (report["main_samples"], report["outside_main_samples"]) == (4, 2)
    assert {r["name"]: r["samples"] for r in report["symbols"]} == {
        "<__TEXT,__veneers>": 2, "<__TEXT,__stubs>": 1, "_worker": 1,
    }
    assert {r["lr"] for r in report["lr_hints"]} == {"_emit"}
