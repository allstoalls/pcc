"""What the managed object domain rejects, and how.

GAPS are valid Java programs outside the domain: each keeps a stable
``java.unsupported.*`` code at the construct itself. INVALID programs are
errors of the Java language: they never carry a capability code. Both reach
the object domain because the static domain does not have ``new Object()``.
"""
import pytest

from pcc.frontends.java import JavaError, UnsupportedJava, compile_source, compile_sources


def program(body="", members="", imports=""):
    return (imports + "class P{static Object o=new Object();static int zero(){return 0;}"
            "static int run(){" + body + "return 42;}" + members + "}")


GAPS = {
    "try": (program("try{zero();}finally{}"), "runtime-statements", "try statements require shared exception unwinding"),
    "synchronized": (program("synchronized(o){}"), "runtime-statements", "synchronized statements require shared exception"),
    "generic-method-inference": (program("pair(o,o);", members="static <T> T pair(T a,T b){return a;}"),
                                 "generic-declarations", "multiple lower-bound constraints"),
    "bounded-parameter": (program(members="static class B<T extends Number>{}"), "generic-declarations", "bounded type parameters"),
    "unchecked-cast": (program("Box<String> b=(Box<String>)o;", "static class Box<T>{T t;}"), "generic-declarations", "heap-pollution"),
    "inner-class": (program(members="class I{}"), "member-types", "enclosing instance"),
    "enum": (program(members="enum E{A}"), "member-types", "enum declarations"),
    "anonymous-class": (program("Object x=new Object(){};"), "member-types", "anonymous class"),
    "local-class": (program("class L{}"), "local-types", "local class"),
    "method-reference": (program("Runnable r=P::zero;"), "object-expressions", "method references"),
    "class-literal": (program("Object c=P.class;"), "object-expressions", "class literals"),
    "get-class": (program("Object c=o.getClass();"), "implicit-type-metadata", "getClass"),
    "record-pattern": (program("if(o instanceof Point(int x)){}"), "object-expressions", "record patterns"),
    "switch-expression": (program("int k=switch(zero()){default->1;};"), "switch-expressions", "value-producing"),
    "string-switch": (program('switch("a"){case "a":}'), "runtime-statements", "hashed label"),
    "volatile": (program(members="static volatile int v;"), "special-method-modifiers", "memory model"),
    "synchronized-method": (program(members="synchronized void s(){}"), "special-method-modifiers", "monitors"),
    "array-clone": (program("int[] a=new int[1].clone();"), "array-model-shape", "owned array copy"),
    "double-array": (program("double[] a=new double[1];"), "array-model-shape", "floating array components"),
    "double-text": (program('double d=zero();String s=""+d;'), "string-literals", "owned decimal conversion"),
    "double-box": (program("double d=zero();Object b=d;"), "implicit-type-metadata", "owned decimal conversion"),
    "finalize": (program(members="static class F{protected void finalize(){}}"), "implicit-type-metadata", "finalize"),
    "unowned-type": (program(imports="import java.util.TreeMap;"), "source-dependency", "java.util.TreeMap"),
    "unowned-method": (program('int k="a".codePointAt(0);'), "implicit-type-metadata", "no method codePointAt"),
    "on-demand-import": (program(imports="import java.awt.*;"), "source-dependency", "supplied source for package java.awt"),
}

