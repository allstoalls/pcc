"""A value typed ``tuple``, ``list`` or ``dict`` may be a subclass instance.

``isinstance(value, tuple)`` and a ``tuple`` annotation both give the static
type, and loops, subscripts and slices then read the exact tuple layout: a
namedtuple crashed the program. Compiled list and dict operations took a
subclass instance for an empty container or looped forever on it.
"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

OPERATIONS = Path(__file__).with_name("static_container_operations.py")

PROGRAM = '''\
from collections import namedtuple
Pair = namedtuple("Pair", "left right")


class T(tuple):
    pass


class S(str):
    pass


def attempt(label, action):
    try:
        print(label, repr(action()), flush=True)
    except Exception as error:
        print(label, type(error).__name__, error, flush=True)


def t_for(obj):
    out = []
    if isinstance(obj, tuple):
        for item in obj:
            out.append(item)
    return out


def t_len(obj):
    if isinstance(obj, tuple):
        return len(obj)


def t_get(obj):
    if isinstance(obj, tuple):
        return obj[0], obj[-1], obj[0:1]


def t_unpack(obj):
    if isinstance(obj, tuple):
        a, b = obj
        return a, b


def t_in(obj):
    if isinstance(obj, tuple):
        return 1 in obj, obj == (1, 2), obj + (3,), hash(obj) == hash((1, 2)), bool(obj)


def t_enum(obj):
    if isinstance(obj, tuple):
        return list(enumerate(obj)), list(reversed(obj)), list(zip(obj, obj)), sorted(obj)


def t_gen(obj):
    if isinstance(obj, tuple):
        return sum(x for x in obj), {x for x in obj}, {x: 1 for x in obj}


def t_star(obj):
    if isinstance(obj, tuple):
        return [*obj], max(*obj)


def either(obj):
    if isinstance(obj, (list, tuple)):
        return [x for x in obj], len(obj)


def s_all(obj):
    if isinstance(obj, str):
        return [c for c in obj], len(obj), obj[0], obj + "x"


for name, make in (("pair", lambda: Pair(1, 2)), ("T", lambda: T((1, 2)))):
    for f in (t_for, t_len, t_get, t_unpack, t_in, t_enum, t_gen, t_star, either):
        attempt(name + " " + f.__name__, lambda: f(make()))
class Loud(tuple):
    def __iter__(self):
        print("iter")
        return iter([7, 8])

    def __getitem__(self, index):
        return ("item", index)


class Broken(tuple):
    def __iter__(self):
        raise ValueError("no iteration")


def annotated(t: tuple, fixed: tuple[int, int], items: list):
    out = [x for x in t]
    for x in t:
        out.append(x)
    for x in fixed:
        out.append(x + 1)
    index = 1
    return out, t[0], t[index], t[-1], t[1:], t[::-1], t[0:1], len(t), fixed[0] + fixed[1], items[1:]


def nested(t: tuple):
    return [(x, y) for x in t for y in t], {x: y for x in t for y in t}, {x for x in t if x}


def rebinding(t: tuple):
    out = []
    for x in t:
        t = (9, 9, 9)
        out.append(x)
    return out, t


def many(make):
    total = 0
    for index in range(4000):
        t = make(index)
        if isinstance(t, tuple):
            total += sum([len(x) for x in t])
            for x in t:
                total += len(x)
            total += len(t[0]) + len(t[0:1])
    return total


attempt("annotated", lambda: annotated(Pair(1, 2), Pair(3, 4), [5, 6]))
attempt("annotated T", lambda: annotated(T((1, 2)), (3, 4), [5, 6]))
attempt("nested", lambda: nested(Pair(1, 2)))
attempt("nested exact", lambda: nested((1, 2)))
attempt("rebinding", lambda: (rebinding(Pair(1, 2)), rebinding((1, 2))))
attempt("loud", lambda: (t_for(Loud((1, 2))), t_get(Loud((1, 2))), either(Loud((1, 2)))))
attempt("loud comprehension", lambda: t_gen(Loud((1, 2))))
attempt("broken", lambda: t_for(Broken((1, 2))))
attempt("broken comprehension", lambda: nested(Broken((1, 2))))
attempt("range", lambda: T((1, 2))[5])
attempt("range get", lambda: annotated(Pair(1, 2), Pair(3, 4), [])[9])
attempt("many", lambda: (many(lambda i: Pair(str(i), [i])), many(lambda i: (str(i), [i]))))
attempt("S", lambda: s_all(S("ab")))
'''


ZIP_PROGRAM = '''\
def make(tag: str) -> list[int]:
    print("make", tag)
    return [1, 2, 3]


def numbers(n):
    for i in range(n):
        print("next", i)
        yield i


def lists(a: list[int], b: list[int], c: tuple[int, ...], d: list[str]):
    out = []
    x = y = z = w = None
    for x, y, z, w in zip(a, b, c, d):
        out.append((x, y, z, w))
    else:
        out.append("else")
    return out, x, y, z, w


def changed(a: list[int], b: list[int]) -> int:
    n = 0
    for x, y in zip(a, b):
        n += x * y
        if len(a) < 6:
            a.append(5)
            b.append(5)
        b = [9, 9, 9, 9, 9, 9, 9]
    return n


def leaves(a: list[int], b: list[int]):
    for pair in zip(a, b):
        if pair[0] == 1:
            continue
        if pair[1] == 6:
            break
    else:
        return "exhausted", pair
    return "left", pair


def generated(a: list[int], b: tuple):
    for x, y in zip(a, b):
        yield x, y


def untyped(a, b):
    out = []
    for x, y in zip(a, b):
        out.append((x, y))
    return out


def raising(a: list[int], b: list[int]):
    for x, y in zip(a, b):
        if x == 2:
            raise ValueError((x, y))


for p, q in zip(make("p"), make("q")):
    print(p, q)
print(lists([1, 2, 3], [4, 5], (6, 7, 8), ["s", "t", "u"]))
print(lists([], [4, 5], (6, 7, 8), ["s", "t", "u"]))
print(changed([1, 2, 3], [1, 2, 3]))
print(leaves([1, 2, 3], [5, 6, 7]), leaves([1, 2], [5, 7]))
print(list(generated([1, 2], ("a", None, 3))))
print(untyped({"a": 1, "b": 2}, [3, 4, 5]), untyped(iter([1, 2]), "xyz"), untyped(numbers(3), [7]))
try:
    raising([1, 2], [3, 4])
except ValueError as error:
    print(error)
for x, (y, z) in zip([1, 2], [(3, 4), (5, 6)]):
    print(x, y, z)
print(",".join(x for x in "ab"), "-".join({"k": 1}))
try:
    print(",".join(3))
except TypeError as error:
    print(error)
'''


def _same_as_cpython(source, tmp_path, pcc_runtime_archive):
    program = tmp_path / "program.py"
    program.write_text(source, encoding="utf-8")
    binary = tmp_path / "program"
    build = subprocess.run(
        [sys.executable, "-m", "pcc", "--backend=self", "-o", str(binary), str(program)],
        capture_output=True, text=True, timeout=300,
        env=dict(os.environ, PCC_NO_AUTO_PCC1="1", PCC_RUNTIME_ARCHIVE=str(pcc_runtime_archive)),
    )
    assert build.returncode == 0, build.stdout + build.stderr
    expected = subprocess.run([sys.executable, str(program)], capture_output=True, text=True, timeout=60)
    actual = subprocess.run([str(binary)], capture_output=True, text=True, timeout=60)
    assert expected.returncode == 0, expected.stderr
    assert (actual.returncode, actual.stdout) == (0, expected.stdout), actual.stderr


def test_builtin_subclasses(tmp_path, pcc_runtime_archive):
    _same_as_cpython(PROGRAM, tmp_path, pcc_runtime_archive)


def test_list_and_dict_subclasses(tmp_path, pcc_runtime_archive):
    _same_as_cpython(OPERATIONS.read_text(encoding="utf-8"), tmp_path, pcc_runtime_archive)


def test_set_subclasses_and_annotated_assignments(tmp_path, pcc_runtime_archive):
    source = OPERATIONS.with_name("static_set_operations.py").read_text(encoding="utf-8")
    _same_as_cpython(source, tmp_path, pcc_runtime_archive)


def test_zip_loop_reads_each_source_once(tmp_path, pcc_runtime_archive):
    _same_as_cpython(ZIP_PROGRAM, tmp_path, pcc_runtime_archive)
