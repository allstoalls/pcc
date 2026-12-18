from __future__ import annotations

"""Frontend extraction and host launch wiring for ``@gpu.kernel`` functions.

A kernel is lowered to validated Kernel IR and from there to Metal source.
The host side of the module loses the kernel definitions and gains generated
launchers that call the owned Metal device runtime; see ``gpu_host_launch``.
No Metal toolchain, metallib or Objective-C bridge is involved.
"""

import ast
import hashlib
import math
import struct
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Sequence

from pcc.kernel_ir.gpu_host_launch import (
    TENSOR_CALLS,
    GpuHostLaunchError,
    GpuKernelLaunch,
    GpuLaunchBinding,
    SharedHost,
    launcher_name,
    render_launch_prelude,
    render_module_launchers,
)
from pcc.kernel_ir.ir import (
    BufferParam,
    KernelFunc,
    KernelModule,
    KernelOp,
    ScalarParam,
    ScalarType,
    validate_kernel,
)
from pcc.kernel_ir.metal_finalize import (
    emit_metal_source,
    metal_device_entry_name,
    metal_kernel_bindings,
)


class GpuKernelError(ValueError):
    """Raised when a ``@gpu.kernel`` function uses unsupported syntax."""


@dataclass(frozen=True)
class GpuKernelArtifact:
    """One lowered kernel: its inspectable Metal source and launch record."""

    name: str
    metal_path: Path
    source_sha256: str
    launch: GpuKernelLaunch


_TYPE_MAP = {
    "ptr_f32": "ptr_f32",
    "ptr_i32": "ptr_i32",
    "ptr_u32": "ptr_u32",
    "ptr_bf16": "ptr_bf16",
    "i32": "i32",
    "u32": "u32",
    "f32": "f32",
    "bf16": "bf16",
}
# A buffer parameter holds elements of one type, as array.array('f'), ('i')
# and ('I') do. A bf16 buffer is read-only, and each element reads as the
# binary32 value whose high half it is.
_BUFFER_ANNOTATIONS = {
    "ptr_f32": ScalarType.F32,
    "ptr_i32": ScalarType.I32,
    "ptr_u32": ScalarType.U32,
    "ptr_bf16": ScalarType.BF16,
}
_SCALAR_ANNOTATIONS = {
    "i32": ScalarType.I32,
    "u32": ScalarType.U32,
    "f32": ScalarType.F32,
}

_LAUNCH_MARKER = "pcc_metal_device_launch_packet"
_DEMO_MARKER = "gpu.run_add_f32_demo()"

# Thread positions a kernel reads as gpu.<name>(), each a u32.
_POSITION_KINDS = frozenset({
    "thread_id_x", "thread_id_y", "thread_id_z",
    "local_id_x", "local_id_y", "local_id_z",
    "group_id_x", "group_id_y", "group_id_z",
    "lane_id",
})
# Positions every thread of a group has in common.
_UNIFORM_KINDS = frozenset({"group_id_x", "group_id_y", "group_id_z"})
_SHUFFLES = {"shuffle_xor": "xor", "shuffle_down": "down"}
# A kernel that calls any of these is a group kernel, launched with group=.
_GROUP_CALLS = (_POSITION_KINDS - {"thread_id_x"}) | {"shared", "barrier"} | set(_SHUFFLES)
# A group's shared arrays fit the threadgroup memory of every Apple GPU, less
# 16 bytes the group's fault key takes.
SHARED_BYTES_LIMIT = 32768 - 16


def host_source_launches_gpu(source: str) -> bool:
    """Whether prepared host source calls the device runtime and must link it."""
    return _LAUNCH_MARKER in source


def lower_function_to_launch(fn: ast.FunctionDef) -> GpuKernelLaunch:
    """Lower one kernel and describe how the host launches it."""
    kernel_ir, roles = _lower_kernel(fn)
    func = kernel_ir.funcs[0]
    bindings = tuple(
        GpuLaunchBinding(
            name=record["name"],
            kind=record["kind"],
            dtype=record["dtype"],
            index=record["index"],
            written=record["written"],
            role=roles.get(record["name"], "argument"),
        )
        for record in metal_kernel_bindings(kernel_ir, func.name)
    )
    return GpuKernelLaunch(
        name=fn.name,
        entry=metal_device_entry_name(func.name),
        source="// pcc route: Kernel IR -> TIRx -> Metal\n" + emit_metal_source(kernel_ir),
        bindings=bindings,
        threads=func.threads,
        group=bool(func.body) and func.body[0].op == "group_scope",
        simd=any(op.op == "shuffle_assign" for op in func.body),
    )


def plan_gpu_kernels_for_source(source: str, src_path: str) -> tuple[int, bool]:
    """The number of ``@gpu.kernel`` functions of a module, and whether its
    host code makes resident tensors or mappings."""
    module = ast.parse(source, filename=src_path)
    kernels = sum(
        1 for node in module.body
        if isinstance(node, ast.FunctionDef) and _is_gpu_kernel(node)
    )
    resident = any(
        isinstance(node, ast.Attribute)
        and isinstance(node.value, ast.Name) and node.value.id == "gpu"
        and node.attr in TENSOR_CALLS
        for node in ast.walk(module)
    )
    return kernels, resident


def prepare_gpu_kernels_for_source(
    source: str,
    src_path: str,
    *,
    backend: str,
    artifact_dir: str | Path,
    host: SharedHost | None = None,
) -> tuple[str, list[GpuKernelArtifact]]:
    """Lower every kernel and return the host source that launches them.

    Each kernel's Metal source is also written to ``artifact_dir`` for
    inspection; the program itself carries the source and needs no sidecar.
    With ``host``, the launchers import the program's GPU host module (see
    ``gpu_host_launch.SharedHost``) instead of carrying the helpers.
    """
    if backend != "metal":
        return source, []
    module = ast.parse(source, filename=src_path)
    kernels = [
        node for node in module.body
        if isinstance(node, ast.FunctionDef) and _is_gpu_kernel(node)
    ]
    if not kernels:
        return source, []

    for kernel in kernels:
        if _calls_math(kernel) and not _imports_math(module):
            # The kernel is Python: math.sqrt needs the module's import math.
            raise GpuKernelError(
                f"{kernel.name}: the kernel calls math functions but the module "
                "has no top-level 'import math'"
            )
    out_dir = Path(artifact_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    artifacts = []
    for kernel in kernels:
        launch = lower_function_to_launch(kernel)
        metal_path = out_dir / (kernel.name + ".metal")
        metal_path.write_text(launch.source, encoding="utf-8")
        artifacts.append(
            GpuKernelArtifact(
                name=kernel.name,
                metal_path=metal_path,
                source_sha256=hashlib.sha256(
                    launch.source.encode("utf-8")
                ).hexdigest(),
                launch=launch,
            )
        )
    host_source = strip_gpu_kernel_host_source(source, module)
    try:
        host_source = rewrite_gpu_host_launch_calls(
            host_source, [artifact.launch for artifact in artifacts], host,
        )
    except GpuHostLaunchError as exc:
        raise GpuKernelError(str(exc)) from exc
    return host_source, artifacts


def source_contains_gpu_kernel(source: str, src_path: str = "<string>") -> bool:
    module = ast.parse(source, filename=src_path)
    return any(
        isinstance(node, ast.FunctionDef) and _is_gpu_kernel(node)
        for node in module.body
    )


def kernel_uses_outside_their_modules(
    source: str,
    src_path: str,
    module_name: str,
    is_package: bool,
    kernels_by_module: dict[str, list[str]],
) -> list[str]:
    """The kernels of other modules that ``source`` names, as ``module.kernel``.

    A kernel is lowered inside the module that defines it and leaves no host
    function there, so no other module may name it. Names are followed
    through ``import``, ``import ... as`` and ``from ... import``, relative
    ones included. A star import from a module with kernels counts as
    ``module.*``. ``kernels_by_module`` maps each module that defines kernels
    to their names.
    """
    targets = [name for name in kernels_by_module if name != module_name]
    if not targets:
        return []
    tree = ast.parse(source, filename=src_path)
    if is_package:
        package = module_name
    else:
        package = module_name.rpartition(".")[0]
    aliases: dict[str, str] = {}
    named: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.asname:
                    aliases[alias.asname] = alias.name
                else:
                    head = alias.name.split(".")[0]
                    aliases[head] = head
        elif isinstance(node, ast.ImportFrom):
            base = _absolute_import_base(node, package)
            if base is None:
                continue
            for alias in node.names:
                if alias.name == "*":
                    named.append(base + ".*")
                    continue
                full = base + "." + alias.name
                aliases[alias.asname or alias.name] = full
                named.append(full)
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute):
            dotted = _dotted_name(node)
            if dotted is None:
                continue
            head, _, rest = dotted.partition(".")
            if head in aliases:
                named.append(aliases[head] + "." + rest)
    uses: list[str] = []
    for name in named:
        for target in targets:
            prefix = target + "."
            if name == target + ".*":
                hit = True
            elif name.startswith(prefix):
                hit = name[len(prefix):] in kernels_by_module[target]
            else:
                hit = False
            if hit and name not in uses:
                uses.append(name)
    return uses


