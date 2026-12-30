"""os, posix, pwd, grp and resource, compared with CPython.

The programs in tests/fixtures/native/os_*.py cover the documented API by
group. Each prints the same under CPython 3.15 and compiled with pcc's self
backend. The other tests hold the compiler rules that these modules need.
"""
from __future__ import annotations

import ast
import importlib.util
import os
import random
import re
import subprocess
import sys
from pathlib import Path
from types import ModuleType, SimpleNamespace

import pytest

from pcc.frontends.python import provider_platform
from pcc.frontends.python.string_escapes import clean_docstring

_ROOT = Path(__file__).resolve().parents[2]
_STDLIB = _ROOT / "pcc" / "stdlib"
_FIXTURES = _ROOT / "tests" / "fixtures" / "native"
_POSIX = pytest.mark.pcc_gate(platforms=("linux", "darwin"))


@_POSIX
@pytest.mark.integration
@pytest.mark.parametrize("name", ("files", "process", "new_processes", "process_errors", "interrupted", "users", "names", "statx",
                                  pytest.param("timerfd", marks=pytest.mark.pcc_gate(platforms=("linux",)))))
def test_os_program_matches_cpython(name, tmp_path, pcc_runtime_archive, python_program_compiler):
    source = tmp_path / ("os_" + name + "_program.py")
    source.write_text((_FIXTURES / ("os_" + name + ".py")).read_text(encoding="utf-8"), encoding="utf-8")
    binary = tmp_path / ("os_" + name)
    python_program_compiler(str(source), str(binary), backend="self", runtime_archive=str(pcc_runtime_archive))
    # After the compiler, whose reads can still move the access times that the program prints.
    expected = subprocess.run([sys.executable, str(source)], capture_output=True, text=True, timeout=120)
    assert expected.returncode == 0, expected.stderr
    ran = subprocess.run([str(binary)], capture_output=True, text=True, timeout=120)
    assert (ran.returncode, ran.stdout, ran.stderr) == (0, expected.stdout, expected.stderr)


_PROGRAMS_WITH_THREADS = r'''
import os, threading
stop = threading.Event()
thread = threading.Thread(target=stop.wait); thread.start()
print(os.system("exit 3"), os.spawnlp(os.P_WAIT, "true", "true"), os.popen("echo hi").read())
stop.set(); thread.join()
pid = os.fork()
if pid == 0: os._exit(4)
print(os.waitstatus_to_exitcode(os.waitpid(pid, 0)[1]))
'''


@_POSIX
@pytest.mark.integration
def test_programs_start_while_another_thread_runs(tmp_path, pcc_runtime_archive, python_program_compiler):
    """The functions that start a program run no Python code in the child.
    fork_beside_threads.py is about os.fork()."""
    source = tmp_path / "programs_threads.py"
    source.write_text(_PROGRAMS_WITH_THREADS)
    binary = tmp_path / "programs_threads"
    python_program_compiler(str(source), str(binary), backend="self", runtime_archive=str(pcc_runtime_archive))
    ran = subprocess.run([str(binary)], capture_output=True, text=True, timeout=60)
    assert (ran.returncode, ran.stderr) == (0, "")
    assert ran.stdout == "768 0 hi\n\n4\n"


# A module that takes its names from a per-system one, as os does from posix.
_FACADE = {
    "low_unix.py": '''
"""Names of one system.

    indented
"""
import sys as _sys
WIDE = 238328 if _sys.platform == "nowhere" else 308915776
HALF = 2.5 if _sys.platform == "nowhere" else 3.5
COUNT = len("abc")
def stat(path, *, follow=True):
    """Return the status.

      path
        The path.
    """
    return path, follow
def scan(path=None):
    return stat(path)
class Holder:
    def __init__(self, value): self.value = value
class _Hidden(Holder):
    pass
def _install():
    names = globals()
    for number in range(2): names["MADE_" + str(number)] = number
_install()
''',
    "low_windows.py": "WIDE = 1\nONLY_WINDOWS = 2\n",
    "facade.py": '''
import sys
_known = set()
def _exists(name): return name in globals()
if sys.platform != "nowhere":
    name = "unix"
    from low_unix import *
    import low_unix
    names = [n for n in dir(low_unix) if n[0] != "_"]
    del low_unix
elif sys.platform == "nowhere":
    name = "windows"
    from low_windows import *
def _add(function):
    if function in globals(): _known.add(globals()[function])
_add("stat"); _add("scan"); _add("missing")
if _exists("stat"):
    def lookup(path): return stat(path, follow=False)
import low_unix as _low
def hidden(): return _low._Hidden(2).value, [n for n in globals() if "idden" in n]
''',
    "user.py": '''
import facade, low_unix
from facade import WIDE, HALF as half
print(facade.WIDE, WIDE, half, facade.COUNT, facade.MADE_1, facade.name, facade.names)
print(facade.stat in facade._known, facade.stat is low_unix.stat, len(facade._known), facade.lookup("p"))
print(hasattr(facade, "ONLY_WINDOWS"), hasattr(facade, "low_unix"), facade.hidden(), facade.Holder(3).value)
print(repr(low_unix.__doc__), repr(facade.stat.__doc__))
''',
}


