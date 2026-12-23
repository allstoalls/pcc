"""contextlib's ExitStack and stream redirection; every line must agree with CPython."""
import contextlib
import io
import os
import sys
import tempfile


class Manager:
    def __init__(self, name, suppress=False, error=None):
        self.name, self.suppress, self.error = name, suppress, error

    def __enter__(self):
        print("enter", self.name)
        return self.name

    def __exit__(self, kind, value, trace):
        print("exit", self.name, kind.__name__ if kind else None, repr(value), trace is None)
        if self.error is not None:
            raise self.error
        return self.suppress


def chain(error):
    names = []
    while error is not None:
        names.append(repr(error))
        error = error.__context__
    return names


def attempt(label, action):
    try:
        print(label, action())
    except BaseException as error:
        print(label, "raised", chain(error))


def ordered():
    with contextlib.ExitStack() as stack:
        print(stack.enter_context(Manager("a")), stack.push(Manager("b")).name)
        print(stack.callback(print, "called", 1, sep="-") is print)

        @stack.push
        def last(kind, value, trace):
            print("function", kind)
    return "left"


def suppressed():
    with contextlib.ExitStack() as stack:
        stack.enter_context(Manager("outer"))
        stack.enter_context(Manager("inner", suppress=True))
        raise ValueError("lost")
    return "suppressed"


def replaced():
    with contextlib.ExitStack() as stack:
        stack.enter_context(Manager("plain"))
        stack.enter_context(Manager("second", error=KeyError("two")))
        stack.enter_context(Manager("first", error=IndexError("one")))
        raise ValueError("start")


def recovered():
    with contextlib.ExitStack() as stack:
        stack.enter_context(Manager("stops", suppress=True))
        stack.enter_context(Manager("fails", error=OSError("bad")))
    return "recovered"


def callback_error():
    with contextlib.ExitStack() as stack:
        stack.callback(int, "x")


def handled_outside():
    try:
        raise LookupError("before")
    except LookupError:
        with contextlib.ExitStack() as stack:
            stack.enter_context(Manager("inside", error=TypeError("during")))
            raise ValueError("body")


def moved():
    with contextlib.ExitStack() as stack:
        stack.enter_context(Manager("kept"))
        kept = stack.pop_all()
        print("moved", type(kept).__name__, kept is stack)
    print("still open")
    kept.close()
    kept.close()
    return "closed"


for case in (ordered, suppressed, replaced, recovered, callback_error, handled_outside, moved):
    attempt(case.__name__, case)
try:
    contextlib.ExitStack().enter_context(5)
except TypeError as error:
    print("not a manager", error)

with tempfile.TemporaryDirectory() as folder:
    path = os.path.join(folder, "file")
    with contextlib.ExitStack() as stack:
        stream = stack.enter_context(open(path, "w"))
        stream.write("text")
    with open(path) as again:
        print(stream.closed, again.read())

target = io.StringIO()
redirect = contextlib.redirect_stdout(target)
with redirect as stream:
    print("captured")
    with redirect:
        print("twice")
    print("once", stream is target)
print(repr(target.getvalue()))
with contextlib.redirect_stderr(io.StringIO()) as errors:
    print("to stderr", file=sys.stderr)
print(repr(errors.getvalue()))
with contextlib.suppress(KeyError, ValueError) as nothing:
    print(nothing)
    raise KeyError("x")
with contextlib.closing(io.StringIO("y")) as stream:
    print(stream.read())
print(stream.closed)
here = os.getcwd()
folder = os.path.realpath(tempfile.mkdtemp())
change = contextlib.chdir(folder)
with change as nothing:
    print(nothing, os.path.realpath(os.getcwd()) == folder)
    with change:
        print(os.path.realpath(os.getcwd()) == folder)
    print(os.path.realpath(os.getcwd()) == folder)
print(os.getcwd() == here)
