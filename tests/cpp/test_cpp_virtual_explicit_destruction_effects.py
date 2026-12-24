"""N4659 [class.dtor]/14: unqualified explicit destruction stays virtual."""
import re
import signal
import struct

import pytest

from tests.cpp.non_deleting_lifetime import X86_D0_TRIPWIRE, d0_tripwire_objects
from tests.cpp.owned_execution import (
    Execution, assert_exact, compile_host_cpp, run_executable, write_host_executable,
)
from tests.cpp.test_cpp_placement_new import compile_reference_with_new

PREFIX = "using size_type=unsigned long;void* operator new(size_type,void*) noexcept;"
SUFFIX = (
    "struct Child:Base{Child(int*p):Base(p){} ~Child(){*total=*total*10+4;}};"
    "void dispose(Base* p){p->~Base();}"
    "int cpp_test_entry(){long long raw[16];int result=0;"
    "Base*p=new(raw)Child(&result);dispose(p);return result;}"
)
EXPECTED = Execution(42, struct.pack("<i", 42), b"")


def assert_both(tmp_path, units):
    """Both compilers build the program and it does what the standard says."""
    reference = compile_reference_with_new(units, tmp_path / "reference")
    binary = tmp_path / "owned"
    write_host_executable(compile_host_cpp(units), binary)
    assert_exact(run_executable(reference), EXPECTED)
    assert_exact(run_executable(binary), EXPECTED)


def source_for(base_body, exception_specification=""):
    return (PREFIX + "void mark(int*p){*p=*p*10+2;}"
            "struct Base{Base(int*p):total(p){} int* total; virtual ~Base()"
            + exception_specification + "{" + base_body + "}};" + SUFFIX)


@pytest.mark.integration
@pytest.mark.pcc_gate(platforms=("linux",), machines=("x86_64", "amd64"))
def test_virtual_explicit_destructor_executes_final_overrider(tmp_path):
    units = (("closed.cpp", source_for("*total=*total*10+2;")),)
    binary = tmp_path / "owned"
    write_host_executable(compile_host_cpp(units, owned_support_assembly=(X86_D0_TRIPWIRE,)), binary)
    reference = compile_reference_with_new(units, tmp_path / "reference")
    assert_exact(run_executable(binary), EXPECTED)
    assert_exact(run_executable(reference), EXPECTED)


@pytest.mark.integration
@pytest.mark.pcc_gate(platforms=("linux",), machines=("x86_64", "amd64"))
def test_virtual_explicit_destructor_with_an_external_call_executes(tmp_path):
    units = (("helper.cpp", source_for("mark(total);")),)
    reference = compile_reference_with_new(units, tmp_path / "reference")
    binary = tmp_path / "owned"
    write_host_executable(compile_host_cpp(units, owned_support_assembly=(X86_D0_TRIPWIRE,)), binary)
    assert_exact(run_executable(reference), EXPECTED)
    assert_exact(run_executable(binary), EXPECTED)


@pytest.mark.integration
@pytest.mark.pcc_gate(platforms=("linux",), machines=("x86_64", "amd64"))
def test_potentially_throwing_virtual_destructor_with_an_unknown_call_executes(tmp_path):
    source = source_for("mark(total);", "noexcept(false)")
    assert_both(tmp_path, (("helper.cpp", source),))


def source_for_internal_helper(specifier, effect, exception_specification=""):
    return (
        PREFIX + effect
        + "struct Object{Object(int*p):total(p){} int* total; "
        + specifier + " ~Object()" + exception_specification + "{mark(total);}};"
        + "int cpp_test_entry(){long long raw[16];int result=1;"
          "Object*p=new(raw)Object(&result);p->~Object();return result;}"
    )


