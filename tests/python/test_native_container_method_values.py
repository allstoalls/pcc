"""Bound container methods that a program keeps in a name, called natively and by CPython."""
from __future__ import annotations

import subprocess
import sys

from pcc.frontends.python.pipeline import compile_python
from pcc.frontends.python.pipeline_context import count_py_cpy_fallback_calls
from tests.python.test_shared_call_binding import _emit
from tests.python.test_unproven_receiver_field_access import _run_both

SOURCE = '''
class Loud(list):
    def append(self, item):
        list.append(self, ("loud", item))


class Key:
    def __init__(self, name):
        self.name = name

    def __hash__(self):
        return 7

    def __eq__(self, other):
        return isinstance(other, Key) and self.name == other.name


class Angry:
    def __hash__(self):
        raise ValueError("no hash")


def said(call):
    try:
        return call()
    except Exception as error:
        return type(error).__name__ + ": " + str(error)


def lists():
    items = []
    append = items.append
    for value in (1, None, "a", 2.5, [3]):
        append(value)
    loud = Loud()
    shout = loud.append
    shout(1)
    print(items, list(loud), append(6), items[-1])
    print(said(lambda: append()), said(lambda: append(1, 2)), len(items))


def dicts():
    table = {"a": 1, 2: "two", None: 3}
    get, put = table.get, table.setdefault
    print([get(key) for key in ("a", 2, None, "z")], [get(key, "-") for key in ("a", "z")])
    print(put("n"), put("a", 9), put("b", 10), put("b", 11), table)
    first, second = Key("x"), Key("y")
    table[first] = "x"
    print(get(Key("x")), get(second), put(Key("y"), 5), get(second), len(table))
    print(said(lambda: get([])), said(lambda: get(Angry())), said(lambda: put({}, 1)), said(lambda: get()))
    print(said(lambda: get(1, 2, 3)), said(lambda: put()), len(table))


def sets():
    seen = set()
    add = seen.add
    print([add(value) for value in (3, 1, 3, "s", None)], len(seen), sorted(map(str, seen)))
    print(said(lambda: add([])), said(lambda: add()), said(lambda: add(1, 2)), len(seen))
    drop = seen.discard
    drop(3)
    drop(99)
    print(len(seen), said(lambda: seen.remove(99)))


def kept():
    """The method alone keeps its container."""
    append = [].append
    get = {"k": ["v"]}.get
    for value in range(1000):
        append([value])
    return append.__self__[-1], len(append.__self__), get("k"), get("k").__class__.__name__


lists()
dicts()
sets()
print(kept())
'''


def test_the_methods_answer_as_those_of_cpython(tmp_path):
    source = tmp_path / "program.py"
    source.write_text(SOURCE, "utf-8")
    compile_python(str(source), str(tmp_path / "program"), backend="self")
    ours = subprocess.run([str(tmp_path / "program")], capture_output=True, text=True, timeout=60)
    theirs = subprocess.run([sys.executable, "-I", str(source)], capture_output=True, text=True, timeout=60)
    assert (ours.returncode, ours.stdout, ours.stderr) == (0, theirs.stdout, "")


CLASS_CALLS = '''
events = []

class Values(list):
    pass

class Redirect(list):
    @property
    def __class__(self):
        events.append("lookup")
        return tuple

def argument(value):
    events.append("argument")
    return value

def copy_list(value: list):
    return value.__class__(argument(value))

def copy_dict(value: dict):
    return value.__class__(value, extra=3)

def copy_tuple(value: tuple):
    return value.__class__(value)

for items in ([1], Values([2]), Redirect([3])):
    result = copy_list(items)
    print(type(result).__name__, result, result is items)
print(events)
table = {"a": 2}
print(copy_dict(table), table)
pair = (1, 2)
print(copy_tuple(pair) is pair)
'''


def test_container_class_calls_have_no_deferred_fallbacks():
    assert count_py_cpy_fallback_calls(_emit(CLASS_CALLS)) == 0


def test_container_class_calls_match_python(tmp_path, threaded_pcc_runtime_archive):
    (tmp_path / "main.py").write_text(CLASS_CALLS, encoding="utf-8")
    _run_both(tmp_path, ["main"], threaded_pcc_runtime_archive)
