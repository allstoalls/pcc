"""N4659 [iosfwd.syn] and the transition to a complete stream type."""

import pytest

from pcc.frontends.cpp import CppDiagnostic
from tests.cpp.test_cpp_string_declaration import parse
from tests.cpp.darwin_execution import (
    REFERENCE_UNAVAILABLE, TARGET, UNAVAILABLE, run_owned_cpp, run_reference_cpp,
)
from pcc.frontends.cpp.driver import preprocess_cpp


@pytest.mark.parametrize("target", ("x86_64-unknown-linux-gnu", "aarch64-unknown-linux-gnu",
                                   "arm64-apple-darwin", "x86_64-pc-windows-msvc"))
def test_stream_aliases_retain_their_incomplete_template_identity(target):
    parser = parse("""
#include <iosfwd>
#include <string>
#include <iosfwd>
using Out = std::basic_ostream<char, std::char_traits<char> >;
using WIn = std::basic_istream<wchar_t>;
using Buf = std::basic_streambuf<char>;
std::ostream& print(std::ostream&, unsigned);
""", target)
    std = parser.scope.names["std"].namespace_scope
    for name, alias in (("ostream", "Out"), ("wistream", "WIn"), ("streambuf", "Buf")):
        stream = std.names[name].dtype
        assert stream is parser.scope.names[alias].dtype
        assert not stream.complete
        assert stream.template_arguments[1].template_origin is std.names["char_traits"]


def test_forward_declaration_does_not_provide_storage():
    with pytest.raises(CppDiagnostic):
        parse("#include <iosfwd>\nint f(){return sizeof(std::ostream);}")


PROGRAM = """
#include <iosfwd>
using Before = std::basic_ostream<char>;
std::ostream& put_number(Before& out);
#include <ostream>
#include <iosfwd>
std::ostream& put_number(std::ostream& out) { return out << 42; }
struct Sink : std::streambuf {
    Sink(char* p) { setp(p, p+2); }
};
int cpp_test_entry() {
    char bytes[2] = {};
    Sink sink(bytes);
    Before stream(&sink);
    if (&put_number(stream) != &stream) return 0;
    return (bytes[0] - '0') * 10 + (bytes[1] - '0');
}
"""


@pytest.mark.pcc_gate(unavailable=UNAVAILABLE)
def test_definition_completes_existing_stream_instances(tmp_path, monkeypatch):
    source = preprocess_cpp(PROGRAM, target_triple=TARGET, source_name="forward.cpp")
    assert run_owned_cpp([("forward.cpp", source)], tmp_path, monkeypatch) == 42


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=REFERENCE_UNAVAILABLE)
def test_reference_stream_program(tmp_path):
    assert run_reference_cpp([("forward.cpp", PROGRAM)], tmp_path) == 42
