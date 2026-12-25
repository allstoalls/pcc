"""Source-bound runtime.cmpstring on PCC's existing ordinary string ABI.

The selected original Go declaration and AMD64 assembly are pinned. The owned
function consumes normal immutable static-byte descriptors and returns -1/0/1.
No Go runtime package, new managed object, string construction or foreign
pointer escape is admitted here. The normal source lifetime checker still
applies to every caller and ordinary wrapper.
"""
from hashlib import sha256
from pcc.frontends.go.lowering import Lowerer, function_symbol, ir_type
from pcc.frontends.go.native_byte_compare import (COMPARE_SOURCE, COMPARE_ASSEMBLY,
    COMPARE_SOURCE_SHA256, COMPARE_ASSEMBLY_SHA256, locked_compare_declaration)
from pcc.frontends.go.native_bytealg import BYTEALG_PACKAGE
from pcc.frontends.go.records import NativeFunctionBinding
from pcc.frontends.go.source_plan import GoSourcePlanError, TRIPLE
from pcc.frontends.go.syntax import GoParser, Program
from pcc.ir.compat import ir

CMPSTRING_DECLARATION = "abigen_runtime_cmpstring"
CMPSTRING_TARGET = TRIPLE
CMPSTRING_LINKNAME = "runtime.cmpstring"
STRINGS_COMPARE_SOURCE = "src/strings/compare.go"
STRINGS_COMPARE_SHA256 = "af4e0fa7dfe63018d9808f89a4c511eeb8d773bd6f3b030f1c9592a1e0de7a85"


def locked_cmpstring_declarations(original, assembly, *, target):
    # The shared exact-source verifier checks both independent original files.
    program, _ = locked_compare_declaration(original, assembly, target=target)
    aliases = [fn for fn in program.functions if fn.token.text == CMPSTRING_DECLARATION]
    wrappers = [fn for fn in program.functions if fn.token.text == "CompareString"]
    if len(aliases) != 1 or len(wrappers) != 1:
        raise GoSourcePlanError("runtime.cmpstring original declaration/wrapper inventory differs")
    alias, wrapper = aliases[0], wrappers[0]
    links = [link for link in program.linknames if link.local == CMPSTRING_DECLARATION]
    if (len(links) != 1 or links[0].target != CMPSTRING_LINKNAME
            or not alias.declaration_only or alias.body or alias.receiver is not None
            or alias.type_parameters or alias.variadic or alias.result != "int"
            or tuple((token.text, dtype) for token,dtype in alias.params) != (("a","string"),("b","string"))
            or (alias.token.line,alias.token.column) != (23,6)
            or wrapper.declaration_only or wrapper.receiver is not None or wrapper.type_parameters
            or wrapper.variadic or wrapper.result!="int"
            or tuple((token.text,dtype) for token,dtype in wrapper.params)!=(("a","string"),("b","string"))):
        raise GoSourcePlanError("runtime.cmpstring exact original signature or link target differs")
    return program, alias, wrapper


def emit_locked_cmpstring(original, assembly, *, target):
    """Generate the actual owned normal-string body, shared with ordinary IR."""
    program, _, _ = locked_cmpstring_declarations(original, assembly, target=target)
    lower = Lowerer(Program(program.token, [], []), target, "runtime_cmpstring")
    signature=ir.FunctionType(ir_type("int"), [ir_type("string"),ir_type("string")])
    symbol=function_symbol("cmpstring","runtime")
    fn=ir.Function(lower.module,signature,symbol)
    lower.emit_cmpstring_body(fn)
    return lower.module,symbol


def source_cmpstring_binding(original, assembly, *, target):
    from pcc.backend.owned_object_emit import emit_owned_object
    module,symbol=emit_locked_cmpstring(original,assembly,target=target)
    obj=emit_owned_object(str(module),target)
    return NativeFunctionBinding(symbol,target,("string","string"),("int",),sha256(obj).hexdigest(),
        source_sha256=COMPARE_SOURCE_SHA256,assembly_sha256=COMPARE_ASSEMBLY_SHA256),obj


def verify_cmpstring_source_binding(units, package, owners, target, assembly):
    matches=[source.encode() for name,source in units if name==COMPARE_SOURCE]
    if package!=BYTEALG_PACKAGE or len(matches)!=1 or CMPSTRING_DECLARATION not in owners:
        raise GoSourcePlanError("runtime.cmpstring requires the exact original bytealg declaration")
    binding,_=source_cmpstring_binding(matches[0],assembly,target=target)
    if owners[CMPSTRING_DECLARATION]!=binding:
        raise GoSourcePlanError("runtime.cmpstring source/assembly/object/signature identity differs")
    return binding


def cmpstring_binding_from_plan(plan):
    if (plan.release,plan.target,plan.goamd64)!=("go1.27.3",CMPSTRING_TARGET,"v1"):
        raise GoSourcePlanError("runtime.cmpstring requires exact locked Linux/amd64 v1 selection")
    selected=plan.packages[BYTEALG_PACKAGE]
    if COMPARE_SOURCE not in selected.go or COMPARE_ASSEMBLY not in selected.assembly:
        raise GoSourcePlanError("runtime.cmpstring declaration/assembly absent from locked plan")
    binding,_=source_cmpstring_binding(plan.original_files[COMPARE_SOURCE],plan.original_files[COMPARE_ASSEMBLY],target=plan.target)
    return {CMPSTRING_DECLARATION:binding}


def locked_cmpstring_package(program, original, assembly, *, target):
    """Select only the two actual original AST functions for finite execution.

    The untouched full package continues through strict source-instance
    analysis separately: no rewrite or assertion of full bytealg support.
    """
    checked, alias, wrapper=locked_cmpstring_declarations(original,assembly,target=target)
    if program.token.text!=checked.token.text:
        raise GoSourcePlanError("runtime.cmpstring ordinary source package differs")
    return Program(checked.token,[wrapper,alias],checked.constants,
                   imports=checked.imports,variables=checked.variables,types=checked.types,linknames=checked.linknames)


def compile_locked_cmpstring_component(bytealg, assembly, strings, main_units, *, target=CMPSTRING_TARGET):
    """Ordinary typed/owned program with the real two upstream wrapper files.

    The explicit finite selection is not a substitute package for an arbitrary
    graph. Main must use normal source typing and lifetime checking, and the
    full original graph remains separately subject to its strict gate.
    """
    from pcc.frontends.go.packages import compile_packages
    if type(strings) is not bytes or sha256(strings).hexdigest()!=STRINGS_COMPARE_SHA256:
        raise GoSourcePlanError("strings.Compare requires the exact original wrapper source")
    locked_cmpstring_declarations(bytealg,assembly,target=target)
    return compile_packages({"main":tuple(main_units),
        BYTEALG_PACKAGE:((COMPARE_SOURCE,bytealg.decode()),),
        "strings":((STRINGS_COMPARE_SOURCE,strings.decode()),)},
        main_package="main",target_triple=target,cmpstring_assembly=assembly)
