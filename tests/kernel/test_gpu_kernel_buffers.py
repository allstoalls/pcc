"""Buffers in ``@gpu.kernel`` with ``array.array``'s meaning: i32 and u32
elements beside f32, Python's index meaning, and stores that check the
element type.

Python semantics (Library Reference, ``array`` -- Efficient arrays of numeric
values, and the sequence protocol in The Python Language Reference, section
3.3.7): ``a[i]`` with a negative ``i`` counts from the end; an index outside
the array raises IndexError ("array index out of range" when reading, "array
assignment index out of range" when storing); assignment checks the index
before it converts the value, and an integer outside the element type raises
OverflowError. A ``ptr_f32``, ``ptr_i32`` or ``ptr_u32`` parameter is
``array.array`` with type code ``'f'``, ``'i'`` or ``'I'``.

The executed counterparts are
``tests/gpu_hardware/test_gpu_kernel_launch.py::test_cli_kernel_buffers_match_array_python``
and the raising gate beside it.
"""

from __future__ import annotations

import array
import ast
import struct

import pytest

from pcc import gpu
from pcc.kernel_ir import metal_finalize
from pcc.kernel_ir.entry import (
    GpuKernelError,
    lower_function_to_kernel_ir,
    lower_function_to_launch,
    lower_function_to_metal,
)
from pcc.kernel_ir.gpu_host_launch import render_launch_prelude
from pcc.kernel_ir.ir import (
    BufferParam,
    KernelFunc,
    KernelIRError,
    KernelModule,
    KernelOp,
    ScalarParam,
    ScalarType,
    validate_kernel,
)


PARAMS = (
    "out: gpu.ptr_f32, ints: gpu.ptr_i32, words: gpu.ptr_u32, n: gpu.i32, m: gpu.u32"
)


def _kernel(body: str, params: str = PARAMS) -> ast.FunctionDef:
    lines = "".join("    " + line + "\n" for line in body.strip("\n").splitlines())
    function = ast.parse(f"@gpu.kernel\ndef k({params}):\n{lines}").body[0]
    assert isinstance(function, ast.FunctionDef)
    return function


def _func(body: str) -> KernelFunc:
    return lower_function_to_kernel_ir(_kernel(body)).funcs[0]


def _store(body: str) -> KernelOp:
    op = _func(body).body[-1]
    assert op.op == "indexed_store"
    return op


def _name(name: str) -> dict:
    return {"kind": "name", "name": name}


def _literal(value) -> dict:
    return {"kind": "literal", "value": value}


def _index(buffer: str, index: dict, site: int, *, store: bool) -> dict:
    return {
        "kind": "checked_index", "buffer": buffer, "length": f"pcc_len_{buffer}",
        "store": store, "index": index, "site": site,
    }


def test_integer_buffers_hold_i32_and_u32_elements():
    assert (gpu.ptr_i32.name, gpu.ptr_u32.name) == ("ptr_i32", "ptr_u32")
    func = _func("ints[0] = words[0] // 2")
    assert [(p.name, p.dtype) for p in func.params[:3]] == [
        ("out", ScalarType.F32), ("ints", ScalarType.I32), ("words", ScalarType.U32),
    ]
    assert all(isinstance(p, BufferParam) for p in func.params[:3])
    metal = lower_function_to_metal(_kernel("ints[0] = int(words[0])"))
    assert "device int* ints [[buffer(1)]]" in metal
    assert "const device uint* words [[buffer(2)]]" in metal
    # A loaded element has the buffer's type: i32 + u32 is refused.
    with pytest.raises(GpuKernelError, match=r"GPU \+ mixes i32 and u32 values"):
        _func("ints[0] = ints[1] + words[1]")


def test_loads_and_stores_check_their_index_against_the_buffer():
    store = _store("out[n] = out[-1]")
    assert store.attrs["value"] == {
        "kind": "load", "buffer": "out",
        "index": _index("out", _literal(-1), 1, store=False),
    }
    assert store.attrs["index"] == _index("out", _name("n"), 2, store=True)
    # The store reads the length parameter of the buffer it indexes.
    assert store.args == ("out", "n", "pcc_len_out")
    metal = lower_function_to_metal(_kernel("out[n] = out[-1]"))
    assert (
        "const auto pcc_value = out[pcc_rt::item((long)(-1), pcc_len_out, 23u, pcc_fault)];"
    ) in metal
    assert (
        "const auto pcc_index = pcc_rt::item((long)(n), pcc_len_out, 40u, pcc_fault);"
    ) in metal
    runtime = metal_finalize.PYTHON_RUNTIME_MSL
    assert "inline uint item(long i, uint n, uint key, thread uint& fault) {" in runtime
    assert "long k = i < 0 ? i + (long)n : i;" in runtime