def imports_pcc_gpu(source: str, src_path: str, module_name: str, is_package: bool) -> bool:
    """Whether ``source`` imports ``pcc.gpu`` anywhere, relative imports included."""
    tree = ast.parse(source, filename=src_path)
    if is_package:
        package = module_name
    else:
        package = module_name.rpartition(".")[0]
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name == "pcc.gpu" or alias.name.startswith("pcc.gpu."):
                    return True
        elif isinstance(node, ast.ImportFrom):
            base = _absolute_import_base(node, package)
            if base is None:
                continue
            if base == "pcc.gpu" or base.startswith("pcc.gpu."):
                return True
            if base == "pcc":
                for alias in node.names:
                    if alias.name == "gpu":
                        return True
    return False


def _absolute_import_base(node: ast.ImportFrom, package: str) -> str | None:
    """The absolute module a ``from ... import`` reads from, or None."""
    if node.level == 0:
        return node.module
    parts = package.split(".") if package else []
    if node.level - 1 > len(parts):
        return None
    if node.level > 1:
        parts = parts[: len(parts) - (node.level - 1)]
    if node.module:
        parts = parts + [node.module]
    if not parts:
        return None
    return ".".join(parts)


def _dotted_name(node: ast.AST) -> str | None:
    """``a.b.c`` for an attribute chain on a plain name, else None."""
    parts: list[str] = []
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    if not isinstance(node, ast.Name):
        return None
    parts.append(node.id)
    parts.reverse()
    return ".".join(parts)


def strip_gpu_kernel_host_source(source: str, module: ast.Module) -> str:
    """Remove kernel definitions and ``pcc.gpu`` imports from host source."""
    remove_ranges = []
    for node in module.body:
        if isinstance(node, ast.FunctionDef) and _is_gpu_kernel(node):
            start = min([node.lineno] + [d.lineno for d in node.decorator_list])
            remove_ranges.append((start, node.end_lineno or node.lineno))
        elif _is_gpu_import(node):
            remove_ranges.append((node.lineno, node.end_lineno or node.lineno))

    if not remove_ranges:
        return source

    remove = set()
    for start, end in remove_ranges:
        for line_no in range(start, end + 1):
            remove.add(line_no)
    kept = []
    for line_no, line in enumerate(source.splitlines(), 1):
        if line_no not in remove:
            kept.append(line)
    return "\n".join(kept) + "\n"


def _launch_call_edit(
    call: ast.Call,
    encoded: bytes,
    line_starts: list[int],
    kernels: dict[str, GpuKernelLaunch],
) -> tuple[int, int, bytes]:
    """The byte span ``gpu.launch(<kernel>,`` and the launcher call head for it."""
    if not call.args or not isinstance(call.args[0], ast.Name):
        raise GpuKernelError(
            "gpu.launch: the first argument must name a @gpu.kernel function "
            "defined in this module"
        )
    name = call.args[0].id
    kernel = kernels.get(name)
    if kernel is None:
        raise GpuKernelError(
            f"gpu.launch: {name!r} is not a @gpu.kernel function in this module"
        )
    if any(isinstance(arg, ast.Starred) for arg in call.args):
        raise GpuKernelError("gpu.launch: starred arguments are not supported")
    keywords = [keyword.arg for keyword in call.keywords]
    if kernel.group:
        if sorted(keywords, key=str) != ["count", "group"]:
            raise GpuKernelError(
                f"gpu.launch: kernel {name!r} runs in groups; pass the keywords "
                "count=... and group=..., the thread grid and the group's shape"
            )
    elif keywords != ["count"]:
        raise GpuKernelError(
            "gpu.launch: pass the number of threads as the only keyword, count=..."
            + (
                f"; kernel {name!r} reads no group position, so it takes no group=..."
                if "group" in keywords else ""
            )
        )
    supplied = len(call.args) - 1
    expected = sum(1 for binding in kernel.bindings if binding.role == "argument")
    if supplied != expected:
        raise GpuKernelError(
            f"gpu.launch: kernel {name!r} takes {expected} "
            f"arguments, {supplied} were given"
        )
    first = call.args[0]
    start = line_starts[call.func.lineno - 1] + call.func.col_offset
    end = line_starts[(first.end_lineno or first.lineno) - 1] + (
        first.end_col_offset or 0
    )
    while encoded[end:end + 1] in (b" ", b"\t", b"\r", b"\n"):
        end += 1
    if encoded[end:end + 1] != b",":
        raise GpuKernelError(
            "gpu.launch: write the kernel name directly followed by a comma"
        )
    end += 1
    # Keep the removed newlines so later host lines keep their numbers.
    newlines = b"\n" * encoded[start:end].count(b"\n")
    return start, end, launcher_name(name).encode("utf-8") + b"(" + newlines


def _host_name_edit(
    node: ast.Attribute, line_starts: list[int], replacement: str
) -> tuple[int, int, bytes]:
    """The byte span of ``gpu.<name>`` in host code and its replacement."""
    if node.end_lineno != node.lineno:
        raise GpuKernelError(f"gpu.{node.attr}: write it on one line")
    start = line_starts[node.lineno - 1] + node.col_offset
    end = line_starts[node.lineno - 1] + (node.end_col_offset or 0)
    return start, end, replacement.encode("utf-8")


def rewrite_gpu_host_launch_calls(
    source: str, kernels: Sequence[GpuKernelLaunch] = (), host: SharedHost | None = None,
) -> str:
    """Turn ``gpu.launch`` calls into generated launcher calls.

    Source that launches nothing and creates no tensor is returned unchanged.
    Otherwise the launch helper and one launcher per kernel are inserted
    after the module's docstring and ``from __future__`` imports, so the
    result is still a single module. ``gpu.tensor`` and ``gpu.zeros``
    become the resident runtime's helpers, which the prelude then includes,
    and ``gpu.f32``, ``gpu.i32``, ``gpu.u32`` and ``gpu.bf16`` in host code
    become their names.
    """
    uses_demo = _DEMO_MARKER in source
    tree = ast.parse(source)
    calls = [
        node for node in ast.walk(tree)
        if isinstance(node, ast.Call) and _is_gpu_attr(node.func, "launch")
    ]
    names = [
        node for node in ast.walk(tree)
        if isinstance(node, ast.Attribute)
        and isinstance(node.value, ast.Name) and node.value.id == "gpu"
        and (node.attr in TENSOR_CALLS or node.attr in ("f32", "i32", "u32", "bf16"))
    ]
    resident = any(node.attr in TENSOR_CALLS for node in names)
    if not calls and not uses_demo and not resident:
        return source
    if host is not None:
        # In a multi-module program the resident runtime is the program's,
        # in its host module.
        resident = host.resident
    by_name = {kernel.name: kernel for kernel in kernels}
    encoded = source.encode("utf-8")
    line_starts = [0]
    for index, byte in enumerate(encoded):
        if byte == 10:
            line_starts.append(index + 1)
    edits = [_launch_call_edit(call, encoded, line_starts, by_name) for call in calls]
    if resident:
        edits += [
            _host_name_edit(
                node, line_starts,
                TENSOR_CALLS[node.attr] if node.attr in TENSOR_CALLS else repr(node.attr),
            )
            for node in names
        ]
    edits.sort(reverse=True)
    for start, end, replacement in edits:
        encoded = encoded[:start] + replacement + encoded[end:]
    rewritten = encoded.decode("utf-8")
    if uses_demo:
        rewritten = rewritten.replace(_DEMO_MARKER, "_pcc_gpu_run_add_f32_demo()")
    if host is not None:
        prelude = render_module_launchers(kernels, host, rewritten, add_demo=uses_demo)
    else:
        prelude = render_launch_prelude(kernels, add_demo=uses_demo, resident=resident)
    return _after_module_header(tree, rewritten, prelude)


def _after_module_header(tree: ast.Module, source: str, prelude: str) -> str:
    """``source`` with ``prelude`` after its docstring and its
    ``from __future__`` imports.

    Those must come first: a later ``from __future__`` import is a
    SyntaxError, and a later docstring is not the module's ``__doc__``.
    ``tree`` is ``source`` parsed; the launch edits leave its header lines
    as they were.
    """
    end = 0
    for index, node in enumerate(tree.body):
        if (index == 0 and isinstance(node, ast.Expr)
                and isinstance(node.value, ast.Constant)
                and isinstance(node.value.value, str)):
            end = node.end_lineno or node.lineno
        elif isinstance(node, ast.ImportFrom) and node.module == "__future__":
            end = node.end_lineno or node.lineno
        else:
            break
    if end == 0:
        return prelude + source
    lines = source.splitlines(keepends=True)
    head = "".join(lines[:end])
    if not head.endswith("\n"):
        head = head + "\n"
    return head + prelude + "".join(lines[end:])


def lower_function_to_metal(fn: ast.FunctionDef) -> str:
    module = lower_function_to_kernel_ir(fn)
    return "// pcc route: Kernel IR -> TIRx -> Metal\n" + emit_metal_source(module)


