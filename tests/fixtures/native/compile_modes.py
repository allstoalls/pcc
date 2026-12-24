"""compile() with its modes, flags and optimization, as an interactive reader uses it."""
import ast
import sys
import threading
import warnings

ALLOW_INCOMPLETE_INPUT = 0x4000
DONT_IMPLY_DEDENT = 0x200
ANNOTATIONS = 0x1000000


def describe(error):
    return type(error).__name__, error.args


def show(source, mode="exec", flags=0, optimize=-1):
    try:
        code = compile(source, "<case>", mode, flags, True, optimize)
    except SyntaxError as error:
        print(repr(source), mode, hex(flags), describe(error))
        return None
    print(repr(source), mode, hex(flags), code.co_name, hex(code.co_flags), code.co_firstlineno)
    return code


def complete(source):
    """Whether an interactive reader runs ``source``, asks for more or refuses it."""
    flags = ALLOW_INCOMPLETE_INPUT | DONT_IMPLY_DEDENT
    try:
        compile(source + "\n", "<stdin>", "single", flags)
    except _IncompleteInputError:
        return "more"
    except SyntaxError as error:
        return error.msg
    return "run"


def interactive():
    for source in (
        "x = 1", "if x:", "if x:\n  y", "if x:\n  y\n", "def f(a,", "def f(a,\n b): pass\n", "'''text", "x = [1,",
        "a b", "try:\n  a", "try:\n  a\nexcept b:\n  c\n", "while 1: pass", "@d", "x\ny", "# only", "", "x = \\",
        "f'''{a", "class A:\n  def f(self):\n    pass\n", "return 1", "for a in b: c", "1 +", "(1 + 2))",
    ):
        print(repr(source), complete(source))


def statements():
    names = {"__name__": "session", "x": 5}
    for source in ("x\n", "x; 'two'; None\n", "for i in range(3): i * x\n", "def f(): x\n", "f(); x + 1\n",
                   "if x:\n  x\n  if x > 1:\n    [x]\n", "class A:\n  x\n", "y = x\n", "y\n"):
        exec(compile(source, "<stdin>", "single"), names)
    print(names["_"] if "_" in names else "no last value", names["y"])

    shown = []
    keep = sys.displayhook
    sys.displayhook = shown.append
    exec(compile("x; None; 'seen'\n", "<stdin>", "single"), names)
    sys.displayhook = keep
    print(shown)


def errors():
    show("a\nb\n", "single")
    show("a = 1\n# note\n", "single")
    show("a = 1", "eval")
    show("(a", "eval")
    show("a b")
    show("if a:\nb")
    show("a = '\u00e9'; b = 1 $ 2")
    show("def f(a, a): pass")
    show("f(a=1, b)")
    show("def f():\n  if x:\n      y\n    z")
    show("print 'x'")
    show("await a", flags=ast.PyCF_ALLOW_TOP_LEVEL_AWAIT)
    show("await a")


SOURCE = """
'module text'
def f(value):
    'function text'
    assert value, 'message'
    return __debug__
class A:
    'class text'
    if __debug__:
        kind = 'debug'
    else:
        kind = 'plain'
found = [f.__doc__, A.__doc__, A.kind, __doc__]
try:
    found.append(f(0))
except AssertionError as error:
    found.append(str(error))
"""


def optimized():
    for optimize in (0, 1, 2):
        names = {"__doc__": None}
        exec(compile(SOURCE, "<case>", "exec", optimize=optimize), names)
        print(optimize, names["found"])


def features():
    source = "def f(a: missing, b: 1 + 1) -> 'text': pass\nfound = f.__annotations__"
    names = {}
    exec(compile(source, "<case>", "exec", ANNOTATIONS), names)
    print(names["found"])
    names = {}
    exec("from __future__ import annotations\ncode = compile('x: a', 'c', 'exec')\n"
         "bare = compile('x: a', 'c', 'exec', 0, True)\nexec('x: missing + 1')\n", names)
    print(hex(names["code"].co_flags), hex(names["bare"].co_flags), names["__annotations__"])
    show("from __future__ import annotations, division")
    show("from __future__ import nothing")
    show("1 <> 2", "eval", 0x400000)
    show("1 != 2", "eval", 0x400000)


def trees():
    tree = compile("a = [1, *b]\n", "<case>", "exec", ast.PyCF_ONLY_AST)
    print(ast.dump(tree, include_attributes=True))
    print(ast.dump(compile("a + 1", "<case>", "eval", ast.PyCF_ONLY_AST)))
    print(ast.dump(compile("if a: b\n", "<case>", "single", ast.PyCF_ONLY_AST)))


def warned():
    for module in (None, "chosen"):
        with warnings.catch_warnings(record=True) as given:
            warnings.simplefilter("always")
            compile("'\\d'\nassert (a, 'b')\nx is 1\n", "<case>", "exec", module=module)
        print([(item.category.__name__, str(item.message)[:30], item.filename, item.lineno) for item in given])
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        show("x is 1")


def refused():
    for arguments in (("a", "f", "other"), ("a", "f", "exec", 1), ("a", "f", "exec", 0, False, 3), (1, "f", "exec"),
                      ("a\0", "f", "exec"), ("a", "f", "exec", ALLOW_INCOMPLETE_INPUT, False, 0, None)):
        try:
            compile(*arguments)
        except (TypeError, ValueError, SyntaxError) as error:
            print(type(error).__name__, error)


def deep():
    """Only the calls of a program count toward its recursion limit."""
    print(eval("(" * 190 + "1" + ")" * 190), eval("x" + " + x" * 3000, {"x": 1}), eval("not " * 3001 + "x", {"x": 1}))
    show("(" * 190 + "1 1" + ")" * 190)
    show("(" * 201)
    names = {"x": 1499}
    exec("if x == -1: pass\n" + "".join("elif x == %d: found = x\n" % number for number in range(1500)), names)
    print(names["found"])
    exec("def depth(n): return 0 if n == 0 else 1 + depth(n - 1)", names)
    print(names["depth"](900))
    try:
        names["depth"](100000)
    except RecursionError as error:
        print(type(error).__name__)


interactive()
statements()
errors()
optimized()
features()
trees()
warned()
refused()
deep()
thread = threading.Thread(target=deep)
thread.start()
thread.join()
