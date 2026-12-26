"""PCC Kernel IR — the kernel-ONLY IR boundary (row K-P0-TVM-KERNEL-IR).

This is the narrowest IR in pcc: it may carry only what a GPU/tile kernel is
legally allowed to see. Concretely:

  * POD scalar parameters (i8/i16/i32/i64/f16/f32/f64/bool, unsigned variants,
    and pcc.i64/pcc.u64)
  * buffer-handle parameters (opaque device/host buffer views, NOT PyObject*)
  * layout metadata (row-major / col-major / an opaque named TileLayout)
  * thread / block binding + memory scope (global/shared/fragment/local)
  * fence / barrier tokens

It EXPLICITLY REJECTS every host escape: Python ``list`` / ``dict`` / arbitrary
``PyObject`` references / weakrefs / finalizers (``__del__``) / GC-frame
escapes. ``validate_kernel`` RAISES on any of these — that raise IS the
enforcement of the hard claim boundary "device IR never sees a GC-managed
PyObject" (see docs/design/pcc-kernel-ir.md §4).

The default helpers are metadata/golden-oriented, but the IR is also consumed by
the Metal artifact proof path. Device-local buffers are modeled separately from
host-visible parameters so threadgroup/local storage cannot be mistaken for a
CPU host-launch argument.

Importable standalone::

    from pcc.kernel_ir.ir import KernelModule, validate_kernel, dump_kernel
"""

from __future__ import annotations

import enum
import math
from dataclasses import dataclass, field
from typing import Any


class KernelIRError(ValueError):
    """A kernel IR construct violated the kernel-only boundary."""


class ScalarType(enum.Enum):
    """POD scalar types a kernel parameter/value may carry.

    ``INT`` here is the *value-projected* small-int lane meaning of Python
    ``int`` (see AGENTS.md obligation 7): a kernel scalar is a proven-in-range
    machine scalar, never a boxed bignum. Arbitrary-precision int cannot cross
    the kernel frontier — that would be a boxed PyObject, which the validator
    rejects.
    """

    BOOL = "bool"
    I8 = "i8"
    U8 = "u8"
    I16 = "i16"
    U16 = "u16"
    I32 = "i32"
    I64 = "i64"
    U32 = "u32"
    U64 = "u64"
    F16 = "f16"
    F32 = "f32"
    F64 = "f64"
    # bfloat16, the high half of a binary32 value. Only a buffer element:
    # such a buffer is read-only, and each element read widens exactly to f32.
    BF16 = "bf16"


class MemoryScope(enum.Enum):
    """Memory scope a buffer lives in. Written into the IR, never guessed at
    codegen time (research report: scope + sync must be in the kernel IR)."""

    GLOBAL = "global"
    SHARED = "shared"
    FRAGMENT = "fragment"
    LOCAL = "local"


class Layout(enum.Enum):
    """Buffer layout. ``TILE`` is an opaque named TileLayout resolved later by
    the layout applier; it is a first-class citizen, not decoration."""

    ROW_MAJOR = "row_major"
    COL_MAJOR = "col_major"
    TILE = "tile"
    SWIZZLED = "swizzled"


# Type tags that a kernel parameter may NEVER carry. Kept as strings so this
# module has no dependency on the pcc runtime object model.
_REJECTED_PARAM_KINDS = frozenset(
    {
        "list",
        "dict",
        "set",
        "tuple",
        "pyobject",
        "object",
        "weakref",
        "finalizer",
        "gc_frame",
        "generator",
        "coroutine",
    }
)


@dataclass(frozen=True)
class ScalarParam:
    """A POD scalar kernel parameter."""

    name: str
    dtype: ScalarType

    def to_dict(self) -> dict[str, Any]:
        return {"kind": "scalar", "name": self.name, "dtype": self.dtype.value}


@dataclass(frozen=True)
class BufferParam:
    """A buffer-handle kernel parameter.

    ``rank`` + ``dtype`` + ``scope`` + ``layout`` are static metadata. The
    buffer itself is an opaque handle at runtime (see hmm_fence.PccBufferHandle);
    the kernel never receives the address of a GC-managed object.
    """

    name: str
    dtype: ScalarType
    rank: int
    shape: tuple[int, ...] | None = None
    scope: MemoryScope = MemoryScope.GLOBAL
    layout: Layout = Layout.ROW_MAJOR

    def to_dict(self) -> dict[str, Any]:
        data: dict[str, Any] = {
            "kind": "buffer",
            "name": self.name,
            "dtype": self.dtype.value,
            "rank": self.rank,
            "scope": self.scope.value,
            "layout": self.layout.value,
        }
        if self.shape is not None:
            data["shape"] = list(self.shape)
        return data


@dataclass(frozen=True)
class LocalBuffer:
    """A device-local buffer allocated inside one kernel function.

    This is not a host launch parameter. ``scope`` must be a device-local scope:
    shared/threadgroup, fragment, or local. ``shape`` is static so source
    emitters and TIR-shape oracles can prove a bounded allocation.
    """

    name: str
    dtype: ScalarType
    shape: tuple[int, ...]
    scope: MemoryScope
    layout: Layout = Layout.ROW_MAJOR

    @property
    def rank(self) -> int:
        return len(self.shape)

    def to_dict(self) -> dict[str, Any]:
        return {
            "kind": "local_buffer",
            "name": self.name,
            "dtype": self.dtype.value,
            "rank": self.rank,
            "shape": list(self.shape),
            "scope": self.scope.value,
            "layout": self.layout.value,
        }


