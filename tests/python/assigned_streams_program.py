"""Assigning to sys.stdin, sys.stdout and sys.stderr."""
import contextlib
import io
import sys
from sys import stdout as imported


class Recorder:
    def __init__(self):
        self.calls = []

    def write(self, text):
        self.calls.append(text)
        return len(text)

    def flush(self):
        self.calls.append("<flush>")


class Broken:
    def write(self, text):
        raise ValueError("cannot write " + repr(text))


def show(*values):
    print("shown", *values, sep="-")


real = sys.stdout
sys.stdout = io.StringIO()
print("a", 1, end="!\n")
print()
print([1, "two", 3.5])
print(sys.stdout.write("direct\n"))
print("to", file=sys.stdout)
show(1, 2)
imported.write("the imported name keeps the first stream\n")
imported.flush()
text = sys.stdout.getvalue()
sys.stdout = real
print(repr(text), imported is real)

recorder = Recorder()
sys.stdout = recorder
print("x", 2, flush=True)
print(*"ab", flush=True)
print("quiet", flush=False)
sys.stdout.flush()
sys.stdout.write("w")
sys.stdout = sys.__stdout__
print(recorder.calls)
print(sys.stdout is real, sys.stdout is sys.__stdout__)

recorder = Recorder()
sys.stderr = recorder
print("error", 1, file=sys.stderr, flush=True)
sys.stderr.write("more")
sys.stderr.flush()
sys.stderr = sys.__stderr__
print(recorder.calls)

sys.stdout = Broken()
problems = []
for value in (1, "text", None):
    try:
        print(value)
    except ValueError as error:
        problems.append(str(error))
try:
    print(1, 2)
except ValueError as error:
    problems.append(str(error))
sys.stdout = None
print("nowhere", 1)
print("nowhere")
sys.stdout = real
print(problems)

del sys.stdout
missing = []
try:
    print("no stream")
except RuntimeError as error:
    missing.append(str(error))
try:
    sys.stdout
except AttributeError as error:
    missing.append(str(error))
sys.stdout = sys.__stdout__
print(missing)

sys.stdin = io.StringIO("first line\nsecond line\nthird")
print(repr(sys.stdin.readline()), input(), [line for line in sys.stdin])


def assigned_in_function():
    import sys as own

    captured = io.StringIO()
    own.stdout = captured
    print("to the function's stream")
    own.stdout.write("and again\n")
    same = own.stdout is captured
    own.stdout = own.__stdout__
    return same, captured.getvalue()


def assigned_on_the_object(module):
    captured = io.StringIO()
    module.stdout = captured
    print("to the object's stream")
    setattr(module, "stdout", module.__stdout__)
    return captured.getvalue()


print(assigned_in_function(), sys.stdout is sys.__stdout__)
print(repr(assigned_on_the_object(sys)), repr(assigned_on_the_object(sys.modules["sys"])), sys.stdout is sys.__stdout__)
sys.stdin = sys.__stdin__

captured = io.StringIO()
with contextlib.redirect_stdout(captured) as target:
    print("captured", target is captured)
    with contextlib.redirect_stdout(sys.__stdout__):
        print("shown again")
    show("inside")
    try:
        with contextlib.redirect_stderr(captured):
            print("error text", file=sys.stderr)
            raise KeyError("left")
    except KeyError as error:
        print("after", error)
print(repr(captured.getvalue()), sys.stdout is real, sys.stderr is sys.__stderr__)
