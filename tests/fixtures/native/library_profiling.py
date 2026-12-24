"""cProfile, profile and pstats over source that runs through exec().

The timer counts its calls, so that the times are the same in every run.
Compiled code gives no events: the calls that the profiler's own code makes
(exec, disable, __exit__) are only in CPython's report and left out here.
"""
import cProfile
import contextlib
import io
import marshal
import os
import profiling
import profiling.tracing
import pstats
import tempfile
import warnings

with warnings.catch_warnings(record=True) as caught:
    warnings.simplefilter("always")
    import profile
print([str(warning.message) for warning in caught])

OWN = "disable", "exec", "__exit__", "function calls", "List reduced"

SOURCE = '''\
def fib(n):
    return n if n < 2 else fib(n - 1) + fib(n - 2)

def numbers(count):
    for i in range(count):
        yield i

class Shape:
    def __init__(self, sides):
        self.sides = sides

    def __len__(self):
        return self.sides

def failing():
    raise ValueError

def main():
    found = [fib(5), sum(numbers(4)), len(Shape(3))]
    found.append(sorted([3, 1, 2], key=lambda value: -value))
    try:
        failing()
    except ValueError:
        found.append("a-b".split("-"))
    return found
'''


class Ticks:
    def __init__(self):
        self.count = 0

    def __call__(self):
        self.count += 1
        return self.count


def leaf(value):
    return value


def report(profiler, *order):
    out = io.StringIO()
    stats = pstats.Stats(profiler, stream=out).strip_dirs().sort_stats(*order)
    stats.print_stats()
    stats.print_callers("fib|numbers")
    stats.print_callees("main")
    print("\n".join(line.rstrip() for line in out.getvalue().splitlines() if not any(name in line for name in OWN)))


def named(entry):
    return entry.code if isinstance(entry.code, str) else entry.code.co_name


def counted(profiler):
    return sorted((entry.callcount, entry.reccallcount, named(entry), bool(entry.calls))
                  for entry in profiler.getstats() if not any(name in named(entry) for name in OWN))


names = {"leaf": leaf}
exec(compile(SOURCE, "shapes.py", "exec"), names)

for kind in cProfile, profiling.tracing:
    profiler = kind.Profile(Ticks(), 0.001)
    print(profiler.runcall(names["main"]))
    report(profiler, "name", "line")

profiler = cProfile.Profile(Ticks(), 1.0)
profiler.runctx("main()\nleaf(3)", names, names)
print(counted(profiler))
first = next(e for e in profiler.getstats() if getattr(e.code, "co_name", "") == "fib")
print(first[1:3], first.callcount, first.calls[0].reccallcount, type(first).__name__, type(first.calls[0]).__name__)
profiler.clear()
print(profiler.getstats())

for arguments in {"builtins": False}, {"subcalls": False}:
    profiler = cProfile.Profile(Ticks(), 1.0, **arguments)
    with profiler:
        exec("main()", names)
    print(arguments, counted(profiler))

active = cProfile.Profile()
active.enable()
try:
    cProfile.Profile().enable()
except ValueError as error:
    print("ValueError", error)
active.disable()

print("== profile")
for text in "main()", "fib(3)":
    old = profile.Profile(Ticks(), bias=0)
    old.runctx(text, names, names)
    old.create_stats()
    print(sorted((name, calls[:2]) for (file, line, name), calls in old.stats.items() if file == "shapes.py"))

with tempfile.TemporaryDirectory() as directory:
    path = os.path.join(directory, "saved")
    with contextlib.redirect_stdout(io.StringIO()):
        cProfile.runctx("main()", names, names, path)
    with open(path, "rb") as file:
        saved = marshal.load(file)
    print(sorted((key[2], value[:2]) for key, value in saved.items() if key[0] == "shapes.py"))
    loaded = pstats.Stats(path)
    calls = loaded.total_calls
    loaded.add(path)
    print(len(loaded.stats) == len(saved), loaded.total_calls == 2 * calls)
print(profiling.__all__, profiling.tracing.__all__, profiling.tracing.label("text"),
      profiling.tracing.label(names["fib"].__code__))
