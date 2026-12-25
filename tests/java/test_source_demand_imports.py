"""Type imports on demand, `import p.*;`, in the managed object domain (JLS 7.5.2).

OpenJDK 26 with ``--release 21`` accepts every program of VALID and rejects
every program of INVALID.
"""
import re

import pytest

from pcc.frontends.java import JavaError, compile_sources
from pcc.frontends.java.artifact import method_body_symbol, method_symbol


def main(imports, body, members=""):
    return ("package app;" + imports + "public class M{static Object o=new Object();"
            "public static int run(){" + body + "}" + members + "}")


A = {"p/A": ("package p;public class A{public static int f(){return 7;}"
             "public static class In{public static int g(){return 5;}}"
             "static class Hid{}protected static class Pro{}}")}
OTHER_A = {"q/A": "package q;public class A{public static int f(){return 9;}}"}
VALID = {
    "package-type": ({**A}, main("import p.*;", "return A.f();")),
    "library-package": ({}, main("import java.util.*;", 'List<String> l=new ArrayList<>();l.add("x");Map<String,String> m=new HashMap<>();return l.size()+m.size();')),
    "library-exception": ({}, main("import java.io.*;", "return 1;", 'static void f() throws IOException{throw new IOException("x");}')),
    "java-lang": ({}, main("import java.lang.*;", 'String s="ab";return s.length();')),
    "repeated": ({**A}, main("import p.*;import p.*;import p.A;", "return A.f();")),
    "members-of-a-class": ({**A}, main("import p.A.*;", "return In.g();")),
    "single-shadows": ({**A, **OTHER_A}, main("import p.*;import q.A;", "return A.f();")),
    "same-package-shadows": ({**A, "app/A": "package app;class A{static int f(){return 1;}}"}, main("import p.*;", "return A.f();")),
    "member-shadows": ({**A}, main("import p.*;", "return A.f();", "static class A{static int f(){return 2;}}")),
    "ambiguous-unused": ({**A, **OTHER_A}, main("import p.*;import q.*;", "return 1;")),
    "single-over-java-lang": ({"p/String": "package p;public class String{public static int f(){return 4;}}"}, main("import p.String;", "return String.f();")),
    "hidden-does-not-compete": ({**A, "p/Hidden": "package p;class Hidden{static int f(){return 8;}}", "q/Hidden": "package q;public class Hidden{public static int f(){return 3;}}"}, main("import p.*;import q.*;", "return Hidden.f();")),
    "own-package": ({"app/A": "package app;class A{static int f(){return 1;}}"}, main("import app.*;", "return A.f();")),
    "static-demand-same-member": ({**A}, main("import p.A.*;import static p.A.*;", "return In.g();")),
    "nested-class-uses-import": ({**A}, main("import p.*;", "return N.h();", "static class N{static int h(){return A.f();}}")),
    "variable-obscures": ({**A}, main("import p.*;", 'String A="abc";return A.length();')),
}
INVALID = {
    "member-unimported-owner": ({**A}, main("import p.A.*;", "return A.f();"), "unresolved qualifier A"),
    "member-hidden": ({**A}, main("import p.A.*;", "return 1;", "static Hid h;"), "type Hid is neither"),
    "ambiguous-used": ({**A, **OTHER_A}, main("import p.*;import q.*;", "return A.f();"), "ambiguous on-demand imported type A"),
    "ambiguous-with-java-lang": ({"p/String": "package p;public class String{}"}, main("import p.*;", "return 1;", "static String s;"), "ambiguous on-demand imported type String"),
    "ambiguous-with-library": ({"p/List": "package p;public class List{}"}, main("import p.*;import java.util.*;", "return 1;", "static List l;"), "ambiguous on-demand imported type List"),
    "not-public": ({**A, "p/Hidden": "package p;class Hidden{static int f(){return 8;}}"}, main("import p.*;", "return Hidden.f();"), "unresolved qualifier Hidden"),
    "no-subpackages": ({"p/s/A": "package p.s;public class A{public static int f(){return 7;}}", "p/B": "package p;public class B{}"}, main("import p.*;", "return A.f();"), "unresolved qualifier A"),
    "absent-package": ({}, main("import absent.*;", "return 1;"), "supplied source for package absent"),
    "absent-parent-package": ({"p/s/A": "package p.s;public class A{}"}, main("import p.*;", "return 1;"), "supplied source for package p"),
    "protected-member": ({**A}, main("import p.A.*;", "return 1;", "static Pro h;"), "type Pro is neither"),
    "inherited-member": ({**A, "p/C": "package p;public class C extends A{}"}, main("import p.C.*;", "return In.g();"), "unresolved qualifier In"),
    "private-owner": ({"p/A": "package p;public class A{private static class H{public static class I{}}}"}, main("import p.A.H.*;", "return 1;"), "source class is not accessible: p.A.H"),
}


def compiled(units, text):
    sources = {name + ".java": source for name, source in {**units, "app/M": text}.items()}
    return compile_sources(sources, entry_class="app.M")


@pytest.mark.parametrize("name", VALID)
def test_a_name_resolves_through_the_imported_packages_and_classes(name):
    assert compiled(*VALID[name]).module


@pytest.mark.parametrize("name", INVALID)
def test_an_inaccessible_absent_or_ambiguous_name_is_rejected(name):
    units, text, message = INVALID[name]
    with pytest.raises(JavaError, match=message):
        compiled(units, text)


@pytest.mark.parametrize("name, owner", [
    ("package-type", "p/A"), ("single-shadows", "q/A"), ("same-package-shadows", "app/A"), ("member-shadows", "app/M$A"),
])
def test_an_on_demand_import_shadows_nothing(name, owner):
    """JLS 6.4.1: a nearer declaration or a single-type import comes first."""
    module = compiled(*VALID[name]).module
    public_name = method_symbol("app/M", "run", "()I")
    private_name = method_body_symbol("app/M", "run", "()I")
    public, private = module.globals[public_name], module.globals[private_name]
    assert public.linkage != "internal" and private.linkage == "internal"
    assert public.function_type == private.function_type
    # The public ABI boundary must call this exact private body, never a
    # different import's method or a tail/marked call into a Java handler.
    wrapper = public.render()
    assert "@llvm.pcc.unwind.site(i32 -1)" in wrapper and "tail call" not in wrapper
    assert re.findall(r"call i32 \(\) @(pcc_java_[A-Za-z0-9_]+)\(\)", wrapper) == [private_name]
    # Imported member resolution is in the real Java body, not the thunk.
    called = re.findall(r"call i32 \(\) @(pcc_java_[0-9a-f]+_" + b"f".hex() + r"_[0-9a-f]+(?:_body)?)\(\)",
                        private.render())
    assert called == [method_body_symbol(owner, "f", "()I")]
