"""Mutable sequence and buffer protocol contracts from the Python Library Reference."""
import pytest

from tests.python.owned_regression_support import (
    assert_owned_program, assert_reference_program, explicit_owned_runtime,
)
from tests.python.test_bytearray_container_lock import (
    COMMIT_NAMES, DATA, LENGTH, Heap, _functions,
)
from pcc.runtime.py import py_abi_constants as abi


def _transaction(container_mode):
    heap = Heap(container_mode)
    target = heap.bytearray(b"abcd")
    src = heap.bytearray(b"XYZ")
    heap.store(target, abi.PYBYTEARRAYOBJECT_CAPACITY_OFFSET, 4)
    receiver, source = heap.alloc(8), heap.alloc(8)
    heap.store(receiver, 0, target)
    heap.store(source, 0, src)
    ns = _functions(heap, COMMIT_NAMES)
    blocks = {}

    def data(obj):
        block = heap.load(obj, abi.PYBYTEARRAYOBJECT_BLOCK_OFFSET)
        return block + 8 if block else obj + DATA

    def reserve(size):
        assert not heap.table and not heap.graph
        block = heap.alloc(size)
        blocks[block] = size
        return block

    def release(block):
        assert not heap.table and not heap.graph
        del blocks[block]

    def copy(dst, src, count):
        assert heap.table or heap.graph
        snapshot = bytes(heap.bytes[src + i] for i in range(count))
        for i, b in enumerate(snapshot):
            heap.bytes[dst + i] = b

    def write(base, offset, value):
        assert heap.table or heap.graph
        heap.bytes[base + offset] = value

    def contents():
        start = data(target)
        length = heap.load(target, LENGTH)
        assert heap.bytes[start + length] == 0
        return bytes(heap.bytes[start + i] for i in range(length))

    ns.update(_bytes_data=data, memcpy=copy, memmove=copy, store_i8=write,
              py_mem_alloc=reserve, py_mem_free=release)
    return heap, ns, receiver, source, blocks, contents


@pytest.mark.parametrize("mode", [0, 1])
def test_same_receiver_across_growth_self_copy_and_retirement(mode):
    from tests.python.runtime_body_model import load_functions, RUNTIME

    heap, ns, receiver, source, blocks, read = _transaction(mode)
    target = heap.load(receiver)
    reference = bytearray(b"abcd")
    replace = ns["_bytearray_contiguous_commit"]
    assert replace(receiver, source, 1, 2) == 0
    reference[1:2] = b"XYZ"
    assert read() == reference
    heap.store(source, 0, target)
    for index in range(9):
        reference[1:2] = reference
        assert replace(receiver, source, 1, 2) == 0
        assert read() == reference
        assert heap.load(receiver) == target
        assert sum(size - 9 for size in blocks.values()) < 2 * heap.load(
            target, abi.PYBYTEARRAYOBJECT_CAPACITY_OFFSET,
        )
    assert len(blocks) >= 5
    released = []
    ns.update(free=ns["py_mem_free"], pcc_gc_free_object_memory=released.append)
    load_functions(RUNTIME / "py_obj_dealloc.py", {"py_dealloc_bytearray"}, ns)
    ns["py_dealloc_bytearray"](target)
    assert not blocks and released == [target]


@pytest.mark.parametrize("mode", [0, 1])
def test_resize_rechecks_export_after_unlocked_reservation(mode):
    heap, ns, receiver, source, blocks, read = _transaction(mode)
    reserve = ns["py_mem_alloc"]
    target = heap.load(receiver)
    errors = []

    def begin_export(size):
        block = reserve(size)
        heap.store(target, abi.PYBYTEARRAYOBJECT_EXPORTS_OFFSET, 1)
        return block

    def error():
        assert not heap.table and not heap.graph
        errors.append("BufferError")
        return -1

    ns.update(py_mem_alloc=begin_export, _bytearray_export_error=error)
    assert ns["_bytearray_contiguous_commit"](receiver, source, 1, 2) == -1
    assert errors == ["BufferError"] and read() == b"abcd"
    assert not blocks and not heap.load(target, abi.PYBYTEARRAYOBJECT_BLOCK_OFFSET)


PROGRAM = r'''import gc

def build(s):
    buf = bytearray()
    alias = buf
    append, extend = buf.append, buf.extend
    for b in s:
        if b >= 127:
            assert extend(b'\\%03o' % b) is None
        else:
            assert append(b) is None
    gc.collect()
    assert alias is buf
    return alias.decode('ascii')

def resize(x):
    alias = x
    add = x.append
    x.extend(b'bc')
    x.insert(0, 90)
    x.append(100)
    add(101)
    x[1:2] = b'01234'
    x.extend(alias)
    x[1:2] = alias
    assert alias is x
    print(bytes(alias))

def pinned(x):
    view = memoryview(x)
    try:
        x.append(90)
    except BufferError as e:
        print(str(e))
    else:
        raise AssertionError('resized an exported bytearray')
    x[0] = 88
    print(bytes(view))

def main():
    print(build(b'A\xffZ\x81'))
    buf = bytearray(b'a')
    resize(buf)
    pinned(buf)
    gc.collect()
    buf += b'!'
    alias = buf
    buf += b'Q'
    assert alias is buf
    buf *= 2
    assert buf is alias
    print(len(alias), alias[-1])
    old = buf.append
    buf = bytearray()
    old(97)
    print(len(buf), alias[-1])

main()
'''

EXPECTED = (
    "A\\377Z\\201\n"
    "b'ZZ01234bcdeZ01234bcde1234bcdeZ01234bcde'\n"
    "Existing exports of data: object cannot be re-sized\n"
    "b'XZ01234bcdeZ01234bcde1234bcdeZ01234bcde'\n"
    "82 81\n"
    "0 97\n"
)


def test_bytearray_alias_growth_reference(tmp_path):
    assert_reference_program(PROGRAM, EXPECTED, tmp_path)


@pytest.mark.integration
def test_bytearray_alias_growth_native(python_program_compiler, request,
                                       explicit_owned_runtime, tmp_path, capfd):
    mode = request.node.callspec.params["python_program_compiler"]
    assert_owned_program(PROGRAM, EXPECTED, tmp_path, python_program_compiler, mode,
                         explicit_owned_runtime, capfd)
