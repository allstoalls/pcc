"""Non-constant and array static final fields as class-initialization steps.

JLS21 4.12.4, 8.3.1.2, 8.3.2, 8.3.3, 12.4.1 and 12.4.2:
https://docs.oracle.com/javase/specs/jls/se21/html/jls-4.html#jls-4.12.4
https://docs.oracle.com/javase/specs/jls/se21/html/jls-8.html#jls-8.3.3
https://docs.oracle.com/javase/specs/jls/se21/html/jls-12.html#jls-12.4.2
A static final primitive field with a constant initializer is a constant
variable and folds; every other initialized static final field, including
each primitive-array field, runs in textual order during class
initialization and is never folded. The class model checks these sources;
it emits nothing. Commons Numbers Primes' `SmallPrimes.PRIMES` and
`PRIMES_LAST` (projects/commons-numbers-1.2, Apache-2.0) have this shape;
the sources below are independently authored originals.
"""
import os
from pathlib import Path

import pytest

from pcc.frontends.java import JavaError, UnsupportedJava, analyze_class_sources, compile_source
from pcc.frontends.java.source_class_initialization import (
    CLASS_INITIALIZATION_REQUIREMENTS,
    ClassInitializationObligation,
    StaticFieldSlot,
)
from pcc.frontends.java.source_types import ArrayType
from tests.java.test_source_array_model import check_originals_reference
from tests.java.test_source_frontend import forbid_bytecode_or_external_owner
from tests.java.static_domain import static_source


def original(members, body="return 42;"):
    return "class ArrayExample{" + members + "static int run(){" + body + "}}"


PROGRAMS = [
    ("static-array-initializer", original("static final int[] PRIMES={2,3,5,7};",
                                          "return PRIMES[0]+PRIMES[3]*5+PRIMES.length+1;")),
    ("last-component", original("static final int[] PRIMES={2,3,5,7,11,13,17,19,23,29,31,37,41};"
                                "static final int LAST=PRIMES[PRIMES.length-1];", "return LAST+1;")),
    ("textual-order", original("static final int A=f();static final int[] B={A,A+1};static int f(){return 20;}",
                               "return B[0]+B[1]+1;")),
    ("constant-still-folds", original("static final int K=6*7;static final int[] V={K};",
                                      "switch(42){case K:return V[0];default:return 0;}")),
    ("enhanced-for-over-static-array", original("static final int[] V={7,14,21};",
                                                "int s=0;for(final int p:V){s+=p;}return s;")),
    ("components-stay-mutable", original("static final int[] V={41};", "V[0]++;return V[0];")),
    ("creation-expression", original("static final int[] V=new int[]{40,2};", "return V[0]+V[1];")),
    ("declarator-brackets", original("static final int V[]={42},W=V[0];", "return W;")),
    ("qualified-read", original("static final int[] V={42};", "return ArrayExample.V[0];")),
]

INVALID = [
    ("forward-reference", original("static final int[] A=B;static final int[] B={42};"), "illegal forward"),
    ("component-type", original("static final int[] A={1,true};"), "integer value required"),
    ("array-type", original("static final long[] A={1};static final int[] B=A;"), "incompatible array assignment"),
    ("static-context-receiver", original("static final int[] A={this.hashCode()};"), "static context"),
    ("final-rebind", original("static final int[] A={1};", "A=new int[1];return 42;"), "cannot assign a final"),
    ("nonconstant-case-label", original("static final int X=f();static int f(){return 42;}",
                                        "switch(42){case X:return 42;}return 0;"), "constant expression"),
]


def model(text):
    return analyze_class_sources({"ArrayExample.java": text}).models["ArrayExample"]


@pytest.mark.parametrize("name,text", PROGRAMS, ids=[row[0] for row in PROGRAMS])
def test_class_initialization_originals_are_checked_in_the_class_model(name, text):
    result = model(text)
    assert result.class_initialization_steps
    assert all(isinstance(slot, StaticFieldSlot) and slot.offset is None for slot in result.static_fields)
    assert result.runtime_registered is False


def test_steps_are_textual_order_and_only_non_constant_fields():
    result = model(original("static final int[] P={2,3,5};static final int K=6*7;"
                            "static final int L=P[P.length-1];static final int F=f();static int f(){return 1;}"))
    assert [field.token.text for field in result.class_initialization_steps] == ["P", "L", "F"]
    assert [(slot.field.token.text, slot.reference) for slot in result.static_fields] == [
        ("P", True), ("L", False), ("F", False)]
    fields = {field.token.text: field for field in result.source.fields}
    assert fields["K"].constant == 42 and fields["L"].constant is None and fields["F"].constant is None
    assert isinstance(fields["P"].dtype, ArrayType) and fields["P"].initializer.runtime_steps[0] == "allocate-zeroed-array"