INVALID = {
    "assign-incompatible": (program('Integer i="s";'), "converted"),
    "generic-invariance": (program("List<Object> l=new ArrayList<String>();",
                                   imports="import java.util.List;import java.util.ArrayList;"), "converted"),
    "primitive-type-argument": (program("Box<int> b=null;", "static class Box<T>{T t;}"), "reference"),
    "impossible-cast": (program('Integer i=(Integer)"s";'), "cast"),
    "impossible-instanceof": (program('Integer i=1;boolean b=i instanceof String;'), "instanceof"),
    "final-field-assignment": (program("new F().n=2;", "static class F{final int n=1;}"), "final"),
    "final-field-unassigned": (program(members="static class F{final int n;}"), "final"),
    "final-field-twice": (program(members="static class F{final int n;F(){n=1;n=2;}}"), "final"),
    "abstract-instantiation": (program("new A();", "static abstract class A{}"), "abstract"),
    "unimplemented-method": (program(members="static class R implements Runnable{}"), "run"),
    "weaker-access": (program(members="static class R implements Runnable{void run(){}}"), "access"),
    "final-override": (program(members="static class A{final void f(){}}static class B extends A{void f(){}}"), "final"),
    "return-type-clash": (program(members="static class A{int f(){return 1;}}static class B extends A{long f(){return 1;}}"), "return"),
    "false-override": (program(members="static class A{@Override void f(){}}"), "override"),
    "wider-throws": (program(members="static class A{void f(){}}static class B extends A{void f()throws Exception{}}"), "throw"),
    "extends-final": (program(members="static class S extends String{}"), "final"),
    "extends-interface": (program(members="static class S extends Runnable{}"), "class expected here"),
    "cyclic-inheritance": (program(members="static class A extends B{}static class B extends A{}"), "cyclic"),
    "no-default-super-constructor": (program(members="static class A{A(int n){}}static class B extends A{}"), "constructor"),
    "unreported-exception": (program("throw new Exception();"), "unreported exception"),
    "unreported-in-lambda": (program("Runnable r=()->{throw new Exception();};"), "unreported exception"),
    "throw-non-throwable": (program("throw new Object();"), "Throwable"),
    "unreachable-after-throw": (program(members="static int f(){throw new RuntimeException();return 1;}"), "unreachable"),
    "missing-return": (program(members="static int f(){if(zero()==0)return 1;}"), "return"),
    "instance-from-static": (program("int k=n;", "int n;"), "static"),
    "this-from-static": (program("Object t=this;"), "this"),
    "captured-variable-changes": (program("int k=1;k++;Runnable r=()->{int j=k;};"), "effectively final"),
    "lambda-without-target": (program("Object r=()->{};"), "lambda"),
    "lambda-arity": (program("Runnable r=x->{};"), "parameter"),
    "ambiguous-overload": (program("f(null);", "static void f(String s){}static void f(Integer i){}"), "ambiguous"),
    "no-applicable-method": (program('f("s");', "static void f(int i){}"), "f"),
    "private-member": ({"P.java": program("int k=new Q().n;"), "Q.java": "class Q{private int n;}"}, "accessible"),
    "protected-member-of-another-package": (
        {"P.java": program("return q.B.f();"), "q/B.java": "package q;public class B{protected static int f(){return 2;}}"}, "accessible"),
    "package-class-of-another-package": (
        {"P.java": program("return q.B.f();"), "q/B.java": "package q;class B{public static int f(){return 2;}}"}, "accessible"),
    "duplicate-label": (program("switch(zero()){case 1:case 1:}"), "duplicate"),
    "compare-unrelated": (program('boolean b="s"==Integer.valueOf(1);'), "compar"),
    "missing-member": (program("int k=new Q().m;", "static class Q{}"), "m"),
}


def rejection(sources):
    with pytest.raises(JavaError) as caught:
        if isinstance(sources, str):
            compile_source(sources, filename="P.java")
        else:
            compile_sources(sources, entry_class="P")
    assert "P.java:1:" in str(caught.value) or "requires supplied source for" in str(caught.value)
    return caught.value


@pytest.mark.parametrize("name", GAPS)
def test_a_valid_program_outside_the_domain_keeps_a_stable_code(name):
    sources, code, message = GAPS[name]
    error = rejection(sources)
    assert isinstance(error, UnsupportedJava) and error.code == "java.unsupported." + code, (str(error), error.code)
    assert message in str(error)


@pytest.mark.parametrize("name", INVALID)
def test_an_invalid_program_is_an_error_and_not_a_capability_gap(name):
    sources, message = INVALID[name]
    error = rejection(sources)
    assert type(error) is JavaError, (str(error), error.code)
    assert message in str(error)
