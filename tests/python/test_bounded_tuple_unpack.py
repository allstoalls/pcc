"""Unpacking gives each item of its source a root by one call of the runtime."""

import os
import re
import subprocess
import sys

import pytest

from tests.python.test_slot_call_operand_roots import _emit, _probe_function


@pytest.mark.parametrize("count", (1, 2, 8, 9))
def test_one_call_unpacks_any_source_into_empty_roots(count):
    targets = ", ".join("item" + str(index) for index in range(count))
    body = _probe_function(_emit(
        "def probe(source, target):\n    " + targets + ", target.last = source\n    return item0\n"
    ))
    # One collector: the source takes no address lease (item 2 (d)).
    assert "@pcc_gc_foreign_lease_acquire" not in body
    assert re.findall(r"@py_unpack_any_into_roots\(ptr %[\w.]+, ptr %[\w.]+, i64 (\d+)\)", body) == [str(count + 1)]
    assert "@py_obj_iter_next" not in body and "@py_obj_getitem_i64" not in body
    # Every item has a root before the call stores there.
    before = body[:body.index("@py_unpack_any_into_roots")]
    assert len(set(re.findall(r"%unpack\.item\.operand[\w.]*", before))) >= count + 1


PROGRAM = '''import gc
import weakref

events = []


class Item:
    def __init__(self, name):
        self.name = name

    def __del__(self):
        events.append(self.name)


class Reordered(tuple):
    def __iter__(self):
        events.append('subclass iter')
        return iter([21, 34])


class Listed(list):
    pass


class Mapped(dict):
    pass


class Broken:
    def __iter__(self):
        raise selected


class Counted:
    def __init__(self, count, error=None):
        self.count = count
        self.error = error

    def __iter__(self):
        for number in range(self.count):
            yield Item('made ' + str(number))
        if self.error is not None:
            raise self.error


def shapes():
    sources = [
        [1, 2], [1, 2, 3], [1], (1,), (1, 2, 3), {1: 'a', 2: 'b'}, {1: 'a', 2: 'b', 3: 'c'}, {1: 'a'},
        Listed([1, 2]), Listed([1, 2, 3]), Reordered((1,)), Mapped({1: 1, 2: 2, 3: 3}), 'ab', 'abc', 'a', '',
        b'ab', range(2), range(5), {7}, iter([1, 2]), iter([1, 2, 3]), 5, None, object, 2.5,
        Counted(2), Counted(3), Counted(0), Counted(1, KeyError('late')), Counted(2, KeyError('late')),
        Counted(1, StopIteration('stop')),
    ]
    for source in sources:
        try:
            holder.first, holder.second = source
        except Exception as error:
            print(type(source).__name__, type(error).__name__, error, error.__context__)
        else:
            print(type(source).__name__, type(holder.first).__name__, type(holder.second).__name__)
        holder.first = holder.second = None
        source = None
        gc.collect()
        print(events)
        events.clear()
    try:
        a, (b, *c), d, e, f, g, h, i, j = 1, 'xyz', 3, 4, 5, 6, 7, 8, 9
        print(a, b, c, d, e, f, g, h, i, j)
        a, b, c, d, e, f, g, h, i, j = range(9)
    except ValueError as error:
        print(error)


class Holder:
    pass


holder = Holder()


selected = ValueError('selected error')


def unpack(source):
    first, second = source
    gc.collect()
    return first, second


def suspended(source):
    first, second = source
    yield first
    gc.collect()
    yield second


def index(number):
    events.append(number)
    gc.collect()
    return number


def target_order(source):
    target = [None, None]
    try:
        target[index(0)], target[index(1)] = source
    except ValueError as error:
        print(str(error), error is selected)
    print(target)


def lifetime():
    source = (Item('left'), Item('right'))
    left = weakref.ref(source[0])
    right = weakref.ref(source[1])
    first, second = source
    source = None
    gc.collect()
    assert left() is first and right() is second
    first = None
    gc.collect()
    assert left() is None and right() is second
    second = None
    gc.collect()
    assert right() is None


def main():
    shared = []
    a, b = unpack((shared, shared))
    assert a is shared and b is shared
    print(unpack((2**100, -(2**101))))
    print(unpack((1.5, 2.5)))
    print(unpack(Reordered((1, 2))))
    print(list(suspended((7, 8))))
    target_order((11, 12))
    target_order((11,))
    target_order((11, 12, 13))
    target_order([11, 12])
    target_order(Broken())
    lifetime()
    print(events)
    events.clear()
    shapes()
    for number in range(100):
        first, second = (number, number + 1)
        assert second - first == 1
    print('bounded-tuple-unpack-ok')


main()
'''


def test_bounded_tuple_unpack_native_five_gc(tmp_path, python_program_compiler, pcc_runtime_archive):
    source = tmp_path / "bounded_tuple_unpack.py"
    source.write_text(PROGRAM)
    reference = subprocess.run(
        [sys.executable, str(source)], capture_output=True, text=True, timeout=30,
    )
    assert reference.returncode == 0, reference.stderr
    (tmp_path / "expected.stdout").write_text(reference.stdout)
    binary = tmp_path / "bounded_tuple_unpack"
    python_program_compiler(
        str(source), str(binary), backend="self",
        runtime_archive=str(pcc_runtime_archive),
    )
    for backend in (0,):
        run = subprocess.run(
            [str(binary)], capture_output=True, text=True, timeout=30,
            env=dict(os.environ, PCC_GC_BACKEND=str(backend), PATH="/nonexistent"),
        )
        (tmp_path / f"gc{backend}.stdout").write_text(run.stdout)
        (tmp_path / f"gc{backend}.stderr").write_text(run.stderr)
        assert (run.returncode, run.stdout, run.stderr) == (0, reference.stdout, ""), backend
