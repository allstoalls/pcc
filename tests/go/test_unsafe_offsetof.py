"""Compiler-owned constant field layout (the rest of unsafe: test_unsafe_operations)."""
import os
import pytest

from pcc.frontends.go import GoDiagnostic, UnsupportedGo, compile_go, compile_go_packages
from tests.go.owned_execution import (
    Execution, compile_owned, compile_reference, run, write_artifact,
)
from tests.go.test_execution import forbid_external_compiler

SOURCE = """
package main
import layout "unsafe"
type Pad struct{ _ [64]byte }
type R struct{ _ Pad; Flag bool; Word uint64; Tail uint16 }
var touched int
var r R
func effect() R { touched=7; return R{} }
const offsetFlag uintptr = layout.Offsetof(r.Flag)
func main(){
    const offsetWord uintptr = layout.Offsetof(effect().Word)
    if offsetFlag != 64 || offsetWord != 72 || layout.Offsetof(R{}.Tail) != 80 || touched != 0 {
        panic("wrong offset or operand evaluated")
    }
}
"""


@pytest.mark.parametrize("field,code", (
    ("[]int", "slice-storage"), ("func(int) bool", "function-values"),
    ("*byte", "pointer-storage"), ("[3]*int", "pointer-storage"),
))
def test_layout_queries_do_not_open_runtime_record_storage(field, code):
    """Go unsafe.Sizeof includes the field descriptor, never its referent."""
    prefix = 'package main\nimport "unsafe"\ntype Packet struct { Data ' + field + ' }\n'
    compile_go(prefix + 'func main() { println(unsafe.Sizeof(Packet{})) }')
    for use in ('var p Packet; _=p', 'var rows [2]Packet; _=rows', '_=Packet{}'):
        with pytest.raises(UnsupportedGo) as error:
            compile_go(prefix + 'func main() { println(unsafe.Sizeof(Packet{})); ' + use + ' }')
        assert error.value.code == "go.unsupported." + code


@pytest.mark.parametrize("use", (
    "var stored Record", "func f(v Table) {}", "func f() Record { for {} }",
    "func f(){ var v Record; _ = v }", "func f(){ _ = Table{} }",
    "func f(){ var p *Table; _ = p }", "func f(){ var a [0]unsafe.Pointer; _ = a }",
    "var h struct { _ unsafe.Pointer; N int }", "var s struct { _ *byte; N int }",
))
def test_pointer_array_layout_does_not_admit_storage(use):
    """Go size and alignment guarantees. A layout query allocates no backing array."""
    prefix = ('package main\nimport "unsafe"\ntype Table [2]unsafe.Pointer\n'
              'type Record struct { N uint32; T Table }\n')
    main = "func main() { println(unsafe.Sizeof(Record{})) }\n"
    compile_go(prefix + main)
    with pytest.raises(UnsupportedGo) as error:
        compile_go(prefix + use + "\n" + main)
    assert error.value.code == "go.unsupported.pointer-storage"


@pytest.mark.parametrize("target", ("x86_64-unknown-linux-gnu", "aarch64-unknown-linux-gnu", "arm64-apple-darwin"))
def test_non_evaluated_field_layout_is_a_constant(target, monkeypatch):
    forbid_external_compiler(monkeypatch)
    module = compile_go(SOURCE, "offset.go", target_triple=target)
    text = str(module)
    # The function remains declared, but its side effect must not be invoked.
    from pcc.frontends.go import function_symbol
    assert ("call" not in "\n".join(line for line in text.splitlines()
            if function_symbol("effect") in line))
    assert "unsafe" not in text


@pytest.mark.integration
@pytest.mark.pcc_gate(platforms=("linux",), machines=("x86_64", "amd64"))
def test_offsetof_native_layout_and_operand_not_evaluated(tmp_path, monkeypatch):
    with monkeypatch.context() as denied:
        forbid_external_compiler(denied)
        artifact = compile_owned((("offset.go", SOURCE),))
    binary = tmp_path / "owned"
    write_artifact(artifact, binary)
    assert run(binary) == Execution(0, b"", b"")