def test_obligation_names_the_unmet_initialization_runtime():
    result = model(original("static final int[] P={2};static final int F=f();static int f(){return 1;}"))
    obligation, = [item for item in result.compiler_context_obligations
                   if isinstance(item, ClassInitializationObligation)]
    assert obligation.owner == "ArrayExample" and [token.text for token in obligation.tokens] == ["P", "F"]
    assert obligation.requirements == CLASS_INITIALIZATION_REQUIREMENTS + ("static-reference-root",)
    assert set(obligation.requirements) <= set(result.managed_requirements)
    scalar = model(original("static final int F=f();static int f(){return 1;}"))
    obligation, = [item for item in scalar.compiler_context_obligations
                   if isinstance(item, ClassInitializationObligation)]
    assert "static-reference-root" not in obligation.requirements


def test_constant_only_classes_have_no_initialization_steps():
    project = analyze_class_sources({"ArrayExample.java": original("static final int K=42;", "return K;")})
    result = project.models["ArrayExample"]
    assert result.class_initialization_steps == () and result.static_fields == ()
    assert project.class_initialization_context_complete
    assert not any(isinstance(item, ClassInitializationObligation) for item in result.compiler_context_obligations)


def test_another_class_reads_the_static_array_without_folding():
    project = analyze_class_sources({
        "Table.java": "class Table{static final int[] PRIMES={2,3,5};static final int LAST=PRIMES[PRIMES.length-1];}",
        "User.java": "class User{static int run(){int s=0;for(final int p:Table.PRIMES){s+=p;}return s+Table.LAST;}}",
    })
    assert not project.class_initialization_context_complete
    loop, result = project.models["User"].source.methods[0].body.children[1:]
    read = result.children[0].children[1]
    assert read.kind == "static_field" and read.constant is None and read.symbol.token.text == "LAST"
    assert project.models["User"].class_initialization_steps == ()


# Former boundary rows, moved verbatim: test_source_array_fields pinned the
# static array field as array storage, test_source_integral_arithmetic_model
# pinned the zero-divisor initializer as static initialization.
MOVED_ARRAY_FIELD = "class ArrayExample{static final int[] values={42};int run(){return 42;}}"
MOVED_ZERO_DIVISOR = "class ArrayExample{static final int VALUE=1/0;}"


def test_former_static_array_field_row_is_a_class_initialization_step():
    result = model(MOVED_ARRAY_FIELD)
    assert [(slot.field.token.text, slot.reference) for slot in result.static_fields] == [("values", True)]


def test_former_zero_divisor_row_initializes_at_class_initialization():
    # JLS 15.29: 1/0 is not a constant expression, so VALUE is no constant
    # variable; its ArithmeticException belongs to class initialization.
    from pcc.frontends.java.source_integral_arithmetic_model import IntegralArithmeticContextObligation
    result = model(MOVED_ZERO_DIVISOR)
    assert [field.token.text for field in result.class_initialization_steps] == ["VALUE"]
    assert result.source.fields[0].constant is None
    assert any(isinstance(item, IntegralArithmeticContextObligation) for item in result.compiler_context_obligations)


@pytest.mark.parametrize("name,text,message", INVALID, ids=[row[0] for row in INVALID])
def test_invalid_class_initialization_originals_fail_as_java_errors(name, text, message):
    with pytest.raises(JavaError, match=message) as caught:
        model(text)
    assert not isinstance(caught.value, UnsupportedJava)


@pytest.mark.parametrize("members,code", [
    ("static int[] V={42};", "java.unsupported.static-initialization"),
    # The blank final and empty static block rows moved to
    # test_source_static_initializers (former-blank-array-row, former-empty-block-row).
    # Legal Java (both read null), but cyclic lazy evaluation stays a gap.
    ("static final int[] A=ArrayExample.B;static final int[] B=ArrayExample.A;", "java.unsupported.cyclic-initialization"),
])
def test_remaining_class_initialization_shapes_stay_explicit(members, code):
    with pytest.raises(UnsupportedJava) as caught:
        model(original(members))
    assert caught.value.code == code


@pytest.mark.parametrize("name,text", PROGRAMS[:2], ids=[row[0] for row in PROGRAMS[:2]])
def test_native_domain_emits_owned_static_array_fields(name, text, monkeypatch):
    forbid_bytecode_or_external_owner(monkeypatch)
    program = compile_source(text, filename="ArrayExample.java")
    assert program.managed_runtime and program.emit_object().startswith(b"\x7fELF")
    assert "pcc_rt_java_class_publish" in str(program.module)


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=None if os.environ.get("PCC_JAVA_RAW_REFERENCE") else
                     "select an existing development JDK with PCC_JAVA_RAW_REFERENCE")
@pytest.mark.xdist_group(name="java-class-initialization-reference")
def test_class_initialization_originals_against_selected_jdk_only(tmp_path, request):
    check_originals_reference(tmp_path, request, PROGRAMS, [], INVALID, source_input=Path(__file__))


