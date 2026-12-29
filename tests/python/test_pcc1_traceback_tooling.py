"""Static/focused contract for pcc1 diagnostics and developer tooling."""

from __future__ import annotations

import json
import os
from pathlib import Path
import re
import subprocess
import sys

import pytest


ROOT = Path(__file__).resolve().parents[2]


def test_tooling_manifest_is_mode_labelled_and_fail_closed():
    from pcc.driver.cli_bootstrap import python_tooling_capabilities_json

    manifest = json.loads(python_tooling_capabilities_json())
    assert manifest["schema"] == "pcc.python-tooling.v1"
    assert manifest["claim_mode"] == "pcc1/pcc-native/self/no-libpython"
    assert {
        "traceback",
        "source-map",
        "inspect",
        "compiler-profile",
        "warning-filters",
    } <= set(manifest["supported"])
    assert manifest["unsupported"] == {
        "interactive-repl": "PCC-CPY-UNSUPPORTED-L3-TOOLING-INTERACTIVE-REPL",
        "line-debugger": "PCC-CPY-UNSUPPORTED-L3-TOOLING-DEBUGGER",
        "runtime-profiler": "PCC-CPY-UNSUPPORTED-L3-TOOLING-PROFILER",
        "coverage": "PCC-CPY-UNSUPPORTED-L3-TOOLING-COVERAGE",
    }


