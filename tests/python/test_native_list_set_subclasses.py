"""Classes deriving from the builtin list and set, compiled natively.

Python Language Reference 3.3 (special method names) and 8.8 (class
definitions), Library Reference "Sequence Types" and "Set Types": a class
derived from list or set is a list or set; its instances hold their own
items, inherit every method and operator, are unhashable, and their
inherited operations return plain list and set objects. User methods
override inherited ones and reach them through super(). The builtin's type
object sits in the native MRO and answers from list's or set's native
namespace (pcc/runtime/py/py_class.py); an instance keeps its container in
the reserved hidden slot. Program output is compared with CPython.
"""
from __future__ import annotations

import os
import re
import subprocess
import sys

import pytest

PROGRAM = r'''class S(set):
    pass


class L(list):
    def total(self):
        return sum(self)


class Tagged(list):
    def __init__(self, tag, items=()):
        super().__init__(items)
        self.tag = tag

    def append(self, item):
        super().append(item * 10)


class Ordered(set):
    def __repr__(self):
        return "Ordered" + str(sorted(self))


def filtered(values, ignored):
    # Cython.Build.Dependencies builds this list subclass in a function.
    class Exports(list):
        def __contains__(self, value):
            return value == ignored or list.__contains__(self, value)
    return Exports(values)


def show(label, thunk):
    try:
        print(label, thunk())
    except Exception as error:
        print(label, type(error).__name__, error)


exports = filtered(["real"], "implicit")
for name in ("implicit", "real", "missing"):
    print(name, name in exports, list.__contains__(exports, name))
print(list.__contains__([None], None))
contains = getattr(list, "__contains__")
print(contains(exports, "implicit"), hasattr(list, "__contains__"))
show("wrong receiver", lambda: contains((), "implicit"))
show("missing item", lambda: contains([]))
show("direct receiver", lambda: list.__contains__((), "implicit"))
show("direct arity", lambda: list.__contains__([]))
show("direct keyword", lambda: list.__contains__([], item=2))
print("unpacked", list.__contains__([7], *(7,)))


class Probe:
    def __eq__(self, other):
        events.append("compare")
        if other == 99:
            raise ValueError("comparison failed")
        values.clear()
        values.append(-1)
        values.append(other)
        return False


def operand(name, value):
    events.append(name)
    return value


events = []
probe = Probe()
values = [probe]
print("identity", list.__contains__(values, probe) is True, events)
show("compare error", lambda: list.__contains__(values, 99))
print("mutated", list.__contains__(operand("list", values), operand("item", 41)) is True, events, values)
print("absent", list.__contains__(values, 7) is False)
print("mixed", list.__contains__([-2, True], 1), list.__contains__([3, 4.0], 4))
getitem = getattr(list, "__getitem__")
show("wrong getitem receiver", lambda: getitem((), 0))
show("missing index", lambda: getitem([]))
s = S({3, 1, 2})
print(len(s), 2 in s, 5 in s, sorted(s), isinstance(s, set), issubclass(S, set), type(s).__name__)
s.add(4)
s.discard(1)
s.update([7, 8])
s.remove(8)
print(sorted(s), repr(S()), repr(S({1})), str(S({1})))
print(sorted(s | {9}), type(s | {9}).__name__, sorted(s & {2, 3, 10}), sorted(s - {2}),
      sorted(s ^ {2, 11}), sorted({9} | s), type({9} | s).__name__)
s |= {20}
print(type(s).__name__, sorted(s))
s &= {2, 3, 20, 99}
s -= {99}
s ^= {5}
print(type(s).__name__, sorted(s))
print(s == {2, 3, 20, 5}, s != {2}, s <= {2, 3, 20, 5, 1}, s < {2, 3, 20, 5}, S({1}) == S({1}),
      {1} == S({1}), s >= {2}, s > s)
print(sorted(s.union([1])), type(s.copy()).__name__, s.issubset({2, 3, 20, 5, 4}),
      s.isdisjoint({6}), sorted(s.difference({2})), sorted(s.intersection([3, 30])))
show("hash", lambda: hash(s))
show("remove", lambda: s.remove(404))
print(bool(S()), bool(s), sorted(S("aab")), S.add is not None)
show("pop", lambda: S().pop())

l = L([3, 1, 2])
l.append(5)
l.extend([0])
l.insert(0, 9)
l.sort()
l.reverse()
print(l, len(l), l[0], l[-1], l[1:3], type(l[1:3]).__name__, l.total(), isinstance(l, list), 3 in l)
l[0] = 100
del l[1]
print(l, l.index(3), l.count(3), l.pop(), l)
l.sort(key=lambda value: -value)
print(l, l + [7], type(l + [7]).__name__, [7] + l, l * 2, 2 * l, type(l * 2).__name__)
l += [8]
print(type(l).__name__, l)
l *= 2
print(type(l).__name__, l)
print(l == list(l), l != [1], [1] < L([2]), L([1]) == L([1]), list(reversed(L([1, 2, 3]))),
      sorted(L([3, 1])), list(L("ab")), str(L([1])), type(l.copy()).__name__)
show("hash", lambda: hash(L()))
show("arity", lambda: L([1], [2]))
show("index", lambda: L([1]).index(2))
show("concat", lambda: L([1]) + 1)
t = Tagged("x", [1, 2])
t.append(3)
print(t, t.tag, len(t), list(t))
o = Ordered({3, 1})
print(o, repr(o), len(o))
for item in L([4, 5]):
    print("item", item)
nested = L()
nested.append(nested)
print(nested)


class Left(list):
    def __add__(self, other):
        calls.append(("left", self is other))
        if self is other:
            return self
        if self:
            raise ValueError("stop here")
        return NotImplemented


class Right:
    def __radd__(self, other):
        calls.append(("right", other is left))
        return other


calls = []
left = Left()
right = Right()
print("aliases", (left + left) is left, (left + right) is left)
left.append(2)
show("raised once", lambda: left + right)
print(calls)


def incomplete():
    yield 7
    raise ValueError("after one")


items = L([9])
keys = S([9])
show("partial list init", lambda: list.__init__(items, incomplete()))
show("partial set init", lambda: set.__init__(keys, incomplete()))
print("kept", list(items), sorted(keys))
print("update", keys.update([8], (9, 8)), sorted(keys))
print("extend", items.extend(items), list(items))
items.append(items)
print("append self", items[-1] is items)
items.clear()
show("unhashable", lambda: keys.add(items))
print("after hash error", sorted(keys))


class Iterating(list):
    def __iter__(self):
        print("foreign iterator")
        return iter([99])


seq = Iterating([1, 2])
seq.extend(seq)
seq += seq
print("aliased", len(seq), seq[0], seq[-1])
list.__init__(seq, seq)
print("cleared", len(seq))
seq.extend(Iterating([3, 4]))
print("foreign", len(seq), seq[0])


class Key:
    def __hash__(self):
        records.append("hash")
        raise ValueError("unhashable now")


records = []
key = Key()
items = [key]
copy = L(items)
items.clear()
print("independent", copy[0] is key, len(items), len(copy))
show("hash failed", lambda: S([key]))
print("hash once", records)


def selected_operators():
    row = L([key])
    tags = S([3])
    copied = row + [key]
    merged = tags | {5}
    print("payload", type(copied) is list, copied[0] is copied[1] is key,
          type(merged) is set, sorted(merged), sorted(tags))

    def append_instead(self, other):
        records.append(("rebound", self is row, other[0] is key))
        return self

    def replace_add():
        records.append("right")
        L.__add__ = append_instead
        return key

    def fail_once(self, other):
        records.append(("raising", self is tags, sorted(other)))
        raise LookupError("union")

    def replace_union():
        S.__or__ = fail_once
        return 7

    print("after rhs", (row + [replace_add()]) is row)
    try:
        tags | {replace_union()}
    except LookupError as error:
        print("live union", error, records)


selected_operators()


def changed_init(self, source):
    records.append(("initialize", source is original))
    self.add(73)


def replace_init():
    records.append("operand")
    S.__init__ = changed_init
    return original


def replace_new(cls, source):
    records.append(("allocate", cls is L, source is original))
    return source


original = [11]
print("live initializer", sorted(S(replace_init())))
L.__new__ = staticmethod(replace_new)
print("live allocator", L(original) is original, records)
'''