# A kernel body, in this first slice, is a flat list of tile-primitive ops
# represented as records. Real lowering is done by tirx_adapter; here we only
# model enough structure to validate escapes and to dump a golden.
@dataclass(frozen=True)
class KernelOp:
    """One tile-level operation in the kernel body.

    ``op`` is one of the accepted primitive names (copy/atomic_add/fill/gemm/
    gemm_sp/parallel/barrier/fence/elementwise_add/swizzle/layout_annotation)
    or the structured scalar/indexed subset used by ``@gpu.kernel``.
    ``args`` reference parameter/local names (strings) only — never live Python
    objects.
    """

    op: str
    args: tuple[str, ...] = ()
    attrs: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {"op": self.op, "args": list(self.args), "attrs": dict(self.attrs)}


_ACCEPTED_OPS = frozenset(
    {
        "copy",
        "atomic_add",
        "copy_async",
        "fill",
        "gemm",
        "gemm_sp",
        "reduce",
        "parallel",
        "barrier",
        "fence",
        "elementwise_add",
        "scalar_assign",
        "indexed_store",
        "if_begin",
        "else",
        "if_end",
        "for_begin",
        "for_end",
        "while_begin",
        "while_end",
        "break",
        "continue",
        "launch_guard",
        "fault_scope",
        "group_scope",
        "shared_array",
        "group_barrier",
        "shuffle_assign",
        "swizzle",
        "layout_annotation",
    }
)


@dataclass(frozen=True)
class KernelFunc:
    """A single kernel function: host params, device locals, and tile ops."""

    name: str
    params: tuple[Any, ...] = ()
    locals: tuple[LocalBuffer, ...] = ()
    body: tuple[KernelOp, ...] = ()
    grid: tuple[int, ...] = ()
    threads: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "grid": list(self.grid),
            "threads": self.threads,
            "params": [p.to_dict() for p in self.params],
            "locals": [l.to_dict() for l in self.locals],
            "body": [op.to_dict() for op in self.body],
        }


@dataclass(frozen=True)
class KernelModule:
    """A kernel-only IR module — the stable boundary between pcc HIR and the
    TIRx-compatible lowering layer."""

    name: str
    funcs: tuple[KernelFunc, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "module": self.name,
            "kernel_ir_version": 1,
            "funcs": [f.to_dict() for f in self.funcs],
        }


def _validate_param(param: Any, *, func_name: str) -> None:
    if isinstance(param, ScalarParam):
        if not isinstance(param.dtype, ScalarType) or param.dtype is ScalarType.BF16:
            raise KernelIRError(
                f"kernel {func_name!r} param {param.name!r}: bad scalar dtype {param.dtype!r}"
            )
        return
    if isinstance(param, BufferParam):
        if not isinstance(param.dtype, ScalarType):
            raise KernelIRError(
                f"kernel {func_name!r} buffer {param.name!r}: bad element dtype {param.dtype!r}"
            )
        if param.rank < 0:
            raise KernelIRError(
                f"kernel {func_name!r} buffer {param.name!r}: negative rank {param.rank}"
            )
        if param.shape is not None:
            if len(param.shape) != param.rank:
                raise KernelIRError(
                    f"kernel {func_name!r} buffer {param.name!r}: shape rank "
                    f"{len(param.shape)} does not match rank {param.rank}"
                )
            if any((not isinstance(dim, int)) or dim <= 0 for dim in param.shape):
                raise KernelIRError(
                    f"kernel {func_name!r} buffer {param.name!r}: bad shape "
                    f"{param.shape!r}"
                )
        if not isinstance(param.scope, MemoryScope):
            raise KernelIRError(
                f"kernel {func_name!r} buffer {param.name!r}: bad scope {param.scope!r}"
            )
        if not isinstance(param.layout, Layout):
            raise KernelIRError(
                f"kernel {func_name!r} buffer {param.name!r}: bad layout {param.layout!r}"
            )
        return

    # Anything else is a host escape. Name the specific escape kind if we can.
    kind = _classify_escape(param)
    raise KernelIRError(
        f"kernel {func_name!r}: parameter {param!r} is a host escape "
        f"({kind}); the kernel IR only accepts POD scalar + buffer handle "
        f"parameters. list/dict/PyObject/weakref/finalizer/GC-frame are rejected."
    )


def _validate_local(local: Any, *, func_name: str) -> None:
    if not isinstance(local, LocalBuffer):
        kind = _classify_escape(local)
        raise KernelIRError(
            f"kernel {func_name!r}: local {local!r} is a host escape ({kind}); "
            "device locals must be LocalBuffer records"
        )
    if not isinstance(local.dtype, ScalarType) or local.dtype is ScalarType.BF16:
        raise KernelIRError(
            f"kernel {func_name!r} local {local.name!r}: bad dtype {local.dtype!r}"
        )
    if not isinstance(local.scope, MemoryScope):
        raise KernelIRError(
            f"kernel {func_name!r} local {local.name!r}: bad scope {local.scope!r}"
        )
    if not isinstance(local.layout, Layout):
        raise KernelIRError(
            f"kernel {func_name!r} local {local.name!r}: bad layout {local.layout!r}"
        )
    if local.scope == MemoryScope.GLOBAL:
        raise KernelIRError(
            f"kernel {func_name!r} local {local.name!r}: local buffers cannot "
            "use global scope; global buffers are host-visible params"
        )
    if not local.shape:
        raise KernelIRError(
            f"kernel {func_name!r} local {local.name!r}: shape must be non-empty"
        )
    if any((not isinstance(dim, int)) or dim <= 0 for dim in local.shape):
        raise KernelIRError(
            f"kernel {func_name!r} local {local.name!r}: bad shape {local.shape!r}"
        )


