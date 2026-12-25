"""Exact original Go byte count owners, on checked full managed bytes/static strings."""
from hashlib import sha256
from pcc.frontends.go.lowering import function_symbol, ir_type
from pcc.frontends.go.native_bytealg import BYTEALG_PACKAGE
from pcc.frontends.go.records import NativeFunctionBinding
from pcc.frontends.go.source_plan import GoSourcePlanError, TRIPLE
from pcc.frontends.go.syntax import GoParser, SliceSyntax
from pcc.frontends.go.types import SliceType
from pcc.ir.compat import ir

COUNT_SOURCE = "src/internal/bytealg/count_native.go"
COUNT_ASSEMBLY = "src/internal/bytealg/count_amd64.s"
COUNT_SOURCE_SHA256 = "d3eff88a61aafe415c85c0e9856bf1a22a3a0806ac116569cbc3451e8e01826f"
COUNT_ASSEMBLY_SHA256 = "c8a0ddfc1cc2c278d3076003a2b4fc7c7786669cdcee9f782bd9ecfaa0bb07cc"
COUNT_CARRIER = "managed-byte-full-count-v1"


def locked_count_declarations(original, assembly, *, target):
    if (target != TRIPLE or type(original) is not bytes or type(assembly) is not bytes
            or sha256(original).hexdigest() != COUNT_SOURCE_SHA256
            or sha256(assembly).hexdigest() != COUNT_ASSEMBLY_SHA256):
        raise GoSourcePlanError("Go Count requires exact locked Linux/amd64 declaration and assembly")
    program = GoParser().parse(original.decode(), COUNT_SOURCE, require_main=False)
    functions = {fn.token.text: fn for fn in program.functions}
    if (program.token.text != "bytealg" or program.linknames or
            set(functions) != {"Count", "CountString", "countGeneric", "countGenericString"}):
        raise GoSourcePlanError("Go Count original package/declaration differs")
    for name, line, first, kind in (("Count", 10, "b", "slice"), ("CountString", 13, "s", "string")):
        fn = functions[name]
        if (not fn.declaration_only or fn.body or fn.receiver is not None or fn.variadic
                or fn.type_parameters or fn.result != "int" or len(fn.params) != 2
                or tuple(t.text for t, _ in fn.params) != (first, "c")
                or fn.params[1][1] != "uint8" or (fn.token.line, fn.token.column) != (line, 6)):
            raise GoSourcePlanError("Go Count original declaration signature differs")
        dtype = fn.params[0][1]
        if ((kind == "slice" and (not isinstance(dtype, SliceSyntax) or dtype.element != "uint8"))
                or (kind == "string" and dtype != "string")):
            raise GoSourcePlanError("Go Count original input type differs")
    return program, functions["Count"], functions["CountString"]


def emit_count_loop(function, b, payload, length, needle):
    """One guarded byte read per logical element; result <= length."""
    i64 = ir.IntType(64)
    zero, one = ir.Constant(i64, 0), ir.Constant(i64, 1)
    origin = b.block
    check = function.append_basic_block("count_check")
    read = function.append_basic_block("count_read")
    done = function.append_basic_block("count_done")
    b.branch(check)
    b.position_at_end(check)
    index = b.phi(i64)
    total = b.phi(i64)
    index.add_incoming(zero, origin)
    total.add_incoming(zero, origin)
    b.cbranch(b.icmp_unsigned("<", index, length), read, done)
    b.position_at_end(read)
    value = b.load(b.gep(payload, [index]))
    increment = b.select(b.icmp_unsigned("==", value, needle), one, zero)
    following = b.add(index, one)
    counted = b.add(total, increment)
    b.branch(check)
    index.add_incoming(following, read)
    total.add_incoming(counted, read)
    b.position_at_end(done)
    b.ret(total)


def emit_count_string_body(function):
    b = ir.IRBuilder(function.append_basic_block("entry"))
    string, needle = function.args
    payload, length = b.extract_value(string, 0), b.extract_value(string, 1)
    emit_count_loop(function, b, payload, length, needle)