def lower_function_to_kernel_ir(fn: ast.FunctionDef) -> KernelModule:
    """Import the finite ``@gpu.kernel`` scalar/indexed subset into Kernel IR.

    The common vector-add shape retains its compact primitive. Broader scalar
    assignment, indexed load/store, arithmetic, comparison, and nested if/else
    syntax is represented by validated structured Kernel IR ops. Unsupported
    syntax fails closed; there is no direct AST-to-Metal route.

    After the kernel's own parameters come the ones the launch supplies: the
    thread count, so exactly ``count`` threads run the body, and, when an
    operation can raise, the status word through which the first exception
    reaches the host.
    """
    return _lower_kernel(fn)[0]


def _lower_kernel(fn: ast.FunctionDef) -> tuple[KernelModule, dict[str, str]]:
    """The kernel and the launch role of each parameter the launch supplies."""
    if (
        fn.args.posonlyargs
        or fn.args.vararg is not None
        or fn.args.kwonlyargs
        or fn.args.kwarg is not None
        or fn.args.defaults
        or fn.args.kw_defaults
    ):
        raise GpuKernelError(
            f"{fn.name}: GPU kernels require plain positional parameters "
            "without defaults, *args, keyword-only args, or **kwargs"
        )

    params = []
    symbol_types: dict[str, ScalarType] = {}
    buffer_types: dict[str, ScalarType] = {}
    for arg in fn.args.args:
        kind = _gpu_annotation_name(arg.annotation)
        name = _sanitize_name(arg.arg)
        if kind in _BUFFER_ANNOTATIONS:
            params.append(BufferParam(name, _BUFFER_ANNOTATIONS[kind], rank=1))
            buffer_types[name] = _BUFFER_ANNOTATIONS[kind]
        elif kind in _SCALAR_ANNOTATIONS:
            params.append(ScalarParam(name, _SCALAR_ANNOTATIONS[kind]))
            symbol_types[name] = _SCALAR_ANNOTATIONS[kind]
        elif kind == "bf16":
            raise GpuKernelError(
                f"{fn.name}: parameter {name!r}: a bf16 value is only an element of "
                "a gpu.ptr_bf16 buffer"
            )
        else:
            raise GpuKernelError(f"{fn.name}: unsupported gpu annotation {kind!r}")

    group = _uses_group_features(fn)
    statements = list(fn.body)
    shared: dict[str, tuple[ScalarType, int]] = {}
    if group:
        statements = _shared_declarations(
            statements, shared, buffer_types,
            parameter_names=set(symbol_types) | set(buffer_types),
            function_name=fn.name,
        )
    body = tuple(
        _lower_structured_statements(
            statements,
            symbol_types=dict(symbol_types),
            buffer_types=buffer_types,
            parameter_names=set(symbol_types) | set(buffer_types),
            function_name=fn.name,
            uniform=frozenset(symbol_types) if group else None,
        )
    )

    body, sites = _number_fault_sites(body)
    taken = {param.name for param in params} | set(shared)
    for op in body:
        for key in ("target", "var"):
            if isinstance(op.attrs.get(key), str):
                taken.add(op.attrs[key])
    roles: dict[str, str] = {}
    # Each indexed buffer's element count, for Python's index meaning.
    lengths: dict[str, str] = {}
    if group:
        # A group kernel has no count: every thread of every group runs. It
        # always reports through its status buffer, one record per group.
        status_name = _fresh_name("pcc_status", taken)
        params.append(BufferParam(status_name, ScalarType.U32, rank=1))
        roles[status_name] = "status"
        prefix = [KernelOp("group_scope", (status_name,))]
        for name, (dtype, size) in shared.items():
            lengths[name] = _fresh_name(f"pcc_len_{name}", taken)
            prefix.append(KernelOp(
                "shared_array", (),
                {"name": name, "dtype": dtype.value, "size": size, "length": lengths[name]},
            ))
    else:
        count_name = _fresh_name("pcc_count", taken)
        params.append(ScalarParam(count_name, ScalarType.U32))
        roles[count_name] = "count"
        prefix = [KernelOp("launch_guard", (count_name,))]
        if sites:
            status_name = _fresh_name("pcc_status", taken)
            params.append(BufferParam(status_name, ScalarType.U32, rank=1))
            roles[status_name] = "status"
            prefix.append(KernelOp("fault_scope", (status_name,)))
    for op in body:
        for name in _EVALUATED_ATTRS.get(op.op, ()):
            for buffer in _indexed_buffers(op.attrs[name]):
                if buffer not in lengths:
                    lengths[buffer] = _fresh_name(f"pcc_len_{buffer}", taken)
                    params.append(ScalarParam(lengths[buffer], ScalarType.U32))
                    roles[lengths[buffer]] = "length:" + buffer
    body = tuple(_bind_lengths(op, lengths) for op in body)
    func = KernelFunc(
        name=_sanitize_name(fn.name),
        params=tuple(params),
        body=(*prefix, *body),
        grid=(1,),
        threads=256,
    )
    module = validate_kernel(
        KernelModule(_sanitize_name(fn.name) + "_gpu_kernel_ir", funcs=(func,))
    )
    return module, roles


def _gpu_call_name(call: ast.Call) -> str | None:
    """``name`` for a call of ``gpu.name``, else None."""
    func = call.func
    if isinstance(func, ast.Attribute) and isinstance(func.value, ast.Name) and func.value.id == "gpu":
        return func.attr
    return None


def _uses_group_features(fn: ast.FunctionDef) -> bool:
    """Whether the kernel calls a group feature, so it is launched with group=."""
    return any(
        isinstance(node, ast.Call) and _gpu_call_name(node) in _GROUP_CALLS
        for node in ast.walk(fn)
    )


def _shared_declarations(
    statements: list[ast.stmt],
    shared: dict[str, tuple[ScalarType, int]],
    buffer_types: dict[str, ScalarType],
    *,
    parameter_names: set[str],
    function_name: str,
) -> list[ast.stmt]:
    """Take the leading ``name = gpu.shared(gpu.<type>, size)`` statements.

    A shared array is one array of ``size`` zeros for each group, which every
    thread of the group indexes as it does a buffer. The arrays are declared
    first, so they exist before any thread runs.
    """
    taken_bytes = 0
    position = 0
    while position < len(statements):
        stmt = statements[position]
        if not (
            isinstance(stmt, ast.Assign)
            and isinstance(stmt.value, ast.Call)
            and _gpu_call_name(stmt.value) == "shared"
        ):
            break
        call = stmt.value
        if len(stmt.targets) != 1 or not isinstance(stmt.targets[0], ast.Name):
            raise GpuKernelError(f"{function_name}: gpu.shared() is assigned to one name")
        name = _sanitize_name(stmt.targets[0].id)
        if name in parameter_names or name in shared:
            raise GpuKernelError(f"{function_name}: shared array {name!r} must be a new name")
        kind = _gpu_annotation_name(call.args[0]) if len(call.args) == 2 else ""
        if (
            call.keywords
            or len(call.args) != 2
            or kind not in _SCALAR_ANNOTATIONS
            or not isinstance(call.args[1], ast.Constant)
            or isinstance(call.args[1].value, bool)
            or not isinstance(call.args[1].value, int)
        ):
            raise GpuKernelError(
                f"{function_name}: gpu.shared() takes gpu.f32, gpu.i32 or gpu.u32 "
                "and an integer literal size"
            )
        size = call.args[1].value
        if size < 1:
            raise GpuKernelError(f"{function_name}: shared array {name!r} needs at least one element")
        taken_bytes += 4 * size
        if taken_bytes > SHARED_BYTES_LIMIT:
            raise GpuKernelError(
                f"{function_name}: shared arrays take {taken_bytes} bytes; a group "
                f"has {SHARED_BYTES_LIMIT}"
            )
        dtype = _SCALAR_ANNOTATIONS[kind]
        shared[name] = (dtype, size)
        buffer_types[name] = dtype
        position += 1
    return statements[position:]


def _is_uniform(record: Any, uniform: frozenset[str]) -> bool:
    """Whether an expression has one value in every thread of a group: it
    reads only literals, the names in ``uniform`` and the group's position."""
    if not isinstance(record, dict):
        return True
    kind = record.get("kind")
    if kind in _POSITION_KINDS and kind not in _UNIFORM_KINDS:
        return False
    if kind == "load":
        return False
    if kind == "name" and record.get("name") not in uniform:
        return False
    return all(_is_uniform(value, uniform) for value in record.values())


def _require_uniform(uniform: frozenset[str] | None, what: str, function_name: str) -> None:
    if uniform is None:
        raise GpuKernelError(
            f"{function_name}: {what} runs in every thread of a group together: "
            "write it at the top level of the kernel or in a for loop over "
            "range() whose bounds are the same in every thread of the group, "
            "with no break or continue"
        )


def _exits_loop(statements: list[ast.stmt]) -> bool:
    """Whether a break or continue of these statements leaves their loop."""
    for stmt in statements:
        if isinstance(stmt, (ast.Break, ast.Continue)):
            return True
        if isinstance(stmt, ast.If) and (_exits_loop(stmt.body) or _exits_loop(stmt.orelse)):
            return True
    return False