def _classify_escape(value: Any) -> str:
    """Best-effort classification of a rejected value into an escape kind."""
    if isinstance(value, (list,)):
        return "list"
    if isinstance(value, dict):
        return "dict"
    if isinstance(value, set):
        return "set"
    if isinstance(value, tuple):
        return "tuple"
    # weakref, finalizer, generator, coroutine, or an arbitrary PyObject.
    tyname = type(value).__name__.lower()
    for kind in _REJECTED_PARAM_KINDS:
        if kind in tyname:
            return kind
    # A caller may pass an explicit sentinel tag e.g. {"kind": "weakref"}.
    if hasattr(value, "kind") and isinstance(getattr(value, "kind"), str):
        tag = getattr(value, "kind").lower()
        if tag in _REJECTED_PARAM_KINDS:
            return tag
    # Objects that define __del__ are finalizer-bearing host objects.
    if getattr(type(value), "__del__", None) is not None:
        return "finalizer"
    return "pyobject"


_INDEXED_BINARY_OPS = frozenset({"add", "sub", "mul", "div"})
# A binary or compare record with dtype "f32" has Python's binary32 meaning,
# subnormals included; one without a dtype is the device's own operation.
_F32_BINARY_OPS = frozenset({"add", "sub", "mul"})
_INDEXED_COMPARE_OPS = frozenset({"lt", "le", "gt", "ge", "eq", "ne"})
# Conversions that cannot fail: (from, to).
_CONVERSIONS = frozenset({
    ("i32", "f32"), ("u32", "f32"), ("bool", "f32"), ("bool", "i32"),
    ("bool", "u32"), ("i32", "i64"), ("u32", "i64"),
    # A bf16 element read from its buffer; see _check_bf16_buffers.
    ("bf16", "f32"),
})
# Operations that can raise, by op: the operand types they accept.
_CHECKED_BINARY = {
    "truediv": frozenset({"f32"}),
    "floordiv": frozenset({"i32", "u32"}),
    "mod": frozenset({"i32", "u32"}),
    "add": frozenset({"i32", "u32"}),
    "sub": frozenset({"i32", "u32"}),
    "mul": frozenset({"i32", "u32"}),
}
_CHECKED_CONVERSIONS = frozenset({("f32", "i32"), ("u32", "i32")})
# Exact unary operations on binary32 values, and the i32 ones that can raise.
_UNARY = {"neg": frozenset({"f32"}), "abs": frozenset({"f32"})}
# neg and abs of an i32 overflow at -2**31; math.sqrt raises for a negative
# operand and math.exp for a finite operand whose result overflows.
_CHECKED_UNARY = {
    "neg": frozenset({"i32"}),
    "abs": frozenset({"i32"}),
    "sqrt": frozenset({"f32"}),
    "exp": frozenset({"f32"}),
}
_LOGICAL_OPS = frozenset({"and", "or"})
_MINMAX_DTYPES = frozenset({"f32", "i32", "u32"})
# Storing an integer into an integer buffer of the other type.
_NARROWINGS = frozenset({("i32", "u32"), ("u32", "i32")})
# A fault key is site << 4 | code in 32 bits.
FAULT_SITE_LIMIT = 1 << 28


def _check_index_buffer(index: Any, buffer: str, *, func_name: str) -> None:
    """A checked index belongs to the buffer it indexes."""
    if isinstance(index, dict) and index.get("kind") == "checked_index":
        if index.get("buffer") != buffer:
            raise KernelIRError(
                f"kernel {func_name!r}: checked_index of {index.get('buffer')!r} "
                f"indexes buffer {buffer!r}"
            )


# Thread positions an expression may read: each takes no fields.
POSITION_KINDS = frozenset({
    "thread_id_x", "thread_id_y", "thread_id_z",
    "local_id_x", "local_id_y", "local_id_z",
    "group_id_x", "group_id_y", "group_id_z",
    "lane_id",
})
# Group kernels: a group's shared arrays hold at most this many elements in
# all, the threadgroup memory of every Apple GPU less 16 bytes the group's
# fault key takes; a shuffle is one of these modes.
SHARED_ELEMENTS_LIMIT = (32768 - 16) // 4
_SHUFFLE_MODES = frozenset({"xor", "down"})


def _is_wide_int(expr: Any) -> bool:
    return isinstance(expr, dict) and expr.get("kind") == "convert" and expr.get("to") == "i64"


def _validate_site(expr: dict, *, func_name: str, faults: bool) -> None:
    site = expr.get("site")
    if isinstance(site, bool) or not isinstance(site, int) or not 0 < site < FAULT_SITE_LIMIT:
        raise KernelIRError(f"kernel {func_name!r}: bad fault site {site!r}")
    if not faults:
        raise KernelIRError(
            f"kernel {func_name!r}: {expr.get('kind')} {expr.get('op', '')!s} "
            "can raise but no fault_scope precedes it"
        )


def wrapping_binary_names(expr: dict[str, Any]) -> tuple[str, str]:
    """Read a fixed-width operation on two scalar definitions, with no fault site."""
    if (set(expr) != {"kind", "op", "dtype", "left", "right"}
            or expr["kind"] != "wrapping_binary" or expr["dtype"] != "i32"
            or expr["op"] not in ("add", "sub", "mul")):
        raise KernelIRError("expected wrapping i32 add, sub or mul")
    for operand in (expr["left"], expr["right"]):
        if (not isinstance(operand, dict) or set(operand) != {"kind", "name"}
                or operand["kind"] != "name" or not isinstance(operand["name"], str)
                or not operand["name"]):
            raise KernelIRError("wrapping operands must name scalars")
    return expr["left"]["name"], expr["right"]["name"]


