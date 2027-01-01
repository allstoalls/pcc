"""``__reduce__`` and ``__setstate__`` of the exception classes.

pickle and copy call them, and a class statement can bind one of another class:
``__reduce__ = BaseException.__reduce__``.
https://docs.python.org/3/library/pickle.html#object.__reduce__
"""
from tests.python.program_comparison import assert_same_as_cpython


PROGRAM = '''
import copy
import pickle


def show(call):
    try:
        print(call())
    except Exception as error:
        print(type(error).__name__, error)


for kind in (BaseException, Exception, OSError, ValueError, ImportError, AttributeError, SystemExit):
    print(kind.__name__, type(kind.__reduce__).__name__, type(kind.__setstate__).__name__,
          kind.__reduce__ is BaseException.__reduce__, kind.__setstate__ is BaseException.__setstate__,
          [name for name in ("__reduce__", "__setstate__", "__getstate__") if name in kind.__dict__])


class Two(Exception):
    def __init__(self, a, b):
        super().__init__(a, b)
        self.a = a


class Connector(OSError):
    """OSError.__reduce__ adds the file names."""

    def __init__(self, key, error):
        super().__init__(error.errno, error.strerror, "file")
        self.args = (key, error)

    __reduce__ = BaseException.__reduce__


class Own(Exception):
    def __init__(self, first, *, second):
        super().__init__(first)
        self.second = second

    def __reduce__(self):
        return made_again, (self.args[0], self.second)


def made_again(first, second):
    return Own(first, second=second + 1)


two = Two(1, 2)
show(lambda: two.__reduce__())
show(lambda: BaseException.__reduce__(two))
show(lambda: two.__setstate__({"b": 4}) or two.b)
show(lambda: BaseException.__setstate__(two, {"c": 5, "args": (7,)}) or (two.c, two.args))
show(lambda: two.__setstate__(None))
show(lambda: two.__setstate__(3))
show(lambda: two.__setstate__({3: 4}))
show(lambda: BaseException.__reduce__(3))
show(lambda: OSError.__reduce__(two))
show(lambda: BaseException.__reduce__())
show(lambda: OSError(1, "x", "file").__reduce__())
show(lambda: OSError.__reduce__(OSError(1, "x", "file", None, "other")))
show(lambda: OSError(1).__reduce__())
show(lambda: BaseException.__reduce__(OSError(1, "x", "file")))
show(lambda: Connector("k", OSError(3, "m")).__reduce__())
show(lambda: ImportError("m", name="n", path="p").__reduce__())
show(lambda: ImportError("m").__reduce__())
show(lambda: BaseException.__reduce__(ImportError("m", name="n")))
show(lambda: AttributeError("m", name="n", obj=3).__reduce__())
show(lambda: AttributeError("m").__getstate__())
show(lambda: AttributeError.__getstate__(AttributeError("m", name="n")))
show(lambda: [value.__getstate__() for value in (ValueError(1), 3, "s", None)])

for error in (Two(1, 2), Connector("k", OSError(3, "m")), OSError(2, "gone", "a", None, "b"), ImportError("m", name="n"),
              AttributeError("m", name="n"), Own(1, second=2), KeyError("k")):
    for again in (copy.copy(error), copy.deepcopy(error), pickle.loads(pickle.dumps(error))):
        print(type(again).__name__, again is error, again.args, sorted(vars(again).items()),
              getattr(again, "filename", None), getattr(again, "name", None))
'''


def test_programs_print_what_cpython_prints(tmp_path, pcc_runtime_archive, python_program_compiler):
    assert_same_as_cpython(tmp_path, {"main.py": PROGRAM}, python_program_compiler, pcc_runtime_archive)