@pytest.mark.integration
def test_module_with_the_names_of_another_one(tmp_path, pcc_runtime_archive, python_program_compiler):
    """Object globals keep their value through a star import, an imported
    function is one object, and a module's globals hold no foreign class."""
    for name, text in _FACADE.items():
        (tmp_path / name).write_text(text.lstrip("\n"))
    expected = subprocess.run([sys.executable, str(tmp_path / "user.py")], capture_output=True, text=True, timeout=60)
    assert expected.returncode == 0, expected.stderr
    binary = tmp_path / "user"
    python_program_compiler(str(tmp_path / "user.py"), str(binary), backend="self",
                            runtime_archive=str(pcc_runtime_archive))
    ran = subprocess.run([str(binary)], capture_output=True, text=True, timeout=60)
    assert (ran.returncode, ran.stdout, ran.stderr) == (0, expected.stdout, "")


def test_docstring_indentation_is_cpythons():
    chooser = random.Random(20261224)
    for _ in range(3000):
        text = "".join(chooser.choice("  \t\nab\r") for _ in range(chooser.randrange(14)))
        namespace = {}
        exec("def f():\n " + repr(text), namespace)
        assert clean_docstring(text) == namespace["f"].__doc__, repr(text)


@pytest.mark.parametrize("name", ("posixpath", "ntpath"))
def test_expandvars_without_re_is_cpythons(name, monkeypatch):
    """The two modules differ from CPython's in this function, which would
    bring ``re`` into every program that imports os."""
    reference = importlib.import_module(name)
    tree = ast.parse((_STDLIB / (name + ".py")).read_text(encoding="utf-8"))
    wanted = [node for node in tree.body
              if isinstance(node, ast.FunctionDef) and "vars" in node.name
              or isinstance(node, ast.Assign) and "varchars" in ast.unparse(node.targets[0])]
    namespace = {"os": os}
    exec(compile(ast.Module(wanted, []), name, "exec"), namespace)
    for key, value in (("foo", "BAR"), ("a-b", "dash"), ("{x", "brace"), ("é", "acc")):
        monkeypatch.setenv(key, value)
    chooser = random.Random(7)
    pieces = ("foo", "$", "{", "}", "%", "'", "a", "-", "b", "{x", "é", " ", "\n", "_", "9")
    for _ in range(4000):
        text = "".join(chooser.choice(pieces) for _ in range(chooser.randrange(10)))
        for value in (text, text.encode()):
            assert namespace["expandvars"](value) == reference.expandvars(value), value


def test_providers_follow_the_target(monkeypatch):
    source = (
        'import sys\n'
        'if sys.platform != "win32":\n    from posix import *\n    import _posix_darwin\n'
        'elif sys.platform == "win32":\n    from nt import *\n'
        'if sys.platform == "darwin":\n    import fcntl\nelse:\n    import msvcrt\n'
        'def f():\n    if sys.platform == "win32":\n        import winreg\n'
    )
    for triple, expected, exists in (
        ("arm64-apple-darwin", ("posix", "_posix_darwin", "fcntl", "winreg"), (True, True, False, False)),
        ("x86_64-unknown-linux-gnu", ("posix", "_posix_darwin", "msvcrt", "winreg"), (True, False, True, False)),
        ("x86_64-w64-windows-gnu", ("nt", "msvcrt", "winreg"), (False, False, False, True)),
    ):
        previous = provider_platform.select_provider_platform(triple)
        try:
            text = provider_platform.without_other_platforms_imports(source)
            found = re.findall(r"^\s*(?:import|from) (\w+)", text, re.M)
            assert tuple(name for name in found if name != "sys") == expected
            names = ("posix", "_posix_darwin", "_posix_linux", "nt")
            assert tuple(map(provider_platform.provider_exists, names)) == exists
        finally:
            provider_platform.restore_provider_platform(previous)
    assert provider_platform.provider_exists("json")


