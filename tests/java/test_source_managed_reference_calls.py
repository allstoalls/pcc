"""Closed-supplied-class and primitive-array references, not a JDK object model.

JLS 14.17, 15.7.4, 15.12.4.2, 15.21.3, 15.25: return values,
argument/operand order, object identity and conditional selection.
"""
import os
import pytest

from pcc.frontends.java import JavaError, UnsupportedJava, compile_source, compile_sources
from tests.java.test_source_frontend import forbid_bytecode_or_external_owner
from tests.java.static_domain import static_source, static_sources


# Compiled with unchanged bytes by PCC and the selected JDK. Both fresh arrays
# and independently cloned handles for the SAME object occur on the normal path.
ARRAY = """class References {
 static int[] make(int n) { int[] values={n,42}; return values; }
 static int[] forward(int[] borrowed) { return borrowed; }
 static int[] choose(boolean first, int[] a, int[] b) { return first ? a : b; }
 static int[] relay(int n) { return forward(make(n)); }
 static boolean equal(int[] a, int[] b) { return a == b; }
 static int run() {
   int[] a={0,42}, alias=a;
   a[0]=42;
   int[] b=relay(0);
   int i=0;
   for (; i<8; i++) { forward(a); }
   if (alias[0]!=42 || !equal(a,forward(a)) || equal(a,b) || b==null) return 1;
   if (choose(false,make(1),b)!=b || choose(true,make(1),b)==b) return 2;
   if (choose(true,null,a)!=null || !equal(null,forward(null))) return 3;
   int order=0;
   boolean leftFirst=equal(choose(order++==0,a,b),choose(order++==1,a,b));
   if (!leftFirst || order!=2) return 4;
   return 42;
 }
}"""
NOMINAL = """package observer;
class Token {}
class RefOps {
 static Token choose(boolean first, Token a, Token b) { return first?a:b; }
 static Token forward(Token t) { final Token alias=t; return alias; }
 static boolean same(Token a, Token b) { return a==b; }
 static int run(Token a, Token b) {
   if (a==null || b==null || a==b || forward(a)!=a || forward(null)!=null) return 1;
   if (!same(choose(true,forward(a),b),a) || same(choose(false,a,forward(b)),a)) return 2;
   for (int i=0;i<7;i++) { forward(a); }
   return 42;
 }
}"""
TAG="(Lobserver/Token;Lobserver/Token;)I"
DECLARED="class Declared{static int run(){int[] a={42},b=a;return b[0];}}"
# These exact programs are also checked by the independent JDK. GenericBox is
# valid but not executable by the native subset; non-generic A<A> is invalid.
NONGENERIC="class A{static A<A> f(A x){return x;}static int run(){return 42;}}"
GENERIC="class GenericBox<T>{} class GenericUse{static GenericBox<GenericUse> f(GenericBox<GenericUse> x){return x;}}"
STATIC_QUALIFIED="class A{static int f(A x){return x.run();}static int run(){return 42;}}"



def test_reference_calls_emit_real_root_operations_and_ordinary_owned_objects(monkeypatch):
    forbid_bytecode_or_external_owner(monkeypatch)
    for compilation in (compile_source(ARRAY), compile_sources({"RefOps.java":NOMINAL},
            entry_class="observer.RefOps", descriptor=TAG)):
        text=str(compilation.module)
        assert compilation.managed_runtime
        for symbol in ("pcc_rt_managed_clone","pcc_rt_managed_drop","pcc_rt_managed_identity_equal"):
            assert symbol in text
        assert "pcc_debug_fatal_py" in text and "java_root_clone_failed" in text
        assert compilation.emit_object().startswith(b"\x7fELF")


@pytest.mark.parametrize("fragment,code", [
    ("static Unknown f(Unknown x){return x;}", "source-dependency"),
    ("static Missing<A> f(Missing<A> x){return x;}", "source-dependency"),
    ("static A f(){return new A();}", "object-expressions"),
    ("static int f(int[] x){return x.length;}", "array-storage"),
    ("static int f(int[] x){return x[0];}", "array-storage"),
    ("static int f(int[] x){for(int i:x){}return 0;}", "array-storage"),
    ("static int f(A x){A other=null;x=other;return 0;}", "array-storage"),
    ("static int f(A x){{A other=x;}return 0;}", "array-storage"),
    ("static int f(A x){return x.run();}", "instance-methods"),
    ("static int f(A x){A other;return 0;}", "array-storage"),
])
def test_unsupported_reference_lifetimes_and_class_shapes_fail_before_lowering(fragment,code,monkeypatch):
    from pcc.frontends.java.source_lowering import SourceLowerer
    monkeypatch.setattr(SourceLowerer,"lower",lambda *_:pytest.fail("unowned reference reached native IR"))
    with pytest.raises(UnsupportedJava) as caught:
        static_source("class A{"+fragment+"static int run(){return 42;}}")
    assert caught.value.code == "java.unsupported."+code


@pytest.mark.parametrize("fragment", [
    "static A f(B x){return x;}", "static boolean f(A x,B y){return x==y;}",
    "static int[] f(A x){return x;}", "static A f(int[] x){return x;}",
    "static A f(A x){A a=a;return x;}", "static int f(A x){return x;}",
    "static int f(){A a=1;return 0;}", "static boolean f(A x){return x==0;}",
    "static int f(A x){return 1;}static int f(A y){return 2;}",
])
def test_invalid_reference_programs_are_source_errors(fragment):
    with pytest.raises(JavaError) as caught:
        compile_source("class A{"+fragment+"static int run(){return 42;}}class B{}")
    assert type(caught.value) is JavaError


@pytest.mark.parametrize("target",["aarch64-unknown-linux-gnu","aarch64-apple-darwin"])
def test_managed_signature_itself_requires_the_owned_gc0_target(target):
    with pytest.raises(UnsupportedJava) as caught:
        compile_source("class A{static int f(A unused){return 42;}static int run(){return 42;}}",target=target)
    assert caught.value.code=="java.unsupported.array-storage"


def test_hidden_missing_or_inaccessible_nominal_owners_never_become_the_same_pointer_type():
    sources={"App.java":"package app;import supplied.Token;class App{static Token f(Token x){return x;}}",
             "Token.java":"package supplied;class Token{}"}
    with pytest.raises(JavaError,match="accessible"):
        compile_sources(sources,entry_class="app.App",entry="f",descriptor="(Lsupplied/Token;)Lsupplied/Token;")
    sources["Token.java"]="package supplied;public class Token{}"
    result=compile_sources(sources,entry_class="app.App",entry="f",descriptor="(Lsupplied/Token;)Lsupplied/Token;")
    assert result.managed_runtime
    del sources["Token.java"]
    with pytest.raises(UnsupportedJava,match="supplied.Token"):
        compile_sources(sources,entry_class="app.App",entry="f",descriptor="(Lsupplied/Token;)Lsupplied/Token;")


def test_actual_nongeneric_syntax_is_a_java_error_not_a_runtime_gap(monkeypatch):
    from pcc.frontends.java.source_lowering import SourceLowerer
    monkeypatch.setattr(SourceLowerer,"lower",lambda *_:pytest.fail("invalid generic application reached native IR"))
    for text in (NONGENERIC,"class A{static int f(A<A> x){return 42;}static int run(){return 42;}}",
                 "class A{static int run(){A<A> x=null;return 42;}}"):
        with pytest.raises(JavaError,match="non-generic supplied class A cannot take type arguments") as caught:
            compile_source(text,filename="A.java")
        assert type(caught.value) is JavaError and caught.value.code is None
        assert str(caught.value).startswith(f"A.java:1:{text.index('A<A>')+1}:")