def _lower_shuffle(
    stmt: ast.Assign,
    *,
    symbol_types: dict[str, ScalarType],
    buffer_types: dict[str, ScalarType],
    parameter_names: set[str],
    loop_names: frozenset[str],
    uniform: frozenset[str] | None,
    function_name: str,
) -> KernelOp:
    """``name = gpu.shuffle_xor(value, mask)`` or ``gpu.shuffle_down(value,
    delta)``: each thread evaluates ``value``, then takes the value of lane
    ``lane ^ mask``, or of ``lane + delta`` when that is below 32 and its own
    otherwise. The offset is the same in every thread and in range(32)."""
    call = stmt.value
    assert isinstance(call, ast.Call)
    word = f"gpu.{_gpu_call_name(call)}()"
    if len(stmt.targets) != 1 or not isinstance(stmt.targets[0], ast.Name):
        raise GpuKernelError(f"{function_name}: {word} is assigned to one name")
    if call.keywords or len(call.args) != 2:
        raise GpuKernelError(f"{function_name}: {word} takes a value and a lane offset")
    _require_uniform(uniform, word, function_name)
    assert uniform is not None
    value, value_type, value_refs = _expr_record(
        call.args[0], symbol_types=symbol_types, buffer_types=buffer_types,
        function_name=function_name,
    )
    if value_type not in _NUMERIC_TYPES:
        raise GpuKernelError(f"{function_name}: {word} takes an f32, i32 or u32 value")
    offset, offset_type, offset_refs = _expr_record(
        call.args[1], symbol_types=symbol_types, buffer_types=buffer_types,
        function_name=function_name,
    )
    if offset_type not in _INT_TYPES:
        raise GpuKernelError(f"{function_name}: {word}'s lane offset must be i32/u32")
    if not _is_uniform(offset, uniform):
        raise GpuKernelError(
            f"{function_name}: {word}'s lane offset must be the same in every "
            "thread of the group"
        )
    name = _sanitize_name(stmt.targets[0].id)
    if name in parameter_names or name in buffer_types:
        raise GpuKernelError(f"{function_name}: assignment to GPU parameter {name!r} is not supported")
    if name in loop_names:
        raise GpuKernelError(
            f"{function_name}: assignment to loop variable {name!r} is not supported; "
            "it would not change the iteration"
        )
    declare = name not in symbol_types
    if declare:
        symbol_types[name] = value_type
    else:
        value = _assigned_value(
            value, value_type, symbol_types[name],
            what=f"scalar {name!r}", function_name=function_name,
        )
    return KernelOp(
        "shuffle_assign",
        tuple(sorted(value_refs | offset_refs)),
        {
            "target": name,
            "dtype": symbol_types[name].value,
            "declare": declare,
            "mode": _SHUFFLES[_gpu_call_name(call)],
            "value": value,
            "lane": {
                "kind": "checked_lane", "dtype": offset_type.value,
                "value": offset, "site": 0,
            },
        },
    )


def _fresh_name(base: str, taken: set[str]) -> str:
    name = base
    while name in taken:
        name = "_" + name
    taken.add(name)
    return name


def _indexed_buffers(expr: Any) -> list[str]:
    """The buffers ``expr`` indexes, in a fixed order."""
    if not isinstance(expr, dict):
        return []
    found = [expr["buffer"]] if expr.get("kind") == "checked_index" else []
    for value in expr.values():
        found += _indexed_buffers(value)
    return found


def _bind_lengths(op: KernelOp, lengths: dict[str, str]) -> KernelOp:
    """``op`` with each checked index naming its buffer's length parameter,
    and the length parameters among the op's references."""
    names = _EVALUATED_ATTRS.get(op.op)
    if names is None:
        return op

    def bind(expr: Any) -> Any:
        if not isinstance(expr, dict):
            return expr
        record = {key: bind(value) for key, value in expr.items()}
        if record.get("kind") == "checked_index":
            record["length"] = lengths[record["buffer"]]
        return record

    attrs = dict(op.attrs)
    used: set[str] = set()
    for name in names:
        attrs[name] = bind(attrs[name])
        used.update(lengths[buffer] for buffer in _indexed_buffers(attrs[name]))
    extra = tuple(sorted(used - set(op.args)))
    return KernelOp(op.op, (*op.args, *extra), attrs)


# Expression attributes of each structured op, in the order Python evaluates
# them: an assignment's value before its target's index.
_EVALUATED_ATTRS = {
    "scalar_assign": ("expr",),
    "shuffle_assign": ("value", "lane"),
    "indexed_store": ("value", "index"),
    "if_begin": ("condition",),
    "while_begin": ("condition",),
    "for_begin": ("start", "stop"),
}
_EVALUATED_FIELDS = {
    "binary": ("left", "right"),
    "compare": ("left", "right"),
    "compare_exact": ("left", "right"),
    "checked_binary": ("left", "right"),
    "convert": ("value",),
    "checked_convert": ("value",),
    "load": ("index",),
    "unary": ("value",),
    "checked_unary": ("value",),
    "not": ("value",),
    "logical": ("left", "right"),
    "minmax": ("left", "right"),
    "checked_index": ("index",),
    "checked_narrow": ("value",),
    "checked_lane": ("value",),
}


def _number_fault_sites(body: Sequence[KernelOp]) -> tuple[tuple[KernelOp, ...], int]:
    """Number every operation that can raise in Python's evaluation order.

    An operation raises after its operands are evaluated, so the order is a
    post-order walk. When several operations of one statement fail on the
    device, the lowest number is the one Python would have raised.
    """
    counter = [0]

    def walk(expr: dict) -> dict:
        fields = _EVALUATED_FIELDS.get(expr.get("kind"), ())
        record = dict(expr)
        for field in fields:
            record[field] = walk(expr[field])
        if "site" in record:
            counter[0] += 1
            record["site"] = counter[0]
        return record

    numbered = []
    for op in body:
        names = _EVALUATED_ATTRS.get(op.op)
        if names is None:
            numbered.append(op)
            continue
        attrs = dict(op.attrs)
        value = attrs.get("value")
        if op.op == "indexed_store" and value.get("kind") == "checked_narrow":
            # array.__setitem__ checks the index before it converts the
            # value, so the narrowing is numbered after the index.
            narrowed = dict(value, value=walk(value["value"]))
            attrs["index"] = walk(attrs["index"])
            counter[0] += 1
            attrs["value"] = dict(narrowed, site=counter[0])
        else:
            for name in names:
                attrs[name] = walk(attrs[name])
        numbered.append(KernelOp(op.op, op.args, attrs))
    return tuple(numbered), counter[0]


_NUMERIC_TYPES = frozenset({ScalarType.I32, ScalarType.U32, ScalarType.F32})


_INT_TYPES = frozenset({ScalarType.I32, ScalarType.U32})
_INT_RANGES = {
    ScalarType.I32: (-(1 << 31), (1 << 31) - 1),
    ScalarType.U32: (0, (1 << 32) - 1),
}


def _literal_int(record: dict) -> int | None:
    """The value of an integer literal record, else None."""
    if record.get("kind") != "literal":
        return None
    value = record.get("value")
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    return value


def _fits(value: int, dtype: ScalarType) -> bool:
    low, high = _INT_RANGES[dtype]
    return low <= value <= high


def _f32_exact(value: int) -> bool:
    """Whether the integer is a binary32 value, so converting it is exact."""
    return struct.unpack("<f", struct.pack("<f", float(value)))[0] == value


def _convert(record: dict, source: ScalarType, target: ScalarType) -> dict:
    """``record`` converted from ``source`` to ``target`` without a check."""
    if source == target:
        return record
    literal = _literal_int(record)
    if literal is not None and target == ScalarType.F32 and _f32_exact(literal):
        return {"kind": "literal", "value": float(literal)}
    return {"kind": "convert", "to": target.value, "from": source.value, "value": record}


def _common_int_type(
    left: dict,
    left_type: ScalarType,
    right: dict,
    right_type: ScalarType,
    *,
    what: str,
    function_name: str,
) -> ScalarType:
    """The one integer type of two operands; a literal takes the other's type.

    i32 and u32 values do not mix: Python's integers have no width, and the
    operation would need one of the two types to hold the other's values.
    """
    if left_type == right_type:
        return left_type
    left_value = _literal_int(left)
    if left_value is not None and _fits(left_value, right_type):
        return right_type
    right_value = _literal_int(right)
    if right_value is not None and _fits(right_value, left_type):
        return left_type
    raise GpuKernelError(
        f"{function_name}: {what} mixes i32 and u32 values; "
        "convert the u32 value with int()"
    )


def _assigned_value(
    value: dict,
    value_type: ScalarType,
    target_type: ScalarType,
    *,
    what: str,
    function_name: str,
) -> dict:
    """``value`` for a name or element of ``target_type``.

    A name keeps the type of its first value: assigning another type would
    change the name's type in Python but not in a fixed-width kernel, so it is
    refused unless an integer literal has the same value in the target type.
    """
    if value_type == target_type:
        return value
    literal = _literal_int(value)
    if literal is not None:
        if target_type == ScalarType.F32 and _f32_exact(literal):
            return {"kind": "literal", "value": float(literal)}
        if target_type in _INT_TYPES and _fits(literal, target_type):
            return value
    advice = "float()" if target_type == ScalarType.F32 else "int()"
    raise GpuKernelError(
        f"{function_name}: {what} would change from {target_type.value} to "
        f"{value_type.value}; convert the value with {advice}"
    )


