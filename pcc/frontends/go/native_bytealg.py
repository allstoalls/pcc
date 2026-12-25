"""Owned zero-filled MakeNoZero for the exact original bytealg declaration.

Its source contract requires len=n, cap>=n and forbids unwritten bytes from
escaping. Keep allocation and rooting in the existing shared managed runtime.
The private ABI returns status and two disjoint caller-owned slots (owning
handle, length). Capacity is the backing's element count, here exactly n.
"""
from hashlib import sha256

from pcc.frontends.go.lowering import function_symbol
from pcc.frontends.go.records import NativeFunctionBinding
from pcc.frontends.go.source_plan import GoSourcePlanError, TRIPLE
from pcc.frontends.go.syntax import GoParser, SliceSyntax
from pcc.frontends.go.types import SliceType
from pcc.ir.compat import ir
from .scalar_slice_runtime import ScalarSliceRuntime, _BAD_LAYOUT, _OVERFLOW

BYTEALG_PACKAGE = "internal/bytealg"
BYTEALG_SOURCE = "src/internal/bytealg/bytealg.go"
BYTEALG_SOURCE_SHA256 = "909eb739257ce166c6bbb67358978d8c63461068ef2f717677189287406def6c"
CARRIER = "managed-byte-slice-v1"
# Go 1.27.3 runtime/malloc.go: maxAlloc=(1<<heapAddrBits)-(1-_64bit),
# heapAddrBits=48 on Linux/amd64. The original MakeNoZero compares uintptr(n).
GO_MAX_ALLOC = 1 << 48


def locked_bytealg_declaration(original, *, target):
    if target != TRIPLE or type(original) is not bytes or sha256(original).hexdigest() != BYTEALG_SOURCE_SHA256:
        raise GoSourcePlanError("Go MakeNoZero requires exact original Linux/amd64 declaration")
    program = GoParser().parse(original.decode(), BYTEALG_SOURCE, require_main=False)
    matches = [f for f in program.functions if f.token.text == "MakeNoZero"]
    if len(matches) != 1 or program.token.text != "bytealg":
        raise GoSourcePlanError("Go MakeNoZero original package/declaration differs")
    function = matches[0]
    if (not function.declaration_only or function.body or function.receiver is not None
            or function.variadic or function.type_parameters or len(function.params) != 1
            or function.params[0][1] != "int" or not isinstance(function.result, SliceSyntax)
            or function.result.element != "uint8" or (function.token.line, function.token.column) != (123, 6)
            or any(link.local == "MakeNoZero" for link in program.linknames)):
        raise GoSourcePlanError("Go MakeNoZero original source signature differs")
    return program, function


def emit_locked_make_no_zero(original, *, target):
    """Construct the owned IR from the exact original bodyless declaration."""
    locked_bytealg_declaration(original, target=target)
    module = ir.Module(name="go_bytealg_make_no_zero")
    module.triple = target
    runtime = ScalarSliceRuntime(module)
    i64, i32 = ir.IntType(64), ir.IntType(32)
    ptr = ir.IntType(8).as_pointer()
    symbol = function_symbol("MakeNoZero", BYTEALG_PACKAGE)
    function = ir.Function(module, ir.FunctionType(i32, [i64, ptr.as_pointer(), i64.as_pointer()]), symbol)
    n, owner_out, length_out = function.args
    b = ir.IRBuilder(function.append_basic_block("entry"))
    invalid = function.append_basic_block("invalid")
    length = function.append_basic_block("length")
    negative = function.append_basic_block("negative")
    allocate = function.append_basic_block("allocate")
    publish = function.append_basic_block("publish")
    failed = function.append_basic_block("failed")
    a, z = b.ptrtoint(owner_out, i64), b.ptrtoint(length_out, i64)
    zero = ir.Constant(i64, 0)
    distance = b.select(b.icmp_unsigned("<", a, z), b.sub(z, a), b.sub(a, z))
    bad = b.or_(b.or_(b.icmp_unsigned("==", a, zero), b.icmp_unsigned("==", z, zero)),
                b.icmp_unsigned("<", distance, ir.Constant(i64, 8)))
    b.cbranch(bad, invalid, length)
    b.position_at_end(invalid)
    b.ret(ir.Constant(i32, _BAD_LAYOUT))
    b.position_at_end(length)
    b.cbranch(b.icmp_unsigned(">", n, ir.Constant(i64, GO_MAX_ALLOC)), negative, allocate)
    b.position_at_end(negative)
    b.ret(ir.Constant(i32, _OVERFLOW))
    b.position_at_end(allocate)
    temporary = b.alloca(ptr)
    status = runtime.allocate(b, "uint8", n, temporary)
    b.cbranch(b.icmp_unsigned("==", status, ir.Constant(i32, 0)), publish, failed)
    b.position_at_end(failed)
    b.ret(status)
    b.position_at_end(publish)
    b.store(b.load(temporary), owner_out)
    b.store(n, length_out)
    b.ret(ir.Constant(i32, 0))
    return module, symbol


def source_bytealg_binding(original, *, target):
    from pcc.backend.owned_object_emit import emit_owned_object
    module, symbol = emit_locked_make_no_zero(original, target=target)
    data = emit_owned_object(str(module), target)
    return NativeFunctionBinding(symbol, target, ("int",), (SliceType("uint8"),),
                                 sha256(data).hexdigest(), CARRIER, BYTEALG_SOURCE_SHA256), data


def bytealg_bindings_from_plan(plan):
    if (plan.release, plan.target) != ("go1.27.3", TRIPLE):
        raise GoSourcePlanError("Go MakeNoZero requires pinned Linux/amd64 plan")
    package = plan.packages[BYTEALG_PACKAGE]
    if BYTEALG_SOURCE not in package.go:
        raise GoSourcePlanError("Go MakeNoZero original declaration is absent from the locked selection")
    binding, _ = source_bytealg_binding(plan.original_files[BYTEALG_SOURCE], target=plan.target)
    return {"MakeNoZero": binding}


def verify_bytealg_source_binding(units, package, owners, target):
    """The exact declaration bytes and the actual owned object, not a name exception."""
    managed = {name: binding for name,binding in owners.items() if binding.result_carrier}
    if not managed:
        return None
    matches = [source.encode() for name,source in units if name == BYTEALG_SOURCE]
    if package != BYTEALG_PACKAGE or set(managed) != {"MakeNoZero"} or len(matches) != 1:
        raise GoSourcePlanError("Go MakeNoZero binding requires the exact selected source package")
    binding, _ = source_bytealg_binding(matches[0], target=target)
    if managed["MakeNoZero"] != binding:
        raise GoSourcePlanError("Go MakeNoZero owned source/object/result ABI differs")
    return binding