def _validate_indexed_expr(
    expr: Any, *, func_name: str, faults: bool = False
) -> set[str]:
    """Validate one JSON-shaped indexed expression and return name refs.

    ``faults`` says whether a ``fault_scope`` is open, which an operation that
    can raise requires.
    """
    if not isinstance(expr, dict):
        raise KernelIRError(
            f"kernel {func_name!r}: indexed expression must be a record, got "
            f"{type(expr).__name__}"
        )
    kind = expr.get("kind")
    if kind == "name":
        if set(expr) != {"kind", "name"}:
            raise KernelIRError(
                f"kernel {func_name!r}: indexed name has unexpected fields"
            )
        name = expr.get("name")
        if not isinstance(name, str) or not name:
            raise KernelIRError(f"kernel {func_name!r}: bad indexed name {name!r}")
        return {name}
    if kind == "literal":
        if set(expr) != {"kind", "value"}:
            raise KernelIRError(
                f"kernel {func_name!r}: indexed literal has unexpected fields"
            )
        value = expr.get("value")
        if isinstance(value, bool):
            return set()
        if isinstance(value, int) and -(1 << 31) <= value < (1 << 32):
            return set()
        if isinstance(value, float) and math.isfinite(value):
            return set()
        raise KernelIRError(
            f"kernel {func_name!r}: indexed literal must be bool/int/finite float"
        )
    if kind in POSITION_KINDS:
        if set(expr) != {"kind"}:
            raise KernelIRError(
                f"kernel {func_name!r}: {kind} expression has unexpected fields"
            )
        return set()
    if kind == "checked_lane":
        # A shuffle's lane offset: in range(32), else the launch raises.
        if set(expr) != {"kind", "dtype", "value", "site"}:
            raise KernelIRError(
                f"kernel {func_name!r}: checked_lane expression has unexpected fields"
            )
        if expr.get("dtype") not in {ScalarType.I32.value, ScalarType.U32.value}:
            raise KernelIRError(f"kernel {func_name!r}: a lane offset must be i32 or u32")
        _validate_site(expr, func_name=func_name, faults=faults)
        return _validate_indexed_expr(expr.get("value"), func_name=func_name, faults=faults)
    if kind == "load":
        if set(expr) != {"kind", "buffer", "index"}:
            raise KernelIRError(
                f"kernel {func_name!r}: indexed load has unexpected fields"
            )
        buffer = expr.get("buffer")
        if not isinstance(buffer, str) or not buffer:
            raise KernelIRError(f"kernel {func_name!r}: indexed load has bad buffer")
        _check_index_buffer(expr.get("index"), buffer, func_name=func_name)
        return {buffer} | _validate_indexed_expr(
            expr.get("index"), func_name=func_name, faults=faults
        )
    if kind == "convert":
        if set(expr) != {"kind", "to", "from", "value"}:
            raise KernelIRError(
                f"kernel {func_name!r}: convert expression has unexpected fields"
            )
        if (expr.get("from"), expr.get("to")) not in _CONVERSIONS:
            raise KernelIRError(
                f"kernel {func_name!r}: unsupported conversion "
                f"{expr.get('from')!r} -> {expr.get('to')!r}"
            )
        return _validate_indexed_expr(expr.get("value"), func_name=func_name, faults=faults)
    if kind == "checked_convert":
        if set(expr) != {"kind", "to", "from", "value", "site"}:
            raise KernelIRError(
                f"kernel {func_name!r}: checked_convert expression has unexpected fields"
            )
        if (expr.get("from"), expr.get("to")) not in _CHECKED_CONVERSIONS:
            raise KernelIRError(
                f"kernel {func_name!r}: unsupported checked conversion "
                f"{expr.get('from')!r} -> {expr.get('to')!r}"
            )
        _validate_site(expr, func_name=func_name, faults=faults)
        return _validate_indexed_expr(expr.get("value"), func_name=func_name, faults=faults)
    if kind == "wrapping_binary":
        return set(wrapping_binary_names(expr))
    if kind == "checked_binary":
        if set(expr) != {"kind", "op", "dtype", "left", "right", "site"}:
            raise KernelIRError(
                f"kernel {func_name!r}: checked_binary expression has unexpected fields"
            )
        op = expr.get("op")
        if expr.get("dtype") not in _CHECKED_BINARY.get(op, ()):
            raise KernelIRError(
                f"kernel {func_name!r}: unsupported checked binary "
                f"{op!r} on {expr.get('dtype')!r}"
            )
        _validate_site(expr, func_name=func_name, faults=faults)
        return _validate_indexed_expr(
            expr.get("left"), func_name=func_name, faults=faults
        ) | _validate_indexed_expr(expr.get("right"), func_name=func_name, faults=faults)
    if kind in {"unary", "checked_unary"}:
        checked = kind == "checked_unary"
        fields = {"kind", "op", "dtype", "value"} | ({"site"} if checked else set())
        if set(expr) != fields:
            raise KernelIRError(
                f"kernel {func_name!r}: {kind} expression has unexpected fields"
            )
        table = _CHECKED_UNARY if checked else _UNARY
        if expr.get("dtype") not in table.get(expr.get("op"), ()):
            raise KernelIRError(
                f"kernel {func_name!r}: unsupported {kind} "
                f"{expr.get('op')!r} on {expr.get('dtype')!r}"
            )
        if checked:
            _validate_site(expr, func_name=func_name, faults=faults)
        return _validate_indexed_expr(expr.get("value"), func_name=func_name, faults=faults)
    if kind == "checked_index":
        if set(expr) != {"kind", "buffer", "length", "store", "index", "site"}:
            raise KernelIRError(
                f"kernel {func_name!r}: checked_index expression has unexpected fields"
            )
        buffer, length = expr.get("buffer"), expr.get("length")
        if not isinstance(buffer, str) or not buffer or not isinstance(length, str) or not length:
            raise KernelIRError(
                f"kernel {func_name!r}: checked_index needs a buffer and its length parameter"
            )
        if not isinstance(expr.get("store"), bool):
            raise KernelIRError(f"kernel {func_name!r}: checked_index store flag must be bool")
        _validate_site(expr, func_name=func_name, faults=faults)
        return {length} | _validate_indexed_expr(
            expr.get("index"), func_name=func_name, faults=faults
        )
    if kind == "checked_narrow":
        if set(expr) != {"kind", "to", "from", "value", "site"}:
            raise KernelIRError(
                f"kernel {func_name!r}: checked_narrow expression has unexpected fields"
            )
        if (expr.get("from"), expr.get("to")) not in _NARROWINGS:
            raise KernelIRError(
                f"kernel {func_name!r}: unsupported checked narrowing "
                f"{expr.get('from')!r} -> {expr.get('to')!r}"
            )
        _validate_site(expr, func_name=func_name, faults=faults)
        return _validate_indexed_expr(expr.get("value"), func_name=func_name, faults=faults)
    if kind == "not":
        if set(expr) != {"kind", "value"}:
            raise KernelIRError(
                f"kernel {func_name!r}: not expression has unexpected fields"
            )
        return _validate_indexed_expr(expr.get("value"), func_name=func_name, faults=faults)
    if kind in {"logical", "minmax"}:
        fields = {"kind", "op", "left", "right"} | ({"dtype"} if kind == "minmax" else set())
        if set(expr) != fields:
            raise KernelIRError(
                f"kernel {func_name!r}: {kind} expression has unexpected fields"
            )
        ops = _LOGICAL_OPS if kind == "logical" else {"min", "max"}
        if expr.get("op") not in ops:
            raise KernelIRError(
                f"kernel {func_name!r}: unsupported {kind} op {expr.get('op')!r}"
            )
        if kind == "minmax" and expr.get("dtype") not in _MINMAX_DTYPES:
            raise KernelIRError(
                f"kernel {func_name!r}: unsupported minmax dtype {expr.get('dtype')!r}"
            )
        return _validate_indexed_expr(
            expr.get("left"), func_name=func_name, faults=faults
        ) | _validate_indexed_expr(expr.get("right"), func_name=func_name, faults=faults)
    if kind == "compare_exact":
        if set(expr) != {"kind", "op", "left", "right"}:
            raise KernelIRError(
                f"kernel {func_name!r}: compare_exact expression has unexpected fields"
            )
        if expr.get("op") not in _INDEXED_COMPARE_OPS:
            raise KernelIRError(
                f"kernel {func_name!r}: unsupported compare_exact op {expr.get('op')!r}"
            )
        if _is_wide_int(expr.get("left")) == _is_wide_int(expr.get("right")):
            raise KernelIRError(
                f"kernel {func_name!r}: compare_exact needs one binary32 side and "
                "one integer side converted to i64"
            )
        return _validate_indexed_expr(
            expr.get("left"), func_name=func_name, faults=faults
        ) | _validate_indexed_expr(expr.get("right"), func_name=func_name, faults=faults)
    if kind == "binary":
        if set(expr) - {"dtype"} != {"kind", "op", "left", "right"}:
            raise KernelIRError(
                f"kernel {func_name!r}: indexed binary expression has unexpected fields"
            )
        op = expr.get("op")
        if op not in _INDEXED_BINARY_OPS:
            raise KernelIRError(
                f"kernel {func_name!r}: unsupported indexed binary op {op!r}"
            )
        if "dtype" in expr and (expr["dtype"] != "f32" or op not in _F32_BINARY_OPS):
            raise KernelIRError(
                f"kernel {func_name!r}: unsupported binary {op!r} on {expr['dtype']!r}"
            )
        return _validate_indexed_expr(
            expr.get("left"), func_name=func_name, faults=faults
        ) | _validate_indexed_expr(expr.get("right"), func_name=func_name, faults=faults)
    if kind == "compare":
        if set(expr) - {"dtype"} != {"kind", "op", "left", "right"}:
            raise KernelIRError(
                f"kernel {func_name!r}: indexed compare expression has unexpected fields"
            )
        op = expr.get("op")
        if op not in _INDEXED_COMPARE_OPS:
            raise KernelIRError(
                f"kernel {func_name!r}: unsupported indexed compare op {op!r}"
            )
        if "dtype" in expr and expr["dtype"] != "f32":
            raise KernelIRError(
                f"kernel {func_name!r}: unsupported compare on {expr['dtype']!r}"
            )
        return _validate_indexed_expr(
            expr.get("left"), func_name=func_name, faults=faults
        ) | _validate_indexed_expr(expr.get("right"), func_name=func_name, faults=faults)
    raise KernelIRError(
        f"kernel {func_name!r}: unsupported indexed expression kind {kind!r}"
    )


