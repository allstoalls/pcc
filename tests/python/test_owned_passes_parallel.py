"""The owned IR passes run module by module in a process pool.

Each module's passes read only that module's text, so the pool's result must
be the serial loop's byte for byte, in the input order, with skipped modules
untouched. A host build forks one interpreter's pool. pcc1 has no host
interpreter: it ran the serial loop, which kept Stage2 on one core for
minutes while Stage1 used them all, and now runs its own executable with
``--pcc-owned-pass-worker`` in its worker pool. Under CPython the native
branch is exercised with ``python -m pcc`` as the worker executable, which
reaches the same CLI entry.
"""
from __future__ import annotations

import shlex
import subprocess
import sys
from pathlib import Path

import pytest

from pcc.frontends.python import pipeline_pass_driver as driver
from pcc.frontends.python.compiled_owned_passes import run_owned_passes


ROOT = Path(__file__).resolve().parents[2]


def _module(index: int, functions: int) -> str:
    # Allocas for mem2reg, a dead add for DCE, a constant branch for
    # simplifycfg: every owned pass has work in every function.
    parts = []
    for function in range(functions):
        parts.append(
            f"define i64 @m{index}_f{function}(i64 %x) {{\n"
            "entry:\n"
            "  %slot = alloca i64\n"
            "  store i64 %x, ptr %slot\n"
            "  %v = load i64, ptr %slot\n"
            "  %dead = add i64 %v, 1\n"
            "  br i1 true, label %then, label %else\n"
            "then:\n"
            f"  %r = add i64 %v, {function}\n"
            "  ret i64 %r\n"
            "else:\n"
            "  ret i64 0\n"
            "}\n"
        )
    return "".join(parts)


def _modules() -> list[tuple[str, str]]:
    return [(f"mod{index}", _module(index, 3 + index * 4)) for index in range(5)]


def _passes() -> list[str]:
    return driver.resolve_python_ir_pass_names(default_raw="default")


def _serial(modules, names):
    return [(name, run_owned_passes(text, names)) for name, text in modules]


def test_pool_matches_the_serial_loop_byte_for_byte(monkeypatch):
    monkeypatch.setattr(driver, "OWNED_PARALLEL_MIN_BYTES", 1)
    monkeypatch.setenv("PCC_PYTHON_IR_PASS_JOBS", "3")
    modules = _modules()
    names = _passes()
    assert names
    serial = _serial(modules, names)
    assert any(out != text for (_, out), (_, text) in zip(serial, modules))
    parallel = driver.run_owned_passes_parallel(
        modules, names, lambda: sys.executable, lambda: str(ROOT),
    )
    assert parallel == serial


def test_apply_passes_many_uses_the_pool_and_keeps_order(monkeypatch):
    monkeypatch.setattr(driver, "OWNED_PARALLEL_MIN_BYTES", 1)
    monkeypatch.setenv("PCC_PYTHON_IR_PASS_JOBS", "4")
    calls = []
    original = driver.run_owned_passes_parallel

    def recording(*args, **kwargs):
        result = original(*args, **kwargs)
        calls.append(result is not None)
        return result

    monkeypatch.setattr(driver, "run_owned_passes_parallel", recording)
    modules = _modules()
    out = driver.apply_passes_many(
        modules,
        apply_one=None,
        host_python_command=lambda: sys.executable,
        pcc_source_root=lambda: str(ROOT),
        default_raw="default",
    )
    assert calls == [True]
    assert [name for name, _ in out] == [name for name, _ in modules]
    assert out == _serial(modules, _passes())


def test_skipped_modules_stay_unchanged(monkeypatch):
    monkeypatch.setattr(driver, "OWNED_PARALLEL_MIN_BYTES", 1)
    monkeypatch.setenv("PCC_PYTHON_IR_PASS_JOBS", "2")
    modules = _modules()
    skipped = modules[1][0]
    monkeypatch.setattr(driver, "python_ir_pass_should_skip_module",
                        lambda name: name == skipped)
    parallel = driver.run_owned_passes_parallel(
        modules, _passes(), lambda: sys.executable, lambda: str(ROOT),
    )
    assert parallel[1] == modules[1]
    assert parallel[0] == (modules[0][0], run_owned_passes(modules[0][1], _passes()))


@pytest.mark.parametrize("case", ("one-module", "small", "one-job"))
def test_serial_loop_where_the_pool_cannot_pay(monkeypatch, case):
    modules = _modules()
    if case == "one-module":
        monkeypatch.setattr(driver, "OWNED_PARALLEL_MIN_BYTES", 1)
        modules = modules[:1]
    elif case == "one-job":
        monkeypatch.setattr(driver, "OWNED_PARALLEL_MIN_BYTES", 1)
        monkeypatch.setenv("PCC_PYTHON_IR_PASS_JOBS", "1")
    assert driver.run_owned_passes_parallel(
        modules, _passes(), lambda: sys.executable, lambda: str(ROOT),
    ) is None


