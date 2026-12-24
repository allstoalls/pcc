"""JLS 14.30.1 type patterns of instanceof, and the scope of their variables (JLS 6.3).

patterns/expected.json records OpenJDK 26.0.2 on patterns/Patterns.java
(javac --release 21), without stack-trace lines. The snippets below were
accepted and rejected by the same compiler.
"""
import json
from pathlib import Path

import pytest

from pcc.frontends.java import JavaError, UnsupportedJava, compile_source
from tests.java.object_execution import UNAVAILABLE, compile_and_link, run_call

HERE = Path(__file__).parent / "patterns"
SOURCES = {"features/Patterns.java": (HERE / "Patterns.java").read_text(encoding="utf-8")}
EXPECTED = json.loads((HERE / "expected.json").read_text(encoding="utf-8"))


@pytest.mark.xdist_group(name="java-object-executables")
@pytest.mark.pcc_gate(unavailable=UNAVAILABLE)
def test_patterns_behave_as_on_the_reference_jvm(tmp_path):
    executable = compile_and_link(SOURCES, "features.Patterns", tmp_path)
    for selector, expected in enumerate(EXPECTED):
        seen = run_call(executable, selector)
        assert (seen.status, seen.output, seen.errors) == (
            expected["status"], expected["output"], expected["errors"]), selector
        if not seen.status:
            again = run_call(executable, selector, rounds=3)
            assert again.status == 0 and again.growth == (0, 0), (selector, again.growth)


def program(body):
    return ('class P{static Object o="abc";static String S="defg";static int zero(){return 0;}'
            "static int run(){" + body + "}}")


GUARD = "if(!(o instanceof String s))"


@pytest.mark.parametrize("body", [
    "return o instanceof String s&&s.length()>0?1:0;",
    "return !(!(o instanceof String s))&&(s.length()>0)?1:0;",
    "return !(o instanceof String s)||s.isEmpty()?1:0;",
    "return !(o instanceof String s)||s.isEmpty()||!(o instanceof Object t)||t==s?1:0;",
    "return !(o instanceof String s)?0:s.length();",
    GUARD + "{return 0;}else{return s.length();}",
    GUARD + "throw new IllegalStateException();return s.length();",
    "if(o instanceof String s){zero();}else{return 1;}return s.length();",
    "if(!(o instanceof String s)||s.isEmpty())return 0;return s.length();",
    "while(!(o instanceof String s)){o=S;}return s.length();",
    "do{o=S;}while(!(o instanceof String s));return s.length();",
    "for(;!(o instanceof String s);){o=S;}return s.length();",
    "L:while(!(o instanceof String s)){o=S;}return s.length();",
    "L:while(!(o instanceof String s)){o=S;if(zero()==0)break L;}return 1;",
    "if(o instanceof String s){zero();}if(o instanceof String s){return s.length();}return 0;",
    "if(o instanceof String s)return s.length();else if(o instanceof Integer s)return s;return 0;",
    "{" + GUARD + "return 0;}String s=\"a\";return s.length();",
    "if(o instanceof String S)return S.length();return S.length();",
    "switch(zero()){case 0:" + GUARD + "return 0;return s.length();default:return 2;}",
    "switch(zero()){case 0:" + GUARD + "return 0;case 1:" + GUARD + "return 0;return s.length();default:return 2;}",
    "if(S instanceof Object p)return p.hashCode();return 0;",
    "boolean b=o instanceof String s==true;return b?1:0;",
])
def test_a_variable_is_in_scope_where_its_match_succeeded(body):
    compile_source(program(body))


@pytest.mark.parametrize("body", [
    "return o instanceof String s||s.isEmpty()?1:0;",
    "return !(o instanceof String s)&&s.isEmpty()?1:0;",
    "return (o instanceof String s)==true&&s.isEmpty()?1:0;",
    "return o instanceof String s?0:s.length();",
    "if(o instanceof String s){return 0;}else{return s.length();}",
    "if(o instanceof String s){zero();}return s.length();",
    GUARD + "{zero();}return s.length();",
    GUARD + "{zero();}else{zero();}return s.length();",
    "if(!(o instanceof String s)&&zero()==0)return 0;return s.length();",
    "if(zero()==0)" + GUARD + "return 0;return s.length();",
    "while(!(o instanceof String s)){if(zero()==0)break;}return s.length();",
    "L:while(!(o instanceof String s)){if(zero()==0)break L;}return s.length();",
    "do{if(zero()==0)break;}while(!(o instanceof String s));return s.length();",
    "do{s.length();}while(o instanceof String s);return 0;",
    "assert !(o instanceof String s):s.length();return 0;",
    "assert o instanceof String s;return s.length();",
    "boolean b=o instanceof String s;return s.length();",
    "switch(zero()){case 0:" + GUARD + "return 0;case 1:return s.length();default:return 2;}",
])
def test_a_variable_is_not_in_scope_elsewhere(body):
    with pytest.raises(JavaError, match="qualifier s: neither a variable"):
        compile_source(program(body))


@pytest.mark.parametrize("body, message", [
    ("return o instanceof String s&&S instanceof String s?1:0;", "already in scope"),
    ("return o instanceof String s||S instanceof String s?1:0;", "already introduced: s"),
    ("return !(o instanceof String s)&&!(S instanceof String s)?1:0;", "already introduced: s"),
    ("boolean b=o instanceof String s?zero()==0:S instanceof String s;return 0;", "already introduced: s"),
    ("boolean b=zero()==0?o instanceof String s:S instanceof String s;return 0;", "already introduced: s"),
    ('String s="";return o instanceof String s?1:0;', "already in scope"),
    (GUARD + '{return 0;}String s="";return 1;', "already in scope"),
    ("if(o instanceof String s){int s=1;}return 1;", "already in scope"),
    ('if(o instanceof final String s){s="x";}return 0;', "final local"),
    ('if(o instanceof String s){s="a";java.util.function.IntSupplier f=()->s.length();}return 0;', "effectively final"),
    ("Integer i=1;return i instanceof String s?1:0;", "incompatible instanceof types"),
    ("return zero() instanceof Integer s?1:0;", "incompatible instanceof types"),
    ("return o instanceof final String?1:0;", "requires a variable name"),
])
def test_invalid_patterns_are_language_errors(body, message):
    with pytest.raises(JavaError, match=message) as caught:
        compile_source(program(body))
    assert not isinstance(caught.value, UnsupportedJava), caught.value


def test_a_class_of_static_methods_can_start_with_a_type_test():
    """The static domain hands the program on instead of reporting a syntax error."""
    compile_source("class P{static int size(Object i){if(i instanceof String s){return s.length();}return 0;}"
                   'static int run(){return size("abc");}}')


@pytest.mark.parametrize("body, message, code", [
    ("return o instanceof Point(int x)?x:0;", "record patterns", "object-expressions"),
    ("return o instanceof java.util.List list?1:0;", "raw type", "generic-declarations"),
])
def test_patterns_outside_the_domain_name_their_capability(body, message, code):
    with pytest.raises(UnsupportedJava, match=message) as caught:
        compile_source(program(body))
    assert caught.value.code == "java.unsupported." + code
