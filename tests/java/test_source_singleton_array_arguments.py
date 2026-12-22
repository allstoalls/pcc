"""Fresh literal int[] final static-call arguments, not the ZXing cycle."""
import hashlib
import os
from pathlib import Path

import pytest

from pcc.frontends.java import JavaError, UnsupportedJava, compile_source
from pcc.frontends.java.artifact import method_symbol
from tests.java.test_source_frontend import forbid_bytecode_or_external_owner
from tests.java.static_domain import static_source

ROOT = Path(__file__).resolve().parents[2]
UPSTREAM = ROOT / ("projects/zxing-3.5.4/core/src/main/java/"
                   "com/google/zxing/common/reedsolomon/GenericGF.java")
UPSTREAM_SHA = "512a921b17327a5f4228a203e8dc73cb8c9dff9d6f9a8a9094afd5654aa4a982"


def singleton_source():
    original = UPSTREAM.read_bytes()
    assert hashlib.sha256(original).hexdigest() == UPSTREAM_SHA
    def exact_array(fragment):
        begin = original.index(fragment)
        actual = original[begin:begin+len(fragment)]
        return actual[actual.index(b"new int"):actual.index(b"});")+1].decode()
    zero, one = (exact_array(fragment) for fragment in (
        b"zero = new GenericGFPoly(this, new int[]{0});",
        b"one = new GenericGFPoly(this, new int[]{1});"))
    # The literal array expressions are unchanged original tokens; this
    # authored ordinary static caller is not a Poly constructor or cycle.
    return """class SingletonArrays {
 static final int[] ORDER={0};
 static int mark(int n){ORDER[0]=ORDER[0]*10+n;return n;}
 static int[] forward(int tag,int[] coefficients){
   if(tag==1){ORDER[0]=ORDER[0]*10+2;}
   return coefficients;
 }
 static int[] forward(long tag,int[] coefficients){return coefficients;}
 static int[] zero(){ORDER[0]=0;return forward(mark(1),""" + zero + """);}
 static int[] one(){return forward(0,""" + one + """);}
 static int[] minimum(){return forward(0,new int[]{0x80000000});}
 static int[] maximum(){return forward(0,new int[]{2147483647});}
 static int order(){return ORDER[0];}
 static int nonnull(int[] a){return a!=null?7:0;}
 static int consume(){return nonnull(new int[]{1});}
 static void sink(int[] a){}
 static void discard(){sink(new int[]{0});}
 static int run(){int[] a=zero(),b=one();return a!=b && order()==12 && consume()==7?42:0;}
}"""


def test_original_singleton_literals_lower_with_real_owned_argument_lifetime(monkeypatch):
    source = singleton_source()
    forbid_bytecode_or_external_owner(monkeypatch)
    program = compile_source(source, filename="SingletonArrays.java")
    assert program.managed_runtime
    assert program.emit_object().startswith(b"\x7fELF")
    zero = program.module.globals[method_symbol("SingletonArrays","zero","()[I")].render()
    mark = method_symbol("SingletonArrays","mark","(I)I")
    forward = method_symbol("SingletonArrays","forward","(I[I)[I")
    assert zero.index("@" + mark) < zero.index("@pcc_rt_managed_alloc") < zero.index("@" + forward) < zero.index("@pcc_rt_managed_drop")
    assert "java_array_allocation_failed" in zero and "pcc_debug_fatal_py" in zero
    assert zero.count("@pcc_rt_managed_alloc") == 1 and zero.count("@pcc_rt_managed_drop") == 1
    alias = program.module.globals[forward].render()
    assert "@pcc_rt_managed_clone" in alias
    for name, descriptor in (("consume","()I"), ("discard","()V")):
        body = program.module.globals[method_symbol("SingletonArrays",name,descriptor)].render()
        assert body.count("@pcc_rt_managed_alloc") == 1 and body.count("@pcc_rt_managed_drop") == 1


INVALID = (
    "static int f(int[] a,int n){return n;} static int run(){return f(new int[]{0},1);}",
    "static int f(int[] a,int[] b){return 42;} static int run(){int[] a={1};return f(a,new int[]{0});}",
    "static int f(int[] a,int[] b){return 42;} static int run(){return f(new int[]{0},new int[]{1});}",
    "static int f(int[] a){return 42;} static int run(){return f(new int[1]);}",
    "static int f(int[] a){return 42;} static int run(){return f(new int[]{});}",
    "static int f(int[] a){return 42;} static int run(){return f(new int[]{0,1});}",
    "static int f(int[] a){return 42;} static int run(){return f(new int[]{1+1});}",
    "static int f(int[] a){return 42;} static int run(){return f(new int[]{1L});}",
    "static int[] run(){return new int[]{0};}",
    "static int f(int[] a){return 42;} static int run(){return f((new int[]{0}));}",
    "static int f(long[] a){return 42;} static int run(){return f(new long[]{0});}",
    "static int f(int a){return 42;} static int run(){return f(new int[]{0});}",
    "static final int X=f(new int[]{0});static int f(int[] a){return 42;}static int run(){return 42;}",
    "static int f(int[] a){return 42;} static int run(){return A.f(new int[]{0});}",
    "private A(int n){} static int run(){new A(new int[]{0});return 42;}",
)