@pytest.mark.integration
@pytest.mark.pcc_gate(env="PCC_GO_REFERENCE")
@pytest.mark.xdist_group(name="go-reference")
def test_same_original_reference_layout_and_no_evaluation(tmp_path):
    original = (("offset.go", SOURCE),)
    binary = compile_reference(original, tmp_path / "reference",
                               compiler=os.environ["PCC_GO_REFERENCE"],
                               cache=os.environ["PCC_GO_REFERENCE_CACHE"])
    assert run(binary) == Execution(0, b"", b"")


def test_imported_record_uses_ordinary_visibility_and_layout():
    units = {
        "main": [("main.go", 'package main;import "unsafe";import "sample";'
                              'const C uintptr=unsafe.Offsetof(sample.R.Flag);func main(){if C!=8{panic("layout")}}')],
        "sample": [("r.go", "package sample;var R struct{hidden uint64;Flag bool}")],
    }
    assert str(compile_go_packages(units))
    units["main"][0] = ("main.go", units["main"][0][1].replace("R.Flag", "R.hidden"))
    with pytest.raises(GoDiagnostic, match="unexported struct field"):
        compile_go_packages(units)


@pytest.mark.parametrize("declarations,body", (
    ("type Zero struct{X uint64;Z [0]byte};", "_=unsafe.Offsetof(Zero{}.X)"),
    ("type Embedded struct{R};", "_=unsafe.Offsetof(Embedded{}.X)"),
))
def test_unowned_layouts_remain_closed(declarations, body, monkeypatch):
    from pcc.frontends.go.lowering import Lowerer
    monkeypatch.setattr(Lowerer, "lower", lambda *_: pytest.fail("unsafe frontier reached IR"))
    source = ('package main;import "unsafe";type R struct{X uint64};'
              'var r R;'+declarations+'func main(){'+body+'}')
    with pytest.raises(UnsupportedGo, match="ends in a zero-sized field|embedded"):
        compile_go(source)


@pytest.mark.parametrize("body,value", (
    # A selector through a pointer names the same field and reads no memory.
    ("var p *R; const n=unsafe.Offsetof(p.Y)", 8),
    ("const n=unsafe.Offsetof(r.X)+unsafe.Sizeof(r)", 16),
    ("_=unsafe.Pointer(nil); const n=unsafe.Offsetof(r.Y)", 8),
))
def test_formerly_closed_members_have_exact_values(body, value):
    source = ('package main;import "unsafe";type R struct{X uint64;Y int8};var r R;'
              'func main(){'+body+';var fits [n]int8;_=fits[NUMBER]}')
    assert str(compile_go(source.replace("NUMBER", str(value-1))))
    with pytest.raises(GoDiagnostic, match="out of range|out of bounds"):
        compile_go(source.replace("NUMBER", str(value)))


def test_a_layout_function_is_only_a_call():
    with pytest.raises(GoDiagnostic, match="must be called") as failure:
        compile_go('package main;import "unsafe";type R struct{X uint64};var r R;'
                   'func main(){_=unsafe.Offsetof(r.X);_=unsafe.Offsetof}')
    assert not isinstance(failure.value, UnsupportedGo)


@pytest.mark.parametrize("body", ("_=unsafe.Offsetof(7)", "_=unsafe.Offsetof(r.Unknown)"))
def test_invalid_field_selection_is_not_a_constant(body):
    with pytest.raises(GoDiagnostic, match="field"):
        compile_go('package main;import "unsafe";var r struct{X int};func main(){'+body+'}')


def test_the_unsafe_import_is_never_an_empty_package():
    assert str(compile_go('package main\nimport "unsafe"\nfunc main(){_=unsafe.Sizeof(0)}\n', "size.go"))
    with pytest.raises(GoDiagnostic, match="undefined: unsafe.Missing") as failure:
        compile_go('package main\nimport "unsafe"\nfunc main(){_=unsafe.Missing(0)}\n', "size.go")
    assert (failure.value.filename, failure.value.line, failure.value.column) == ("size.go", 3, 22)


