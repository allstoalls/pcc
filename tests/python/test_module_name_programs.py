"""What a module's names stand for in the rest of the program.

Attributes assigned to ``sys`` reach every module, ``import os.path`` binds
``os``, and the typing constructs a module imports are its attributes.
https://docs.python.org/3/reference/import.html
https://docs.python.org/3/library/sys.html
"""
import pytest

from tests.python.program_comparison import assert_same_as_cpython


SYS = '''
import sys
import shown
print(shown.small())
sys.executable = "/one"
sys.maxsize = 3
sys.byteorder, sys.prefix = "little", "/p"
sys.version_info = (9, 9)
sys.version: str = "nine"
sys.maxunicode += 1
shown.show("after")
print(sys.executable, sys.maxsize, sys.version_info, sys.version, sys.maxunicode)
print(shown.small(), shown.WORD)
saved, sys.platform = sys.platform, "plan9"
shown.show("platform")
sys.platform = saved
print(sys.platform == saved, sys.exit is not None)
del sys.maxunicode
try:
    print(sys.maxunicode)
except AttributeError as error:
    print("gone", error)
'''
SHOWN = '''
import sys
WORD = sys.maxsize


def show(tag):
    print(tag, sys.executable, sys.maxsize, sys.platform, sys.byteorder, sys.prefix, sys.version_info[:2], sys.version, sys.maxunicode)
    print([sys.executable for _ in range(2)], sys.executable == "/one", sys.maxsize + 1, f"{sys.platform}")


def small():
    return sys.maxsize > 2 ** 32 if sys.byteorder == "little" else None
'''
OS_PATH = '''
import os.path
import os.path as p
from os.path import split, join as j


def f(v):
    return os.path.split(v), p.split(v), split(v), j(v, v), os.path.basename(v), os.sep


print(f(b"/a/b"), f("/a/b"))


def g():
    import os.path
    return os.path.split(b"/a/b")


def h():
    from os.path import split
    return split(b"/a/b")


def k():
    global os
    import os.path
    return os.path.split(b"/a/b")


class T:
    x = os.path.split(b"c/d")
    def m(self): return os.path.split(self.v), [os.path.split(q) for q in (b"r/s",)], (lambda: os.path.split(b"t/u"))()


t = T(); t.v = b"/e/f"
print(g(), h(), k(), T.x, t.m())
'''
TYPING = '''
import names
from names import Generic, Protocol, TypeVar

print(names.TypeVar, names.Generic, names.Protocol, names.Later)
print(TypeVar, Generic, Protocol, TypeVar("T"))
'''
TYPING_NAMES = '''
import sys
from typing import Generic, Protocol, TypeVar

if sys.version_info >= (3, 13):
    from typing import TypeVar as Later
else:
    Later = None
'''
BUILTINS = '''
import builtins
from builtins import ExceptionGroup, frozendict as frozen, len as size, sentinel

MARK = sentinel("MARK")
print(frozen(b=2)["b"], MARK, size("ab"), builtins.frozendict is frozen, ExceptionGroup is builtins.ExceptionGroup)


def inner():
    from builtins import frozendict, sorted as ordered
    return frozendict(ordered([(2, 3), (1, 2)]))


print(inner())
try:
    from builtins import nothing
except ImportError as error:
    print(error)
print(sorted(name for name in dir(builtins) if not name.startswith("__")))
print(ImportCycleError.__mro__, PythonFinalizationError.__mro__, builtins.PythonFinalizationError("late"))
'''
WARN_OPTIONS = '''
import sys
import warnings

print(sys.warnoptions)
for category in (UserWarning, DeprecationWarning, RuntimeWarning, ResourceWarning):
    try:
        warnings.warn("text", category)
        print("passed", category.__name__)
    except Warning as error:
        print(type(error).__name__, error)
'''
DESCRIPTIONS = '''
"""Doc."""
import renamed
import written
print(__doc__, __name__)


def extend():
    global __doc__
    __doc__ = (__doc__ + " More." if __doc__ is not None else None)


def rename():
    global __name__
    __name__ = __name__ + "!"
    return __name__


extend()
print(__doc__, globals()["__doc__"], rename(), __name__)
print(renamed.seen, renamed.__name__, renamed.__package__, renamed.__doc__)
print(written.__doc__, written.old)
'''
RENAMED = '''
seen = []


def change():
    global __doc__, __name__, __package__
    seen.append((__doc__, __name__, __package__))
    __doc__ = "set"
    __name__ = 5
    seen.append(__name__ + 1)
    __package__ = None


change()
seen.append((__doc__, __name__))
'''
WRITTEN = '''"""First."""
old = __doc__
__doc__ = old + " Second."
'''
# Builtin classes that are written in Python, bound again by a module, and
# the subscripted classes of contextvars.
CLASSES = '''
import builtins
import contextvars
from typing import Optional

A = contextvars.ContextVar[Optional[str]]("A", default=None)
print(A.get(), A.name, type(A).__name__)
print(contextvars.ContextVar[int], contextvars.Token[int])
BaseExceptionGroup = BaseExceptionGroup
ExceptionGroup = ExceptionGroup
print(BaseExceptionGroup, ExceptionGroup, BaseExceptionGroup is builtins.BaseExceptionGroup)
try:
    raise ExceptionGroup("g", [ValueError(1), TypeError(2)])
except* ValueError as group:
    print(group.exceptions)
except* TypeError as group:
    print(group.exceptions)
print([BaseExceptionGroup, ExceptionGroup][1]("m", [OSError(3)]).split(OSError))
'''
PROGRAMS = {
    "sys": {"main.py": SYS, "shown.py": SHOWN}, "os_path": {"main.py": OS_PATH},
    "typing": {"main.py": TYPING, "names.py": TYPING_NAMES}, "builtins": {"main.py": BUILTINS},
    "descriptions": {"main.py": DESCRIPTIONS.lstrip(), "renamed.py": RENAMED, "written.py": WRITTEN},
    "classes": {"main.py": CLASSES},
}


@pytest.mark.parametrize("name", PROGRAMS)
def test_programs_print_what_cpython_prints(tmp_path, pcc_runtime_archive, python_program_compiler, name):
    assert assert_same_as_cpython(tmp_path, PROGRAMS[name], python_program_compiler, pcc_runtime_archive)


@pytest.mark.parametrize("options", ("", "error", "ignore", "error::DeprecationWarning,,ignore::UserWarning", "once::nothing.Such,error::ResourceWarning"))
def test_the_environment_sets_warning_options(tmp_path, pcc_runtime_archive, python_program_compiler, options):
    assert assert_same_as_cpython(tmp_path, {"main.py": WARN_OPTIONS}, python_program_compiler, pcc_runtime_archive,
                                  {"PYTHONWARNINGS": options})
