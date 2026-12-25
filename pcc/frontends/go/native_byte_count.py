"""Exact original Go byte count owners, on checked full managed bytes/static strings."""
from dataclasses import dataclass
from hashlib import sha256
from pcc.frontends.go.lowering import function_symbol, ir_type
from pcc.frontends.go.native_bytealg import BYTEALG_PACKAGE
from pcc.frontends.go.records import NativeFunctionBinding
from pcc.frontends.go.source_plan import GoSourcePlanError, TRIPLE
from pcc.frontends.go.syntax import GoParser, Program, SliceSyntax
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


@dataclass(frozen=True)
class CountFallbackProof:
    function: object
    range_expr: object
    original: bytes
    assembly: bytes
    target: str


def checked_count_fallback(program, original, assembly, *, target):
    """Recognize only the unchanged original ordinary Count fallback body.

    The locked source bytes and selected assembly are checked independently
    before the ordinary AST is accepted. No arbitrary slice formal acquires
    the full-owner borrow contract.
    """
    locked_count_declarations(original, assembly, target=target)
    matches = [fn for fn in program.functions if fn.token.text == "countGeneric"]
    if program.token.text != "bytealg" or len(matches) != 1:
        raise GoSourcePlanError("Go countGeneric requires its original package/body")
    fn = matches[0]
    if (fn.token.filename != COUNT_SOURCE or (fn.token.line, fn.token.column) != (16, 6)
            or fn.declaration_only or fn.receiver is not None or fn.type_parameters or fn.variadic
            or fn.result != "int" or len(fn.params) != 2
            or tuple(t.text for t, _ in fn.params) != ("b", "c")
            or not isinstance(fn.params[0][1], SliceSyntax) or fn.params[0][1].element != "uint8"
            or fn.params[1][1] != "uint8" or len(fn.body) != 3
            or any(link.local == "countGeneric" for link in program.linknames)):
        raise GoSourcePlanError("Go countGeneric exact original signature/body differs")
    init, loop, finish = fn.body

    def name(expr, text):
        return expr.kind == "name" and expr.value == text and not expr.args

    if (init.kind != ":=" or [t.text for t in init.names] != ["n"] or len(init.exprs) != 1
            or init.exprs[0].kind != "integer" or init.exprs[0].value != "0"
            or len(init.targets) != 1 or not name(init.targets[0], "n")
            or loop.kind != "range" or not loop.range_declaration or len(loop.exprs) != 1
            or not name(loop.exprs[0], "b") or len(loop.targets) != 2
            or not name(loop.targets[0], "_") or not name(loop.targets[1], "x")
            or [t.text for t in loop.names] != ["_", "x"] or len(loop.body) != 1
            or finish.kind != "return" or len(finish.exprs) != 1 or not name(finish.exprs[0], "n")):
        raise GoSourcePlanError("Go countGeneric original local/range/return shape differs")
    branch = loop.body[0]
    if (branch.kind != "if" or branch.init is not None or branch.otherwise or len(branch.exprs) != 1
            or len(branch.body) != 1):
        raise GoSourcePlanError("Go countGeneric original branch differs")
    equality = branch.exprs[0]
    inc = branch.body[0]
    if (equality.kind != "binary" or equality.value != "==" or len(equality.args) != 2
            or not name(equality.args[0], "x") or not name(equality.args[1], "c")
            or inc.kind != "++" or len(inc.targets) != 1 or not name(inc.targets[0], "n")
            or any(stmt.label is not None for stmt in (init, loop, branch, inc, finish))):
        raise GoSourcePlanError("Go countGeneric original equality/increment differs")
    return CountFallbackProof(fn, loop.exprs[0], original, assembly, target)


def emit_original_count_fallback(original, assembly, *, target):
    """Use the ordinary source analyzer and scalar/control lowering for Count."""
    from pcc.frontends.go.lowering import Lowerer
    from pcc.frontends.go.pointer_flow import validate_pointer_flow
    from pcc.frontends.go.sema import Analyzer, validate_value_types
    program, _, _ = locked_count_declarations(original, assembly, target=target)
    proof = checked_count_fallback(program, original, assembly, target=target)
    chosen = Program(program.token, [proof.function], [])
    analyzer = Analyzer(chosen, require_main=False, package_path=BYTEALG_PACKAGE,
                        managed_count_fallback=proof)
    analyzer.analyze()
    validate_value_types(chosen)
    validate_pointer_flow(chosen)
    lowerer = Lowerer(chosen, target, "go_bytealg_count")
    module = lowerer.lower()
    fallback = module.globals[proof.function.abi_symbol]
    fallback.linkage = "internal"
    return module, fallback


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
        module, fallback = emit_original_count_fallback(original, assembly, target=target)
        fn = ir.Function(module, ir.FunctionType(i64, [pointer, i8]), symbol)
        handle, needle = fn.args
        b = ir.IRBuilder(fn.append_basic_block("entry"))
        b.ret(b.call(fallback, [handle, needle]))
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