def test_tooling_manifest_cli_is_native_and_machine_readable(capsys):
    from pcc.driver.cli_bootstrap import bootstrap_cli_main

    assert bootstrap_cli_main(["--tooling-capabilities"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["schema"] == "pcc.python-tooling.v1"


def test_traceback_runtime_mirrors_keep_source_line_and_function_frames():
    py_source = (ROOT / "pcc/runtime/py/py_exc_traceback.py").read_text(
        encoding="utf-8"
    )
    for source in (py_source,):
        assert "source_line" in source
        assert "func_name" in source
        assert "line" in source
        assert "Traceback (most recent call last):" in source


def test_inspect_is_not_answered_by_the_compiler():
    """Every function is the module's, which is CPython's file: getsource
    once gave the whole file for a function of the program."""
    inspect_source = (ROOT / "pcc/stdlib/inspect.py").read_text(encoding="utf-8")
    for name in ("signature", "isfunction", "ismethod", "isclass", "getfullargspec", "getsource", "getmro"):
        assert "def " + name + "(" in inspect_source
    inspect_lowering = (ROOT / "pcc/frontends/python/codegen/native_modules.py").read_text(encoding="utf-8")
    assert "getsource" not in inspect_lowering


def test_compiler_profile_schema_names_mode_and_phase(tmp_path, monkeypatch):
    import pcc.driver.cli_bootstrap as cli

    source = tmp_path / "profile.py"
    output = tmp_path / "profile.out"
    profile = tmp_path / "profile.json"
    source.write_text("print('profile')\n", encoding="utf-8")
    monkeypatch.setattr("pcc.frontends.python.pipeline.compile_python", lambda *_a, **_k: None)

    assert cli.bootstrap_cli_main(
        ["--profile-json", str(profile), "-o", str(output), str(source)]
    ) == 0
    payload = json.loads(profile.read_text(encoding="utf-8"))
    assert payload["schema"] == "pcc.profile.v1"
    assert payload["metadata"]["entry"] == "cli_bootstrap"
    assert payload["metadata"]["backend"] == "self"
    assert "python_libpython" not in payload["metadata"]


_DIAGNOSTIC_PROGRAMS = {
    "uncaught": '''\
"""Uncaught and printed tracebacks, chained causes, notes, groups and warnings."""
import sys
import traceback
import warnings


class Refused(Exception):
    """A user exception with its own text."""

    def __str__(self):
        return "refused: " + ", ".join(map(str, self.args))


class Account:
    def __init__(self, balance):
        self.balance = balance

    def take(self, amount):
        if amount > self.balance:
            raise Refused(amount, self.balance)
        return amount

    @property
    def rate(self):
        return 100 / (self.balance - self.balance)


def nested(level):
    if level:
        return nested(level - 1)
    return {"a": 1}["missing"]


def chained():
    try:
        nested(2)
    except KeyError as error:
        raise Refused("no entry") from error


def context():
    try:
        Account(1).rate
    except ZeroDivisionError:
        Account(1).take(5)


def silenced():
    try:
        int("x")
    except ValueError:
        raise RuntimeError("clean") from None


def noted():
    try:
        [][3]
    except IndexError as error:
        error.add_note("first note")
        error.add_note("second\\nnote")
        raise


def grouped():
    errors = []
    for call in (chained, noted):
        try:
            call()
        except Exception as error:
            errors.append(error)
    raise ExceptionGroup("two failed", errors)


def show(call):
    try:
        call()
    except Exception:
        traceback.print_exc()
        print("---", file=sys.stderr)


for call in (chained, context, silenced, noted, grouped, lambda: nested(0)):
    show(call)
try:
    context()
except Refused as error:
    print(traceback.format_exception_only(error))
    frames = traceback.extract_tb(error.__traceback__)
    print([(frame.name, frame.lineno, frame.line) for frame in frames])
    print(type(error.__context__).__name__, error.__suppress_context__)


def old():
    warnings.warn("old() goes away", DeprecationWarning, stacklevel=2)


old()
warnings.warn("careful")
warnings.simplefilter("ignore")
warnings.warn("not shown")
with warnings.catch_warnings(record=True) as seen:
    warnings.simplefilter("always")
    old()
    print([(str(item.message), item.category.__name__, item.lineno) for item in seen])
sys.stdout.flush()
result = Account(3).take(
    amount=nested(0)
    if False else 4,
)
''',
    "ignored-and-threads": '''\
import sys
import threading


def recurse(n):
    return recurse(n + 1) + 1


class Loud:
    def __del__(self):
        raise ValueError("in __del__")


def worker():
    raise OSError(2, "No such file or directory", "x.txt")


item = Loud()
del item
thread = threading.Thread(target=worker, name="worker-1")
thread.start()
thread.join()
sys.setrecursionlimit(200)
try:
    recurse(0)
except RecursionError as error:
    print(error)


def gen():
    yield 1
    raise StopIteration("bad")


try:
    list(gen())
except RuntimeError as error:
    print(error, repr(error.__cause__))
print("before", flush=True)
sys.stderr.write("partial line")
sys.stderr.write("\\n")
open("missing/file.txt")
''',
    "hook": '''\
import sys


def leave(code):
    try:
        raise SystemExit(code)
    finally:
        print("finally runs")


sys.excepthook = lambda kind, value, trace: print("hook", kind.__name__, value, trace.tb_lineno, file=sys.stderr)
if len(sys.argv) > 1:
    leave("message to stderr")
raise ValueError("seen by the hook")
''',
}


def _program_diagnostics(stderr: str, source: Path) -> str:
    """``stderr`` without the frames of library files and object addresses."""
    library = r'  File "(?!' + re.escape(str(source)) + r'")[^\n]*\n(?:    [^\n]*\n)*'
    return re.sub(r"0x[0-9a-fA-F]+", "0x", re.sub(library, "", stderr))


@pytest.mark.parametrize("name, arguments", [
    ("uncaught", ()), ("ignored-and-threads", ()), ("hook", ()), ("hook", ("exit",)),
])
def test_program_diagnostics_match_cpython(
    name, arguments, tmp_path, python_program_compiler, pcc_runtime_archive,
):
    """Status, output and every traceback, warning and note of a program."""
    source = tmp_path / "program.py"
    executable = tmp_path / "program.out"
    source.write_text(_DIAGNOSTIC_PROGRAMS[name], encoding="utf-8")
    env = {key: value for key, value in os.environ.items() if key != "LC_ALL"}
    python_program_compiler(
        str(source), str(executable), backend="self", runtime_archive=pcc_runtime_archive,
    )
    results = []
    for command in ([sys.executable, str(source)], [str(executable)]):
        done = subprocess.run(
            command + list(arguments), cwd=tmp_path, env=env, capture_output=True, text=True, timeout=60,
        )
        results.append((done.returncode, done.stdout, _program_diagnostics(done.stderr, source)))
    assert results[0][0] == 1
    assert results[1] == results[0]