def test_real_generic_declaration_and_expression_selected_static_call_remain_closed(monkeypatch):
    from pcc.frontends.java.source_lowering import SourceLowerer
    monkeypatch.setattr(SourceLowerer,"lower",lambda *_:pytest.fail("unsupported member resolution reached IR"))
    with pytest.raises(UnsupportedJava) as actual_generic:
        static_source(GENERIC,filename="GenericBox.java")
    assert actual_generic.value.code=="java.unsupported.class-supertypes-generics"
    with pytest.raises(UnsupportedJava,match="may select a static or instance member") as static:
        static_source(STATIC_QUALIFIED,filename="A.java")
    assert static.value.code=="java.unsupported.instance-methods"


# Native nominal static slots do not imply constructor or object layout support.
STATIC_NOMINAL = """class Token {}
class Slots {
    static final Token NIL=null, ALIAS=NIL;
    static Token get(){return ALIAS;}
    static int run(){return get()==null && NIL==ALIAS ? 42 : 0;}
}"""


def test_nominal_static_slots_use_real_class_guard_and_reference_ownership(monkeypatch):
    forbid_bytecode_or_external_owner(monkeypatch)
    program = compile_sources({"Slots.java": STATIC_NOMINAL}, entry_class="Slots")
    text = str(program.module)
    assert program.managed_runtime
    assert "@__pcc_java_static_536c6f7473_field_4e494c = private global ptr null" in text
    assert "@__pcc_java_static_536c6f7473_field_414c494153 = private global ptr null" in text
    assert text.count("define internal void") == 1
    for symbol in ("pcc_rt_java_class_enter", "pcc_rt_java_class_publish",
                   "pcc_rt_managed_clone", "pcc_rt_managed_drop", "pcc_rt_managed_identity_equal"):
        assert symbol in text
    assert "pcc_rt_managed_alloc" not in text
    initialize = text.split("define internal void @__pcc_java_static_536c6f7473_initialize()", 1)[1]
    assert initialize.index("store ptr null, ptr @__pcc_java_static_536c6f7473_field_4e494c") < initialize.index(
        "@pcc_rt_managed_clone") < initialize.index("ptr @__pcc_java_static_536c6f7473_field_414c494153")
    assert "i32 1)" in initialize and "i32 0)" in initialize
    assert program.emit_object().startswith(b"\x7fELF")


def test_nominal_static_scope_and_type_controls(monkeypatch):
    from pcc.frontends.java.source_lowering import SourceLowerer
    monkeypatch.setattr(SourceLowerer, "lower", lambda *_: pytest.fail("excluded static shape reached native IR"))
    for text in (
        "class A{static final A NIL=new A();static int run(){return 42;}}",
        "class A{static final A NIL=f();static A f(){return null;}static int run(){return 42;}}",
        "class A{static A NIL=null;static int run(){return 42;}}",
        "class A{static final A NIL;static{NIL=null;}static int run(){return 42;}}",
        "class A{static final A NIL=A.B;static final A B=null;static int run(){return 42;}}",
    ):
        with pytest.raises(UnsupportedJava):
            static_source(text)
    for text in (
        "class A{static final A X=1;static int run(){return 42;}}",
        "class A{static final A X=Y;static final A Y=null;static int run(){return 42;}}",
        "class A{static final A X=null;static int run(){X=null;return 42;}}",
        "class B{} class A{static final B X=null;static final A Y=X;static int run(){return 42;}}",
    ):
        with pytest.raises(JavaError) as caught:
            static_source(text)
        assert not isinstance(caught.value, UnsupportedJava)
    monkeypatch.undo()
    with pytest.raises(UnsupportedJava, match="admitted only for"):
        static_sources({"Slots.java": STATIC_NOMINAL}, entry_class="Slots",
                        target="aarch64-unknown-linux-gnu")


@pytest.mark.integration
@pytest.mark.xdist_group(name="java-raw-reference")
@pytest.mark.pcc_gate(unavailable=None if os.environ.get("PCC_JAVA_RAW_REFERENCE") else
                      "select an existing development JDK with PCC_JAVA_RAW_REFERENCE")
def test_nominal_static_slots_against_selected_jdk_only(tmp_path, request):
    from pathlib import Path
    from tests.java.test_source_array_model import check_originals_reference
    check_originals_reference(tmp_path, request, [("nominal-static-slots", STATIC_NOMINAL)], [], [],
                              invocation="Slots.run()", source_input=Path(__file__))


# Identical source bytes exercised by the independent installed JDK.
EMPTY_CONSTRUCTOR = """public final class ConstructorWitness {
    private ConstructorWitness() {}
    static final ConstructorWitness FIRST = new ConstructorWitness();
    static final ConstructorWitness ALIAS = FIRST;
    static final ConstructorWitness SECOND = new ConstructorWitness();
    static ConstructorWitness make() { return new ConstructorWitness(); }
    static int run() {
        ConstructorWitness local = make();
        return (FIRST != null ? 1 : 0)
            + (FIRST == ALIAS ? 2 : 0)
            + (FIRST != SECOND ? 4 : 0)
            + (local != FIRST ? 8 : 0)
            + (local != make() ? 16 : 0);
    }
}
"""


def test_empty_same_class_constructor_uses_owned_descriptor_and_class_guard(monkeypatch):
    import hashlib
    assert hashlib.sha256(EMPTY_CONSTRUCTOR.encode()).hexdigest() == "cf83cf79b3a62b55148256cbd5070051724ed1a8541a393a36b8b5007296b5a1"
    forbid_bytecode_or_external_owner(monkeypatch)
    compilation = compile_source(EMPTY_CONSTRUCTOR, filename="ConstructorWitness.java")
    text = str(compilation.module)
    assert compilation.managed_runtime
    owner = "ConstructorWitness".encode().hex()
    guard = "__pcc_java_static_" + owner + "_initialize"
    descriptor = "__pcc_java_object_descriptor_" + owner
    assert "@" + descriptor in text
    assert "[i64 1, i64 0, i64 0, i64 1, i64 0, i64 0]" in text
    init = compilation.module.globals[guard].render()
    assert init.count("@pcc_rt_managed_alloc") == 2
    assert "@pcc_rt_managed_clone" in init
    assert "call void @" + guard not in init
    # Error status cannot expose or publish the failed allocation.
    assert "java_object_allocation_failed" in init
    assert "pcc_rt_java_class_publish" in init and "i32 0)" in init
    assert "pcc_debug_fatal_py" in init and "unreachable" in init
    for suffix in ("", ".1"):
        fail = init.split("java_object_allocation_failed" + suffix + ":\n", 1)[1].split("\n\n", 1)[0]
        assert "@pcc_rt_java_class_publish" in fail and "i32 0)" in fail
        assert "@pcc_debug_fatal_py" in fail and "unreachable" in fail
        assert "load ptr" not in fail and "store ptr" not in fail
    assert "pcc_rt_managed_identity_equal" in text and "pcc_rt_managed_drop" in text
    assert compilation.emit_object().startswith(b"\x7fELF")