def test_a_failing_worker_raises(monkeypatch):
    monkeypatch.setattr(driver, "OWNED_PARALLEL_MIN_BYTES", 1)
    monkeypatch.setenv("PCC_PYTHON_IR_PASS_JOBS", "2")
    modules = [("bad", "define i64 @broken( {\n"), ("good", _module(0, 2))]
    with pytest.raises(driver.PassDriverError):
        driver.run_owned_passes_parallel(
            modules, ["no-such-pass"], lambda: sys.executable, lambda: str(ROOT),
        )


def _native(monkeypatch, jobs: str):
    monkeypatch.setattr(driver, "OWNED_PARALLEL_MIN_BYTES", 1)
    monkeypatch.setattr(driver, "_native_execution", lambda: True)
    monkeypatch.setenv("PCC_PYTHON_IR_PASS_JOBS", jobs)
    return lambda: [sys.executable, "-m", "pcc"]


def test_native_pool_matches_the_serial_loop_byte_for_byte(monkeypatch):
    prefix = _native(monkeypatch, "2")
    modules = _modules()
    names = _passes()
    parallel = driver.run_owned_passes_parallel(
        modules, names, None, None, native_worker_prefix=prefix,
    )
    assert parallel == _serial(modules, names)


def test_apply_passes_many_hands_pcc1_its_worker_executable(monkeypatch):
    prefix = _native(monkeypatch, "3")
    seen = []
    original = driver.run_owned_passes_parallel

    def recording(*args, **kwargs):
        seen.append(kwargs.get("native_worker_prefix"))
        return original(*args, **kwargs)

    monkeypatch.setattr(driver, "run_owned_passes_parallel", recording)
    modules = _modules()
    out = driver.apply_passes_many(
        modules, apply_one=None, host_python_command=None, pcc_source_root=None,
        default_raw="default", native_worker_prefix=prefix,
    )
    assert seen == [prefix]
    assert out == _serial(modules, _passes())


def test_native_without_a_worker_executable_keeps_the_serial_loop(monkeypatch):
    _native(monkeypatch, "2")
    assert driver.run_owned_passes_parallel(
        _modules(), _passes(), None, None, native_worker_prefix=lambda: [],
    ) is None
    assert driver.run_owned_passes_parallel(_modules(), _passes(), None, None) is None


def test_a_failing_native_worker_raises(monkeypatch):
    prefix = _native(monkeypatch, "2")
    modules = [("bad", "define i64 @broken( {\n"), ("good", _module(0, 2))]
    with pytest.raises(driver.PassDriverError):
        driver.run_owned_passes_parallel(
            modules, ["no-such-pass"], None, None, native_worker_prefix=prefix,
        )


def test_worker_commands_deal_largest_first_to_the_lightest_command():
    items = [(40, "d.in", "d.out"), (100, "a.in", "a.out"), (10, "e.in", "e.out"),
             (90, "b.in", "b.out"), (50, "c.in", "c.out")]
    commands = driver.owned_pass_worker_commands(["pcc1"], ["mem2reg", "dce"], items, 1)
    argvs = [shlex.split(command) for command in commands]
    # Two commands for one job; ties go to the first command.
    assert argvs == [
        ["pcc1", driver.OWNED_PASS_WORKER_ARG, "mem2reg,dce",
         "a.in", "a.out", "d.in", "d.out", "e.in", "e.out"],
        ["pcc1", driver.OWNED_PASS_WORKER_ARG, "mem2reg,dce",
         "b.in", "b.out", "c.in", "c.out"],
    ]
    assert len(driver.owned_pass_worker_commands(["pcc1"], ["dce"], items[:1], 8)) == 1


def test_worker_entry_rewrites_each_pair_and_rejects_bad_arguments(tmp_path):
    names = _passes()
    pairs = []
    for index in range(2):
        source = tmp_path / f"m{index}.in.ll"
        source.write_text(_module(index, 2), encoding="utf-8")
        pairs += [str(source), str(tmp_path / f"m{index}.out.ll")]
    ran = subprocess.run(
        [sys.executable, "-m", "pcc", driver.OWNED_PASS_WORKER_ARG, ",".join(names)] + pairs,
        cwd=str(ROOT), capture_output=True, text=True, timeout=120,
    )
    assert (ran.returncode, ran.stderr) == (0, "")
    for index in range(2):
        out = (tmp_path / f"m{index}.out.ll").read_text(encoding="utf-8")
        assert out == run_owned_passes(_module(index, 2), names)
    bad = subprocess.run(
        [sys.executable, "-m", "pcc", driver.OWNED_PASS_WORKER_ARG, "dce", pairs[0]],
        cwd=str(ROOT), capture_output=True, text=True, timeout=120,
    )
    assert bad.returncode == 1
    assert "owned pass worker" in bad.stderr