@pytest.mark.integration
@pytest.mark.parametrize("specifier", ("", "virtual"))
@pytest.mark.parametrize("exception_specification", ("", "noexcept(false)"))
@pytest.mark.pcc_gate(platforms=("linux",), machines=("x86_64", "amd64"))
def test_explicit_destructor_executes_an_internal_leaf_call(tmp_path, specifier, exception_specification):
    source = source_for_internal_helper(
        specifier, "static inline void mark(int*p){*p=42;}", exception_specification)
    if specifier:
        declaration = "~Object()" + exception_specification
        source = source.replace(declaration + "{", declaration + " final {")
    units = (("internal.cpp", source),)
    binary = tmp_path / "owned"
    support = (X86_D0_TRIPWIRE,) if specifier == "virtual" and not exception_specification else ()
    write_host_executable(compile_host_cpp(units, owned_support_assembly=support), binary)
    reference = compile_reference_with_new(units, tmp_path / "reference")
    assert_exact(run_executable(binary), EXPECTED)
    assert_exact(run_executable(reference), EXPECTED)


INTERNAL_HELPERS = (
    ("", "void later(int*);static inline void mark(int*p){later(p);}",
     (("later.cpp", "void later(int*p){*p=42;}"),)),
    ("virtual", "static inline void mark(int*p){*p=42;}", ()),
)


@pytest.mark.integration
@pytest.mark.parametrize(("specifier", "effect", "extra"), INTERNAL_HELPERS)
@pytest.mark.pcc_gate(platforms=("linux",), machines=("x86_64", "amd64"))
def test_nonthrowing_explicit_destructor_allows_external_callees_and_open_overrides(tmp_path, specifier, effect, extra):
    units = (("internal.cpp", source_for_internal_helper(specifier, effect)),) + extra
    binary = tmp_path / "owned"
    support = (X86_D0_TRIPWIRE,) if specifier == "virtual" else ()
    write_host_executable(compile_host_cpp(units, owned_support_assembly=support), binary)
    reference = compile_reference_with_new(units, tmp_path / "reference")
    assert_exact(run_executable(binary), EXPECTED)
    assert_exact(run_executable(reference), EXPECTED)


@pytest.mark.integration
@pytest.mark.parametrize(("specifier", "effect", "extra"), INTERNAL_HELPERS)
@pytest.mark.pcc_gate(platforms=("linux",), machines=("x86_64", "amd64"))
def test_potentially_throwing_explicit_destructor_with_unknown_callees_executes(tmp_path, specifier, effect, extra):
    assert_both(tmp_path, (("unknown.cpp", source_for_internal_helper(specifier, effect, "noexcept(false)")),) + extra)


def late_member_header(exception_specification=""):
    return PREFIX + "struct O{O(int*p):out(p){} int*out;~O()" + exception_specification + ";void cleanup();};"


def late_member_source(member_body, exception_specification=""):
    return (
        late_member_header(exception_specification)
        + "O::~O()" + exception_specification + "{cleanup();} void dispose(O*p){p->~O();}"
        + member_body +
        "int cpp_test_entry(){long long raw[16];int result=1;"
        "O*p=new(raw)O(&result);dispose(p);return result;}"
    )


@pytest.mark.integration
@pytest.mark.parametrize("exception_specification", ("", "noexcept(false)"))
@pytest.mark.pcc_gate(platforms=("linux",), machines=("x86_64", "amd64"))
def test_late_nonvirtual_member_leaf_effect_has_a_real_definition(tmp_path, exception_specification):
    # Both the destructor definition and its call precede the helper definition.
    source = late_member_source("void O::cleanup(){*out=42;}", exception_specification)
    units = (("late-member.cpp", source),)
    reference = compile_reference_with_new(units, tmp_path / "reference")
    binary = tmp_path / "owned"
    write_host_executable(compile_host_cpp(units), binary)
    assert_exact(run_executable(reference), EXPECTED)
    assert_exact(run_executable(binary), EXPECTED)


LATE_MEMBERS = (
    ("", late_member_header() + "void O::cleanup(){*out=42;}"),
    ("void unknown(int*);void O::cleanup(){unknown(out);}", "void unknown(int*p){*p=42;}"),
)