@pytest.mark.parametrize("source", [
    "class A{static int run(){new A();return 42;}}",
    "class A{private A(){}static int run(){new B();return 42;}}class B{private B(){}}",
    "class A{private A(){}static int run(){new A(1);return 42;}}",
    "class A{private A(){}int x;static int run(){new A();return 42;}}",
    "class A{private A(){;}static int run(){new A();return 42;}}",
    "class A<T>{private A(){}static int run(){new A();return 42;}}",
    "class A{private A(){}static class B{private B(){}static int run(){new B();return 42;}}}",
])
def test_empty_constructor_scope_stays_closed_before_ir(source, monkeypatch):
    from pcc.frontends.java.source_lowering import SourceLowerer
    monkeypatch.setattr(SourceLowerer, "lower", lambda *_: pytest.fail("unowned constructor reached IR"))
    with pytest.raises(UnsupportedJava):
        static_source(source)


@pytest.mark.integration
@pytest.mark.xdist_group(name="java-raw-reference")
@pytest.mark.pcc_gate(unavailable=None if os.environ.get("PCC_JAVA_RAW_REFERENCE") else
                      "select an existing development JDK with PCC_JAVA_RAW_REFERENCE")
def test_empty_constructor_identical_source_selected_jdk(tmp_path, request):
    from pathlib import Path
    import hashlib
    from tests.java.test_source_raw_reference import JVM_LIMITS, record_process, tool_identity
    java = Path(os.environ["PCC_JAVA_RAW_REFERENCE"]).resolve(strict=True)
    before = tool_identity(java)
    source = tmp_path / "ConstructorWitness.java"
    source.write_bytes(EMPTY_CONSTRUCTOR.encode())
    observer = tmp_path / "PccConstructorObserve.java"
    observer.write_bytes(b"public class PccConstructorObserve{public static void main(String[] args){System.out.println(ConstructorWitness.run());}}")
    compiler = record_process((str(java), *JVM_LIMITS, "--module", "jdk.compiler/com.sun.tools.javac.Main",
                               "-proc:none", "-encoding", "UTF-8", "-source", "21", "-target", "21",
                               "-classpath", str(tmp_path), "-d", str(tmp_path), str(source), str(observer)),
                              tmp_path, "compile", 20)
    assert compiler[0] == 0, compiler
    actual = record_process((str(java), *JVM_LIMITS, "-cp", str(tmp_path), "PccConstructorObserve"),
                            tmp_path, "execute", 20)
    assert actual == (0, b"31\n", b"")
    assert hashlib.sha256(source.read_bytes()).hexdigest() == "cf83cf79b3a62b55148256cbd5070051724ed1a8541a393a36b8b5007296b5a1"
    assert tool_identity(java) == before



@pytest.mark.parametrize("mutation", ("binding", "type", "argument", "name"))
def test_checked_empty_constructor_site_revalidates_actual_binding(mutation):
    from pcc.frontends.java.source_lowering import SourceLowerer
    from pcc.frontends.java.source_project import SourceProject
    from pcc.frontends.java.source_syntax import Node, SourceParser
    from pcc.frontends.java.source_types import ClassType, NamedType
    program = SourceParser(EMPTY_CONSTRUCTOR, "ConstructorWitness.java").parse()
    project = SourceProject([program]).analyze()
    node = project.classes["ConstructorWitness"].fields[0].initializer
    assert node.kind == "class_new"
    if mutation == "binding":
        node.symbol = None
    elif mutation == "type":
        node.dtype = ClassType("Another")
    elif mutation == "argument":
        node.children.append(Node("null", node.token))
    else:
        node.value = NamedType((node.token,), (), False)
    with pytest.raises(UnsupportedJava, match="unproven empty constructor binding"):
        SourceLowerer(program, "x86_64-unknown-linux-gnu", project.programs).lower(("run", "()I"))


# Reduced constructor component, NOT the whole unchanged ZXing package.
# The three final int declarations, constructor signature and initial three
# assignments are byte-for-byte retained from the pinned upstream unit.
SCALAR_CONSTRUCTOR = """public final class GenericGF {
  public static final GenericGF FIRST = new GenericGF(13, 17, 19);
  public static final GenericGF ALIAS = FIRST;
  public static final GenericGF SECOND = new GenericGF(23, 29, 31);
  private static final int[] ORDER = {0};
  private final int size;
  private final int primitive;
  private final int generatorBase;
  public GenericGF(int primitive, int size, int b) {
    this.primitive = primitive;
    this.size = size;
    this.generatorBase = b;
  }
  static int next(int n){ORDER[0]=ORDER[0]*10+n;return n;}
  static GenericGF make(){ORDER[0]=0;return new GenericGF(next(1),next(2),next(3));}
  static int order(){return ORDER[0];}
  static int run(){return FIRST.size+FIRST.primitive+FIRST.generatorBase+
      (FIRST==ALIAS?100:0)+SECOND.size;}
}"""


def test_zxing_scalar_constructor_prefix_is_real_owned_payload_and_order(monkeypatch):
    import hashlib
    from pathlib import Path
    original = (Path(__file__).resolve().parents[2] /
        "projects/zxing-3.5.4/core/src/main/java/com/google/zxing/common/reedsolomon/GenericGF.java").read_bytes()
    assert hashlib.sha256(original).hexdigest() == "512a921b17327a5f4228a203e8dc73cb8c9dff9d6f9a8a9094afd5654aa4a982"
    fields = b"  private final int size;\n  private final int primitive;\n  private final int generatorBase;"
    prefix = b"  public GenericGF(int primitive, int size, int b) {\n    this.primitive = primitive;\n    this.size = size;\n    this.generatorBase = b;"
    for fragment in (fields,prefix):
        assert fragment in original and fragment in SCALAR_CONSTRUCTOR.encode()
    forbid_bytecode_or_external_owner(monkeypatch)
    from pcc.frontends.java.artifact import method_symbol
    compiled = compile_source(SCALAR_CONSTRUCTOR, filename="GenericGF.java")
    text = str(compiled.module)
    assert compiled.managed_runtime and compiled.emit_object().startswith(b"\x7fELF")
    owner = "GenericGF".encode().hex()
    assert "[i64 1, i64 12, i64 0, i64 4, i64 0, i64 0]" in text
    make = compiled.module.globals[method_symbol("GenericGF","make","()LGenericGF;")].render()
    allocation = make.index("@pcc_rt_managed_alloc")
    calls = [row for row in make.splitlines() if "call" in row and method_symbol("GenericGF","next","(I)I") in row]
    assert len(calls) == 3 and all("i32 "+str(n) in row for n,row in enumerate(calls,1))
    assert allocation < make.index(calls[0]) < make.index(calls[1]) < make.index(calls[2]) < make.index("@pcc_rt_managed_data",make.index(calls[2]))
    assert "java_object_allocation_failed" in make
    init = compiled.module.globals["__pcc_java_static_"+owner+"_initialize"].render()
    assert init.count("@pcc_rt_managed_alloc") == 3  # two objects and one int array
    assert "@pcc_rt_managed_clone" in init and "i32 0)" in init and "i32 1)" in init
    for name in ("size", "primitive", "generatorBase"):
        assert "_field_"+name.encode().hex()+" = " not in text
    assert "@pcc_rt_managed_data" in compiled.module.globals[compiled.entry_symbol].render()


