"""code and codeop: an interactive interpreter in a program."""
import code
import codeop
import io
import sys


class Console(code.InteractiveConsole):
    """Reads its lines from a list and keeps what it writes."""

    def __init__(self, lines, **options):
        super().__init__({"__name__": "__console__"}, **options)
        self.lines = list(lines)
        self.written = []

    def raw_input(self, prompt=""):
        self.written.append(prompt)
        if not self.lines:
            raise EOFError
        line = self.lines.pop(0)
        if line == "^C":
            raise KeyboardInterrupt
        self.written.append(line + "\n")
        return line

    def write(self, data):
        self.written.append(data)


def session(*lines, banner="", exitmsg="", **options):
    console = Console(lines, **options)
    output, sys.stdout = sys.stdout, io.StringIO()
    try:
        console.interact(banner, exitmsg)
    except SystemExit as error:
        console.written.append("exit %r\n" % (error.code,))
    finally:
        shown, sys.stdout = sys.stdout.getvalue(), output
    print("".join(console.written), end="")
    print("printed:", repr(shown))
    print("prompts left:", hasattr(sys, "ps1"), hasattr(sys, "ps2"))


def complete():
    for symbol in ("single", "exec", "eval"):
        for source in ("", "# only a comment", "x", "x = (", "if x:", "if x:\n  y", "if x:\n  y\n", "def f():\n  pass\n",
                       "'''", "'''\na", "'a", "x x", "@a", "@a\n", "try:\n  x\n", "x\\", "x;", "a b\n", "return", "1 +",
                       "for", "match x:", "lambda", "class A:\n\n", "f'{", "f'''{a", "]", " x"):
            try:
                found = codeop.compile_command(source, "<case>", symbol)
                found = "more" if found is None else type(found).__name__
            except SyntaxError as error:
                found = type(error).__name__, error.msg, error.lineno, error.offset, error.text
            print(symbol, repr(source), found)


def remembered():
    command = codeop.CommandCompiler()
    names = {}
    exec(command("from __future__ import annotations"), names)
    exec(command("def f(a: missing): return a\n"), names)
    print(names["f"].__annotations__, names["f"](3), hex(command.compiler.flags))
    plain = codeop.Compile()
    print(hex(plain("a = 1", "<case>", "exec").co_flags), hex(plain.flags))


complete()
remembered()
session("x = 1", "x + 1", "'text'", "None", "for i in range(2):", "    i", "", "def f(a):", "  return a * 2", "", "f(4)",
        "print('out')", "_", banner="a banner", exitmsg="good bye")
session("1 +", "x = 'open", "if 1:", "  2", " 3", "", "f(", ")", "x ? y")
session("def f(n):", "    return 1 // n", "", "f(0)", "missing", "raise KeyError('k') from ValueError('v')",
        "[f(n) for n in (1, 0)]", "try: f(0)", "except ZeroDivisionError: raise LookupError('during')", "")
session("x = 1", "if x:", "^C", "x", "exit(3)")
session("exit()", local_exit=True)
session("quit", "raise SystemExit(4)", local_exit=True)
interpreter = code.InteractiveInterpreter({"value": 5})
print(interpreter.runsource("print(value)"), interpreter.runsource("while 1:"), interpreter.runsource("value = 6\n", "f", "exec"),
      interpreter.locals["value"])
errors, sys.stderr = sys.stderr, io.StringIO()
interpreter.runsource("a b")
interpreter.runsource("1 / 0")
errors, sys.stderr = sys.stderr, errors
print(errors.getvalue(), type(sys.last_value).__name__, sys.last_type is type(sys.last_exc))
hook, sys.excepthook = sys.excepthook, lambda kind, value, trace: print("hook", kind.__name__, value, trace is None)
interpreter.runsource("a b")
interpreter.runsource("1 / 0")
sys.excepthook = hook