@pytest.mark.integration
@pytest.mark.parametrize("body,extra", LATE_MEMBERS)
@pytest.mark.pcc_gate(platforms=("linux",), machines=("x86_64", "amd64"))
def test_nonthrowing_d1_member_effects_can_resolve_across_translation_units(tmp_path, body, extra):
    units = (("destructor.cpp", late_member_source(body)), ("extra.cpp", extra))
    binary = tmp_path / "owned"
    write_host_executable(compile_host_cpp(units), binary)
    reference = compile_reference_with_new(units, tmp_path / "reference")
    assert_exact(run_executable(binary), EXPECTED)
    assert_exact(run_executable(reference), EXPECTED)


@pytest.mark.integration
@pytest.mark.parametrize("body,extra", LATE_MEMBERS)
@pytest.mark.pcc_gate(platforms=("linux",), machines=("x86_64", "amd64"))
def test_potentially_throwing_member_effects_can_resolve_across_translation_units(tmp_path, body, extra):
    extra = extra.replace(late_member_header(), late_member_header("noexcept(false)"))
    assert_both(tmp_path, (("destructor.cpp", late_member_source(body, "noexcept(false)")), ("extra.cpp", extra)))


def recursive_member_header(exception_specification=""):
    return (PREFIX + "struct O{O(int*p):out(p){} int*out;~O()" + exception_specification
            + ";void left(int n);void right(int n);};")


def recursive_member_source(body, exception_specification=""):
    return (
        recursive_member_header(exception_specification)
        + "O::~O()" + exception_specification + "{left(2);} void dispose(O*p){p->~O();}"
        + body
        + "int cpp_test_entry(){long long raw[16];int result=0;"
          "O*p=new(raw)O(&result);dispose(p);return result;}"
    )


@pytest.mark.integration
@pytest.mark.parametrize("members", [
    "void O::left(int n){if(n>0)left(n-1);else *out=42;}",
    "void O::left(int n){if(n>0)right(n-1);else *out=42;}"
    "void O::right(int n){left(n);}",
], ids=("self", "mutual"))
@pytest.mark.parametrize("exception_specification", ("", "noexcept(false)"))
@pytest.mark.pcc_gate(platforms=("linux",), machines=("x86_64", "amd64"))
def test_recursive_direct_member_component_matches_cpp17(tmp_path, members, exception_specification):
    units = (("recursive.cpp", recursive_member_source(members, exception_specification)),)
    binary = tmp_path / "owned"
    write_host_executable(compile_host_cpp(units), binary)
    reference = compile_reference_with_new(units, tmp_path / "reference")
    assert_exact(run_executable(binary), EXPECTED)
    assert_exact(run_executable(reference), EXPECTED)


RECURSIVE_MEMBERS = (
    ("void O::left(int n){if(n>0)left(n-1);else right(n);}",
     recursive_member_header() + "void O::right(int n){*out=42+n;}"),
    ("void unknown(int*);void O::left(int n){if(n>0)left(n-1);else unknown(out);}",
     "void unknown(int*p){*p=42;}"),
)


@pytest.mark.integration
@pytest.mark.parametrize("members,extra", RECURSIVE_MEMBERS)
@pytest.mark.pcc_gate(platforms=("linux",), machines=("x86_64", "amd64"))
def test_nonthrowing_recursive_member_component_can_resolve_outgoing_edges(tmp_path, members, extra):
    units = (("recursion.cpp", recursive_member_source(members)), ("extra.cpp", extra))
    binary = tmp_path / "owned"
    write_host_executable(compile_host_cpp(units), binary)
    reference = compile_reference_with_new(units, tmp_path / "reference")
    assert_exact(run_executable(binary), EXPECTED)
    assert_exact(run_executable(reference), EXPECTED)


@pytest.mark.integration
@pytest.mark.parametrize("members,extra", RECURSIVE_MEMBERS)
@pytest.mark.pcc_gate(platforms=("linux",), machines=("x86_64", "amd64"))
def test_potentially_throwing_recursive_members_can_resolve_outgoing_edges(tmp_path, members, extra):
    extra = extra.replace(recursive_member_header(), recursive_member_header("noexcept(false)"))
    assert_both(tmp_path, (("recursion.cpp", recursive_member_source(members, "noexcept(false)")), ("extra.cpp", extra)))