@pytest.mark.parametrize("source", [
    "class A{private final long x;private A(int x){this.x=x;}static int run(){return 42;}}",
    "class A{private int x;private A(int x){this.x=x;}static int run(){return 42;}}",
    "class A{private final int x=1;private A(int x){}static int run(){return 42;}}",
    "class A{private final int x;private A(int x){this.x=x;this.x=x;}static int run(){return 42;}}",
    "class A{private final int x;private A(int x){}static int run(){return 42;}}",
    "class A{private final int x;private A(int x){this.x=x+1;}static int run(){return 42;}}",
    "class A{private final int x;private A(int x){this.x=notAParam;}static int run(){return 42;}}",
    "class A{private final int x;private A(int x){this.y=x;}static int run(){return 42;}}",
    "class A{private final int x;private A(int x){this.x=x;}static int run(){return x;}}",
    "class A{static final A X=null;private final int x;private A(int x){this.x=x;}static int run(){return X.x;}}",
    "class A{static final A X=new A(1);private final int x;private A(int x){this.x=x;}static int run(){A X=null;return X.x;}}",
    "class A{private final int x;private A(int x){this.x=x;}static int f(A a){return a.x;}static int run(){return 42;}}",
    "class A{private final int x;private A(int x){this.x=x;}static int run(){new A();return 42;}}",
    "class A{private final int x;private A(int x){this.x=x;}static int run(){new A(1L);return 42;}}",
])
def test_scalar_constructor_rejects_unowned_source_shapes_before_ir(source, monkeypatch):
    from pcc.frontends.java.source_lowering import SourceLowerer
    monkeypatch.setattr(SourceLowerer, "lower", lambda *_: pytest.fail("unowned constructor reached IR"))
    with pytest.raises(JavaError):
        static_source(source)


@pytest.mark.integration
@pytest.mark.xdist_group(name="java-raw-reference")
@pytest.mark.pcc_gate(unavailable=None if os.environ.get("PCC_JAVA_RAW_REFERENCE") else
                      "select an existing development JDK with PCC_JAVA_RAW_REFERENCE")
def test_scalar_constructor_identical_source_selected_jdk(tmp_path):
    from pathlib import Path
    from tests.java.test_source_raw_reference import JVM_LIMITS, record_process, tool_identity
    java = Path(os.environ["PCC_JAVA_RAW_REFERENCE"]).resolve(strict=True)
    before = tool_identity(java)
    source = tmp_path / "GenericGF.java"
    source.write_bytes(SCALAR_CONSTRUCTOR.encode())
    observer = tmp_path / "PccScalarObserve.java"
    observer.write_text("""public class PccScalarObserve {
      public static void main(String[] args) throws Exception {
        System.out.println(GenericGF.run());
        GenericGF x=GenericGF.make();
        System.out.println(GenericGF.order());
        for(String n:new String[]{"size","primitive","generatorBase"}){
          var f=GenericGF.class.getDeclaredField(n);f.setAccessible(true);
          System.out.println(f.getInt(x));
        }
      }
    }""")
    compiler = record_process((str(java), *JVM_LIMITS, "--module", "jdk.compiler/com.sun.tools.javac.Main",
                               "-proc:none", "-encoding", "UTF-8", "-source", "21", "-target", "21",
                               "-classpath", str(tmp_path), "-d", str(tmp_path), str(source), str(observer)),
                              tmp_path, "compile", 20)
    assert compiler[0] == 0, compiler
    actual = record_process((str(java), *JVM_LIMITS, "-cp", str(tmp_path), "PccScalarObserve"),
                            tmp_path, "execute", 20)
    assert actual == (0,b"178\n123\n2\n1\n3\n",b"")
    assert source.read_bytes() == SCALAR_CONSTRUCTOR.encode()
    assert tool_identity(java) == before


@pytest.mark.parametrize("mutation", ("field-binding", "param-binding", "store-order-duplicate", "missing-store", "null-lineage"))
def test_scalar_constructor_rechecks_current_plan_and_read_lineage(mutation):
    from pcc.frontends.java.source_lowering import SourceLowerer
    from pcc.frontends.java.source_project import SourceProject
    from pcc.frontends.java.source_syntax import Node, SourceParser
    program = SourceParser(SCALAR_CONSTRUCTOR, "GenericGF.java").parse()
    project = SourceProject([program]).analyze()
    ctor = program.constructors[0]
    if mutation == "field-binding":
        ctor.body.children[0].symbol = ctor.body.children[1].symbol
    elif mutation == "param-binding":
        ctor.body.children[0].children[0].symbol = ctor.parameters[1]
    elif mutation == "store-order-duplicate":
        ctor.body.children.append(ctor.body.children[0])
    elif mutation == "missing-store":
        ctor.body.children.pop()
    else:
        field = program.fields[0]
        # Changing a source initializer cannot preserve a nonnull claim by
        # keeping its old native_storage label.
        field.initializer = Node("null", field.initializer.token, dtype="null")
    with pytest.raises(UnsupportedJava):
        SourceLowerer(program, "x86_64-unknown-linux-gnu", project.programs).lower(("run", "()I"))


# The next reduced component preserves the two original int-array declarations
# and allocation statements. The original loops/reference fields are not
# replaced or claimed as compiled.
ARRAY_FIELD_CONSTRUCTOR = SCALAR_CONSTRUCTOR.replace(
    "  private final int size;",
    "  private final int[] expTable;\n  private final int[] logTable;\n  private final int size;"
).replace(
    "    this.generatorBase = b;",
    "    this.generatorBase = b;\n\n    expTable = new int[size];\n    logTable = new int[size];"
).replace("next(1),next(2),next(3)", "next(1),2,next(3)").replace(
    "(FIRST==ALIAS?100:0)+SECOND.size;",
    "(FIRST==ALIAS?100:0)+SECOND.size+FIRST.expTable.length+FIRST.logTable.length+ALIAS.expTable.length+SECOND.logTable.length;"
)


