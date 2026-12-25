"""bdb over source that runs through exec()."""
import bdb
import linecache

SOURCE = '''\
def add(a, b):
    total = a + b
    return total

def count(n):
    for i in range(n):
        yield i * 2

class Point:
    def __init__(self, x):
        self.x = x

    def moved(self, by):
        return Point(add(self.x, by))

p = Point(1)
values = []
for step in range(3):
    p = p.moved(step)
    values.append(p.x)
values += count(2)
try:
    add(1, "a")
except TypeError as error:
    message = str(error)
done = add(1, 2)
'''


class Tracer(bdb.Bdb):
    """Follows a list of commands and prints each stop."""

    def __init__(self, commands, skip=None, backend="settrace"):
        super().__init__(skip=skip, backend=backend)
        self.commands = list(commands)

    def told(self, frame, event, detail=""):
        print("   ", event, frame.f_code.co_name, frame.f_lineno, detail)
        command = self.commands.pop(0) if self.commands else "continue"
        if command == "step":
            self.set_step()
        elif command == "next":
            self.set_next(frame)
        elif command == "return":
            self.set_return(frame)
        elif command == "quit":
            self.set_quit()
        elif command == "until":
            self.set_until(frame)
        elif command.startswith("until "):
            self.set_until(frame, int(command[6:]))
        elif command.startswith("jump "):
            frame.f_lineno = int(command[5:])
            self.told(frame, "jumped")
        elif command == "stack":
            stack, index = self.get_stack(frame, None)
            names = [f.f_code.co_name for f, line in stack if f.f_code.co_filename == "<string>"]
            print("    stack", names)
            self.told(frame, "again")
        else:
            self.set_continue()

    def do_clear(self, number):
        print("    cleared", number, self.clear_bpbynumber(number))

    def user_call(self, frame, args):
        self.told(frame, "call")

    def user_line(self, frame):
        self.told(frame, "line")

    def user_return(self, frame, value):
        self.told(frame, "return", value if type(value) in (int, str, type(None)) else type(value).__name__)

    def user_exception(self, frame, info):
        self.told(frame, "exception", info[0].__name__)


for backend in "settrace", "monitoring":
    print("==", backend)
    for commands in (
        ["step"] * 12,
        ["next"] * 14,
        ["step", "step", "step", "next", "next", "next", "next", "step", "step", "step", "stack", "return", "step"],
        ["next", "next", "next", "next", "until", "until", "until 23", "step", "step", "step", "step", "step", "step"],
        ["next", "next", "quit"],
        ["next", "next", "next", "next", "jump 26", "next", "step", "return"],
    ):
        print("  run", len(commands), commands[-1])
        tracer = Tracer(commands, backend=backend)
        names = {}
        tracer.run(SOURCE, names)
        print("  ", sorted(name for name in names if name != "__builtins__"), names.get("values"), names.get("message"))

    print("  breakpoints")
    names = {}
    tracer = Tracer(["continue"] * 9, backend=backend)
    tracer.canonic = lambda filename: filename
    code = compile(SOURCE, "source.py", "exec")
    linecache.cache["source.py"] = (len(SOURCE), None, SOURCE.splitlines(True), "source.py")
    print("  ", tracer.set_break("source.py", 2), tracer.set_break("source.py", 7, temporary=True))
    print("  ", tracer.set_break("source.py", 20, cond="step == 1"), tracer.set_break("source.py", 99))
    print("  ", tracer.get_file_breaks("source.py"), tracer.get_all_breaks())
    bdb.Breakpoint.bplist["source.py", 2][0].ignore = 2
    tracer.run(code, names)
    print("  ", tracer.get_all_breaks(), [(b.number, b.line, b.hits) for b in bdb.Breakpoint.bpbynumber if b])
    print("  ", tracer.clear_break("source.py", 20), tracer.clear_break("source.py", 20), tracer.clear_all_breaks())
    print("  ", tracer.get_all_breaks())
    bdb.Breakpoint.clearBreakpoints()

    print("  runcall, runeval")
    exec(compile(SOURCE, "source.py", "exec"), names)
    tracer = Tracer(["step"] * 4, backend=backend)
    print("  ", tracer.runcall(names["add"], 3, 4))
    print("  ", Tracer(["step"] * 5, backend=backend).runeval("add(5, 6)", names))

print(issubclass(bdb.BdbQuit, Exception))
