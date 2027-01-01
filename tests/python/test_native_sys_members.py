"""The members of the sys module."""
import os
import subprocess
import sys

import pytest

from pcc.frontends.python.pipeline import compile_python

pytestmark = pytest.mark.integration

VERSION = r'''
import sys
print(sys.version_info >= (3, 8), sys.version_info[:2] == (3, 15), sys.version_info.releaselevel, sys.version_info.major, len(sys.version_info), tuple(sys.version_info)[3:])
print(sys.version_info[0], sys.version_info == (3, 15, sys.version_info.micro, "final", 0), "%d.%d" % sys.version_info[:2])
major, minor = sys.version_info[:2]
print(major, minor, isinstance(sys.version_info, tuple), type(sys.version_info).__name__)
print(sys.version_info)
'''

FLAGS = r'''
import sys
print(sys.flags.optimize, sys.flags.verbose, sys.flags.utf8_mode, sys.flags.dev_mode, sys.flags.bytes_warning, sys.flags.debug, sys.flags.interactive, sys.flags.no_site, sys.flags.isolated, sys.flags.quiet, sys.flags.safe_path)
print(type(sys.flags).__name__, sys.flags[2], len(sys.flags))
print(sys.flags)
'''

NUMBERS = r'''
import sys
print(sys.float_info.max, sys.float_info.epsilon, sys.float_info.dig, sys.float_info.min, sys.float_info.mant_dig, sys.float_info)
print(sys.maxunicode, sys.hash_info.width, sys.hash_info.modulus, sys.hash_info.inf, sys.int_info.bits_per_digit, sys.float_repr_style)
'''

COUNTS = r'''
import sys
print(sys.getsizeof(1) > 0, sys.getsizeof([0] * 100) > sys.getsizeof([]), sys.getsizeof("abc") > 0)
print(sys.getrefcount(object()) >= 1, sys.is_finalizing(), sys.getswitchinterval())
sys.setswitchinterval(0.01); print(sys.getswitchinterval())
'''

HOOKS = r'''
import sys
print(sys.gettrace(), sys.getprofile(), sys.dont_write_bytecode, sys.warnoptions, sys._xoptions, sys.platlibdir)
print(type(sys.prefix).__name__, type(sys.base_prefix).__name__, type(sys.exec_prefix).__name__, "json" in sys.stdlib_module_names, "sys" in sys.builtin_module_names, type(sys.stdlib_module_names).__name__)
print(sys.get_int_max_str_digits(), sys.byteorder, sys.api_version, sys.hexversion == (3 << 24 | 15 << 16 | sys.version_info[2] << 8 | 0xf0), type(sys.copyright).__name__)
'''

EXCEPTHOOK = r'''
import sys
def hook(t, v, tb):
    print("hook", t.__name__, v, tb is not None)
sys.excepthook = hook
print(sys.excepthook is hook, sys.__excepthook__ is not hook)
raise ValueError("x")
'''

FRAMES = r'''
import sys
def f(): return sys._getframemodulename(), sys._getframemodulename(1), sys._getframe().f_code.co_name
print(f())
sys.displayhook(3); sys.displayhook(None)
print(sys.modules["__main__"].__name__, sys.modules[__name__] is sys.modules["__main__"], "sys" in sys.modules, sys.__name__)
print(sys.implementation.name in ("pcc", "cpython"), sys.implementation.version[:2], hasattr(sys, "gettotalrefcount"), hasattr(sys, "exc_clear"))
'''

MEMBERS = r'''
import sys
try: sys.nothing
except AttributeError as e: print(e)
print(getattr(sys, "ps1", None), getattr(sys, "frozen", False), getattr(sys, "_MEIPASS", 1), sys.platform.startswith("darwin"))
sys.stdout.write("a\n"); print(sys.stdout.encoding, sys.stdin.encoding, sys.stdout.isatty(), sys.stderr.name, sys.stdout.name, sys.stdout.fileno())
print(sys.getdefaultencoding(), sys.getfilesystemencoding(), sys.maxsize, sys.intern("a") is sys.intern("a"))
sys.setrecursionlimit(500); print(sys.getrecursionlimit())
'''