def test_zxing_array_constructor_prefix_owns_real_child_edges_and_known_length(monkeypatch):
    import hashlib
    from pathlib import Path
    original = (Path(__file__).resolve().parents[2] /
        "projects/zxing-3.5.4/core/src/main/java/com/google/zxing/common/reedsolomon/GenericGF.java").read_bytes()
    assert hashlib.sha256(original).hexdigest() == "512a921b17327a5f4228a203e8dc73cb8c9dff9d6f9a8a9094afd5654aa4a982"
    for fragment in (b"  private final int[] expTable;\n  private final int[] logTable;",
                     b"    expTable = new int[size];\n    logTable = new int[size];"):
        assert fragment in original and fragment in ARRAY_FIELD_CONSTRUCTOR.encode()
    forbid_bytecode_or_external_owner(monkeypatch)
    from pcc.frontends.java.artifact import method_symbol
    compiled = compile_source(ARRAY_FIELD_CONSTRUCTOR, filename="GenericGF.java")
    text = str(compiled.module)
    assert compiled.managed_runtime and compiled.emit_object().startswith(b"\x7fELF")
    assert "[i64 1, i64 12, i64 0, i64 4, i64 2, i64 0]" in text
    assert "[i64 1, i64 0, i64 4, i64 4, i64 0, i64 0]" in text
    make = compiled.module.globals[method_symbol("GenericGF","make","()LGenericGF;")].render()
    alloc_rows = [line for line in make.splitlines() if "call" in line and "@pcc_rt_managed_alloc" in line]
    calls = [line for line in make.splitlines() if "call" in line and method_symbol("GenericGF","next","(I)I") in line]
    assert len(alloc_rows) == 3 and len(calls) == 2
    assert "i32 1" in calls[0] and "i32 3" in calls[1]
    assert make.index(alloc_rows[0]) < make.index(calls[0]) < make.index(calls[1]) < make.index(alloc_rows[1]) < make.index(alloc_rows[2])
    stores = [line for line in make.splitlines() if "call" in line and "@pcc_rt_managed_ref_store" in line]
    assert len(stores) == 2 and "i64 0" in stores[0] and "i64 1" in stores[1]
    owner = "GenericGF".encode().hex()
    init = compiled.module.globals["__pcc_java_static_"+owner+"_initialize"].render()
    assert init.count("@pcc_rt_managed_ref_store") == 4
    assert "java_object_array_allocation_failed" in init and "java_object_array_store_failed" in init
    for block in init.split("\n\n"):
        if block.startswith("java_object_array_allocation_failed"):
            assert "@pcc_rt_managed_drop" in block and "@pcc_rt_java_class_publish" in block and "i32 0)" in block
            assert "load ptr" not in block and "unreachable" in block
        if block.startswith("java_object_array_store_failed"):
            assert block.count("@pcc_rt_managed_drop") == 2 and "@pcc_rt_java_class_publish" in block and "i32 0)" in block
            assert "unreachable" in block
    run = compiled.module.globals[compiled.entry_symbol].render()
    assert run.count("@pcc_rt_managed_ref_load") == 4
    assert run.count("@pcc_rt_managed_element_count") == 4
    assert run.count("@pcc_rt_managed_drop") >= 4


@pytest.mark.parametrize("fragment", [
    "private final int[] data;private A(int n){this.value=n;data=new int[n+1];}static int run(){return 42;}",
    "private final int[] data;private A(int n){data=new int[n];this.value=n;}static int run(){return 42;}",
    "private final int[] data;private A(int n){this.value=n;data=new int[n];data=new int[n];}static int run(){return 42;}",
    "private final int[] data;private A(int n){this.value=n;}static int run(){return 42;}",
    "private final int[] data;private A(int data){this.value=data;data=new int[data];}static int run(){return 42;}",
    "private final long[] data;private A(int n){this.value=n;data=new int[n];}static int run(){return 42;}",
    "private final int[] data;private A(int n){this.value=n;data=new int[n];}static A make(int n){return new A(n);}static int run(){return 42;}",
    "private final int[] data;private A(int n){this.value=n;data=new int[n];}static int run(){new A(-1);return 42;}",
    "private final int[] data;private A(int n){this.value=n;data=new int[n];}static int run(){new A(65537);return 42;}",
    "private final int[] data;private A(int n){this.value=n;data=new int[n];}static final A X=null;static int run(){return X.data.length;}",
    "private final int[] data;private A(int n){this.value=n;data=new int[n];}static final A X=new A(2);static int run(){return X.data[0];}",
    "private final int[] data;private A(int n){this.value=n;data=new int[n];}static final A X=new A(2);static int run(){A X=null;return X.data.length;}",
])
def test_array_field_constructor_rejects_dynamic_or_unowned_shapes_before_ir(fragment, monkeypatch):
    from pcc.frontends.java.source_lowering import SourceLowerer
    monkeypatch.setattr(SourceLowerer,"lower",lambda *_:pytest.fail("unowned constructor reached IR"))
    with pytest.raises(JavaError):
        static_source("class A{private final int value;"+fragment+"}")


@pytest.mark.integration
@pytest.mark.xdist_group(name="java-raw-reference")
@pytest.mark.pcc_gate(unavailable=None if os.environ.get("PCC_JAVA_RAW_REFERENCE") else
                      "select an existing development JDK with PCC_JAVA_RAW_REFERENCE")
def test_array_field_constructor_identical_source_selected_jdk(tmp_path):
    from pathlib import Path
    from tests.java.test_source_raw_reference import JVM_LIMITS, record_process, tool_identity
    java = Path(os.environ["PCC_JAVA_RAW_REFERENCE"]).resolve(strict=True)
    before = tool_identity(java)
    source = tmp_path / "GenericGF.java"
    source.write_bytes(ARRAY_FIELD_CONSTRUCTOR.encode())
    observer = tmp_path / "PccArrayFieldObserve.java"
    observer.write_text("""public class PccArrayFieldObserve {
      public static void main(String[] args) throws Exception {
        System.out.println(GenericGF.run());
        GenericGF x=GenericGF.make();
        System.out.println(GenericGF.order());
        for(String n:new String[]{"size","primitive","generatorBase"}){
          var f=GenericGF.class.getDeclaredField(n);f.setAccessible(true);
          System.out.println(f.getInt(x));
        }
        var exp=GenericGF.class.getDeclaredField("expTable");
        var log=GenericGF.class.getDeclaredField("logTable");
        exp.setAccessible(true);log.setAccessible(true);
        int[] a=(int[])exp.get(x),b=(int[])log.get(x);
        System.out.println(a!=b);
        System.out.println(a.length);System.out.println(b.length);
        System.out.println(a[0]+a[1]+b[0]+b[1]);
      }
    }""")
    compiler = record_process((str(java), *JVM_LIMITS, "--module", "jdk.compiler/com.sun.tools.javac.Main",
                               "-proc:none", "-encoding", "UTF-8", "-source", "21", "-target", "21",
                               "-classpath", str(tmp_path), "-d", str(tmp_path), str(source), str(observer)),
                              tmp_path, "compile", 20)
    assert compiler[0] == 0, compiler
    actual = record_process((str(java), *JVM_LIMITS, "-cp", str(tmp_path), "PccArrayFieldObserve"),
                            tmp_path, "execute", 20)
    assert actual == (0,b"258\n13\n2\n1\n3\ntrue\n2\n2\n0\n",b"")
    assert source.read_bytes() == ARRAY_FIELD_CONSTRUCTOR.encode()
    assert tool_identity(java) == before


@pytest.mark.parametrize("mutation", ("size-value", "size-token", "dimension-binding", "duplicate-edge"))
def test_array_field_constructor_rechecks_exact_current_bound_and_edges(mutation):
    from pcc.frontends.java.source_lowering import SourceLowerer
    from pcc.frontends.java.source_project import SourceProject
    from pcc.frontends.java.source_syntax import SourceParser
    program = SourceParser(ARRAY_FIELD_CONSTRUCTOR, "GenericGF.java").parse()
    project = SourceProject([program]).analyze()
    ctor = program.constructors[0]
    if mutation == "size-value":
        program.fields[0].initializer.children[1].constant = 65537
    elif mutation == "size-token":
        program.fields[0].initializer.children[1].value = "65537"
    elif mutation == "dimension-binding":
        ctor.body.children[3].children[0].children[0].symbol = ctor.parameters[0]
    else:
        ctor.body.children.append(ctor.body.children[3])
    with pytest.raises(UnsupportedJava):
        SourceLowerer(program, "x86_64-unknown-linux-gnu", project.programs).lower(("run", "()I"))