def _binary_result_type(left: ScalarType, right: ScalarType) -> ScalarType:
    if left not in _NUMERIC_TYPES or right not in _NUMERIC_TYPES:
        raise GpuKernelError("GPU arithmetic accepts only i32/u32/f32 values")
    if ScalarType.F32 in {left, right}:
        return ScalarType.F32
    if ScalarType.U32 in {left, right}:
        return ScalarType.U32
    return ScalarType.I32


def _expr_record(
    expr: ast.AST,
    *,
    symbol_types: dict[str, ScalarType],
    buffer_types: dict[str, ScalarType],
    function_name: str,
) -> tuple[dict, ScalarType, set[str]]:
    if isinstance(expr, ast.Name):
        name = _sanitize_name(expr.id)
        if name in buffer_types:
            raise GpuKernelError(
                f"{function_name}: buffer {name!r} requires an index"
            )
        dtype = symbol_types.get(name)
        if dtype is None:
            raise GpuKernelError(
                f"{function_name}: unknown GPU scalar name {name!r}"
            )
        return {"kind": "name", "name": name}, dtype, {name}
    if isinstance(expr, ast.Constant):
        value = expr.value
        if isinstance(value, bool):
            return {"kind": "literal", "value": value}, ScalarType.BOOL, set()
        if isinstance(value, int):
            if not (-(1 << 31) <= value < (1 << 32)):
                raise GpuKernelError(
                    f"{function_name}: integer literal {value} does not fit i32/u32"
                )
            dtype = ScalarType.I32 if value < (1 << 31) else ScalarType.U32
            return {"kind": "literal", "value": value}, dtype, set()
        if isinstance(value, float) and math.isfinite(value):
            try:
                # Packing raises exactly when rounding to binary32 overflows.
                struct.pack("<f", value)
            except OverflowError:
                raise GpuKernelError(
                    f"{function_name}: float literal {value!r} does not fit binary32"
                ) from None
            return {"kind": "literal", "value": value}, ScalarType.F32, set()
        raise GpuKernelError(
            f"{function_name}: GPU literal must be bool/int/finite float"
        )
    if (
        isinstance(expr, ast.UnaryOp)
        and isinstance(expr.op, ast.USub)
        and isinstance(expr.operand, ast.Constant)
        and not isinstance(expr.operand.value, bool)
        and isinstance(expr.operand.value, (int, float))
    ):
        # A negative literal is a literal, as the parser's constant folding
        # would make it.
        return _expr_record(
            ast.Constant(-expr.operand.value),
            symbol_types=symbol_types,
            buffer_types=buffer_types,
            function_name=function_name,
        )
    if isinstance(expr, ast.UnaryOp):
        value, value_type, refs = _expr_record(
            expr.operand,
            symbol_types=symbol_types,
            buffer_types=buffer_types,
            function_name=function_name,
        )
        record, result_type = _unary_record(
            expr.op, value, value_type, function_name=function_name
        )
        return record, result_type, refs
    if isinstance(expr, ast.BoolOp):
        # and/or of bool values, evaluated left to right and short-circuited.
        op_name = "and" if isinstance(expr.op, ast.And) else "or"
        record: dict | None = None
        refs: set[str] = set()
        for operand in expr.values:
            value, value_type, value_refs = _expr_record(
                operand,
                symbol_types=symbol_types,
                buffer_types=buffer_types,
                function_name=function_name,
            )
            if value_type != ScalarType.BOOL:
                raise GpuKernelError(
                    f"{function_name}: GPU {op_name} takes bool values, got "
                    f"{value_type.value}; compare the value explicitly"
                )
            refs |= value_refs
            record = value if record is None else {
                "kind": "logical", "op": op_name, "left": record, "right": value,
            }
        assert record is not None
        return record, ScalarType.BOOL, refs
    if isinstance(expr, ast.Call) and _gpu_call_name(expr) in _POSITION_KINDS:
        kind = _gpu_call_name(expr)
        if expr.args or expr.keywords:
            raise GpuKernelError(f"gpu.{kind}() takes no arguments")
        return {"kind": kind}, ScalarType.U32, set()
    if isinstance(expr, ast.Call) and _gpu_call_name(expr) in _SHUFFLES:
        raise GpuKernelError(
            f"{function_name}: gpu.{_gpu_call_name(expr)}() must be the whole "
            "value of an assignment to a name"
        )
    if isinstance(expr, ast.Call) and _gpu_call_name(expr) in {"shared", "barrier"}:
        raise GpuKernelError(
            f"{function_name}: gpu.{_gpu_call_name(expr)}() is not a value"
        )
    if isinstance(expr, ast.BinOp):
        left, left_type, left_refs = _expr_record(
            expr.left,
            symbol_types=symbol_types,
            buffer_types=buffer_types,
            function_name=function_name,
        )
        right, right_type, right_refs = _expr_record(
            expr.right,
            symbol_types=symbol_types,
            buffer_types=buffer_types,
            function_name=function_name,
        )
        refs = left_refs | right_refs
        if isinstance(expr.op, ast.Div):
            # True division: the operands as binary32 values, their quotient
            # rounded once; a zero divisor raises ZeroDivisionError.
            _binary_result_type(left_type, right_type)
            return (
                {
                    "kind": "checked_binary",
                    "op": "truediv",
                    "dtype": ScalarType.F32.value,
                    "left": _convert(left, left_type, ScalarType.F32),
                    "right": _convert(right, right_type, ScalarType.F32),
                    "site": 0,
                },
                ScalarType.F32,
                refs,
            )
        if isinstance(expr.op, (ast.FloorDiv, ast.Mod)):
            _binary_result_type(left_type, right_type)
            symbol = "//" if isinstance(expr.op, ast.FloorDiv) else "%"
            if ScalarType.F32 in {left_type, right_type}:
                raise GpuKernelError(
                    f"{function_name}: GPU {symbol} on f32 values is not "
                    "supported; it is defined for i32 and u32 values"
                )
            dtype = _common_int_type(
                left, left_type, right, right_type,
                what=f"GPU {symbol}", function_name=function_name,
            )
            return (
                {
                    "kind": "checked_binary",
                    "op": "floordiv" if symbol == "//" else "mod",
                    "dtype": dtype.value,
                    "left": left,
                    "right": right,
                    "site": 0,
                },
                dtype,
                refs,
            )
        op_name = _binary_op_name(expr.op)
        if _binary_result_type(left_type, right_type) == ScalarType.F32:
            # An integer operand is converted to binary32 first; the result is
            # rounded once, subnormals included.
            return (
                {
                    "kind": "binary",
                    "op": op_name,
                    "dtype": ScalarType.F32.value,
                    "left": _convert(left, left_type, ScalarType.F32),
                    "right": _convert(right, right_type, ScalarType.F32),
                },
                ScalarType.F32,
                refs,
            )
        # Integer +, - and * are exact; a result outside the operands' type
        # raises OverflowError.
        dtype = _common_int_type(
            left, left_type, right, right_type,
            what=f"GPU {_BINARY_SYMBOLS[op_name]}", function_name=function_name,
        )
        return (
            {
                "kind": "checked_binary",
                "op": op_name,
                "dtype": dtype.value,
                "left": left,
                "right": right,
                "site": 0,
            },
            dtype,
            refs,
        )
    if (
        isinstance(expr, ast.Compare)
        and len(expr.ops) == 1
        and len(expr.comparators) == 1
    ):
        left, left_type, left_refs = _expr_record(
            expr.left,
            symbol_types=symbol_types,
            buffer_types=buffer_types,
            function_name=function_name,
        )
        right, right_type, right_refs = _expr_record(
            expr.comparators[0],
            symbol_types=symbol_types,
            buffer_types=buffer_types,
            function_name=function_name,
        )
        op_name = _compare_op_name(expr.ops[0])
        return (
            _compare_record(
                op_name, left, left_type, right, right_type,
                function_name=function_name,
            ),
            ScalarType.BOOL,
            left_refs | right_refs,
        )
    if (
        isinstance(expr, ast.Call)
        and isinstance(expr.func, ast.Name)
        and expr.func.id in {"float", "int"}
        and expr.func.id not in symbol_types
    ):
        builtin = expr.func.id
        if (
            len(expr.args) != 1
            or expr.keywords
            or isinstance(expr.args[0], ast.Starred)
        ):
            raise GpuKernelError(
                f"{function_name}: GPU {builtin}() takes one positional argument"
            )
        value, value_type, refs = _expr_record(
            expr.args[0],
            symbol_types=symbol_types,
            buffer_types=buffer_types,
            function_name=function_name,
        )
        if builtin == "float":
            return _convert(value, value_type, ScalarType.F32), ScalarType.F32, refs
        if value_type in {ScalarType.I32, ScalarType.BOOL}:
            return _convert(value, value_type, ScalarType.I32), ScalarType.I32, refs
        # int() of a binary32 value truncates toward zero and raises for NaN
        # and infinity; it and int() of a u32 value raise OverflowError when
        # the result does not fit i32.
        return (
            {
                "kind": "checked_convert",
                "to": ScalarType.I32.value,
                "from": value_type.value,
                "value": value,
                "site": 0,
            },
            ScalarType.I32,
            refs,
        )
    if (
        isinstance(expr, ast.Call)
        and isinstance(expr.func, ast.Name)
        and expr.func.id in {"abs", "min", "max"}
        and expr.func.id not in symbol_types
        and expr.func.id not in buffer_types
    ):
        builtin = expr.func.id
        if expr.keywords or any(isinstance(arg, ast.Starred) for arg in expr.args):
            raise GpuKernelError(
                f"{function_name}: GPU {builtin}() takes positional arguments only"
            )
        operands = [
            _expr_record(
                arg,
                symbol_types=symbol_types,
                buffer_types=buffer_types,
                function_name=function_name,
            )
            for arg in expr.args
        ]
        refs = set().union(*(item[2] for item in operands))
        if builtin == "abs":
            if len(operands) != 1:
                raise GpuKernelError(
                    f"{function_name}: GPU abs() takes one positional argument"
                )
            value, value_type, _ = operands[0]
            if value_type not in _NUMERIC_TYPES:
                raise GpuKernelError(
                    f"{function_name}: GPU abs() takes an i32/u32/f32 value, "
                    f"got {value_type.value}"
                )
            if value_type == ScalarType.U32:
                return value, value_type, refs
            record, result_type = _unary_record(
                ast.USub(), value, value_type, function_name=function_name, op_name="abs"
            )
            return record, result_type, refs
        if len(operands) < 2:
            raise GpuKernelError(
                f"{function_name}: GPU {builtin}() takes two or more positional "
                "arguments"
            )
        dtype, values = _minmax_operands(builtin, operands, function_name=function_name)
        # min keeps the first of equal or unordered values, as Python's does:
        # each later value replaces the current one only if it compares less
        # (max: greater), so a NaN is kept only when it comes first.
        record = values[0]
        for value in values[1:]:
            record = {
                "kind": "minmax", "op": builtin, "dtype": dtype.value,
                "left": record, "right": value,
            }
        return record, dtype, refs
    if (
        isinstance(expr, ast.Call)
        and _is_math_call(expr)
        and "math" not in symbol_types
        and "math" not in buffer_types
    ):
        assert isinstance(expr.func, ast.Attribute)
        function = expr.func.attr
        if function not in _MATH_FUNCTIONS:
            raise GpuKernelError(
                f"{function_name}: GPU math.{function}() is not supported; "
                "math.sqrt() and math.exp() are"
            )
        if (
            len(expr.args) != 1
            or expr.keywords
            or isinstance(expr.args[0], ast.Starred)
        ):
            raise GpuKernelError(
                f"{function_name}: GPU math.{function}() takes one positional argument"
            )
        value, value_type, refs = _expr_record(
            expr.args[0],
            symbol_types=symbol_types,
            buffer_types=buffer_types,
            function_name=function_name,
        )
        # The operand is converted to binary32, as for /, and the result is
        # rounded once (binary32.py defines math.exp's sequence). math.sqrt
        # raises ValueError for a negative operand; math.exp raises
        # OverflowError when a finite operand's result overflows binary32.
        return (
            {
                "kind": "checked_unary",
                "op": function,
                "dtype": ScalarType.F32.value,
                "value": _convert(value, value_type, ScalarType.F32),
                "site": 0,
            },
            ScalarType.F32,
            refs,
        )
    if isinstance(expr, ast.Subscript):
        if not isinstance(expr.value, ast.Name):
            raise GpuKernelError(
                f"{function_name}: GPU buffer load requires a named buffer"
            )
        buffer = _sanitize_name(expr.value.id)
        dtype = buffer_types.get(buffer)
        if dtype is None:
            raise GpuKernelError(
                f"{function_name}: indexed value {buffer!r} is not a buffer param"
            )
        index, index_type, index_refs = _expr_record(
            expr.slice,
            symbol_types=symbol_types,
            buffer_types=buffer_types,
            function_name=function_name,
        )
        if index_type not in {ScalarType.I32, ScalarType.U32}:
            raise GpuKernelError(
                f"{function_name}: GPU buffer index must be i32/u32"
            )
        load = {
            "kind": "load",
            "buffer": buffer,
            "index": _checked_index(buffer, index, store=False),
        }
        if dtype is ScalarType.BF16:
            # The element is the high half of a binary32 value: exact.
            return (
                {"kind": "convert", "from": "bf16", "to": "f32", "value": load},
                ScalarType.F32,
                {buffer} | index_refs,
            )
        return (load, dtype, {buffer} | index_refs)
    raise GpuKernelError(
        f"{function_name}: unsupported GPU expression {expr.__class__.__name__}; "
        "no direct Metal fallback exists"
    )