def test_unowned_unsafe_member_does_not_mask_an_earlier_blocker(monkeypatch):
    # The package's declarations are checked before f's signature, so the blank
    # package variable is the first unsupported construct.
    from pcc.frontends.go.lowering import Lowerer
    monkeypatch.setattr(Lowerer, "lower", lambda *_: pytest.fail("unsafe frontier reached IR"))
    source = 'package main\nimport "unsafe"\nvar _ = 1\nfunc f() unsafe.Pointer {return nil}\nfunc main(){}\n'
    with pytest.raises(UnsupportedGo) as failure:
        compile_go(source, "blank.go")
    assert failure.value.code == "go.unsupported.blank-package-variables"
    assert (failure.value.filename, failure.value.line, failure.value.column) == ("blank.go", 3, 5)


@pytest.mark.parametrize("declaration", (
    "func f(p unsafe.Pointer){}",
    "type P unsafe.Pointer",
    "var g = unsafe.Sizeof(0)",
))
def test_declarations_use_unsafe_members(declaration):
    # Without the use, the same import is an error.
    source = 'package main\nimport "unsafe"\n' + declaration + '\nfunc main(){}\n'
    assert str(compile_go(source, "use.go"))
    with pytest.raises(GoDiagnostic, match="imported and not used"):
        compile_go(source.replace(declaration, ""), "use.go")


def test_an_unsafe_pointer_result_reports_its_own_gap(monkeypatch):
    from pcc.frontends.go.lowering import Lowerer
    monkeypatch.setattr(Lowerer, "lower", lambda *_: pytest.fail("unsafe frontier reached IR"))
    with pytest.raises(UnsupportedGo) as failure:
        compile_go('package main\nimport "unsafe"\nfunc f()(n unsafe.Pointer){return}\nfunc main(){}\n', "use.go")
    assert failure.value.code == "go.unsupported.pointer-signatures"
    assert (failure.value.filename, failure.value.line, failure.value.column) == ("use.go", 3, 6)


def test_shadowed_import_cannot_be_used_by_intrinsic_binding():
    with pytest.raises(GoDiagnostic, match="shadowed|no method|imported and not used"):
        compile_go('package main;import "unsafe";var r struct{X int};'
                   'func main(){unsafe:=1;_=unsafe.Offsetof(r.X)}')