def test_main_program_suite_of_a_library_module_adds_no_imports():
    source = 'import bisect\nif __name__ == "__main__":\n    import doctest\n    print(doctest.testmod())\n'
    assert "doctest" not in provider_platform.without_other_platforms_imports(source)
    assert provider_platform.without_other_platforms_imports(source, imported=False) == source


def test_linux_user_database_reads_the_files_service(monkeypatch):
    """The module of the Linux target, over a stand-in for its system calls."""
    files = {
        b"/etc/passwd": (
            b"# comment:x:0:0::/:/bin/sh\n+nis:x:1:1::/:/bin/sh\nshort:x:2:2\nword:x:two:2::/:/bin/sh\n"
            b"first:x:7:8:Gecos,Room:/home/first:/bin/zsh\nalias:x:7:9::/home/alias:\n"
            b"last:*:4294967294:4294967295:\xff::"),
        b"/etc/group": b"root:x:0:\nstaff:x:20:first, alias,\nbad:x:y:\n-nis:x:3:a\n",
    }
    state = {}

    def call(number, *values):
        if number == 257:
            state["rest"] = files[values[1]]
            return 5
        if number == 0:
            count = min(40, len(state["rest"]))
            values[1][:count] = state["rest"][:count]
            state["rest"] = state["rest"][count:]
            return count
        return 0

    system = ModuleType("_posixcall")
    system.AT_FDCWD = -100
    system.call = call
    system.bytes_address = lambda data: data
    system.new_bytes = lambda memory, count: bytes(memory[:count])
    system.identifier_value = lambda number: -1 if number == 4294967295 else number
    system.Buffers = lambda buffers, writable: SimpleNamespace(data=lambda: buffers[0], release=lambda: None)
    monkeypatch.setitem(sys.modules, "_posixcall", system)
    spec = importlib.util.spec_from_file_location("_users_linux", _STDLIB / "_users_linux.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    first = ("first", "x", 7, 8, "Gecos,Room", "/home/first", "/bin/zsh")
    assert module.user_by_id(7) == first and module.user_by_name(b"first") == first
    assert module.users() == [first, ("alias", "x", 7, 9, "", "/home/alias", ""),
                              ("last", "*", 4294967294, -1, "\udcff", "", "")]
    assert module.user_by_name(b"short") is None and module.user_by_id(1) is None
    assert module.groups() == [("root", "x", 0, []), ("staff", "x", 20, ["first", "alias"])]
    assert module.group_by_id(20)[0] == "staff" and module.group_by_name(b"bad") is None


@pytest.mark.parametrize("target", ("x86_64-unknown-linux-gnu", "aarch64-unknown-linux-gnu"))
def test_linux_programs_need_only_the_runtime(target, tmp_path):
    """The closure of os lowers for both machines, and it names no function
    of a C library that the Linux runtime does not have."""
    from pcc.backend.owned_object_emit import emit_owned_object
    from pcc.frontends.python.pipeline import compile_python

    source = tmp_path / "linux_os.py"
    source.write_text("import os, pwd, grp, resource, pty, _posixsubprocess\n"
                      "print(dir(os), pwd.getpwall(), grp.getgrall())\n")
    output = tmp_path / "linux_os.ll"
    compile_python(str(source), str(output), emit_llvm_only=True, recursive_stdlib=True, backend="self",
                   ir_scaffold_mode="on", target_triple=target)
    modules = dict(part.split(" ----\n", 1) for part in output.read_text().split("; ---- module: ")[1:])
    names = ("os", "posix", "_posix_linux", "_posix_system", "_posix_system_linux", "_posix_programs",
             "_posix_programs_linux", "_os_programs", "_os_fwalk", "_users_linux", "_posixcall", "pwd", "grp",
             "resource", "fcntl", "termios", "_termios_linux", "tty", "pty", "_posixsubprocess")
    assert set(names) <= set(modules)
    assert not {"_posix_darwin", "_posix_system_darwin", "_posix_programs_darwin", "_users_darwin", "_termios_darwin", "nt", "re", "warnings", "subprocess"} & set(modules)
    runtime = "".join(path.read_text(encoding="utf-8") for path in (_ROOT / "pcc/runtime/py").glob("*.py"))
    for name in names:
        for symbol in re.findall(r"^declare [^@\n]*@\"?([A-Za-z_][\w.]*)", modules[name], re.M):
            # A declaration alone, without a use, links nothing.
            used = len(re.findall("@\"?" + re.escape(symbol) + r"\b", modules[name])) > 1
            if used and not symbol.startswith(("llvm.", "user_", "_pcc_", ".")):
                assert '"' + symbol + '"' in runtime, name + " needs " + symbol
    assert emit_owned_object(modules["_posix_system_linux"], target)