@pytest.mark.parametrize("count", (0, 65536))
def test_array_field_constructor_bounds_admit_only_exact_literal_endpoints(count, monkeypatch):
    forbid_bytecode_or_external_owner(monkeypatch)
    source = ("class A{private final int value;private final int[] data;"
              "private A(int n){this.value=n;data=new int[n];}"
              "static final A X=new A("+str(count)+");static int run(){return X.data.length;}}")
    program = compile_source(source)
    assert program.managed_runtime and program.emit_object().startswith(b"\x7fELF")
    assert "@pcc_rt_managed_ref_store" in str(program.module)


# Unchanged original paired-loop prefix; reference fields and methods remain
# excluded rather than approximated by this reduced source program.
TABLE_LOOP_PREFIX = """    int x = 1;
    for (int i = 0; i < size; i++) {
      expTable[i] = x;
      x *= 2; // 2 (the polynomial x) is a primitive element
      if (x >= size) {
        x ^= primitive;
        x &= size - 1;
      }
    }
    for (int i = 0; i < size - 1; i++) {
      logTable[expTable[i]] = i;
    }
"""
TABLE_LOOP_CASES = (
    ("AZTEC_DATA_12", "0b1000001101001", 4096, 1),
    ("AZTEC_DATA_10", "0b10000001001", 1024, 1),
    ("AZTEC_DATA_6", "0b1000011", 64, 1),
    ("AZTEC_PARAM", "0b10011", 16, 1),
    ("QR_CODE_FIELD_256", "0b100011101", 256, 0),
    ("DATA_MATRIX_FIELD_256", "0b100101101", 256, 1),
    ("EMPTY", "-1", 0, 1),
    ("SINGLE", "-1", 1, 1),
    ("ODD", "-2147483648", 3, 1),
)
TABLE_LOOP_CONSTRUCTOR = ARRAY_FIELD_CONSTRUCTOR.replace(
    "    logTable = new int[size];\n", "    logTable = new int[size];\n" + TABLE_LOOP_PREFIX
).replace(
    "  private static final int[] ORDER = {0};", "".join(
        "  public static final GenericGF " + name + " = new GenericGF(" + primitive + ", " +
        str(size) + ", " + str(base) + ");\n"
        for name, primitive, size, base in TABLE_LOOP_CASES
    ) + "  private static final int[] ORDER = {0};"
).replace(
    "  static int order(){return ORDER[0];}",
    "  static int order(){return ORDER[0];}\n  static GenericGF table(int n){" +
    "".join("if(n==" + str(i) + ")return " + case[0] + ";" for i, case in enumerate(TABLE_LOOP_CASES)) +
    "return null;}"
)


def expected_gf_tables(primitive, size):
    exp, log = [0] * size, [0] * size
    x = 1
    for i in range(size):
        exp[i] = x
        x *= 2
        if x >= size:
            x = (x ^ primitive) & (size - 1)
    for i in range(size - 1):
        log[exp[i]] = i
    return exp, log


def test_zxing_original_paired_table_loops_owned_ir(monkeypatch):
    import hashlib
    from pathlib import Path
    original = (Path(__file__).resolve().parents[2] /
        "projects/zxing-3.5.4/core/src/main/java/com/google/zxing/common/reedsolomon/GenericGF.java").read_bytes()
    assert hashlib.sha256(original).hexdigest() == "512a921b17327a5f4228a203e8dc73cb8c9dff9d6f9a8a9094afd5654aa4a982"
    assert TABLE_LOOP_PREFIX.encode() in original and TABLE_LOOP_PREFIX in TABLE_LOOP_CONSTRUCTOR
    for name, primitive, size, base in TABLE_LOOP_CASES[:6]:
        declaration = "public static final GenericGF " + name + " = new GenericGF(" + primitive + ", " + str(size) + ", " + str(base) + ");"
        assert declaration.encode() in original and declaration in TABLE_LOOP_CONSTRUCTOR
    forbid_bytecode_or_external_owner(monkeypatch)
    program = compile_source(TABLE_LOOP_CONSTRUCTOR, filename="GenericGF.java")
    assert program.managed_runtime and program.emit_object().startswith(b"\x7fELF")
    text = str(program.module)
    assert "java_gf_exp_test" in text and "java_gf_log_test" in text
    assert "icmp slt i32" in text and "icmp sge i32" in text
    assert "@pcc_rt_managed_ref_load" in text and "@pcc_rt_managed_ref_store" in text
    assert "py_cpy_" not in text


@pytest.mark.parametrize("old,new", (
    ("int x = 1;", "int x = 2;"),
    ("int x = 1;", "int primitive = 1;"),
    ("i < size; i++", "i <= size; i++"),
    ("i < size; i++", "i < size; i--"),
    ("expTable[i] = x;", "logTable[i] = x;"),
    ("expTable[i] = x;", "expTable[i+1] = x;"),
    ("x *= 2;", "x *= 3;"),
    ("if (x >= size)", "if (x > size)"),
    ("x &= size - 1;", "x &= size;"),
    ("logTable[expTable[i]] = i;", "logTable[expTable[i]+1] = i;"),
    ("i < size - 1; i++", "i < size; i++"),
    ("logTable[expTable[i]] = i;", "expTable[logTable[i]] = i;"),
    ("logTable = new int[size];", "logTable = new int[primitive];"),
))
def test_zxing_paired_loop_boundary_fails_closed_before_ir(old, new, monkeypatch):
    from pcc.frontends.java.source_lowering import SourceLowerer
    monkeypatch.setattr(SourceLowerer, "lower", lambda *_: pytest.fail("unproved loops reached IR"))
    with pytest.raises(JavaError):
        static_source(TABLE_LOOP_CONSTRUCTOR.replace(old, new, 1), filename="GenericGF.java")


@pytest.mark.parametrize("mutation", ("condition", "index", "mask", "local-binding"))
def test_zxing_paired_loop_revalidates_actual_ast(mutation):
    from pcc.frontends.java.source_lowering import SourceLowerer
    from pcc.frontends.java.source_project import SourceProject
    from pcc.frontends.java.source_syntax import SourceParser
    program = SourceParser(TABLE_LOOP_CONSTRUCTOR, "GenericGF.java").parse()
    project = SourceProject([program]).analyze()
    local, first, second = program.constructors[0].body.children[-3:]
    if mutation == "condition":
        first.children[1].value = "<="
    elif mutation == "index":
        second.children[3].children[0].children[0].children[1].kind = "integer"
    elif mutation == "mask":
        first.children[3].children[2].children[1].children[1].children[0].children[0].value = "primitive"
    else:
        local.symbol = program.constructors[0].parameters[0]
    with pytest.raises(UnsupportedJava):
        SourceLowerer(program, "x86_64-unknown-linux-gnu", project.programs).lower(("run", "()I"))


@pytest.mark.integration
@pytest.mark.xdist_group(name="java-raw-reference")
@pytest.mark.pcc_gate(unavailable=None if os.environ.get("PCC_JAVA_RAW_REFERENCE") else
                      "select an existing development JDK with PCC_JAVA_RAW_REFERENCE")