def _unary_record(
    op: ast.unaryop,
    value: dict,
    value_type: ScalarType,
    *,
    function_name: str,
    op_name: str | None = None,
) -> tuple[dict, ScalarType]:
    """``not``, unary ``+`` and ``-``, or (with ``op_name="abs"``) abs()."""
    if isinstance(op, ast.Not):
        if value_type != ScalarType.BOOL:
            raise GpuKernelError(
                f"{function_name}: GPU not takes a bool value, got "
                f"{value_type.value}; compare the value explicitly"
            )
        return {"kind": "not", "value": value}, ScalarType.BOOL
    if not isinstance(op, (ast.USub, ast.UAdd)):
        raise GpuKernelError(
            f"{function_name}: GPU unary operator {op.__class__.__name__} is not "
            "supported"
        )
    if value_type not in _NUMERIC_TYPES:
        raise GpuKernelError(
            f"{function_name}: GPU unary {'+' if isinstance(op, ast.UAdd) else '-'} "
            f"takes an i32/u32/f32 value, got {value_type.value}"
        )
    if isinstance(op, ast.UAdd):
        return value, value_type
    name = op_name or "neg"
    if value_type == ScalarType.F32:
        # Negation and abs() of a binary32 value are exact, NaN and -0.0
        # included.
        return {"kind": "unary", "op": name, "dtype": "f32", "value": value}, value_type
    if value_type == ScalarType.U32:
        raise GpuKernelError(
            f"{function_name}: GPU negation of a u32 value is not supported; "
            "convert it with int() first"
        )
    # -(-2**31) and abs(-2**31) do not fit i32 and raise OverflowError.
    return (
        {"kind": "checked_unary", "op": name, "dtype": "i32", "value": value, "site": 0},
        value_type,
    )


def _minmax_operands(
    builtin: str,
    operands: list[tuple[dict, ScalarType, set[str]]],
    *,
    function_name: str,
) -> tuple[ScalarType, list[dict]]:
    """The one type of min()/max() operands and the operands in that type.

    Python's result is one of the arguments, so its type would depend on the
    values; a fixed-width kernel needs one type. An integer literal takes the
    type of the other arguments when it holds the same value in it.
    """
    types = {value_type for _, value_type, _ in operands}
    if not types <= _NUMERIC_TYPES:
        raise GpuKernelError(
            f"{function_name}: GPU {builtin}() takes i32/u32/f32 values"
        )
    typed = {
        value_type for value, value_type, _ in operands if _literal_int(value) is None
    }
    if len(typed) > 1:
        raise GpuKernelError(
            f"{function_name}: GPU {builtin}() mixes "
            f"{' and '.join(sorted(item.value for item in typed))} values; convert "
            "them to one type"
        )
    if typed:
        dtype = typed.pop()
    else:
        literals = [_literal_int(value) for value, _, _ in operands]
        dtype = (
            ScalarType.I32
            if all(_fits(item, ScalarType.I32) for item in literals)
            else ScalarType.U32
        )
    values = []
    for value, value_type, _ in operands:
        if value_type == dtype:
            values.append(value)
            continue
        literal = _literal_int(value)
        if dtype == ScalarType.F32 and literal is not None and _f32_exact(literal):
            values.append({"kind": "literal", "value": float(literal)})
        elif dtype in _INT_TYPES and literal is not None and _fits(literal, dtype):
            values.append(value)
        else:
            raise GpuKernelError(
                f"{function_name}: GPU {builtin}() argument {literal} does not fit "
                f"{dtype.value}"
            )
    return dtype, values


def _compare_record(
    op_name: str,
    left: dict,
    left_type: ScalarType,
    right: dict,
    right_type: ScalarType,
    *,
    function_name: str,
) -> dict:
    """A comparison of the two values themselves, as Python compares them."""
    plain = {"kind": "compare", "op": op_name, "left": left, "right": right}
    if left_type == right_type:
        if left_type == ScalarType.F32:
            # Binary32 values compare exactly, a subnormal as itself.
            return {**plain, "dtype": ScalarType.F32.value}
        return plain
    if ScalarType.BOOL in {left_type, right_type}:
        raise GpuKernelError(
            f"{function_name}: incompatible GPU comparison types "
            f"{left_type.value}/{right_type.value}"
        )
    if left_type in _INT_TYPES and right_type in _INT_TYPES:
        left_value, right_value = _literal_int(left), _literal_int(right)
        if (left_value is not None and _fits(left_value, right_type)) or (
            right_value is not None and _fits(right_value, left_type)
        ):
            return plain
        # i32 against u32: both are exact as 64-bit integers.
        return {
            "kind": "compare",
            "op": op_name,
            "left": _convert(left, left_type, ScalarType.I64),
            "right": _convert(right, right_type, ScalarType.I64),
        }
    # A binary32 value against an integer. A literal that is a binary32 value
    # compares exactly as one; any other integer is compared exactly even
    # where converting it to binary32 would round.
    if left_type == ScalarType.F32:
        float_side, int_side, int_type = left, right, right_type
    else:
        float_side, int_side, int_type = right, left, left_type
    literal = _literal_int(int_side)
    if literal is not None and _f32_exact(literal):
        converted = {"kind": "literal", "value": float(literal)}
        if left_type == ScalarType.F32:
            return {
                "kind": "compare", "op": op_name, "dtype": ScalarType.F32.value,
                "left": left, "right": converted,
            }
        return {
            "kind": "compare", "op": op_name, "dtype": ScalarType.F32.value,
            "left": converted, "right": right,
        }
    wide = _convert(int_side, int_type, ScalarType.I64)
    if left_type == ScalarType.F32:
        return {"kind": "compare_exact", "op": op_name, "left": float_side, "right": wide}
    return {"kind": "compare_exact", "op": op_name, "left": wide, "right": float_side}