def test_each_indexed_buffer_gets_one_length_parameter():
    func = _func("x = out[0]\nints[1] = ints[0]\nout[1] = x")
    assert [(p.name, p.dtype) for p in func.params[-3:]] == [
        ("pcc_status", ScalarType.U32), ("pcc_len_out", ScalarType.U32),
        ("pcc_len_ints", ScalarType.U32),
    ]
    assert all(isinstance(p, ScalarParam) for p in func.params[-2:])
    launch = lower_function_to_launch(_kernel("x = out[0]\nints[1] = ints[0]\nout[1] = x"))
    assert [(b.name, b.role) for b in launch.bindings][-2:] == [
        ("pcc_len_out", "length:out"), ("pcc_len_ints", "length:ints"),
    ]
    # words is never indexed, so it has no length parameter.
    assert "pcc_len_words" not in {b.name for b in launch.bindings}
    # A kernel name that is taken gets a fresh one.
    renamed = _func("pcc_len_out = 1\nout[pcc_len_out] = 1.0")
    assert renamed.params[-1].name == "_pcc_len_out"


def test_stores_convert_or_check_the_element_type():
    assert _store("ints[0] = n > 0").attrs["value"] == {
        "kind": "convert", "to": "i32", "from": "bool",
        "value": {"kind": "compare", "op": "gt", "left": _name("n"), "right": _literal(0)},
    }
    assert _store("words[0] = n > 0").attrs["value"]["to"] == "u32"
    assert _store("ints[0] = 7").attrs["value"] == _literal(7)
    # An integer of the other type is checked after the index, as
    # array.__setitem__ checks the index first.
    narrow = _store("words[n] = n")
    assert narrow.attrs["index"]["site"] == 1
    assert narrow.attrs["value"] == {
        "kind": "checked_narrow", "to": "u32", "from": "i32", "value": _name("n"),
        "site": 2,
    }
    assert _store("ints[0] = m").attrs["value"]["to"] == "i32"
    metal = lower_function_to_metal(_kernel("words[0] = n"))
    assert "pcc_rt::narrow_u32(n, 32u, pcc_fault)" in metal
    with pytest.raises(GpuKernelError, match="cannot store f32 into i32 buffer 'ints'"):
        _func("ints[0] = 1.5")
    with pytest.raises(GpuKernelError, match="-1 does not fit the u32 elements"):
        _func("words[0] = -1")


def _module(*body: KernelOp) -> KernelModule:
    params = (
        BufferParam("out", ScalarType.F32, rank=1),
        BufferParam("words", ScalarType.U32, rank=1),
        ScalarParam("n", ScalarType.I32),
        ScalarParam("count", ScalarType.U32),
        BufferParam("status", ScalarType.U32, rank=1),
        ScalarParam("pcc_len_out", ScalarType.U32),
    )
    return KernelModule(
        "buffers",
        funcs=(KernelFunc("buffers", params=params, body=body, grid=(1,), threads=256),),
    )


_GUARD = KernelOp("launch_guard", ("count",))
_SCOPE = KernelOp("fault_scope", ("status",))
_STORE_INDEX = _index("out", _name("n"), 1, store=True)


def _put(index: dict, value: dict, buffer: str = "out", extra: tuple = ()) -> KernelOp:
    return KernelOp(
        "indexed_store", (buffer, "n", "pcc_len_out", *extra),
        {"index": index, "value": value},
    )


def test_validator_accepts_checked_indexes_and_narrowing():
    validate_kernel(_module(_GUARD, _SCOPE, _put(_STORE_INDEX, _literal(1.0))))
    validate_kernel(_module(_GUARD, _SCOPE, KernelOp(
        "indexed_store", ("words", "n"),
        {"index": _literal(0), "value": {
            "kind": "checked_narrow", "to": "u32", "from": "i32", "value": _name("n"),
            "site": 1,
        }},
    )))


