"""Canonical C++17 string template declarations and lazy class completion."""
from pathlib import Path
import subprocess

import pytest

from pcc.backend.owned_object_emit import emit_owned_object
from pcc.driver.project import TranslationUnit
from pcc.frontends.c.evaluator.c_evaluator import CEvaluator
from pcc.frontends.cpp import CppDiagnostic, CppParser
from pcc.frontends.cpp.driver import preprocess_cpp

TARGET = "x86_64-unknown-linux-gnu"


def parse(source, target=TARGET):
    parser = CppParser(target_triple=target)
    parser.parse(preprocess_cpp(source, target_triple=target))
    return parser


@pytest.mark.parametrize("target", (TARGET, "aarch64-unknown-linux-gnu", "arm64-apple-darwin",
                                    "x86_64-pc-windows-msvc"))
def test_real_std_string_alias_is_canonical_default_specialization(target):
    parser = parse("""
#include <string>
#include <string>
using Explicit = std::basic_string<char, std::char_traits<char>, std::allocator<char> >;
using Short = std::basic_string<char>;
using ExplicitWide = std::basic_string<wchar_t, std::char_traits<wchar_t>, std::allocator<wchar_t> >;
""", target)
    std = parser.scope.names["std"].namespace_scope
    string = std.names["string"].dtype
    wide = std.names["wstring"].dtype
    assert string is parser.scope.names["Explicit"].dtype is parser.scope.names["Short"].dtype
    assert wide is parser.scope.names["ExplicitWide"].dtype and wide is not string
    assert string.template_origin is std.names["basic_string"]
    assert string.template_arguments[0] == "char"
    assert string.template_arguments[1].template_origin is std.names["char_traits"]
    assert string.template_arguments[2].template_origin is std.names["allocator"]
    assert string.template_arguments[1].template_arguments == ("char",)
    assert string.template_arguments[2].template_arguments == ("char",)
    # The conversions of <string> and the classes of <stdexcept> complete them.
    assert string.complete is wide.complete is (target != "x86_64-pc-windows-msvc")


def test_class_type_default_substitution_completes_concrete_ordinary_arguments():
    parser=parse("""
template<class T=int, class U=T> struct Pair { T x; U y; };
using Defaults=Pair<>;
using Explicit=Pair<int,int>;
using Mixed=Pair<long>;
using ExplicitMixed=Pair<long,long>;
int width(){return sizeof(Defaults);}
""")
    defaults=parser.scope.names["Defaults"].dtype
    assert defaults is parser.scope.names["Explicit"].dtype
    assert parser.scope.names["Mixed"].dtype is parser.scope.names["ExplicitMixed"].dtype
    assert defaults.complete


def test_class_default_type_pattern_survives_forward_definition_without_redeclaration():
    parser=parse("""
template<class T> struct Traits;
template<class T, class U=Traits<T> > struct Holder;
template<class A, class B> struct Holder { A value; B* traits; };
using Omitted=Holder<int>;
using Explicit=Holder<int,Traits<int> >;
int width(){return sizeof(Omitted);}
""")
    assert parser.scope.names["Omitted"].dtype is parser.scope.names["Explicit"].dtype
    assert parser.scope.names["Omitted"].dtype.complete


def test_incomplete_string_pointer_overloads_emit_real_distinct_symbols(monkeypatch):
    source="""
#include <string>
int classify(std::string*) { return 42; }
int classify(std::wstring*) { return 1; }
extern "C" int entry(void) { std::string* value=nullptr; return classify(value); }
"""
    def forbidden(*args, **kwargs):
        pytest.fail("owned string declaration emission called an external compiler")
    monkeypatch.setattr(subprocess,"Popen",forbidden)
    parser=parse(source)
    aliases=parser.scope.names["std"].namespace_scope.names
    overloads=parser.scope.names["classify"].overloads
    assert len(overloads)==2 and overloads[0].c_name!=overloads[1].c_name
    assert overloads[0].parameters[0].pointee is aliases["string"].dtype
    evaluator=CEvaluator(target_triple=TARGET,backend="self")
    units=evaluator.compile_translation_units([TranslationUnit("string_decl.cpp",None,source)],
        use_compile_cache=False,use_system_cpp=False,frontend_opt_level=0)
    ir=units[0][1]
    assert all("@"+item.c_name+"(" in ir for item in overloads)
    assert emit_owned_object(ir,TARGET)


@pytest.mark.parametrize("tail", ("int f(){return sizeof(std::string);}",
                                  "int f(){std::string s;return 0;}",
                                  "int f(std::string* s){return s->size();}"))
def test_string_operations_complete_the_canonical_declaration(tail):
    parser = parse("#include <string>\n" + tail)
    assert parser.scope.names["std"].namespace_scope.names["string"].dtype.complete


def test_namespace_string_is_constructed_before_main():
    parser = parse("#include <string>\nstd::string value;")
    assert len(parser.dynamic_initializers) == len(parser.destroying_functions) == 1


@pytest.mark.parametrize("source,code", (
    ("template<class T=T> struct Bad;", "cpp.invalid-template-default"),
    ("template<class T=int,class U> struct Bad;", "cpp.invalid-template-default-order"),
    ("template<class T> struct X; template<class T=int> struct X;", "cpp.unsupported.template-default-arguments"),
    ("template<class T> struct X; X<> *p;", "cpp.template-argument-count"),
    ("template<class T> struct X; X<int,int>*p;", "cpp.template-argument-count"),
))
def test_class_type_default_scope_does_not_weaken_unsupported_boundaries(source,code):
    with pytest.raises(CppDiagnostic) as err:
        parse(source)
    assert err.value.code==code


def test_incomplete_string_reference_and_unsupported_unicode_type_remain_truthful():
    from pcc.frontends.cpp.types import unqualified
    parser=parse("#include <string>\nvoid observe(const std::string&);")
    string=parser.scope.names["std"].namespace_scope.names["string"].dtype
    reference=parser.scope.names["observe"].overloads[0].parameters[0]
    assert unqualified(reference.referent) is string
    # This compiler has not declared the distinct C++ Unicode character
    # types. Do not alias u16/u32 strings to unrelated integer types.
    processed=preprocess_cpp("#include <string>\n",target_triple=TARGET)
    if "using u16string" not in processed:
        with pytest.raises(CppDiagnostic):
            parse("#include <string>\nstd::u16string* p;")
