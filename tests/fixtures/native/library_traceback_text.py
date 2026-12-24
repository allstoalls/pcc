"""traceback: errors of source text, colours, code objects of frames."""
import io
import traceback


def failure(source, mode="exec"):
    try:
        exec(compile(source, "<text>", mode), {})
    except BaseException as error:
        return error


for source in ("fro x in y:\n    pass\n", "whille True:\n    pass\n", "a b\n", "x = (\n", "def f():\nreturn 1\n",
               "1 = 2\n", "clas A:\n    pass\n", "imprt os\n", "return 1\n", "x = 1 +\n", "print 'a'\n",
               "if x\n    pass\n", "async dfe f():\n    pass\n"):
    error = failure(source)
    print("".join(traceback.format_exception_only(error)))
print("".join(traceback.format_exception(failure("def f(x):\n    return x.y\n\nf(3)\n"))[1:]))
print("".join(traceback.format_exception(failure("import os\nos.pth\n"))[1:]))
print("".join(traceback.format_exception(failure("value = 1\nvaleu\n"))[1:]))


def scale(factor, *rest, option=None, **more):
    total = factor + 1
    del option
    return total + missing


try:
    scale(1)
except NameError as error:
    kept = error
text = "".join(traceback.format_exception(kept, colorize=True))
print(repr(text))
print(repr("".join(traceback.format_exception_only(failure("a b\n"), colorize=True))))
print(repr("".join(traceback.format_list(traceback.extract_tb(kept.__traceback__)))))
stream = io.StringIO()
traceback.print_exception(ValueError("x"), file=stream)
print(repr(stream.getvalue()))
frame = kept.__traceback__.tb_next.tb_frame
code = frame.f_code
print(code is scale.__code__, code.co_name, code.co_qualname, code.co_varnames, code.co_argcount,
      code.co_nlocals, code.co_cellvars, code.co_freevars, frame.f_globals is globals())


def maker(first, second):
    third = first
    fourth = second
    return lambda: first + third


for function in (maker, maker(1, 2)):
    code = function.__code__
    print(code.co_varnames, code.co_nlocals, code.co_cellvars, code.co_freevars)
generator = (item for item in range(3))
print(generator.gi_code.co_varnames[:1], generator.gi_code.co_name)
summary = traceback.FrameSummary("name.py", 3, "work", line="  x = 1  ", locals={"a": 1, "b": "t"}, lookup_line=False)
print(summary, summary.line, summary.locals, summary.end_lineno, summary.colno, summary.end_colno)
stack = traceback.StackSummary.from_list([summary, ("other.py", 9, "go", "y = 2")])
print("".join(stack.format()))
print(traceback.StackSummary.from_list([("a.py", 1, "f", "pass")] * 6).format())
placed = traceback.FrameSummary("name.py", 3, "work", line="    total = alpha + beta(gamma)", end_lineno=3, colno=12, end_colno=31)
print("".join(traceback.StackSummary.from_list([placed]).format()))
wide = traceback.FrameSummary("name.py", 3, "work", line="    x = '\u6f22\u5b57' + value", end_lineno=3, colno=15, end_colno=20)
print("".join(traceback.StackSummary.from_list([wide]).format()))