@pytest.mark.parametrize("fragment", INVALID)
def test_unowned_array_argument_shapes_stay_rejected_before_ir(fragment, monkeypatch):
    from pcc.frontends.java.source_lowering import SourceLowerer
    monkeypatch.setattr(SourceLowerer,"lower",lambda *_:pytest.fail("unowned argument reached IR"))
    with pytest.raises(JavaError):
        static_source("class A{"+fragment+"}")


@pytest.mark.parametrize("mutation", ("literal-value","literal-type","literal-token","marker-type","position","formal-owner","overload"))
def test_last_argument_revalidates_actual_typed_ast(mutation):
    from pcc.frontends.java.source_lowering import SourceLowerer
    from pcc.frontends.java.source_project import SourceProject
    from pcc.frontends.java.source_syntax import SourceParser
    from pcc.frontends.java.source_types import ArrayType
    program = SourceParser(singleton_source(), "SingletonArrays.java").parse()
    project = SourceProject([program]).analyze()
    zero = next(method for method in program.methods if method.token.text=="zero")
    pending = list(zero.body.children)
    call = None
    while pending:
        node = pending.pop()
        if node.kind=="call" and node.value=="forward":
            call = node
            break
        pending.extend(node.children)
    assert call is not None
    argument = call.children[-1]
    literal = argument.children[0].children[0]
    if mutation=="literal-value":
        literal.constant = 1
    elif mutation=="literal-type":
        literal.dtype = "long"
    elif mutation=="literal-token":
        literal.value = "1"
    elif mutation=="marker-type":
        argument.dtype = ArrayType("long")
    elif mutation=="position":
        call.children.reverse()
    elif mutation=="formal-owner":
        call.symbol = next(method for method in program.methods if method.token.text=="nonnull")
    else:
        call.symbol = next(method for method in program.methods if method.token.text=="forward"
                           and method.parameter_types[0]=="long")
    with pytest.raises(UnsupportedJava):
        SourceLowerer(program,"x86_64-unknown-linux-gnu",project.programs).lower(("run","()I"))


@pytest.mark.integration
@pytest.mark.xdist_group(name="java-raw-reference")
@pytest.mark.pcc_gate(unavailable=None if os.environ.get("PCC_JAVA_RAW_REFERENCE") else
                      "select an existing development JDK with PCC_JAVA_RAW_REFERENCE")
def test_singleton_argument_identical_source_selected_jdk(tmp_path):
    from tests.java.test_source_raw_reference import JVM_LIMITS, record_process, tool_identity
    java = Path(os.environ["PCC_JAVA_RAW_REFERENCE"]).resolve(strict=True)
    before = tool_identity(java)
    source = tmp_path / "SingletonArrays.java"
    text = singleton_source()
    source.write_bytes(text.encode())
    observer = tmp_path / "PccSingletonObserve.java"
    observer.write_text("""public class PccSingletonObserve {
      public static void main(String[] args) {
        for(int i=0;i<8;i++){
          int[] a=SingletonArrays.zero(),b=SingletonArrays.one();
          int[] c=SingletonArrays.minimum(),d=SingletonArrays.maximum();
          System.gc();
          System.out.println(a!=b && b!=c && c!=d && a!=c && a!=d && b!=d);
          System.out.println(a.length+","+b.length+","+c.length+","+d.length);
          System.out.println(a[0]+","+b[0]+","+c[0]+","+d[0]);
          System.out.println(SingletonArrays.order());
          SingletonArrays.discard();
          System.out.println(SingletonArrays.consume());
        }
        System.out.println(SingletonArrays.run());
      }
    }""")
    built = record_process((str(java),*JVM_LIMITS,"--module","jdk.compiler/com.sun.tools.javac.Main",
                            "-proc:none","-encoding","UTF-8","-source","21","-target","21",
                            "-classpath",str(tmp_path),"-d",str(tmp_path),str(source),str(observer)),
                           tmp_path,"compile",20)
    assert built[0]==0,built
    actual = record_process((str(java),*JVM_LIMITS,"-cp",str(tmp_path),"PccSingletonObserve"),
                            tmp_path,"execute",20)
    expected = (b"true\n1,1,1,1\n0,1,-2147483648,2147483647\n12\n7\n"*8+b"42\n")
    assert actual==(0,expected,b"")
    assert source.read_bytes()==text.encode() and tool_identity(java)==before
