"""traceback over compiled frames: extraction, formatting, chains, groups."""
import io
import sys
import traceback


class Point:
    def __init__(self):
        self.value = 1
        self._hidden = 2

    def scale(self, factor):
        return self.vale * factor

    def total(self):
        amount = 3
        return amuont + 1

    def name(self):
        return scale(2)


def fail(count):
    if count:
        return fail(count - 1)
    raise ValueError("deep", count)


def chained():
    try:
        {}["missing"]
    except KeyError as error:
        raise RuntimeError("second") from error


def implicit():
    try:
        int("x")
    except ValueError:
        return undefined_name


def show(action):
    try:
        action()
    except BaseException as error:
        text = traceback.format_exc()
        assert text == "".join(traceback.format_exception(error))
        assert text == "".join(traceback.format_exception(type(error), error, error.__traceback__))
        print(text)
        return error


def groups():
    def leaf(kind, text):
        try:
            raise kind(text)
        except kind as error:
            error.add_note("a note\nof two lines")
            return error
    inner = ExceptionGroup("inner", [leaf(TypeError, "t")])
    raise ExceptionGroup("outer", [leaf(ValueError, "v\nw"), inner, leaf(OSError, "o")])


point = Point()
for action in (lambda: fail(6), lambda: fail(1), chained, implicit, groups, lambda: point.scale(2),
               point.total, point.name, lambda: point.valeu, lambda: [].push(1), lambda: "a".toUpperCase(),
               lambda: (1, 2).append(3), lambda: prnt("x"), lambda: random.randint(1, 2),
               lambda: __import__("maths"), lambda: "a" + 1, lambda: point.hidden):
    show(action)
try:
    from sys import versoin
except ImportError as error:
    print(traceback.format_exc())
error = show(lambda: fail(1))
summary = traceback.extract_tb(error.__traceback__)
print(type(summary).__name__, len(summary), [(f.name, f.lineno, f.line) for f in summary])
first = summary[0]
print(first, len(first), tuple(first)[1:], first[2], first == tuple(first), first == first, first != 3)
print([f.name for f in traceback.extract_tb(error.__traceback__, limit=1)],
      [f.name for f in traceback.extract_tb(error.__traceback__, limit=-1)])
print(traceback.format_list([("file.py", 3, "work", "x = 1"), ("file.py", 4, "work", None)]))
print(traceback.format_tb(error.__traceback__, 1))
print([(frame.f_code.co_name, line) for frame, line in traceback.walk_tb(error.__traceback__)])
stream = io.StringIO()
traceback.print_tb(error.__traceback__, limit=2, file=stream)
traceback.print_exception(error, limit=0, file=stream)
traceback.print_exception(error, limit=-1, chain=False, file=stream)
print(stream.getvalue())
print(traceback.format_exception_only(error), traceback.format_exception_only(ValueError, ValueError("v")))
print(traceback.format_exception_only(ExceptionGroup("g", [ValueError(1), TypeError("a\nb")]), show_group=True))
print(traceback.format_exception(None), traceback.format_exc())
for wrong in ((3,), (ValueError, ValueError(1))):
    try:
        traceback.format_exception(*wrong)
    except (TypeError, ValueError) as problem:
        print(type(problem).__name__, problem)
te = traceback.TracebackException.from_exception(error, capture_locals=False)
print(te, te.exc_type_str, te.__cause__, te.__suppress_context__, len(te.stack), te == traceback.TracebackException.from_exception(error))
print(list(te.format())[-1:], list(te.format_exception_only()))


def outer():
    return inner()


def inner():
    stack = traceback.extract_stack()
    print([(f.name, f.lineno) for f in stack], [f.name for f in traceback.extract_stack(limit=1)])
    print("".join(traceback.format_stack()))
    print([(frame.f_code.co_name, line) for frame, line in traceback.walk_stack(None)][-2:])
    traceback.print_stack(file=sys.stdout, limit=1)


outer()


class Broken(Exception):
    def __str__(self):
        raise ValueError


print(traceback.format_exception_only(Broken()))
noted = ValueError("x")
noted.__notes__ = 5
print(traceback.format_exception_only(noted))
noted.__notes__ = ["one", 2, Broken()]
print(traceback.format_exception_only(noted))
syntax = SyntaxError("bad", ("file.py", 3, 5, "  a b c\n", 3, 7))
print("".join(traceback.format_exception_only(syntax)))
print("".join(traceback.format_exception_only(SyntaxError("worse", ("file.py", 3, None, "text")))))
print("".join(traceback.format_exception_only(SyntaxError(None))))
tb = error.__traceback__
while tb.tb_next:
    tb = tb.tb_next
code = tb.tb_frame.f_code
print(code is fail.__code__, code.co_firstlineno, code.co_varnames, tb.tb_frame.f_globals is globals(), tb.tb_lineno)
traceback.clear_frames(tb)
sys.last_exc = ValueError("the last")
stream = io.StringIO()
traceback.print_last(file=stream)
print(stream.getvalue())
