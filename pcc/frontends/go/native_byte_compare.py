"""Exact locked Go lexicographic compare, over serialized live full byte owners.

This private ABI is not a slice header or the upstream ABIInternal. Both input
handles are borrowed for the call; nil represents an empty slice. No owner is
cloned, retired, mutated or retained. Length comes from full managed backing.
"""
from hashlib import sha256
from pcc.frontends.go.lowering import function_symbol
from pcc.frontends.go.native_bytealg import BYTEALG_PACKAGE
from pcc.frontends.go.records import NativeFunctionBinding
from pcc.frontends.go.source_plan import GoSourcePlanError, TRIPLE
from pcc.frontends.go.syntax import GoParser, SliceSyntax
from pcc.frontends.go.types import SliceType
from pcc.ir.compat import ir

COMPARE_SOURCE = "src/internal/bytealg/compare_native.go"
COMPARE_ASSEMBLY = "src/internal/bytealg/compare_amd64.s"
COMPARE_SOURCE_SHA256 = "a5de9fede104ba03d3c627fbb837ff870896d8a730359056c5e870147ea47023"
COMPARE_ASSEMBLY_SHA256 = "9e9482d340d3ff9a4b2aae6350fe02e80938d2cffea2ddf7f209d9c77ea93c15"
COMPARE_CARRIER = "managed-byte-full-read-v1"


def locked_compare_declaration(original, assembly, *, target):
    if (target != TRIPLE or type(original) is not bytes or type(assembly) is not bytes
            or sha256(original).hexdigest() != COMPARE_SOURCE_SHA256
            or sha256(assembly).hexdigest() != COMPARE_ASSEMBLY_SHA256):
        raise GoSourcePlanError("Go Compare requires exact locked Linux/amd64 declaration and assembly")
    program = GoParser().parse(original.decode(), COMPARE_SOURCE, require_main=False)
    found = [fn for fn in program.functions if fn.token.text == "Compare"]
    if program.token.text != "bytealg" or len(found) != 1:
        raise GoSourcePlanError("Go Compare original package/declaration differs")
    fn = found[0]
    if (not fn.declaration_only or fn.body or fn.receiver is not None or fn.variadic
            or fn.type_parameters or fn.result != "int" or len(fn.params) != 2
            or tuple(token.text for token, _ in fn.params) != ("a", "b")
            or any(not isinstance(dtype, SliceSyntax) or dtype.element != "uint8" for _, dtype in fn.params)
            or (fn.token.line, fn.token.column) != (12, 6)
            or any(link.local == "Compare" for link in program.linknames)):
        raise GoSourcePlanError("Go Compare original declaration signature differs")
    return program, fn


def emit_locked_compare(original, assembly, *, target):
    """Unsigned lexicographic byte loop equivalent to the locked assembly.

    All reads are dominated by index < min(full lengths). No raw pointer
    escapes or bypasses the existing serialized live managed-owner contract.
    """
    locked_compare_declaration(original, assembly,target=target)
    module = ir.Module(name="go_bytealg_compare")
    module.triple = target
    i64, i8 = ir.IntType(64), ir.IntType(8)
    ptr = i8.as_pointer()
    count = ir.Function(module, ir.FunctionType(i64, [ptr]), "pcc_rt_managed_element_count")
    data = ir.Function(module, ir.FunctionType(ptr, [ptr]), "pcc_rt_managed_data")
    symbol = function_symbol("Compare", BYTEALG_PACKAGE)
    function = ir.Function(module, ir.FunctionType(i64, [ptr, ptr]), symbol)
    left, right = function.args
    b = ir.IRBuilder(function.append_basic_block("entry"))
    setup = function.append_basic_block("nonempty")
    check = function.append_basic_block("compare_check")
    read = function.append_basic_block("compare_read")
    step = function.append_basic_block("compare_step")
    mismatch = function.append_basic_block("compare_mismatch")
    lengths = function.append_basic_block("compare_lengths")
    zero, one, minus = (ir.Constant(i64, n) for n in (0, 1, -1))
    alen, blen = b.call(count, [left]), b.call(count, [right])
    extent = b.select(b.icmp_unsigned("<", alen, blen), alen, blen)
    b.cbranch(b.icmp_unsigned("!=", extent, zero), setup, lengths)
    b.position_at_end(setup)
    a, z = b.call(data, [left]), b.call(data, [right])
    b.branch(check)
    b.position_at_end(check)
    index = b.phi(i64)
    index.add_incoming(zero, setup)
    b.cbranch(b.icmp_unsigned("<", index, extent), read, lengths)
    b.position_at_end(read)
    x, y = b.load(b.gep(a, [index])), b.load(b.gep(z, [index]))
    b.cbranch(b.icmp_unsigned("==", x, y), step, mismatch)
    b.position_at_end(step)
    next_index = b.add(index, one)
    b.branch(check)
    index.add_incoming(next_index, step)
    b.position_at_end(mismatch)
    b.ret(b.select(b.icmp_unsigned("<", x, y), minus, one))
    b.position_at_end(lengths)
    b.ret(b.select(b.icmp_unsigned("<", alen, blen), minus,
                   b.select(b.icmp_unsigned(">", alen, blen), one, zero)))
    return module, symbol


def source_compare_binding(original, assembly, *, target):
    from pcc.backend.owned_object_emit import emit_owned_object
    module, symbol = emit_locked_compare(original, assembly, target=target)
    object_ = emit_owned_object(str(module), target)
    binding = NativeFunctionBinding(symbol, target, (SliceType("uint8"),) * 2, ("int",),
        sha256(object_).hexdigest(), source_sha256=COMPARE_SOURCE_SHA256,
        parameter_carrier=COMPARE_CARRIER, assembly_sha256=COMPARE_ASSEMBLY_SHA256)
    return binding, object_


def compare_binding_from_plan(plan):
    if (plan.release, plan.target, plan.goamd64) != ("go1.27.3", TRIPLE, "v1"):
        raise GoSourcePlanError("Go Compare requires pinned Linux/amd64 v1 plan")
    selected = plan.packages[BYTEALG_PACKAGE]
    if COMPARE_SOURCE not in selected.go or COMPARE_ASSEMBLY not in selected.assembly:
        raise GoSourcePlanError("Go Compare declaration or assembly absent from original selection")
    binding, _ = source_compare_binding(plan.original_files[COMPARE_SOURCE],
                                        plan.original_files[COMPARE_ASSEMBLY], target=plan.target)
    return {"Compare": binding}


def verify_compare_source_binding(units, package, owners, target, assembly):
    managed = {name: binding for name, binding in owners.items() if binding.parameter_carrier}
    matches = [source.encode() for name, source in units if name == COMPARE_SOURCE]
    if package != BYTEALG_PACKAGE or set(managed) != {"Compare"} or len(matches) != 1:
        raise GoSourcePlanError("Go Compare requires exact selected source and assembly binding")
    binding, _ = source_compare_binding(matches[0], assembly, target=target)
    if managed["Compare"] != binding:
        raise GoSourcePlanError("Go Compare source/assembly/object/parameter carrier differs")
    return binding