def zxing_reference_declarations_program():
    """A new probe around eight byte-exact upstream declarations, not the library."""
    from hashlib import sha256
    path = (Path(__file__).resolve().parents[2] / "projects/zxing-3.5.4/core/src/main/java/"
            "com/google/zxing/common/reedsolomon/GenericGF.java")
    original = path.read_bytes()
    assert sha256(original).hexdigest() == "512a921b17327a5f4228a203e8dc73cb8c9dff9d6f9a8a9094afd5654aa4a982"
    begin = original.index(b"  public static final GenericGF AZTEC_DATA_12")
    end = original.index(b";", original.index(b"  public static final GenericGF MAXICODE_FIELD_64")) + 1
    declarations = original[begin:end]
    assert sha256(declarations).hexdigest() == "8af8b89a33c3973a01b5879f052a244865618216cf70e9ad183e247a2b0d7e6d"
    return ("class GenericGF {\n" + declarations.decode("utf-8") + """
        public GenericGF(int primitive, int size, int b) {}
        static int run() {
            if (AZTEC_DATA_8 != DATA_MATRIX_FIELD_256 || MAXICODE_FIELD_64 != AZTEC_DATA_6) return 1;
            if (QR_CODE_FIELD_256 == DATA_MATRIX_FIELD_256 || AZTEC_DATA_12 == AZTEC_DATA_10) return 2;
            if (AZTEC_DATA_6 == null || AZTEC_PARAM == null) return 3;
            return 42;
        }
    }""")


def test_zxing_source_reference_initialization_obligations(monkeypatch):
    from pcc.frontends.java.source_construction_model import ClassConstructionObligation, CLASS_CREATION_STEPS
    from pcc.frontends.java.source_types import ClassType
    source = zxing_reference_declarations_program()
    forbid_bytecode_or_external_owner(monkeypatch)
    project = analyze_class_sources({"GenericGF.java": source})
    result = project.models["GenericGF"]
    names = ("AZTEC_DATA_12", "AZTEC_DATA_10", "AZTEC_DATA_6", "AZTEC_PARAM",
             "QR_CODE_FIELD_256", "DATA_MATRIX_FIELD_256", "AZTEC_DATA_8", "MAXICODE_FIELD_64")
    fields = result.class_initialization_steps
    assert tuple(field.token.text for field in fields) == names
    assert tuple(slot.field for slot in result.static_fields) == fields
    assert all(slot.reference and slot.offset is None for slot in result.static_fields)
    assert all(field.dtype == ClassType("GenericGF") and field.constant is None for field in fields)
    assert all(field.initializer.dtype == ClassType("GenericGF") for field in fields)
    expected = ((0b1000001101001, 4096, 1), (0b10000001001, 1024, 1),
                (0b1000011, 64, 1), (0b10011, 16, 1),
                (0b100011101, 256, 0), (0b100101101, 256, 1))
    for field, values in zip(fields[:6], expected):
        init = field.initializer
        assert init.kind == "class_new" and init.symbol.descriptor == "(III)V"
        assert tuple(child.constant for child in init.children) == values
        assert init.runtime_steps == CLASS_CREATION_STEPS
    for field, target in zip(fields[6:], (fields[5], fields[2])):
        assert field.initializer.kind == "static_field"
        assert field.initializer.symbol is target and field.initializer.constant is None
    constructions = [item for item in result.compiler_context_obligations
                     if isinstance(item, ClassConstructionObligation)]
    assert len(constructions) == 6
    assert all(item.owner == item.type_name == "GenericGF" and item.constructor_descriptor == "(III)V"
               for item in constructions)
    obligation, = [item for item in result.compiler_context_obligations
                   if isinstance(item, ClassInitializationObligation)]
    assert tuple(token.text for token in obligation.tokens) == names
    assert obligation.requirements == CLASS_INITIALIZATION_REQUIREMENTS + ("static-reference-root",)
    assert set(obligation.requirements) <= set(result.managed_requirements)
    assert not project.class_initialization_context_complete and not project.class_creation_context_complete
    assert not result.runtime_registered
    with pytest.raises(UnsupportedJava, match="constructor execution requires the shared managed runtime"):
        static_source(source, filename="GenericGF.java")


def test_source_reference_initialization_negative_controls():
    invalid = (
        ("static final A X=1;", "incompatible source reference assignment"),
        ("static final A X=Y;static final A Y=new A();", "illegal forward"),
        ("static final A X=X;", "forward or self"),
        ("static final A X=new A(1);", "no applicable supplied-source constructor"),
        ("static final A X=new A();static int f(){X=new A();return 42;}", "cannot assign a final"),
    )
    for members, message in invalid:
        with pytest.raises(JavaError, match=message) as caught:
            analyze_class_sources({"A.java": "class A{" + members + "}"})
        assert not isinstance(caught.value, UnsupportedJava)
    for members in ("static A X=new A();", "static final A X;static{X=new A();}"):
        with pytest.raises(UnsupportedJava) as caught:
            analyze_class_sources({"A.java": "class A{" + members + "}"})
        assert caught.value.code == "java.unsupported.static-initialization"


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=None if os.environ.get("PCC_JAVA_RAW_REFERENCE") else
                     "select an existing development JDK with PCC_JAVA_RAW_REFERENCE")
@pytest.mark.xdist_group(name="java-class-initialization-reference")
def test_zxing_reference_declarations_against_selected_jdk_only(tmp_path, request):
    check_originals_reference(tmp_path, request, [("zxing-genericgf-declarations",
                              zxing_reference_declarations_program())], [], [],
                              invocation="GenericGF.run()", source_input=Path(__file__))
