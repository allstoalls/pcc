"""The host kernel-map contract in docs/design/pcc-ir-optimization.md."""

import pytest

from pcc.ir.structured.interpreter import execute
from pcc.ir.structured.kernel import lower_map
from pcc.ir.structured.model import Builder
from pcc.kernel_ir.cpu_reference import KernelCpuReferenceError, execute_static_indexed_reference
from pcc.kernel_ir.ir import KernelIRError, ScalarType, validate_kernel
from pcc.kernel_ir.tirx_adapter import lower_to_plain_tir


def _polynomial():
    b = Builder()
    x = b.argument("i32")
    shifted = b.binary("sub", x, b.literal("i32", 2))
    squared = b.binary("mul", shifted, shifted)
    return b.finish(b.binary("add", squared, x))


def _data():
    # The last element is the only active lane of a second group of 32.
    values = (-2147483648, 2147483647, 65537, -65536, *range(-14, 14), 46343)
    return tuple(tuple(values[i:i + 11]) for i in range(0, 33, 11))


def test_i32_map_preserves_wrapping_and_bounds_after_freezing():
    fn = _polynomial()
    module = lower_map(fn, (3, 11))
    data = _data()
    expected = tuple(tuple(execute(fn, (x,)) for x in row) for row in data)
    plain = lower_to_plain_tir(module)
    for program in (module, plain):
        result = execute_static_indexed_reference(program, {"src": data})
        assert not result.runtime_launch_executed
        assert tuple(tuple(n & 0xffffffff for n in row) for row in result.outputs["out"]) == expected
    func, = module.funcs
    assert [(p.name, p.dtype, p.shape) for p in func.params] == [
        ("src", ScalarType.I32, (3, 11)), ("out", ScalarType.I32, (3, 11)),
    ]
    assert (func.grid, func.threads) == ((2,), 32)
    ops = plain.funcs[0]["ops"]
    assert ops[0]["tir_op"] == "tir.parallel_for" and ops[0]["attrs"]["extent"] == 33
    assert ops[-1]["tir_op"] == "tir.indexed_store"
    assert ops[1]["attrs"]["expr"]["index"] == ops[-1]["attrs"]["index"] == {"kind": "thread_id_x"}


def test_repeated_squares_keep_one_definition_per_value():
    b = Builder()
    x = b.argument("i32")
    for _ in range(16):
        x = b.binary("mul", x, x)
    fn = b.finish(x)
    module = lower_map(fn, (1, 2))
    definitions = [op for op in module.funcs[0].body if op.op == "scalar_assign"]
    assert len(definitions) == len(fn.operations)
    assert definitions[0].args == ("src",)
    for previous, current in zip(definitions, definitions[1:]):
        assert current.args == (previous.attrs["target"],)
        expr = current.attrs["expr"]
        assert expr["left"] == expr["right"] == {"kind": "name", "name": current.args[0]}
    result = execute_static_indexed_reference(module, {"src": ((3, 4),)})
    assert tuple(x & 0xffffffff for x in result.outputs["out"][0]) == (pow(3, 1 << 16, 1 << 32), 0)


def test_map_uses_the_selected_result_and_signed_buffer_bits():
    b = Builder()
    x = b.argument("i32")
    result = b.binary("add", x, b.literal("i32", 0xffffffff))
    b.binary("sub", x, result)  # The last definition is not the return value.
    module = lower_map(b.finish(result), (1, 3))
    run = execute_static_indexed_reference(module, {"src": ((-2147483648, 0, 7),)})
    assert run.outputs["out"] == ((2147483647, -1, 6),)


@pytest.mark.parametrize("shape", [
    (), (2,), (2, 3, 4), [2, 3], (True, 3), (1, 2.0), (0, 3), (2, -1), (65536, 65536),
])
def test_map_refuses_invalid_shapes(shape):
    with pytest.raises(ValueError, match="shape"):
        lower_map(_polynomial(), shape)


def test_map_refuses_unsupported_arguments_control_flow_and_even_unused_types():
    b = Builder()
    with pytest.raises(ValueError, match="one argument"):
        lower_map(b.finish(b.literal("i32", 1)), (1, 2))
    b = Builder()
    x = b.argument("i32")
    b.argument("i32")
    with pytest.raises(ValueError, match="one argument"):
        lower_map(b.finish(x), (1, 2))
    b = Builder()
    x = b.argument("i32")
    b.literal("i64", 1)
    with pytest.raises(ValueError, match="i32"):
        lower_map(b.finish(x), (1, 2))
    b = Builder()
    x = b.argument("i32")
    b.jump(0, 1, x)
    y, = b.begin("i32")
    with pytest.raises(ValueError, match="control flow"):
        lower_map(b.finish(y), (1, 2))


@pytest.mark.parametrize("inputs", [
    {}, {"src": ((1,), (2,))}, {"src": ((1, 2.0),)}, {"src": ((True, 2),)},
    {"src": ((1 << 31, 0),)},
])
def test_map_requires_an_exact_signed_i32_matrix(inputs):
    with pytest.raises(KernelCpuReferenceError):
        execute_static_indexed_reference(lower_map(_polynomial(), (1, 2)), inputs)


@pytest.mark.parametrize("defect", ["extent", "reassign", "unbound", "second-store"])
def test_frozen_map_refuses_an_inconsistent_iteration_or_definition_order(defect):
    plain = lower_to_plain_tir(lower_map(_polynomial(), (1, 2)))
    ops = plain.funcs[0]["ops"]
    if defect == "extent":
        ops[0]["attrs"]["extent"] = 1
    elif defect == "reassign":
        ops[1]["attrs"]["declare"] = False
    elif defect == "unbound":
        ops[1], ops[-2] = ops[-2], ops[1]
    else:
        ops.append(ops[-1])
    with pytest.raises(KernelCpuReferenceError):
        execute_static_indexed_reference(plain, {"src": ((1, 2),)})


@pytest.mark.parametrize("change", [
    {"dtype": "f32"}, {"op": "div"}, {"site": 0}, {"left": {"kind": "literal", "value": 1.5}},
])
def test_wrapping_arithmetic_has_a_distinct_validated_contract(change):
    module = lower_map(_polynomial(), (1, 1))
    plain = lower_to_plain_tir(module)
    record = next(op["attrs"]["expr"] for op in plain.funcs[0]["ops"]
                  if op["attrs"].get("expr", {}).get("kind") == "wrapping_binary")
    record.update(change)
    with pytest.raises(KernelCpuReferenceError, match="wrapping"):
        execute_static_indexed_reference(plain, {"src": ((0,),)})
    expression = next(op.attrs["expr"] for op in module.funcs[0].body
                      if op.attrs.get("expr", {}).get("kind") == "wrapping_binary")
    expression.update(change)
    with pytest.raises(KernelIRError, match="wrapping"):
        validate_kernel(module)