def _strict_ir(source):
    from pcc.frontends.python.codegen.layer1 import L1CodeGen
    from pcc.frontends.python.py_lift import parse_and_lift
    from pcc.frontends.python.type_infer import infer_module

    module = infer_module(parse_and_lift(source, "container_subclasses.py", "container_subclasses"))
    codegen = L1CodeGen(module, ir_scaffold_mode="on", emit_cpy_main_exitcode=False)
    return str(codegen.generate(module))


def test_container_subclasses_lower_natively_and_mark_their_classes():
    text = _strict_ir(PROGRAM)
    assert "strict.nolib.stub" not in text
    assert len(re.findall(r"call void \(ptr\) @py_class_mark_builtin_container_subclass\(", text)) == 7


def test_unbound_list_contains_direct_call_and_binding_controls():
    from tests.python.test_shared_call_binding import _emit, _function
    from tests.python.test_slot_call_subscript_producers import _assert_immediate_publication

    body = _function(_emit("def probe(row, item):\n    return list.__contains__(row, item)\n"))
    _assert_immediate_publication(body, "py_list_contains_member")
    assert "@py_obj_getattr(" not in body and "@py_obj_call_vector_borrowed_roots(" not in body
    for operands in ("row", "row, item=item", "row, *item", "row, item, item"):
        body = _function(_emit(f"def probe(row, item):\n    return list.__contains__({operands})\n"))
        assert "@py_list_contains_member(" not in body, operands
    shadowed = _function(_emit("def probe(list, row, item):\n    return list.__contains__(row, item)\n"))
    assert "@py_list_contains_member(" not in shadowed


@pytest.mark.pcc_gate(probe="self_backend")
def test_list_and_set_subclass_program_matches_cpython(tmp_path, python_program_compiler, pcc_runtime_archive):
    source = tmp_path / "container_subclasses.py"
    source.write_text(PROGRAM, encoding="utf-8")
    reference = subprocess.run([sys.executable, str(source)], capture_output=True,
                               text=True, timeout=60)
    assert reference.returncode == 0, reference.stderr
    assert "payload True True True [3, 5] [3]" in reference.stdout
    assert "after rhs True" in reference.stdout
    assert "'right', ('rebound', True, True), ('raising', True, [7])]" in reference.stdout
    executable = tmp_path / "container_subclasses"
    python_program_compiler(str(source), str(executable), backend="self", runtime_archive=str(pcc_runtime_archive))
    environment = dict(os.environ)
    environment.pop("LC_ALL", None)
    result = subprocess.run([str(executable)], capture_output=True, text=True,
                            timeout=60, env=environment)
    assert (result.returncode, result.stderr) == (0, "")
    assert result.stdout.splitlines() == reference.stdout.splitlines()
