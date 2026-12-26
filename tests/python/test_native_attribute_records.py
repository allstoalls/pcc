"""An attribute of an instance, read again and again from the record of its class.

While a program has one thread the runtime answers from the record without
locks. Whatever changes the answer (a class write, a write to the instance, a
new ``__dict__``, ``__getattribute__`` or ``__getattr__``) has to be seen, for
names of every length, and each read owns what it returns.
"""

import subprocess
import sys
import textwrap

PROGRAM = '''
import gc


class Base:
    kind = "base"

    def __init__(self):
        self.declared = ["d"]

    def who(self):
        return "who", self.declared

    def swap(self):
        return "swap"


class Child(Base):
    def __init__(self):
        super().__init__()
        self.own = "own"


class Slots:
    __slots__ = ("left", "right")

    def __init__(self):
        self.left = object
        self.right = (1, 2)


class Lazy:
    def __getattr__(self, name):
        return "lazy " + name


class Every:
    def __init__(self):
        self.value = [1]

    def __getattribute__(self, name):
        if name == "value":
            return "always"
        return object.__getattribute__(self, name)


class Prop:
    def __init__(self):
        self._x = 1

    @property
    def x(self):
        self._x += 1
        return self._x


class Error(Exception):
    def __init__(self, *args):
        super().__init__(*args)
        self.note = "n"


def read(o, name):
    try:
        return getattr(o, name)
    except AttributeError as error:
        return "none", str(error)


def fields(o):
    return o.declared, o.own, o.kind, o.who(), o.swap()


def names():
    """Names of every length near the words that are compared."""
    o = Base()
    all_names = ["n" * k for k in range(1, 45)] + ["n" * k + "x" for k in range(1, 45)]
    for name in all_names:
        setattr(o, name, len(name) + 1000)
    total = 0
    for _ in range(4):
        for name in all_names:
            total += getattr(o, name)
    return total, [read(o, "n" * 7 + "y"), read(o, "n" * 8 + "y"), read(o, "n" * 45)]


def tell(o):
    return o.missing


def value(o):
    return o.value


def call(o):
    return o.who()


for _ in range(3):
    print(fields(Child()))
c = Child()
print(call(c), call(c))
c.who = lambda: "instance"
print(call(c), call(c))
del c.who
print(call(c), call(c))
Base.who = lambda self: ("new", self.own)
print(call(c), call(c))
c.kind = "instance"
print(fields(c))
del c.kind
print(fields(c))
Child.kind = "child"
print(fields(c))
del c.declared
try:
    print(fields(c))
except AttributeError as error:
    print("AttributeError", error)
Child.declared = "class value"
print(fields(c))
c.__dict__ = {"declared": 5, "own": 6}
print(fields(c), fields(c))

s = Slots()
print(s.left, s.right, read(s, "left"), read(s, "middle"))
lazy = Lazy()
print(tell(lazy), tell(lazy), tell(lazy))
lazy.missing = "found"
print(tell(lazy), tell(lazy))
Lazy.missing = property(lambda self: "property")
print(tell(lazy), tell(lazy))
del Lazy.missing
print(tell(lazy), tell(lazy))
del lazy.missing
print(tell(lazy))

e = Every()
print(value(e), value(e), value(e))
b = Base()
b.value = ["b"]
print(value(b), value(b), value(b))
Base.__getattribute__ = lambda self, name: "hook " + name
print(value(b), value(b))
del Base.__getattribute__
print(value(b), value(b))
p = Prop()
print(p.x, p.x, read(p, "x"), p._x)
error = Error("a", 1)
print(error.args, error.note, error.args, error.note, read(error, "args"), read(error, "other"))
error.args = (2,)
print(error.args, error.note)
print(names())


class Node:
    def __init__(self, name):
        self.name = name

    def __del__(self):
        print("del", self.name)


class Holder:
    pass


def take(h):
    return h.node


h = Holder()
h.node = Node("first")
for _ in range(3):
    n = take(h)
h.node = Node("second")
print("replaced", n.name)
del n
n = take(h)
del h
gc.collect()
print("alone", n.name)
del n
print("end")
'''

THREADS = """
    import threading


    class Node:
        def __init__(self, name):
            self.name = name


    class Shared:
        def __init__(self):
            self.node = Node("n-1")

        def read(self):
            return self.node


    shared = Shared()
    shared.late = Node("n-1")
    before = [shared.read().name + shared.late.name for _ in range(100)]
    bad = []


    def swap(number):
        for i in range(20000):
            shared.node = Node("n" + str(i))
            shared.late = Node("n" + str(i))


    def look(number):
        for i in range(20000):
            if not shared.read().name.startswith("n") or not shared.late.name.startswith("n"):
                bad.append(i)


    threads = [threading.Thread(target=work, args=(k,)) for k in range(2) for work in (swap, look)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    print(len(before), set(before), bad, shared.read().name, shared.late.name)
    """


def run_both(tmp_path, compiler, archive, program, name):
    source, binary = tmp_path / f"{name}.py", tmp_path / f"{name}.out"
    source.write_text(textwrap.dedent(program), encoding="utf-8")
    expected = subprocess.run([sys.executable, "-I", str(source)], capture_output=True, text=True, timeout=60)
    assert expected.returncode == 0, expected.stderr
    compiler(str(source), str(binary), backend="self", runtime_archive=archive)
    native = subprocess.run([str(binary)], capture_output=True, text=True, timeout=60)
    assert (native.returncode, native.stderr) == (0, "")
    return expected.stdout.splitlines(), native.stdout.splitlines()


def test_a_record_answers_as_the_whole_lookup(tmp_path, python_program_compiler, pcc_runtime_archive):
    expected, native = run_both(tmp_path, python_program_compiler, pcc_runtime_archive, PROGRAM, "records")
    assert native == expected


def test_reads_stay_right_when_threads_start(tmp_path, python_program_compiler, pcc_runtime_archive):
    """The reads without locks end when the program starts a thread."""
    expected, native = run_both(tmp_path, python_program_compiler, pcc_runtime_archive, THREADS, "threads")
    assert native == expected
