"""C++17 [streambuf.virt.put], [streambuf.pub.put], [streambuf.virt.buffer]."""

import pytest

from pcc.frontends.cpp.driver import preprocess_cpp
from tests.cpp.darwin_execution import (
    REFERENCE_UNAVAILABLE, TARGET, UNAVAILABLE, run_owned_cpp, run_reference_cpp,
)


CASES = {
    "pending-then-overflow": """
#include <ostream>
struct Sink : std::streambuf {
    char area[2];
    int last;
    Sink() : last(0) { setp(area, area + 2); }
    int overflow(int c) override {
        if (last != 0) return -1;
        last = c;
        return c;
    }
};
int cpp_test_entry() {
    Sink sink;
    std::ostream out(&sink);
    out.write("ab", 2);
    if (sink.last || sink.area[0] != 'a' || sink.area[1] != 'b') return 1;
    out.put(static_cast<char>(255));
    if (!out.good() || sink.last != 255) return 2;
    out.put('d');
    return out.bad() && sink.last == 255 ? 42 : 3;
}
""",
    "override-and-sync": """
#include <ostream>
struct Sink : std::streambuf {
    int total;
    Sink() : total(0) {}
    std::streamsize xsputn(const char *s, std::streamsize n) override {
        for (std::streamsize i = 0; i < n; ++i) total += s[i];
        return n;
    }
    int sync() override { total += 1; return 0; }
};
int cpp_test_entry() {
    Sink sink;
    std::streambuf *base = &sink;
    std::ostream out(base);
    const char bytes[3] = {10, 0, 31};
    out.write(bytes, 3);
    if (!out.good() || base->pubsync() != 0) return 2;
    return sink.total;
}
""",
    "short-write": """
#include <ostream>
struct Limited : std::streambuf {
    int count;
    Limited() : count(0) {}
    int overflow(int c) override {
        if (count >= 2) return -1;
        ++count;
        return c;
    }
};
int cpp_test_entry() {
    Limited sink;
    std::streambuf &base = sink;
    if (base.pubsync() || base.sputn("abc", 3) != 2) return 1;
    std::ostream out(&sink);
    out << 123;
    return out.fail() && sink.count == 2 ? 42 : 2;
}
""",
    "implicit-destructor-and-argument-effects": """
#include <streambuf>
int calls = 0;
int next(int n) { ++calls; return n; }
struct Sink : std::streambuf {
    int seen;
    Sink(char *p, int n) { setp(p, p + next(n)); seen = n; setp(p, p + n++); seen = seen * 10 + n; }
};
int cpp_test_entry() {
    char area[4];
    Sink sink(area, 2);
    std::streambuf &base = sink;
    if (calls != 1 || sink.seen != 23) return 1;
    return base.sputn("abc", 3) == 2 && area[1] == 'b' ? 42 : 2;
}
""",
}


@pytest.mark.parametrize("case", CASES)
@pytest.mark.pcc_gate(unavailable=UNAVAILABLE)
def test_owned_streambuf_dispatch(case, tmp_path, monkeypatch):
    source = preprocess_cpp(CASES[case], target_triple=TARGET, source_name="dispatch.cpp")
    assert run_owned_cpp([("dispatch.cpp", source)], tmp_path, monkeypatch) == 42


@pytest.mark.integration
@pytest.mark.parametrize("case", CASES)
@pytest.mark.pcc_gate(unavailable=REFERENCE_UNAVAILABLE)
def test_reference_streambuf_dispatch(case, tmp_path):
    assert run_reference_cpp([("dispatch.cpp", CASES[case])], tmp_path) == 42