def _validate_indexed_op(
    op: KernelOp,
    *,
    func_name: str,
    visible: set[str],
    faults: bool = False,
) -> tuple[set[str], str | None]:
    """Validate structured ops; return updated visible names + control action."""
    attrs = op.attrs
    refs: set[str]
    if op.op in {"launch_guard", "fault_scope", "group_scope"}:
        if attrs or len(op.args) != 1:
            raise KernelIRError(
                f"kernel {func_name!r}: {op.op} takes one parameter name and no attrs"
            )
        refs = {op.args[0]}
        updated = set(visible)
    elif op.op == "shared_array":
        if op.args or set(attrs) != {"name", "dtype", "size", "length"}:
            raise KernelIRError(
                f"kernel {func_name!r}: shared_array takes no args and a name, "
                "dtype, size and length"
            )
        name, length, size = attrs.get("name"), attrs.get("length"), attrs.get("size")
        if (
            not isinstance(name, str) or not name
            or not isinstance(length, str) or not length or name == length
        ):
            raise KernelIRError(f"kernel {func_name!r}: shared_array has bad names")
        if attrs.get("dtype") not in {item.value for item in (ScalarType.F32, ScalarType.I32, ScalarType.U32)}:
            raise KernelIRError(f"kernel {func_name!r}: shared array {name!r} has a bad dtype")
        if isinstance(size, bool) or not isinstance(size, int) or not 0 < size <= SHARED_ELEMENTS_LIMIT:
            raise KernelIRError(f"kernel {func_name!r}: shared array {name!r} has a bad size")
        if name in visible or length in visible:
            raise KernelIRError(f"kernel {func_name!r}: shared array {name!r} is not a new name")
        refs = set()
        updated = set(visible) | {name, length}
    elif op.op == "group_barrier":
        if op.args or attrs:
            raise KernelIRError(f"kernel {func_name!r}: group_barrier takes no args or attrs")
        refs = set()
        updated = set(visible)
    elif op.op == "shuffle_assign":
        if set(attrs) != {"target", "dtype", "declare", "mode", "value", "lane"}:
            raise KernelIRError(f"kernel {func_name!r}: shuffle assign has unexpected attrs")
        target, declare = attrs.get("target"), attrs.get("declare")
        if not isinstance(target, str) or not target or not isinstance(declare, bool):
            raise KernelIRError(f"kernel {func_name!r}: shuffle assign has a bad target")
        if attrs.get("dtype") not in {item.value for item in (ScalarType.F32, ScalarType.I32, ScalarType.U32)}:
            raise KernelIRError(f"kernel {func_name!r}: a shuffle moves an f32, i32 or u32 value")
        if attrs.get("mode") not in _SHUFFLE_MODES:
            raise KernelIRError(f"kernel {func_name!r}: unknown shuffle {attrs.get('mode')!r}")
        lane = attrs.get("lane")
        if not isinstance(lane, dict) or lane.get("kind") != "checked_lane":
            raise KernelIRError(f"kernel {func_name!r}: a shuffle's lane offset is a checked_lane")
        refs = _validate_indexed_expr(attrs.get("value"), func_name=func_name, faults=faults)
        refs |= _validate_indexed_expr(lane, func_name=func_name, faults=faults)
        if declare and target in visible:
            raise KernelIRError(f"kernel {func_name!r}: scalar {target!r} redeclared in one scope")
        if not declare and target not in visible:
            raise KernelIRError(f"kernel {func_name!r}: assignment to unknown scalar {target!r}")
        updated = set(visible) | {target}
    elif op.op == "scalar_assign":
        if set(attrs) != {"target", "dtype", "declare", "expr"}:
            raise KernelIRError(
                f"kernel {func_name!r}: scalar assign has unexpected attrs"
            )
        target = attrs.get("target")
        dtype = attrs.get("dtype")
        declare = attrs.get("declare")
        if not isinstance(target, str) or not target:
            raise KernelIRError(f"kernel {func_name!r}: scalar assign has bad target")
        if dtype not in {item.value for item in ScalarType}:
            raise KernelIRError(
                f"kernel {func_name!r}: scalar assign has bad dtype {dtype!r}"
            )
        if not isinstance(declare, bool):
            raise KernelIRError(
                f"kernel {func_name!r}: scalar assign declare flag must be bool"
            )
        refs = _validate_indexed_expr(attrs.get("expr"), func_name=func_name, faults=faults)
        if declare and target in visible:
            raise KernelIRError(
                f"kernel {func_name!r}: scalar {target!r} redeclared in one scope"
            )
        if not declare and target not in visible:
            raise KernelIRError(
                f"kernel {func_name!r}: assignment to unknown scalar {target!r}"
            )
        updated = set(visible)
        updated.add(target)
    elif op.op == "indexed_store":
        if set(attrs) != {"index", "value"}:
            raise KernelIRError(
                f"kernel {func_name!r}: indexed store has unexpected attrs"
            )
        if not op.args:
            raise KernelIRError(f"kernel {func_name!r}: indexed store has no target")
        refs = {op.args[0]}
        _check_index_buffer(attrs.get("index"), op.args[0], func_name=func_name)
        refs |= _validate_indexed_expr(attrs.get("index"), func_name=func_name, faults=faults)
        refs |= _validate_indexed_expr(attrs.get("value"), func_name=func_name, faults=faults)
        updated = set(visible)
    elif op.op == "if_begin":
        if set(attrs) != {"condition"}:
            raise KernelIRError(
                f"kernel {func_name!r}: if_begin has unexpected attrs"
            )
        refs = _validate_indexed_expr(attrs.get("condition"), func_name=func_name, faults=faults)
        updated = set(visible)
    elif op.op == "while_begin":
        if set(attrs) != {"condition"}:
            raise KernelIRError(
                f"kernel {func_name!r}: while_begin has unexpected attrs"
            )
        refs = _validate_indexed_expr(attrs.get("condition"), func_name=func_name, faults=faults)
        updated = set(visible)
    elif op.op == "for_begin":
        # for var in range(start, stop, step): start and stop are evaluated
        # once, step is a nonzero integer literal, var is a fresh read-only
        # name visible only in the body.
        if set(attrs) - {"uniform"} != {"var", "dtype", "start", "stop", "step"} or (
            "uniform" in attrs and attrs["uniform"] is not True
        ):
            raise KernelIRError(
                f"kernel {func_name!r}: for_begin has unexpected attrs"
            )
        var = attrs.get("var")
        step = attrs.get("step")
        if not isinstance(var, str) or not var:
            raise KernelIRError(f"kernel {func_name!r}: for_begin has bad var")
        if attrs.get("dtype") not in {ScalarType.I32.value, ScalarType.U32.value}:
            raise KernelIRError(
                f"kernel {func_name!r}: loop variable {var!r} must be i32 or u32"
            )
        if (
            isinstance(step, bool)
            or not isinstance(step, int)
            or step == 0
            or not -(1 << 31) <= step < (1 << 31)
        ):
            raise KernelIRError(
                f"kernel {func_name!r}: loop step must be a nonzero i32 literal"
            )
        if var in visible:
            raise KernelIRError(
                f"kernel {func_name!r}: loop variable {var!r} is not a new name"
            )
        refs = _validate_indexed_expr(attrs.get("start"), func_name=func_name, faults=faults)
        refs |= _validate_indexed_expr(attrs.get("stop"), func_name=func_name, faults=faults)
        updated = set(visible)
        updated.add(var)
    elif op.op in {"else", "if_end", "for_end", "while_end", "break", "continue"}:
        if op.args or attrs:
            raise KernelIRError(
                f"kernel {func_name!r}: {op.op} marker must carry no args/attrs"
            )
        return set(visible), op.op
    else:
        return set(visible), None
    missing = sorted(refs - visible)
    if missing:
        raise KernelIRError(
            f"kernel {func_name!r}: op {op.op!r} references unknown symbol(s) {missing}"
        )
    if set(op.args) != refs:
        raise KernelIRError(
            f"kernel {func_name!r}: op {op.op!r} args must exactly list expression "
            f"references; got {sorted(set(op.args))}, expected {sorted(refs)}"
        )
    if op.op in {"if_begin", "for_begin", "while_begin"}:
        return updated, op.op
    return updated, None


