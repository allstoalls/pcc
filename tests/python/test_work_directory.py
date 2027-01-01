"""The compiler's temporary directories, and what a killed compiler leaves."""

from __future__ import annotations

import ast
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import time

import pytest

from pcc.tools import work_directory as work

ROOT = Path(__file__).resolve().parents[2]
HOUR, DAY = 3600, 86400
POSIX = pytest.mark.skipif(os.name == "nt", reason="Windows goes by time only")


@pytest.fixture
def temporary(tmp_path, monkeypatch):
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    monkeypatch.setattr(work, "_looked", False)
    monkeypatch.delenv("PCC_COMPILER_CACHE_RETENTION", raising=False)
    return tmp_path


@pytest.fixture(scope="module")
def ended():
    """The id of a process that is gone."""
    process = subprocess.Popen([sys.executable, "-c", ""])
    process.wait()
    return process.pid


def made(root, name, quiet=2 * DAY):
    directory = root / name
    (directory / "ir").mkdir(parents=True)
    (directory / "ir" / "module_0.ll").write_text("define void @f()\n")
    when = time.time() - quiet
    os.utime(directory, (when, when))
    return directory


def test_a_directory_lasts_as_long_as_its_block(temporary):
    with work.work_directory("pcc_py_self_") as name:
        assert Path(name).parent == temporary
        assert Path(name).name.startswith(f"pcc_py_self_pid{os.getpid()}_")
        assert work._owner(Path(name).name) == os.getpid()
    assert not list(temporary.iterdir())


def test_the_command_line_marks_its_directories_as_well(temporary, monkeypatch):
    from pcc.driver import cli_bootstrap

    monkeypatch.setenv("TMPDIR", str(temporary))
    first, second = (cli_bootstrap._make_bootstrap_run_tempdir("pcc1_py_run_") for _ in range(2))
    assert first != second
    assert [work._owner(Path(path).name) for path in (first, second)] == [os.getpid()] * 2
    cli_bootstrap._remove_bootstrap_run_tempdir(first)
    cli_bootstrap._remove_bootstrap_run_tempdir(second)
    assert not list(temporary.iterdir())


def test_a_build_without_a_result_leaves_no_directory(temporary):
    from pcc.api import build

    source = temporary / "one.c"
    source.write_text("int one(void) { return 1; }\n")
    with pytest.raises(ValueError, match="unsupported kind"):
        build(source, kind="none", use_compile_cache=False)
    assert list(temporary.iterdir()) == [source]
    artifact = build(source, kind="object", use_compile_cache=False)
    assert Path(artifact.output_path).is_file()


@pytest.mark.parametrize("name, owner", [
    ("pcc_py_self_pid38425_ab12cd34", 38425),
    ("pcc-preloaded-pool-pid7_________", 7),
    ("pcc1_py_run_pid38425_00000000", 38425),
    ("pcc_py_self_ab12cd34", 0),
    ("pcc_py_self_pid4_a_b", 0),
    ("pcc_py_self_pid_ab12cd34", 0),
    ("pcc_py_self_pid12x_ab12cd34", 0),
    ("pcc_build_tools_38425", 0),
    ("pid", 0),
])
def test_the_owner_is_read_from_the_name(name, owner):
    assert work._owner(name) == owner


@POSIX
def test_only_what_an_ended_process_left_goes(temporary, ended):
    gone = made(temporary, f"pcc_frontends_python_workers_pid{ended}_ab12cd34", HOUR + 60)
    kept = [
        made(temporary, f"pcc_py_run_pid{os.getpid()}_ab12cd34"),
        made(temporary, f"pcc_py_self_pid{ended}_ab12cd34", HOUR - 60),
        made(temporary, f"other_pid{ended}_ab12cd34"),
        made(temporary, "pcc-install-check.r0rC5lok"),
        made(temporary, "pcc_build_ab12cd34"),
    ]
    assert work.remove_left_behind() == 1
    assert not gone.exists()
    assert all((directory / "ir" / "module_0.ll").is_file() for directory in kept)


def test_names_without_a_process_go_after_a_day(temporary):
    gone = [made(temporary, prefix + "ab12cd34", DAY + 60) for prefix in work._FORMER_PREFIXES]
    young = made(temporary, "pcc_py_self_ab12cd35", DAY - 60)
    # It held a program, which may run for longer than a day.
    program = made(temporary, "pcc_py_run_ab12cd34", 9 * DAY)
    assert work.remove_left_behind() == len(gone)
    assert sorted(temporary.iterdir()) == sorted([young, program])