@pytest.mark.integration
@pytest.mark.pcc_gate(platforms=("linux",), machines=("x86_64", "amd64"))
def test_open_virtual_explicit_destructor_can_select_override_in_another_tu(tmp_path):
    header = PREFIX + (
        "struct Base{Base(int*p):out(p){}int*out;virtual ~Base();};"
        "void destroy(Base*p);"
    )
    units = (
        ("destroy.cpp", header + "Base::~Base(){*out=*out*10+2;}"
                                  "void destroy(Base*p){p->~Base();}"),
        ("caller.cpp", header + "struct Child:Base{Child(int*p):Base(p){}"
                                 "~Child(){*out=*out*10+4;}};"
                                 "int cpp_test_entry(){long long storage[16];int result=0;"
                                 "Base*p=new(storage)Child(&result);destroy(p);return result;}"),
    )
    binary = tmp_path / "owned"
    write_host_executable(compile_host_cpp(units, owned_support_assembly=(X86_D0_TRIPWIRE,)), binary)
    reference = compile_reference_with_new(units, tmp_path / "reference")
    assert_exact(run_executable(binary), EXPECTED)
    assert_exact(run_executable(reference), EXPECTED)


@pytest.mark.parametrize("target,trap", (
    ("x86_64-unknown-linux-gnu", bytes.fromhex("0f0b")),
    ("aarch64-unknown-linux-gnu", bytes.fromhex("000020d4")),
))
def test_non_deleting_d0_tripwire_has_one_target_trap(target, trap):
    from pcc.backend.elf_x86_64 import EM_AARCH64, EM_X86_64, STB_GLOBAL, parse_relocatable

    payload, = d0_tripwire_objects(target)
    obj = parse_relocatable(payload)
    assert obj.machine == (EM_X86_64 if target.startswith("x86_64") else EM_AARCH64)
    symbol, = [item for item in obj.symbols if item.name and item.binding == STB_GLOBAL]
    assert symbol.name == "_ZdlPvm" and symbol.section_index != 0
    assert not any(item.name and item.section_index == 0 for item in obj.symbols)
    assert obj.sections[symbol.section_index - 1].data == trap


@pytest.mark.integration
@pytest.mark.pcc_gate(platforms=("linux",), machines=("x86_64", "amd64"))
def test_placement_d0_tripwire_fails_on_actual_virtual_deleting_slot(tmp_path):
    # A diagnostic ABI observer deliberately takes the D0 vtable slot of the
    # same placement object, not the valid explicit D1 lifetime operation.
    # It must never turn attempted deallocation into a successful no-op.
    source = source_for("*total=*total*10+2;")
    old = "void dispose(Base* p){p->~Base();}"
    assert source.count(old) == 1
    source = source.replace(old,
        'extern "C" void pcc_test_force_d0(Base*);'
        'void dispose(Base* p){pcc_test_force_d0(p);}')
    observer = (
        ".intel_syntax noprefix\n.text\n.globl pcc_test_force_d0\n"
        "pcc_test_force_d0:\n  mov rax, QWORD PTR [rdi]\n"
        "  mov rax, QWORD PTR [rax+8]\n"
        "  sub rsp, 8\n  call rax\n  add rsp, 8\n  ret\n"
    )
    artifact = compile_host_cpp((("force_d0.cpp", source),),
        owned_support_assembly=(X86_D0_TRIPWIRE, observer))
    ir = artifact.ir[0]
    table, = [line for line in ir.splitlines()
              if line.startswith("@") and "vtable_object_" in line
              and "class_5Child = internal global" in line]
    deleting = re.search(r"ptr @_ZN5ChildD1Ev, ptr @([^ }]+)", table)
    assert deleting is not None
    body = ir.split("define internal void @" + deleting.group(1) + "(", 1)[1].split("\n}", 1)[0]
    assert "@_ZN5ChildD1Ev(" in body and "@_ZdlPvm(" in body
    binary = tmp_path / "intentional-d0"
    write_host_executable(artifact, binary)
    assert_exact(run_executable(binary), Execution(-signal.SIGILL, b"", b""))