def _stored_value(
    value: dict,
    value_type: ScalarType,
    element_type: ScalarType,
    *,
    buffer: str,
    function_name: str,
) -> dict:
    """``value`` as array.array's item assignment stores it.

    A binary32 element converts an integer or bool. An integer element takes
    a bool or an integer of either type; a value outside the element type
    raises OverflowError when it is stored, as array.array does. A float is
    not an integer element (array.array raises TypeError).
    """
    if value_type == element_type:
        return value
    if element_type == ScalarType.F32 and value_type in _INT_TYPES | {ScalarType.BOOL}:
        return _convert(value, value_type, ScalarType.F32)
    if element_type in _INT_TYPES and value_type == ScalarType.BOOL:
        return _convert(value, value_type, element_type)
    if element_type in _INT_TYPES and value_type in _INT_TYPES:
        literal = _literal_int(value)
        if literal is not None:
            if _fits(literal, element_type):
                return value
            raise GpuKernelError(
                f"{function_name}: {literal} does not fit the {element_type.value} "
                f"elements of buffer {buffer!r}"
            )
        return {
            "kind": "checked_narrow", "to": element_type.value,
            "from": value_type.value, "value": value, "site": 0,
        }
    raise GpuKernelError(
        f"{function_name}: cannot store {value_type.value} into "
        f"{element_type.value} buffer {buffer!r}"
    )


def _store_target_record(
    target: ast.Subscript,
    *,
    symbol_types: dict[str, ScalarType],
    buffer_types: dict[str, ScalarType],
    function_name: str,
) -> tuple[str, dict, set[str]]:
    if not isinstance(target.value, ast.Name):
        raise GpuKernelError(
            f"{function_name}: GPU store requires a named buffer target"
        )
    buffer = _sanitize_name(target.value.id)
    if buffer not in buffer_types:
        raise GpuKernelError(
            f"{function_name}: GPU store target {buffer!r} is not a buffer param"
        )
    if buffer_types[buffer] is ScalarType.BF16:
        raise GpuKernelError(
            f"{function_name}: gpu.ptr_bf16 buffer {buffer!r} is read-only"
        )
    index, index_type, refs = _expr_record(
        target.slice,
        symbol_types=symbol_types,
        buffer_types=buffer_types,
        function_name=function_name,
    )
    if index_type not in {ScalarType.I32, ScalarType.U32}:
        raise GpuKernelError(f"{function_name}: GPU buffer index must be i32/u32")
    return buffer, _checked_index(buffer, index, store=True), refs


def _checked_index(buffer: str, index: dict, *, store: bool) -> dict:
    """An index with Python's meaning: a negative index counts from the end,
    and one outside the buffer raises IndexError. The length parameter is
    bound once the kernel's parameters are known."""
    return {
        "kind": "checked_index", "buffer": buffer, "length": "", "store": store,
        "index": index, "site": 0,
    }


def _range_step(node: ast.AST, function_name: str) -> int:
    """The literal step of ``range(start, stop, step)``."""
    value: object = None
    if isinstance(node, ast.Constant):
        value = node.value
    elif (
        isinstance(node, ast.UnaryOp)
        and isinstance(node.op, ast.USub)
        and isinstance(node.operand, ast.Constant)
        and isinstance(node.operand.value, int)
        and not isinstance(node.operand.value, bool)
    ):
        value = -node.operand.value
    if (
        isinstance(value, bool)
        or not isinstance(value, int)
        or value == 0
        or not -(1 << 31) <= value < (1 << 31)
    ):
        raise GpuKernelError(
            f"{function_name}: GPU range() step must be a nonzero integer literal"
        )
    return value


def _lower_structured_statements(
    statements: list[ast.stmt],
    *,
    symbol_types: dict[str, ScalarType],
    buffer_types: dict[str, ScalarType],
    parameter_names: set[str],
    function_name: str,
    loop_names: frozenset[str] = frozenset(),
    in_loop: bool = False,
    uniform: frozenset[str] | None = None,
) -> list[KernelOp]:
    """``uniform`` holds the names with one value in every thread of a
    group where every thread of the group runs these statements together,
    and is None elsewhere."""
    ops: list[KernelOp] = []
    for stmt in statements:
        if (
            isinstance(stmt, ast.Expr)
            and isinstance(stmt.value, ast.Call)
            and _gpu_call_name(stmt.value) == "barrier"
        ):
            if stmt.value.args or stmt.value.keywords:
                raise GpuKernelError(f"{function_name}: gpu.barrier() takes no arguments")
            _require_uniform(uniform, "gpu.barrier()", function_name)
            ops.append(KernelOp("group_barrier"))
            continue
        if (
            isinstance(stmt, ast.Assign)
            and isinstance(stmt.value, ast.Call)
            and _gpu_call_name(stmt.value) == "shared"
        ):
            raise GpuKernelError(
                f"{function_name}: gpu.shared() arrays are declared first in the kernel body"
            )
        if (
            isinstance(stmt, ast.Assign)
            and isinstance(stmt.value, ast.Call)
            and _gpu_call_name(stmt.value) in _SHUFFLES
        ):
            ops.append(_lower_shuffle(
                stmt,
                symbol_types=symbol_types,
                buffer_types=buffer_types,
                parameter_names=parameter_names,
                loop_names=loop_names,
                uniform=uniform,
                function_name=function_name,
            ))
            continue
        if isinstance(stmt, ast.Assign):
            if len(stmt.targets) != 1:
                raise GpuKernelError(
                    f"{function_name}: GPU assignment must have one target"
                )
            value, value_type, value_refs = _expr_record(
                stmt.value,
                symbol_types=symbol_types,
                buffer_types=buffer_types,
                function_name=function_name,
            )
            target = stmt.targets[0]
            if isinstance(target, ast.Name):
                name = _sanitize_name(target.id)
                if name in parameter_names:
                    raise GpuKernelError(
                        f"{function_name}: assignment to GPU parameter {name!r} "
                        "is not supported"
                    )
                if name in loop_names:
                    raise GpuKernelError(
                        f"{function_name}: assignment to loop variable {name!r} "
                        "is not supported; it would not change the iteration"
                    )
                declare = name not in symbol_types
                if declare:
                    symbol_types[name] = value_type
                else:
                    value = _assigned_value(
                        value, value_type, symbol_types[name],
                        what=f"scalar {name!r}", function_name=function_name,
                    )
                ops.append(
                    KernelOp(
                        "scalar_assign",
                        tuple(sorted(value_refs)),
                        {
                            "target": name,
                            "dtype": symbol_types[name].value,
                            "declare": declare,
                            "expr": value,
                        },
                    )
                )
                continue
            if isinstance(target, ast.Subscript):
                buffer, index, index_refs = _store_target_record(
                    target,
                    symbol_types=symbol_types,
                    buffer_types=buffer_types,
                    function_name=function_name,
                )
                value = _stored_value(
                    value, value_type, buffer_types[buffer],
                    buffer=buffer, function_name=function_name,
                )
                refs = {buffer} | index_refs | value_refs
                ops.append(
                    KernelOp(
                        "indexed_store",
                        (buffer, *tuple(sorted(refs - {buffer}))),
                        {"index": index, "value": value},
                    )
                )
                continue
            raise GpuKernelError(
                f"{function_name}: unsupported GPU assignment target "
                f"{target.__class__.__name__}"
            )
        if isinstance(stmt, ast.If):
            condition, condition_type, condition_refs = _expr_record(
                stmt.test,
                symbol_types=symbol_types,
                buffer_types=buffer_types,
                function_name=function_name,
            )
            if condition_type != ScalarType.BOOL:
                raise GpuKernelError(
                    f"{function_name}: GPU if condition must be bool"
                )
            ops.append(
                KernelOp(
                    "if_begin",
                    tuple(sorted(condition_refs)),
                    {"condition": condition},
                )
            )
            ops.extend(
                _lower_structured_statements(
                    stmt.body,
                    symbol_types=dict(symbol_types),
                    buffer_types=buffer_types,
                    parameter_names=parameter_names,
                    function_name=function_name,
                    loop_names=loop_names,
                    in_loop=in_loop,
                )
            )
            if stmt.orelse:
                ops.append(KernelOp("else"))
                ops.extend(
                    _lower_structured_statements(
                        stmt.orelse,
                        symbol_types=dict(symbol_types),
                        buffer_types=buffer_types,
                        parameter_names=parameter_names,
                        function_name=function_name,
                        loop_names=loop_names,
                        in_loop=in_loop,
                    )
                )
            ops.append(KernelOp("if_end"))
            continue
        if isinstance(stmt, ast.For):
            ops.extend(
                _lower_for(
                    stmt,
                    symbol_types=symbol_types,
                    buffer_types=buffer_types,
                    parameter_names=parameter_names,
                    function_name=function_name,
                    loop_names=loop_names,
                    uniform=uniform,
                )
            )
            continue
        if isinstance(stmt, ast.While):
            if stmt.orelse:
                raise GpuKernelError(
                    f"{function_name}: GPU while-else is not supported"
                )
            condition, condition_type, condition_refs = _expr_record(
                stmt.test,
                symbol_types=symbol_types,
                buffer_types=buffer_types,
                function_name=function_name,
            )
            if condition_type != ScalarType.BOOL:
                raise GpuKernelError(
                    f"{function_name}: GPU while condition must be bool"
                )
            ops.append(
                KernelOp(
                    "while_begin",
                    tuple(sorted(condition_refs)),
                    {"condition": condition},
                )
            )
            ops.extend(
                _lower_structured_statements(
                    stmt.body,
                    symbol_types=dict(symbol_types),
                    buffer_types=buffer_types,
                    parameter_names=parameter_names,
                    function_name=function_name,
                    loop_names=loop_names,
                    in_loop=True,
                )
            )
            ops.append(KernelOp("while_end"))
            continue
        if isinstance(stmt, (ast.Break, ast.Continue)):
            word = "break" if isinstance(stmt, ast.Break) else "continue"
            if not in_loop:
                raise GpuKernelError(f"{function_name}: GPU {word} outside a loop")
            ops.append(KernelOp(word))
            continue
        if isinstance(stmt, ast.Pass):
            continue
        raise GpuKernelError(
            f"{function_name}: unsupported GPU statement {stmt.__class__.__name__}; "
            "no direct Metal fallback exists"
        )
    return ops


