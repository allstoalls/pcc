"""pdb over source that runs through exec()."""
import bdb
import io
import linecache
import pdb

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

    def __repr__(self):
        return "Point(" + str(self.x) + ")"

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


COMMANDS = """\
break add
break 23, step == 2
tbreak count
break
continue
args
p a, b
pp {'a': a, 'b': [b]}
whatis total
next
p total
!total = 40
next
where
up
p by, self.x
down
return
next
next
p p.x
step
disable 1
continue
p step
condition 2
ignore 2 1
clear 2
until
list
list 1, 3
longlist
continue
list
next
p i
display i
next
next
undisplay i
enable 1
continue
x = [a * i for i in range(3)]
x
(lambda: a)()
sum(a for i in range(b))
for i in range(2): print(i)
nonsense
1 / 0
alias double p %1 * 2
double b
unalias double
break
next
next
next
retval
return
p message
continue
return
retval
clear 1
continue
"""


def shown(text):
    """Without the frames of the debugger."""
    lines = [line.rstrip() for line in text.splitlines()]
    skip = 0
    for line in lines:
        if "bdb.py(" in line:
            print("    " + line[:line.index(" ")] if line.startswith("(Pdb)") else "    ...")
            skip = 2
        elif skip != 1:
            print("   ", line)
        skip -= 1


for backend in "settrace", "monitoring":
    print("==", backend)
    pdb.set_default_backend(backend)
    out = io.StringIO()
    debugger = pdb.Pdb(stdin=io.StringIO(COMMANDS), stdout=out, nosigint=True, readrc=False)
    debugger.use_rawinput = False
    names = {"__name__": "debugged"}
    linecache.cache["source.py"] = (len(SOURCE), None, SOURCE.splitlines(True), "source.py")
    linecache.checkcache = lambda filename=None: None
    debugger.canonic = lambda filename: filename
    try:
        debugger.run(compile(SOURCE, "source.py", "exec"), names)
    except bdb.BdbQuit:
        print("quit")
    shown(out.getvalue())
    print("  ", names.get("values"), names.get("x"), names.get("done"))
    bdb.Breakpoint.clearBreakpoints()

print("== post mortem")
out = io.StringIO()
debugger = pdb.Pdb(stdin=io.StringIO("where\nup\np a\nexceptions\nquit\n"), stdout=out, nosigint=True, readrc=False)
debugger.use_rawinput = False
try:
    exec(compile("def f(a):\n    return a / 0\nf(3)\n", "failed.py", "exec"), {})
except ZeroDivisionError as error:
    debugger.reset()
    debugger.canonic = lambda filename: filename
    traceback = error.__traceback__.tb_next
    debugger.interaction(None, traceback)
shown(out.getvalue())
