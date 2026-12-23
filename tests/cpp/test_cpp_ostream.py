"""N4659 [over.match.oper], [class.protected], [streambuf.put.area],
[ostream.inserters.arithmetic], [ostream.unformatted] and [ostream.inserters.character].
"""
from hashlib import sha256
from pathlib import Path

import pytest

from pcc.frontends.cpp import CppDiagnostic, CppParser
from pcc.frontends.cpp.driver import preprocess_cpp
from tests.cpp.darwin_execution import (
    REFERENCE_UNAVAILABLE, TARGET, UNAVAILABLE, run_owned_cpp, run_reference_cpp,
)


def highway_insertions():
    """Exercise the three original functions outside the rest of Highway."""
    header = Path(__file__).resolve().parents[2] / (
        "projects/numpy-2.4.4/numpy/_core/src/highway/hwy/base.h")
    text = header.read_bytes().replace(b"\r\n", b"\n")
    assert sha256(text).hexdigest() == "a0cceeea8ee396b5c59663985d9b8dda91f15f223efd797ac6aba9932781d169"
    source = text.decode()
    prefix = "static inline HWY_MAYBE_UNUSED std::ostream& operator<<"
    assert source.count(prefix) == 3
    return "\n".join(prefix + part[:part.index("\n}") + 2] for part in source.split(prefix)[1:])


BUFFER = """
#include <ostream>
#include <streambuf>
struct Sink : std::streambuf {
    Sink(char *p, int n) { setp(p, p + n); }
    int size() const { return int(this->pptr() - pbase()); }
};
"""

HIGHWAY = """
#include <string>
#include <stdint.h>
#define HWY_MAYBE_UNUSED __attribute__((unused))
namespace hwy {
struct uint128_t { uint64_t lo; uint64_t hi; };
struct K64V64 { uint64_t value; uint64_t key; };
struct K32V32 { uint32_t value; uint32_t key; };
""" + highway_insertions() + """
}
int cpp_test_entry() {
    char data[128];
    Sink sink(data, 128);
    std::ostream os(&sink);
    hwy::uint128_t a{42, 18446744073709551615ULL};
    hwy::K64V64 b{6, 98};
    hwy::K32V32 c{4294967295U, 0};
    os << a << b << c << ':' << 0 << ':' << (-9223372036854775807LL - 1);
    const char *expected = "[hi=18446744073709551615,lo=42][k=98,v=6][k=0,v=4294967295]:0:-9223372036854775808";
    if (!os.good() || os.rdbuf() != &sink) return 1;
    for (int i = 0; i < sink.size(); ++i)
        if (data[i] != expected[i]) return 2;
    return expected[sink.size()] == 0 ? 42 : 3;
}
"""

FULL = """
int cpp_test_entry() {
    char data[4] = {0, 0, 0, 'x'};
    Sink sink(data, 3);
    std::ostream os(&sink);
    os.put('a').write("bcd", 3) << 314;
    if (!os.bad() || !os.fail() || sink.size() != 3) return 1;
    if (data[0] != 'a' || data[1] != 'b' || data[2] != 'c' || data[3] != 'x') return 2;
    std::ostream disconnected(nullptr);
    disconnected << "not written";
    return disconnected.bad() ? 42 : 3;
}
"""

SHIFTS = """
struct Shift {
    int value;
    Shift &operator<<(int n) { value = 10 * value + n; return *this; }
};
int operator>>(const Shift &s, int n) { return s.value >> n; }
Shift &select(Shift &s, int *n) { *n = 4; return s; }
int cpp_test_entry() {
    Shift s{0};
    int n = 0;
    select(s, &n) << n << 2;
    return s >> 0;
}
"""

INHERITED = """
using OutBase = std::ostream;
struct Output : OutBase {
    Output(std::streambuf *buf) : OutBase(buf) {}
};
int cpp_test_entry() {
    char area[4] = {};
    Sink sink(area, 4);
    Output stream(&sink);
    stream << 42;
    stream << '!';
    if (!stream.good() || sink.size() != 3 || area[2] != '!') return 1;
    return (area[0] - '0') * 10 + (area[1] - '0');
}
"""

HIDING = """
struct Parent { int n; int operator+(int value) const { return n + value; } };
struct Middle : Parent {};
struct Child : Middle { int operator+(long value) const { return n + value + 10; } };
int cpp_test_entry() {
    Middle a;
    a.n = 10;
    Child b;
    b.n = 20;
    return (a + 1) + (b + 1);
}
"""

BASE_NAMESPACE = """
namespace protocol {
    struct Base { int value; };
    int read(Base &in) { return in.value; }
}
struct Middle : protocol::Base {};
struct Child : Middle {};
int cpp_test_entry() {
    Child item;
    item.value = 42;
    return read(item);
}
"""

PROGRAMS = {"highway": BUFFER + HIGHWAY, "full": BUFFER + FULL, "shifts": SHIFTS,
            "inherited": BUFFER + INHERITED, "hiding": HIDING,
            "base-namespace": BASE_NAMESPACE}


@pytest.mark.parametrize("name", PROGRAMS)
@pytest.mark.pcc_gate(unavailable=UNAVAILABLE)
def test_native_output(name, tmp_path, monkeypatch):
    source = preprocess_cpp(PROGRAMS[name], target_triple=TARGET, source_name="test.cpp")
    assert run_owned_cpp([("test.cpp", source)], tmp_path, monkeypatch) == 42


@pytest.mark.parametrize("target", ["x86_64-unknown-linux-gnu", "aarch64-unknown-linux-gnu"])
def test_formatted_output_on_other_targets(target):
    source = "#include <ostream>\nvoid f(std::ostream &o, double d) { o << d << 1.5f << true << &d; }"
    CppParser(target).parse(preprocess_cpp(source, target_triple=target))


@pytest.mark.integration
@pytest.mark.parametrize("name", PROGRAMS)
@pytest.mark.pcc_gate(unavailable=REFERENCE_UNAVAILABLE)
def test_reference_output(name, tmp_path):
    assert run_reference_cpp([("test.cpp", PROGRAMS[name])], tmp_path) == 42


@pytest.mark.parametrize("source", [
    "struct B{int n;private:int operator+(int i){return i;}}; struct D:B{}; int f(D& d){return d+1;}",
    "struct B{int n;int operator+(int i){return i;}}; class D: B{}; int f(D& d){return d+1;}",
    "struct B{protected:void f(){}}; struct D:B{void g(B*b){b->f();}};",
    "struct B{protected:void f(){}}; struct D:B{}; void g(D*d){d->f();}",
    "struct B{private:void f(){}}; struct D:B{void g(){f();}};",
    "struct B{void f(){} protected:void f(int){}}; struct D:B{}; void g(D*d){d->f(1);}",
])
def test_access_uses_selected_overload_and_original_object(source):
    with pytest.raises(CppDiagnostic) as error:
        CppParser(TARGET).parse(source)
    assert error.value.code == "cpp.member-access"


def test_qualified_protected_call_through_derived_object():
    CppParser(TARGET).parse("struct B{protected:int f(){return 42;}};"
                            "struct D:B{int g(D*d){return d->B::f();}};")