@POSIX
def test_neither_links_nor_files_nor_others_directories_go(temporary, ended, monkeypatch):
    name = f"pcc_py_self_pid{ended}_ab12cd3"
    target = made(temporary, "elsewhere")
    (temporary / (name + "4")).symlink_to(target)
    (temporary / (name + "5")).write_text("")
    old = time.time() - 2 * DAY
    os.utime(temporary / (name + "4"), (old, old), follow_symlinks=False)
    os.utime(temporary / (name + "5"), (old, old))
    assert work.remove_left_behind() == 0
    made(temporary, name + "6")
    user = os.getuid()
    monkeypatch.setattr(os, "getuid", lambda: user + 1)
    assert work.remove_left_behind() == 0
    monkeypatch.undo()
    assert len(list(temporary.iterdir())) == 4 and (target / "ir" / "module_0.ll").is_file()


@POSIX
def test_a_large_backlog_is_left_to_the_next_compile(temporary, ended):
    for index in range(3):
        made(temporary, f"pcc_py_self_pid{ended}_ab12cd3{index}")
    assert work.remove_left_behind(seconds=0) == 1
    assert work.remove_left_behind() == 2


def test_windows_goes_by_time_and_asks_no_process(temporary, monkeypatch):
    def ask(pid, number):
        raise AssertionError("signal 0 is Ctrl-C there")

    made(temporary, "pcc_py_self_pid1_ab12cd34", DAY + 60)
    young = made(temporary, "pcc_py_self_pid1_ab12cd35", DAY - 60)
    with monkeypatch.context() as patch:
        patch.setattr(work.os, "kill", ask)
        patch.setattr(work.os, "name", "nt")
        names = [name for name in os.listdir(temporary)
                 if work._left_behind(os.path.join(temporary, name), name, time.time())]
    assert names == ["pcc_py_self_pid1_ab12cd34"] and young.is_dir()


@POSIX
def test_a_process_looks_once_and_the_switch_stops_it(temporary, ended, monkeypatch):
    first = made(temporary, f"pcc_py_self_pid{ended}_ab12cd34")
    monkeypatch.setenv("PCC_COMPILER_CACHE_RETENTION", "off")
    with work.work_directory("pcc_py_"):
        assert first.is_dir()
    monkeypatch.delenv("PCC_COMPILER_CACHE_RETENTION")
    with work.work_directory("pcc_py_"):
        assert first.is_dir()
    monkeypatch.setattr(work, "_looked", False)
    with work.work_directory("pcc_py_"):
        assert not first.exists()


@POSIX
def test_the_next_compiler_removes_what_a_killed_one_left(temporary):
    program = (
        "import sys, time\n"
        "from pcc.tools.work_directory import work_directory\n"
        "with work_directory('pcc_py_self_') as name:\n"
        "    print(name, flush=True)\n"
        "    if len(sys.argv) > 1: time.sleep(60)\n"
    )
    environment = {**os.environ, "TMPDIR": str(temporary), "PYTHONPATH": str(ROOT)}
    command = [sys.executable, "-c", program]
    with subprocess.Popen([*command, "wait"], env=environment, stdout=subprocess.PIPE, text=True) as killed:
        left = Path(killed.stdout.readline().strip())
        killed.send_signal(signal.SIGKILL)
    assert left.is_dir() and left.parent.samefile(temporary)
    old = time.time() - 2 * HOUR
    os.utime(left, (old, old))
    done = subprocess.run(command, env=environment, capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stderr
    assert not list(temporary.iterdir())


def test_every_temporary_directory_of_the_compiler_names_its_process():
    """In the system's directory. One made with ``dir=`` lies beside its result."""
    # What the caller asked to keep.
    results = {("pcc/api.py", "pcc_build_"),
               ("pcc/diagnostics/virtual_thread_comparison.py", "pcc-vthread-comparison-")}
    found = set()
    for path in sorted((ROOT / "pcc").rglob("*.py")):
        name = path.relative_to(ROOT).as_posix()
        if name.startswith(("pcc/stdlib/", "pcc/runtime/")) or name == "pcc/tools/work_directory.py":
            continue
        source = path.read_text(encoding="utf-8")
        if "TemporaryDirectory(" not in source and "mkdtemp(" not in source:
            continue
        for node in ast.walk(ast.parse(source)):
            if not isinstance(node, ast.Call):
                continue
            called = node.func.attr if isinstance(node.func, ast.Attribute) else getattr(node.func, "id", "")
            if called not in ("TemporaryDirectory", "mkdtemp"):
                continue
            words = {word.arg: word.value for word in node.keywords}
            if "dir" in words:
                continue
            prefix = words.get("prefix")
            if isinstance(prefix, ast.Call) and getattr(prefix.func, "id", "") == "owned_prefix":
                continue
            found.add((name, prefix.value if isinstance(prefix, ast.Constant) else ast.unparse(node)))
    assert found == results