def test_zxing_paired_loop_identical_source_selected_jdk(tmp_path):
    from pathlib import Path
    from tests.java.test_source_raw_reference import JVM_LIMITS, record_process, tool_identity
    java = Path(os.environ["PCC_JAVA_RAW_REFERENCE"]).resolve(strict=True)
    before = tool_identity(java)
    source = tmp_path / "GenericGF.java"
    source.write_bytes(TABLE_LOOP_CONSTRUCTOR.encode())
    observer = tmp_path / "PccTableObserve.java"
    observer.write_text("""public class PccTableObserve {
      public static void main(String[] args) throws Exception {
        var exp=GenericGF.class.getDeclaredField("expTable");exp.setAccessible(true);
        var log=GenericGF.class.getDeclaredField("logTable");log.setAccessible(true);
        for(int i=0;i<""" + str(len(TABLE_LOOP_CASES)) + """;i++){
          var x=GenericGF.table(i);
          int[] a=(int[])exp.get(x),b=(int[])log.get(x);
          System.out.println(a!=b);
          System.out.println(java.util.Arrays.toString(a));
          System.out.println(java.util.Arrays.toString(b));
        }
      }
    }""")
    compiler = record_process((str(java), *JVM_LIMITS, "--module", "jdk.compiler/com.sun.tools.javac.Main",
                               "-proc:none", "-encoding", "UTF-8", "-source", "21", "-target", "21",
                               "-classpath", str(tmp_path), "-d", str(tmp_path), str(source), str(observer)),
                              tmp_path, "compile", 20)
    assert compiler[0] == 0, compiler
    actual = record_process((str(java), *JVM_LIMITS, "-cp", str(tmp_path), "PccTableObserve"), tmp_path, "execute", 20)
    expected = []
    for _, primitive, size, _ in TABLE_LOOP_CASES:
        a, b = expected_gf_tables(int(primitive, 0), size)
        expected.extend(("true", str(a), str(b)))
    assert actual == (0, ("\n".join(expected)+"\n").encode(), b"")
    assert source.read_bytes() == TABLE_LOOP_CONSTRUCTOR.encode() and tool_identity(java) == before


# Closed original projects: shared descriptor/trace edges, not full ZXing.
NOMINAL_FIELD_SOURCES = {
    "Leaf.java": """final class Leaf {
 private final int n;
 private Leaf(int n) { this.n = n; }
 static Leaf make(int n) { return new Leaf(n); }
}""",
    "Box.java": """final class Box {
 private final int value;
 private final Box child;
 private Box(int value, Box child) { this.value = value; this.child = child; }
 static final Box BASE = new Box(7,null);
 static final Box ROOT = new Box(42,BASE);
 static Box make(Box value) { return new Box(10,value); }
 static Box get() { return ROOT.child; }
 public static int run() {
    Box a = get();
    Box b = make(a);
    if (a != BASE || b == a || BASE.child != null || ROOT.value != 42) return 0;
    return 42;
 }
}""",
    "Cross.java": """final class Cross {
 private final Leaf first;
 private final Leaf second;
 private Cross(Leaf first, Leaf second) { this.first = first; this.second = second; }
 static Cross make(Leaf x) { return new Cross(x,x); }
 static Cross fresh() { return new Cross(Leaf.make(42),null); }
}""",
}


def test_nominal_final_fields_use_traced_slots_and_own_arguments(monkeypatch):
    from pcc.frontends.java.artifact import method_symbol
    forbid_bytecode_or_external_owner(monkeypatch)
    compiled = compile_sources(NOMINAL_FIELD_SOURCES, entry_class="Box")
    assert compiled.managed_runtime
    text = str(compiled.module)
    assert "[i64 1, i64 4, i64 0, i64 4, i64 1, i64 0]" in text
    assert "[i64 1, i64 0, i64 0, i64 1, i64 2, i64 0]" in text
    fresh = compiled.module.globals[method_symbol("Cross", "fresh", "()LCross;")].render()
    assert fresh.index("@pcc_rt_managed_alloc") < fresh.index(method_symbol("Leaf", "make", "(I)LLeaf;")) < fresh.index("@pcc_rt_managed_ref_store")
    stores = [line for line in fresh.splitlines() if "call" in line and "@pcc_rt_managed_ref_store" in line]
    assert len(stores) == 2 and "i64 0" in stores[0] and "i64 1" in stores[1]
    assert "@pcc_rt_managed_data" not in fresh
    owner = "Box".encode().hex()
    init = compiled.module.globals["__pcc_java_static_" + owner + "_initialize"].render()
    assert init.count("@pcc_rt_managed_ref_store") == 2
    for block in init.split("\n\n"):
        if block.startswith("java_object_reference_store_failed"):
            assert block.count("@pcc_rt_managed_drop") == 2
            assert "@pcc_rt_java_class_publish" in block and "i32 0)" in block
            assert "unreachable" in block
    read = compiled.module.globals[method_symbol("Box", "get", "()LBox;")].render()
    assert "@pcc_rt_managed_ref_load" in read
    assert "@pcc_rt_managed_data" not in read
    assert "java_object_reference_load_failed" in read
    run = compiled.module.globals[compiled.entry_symbol].render()
    assert "@pcc_rt_managed_identity_equal" in run and "@pcc_rt_managed_drop" in run
    assert compiled.emit_object().startswith(b"\x7fELF")


@pytest.mark.parametrize("old,new", (
    ("final class Box", "class Box"),
    ("private final Box child;", "private Box child;"),
    ("this.child = child;", "this.child = child; this.child = child;"),
    ("this.child = child;", "child = child;"),
    ("this.child = child;", "this.child = null;"),
    ("Box child) {", "Leaf child) {"),
    ("private final Box child;", "private final Missing child;"),
    ("private final Box child;", "private final Box<Box> child;"),
    ("return ROOT.child;", "return BASE.child.child;"),
    ("return ROOT.child;", "Box x=null; return x.child;"),
))
def test_nominal_final_fields_reject_unproved_shapes_before_ir(old, new, monkeypatch):
    from pcc.frontends.java.source_lowering import SourceLowerer
    sources = dict(NOMINAL_FIELD_SOURCES)
    assert old in sources["Box.java"]
    sources["Box.java"] = sources["Box.java"].replace(old, new, 1)
    monkeypatch.setattr(SourceLowerer, "lower", lambda *_: pytest.fail("unproved nominal field reached IR"))
    with pytest.raises(JavaError):
        static_sources(sources, entry_class="Box")


@pytest.mark.integration
@pytest.mark.xdist_group(name="java-raw-reference")
@pytest.mark.pcc_gate(unavailable=None if os.environ.get("PCC_JAVA_RAW_REFERENCE") else
                      "select an existing development JDK with PCC_JAVA_RAW_REFERENCE")
def test_nominal_final_fields_identical_sources_selected_jdk(tmp_path):
    from pathlib import Path
    from tests.java.test_source_raw_reference import JVM_LIMITS, record_process, tool_identity
    java = Path(os.environ["PCC_JAVA_RAW_REFERENCE"]).resolve(strict=True)
    before = tool_identity(java)
    originals = dict(NOMINAL_FIELD_SOURCES)
    originals["PccNominalObserve.java"] = """class PccNominalObserve {
 public static void main(String[] args) throws Exception {
   if (Box.run() != 42) throw new AssertionError();
   Cross x = Cross.fresh();
   var first = Cross.class.getDeclaredField("first"); first.setAccessible(true);
   var second = Cross.class.getDeclaredField("second"); second.setAccessible(true);
   if (first.get(x) == null || second.get(x) != null) throw new AssertionError();
   Leaf leaf = Leaf.make(42);
   Cross alias = Cross.make(leaf);
   if (first.get(alias) != leaf || second.get(alias) != leaf) throw new AssertionError();
   System.out.print(Box.run());
 }
}"""
    for name, source in originals.items():
        (tmp_path / name).write_bytes(source.encode())
    command = (str(java), *JVM_LIMITS, "-m", "jdk.compiler/com.sun.tools.javac.Main",
               "-proc:none", "-encoding", "UTF-8", "-source", "21", "-target", "21",
               "-classpath", str(tmp_path), "-d", str(tmp_path),
               *(str(tmp_path / name) for name in originals))
    assert record_process(command, tmp_path, "compile", 20)[0] == 0
    assert record_process((str(java), *JVM_LIMITS, "-cp", str(tmp_path), "PccNominalObserve"),
                          tmp_path, "execute", 20) == (0, b"42", b"")
    assert all((tmp_path / name).read_bytes() == source.encode() for name, source in originals.items())
    assert tool_identity(java) == before


