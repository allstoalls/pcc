"""Lower verified i32 scalar functions to shaped Kernel IR fills and maps."""

from pcc.ir.optimization.integer_fold_contract import signed_value
from pcc.kernel_ir.ir import (
    BufferParam, KernelFunc, KernelModule, KernelOp, ScalarType, validate_kernel,
)

from .model import Function, verify


def _element_count(shape: tuple[int, int]) -> int:
    if (type(shape) is not tuple or len(shape) != 2
            or any(type(n) is not int or n <= 0 for n in shape)
            or shape[0] * shape[1] >= 1 << 32):
        raise ValueError("expected a positive rank-two shape with a u32 element count")
    return shape[0] * shape[1]


def _kernel(name: str, count: int, params: tuple[BufferParam, ...],
            body: tuple[KernelOp, ...]) -> KernelModule:
    threads = 32
    blocks = (count + threads - 1) // threads
    kernel = KernelFunc(name, params=params, body=body, grid=(blocks,), threads=threads)
    return validate_kernel(KernelModule("structured", funcs=(kernel,)))


def lower_fill(function: Function, shape: tuple[int, int]) -> KernelModule:
    verify(function)
    count = _element_count(shape)
    if function.blocks:
        raise ValueError("kernel fill requires a constant expression without control flow")
    result = function.operations[function.result]
    if result.dtype != "i32" or any(op.opcode != "const" for op in function.operations):
        raise ValueError("kernel fill requires a closed constant i32 expression")
    out = BufferParam("out", ScalarType.I32, rank=2, shape=shape)
    fill = KernelOp("fill", ("out",), {"value": signed_value(result.value, 32)})
    return _kernel("fill_matrix", count, (out,), (fill,))


def lower_map(function: Function, shape: tuple[int, int]) -> KernelModule:
    """Apply one straight-line i32 function independently to each input lane."""
    verify(function)
    count = _element_count(shape)
    if function.blocks or sum(op.opcode == "arg" for op in function.operations) != 1:
        raise ValueError("kernel map requires one argument and no control flow")
    # Keep the map ABI and launch geometry fixed. Only lane-local arithmetic
    # can change. The same certificate covers every lane (eqsat_map.same_map).
    from pcc.ir.eqsat.optimize import optimize

    function = optimize(function, "metal").function
    src = BufferParam("src", ScalarType.I32, rank=2, shape=shape)
    out = BufferParam("out", ScalarType.I32, rank=2, shape=shape)
    gid = {"kind": "thread_id_x"}
    body = [KernelOp("parallel", (), {"extent": count})]
    # One local per definition keeps shared subexpressions shared even after
    # serializing the kernel. Inlining both sides of repeated squares doubles
    # the expression tree at every step.
    for index, op in enumerate(function.operations):
        if op.dtype != "i32":
            raise ValueError("kernel map requires i32 values throughout")
        if op.opcode == "arg":
            refs = ("src",)
            expr = {"kind": "load", "buffer": "src", "index": gid}
        elif op.opcode == "const":
            refs = ()
            expr = {"kind": "literal", "value": signed_value(op.value, 32)}
        elif op.opcode in {"add", "sub", "mul"}:
            left, right = (f"v{operand}" for operand in op.operands)
            refs = (left,) if left == right else (left, right)
            expr = {
                "kind": "wrapping_binary", "dtype": "i32", "op": op.opcode,
                "left": {"kind": "name", "name": left},
                "right": {"kind": "name", "name": right},
            }
        else:
            raise ValueError(f"unsupported kernel map operation {op.opcode!r}")
        body.append(KernelOp("scalar_assign", refs, {
            "target": f"v{index}", "declare": True, "dtype": "i32", "expr": expr,
        }))
    result = f"v{function.result}"
    body.append(KernelOp("indexed_store", ("out", result), {
        "index": gid, "value": {"kind": "name", "name": result},
    }))
    return _kernel("map_matrix", count, (src, out), tuple(body))
