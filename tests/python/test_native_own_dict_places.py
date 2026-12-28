"""A place that reads a name of an instance's own dict looks first at the entry that had it the last time."""

import subprocess
import sys

PROGRAM = '''
import gc


class Host:
    shared = "class"

    def method(self, value):
        return "method", value


def fill(host, names):
    for name in names:
        setattr(host, name, name.upper())
    return host


def read(host):
    try:
        return host.first, host.second
    except AttributeError as error:
        return str(error)


def shadowed(host):
    return host.shared


def called(host):
    return host.method(3)


def own_call(host):
    try:
        return host.helper(4)
    except AttributeError as error:
        return str(error)


one = fill(Host(), ["first", "second"])
two = fill(Host(), ["second", "third", "first"])
for turn in range(4):
    print(read(one), read(two), shadowed(one), called(two)[0], own_call(one))
for turn in range(40):
    fill(one, ["n%d" % turn])
print(read(one), len(one.__dict__))

# Another value, no value, and the name in another entry.
one.first = 1
print(read(one))
del one.first
print(read(one), read(two))
one.first = [2]
print(read(one), list(one.__dict__)[-1])
one.__dict__.clear()
print(read(one))
one.__dict__["".join(["fir", "st"])] = "joined"
one.__dict__["".join(["sec", "ond"])] = "too"
print(read(one), read(one), read(two))
one.__dict__ = {"second": 5, "first": 6}
print(read(one), read(one))

# What the instance has comes before what the class has, but not before a data descriptor.
two.shared = "own"
two.method = lambda value: ("own method", value)
two.helper = lambda value: ("helper", value)
for turn in range(3):
    print(shadowed(two), called(two), own_call(two))
print(shadowed(Host()), called(Host()))
Host.shared = property(lambda self: "property")
print(shadowed(two), called(two))
Host.shared = "again"
Host.method = lambda self, value: "changed"
print(shadowed(two), called(two), shadowed(Host()), called(Host()))
del two.shared, two.method
print(shadowed(two), called(two))


class Loud:
    def __init__(self, name):
        self.name = name

    def __del__(self):
        print("end of", self.name)


def loud(host):
    return host.loud.name


three = Host()
three.loud = Loud("a")
print(loud(three), loud(three))
held = three.loud
three.loud = Loud("b")
print(loud(three), held.name)
held = None
gc.collect()
print(loud(three))
three = None
gc.collect()


class Other:
    pass


def mixed(count):
    """Objects with their names in many different places, and of two classes."""
    total = 0
    hosts = [fill(Host() if index % 3 else Other(), ["x%d" % at for at in range(index % 11)] + ["first"]) for index in range(33)]
    for turn in range(count):
        for host in hosts:
            total += len(host.first) + turn
    return total


print(mixed(30))
'''


def test_it_reads_as_cpython_does(tmp_path, pcc_runtime_archive, monkeypatch):
    from pcc.frontends.python.pipeline import compile_python

    monkeypatch.setenv("PCC_RUNTIME_ARCHIVE", str(pcc_runtime_archive))
    source, native = tmp_path / "places.py", tmp_path / "places"
    source.write_text(PROGRAM, encoding="utf-8")
    compile_python(str(source), str(native), backend="self", ir_scaffold_mode="on")
    wanted = subprocess.run([sys.executable, str(source)], capture_output=True, text=True, timeout=30)
    assert wanted.returncode == 0, wanted.stderr
    ran = subprocess.run([str(native)], capture_output=True, text=True, timeout=30)
    assert (ran.returncode, ran.stdout, ran.stderr) == (0, wanted.stdout, "")


ALTERNATING = '''
class Holder:
    def call(self, *args, **kwargs):
        return "class", len(args), len(kwargs)


def custom(*args, **kwargs):
    return "instance", len(args), len(kwargs)


def alternate(normal, shadow):
    # Each call site first learns the shadow's dict entry. A class method
    # then sets its receiver slot before the next instance function hit.
    for item in (shadow, shadow, normal, shadow, normal, shadow, shadow):
        print(item.call(23))
        print(item.call(value=23))


def run():
    normal = Holder()
    shadow = Holder()
    shadow.call = custom
    alternate(normal, shadow)


run()
'''


def test_instance_callable_does_not_reuse_the_last_receiver(tmp_path, python_program_compiler, pcc_runtime_archive):
    source, native = tmp_path / "alternate.py", tmp_path / "alternate"
    source.write_text(ALTERNATING, encoding="utf-8")
    wanted = subprocess.run([sys.executable, "-B", str(source)], capture_output=True, text=True, timeout=30, check=True)
    assert wanted.stdout.splitlines()[6:8] == ["('instance', 1, 0)", "('instance', 0, 1)"]
    python_program_compiler(str(source), str(native), backend="self", runtime_archive=str(pcc_runtime_archive))
    ran = subprocess.run([str(native)], capture_output=True, text=True, timeout=30)
    assert (ran.returncode, ran.stdout, ran.stderr) == (0, wanted.stdout, "")


NOTHING_OF_THE_NAME = '''
class Node:
    count = 0

    def step(self, by=1):
        self.count += by
        return self.count

    def other(self):
        return type(self).__name__, self.step(10)


class Leaf(Node):
    def step(self, by=1):
        return -super().step(by)


def walk(nodes):
    # One place for each call: the method of a class whose instances have a
    # dict of their own, which may or may not have the name.
    return [(node.step(), node.step(by=2), node.other()) for node in nodes]


def own(by=1):
    return "own", by


nodes = [Node(), Leaf(), Node()]
print(walk(nodes))
for size in range(40):
    # Grown and rebuilt tables, with names that share places and tables with holes.
    for node in nodes:
        setattr(node, "name" + str(size), size)
        setattr(node, "stp" + chr(97 + size % 26), size)
        if size % 3 == 0:
            delattr(node, "name" + str(size))
    if size % 5 == 0:
        nodes[0].step = own
        print(walk(nodes)[0][:2], walk(nodes)[1:])
        del nodes[0].step
    print(walk(nodes))
nodes[1].__dict__["step"] = own
nodes[2].__dict__ = {"other": lambda: "swapped", 5: "five"}
print(walk(nodes))
nodes[2].__dict__.clear()
print(walk(nodes), [bound.step() for bound in nodes for _ in range(2)])
Node.step = lambda self, by=1: 1000 * by
print(walk(nodes))
del nodes[1].step
print(walk(nodes), nodes[1].__dict__.get("step"))
'''


def test_a_method_is_found_past_a_dict_without_its_name(tmp_path, python_program_compiler, pcc_runtime_archive):
    source, native = tmp_path / "nothing.py", tmp_path / "nothing"
    source.write_text(NOTHING_OF_THE_NAME, encoding="utf-8")
    wanted = subprocess.run([sys.executable, "-B", str(source)], capture_output=True, text=True, timeout=30, check=True)
    python_program_compiler(str(source), str(native), backend="self", runtime_archive=str(pcc_runtime_archive))
    ran = subprocess.run([str(native)], capture_output=True, text=True, timeout=30)
    assert (ran.returncode, ran.stdout, ran.stderr) == (0, wanted.stdout, "")