@pytest.mark.parametrize("mutation", ("field-binding", "parameter-binding", "argument-type", "null-lineage"))
def test_nominal_final_fields_recheck_actual_bound_source(mutation):
    from pcc.frontends.java.source_lowering import SourceLowerer
    from pcc.frontends.java.source_project import SourceProject
    from pcc.frontends.java.source_syntax import Node, SourceParser
    from pcc.frontends.java.source_types import ClassType
    program = SourceParser(NOMINAL_FIELD_SOURCES["Box.java"], "Box.java").parse()
    project = SourceProject([program]).analyze()
    constructor = program.constructors[0]
    root = next(field for field in program.fields if field.token.text == "ROOT")
    if mutation == "field-binding":
        constructor.body.children[1].symbol = constructor.body.children[0].symbol
    elif mutation == "parameter-binding":
        constructor.body.children[1].children[0].symbol = constructor.parameters[0]
    elif mutation == "argument-type":
        root.initializer.children[1].dtype = ClassType("Unrelated")
    else:
        root.initializer = Node("null", root.initializer.token, dtype="null")
    with pytest.raises(UnsupportedJava):
        SourceLowerer(program, "x86_64-unknown-linux-gnu", project.programs).lower(("run", "()I"))


# First independent, valid mixed-field prerequisite of ZXing's original
# GenericGF/GenericGFPoly layout. It does not claim the original cross-class
# constructor, array argument, receiver methods or project gate.
MIXED_MANAGED_FIELDS = """final class Mixed {
 private final Mixed child;
 private final int[] data;
 private final int value;
 private Mixed(int value, Mixed child, int size) {
   this.value = value;
   this.child = child;
   this.data = new int[size];
 }
 static final Mixed BASE = new Mixed(7,null,2);
 static final Mixed ROOT = new Mixed(30,BASE,5);
 static Mixed root() { return ROOT; }
 static Mixed base() { return BASE; }
 static Mixed fresh(Mixed child) { return new Mixed(30,child,5); }
 static int run() {
   if (ROOT.child != BASE || BASE.child != null) return 0;
   return ROOT.value + BASE.value + ROOT.data.length;
 }
}"""


@pytest.mark.parametrize("array_first", (False, True))
def test_mixed_managed_fields_share_exact_traced_slot_plane(array_first, monkeypatch):
    from pcc.frontends.java.artifact import method_symbol
    from pcc.frontends.java.source_syntax import SourceParser
    from pcc.frontends.java.source_project import SourceProject
    from pcc.frontends.java.source_static_constructors import native_constructor_plan
    source = MIXED_MANAGED_FIELDS
    if array_first:
        source = source.replace(" private final Mixed child;\n private final int[] data;",
                                " private final int[] data;\n private final Mixed child;")
    forbid_bytecode_or_external_owner(monkeypatch)
    program = SourceParser(source, "Mixed.java").parse()
    SourceProject([program]).analyze()
    plan = native_constructor_plan(program, program.constructors[0])
    assert [(field.token.text, offset, parameter) for field, offset, parameter in plan] == [
        ("value", 0, 0), ("child", int(array_first), 1), ("data", int(not array_first), 2)]
    compiled = compile_source(source, filename="Mixed.java")
    assert compiled.managed_runtime
    assert "[i64 1, i64 4, i64 0, i64 4, i64 2, i64 0]" in str(compiled.module)
    fresh = compiled.module.globals[method_symbol("Mixed", "fresh", "(LMixed;)LMixed;")].render()
    stores = [line for line in fresh.splitlines() if "call" in line and "@pcc_rt_managed_ref_store" in line]
    assert len(stores) == 2
    assert "i64 " + str(int(array_first)) in stores[0]
    assert "i64 " + str(int(not array_first)) in stores[1]
    # Allocation failure drops the cloned nominal argument and parent; store
    # failure also drops the newly allocated array. No reference is released
    # twice on a successful path or hidden inside raw payload.
    for label, count in (("java_object_array_allocation_failed", 2),
                         ("java_object_array_store_failed", 3)):
        block = next(block for block in fresh.split("\n\n") if block.startswith(label))
        assert block.count("@pcc_rt_managed_drop") == count and "unreachable" in block
    run = compiled.module.globals[compiled.entry_symbol].render()
    reads = [line for line in run.splitlines() if "call" in line and "@pcc_rt_managed_ref_load" in line]
    assert len(reads) == 3 and "i64 " + str(int(not array_first)) in reads[-1]
    assert compiled.emit_object().startswith(b"\x7fELF")


@pytest.mark.parametrize("old,new", (
    ("final class Mixed", "class Mixed"),
    ("private final Mixed child;", "private Mixed child;"),
    ("this.child = child;", "child = child;"),
    ("this.child = child;", "this.child = child; this.child = child;"),
    ("this.data = new int[size];", "this.data = new int[value+size];"),
    ("new Mixed(30,BASE,5)", "new Mixed(30,BASE,-1)"),
    ("new Mixed(30,BASE,5)", "new Mixed(30,BASE,65537)"),
    ("this.data = new int[size];", "this.data = new int[size]; this.value = value;"),
))
def test_mixed_managed_fields_keep_incomplete_or_unproved_constructors_closed(old,new,monkeypatch):
    from pcc.frontends.java.source_lowering import SourceLowerer
    assert old in MIXED_MANAGED_FIELDS
    monkeypatch.setattr(SourceLowerer, "lower", lambda *_: pytest.fail("unproved mixed constructor reached IR"))
    with pytest.raises(JavaError):
        static_source(MIXED_MANAGED_FIELDS.replace(old,new,1), filename="Mixed.java")


def test_mixed_managed_fields_revalidates_array_and_nominal_binding():
    from pcc.frontends.java.source_lowering import SourceLowerer
    from pcc.frontends.java.source_project import SourceProject
    from pcc.frontends.java.source_syntax import SourceParser
    for mutation in ("array-length-binding", "reference-field-binding"):
        program = SourceParser(MIXED_MANAGED_FIELDS, "Mixed.java").parse()
        project = SourceProject([program]).analyze()
        constructor = program.constructors[0]
        if mutation == "array-length-binding":
            constructor.body.children[2].children[0].children[0].symbol = constructor.parameters[0]
        else:
            constructor.body.children[1].symbol = constructor.body.children[2].symbol
        with pytest.raises(UnsupportedJava):
            SourceLowerer(program, "x86_64-unknown-linux-gnu", project.programs).lower(("run","()I"))