def _lower_for(
    stmt: ast.For,
    *,
    symbol_types: dict[str, ScalarType],
    buffer_types: dict[str, ScalarType],
    parameter_names: set[str],
    function_name: str,
    loop_names: frozenset[str],
    uniform: frozenset[str] | None = None,
) -> list[KernelOp]:
    """``for name in range(...)`` with Python's iteration: the bounds are
    evaluated once and the name takes each value of the range in turn.

    Where every thread of a group runs the loop together, its bounds are the
    same in every thread and it has no break or continue, every thread runs
    the same iterations: its body may hold a barrier or a shuffle, and such a
    loop is marked ``uniform``."""
    if stmt.orelse:
        raise GpuKernelError(f"{function_name}: GPU for-else is not supported")
    if not isinstance(stmt.target, ast.Name):
        raise GpuKernelError(f"{function_name}: GPU for target must be one name")
    call = stmt.iter
    if not (
        isinstance(call, ast.Call)
        and isinstance(call.func, ast.Name)
        and call.func.id == "range"
    ):
        raise GpuKernelError(
            f"{function_name}: GPU for loops iterate over range(...) only"
        )
    if (
        call.keywords
        or not 1 <= len(call.args) <= 3
        or any(isinstance(arg, ast.Starred) for arg in call.args)
    ):
        raise GpuKernelError(
            f"{function_name}: GPU range() takes 1 to 3 positional arguments"
        )
    if len(call.args) == 1:
        start_node: ast.AST = ast.Constant(0)
        stop_node = call.args[0]
    else:
        start_node, stop_node = call.args[0], call.args[1]
    step = _range_step(call.args[2], function_name) if len(call.args) == 3 else 1
    bounds = []
    refs: set[str] = set()
    for node in (start_node, stop_node):
        record, bound_type, bound_refs = _expr_record(
            node,
            symbol_types=symbol_types,
            buffer_types=buffer_types,
            function_name=function_name,
        )
        if bound_type not in {ScalarType.I32, ScalarType.U32}:
            raise GpuKernelError(
                f"{function_name}: GPU range() bounds must be i32/u32, "
                f"not {bound_type.value}"
            )
        bounds.append((record, bound_type))
        refs |= bound_refs
    (start, start_type), (stop, stop_type) = bounds
    # The loop variable holds every value of the range: both bounds have its
    # type, or one is a literal that fits it.
    dtype = _common_int_type(
        start, start_type, stop, stop_type,
        what="GPU range()", function_name=function_name,
    )
    var = _sanitize_name(stmt.target.id)
    if var in parameter_names:
        raise GpuKernelError(
            f"{function_name}: loop variable {var!r} is a GPU parameter"
        )
    if var in symbol_types:
        raise GpuKernelError(
            f"{function_name}: loop variable {var!r} must be a new name"
        )
    body_symbols = dict(symbol_types)
    body_symbols[var] = dtype
    body_uniform = None
    if (
        uniform is not None
        and _is_uniform(start, uniform)
        and _is_uniform(stop, uniform)
        and not _exits_loop(stmt.body)
    ):
        body_uniform = uniform | {var}
    body = _lower_structured_statements(
        stmt.body,
        symbol_types=body_symbols,
        buffer_types=buffer_types,
        parameter_names=parameter_names,
        function_name=function_name,
        loop_names=loop_names | {var},
        in_loop=True,
        uniform=body_uniform,
    )
    attrs = {
        "var": var,
        "dtype": dtype.value,
        "start": start,
        "stop": stop,
        "step": step,
    }
    if any(op.op in {"group_barrier", "shuffle_assign"} for op in body):
        attrs["uniform"] = True
    return [
        KernelOp("for_begin", tuple(sorted(refs)), attrs),
        *body,
        KernelOp("for_end"),
    ]


def _is_gpu_kernel(fn: ast.FunctionDef) -> bool:
    for decorator in fn.decorator_list:
        if _is_gpu_attr(decorator, "kernel"):
            return True
        if isinstance(decorator, ast.Name) and decorator.id == "kernel":
            return True
    return False


def _is_gpu_import(node: ast.stmt) -> bool:
    if isinstance(node, ast.Import):
        return any(alias.name == "pcc.gpu" for alias in node.names)
    if isinstance(node, ast.ImportFrom):
        if node.module == "pcc" and any(alias.name == "gpu" for alias in node.names):
            return True
        if node.module == "pcc.gpu":
            return True
    return False


# The math functions a kernel may call, as math.<name>(x).
_MATH_FUNCTIONS = frozenset({"sqrt", "exp"})


def _is_math_call(call: ast.Call) -> bool:
    return (
        isinstance(call.func, ast.Attribute)
        and isinstance(call.func.value, ast.Name)
        and call.func.value.id == "math"
    )


def _imports_math(module: ast.Module) -> bool:
    """Whether the module binds the name ``math`` to the math module with a
    top-level ``import math``."""
    return any(
        isinstance(node, ast.Import)
        and any(alias.name == "math" and alias.asname in (None, "math") for alias in node.names)
        for node in module.body
    )


def _calls_math(fn: ast.FunctionDef) -> bool:
    return any(
        isinstance(node, ast.Call) and _is_math_call(node) for node in ast.walk(fn)
    )


def _is_gpu_attr(expr: ast.AST, attr: str) -> bool:
    return (
        isinstance(expr, ast.Attribute)
        and expr.attr == attr
        and isinstance(expr.value, ast.Name)
        and expr.value.id == "gpu"
    )


def _gpu_annotation_name(annotation: ast.AST | None) -> str:
    if isinstance(annotation, ast.Attribute) and isinstance(annotation.value, ast.Name):
        if annotation.value.id == "gpu" and annotation.attr in _TYPE_MAP:
            return _TYPE_MAP[annotation.attr]
    if isinstance(annotation, ast.Name) and annotation.id in _TYPE_MAP:
        return _TYPE_MAP[annotation.id]
    raise GpuKernelError("GPU kernel parameters require pcc.gpu annotations")


_BINARY_SYMBOLS = {"add": "+", "sub": "-", "mul": "*"}


def _binary_op_name(op: ast.operator) -> str:
    if isinstance(op, ast.Add):
        return "add"
    if isinstance(op, ast.Sub):
        return "sub"
    if isinstance(op, ast.Mult):
        return "mul"
    raise GpuKernelError("unsupported GPU binary operator: " + op.__class__.__name__)


def _compare_op_name(op: ast.cmpop) -> str:
    if isinstance(op, ast.Lt):
        return "lt"
    if isinstance(op, ast.LtE):
        return "le"
    if isinstance(op, ast.Gt):
        return "gt"
    if isinstance(op, ast.GtE):
        return "ge"
    if isinstance(op, ast.Eq):
        return "eq"
    if isinstance(op, ast.NotEq):
        return "ne"
    raise GpuKernelError("unsupported GPU comparison: " + op.__class__.__name__)


def _sanitize_name(name: str) -> str:
    out = []
    for ch in name:
        if ch == "_" or ch.isalnum():
            out.append(ch)
        else:
            out.append("_")
    clean = "".join(out) or "_"
    if clean[0].isdigit():
        clean = "_" + clean
    return clean
