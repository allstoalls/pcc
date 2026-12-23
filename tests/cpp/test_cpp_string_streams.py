"""C++17 [stringbuf], [ostringstream], [streambuf.pub.get], [streambuf.virt.get]."""

import pytest

from pcc.frontends.cpp import CppDiagnostic, CppParser
from pcc.frontends.cpp.driver import preprocess_cpp
from tests.cpp.darwin_execution import (
    REFERENCE_UNAVAILABLE, TARGET, UNAVAILABLE, run_owned_cpp, run_reference_cpp,
)


HEADER = "#include <iosfwd>\n#include <sstream>\n#include <sstream>\n"
PROGRAMS = {
    "grow-while-reading": HEADER + """
int cpp_test_entry() {
    std::stringbuf buffer;
    std::streambuf *p = &buffer;
    std::ostream out(p);
    if (p->sgetc() != -1 || p->sbumpc() != -1) return 1;
    out << 42 << "!" << static_cast<char>(0);
    if (p->sgetc() != '4' || p->sbumpc() != '4') return 2;
    for (int i = 0; i < 150; ++i) out.put(static_cast<char>(i));
    if (!out.good() || p->sbumpc() != '2' || p->snextc() != 0) return 3;
    char dest[152];
    if (p->sgetn(dest, 152) != 151 || dest[0] != 0) return 4;
    for (int i = 0; i < 150; ++i)
        if (static_cast<unsigned char>(dest[i + 1]) != i) return 5;
    if (p->sgetc() != -1) return 6;
    out.put(static_cast<char>(255));
    return p->sbumpc() == 255 ? 42 : 7;
}
""",
    "output-mode": HEADER + """
int cpp_test_entry() {
    std::ostringstream out;
    std::ostream &base = out;
    if (!out.good() || out.rdbuf() != base.rdbuf()) return 1;
    for (int i = 0; i < 100; ++i) out << "value=" << i;
    std::stringbuf *buf = out.rdbuf();
    if (buf->sgetc() != -1 || buf->sputn("xy", 2) != 2) return 2;
    return base.good() && buf->pubsync() == 0 ? 42 : 3;
}
""",
    "input-and-output-mode": HEADER + """
int cpp_test_entry() {
    std::ostringstream out(std::ios_base::in);
    std::stringbuf *buf = out.rdbuf();
    out << -42;
    if (buf->sbumpc() != '-' || buf->sgetc() != '4') return 1;
    char tail[3];
    if (buf->sgetn(tail, 3) != 2 || tail[0] != '4' || tail[1] != '2') return 2;
    std::stringbuf input(std::ios_base::in);
    return input.sputc('x') == -1 && input.sgetc() == -1 ? 42 : 3;
}
""",
    "contents": HEADER + """
struct Half { float v; operator float() const { return v; } };
std::ostream &operator<<(std::ostream &out, const Half &h) { return out << (float)h; }
int cpp_test_entry() {
    std::ostringstream out;
    if (out.str().size() != 0) return 1;
    out << Half{7} << ' ' << 0.1f << ' ' << 1.0 / 3 << ' ' << 1e100 << ' ' << -2.5L << ' ' << true
        << ' ' << (short)-3 << ' ' << (unsigned short)65535 << ' ' << 1234567.0 << ' ' << 100000.0
        << ' ' << 0.0001 << ' ' << 0.00001 << ' ' << 1e308 * 10;
    std::string text = out.str();
    out << "more";
    if (text != "7 0.1 0.333333 1e+100 -2.5 1 -3 65535 1.23457e+06 100000 0.0001 1e-05 inf") return 2;
    if (out.str() != text.append("more")) return 3;
    std::ostringstream address;
    address << static_cast<const void *>(&out);
    return address.str().size() > 2 ? 42 : 4;
}
""",
    "get-area": HEADER + """
struct Feed : std::streambuf {
    char data[2];
    int calls;
    Feed() : calls(0) {}
    int underflow() override {
        if (calls++) return -1;
        data[0] = 40;
        data[1] = 2;
        setg(data, data, data + 2);
        return data[0];
    }
};
int cpp_test_entry() {
    Feed f;
    std::streambuf *buf = &f;
    int first = buf->sbumpc();
    if (buf->in_avail() != 1 || buf->sgetc() != 2) return 1;
    int second = buf->sbumpc();
    return buf->sbumpc() == -1 && f.calls == 2 ? first + second : 2;
}
""",
}


@pytest.mark.parametrize("case", PROGRAMS)
@pytest.mark.pcc_gate(unavailable=UNAVAILABLE)
def test_owned_string_stream(case, tmp_path, monkeypatch):
    source = preprocess_cpp(PROGRAMS[case], target_triple=TARGET, source_name="stream.cpp")
    assert run_owned_cpp([("stream.cpp", source)], tmp_path, monkeypatch) == 42


@pytest.mark.integration
@pytest.mark.parametrize("case", PROGRAMS)
@pytest.mark.pcc_gate(unavailable=REFERENCE_UNAVAILABLE)
def test_reference_string_stream(case, tmp_path):
    assert run_reference_cpp([("stream.cpp", PROGRAMS[case])], tmp_path) == 42


@pytest.mark.parametrize("name", ["wstringbuf", "wostringstream"])
def test_wide_streams_cannot_use_narrow_storage(name):
    text = preprocess_cpp(HEADER + "int f() { return sizeof(std::" + name + "); }",
                          target_triple=TARGET)
    with pytest.raises(CppDiagnostic) as rejected:
        CppParser(target_triple=TARGET).parse(text)
    assert rejected.value.code == "cpp.static-assertion-failed"