def _check_bf16_buffers(func: "KernelFunc") -> None:
    """A bf16 buffer is only read, and each read is widened to f32 at once:
    every load of it is the value of a bf16 -> f32 conversion, and that
    conversion reads nothing else."""
    bf16 = {
        param.name for param in func.params
        if isinstance(param, BufferParam) and param.dtype is ScalarType.BF16
    }

    def walk(record: Any) -> None:
        if isinstance(record, (list, tuple)):
            for item in record:
                walk(item)
            return
        if not isinstance(record, dict):
            return
        kind = record.get("kind")
        if kind == "convert" and record.get("from") == ScalarType.BF16.value:
            value = record.get("value")
            if not (
                isinstance(value, dict) and value.get("kind") == "load"
                and value.get("buffer") in bf16
            ):
                raise KernelIRError(
                    f"kernel {func.name!r}: a bf16 conversion must read a bf16 buffer"
                )
            walk(value.get("index"))
            return
        if kind == "load" and record.get("buffer") in bf16:
            raise KernelIRError(
                f"kernel {func.name!r}: bf16 buffer {record.get('buffer')!r} is read "
                "only through a conversion to f32"
            )
        for item in record.values():
            walk(item)

    for op in func.body:
        if op.op == "indexed_store" and op.args and op.args[0] in bf16:
            raise KernelIRError(f"kernel {func.name!r}: bf16 buffer {op.args[0]!r} is read-only")
        walk(op.attrs)