@pytest.mark.parametrize(
    ("body", "message"),
    [
        ((_GUARD, _put(_STORE_INDEX, _literal(1.0))), "no fault_scope precedes it"),
        ((_GUARD, _SCOPE, _put(dict(_STORE_INDEX, length=""), _literal(1.0))),
         "needs a buffer and its length parameter"),
        ((_GUARD, _SCOPE, _put(dict(_STORE_INDEX, store=1), _literal(1.0))),
         "store flag must be bool"),
        ((_GUARD, _SCOPE, _put({k: v for k, v in _STORE_INDEX.items() if k != "site"},
                               _literal(1.0))),
         "checked_index expression has unexpected fields"),
        ((_GUARD, _SCOPE, _put(_STORE_INDEX, _literal(1.0), buffer="words",
                               extra=("out",))),
         "checked_index of 'out' indexes buffer 'words'"),
        ((_GUARD, _SCOPE, KernelOp(
            "indexed_store", ("out", "n"),
            {"index": _literal(0), "value": {
                "kind": "checked_narrow", "to": "i32", "from": "f32", "value": _name("n"),
                "site": 1,
            }},
        )), "unsupported checked narrowing 'f32' -> 'i32'"),
        ((_GUARD, _SCOPE, KernelOp(
            "indexed_store", ("out", "n"),
            {"index": _STORE_INDEX, "value": _literal(1.0)},
        )), "must exactly list expression references"),
    ],
)
def test_validator_refuses_malformed_buffer_records(body, message):
    with pytest.raises(KernelIRError, match=message):
        validate_kernel(_module(*body))


def test_the_launch_raises_arrays_exceptions_and_sends_element_counts():
    launch = lower_function_to_launch(ast.parse(
        "@gpu.kernel\ndef k(out: gpu.ptr_f32, words: gpu.ptr_u32, d: gpu.i32):\n"
        "    words[d] = d\n    out[0] = 1.0\n"
    ).body[0])
    prelude = ast.parse(render_launch_prelude([launch]))
    functions = {node.name: node for node in prelude.body if isinstance(node, ast.FunctionDef)}
    launcher = ast.unparse(functions["_pcc_gpu_launch_k"])
    assert "_pcc_gpu_u32_bytes(len(__pcc_a1) // 4)" in launcher
    assert "_pcc_gpu_u32_bytes(len(__pcc_a0) // 4)" in launcher
    namespace: dict = {}
    exec(compile(ast.Module([functions["_pcc_gpu_check_status"]], []), "<prelude>", "exec"),
         namespace)
    cases = {
        metal_finalize.FAULT_LOAD_INDEX: (IndexError, "array index out of range"),
        metal_finalize.FAULT_STORE_INDEX: (IndexError, "array assignment index out of range"),
        metal_finalize.FAULT_STORE_NEGATIVE: (
            OverflowError, "can't convert negative value to unsigned int"),
        metal_finalize.FAULT_STORE_I32_RANGE: (
            OverflowError, "signed integer is greater than maximum"),
    }
    for code, (error, message) in cases.items():
        with pytest.raises(error) as raised:
            namespace["_pcc_gpu_check_status"](struct.pack("<I", (5 << 4) | code))
        assert str(raised.value) == message

    # CPython's array raises exactly these.
    def raised_by(operation):
        try:
            operation()
        except (IndexError, OverflowError) as exc:
            return type(exc), str(exc)
        raise AssertionError("no exception")

    floats, words, ints = array.array("f", [0.0]), array.array("I", [0]), array.array("i", [0])
    assert raised_by(lambda: floats[1]) == cases[metal_finalize.FAULT_LOAD_INDEX]
    assert raised_by(lambda: floats.__setitem__(-2, 1.0)) == cases[
        metal_finalize.FAULT_STORE_INDEX]
    assert raised_by(lambda: words.__setitem__(0, -1)) == cases[
        metal_finalize.FAULT_STORE_NEGATIVE]
    if struct.calcsize("l") == 8:
        # A 32-bit C long, as on Windows, is refused earlier and says so.
        assert raised_by(lambda: ints.__setitem__(0, 1 << 31)) == cases[
            metal_finalize.FAULT_STORE_I32_RANGE]
    # The index is checked before the value is converted.
    assert raised_by(lambda: words.__setitem__(5, -1)) == cases[
        metal_finalize.FAULT_STORE_INDEX]