@pytest.mark.integration
@pytest.mark.pcc_gate(env="PCC_GO_MATH_BITS_SOURCE_ROOT")
def test_original_bytealg_component_constants_before_next_frontier(monkeypatch):
    """All original bytealg.go bytes, original CPU package and real owned CPU
    source bindings. Observe sema only: the finite union checks must retain
    the distinct native MakeNoZero obligation until its actual binding is supplied.
    """
    from scripts import ci_go_math_bits_project as project, go_std_closure
    from pcc.frontends.go.native_cpu import cpu_bindings_from_plan
    from pcc.frontends.go.native_bytealg import bytealg_bindings_from_plan
    from pcc.frontends.go.packages import SourceInstance, analyze_source_instances
    from pcc.frontends.go.sema import Analyzer
    from pcc.frontends.go.slice_proof import BoundedByteCallerRequest, StaticOptionCatalogRequest
    from pcc.frontends.go.source_plan import load_go_source_plan
    raw, digest = go_std_closure.load_linux_normal_plan(project.FIXTURE)
    plan = load_go_source_plan(os.environ[project.SOURCE_ROOT_ENV], raw, expected_sha256=digest)
    cpu = plan.units("internal/cpu")
    assert project.internal_cpu_scalar_slice_proof_request(cpu)
    original_name = "src/internal/bytealg/bytealg.go"
    original = plan.original_files[original_name]
    import hashlib
    assert hashlib.sha256(original).hexdigest() == "909eb739257ce166c6bbb67358978d8c63461068ef2f717677189287406def6c"
    instances = {
        "main": SourceInstance("main", (("m.go", 'package main;import _ "internal/bytealg";func main(){}'),),
                                {"internal/bytealg": "internal/bytealg"}),
        "internal/bytealg": SourceInstance("internal/bytealg", ((original_name, original.decode()),),
                                           {"internal/cpu": "internal/cpu", "unsafe": "unsafe"}),
        "internal/cpu": SourceInstance("internal/cpu", cpu, {"unsafe": "unsafe"},
                                       cpu_bindings_from_plan(plan),
                                       static_option_catalogs=(StaticOptionCatalogRequest("options", "doinit", "getGOAMD64level"),),
                                       bounded_byte_callers=(BoundedByteCallerRequest("Name", "data"),),
                                       prove_scalar_slice_owners=True),
        "unsafe": SourceInstance("unsafe", (), {}),
    }
    observed = {}
    resolve = Analyzer.resolve_constant
    def observe(self, symbol):
        resolve(self, symbol)
        if self.package_path == "internal/bytealg" and symbol.token.text.startswith("offset"):
            observed[symbol.token.text] = (symbol.type, symbol.constant)
    monkeypatch.setattr(Analyzer, "resolve_constant", observe)
    with pytest.raises(UnsupportedGo) as frontier:
        analyze_source_instances(instances, main_instance="main", target_triple=plan.target)
    assert frontier.value.code == "go.unsupported.external-function-owner", str(frontier.value)
    assert (frontier.value.filename, frontier.value.line, frontier.value.column) == (
        original_name, 123, 6)
    assert observed == {name: ("uintptr", value) for name, value in {
        "offsetPPC64HasPOWER9": 67, "offsetRISCV64HasV": 65,
        "offsetLOONG64HasLSX": 64, "offsetLOONG64HasLASX": 65,
        "offsetS390xHasVX": 80, "offsetX86HasSSE42": 97,
        "offsetX86HasAVX2": 68, "offsetX86HasPOPCNT": 91,
    }.items()}

    # The exact original declaration now has an actual separately generated
    # owned object and explicit managed result ABI. Admit that original file
    # only with the checked binding; the full selected assembly/slice package
    # is still independently subject to its own real source frontier.
    byte_owner = bytealg_bindings_from_plan(plan)
    instances["internal/bytealg"] = SourceInstance(
        "internal/bytealg", ((original_name, original.decode()),),
        {"internal/cpu": "internal/cpu", "unsafe": "unsafe"}, byte_owner,
    )
    analyzed_bytealg = analyze_source_instances(instances, main_instance="main", target_triple=plan.target)
    assert "internal/bytealg" in analyzed_bytealg
    instances["internal/bytealg"] = SourceInstance(
        "internal/bytealg", plan.units("internal/bytealg"),
        {"internal/cpu": "internal/cpu", "unsafe": "unsafe"}, byte_owner,
    )
    with pytest.raises(UnsupportedGo) as whole:
        analyze_source_instances(instances, main_instance="main", target_triple=plan.target)
    assert whole.value.code == "go.unsupported.external-function-owner", str(whole.value)
    assert (whole.value.filename, whole.value.line, whole.value.column) == (
        "src/internal/bytealg/compare_native.go", 12, 6), str(whole.value)

    # Keep the prior real unbound Compare negative above; supply the exact
    # additional original declaration/assembly and actual owned body now.
    from pcc.frontends.go.native_byte_compare import (COMPARE_ASSEMBLY, COMPARE_SOURCE, compare_binding_from_plan)
    compare_owner = compare_binding_from_plan(plan)
    instances["internal/bytealg"] = SourceInstance(
        "internal/bytealg", plan.units("internal/bytealg"),
        {"internal/cpu": "internal/cpu", "unsafe": "unsafe"}, byte_owner | compare_owner,
        native_assembly=plan.original_files[COMPARE_ASSEMBLY],
    )
    with pytest.raises(UnsupportedGo) as next_frontier:
        analyze_source_instances(instances, main_instance="main", target_triple=plan.target)
    assert (next_frontier.value.filename,next_frontier.value.line,next_frontier.value.column) == (
        COMPARE_SOURCE,23,6), str(next_frontier.value)
    assert next_frontier.value.code == "go.unsupported.external-function-owner", str(next_frontier.value)

    from pcc.frontends.go.native_cmpstring import cmpstring_binding_from_plan
    cmpstring_owner = cmpstring_binding_from_plan(plan)
    instances["internal/bytealg"] = SourceInstance(
        "internal/bytealg", plan.units("internal/bytealg"),
        {"internal/cpu": "internal/cpu", "unsafe": "unsafe"}, byte_owner | compare_owner | cmpstring_owner,
        native_assembly=plan.original_files[COMPARE_ASSEMBLY],
    )
    with pytest.raises(UnsupportedGo) as after_cmpstring:
        analyze_source_instances(instances, main_instance="main",target_triple=plan.target)
    assert (after_cmpstring.value.filename, after_cmpstring.value.line, after_cmpstring.value.column) == (
        "src/internal/bytealg/count_native.go", 10, 6), str(after_cmpstring.value)
    assert after_cmpstring.value.code == "go.unsupported.external-function-owner", str(after_cmpstring.value)

    from pcc.frontends.go.native_byte_count import COUNT_ASSEMBLY, count_bindings_from_plan
    count_owners = count_bindings_from_plan(plan)
    instances["internal/bytealg"] = SourceInstance(
        "internal/bytealg", plan.units("internal/bytealg"),
        {"internal/cpu": "internal/cpu", "unsafe": "unsafe"},
        byte_owner | compare_owner | cmpstring_owner | count_owners,
        native_assembly=plan.original_files[COMPARE_ASSEMBLY],
        native_count_assembly=plan.original_files[COUNT_ASSEMBLY],
    )
    with pytest.raises(UnsupportedGo) as after_count:
        analyze_source_instances(instances, main_instance="main", target_triple=plan.target)
    # Both bodyless owners and the exact ordinary read-only Count fallback
    # now have their source-bound contracts. Do not qualify arbitrary slices.
    # The exact ordinary Equal body now has its checked full-byte fusion;
    # the next external owner remains a strict separate unsupported obligation.
    assert (after_count.value.filename, after_count.value.line, after_count.value.column) == (
        "src/internal/bytealg/equal_native.go", 18, 6), str(after_count.value)
    assert after_count.value.code == "go.unsupported.external-function-owner", str(after_count.value)

    # The untouched upstream package that declares the unsafe.Pointer headers
    # passes: it declares the records and stores none of them.
    unsafe_name = "src/internal/unsafeheader/unsafeheader.go"
    unsafe_original = plan.original_files[unsafe_name]
    assert hashlib.sha256(unsafe_original).hexdigest() == "aeb2bf9d6c18b361ef4d2830dd63675960268432a4c5dd6131a374d654094da4"
    unsafe_instances = {
        "main": SourceInstance("main", (("m.go", 'package main;import _ "internal/unsafeheader";func main(){}'),),
                                {"internal/unsafeheader": "internal/unsafeheader"}),
        "internal/unsafeheader": SourceInstance("internal/unsafeheader", ((unsafe_name, unsafe_original.decode()),),
                                                 {"unsafe": "unsafe"}),
        "unsafe": SourceInstance("unsafe", (), {}),
    }
    analyzed = analyze_source_instances(unsafe_instances, main_instance="main", target_triple=plan.target)
    assert {"main", "internal/unsafeheader"} <= set(analyzed)
    # Storing one of them would keep a reference the frontend cannot track.
    unsafe_instances["main"] = SourceInstance("main", (("m.go",
        'package main;import h "internal/unsafeheader";func main(){var s h.Slice;_=s}'),),
        {"internal/unsafeheader": "internal/unsafeheader"})
    with pytest.raises(UnsupportedGo) as stored:
        analyze_source_instances(unsafe_instances, main_instance="main", target_triple=plan.target)
    assert stored.value.code == "go.unsupported.pointer-storage"