def emit_locked_count(original, assembly, *, target, name):
    locked_count_declarations(original, assembly, target=target)
    module = ir.Module(name="go_bytealg_count")
    module.triple = target
    i64, i8 = ir.IntType(64), ir.IntType(8)
    pointer = i8.as_pointer()
    symbol = function_symbol(name, BYTEALG_PACKAGE)
    if name == "CountString":
        fn = ir.Function(module, ir.FunctionType(i64, [ir_type("string"), i8]), symbol)
        emit_count_string_body(fn)
    elif name == "Count":
        count = ir.Function(module, ir.FunctionType(i64, [pointer]), "pcc_rt_managed_element_count")
        data = ir.Function(module, ir.FunctionType(pointer, [pointer]), "pcc_rt_managed_data")
        fn = ir.Function(module, ir.FunctionType(i64, [pointer, i8]), symbol)
        handle, needle = fn.args
        b = ir.IRBuilder(fn.append_basic_block("entry"))
        empty = fn.append_basic_block("empty")
        setup = fn.append_basic_block("nonempty")
        length = b.call(count, [handle])
        b.cbranch(b.icmp_unsigned("==", length, ir.Constant(i64, 0)), empty, setup)
        b.position_at_end(empty)
        b.ret(ir.Constant(i64, 0))
        b.position_at_end(setup)
        payload = b.call(data, [handle])
        emit_count_loop(fn, b, payload, length, needle)
    else:
        raise GoSourcePlanError("Go Count unknown owner")
    return module, symbol


def source_count_binding(original, assembly, *, target, name):
    from pcc.backend.owned_object_emit import emit_owned_object
    module, symbol = emit_locked_count(original, assembly, target=target, name=name)
    obj = emit_owned_object(str(module), target)
    carrier = COUNT_CARRIER if name == "Count" else ""
    dtype = SliceType("uint8") if name == "Count" else "string"
    return NativeFunctionBinding(symbol, target, (dtype, "uint8"), ("int",), sha256(obj).hexdigest(),
        source_sha256=COUNT_SOURCE_SHA256, assembly_sha256=COUNT_ASSEMBLY_SHA256,
        parameter_carrier=carrier), obj


def verify_count_source_bindings(units, package, owners, target, assembly, *, names):
    matches = [source.encode() for name, source in units if name == COUNT_SOURCE]
    if (package != BYTEALG_PACKAGE or len(matches) != 1 or not names
            or set(names) != set(owners).intersection({"Count", "CountString"})):
        raise GoSourcePlanError("Go Count requires its exact selected source and assembly")
    result = {}
    for name in names:
        binding, _ = source_count_binding(matches[0], assembly, target=target, name=name)
        if owners[name] != binding:
            raise GoSourcePlanError("Go Count source/assembly/object/parameter carrier differs")
        result[name] = binding
    return result


def count_bindings_from_plan(plan):
    if (plan.release, plan.target, plan.goamd64) != ("go1.27.3", TRIPLE, "v1"):
        raise GoSourcePlanError("Go Count requires exact locked Linux/amd64 v1 selection")
    selected = plan.packages[BYTEALG_PACKAGE]
    if COUNT_SOURCE not in selected.go or COUNT_ASSEMBLY not in selected.assembly:
        raise GoSourcePlanError("Go Count declaration/assembly absent from locked plan")
    return {name: source_count_binding(plan.original_files[COUNT_SOURCE], plan.original_files[COUNT_ASSEMBLY],
                target=plan.target, name=name)[0] for name in ("Count", "CountString")}


def compile_locked_countstring_component(original, assembly, main_units, *, target=TRIPLE):
    """The ordinary compiler types/lower the exact CountString and actual caller."""
    from pcc.frontends.go.packages import compile_packages
    locked_count_declarations(original, assembly, target=target)
    return compile_packages({"main": tuple(main_units), BYTEALG_PACKAGE: ((COUNT_SOURCE, original.decode()),)},
        main_package="main", target_triple=target, countstring_assembly=assembly)
