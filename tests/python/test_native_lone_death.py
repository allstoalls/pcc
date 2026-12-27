"""Tuples, lists, dicts, strs, ints and floats die in the order that CPython has.

With one thread the runtime ends such an object without the questions that only
another thread, a watch or an identity could answer otherwise. The program has
finalizers inside each kind of holder, holders that are nested deeper than the
runtime follows on the stack, weak references, objects whose identity was asked
for, and finalizers that make and drop holders themselves. It runs the same
work before and after it starts a thread.
"""

import subprocess
import sys
import textwrap

PROGRAM = '''
import threading
import weakref

LOG = []


class Tell:
    def __init__(self, name):
        self.name = name

    def __del__(self):
        LOG.append(self.name)


class Maker:
    """Makes and drops holders while it dies."""

    def __init__(self, name, inside):
        self.name = name
        self.inside = inside

    def __del__(self):
        made = [(self.name, Tell(self.name + "/made")), {"k": Tell(self.name + "/value")}]
        LOG.append(self.name)
        made = None
        self.inside = None
        LOG.append(self.name + "/end")


def told():
    text = " ".join(LOG)
    LOG.clear()
    return text


def holders(tag):
    a = (Tell(tag + "0"), Tell(tag + "1"), 5, "text", 2.5)
    a = None
    b = [Tell(tag + "2"), [Tell(tag + "3"), ()], Tell(tag + "4")]
    b = None
    c = {"x": Tell(tag + "5"), "y": (Tell(tag + "6"), {"z": Tell(tag + "7")})}
    c = None
    d = [(Tell(tag + str(n)), {n: [Tell(tag + str(n) + "i")]}) for n in range(3)]
    del d[1]
    d = None
    return told()


def nested(kind, depth):
    made = Tell(kind + str(depth))
    for _ in range(depth):
        made = (made, None) if kind == "tuple" else [made] if kind == "list" else {"in": made}
    made = None
    return told()


def mixed(depth):
    made = (Tell("first"), Tell("second"))
    for at in range(depth):
        made = (made, at) if at % 3 == 0 else [at, made] if at % 3 == 1 else {at: made, "t": str(at) * 2}
    made = None
    return told()


def kept():
    """What another holder still has does not die."""
    one = Tell("one")
    pair = (one, [one, one])
    table = {"p": pair, "q": pair}
    pair = None
    first = told()
    del table["p"]
    second = told()
    table = None
    third = told()
    one = None
    return first, second, third, told()


class Bag(list):
    pass


def weak():
    seen = []
    bag = Bag([Tell("in bag")])
    link = weakref.ref(bag, lambda _: seen.append("bag " + told()))
    holder = ([bag], {"b": bag})
    bag = None
    alive = link() is not None
    holder = None
    return alive, link() is None, seen, told()


def named():
    """Objects whose identity was asked for."""
    pair = (Tell("named"), 1)
    table = {"k": [pair]}
    same = id(pair) == id(table["k"][0]), id(table) != id(table["k"])
    pair = None
    table = None
    return same, told()


def makers():
    made = [Maker("m1", (Tell("inside"), [Tell("deeper")])), (Maker("m2", {"d": Tell("dict")}),)]
    made = None
    return told()


def many(count):
    total = 0
    text = "abcdefghij"
    for at in range(count):
        pair = (at, text[at % 7:], [at * 1000003, {"n": at / 7}])
        total += len(pair[1]) + pair[2][0] % 97 + int(pair[2][1]["n"])
    return total


def work():
    print(holders("a"))
    for kind in ("tuple", "list", "dict"):
        for depth in (1, 47, 48, 49, 50, 51, 99, 300, 5000):
            print(nested(kind, depth))
    print(mixed(40), mixed(200), mixed(3000))
    print(kept())
    print(weak())
    print(named())
    print(makers())
    print(many(20000))


work()
thread = threading.Thread(target=work)
thread.start()
thread.join()
work()
'''


def run_both(tmp_path, compiler, archive, program, name):
    source, binary = tmp_path / f"{name}.py", tmp_path / f"{name}.out"
    source.write_text(textwrap.dedent(program), encoding="utf-8")
    expected = subprocess.run([sys.executable, "-I", str(source)], capture_output=True, text=True, timeout=60)
    assert expected.returncode == 0, expected.stderr
    compiler(str(source), str(binary), backend="self", runtime_archive=archive)
    native = subprocess.run([str(binary)], capture_output=True, text=True, timeout=60)
    assert (native.returncode, native.stderr) == (0, "")
    return expected.stdout.splitlines(), native.stdout.splitlines()


def test_the_order_of_deaths_is_that_of_cpython(tmp_path, python_program_compiler, pcc_runtime_archive):
    expected, native = run_both(tmp_path, python_program_compiler, pcc_runtime_archive, PROGRAM, "deaths")
    assert native == expected