def validate_kernel(module: KernelModule) -> KernelModule:
    """Validate that *module* stays inside the kernel-only boundary.

    Raises :class:`KernelIRError` on the first violation. Returns *module*
    unchanged on success so it can be used inline: ``m = validate_kernel(m)``.
    """
    if not isinstance(module, KernelModule):
        raise KernelIRError(f"expected KernelModule, got {type(module).__name__}")
    if not module.funcs:
        raise KernelIRError(f"kernel module {module.name!r} has no kernel functions")

    for func in module.funcs:
        if not isinstance(func, KernelFunc):
            raise KernelIRError(
                f"module {module.name!r}: {func!r} is not a KernelFunc"
            )
        seen: set[str] = set()
        for param in func.params:
            _validate_param(param, func_name=func.name)
            pname = getattr(param, "name", None)
            if pname in seen:
                raise KernelIRError(
                    f"kernel {func.name!r}: duplicate parameter name {pname!r}"
                )
            seen.add(pname)

        for local in func.locals:
            _validate_local(local, func_name=func.name)
            lname = local.name
            if lname in seen:
                raise KernelIRError(
                    f"kernel {func.name!r}: duplicate symbol name {lname!r}"
                )
            seen.add(lname)

        visible = set(seen)
        # One frame per open block: its kind ("if", "for" or "while"), the
        # names visible before it, whether an else was seen, and a for's
        # read-only loop variable.
        control_stack: list[tuple[str, set[str], bool, str | None]] = []
        indexed_ops = {
            "scalar_assign", "indexed_store", "if_begin", "else", "if_end",
            "for_begin", "for_end", "while_begin", "while_end", "break",
            "continue", "launch_guard", "fault_scope", "group_scope",
            "shared_array", "group_barrier", "shuffle_assign",
        }
        # A group kernel starts with group_scope, which names its u32 status
        # buffer, then declares its shared arrays. A barrier or shuffle runs
        # only where every thread of the group runs: at the top level or in
        # for loops marked uniform, which no break or continue leaves.
        group = bool(func.body) and getattr(func.body[0], "op", None) == "group_scope"
        uniform_loops: list[bool] = []
        shared_elements = 0
        closers = {"if_end": "if", "for_end": "for", "while_end": "while"}
        # launch_guard names the u32 thread count and comes first; fault_scope
        # names the u32 status buffer and comes right after it. Only after a
        # fault_scope may an operation raise.
        params_by_name = {
            getattr(param, "name", None): param for param in func.params
        }
        faults = False
        for position, op in enumerate(func.body):
            if not isinstance(op, KernelOp):
                raise KernelIRError(
                    f"kernel {func.name!r}: body element {op!r} is not a KernelOp"
                )
            if op.op not in _ACCEPTED_OPS:
                raise KernelIRError(
                    f"kernel {func.name!r}: op {op.op!r} is not an accepted tile "
                    f"primitive (accepted: {sorted(_ACCEPTED_OPS)})"
                )
            if op.op == "group_scope":
                param = params_by_name.get(op.args[0] if op.args else None)
                if position != 0 or not isinstance(param, BufferParam) or param.dtype != ScalarType.U32:
                    raise KernelIRError(
                        f"kernel {func.name!r}: group_scope must be op 0 and name "
                        "a u32 buffer parameter"
                    )
                faults = True
            if op.op in {"launch_guard", "fault_scope"} and group:
                raise KernelIRError(f"kernel {func.name!r}: a group kernel has no {op.op}")
            if op.op == "shared_array" and not (
                group and all(prior.op == "shared_array" for prior in func.body[1:position])
            ):
                raise KernelIRError(
                    f"kernel {func.name!r}: shared arrays are declared right after group_scope"
                )
            if op.op == "shared_array":
                shared_elements += op.attrs.get("size") if isinstance(op.attrs.get("size"), int) else 0
                if shared_elements > SHARED_ELEMENTS_LIMIT:
                    raise KernelIRError(
                        f"kernel {func.name!r}: the shared arrays hold more than "
                        f"{SHARED_ELEMENTS_LIMIT} elements"
                    )
            if op.op in {"group_barrier", "shuffle_assign"} and not (
                group and all(uniform_loops)
                and all(frame[0] == "for" for frame in control_stack)
            ):
                raise KernelIRError(
                    f"kernel {func.name!r}: {op.op} must run in every thread of a "
                    "group: at the top level or in uniform for loops only"
                )
            if op.op in {"break", "continue"}:
                # The innermost loop is the one left.
                loops = [frame for frame in control_stack if frame[0] in {"for", "while"}]
                if loops and loops[-1][0] == "for" and uniform_loops and uniform_loops[-1]:
                    raise KernelIRError(
                        f"kernel {func.name!r}: {op.op} leaves a uniform loop"
                    )
            if op.op == "for_begin" and op.attrs.get("uniform") is True and not (
                group and all(uniform_loops)
                and all(frame[0] == "for" for frame in control_stack)
            ):
                raise KernelIRError(
                    f"kernel {func.name!r}: a uniform loop must itself run in "
                    "every thread of a group"
                )
            if op.op in {"launch_guard", "fault_scope"}:
                expected_position = 0 if op.op == "launch_guard" else 1
                guarded = position == 1 and func.body[0].op == "launch_guard"
                if position != expected_position or (
                    op.op == "fault_scope" and not guarded
                ):
                    raise KernelIRError(
                        f"kernel {func.name!r}: {op.op} must be op "
                        f"{expected_position}, after launch_guard for fault_scope"
                    )
                param = params_by_name.get(op.args[0] if op.args else None)
                wanted = ScalarParam if op.op == "launch_guard" else BufferParam
                if not isinstance(param, wanted) or param.dtype != ScalarType.U32:
                    raise KernelIRError(
                        f"kernel {func.name!r}: {op.op} must name a u32 "
                        f"{'scalar' if wanted is ScalarParam else 'buffer'} parameter"
                    )
                faults = faults or op.op == "fault_scope"
            if op.op in indexed_ops:
                if op.op == "scalar_assign" and any(
                    frame[3] == op.attrs.get("target") for frame in control_stack
                ):
                    raise KernelIRError(
                        f"kernel {func.name!r}: assignment to loop variable "
                        f"{op.attrs.get('target')!r}"
                    )
                updated, action = _validate_indexed_op(
                    op, func_name=func.name, visible=visible, faults=faults
                )
                if action in {"if_begin", "for_begin", "while_begin"}:
                    kind = action[:-len("_begin")]
                    var = op.attrs.get("var") if kind == "for" else None
                    control_stack.append((kind, set(visible), False, var))
                    if kind == "for":
                        uniform_loops.append(op.attrs.get("uniform") is True)
                    visible = updated
                elif action == "else":
                    if (
                        not control_stack
                        or control_stack[-1][0] != "if"
                        or control_stack[-1][2]
                    ):
                        raise KernelIRError(
                            f"kernel {func.name!r}: else without unmatched if_begin"
                        )
                    kind, base, _, var = control_stack[-1]
                    control_stack[-1] = (kind, base, True, var)
                    visible = set(base)
                elif action in closers:
                    opener = closers[action]
                    if not control_stack or control_stack[-1][0] != opener:
                        raise KernelIRError(
                            f"kernel {func.name!r}: {action} without {opener}_begin"
                        )
                    kind, base, _, _ = control_stack.pop()
                    if kind == "for":
                        uniform_loops.pop()
                    visible = set(base)
                elif action in {"break", "continue"}:
                    if not any(frame[0] in {"for", "while"} for frame in control_stack):
                        raise KernelIRError(
                            f"kernel {func.name!r}: {action} outside a loop"
                        )
                else:
                    visible = updated
                continue
            # Op args must be plain string references to params/locals, never
            # live objects — an object here would be a device-IR escape.
            for arg in op.args:
                if not isinstance(arg, str):
                    raise KernelIRError(
                        f"kernel {func.name!r}: op {op.op!r} argument {arg!r} "
                        f"must be a name reference (str), not a live "
                        f"{type(arg).__name__} object"
                    )
                if arg and arg not in visible:
                    raise KernelIRError(
                        f"kernel {func.name!r}: op {op.op!r} references unknown "
                        f"symbol {arg!r}"
                    )
        if control_stack:
            raise KernelIRError(
                f"kernel {func.name!r}: unterminated {control_stack[-1][0]}_begin marker"
            )
        _check_bf16_buffers(func)
    return module


def dump_kernel(module: KernelModule) -> str:
    """Deterministic golden text dump of a kernel module.

    Stable, human-readable, and byte-round-trippable via ``parse_kernel_dict``.
    Used by the golden test.
    """
    import json

    validate_kernel(module)
    return json.dumps(module.to_dict(), indent=2, sort_keys=True)


__all__ = [
    "KernelIRError",
    "ScalarType",
    "MemoryScope",
    "Layout",
    "ScalarParam",
    "BufferParam",
    "LocalBuffer",
    "KernelOp",
    "KernelFunc",
    "KernelModule",
    "validate_kernel",
    "dump_kernel",
]