STREAMS = r'''
import sys
class Out:
    def __init__(self): self.t = []
    def write(self, s): self.t.append(s); return len(s)
    def flush(self): pass
o = Out(); old = sys.stdout; sys.stdout = o
print("hello"); sys.stdout = old
print(o.t, sys.stdout is sys.__stdout__)
import atexit
atexit.register(print, "bye")
sys.exit(3)
'''


def run(tmp_path, program, returncode=0):
    source = tmp_path / "program.py"
    source.write_text(program)
    executable = tmp_path / "program"
    compile_python(str(source), str(executable))
    environment = {name: value for name, value in os.environ.items() if not name.startswith("PYTHON")}
    expected = subprocess.run(
        [sys.executable, str(source)], cwd=tmp_path, env=environment, capture_output=True, text=True, timeout=60)
    result = subprocess.run(
        [str(executable)], cwd=tmp_path, env=environment, capture_output=True, text=True, timeout=60)
    assert expected.returncode == returncode, expected.stderr
    assert result.returncode == returncode, result.stderr
    assert result.stdout == expected.stdout


@pytest.mark.parametrize(
    "program",
    [VERSION, FLAGS, NUMBERS, COUNTS, HOOKS, FRAMES, MEMBERS],
    ids=["version", "flags", "numbers", "counts", "hooks", "frames", "members"],
)
def test_sys_members(tmp_path, program):
    run(tmp_path, program)


def test_bytecode_environment_reaches_source_imports(tmp_path, pcc_runtime_archive, python_program_compiler):
    source = tmp_path / "source_import.py"
    source.write_text('''
import importlib
import sys

def main():
    sys.path.insert(0, sys.argv[1])
    loaded = importlib.import_module(sys.argv[2])
    print(loaded.answer(), sys.flags.dont_write_bytecode, sys.dont_write_bytecode, sys.pycache_prefix)
    print(loaded.__spec__.cached.replace(sys.implementation.cache_tag, "TAG"))

main()
''', encoding="utf-8")
    executable = tmp_path / "source_import"
    python_program_compiler(str(source), str(executable), backend="self", runtime_archive=str(pcc_runtime_archive))
    # Each source becomes available only after the program has been compiled.
    for i, setting in enumerate((None, "", "0", "1", "false", " +000", "0 ")):
        case = tmp_path / str(i)
        case.mkdir()
        (case / "payload.py").write_text("def answer(): return 42\n", encoding="utf-8")
        env = {k: v for k, v in os.environ.items() if not k.startswith("PYTHON")}
        if setting is not None:
            env["PYTHONDONTWRITEBYTECODE"] = setting
            env["PYTHONPYCACHEPREFIX"] = str(case / "private cache") if setting else ""
        options = dict(env=env, cwd=case, timeout=60, text=True, capture_output=True)
        args = [str(case), "payload"]
        expected = subprocess.run([sys.executable, "-S", str(source), *args], **options)
        actual = subprocess.run([str(executable), *args], **options)
        assert (expected.returncode, expected.stderr) == (0, "")
        assert (actual.returncode, actual.stdout, actual.stderr) == (0, expected.stdout, ""), setting
        cached = list(case.rglob("payload.pcc-*.pyc"))
        assert bool(cached) == bool(list(case.rglob("payload.cpython-*.pyc"))), setting
        if env.get("PYTHONPYCACHEPREFIX"):
            assert not (case / "__pycache__").exists()


def test_replaced_excepthook(tmp_path):
    run(tmp_path, EXCEPTHOOK, 1)


def test_replaced_stdout_and_exit(tmp_path):
    run(tmp_path, STREAMS, 3)
