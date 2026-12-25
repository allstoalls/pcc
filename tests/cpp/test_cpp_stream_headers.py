"""C++17 [input.output] compared with a reference implementation: formatting, parsing, string and file streams.

N4659 [iostreams.base], [stream.buffers], [iostream.format], [string.streams], [file.streams], [stream.iterators].
"""
import sys

import pytest

from pcc.frontends.cpp import CppDiagnostic, CppParser
from pcc.frontends.cpp.driver import preprocess_cpp
from tests.cpp.darwin_execution import (
    RECORDER, REFERENCE_UNAVAILABLE, UNAVAILABLE, reference_rejects, run_owned_cpp, run_reference_cpp,
)
from tests.cpp.owned_execution import TRAPPING_LIBRARY, compile_host_cpp
from tests.cpp.test_cpp_owned_execution import owned_only

LIBRARY = TRAPPING_LIBRARY
PROGRAMS = (
    ('integer-and-text-output', 1559043886, r'''
#include <iomanip>
#include <limits>
#include <sstream>
#include <string_view>
#ifdef PCC_PORTABLE_STREAM_REFERENCE
#include <type_traits>
#include <cstdio>
#endif
''' + RECORDER + r'''
template<class T> void show(const T &value, std::ios_base::fmtflags flags, int width, int precision = 6, char fill = '.') {
  std::ostringstream o; o.flags(flags); o.width(width); o.precision(precision); o.fill(fill);
  o << value;
#ifdef PCC_PORTABLE_STREAM_REFERENCE
  if constexpr (std::is_same_v<T, bool>) {
    if (flags & std::ios::boolalpha) {
      // libstdc++ pads and resets width; libc++ can insert the unpadded facet name and retain width.
      std::string word = value ? "true" : "false";
      std::string padding(width > (int)word.size() ? width - word.size() : 0, fill);
      std::string padded = (flags & std::ios::left) ? word + padding : padding + word;
      bool ok = (o.str() == padded && o.width() == 0) || (o.str() == word && o.width() == width);
      printf("[bool:%d]%d ", ok, value); return;
    }
  }
  if constexpr (std::is_same_v<T, const void *>) {
    if (!value) {
      // %p's null spelling is not specified. Keep the width, padding and representation checks.
      std::ostringstream plain; plain << value; std::string null = plain.str();
      std::string padded = null + std::string(width > (int)null.size() ? width - null.size() : 0, fill);
      void *decoded = &plain; int consumed = -1;
      bool ok = std::sscanf(null.c_str(), "%p%n", &decoded, &consumed) == 1
             && consumed == (int)null.size() && decoded == nullptr && o.str() == padded;
      printf("[null:%d]%d ", ok, (int)o.width()); return;
    }
  }
#endif
  printf("[%s]%d ", o.str().c_str(), (int)o.width());
}
template<class T> void integers(T value) {
  const std::ios_base::fmtflags bases[] = {std::ios::dec, std::ios::oct, std::ios::hex, std::ios_base::fmtflags(0)};
  const std::ios_base::fmtflags extra[] = {std::ios_base::fmtflags(0), std::ios::showbase, std::ios::showpos | std::ios::uppercase | std::ios::showbase};
  for (int b = 0; b < 4; ++b) for (int e = 0; e < 3; ++e) {
    show(value, bases[b] | extra[e], 0); show(value, bases[b] | extra[e] | std::ios::left, 12);
    show(value, bases[b] | extra[e] | std::ios::internal, 12); show(value, bases[b] | extra[e] | std::ios::right, 12);
  }
  printf("\n");
}
int cpp_test_entry() {
  integers(0); integers(42); integers(-42); integers((short)-1); integers((unsigned short)65535); integers(std::numeric_limits<long long>::min());
  integers(std::numeric_limits<unsigned long long>::max()); integers(-7L); integers(9UL);
  show(1e300, std::ios::fixed, 0, 30); printf("\n");
  show('c', std::ios::left, 4); show("text", std::ios::internal, 8); show(std::string("string"), std::ios::left, 8); show(std::string_view("view"), std::ios::right, 8);
  show(true, std::ios::boolalpha, 6); show(false, std::ios::boolalpha | std::ios::left, 6); show(true, std::ios::dec, 3); show((signed char)65, std::ios::dec, 2); show((unsigned char)66, std::ios::dec, 0);
  show((const void *)0x1234, std::ios::dec, 10); show((const void *)0, std::ios::left, 5); show((const signed char *)"sc", std::ios::dec, 3); show((const unsigned char *)"uc", std::ios::dec, 3); show(nullptr, std::ios::dec, 9);
  printf("\n");
  std::ostringstream o;
  o << std::setw(6) << std::setfill('0') << std::internal << -12 << '|' << std::hex << std::showbase << std::setw(8) << 255 << '|' << std::setbase(8) << 8 << std::setbase(10) << 8 << std::setbase(3) << 8;
  o << std::noshowbase << std::uppercase << std::hex << 255 << std::nouppercase << 255 << std::dec << std::showpos << 1 << std::noshowpos << 1 << std::setprecision(3) << 1.23456 << std::fixed << 1.5 << std::scientific << 1.5 << std::hexfloat << 1.5 << std::defaultfloat << 1.5;
  o << std::showpoint << 1.0 << std::noshowpoint << 1.0 << std::boolalpha << true << std::noboolalpha << true << std::left << std::setw(4) << 1 << std::right << std::setw(4) << 2 << std::setiosflags(std::ios::hex) << 17 << std::resetiosflags(std::ios::hex) << 17;
  printf("%s\n", o.str().c_str());
  char wide[] = "x"; char *pointer = wide; o.str(""); o << pointer << wide << std::ends << 'z' << std::flush << (void *)nullptr;
#ifdef PCC_PORTABLE_STREAM_REFERENCE
  std::ostringstream plain; plain << (void *)nullptr; std::string tail = plain.str(), contents = o.str();
  printf("%d %d\n", contents == std::string("xx\0z", 4) + tail, (int)contents[2]);
#else
  printf("%zu %d\n", o.str().size(), (int)o.str()[2]);
#endif
  std::ostringstream() << "temporary " << 5; printf("%s\n", static_cast<std::ostringstream &&>(std::ostringstream() << "kept " << 5).str().c_str());
  return recorded();
}
'''),
    ('floating-point-output', 917719565, r'''
#include <iomanip>
#include <limits>
#include <sstream>
#include <string_view>
#ifdef PCC_PORTABLE_STREAM_REFERENCE
#include <type_traits>
#include <cstdlib>
#endif
''' + RECORDER + r'''
template<class T> void show(const T &value, std::ios_base::fmtflags flags, int width, int precision = 6, char fill = '.') {
  std::ostringstream o; o.flags(flags); o.width(width); o.precision(precision); o.fill(fill);
  o << value;
#ifdef PCC_PORTABLE_STREAM_REFERENCE
  std::string text = o.str();
  if constexpr (std::is_same_v<T, long double>) {
    if ((flags & std::ios::floatfield) == std::ios::floatfield) {
      // Different mantissas and %La spellings must still round-trip the exact long double.
      std::ostringstream plain; plain.flags(flags); plain.precision(precision); plain << value;
      std::string raw = plain.str(); char *end = nullptr; long double decoded = std::strtold(raw.c_str(), &end);
      bool plus = (flags & std::ios::showpos) != 0, upper = (flags & std::ios::uppercase) != 0;
      std::string padded = raw; size_t pad = width > (int)raw.size() ? width - raw.size() : 0;
      padded.insert(plus && (flags & std::ios::internal) ? 1 : 0, pad, fill);
      bool ok = end == raw.c_str() + raw.size() && decoded == value && (raw[0] == '+') == plus
             && raw.compare(plus ? 1 : 0, 2, upper ? "0X" : "0x") == 0
             && raw.find(upper ? 'P' : 'p') != std::string::npos && text == padded;
      printf("[hex-long-double:%d]%d ", ok, (int)o.width()); return;
    }
  }
  // The libraries disagree on fixed|uppercase infinity case only. Preserve sign, field width and fill.
  if ((flags & std::ios::floatfield) == std::ios::fixed && (flags & std::ios::uppercase)) {
    size_t pos = text.find("inf"); if (pos != std::string::npos) text.replace(pos, 3, "INF");
  }
  printf("[%s]%d ", text.c_str(), (int)o.width());
#else
  printf("[%s]%d ", o.str().c_str(), (int)o.width());
#endif
}
template<class T> void reals(T value) {
  const std::ios_base::fmtflags fields[] = {std::ios_base::fmtflags(0), std::ios::fixed, std::ios::scientific, std::ios::fixed | std::ios::scientific};
  const std::ios_base::fmtflags extra[] = {std::ios_base::fmtflags(0), std::ios::showpoint, std::ios::showpos | std::ios::uppercase | std::ios::internal};
  for (int f = 0; f < 4; ++f) for (int e = 0; e < 3; ++e) { show(value, fields[f] | extra[e], 0); show(value, fields[f] | extra[e], 24, 0); show(value, fields[f] | extra[e], 5, 12); }
  printf("\n");
}
int cpp_test_entry() {
  reals(0.0); reals(-0.0); reals(3.14159265358979); reals(1e100); reals(-2.5e-7f); reals(1.0L / 3); reals(std::numeric_limits<double>::infinity()); reals(-std::numeric_limits<float>::infinity());
  return recorded();
}
'''),
    ('formatted-input', 559343374, r'''
#include <iomanip>
#include <sstream>
#include <limits>
#include <string>
''' + RECORDER + r'''
template<class T> void number(const char *text, std::ios_base::fmtflags flags = std::ios::dec | std::ios::skipws) {
  std::istringstream in(text); in.flags(flags); T value = T(77); in >> value;
  const auto state = in.rdstate(); in.clear(); std::string rest; std::getline(in, rest);
  std::ostringstream shown; shown << std::setprecision(17) << +value;
#ifdef PCC_PORTABLE_STREAM_REFERENCE
  // Validate each whole (value, state, suffix) tuple; do not discard malformed-input observations.
  std::string key(text), result = shown.str(); bool ok = false, variant = true;
  if (flags == std::ios::skipws && key == "x") {
    ok = result == "0" && ((state == std::ios::failbit && rest == "x") ||
         (state == (std::ios::eofbit | std::ios::failbit) && rest.empty()));
  } else if (flags == std::ios::skipws && key == "12abc") {
    ok = (result == "12" && state == std::ios::goodbit && rest == "abc") ||
         (result == "0" && state == (std::ios::eofbit | std::ios::failbit) && rest.empty());
  } else if (key == "0x1.8p3") {
    ok = (result == "0" && state == std::ios::goodbit && rest == "x1.8p3") ||
         (result == "12" && state == std::ios::eofbit && rest.empty());
  } else if (key == "true" && (flags & std::ios::boolalpha)) {
    ok = result == "1" && (state == std::ios::goodbit || state == std::ios::eofbit) && rest.empty();
  } else { variant = false; }
  if (variant) { printf("[%s] input-facet:%d\n", text, ok); return; }
#endif
  printf("[%s] %s %d%d%d [%s]\n", text, shown.str().c_str(), (state & std::ios::eofbit) != 0, (state & std::ios::failbit) != 0, (state & std::ios::badbit) != 0, rest.c_str());
}
int cpp_test_entry() {
  const char *integers[] = {"12", " 34 x", "-5", "+6", "", "  ", "x", "-", "0", "007", "0x1F", "99999999999999999999999", "-99999999999999999999999", "32768", "-32769", "4294967296", "12abc", "0x", "- 5"};
  const std::ios_base::fmtflags bases[] = {std::ios::dec | std::ios::skipws, std::ios::hex | std::ios::skipws, std::ios::oct | std::ios::skipws, std::ios::skipws};
  for (const char *text : integers) for (std::ios_base::fmtflags base : bases) { number<int>(text, base); number<short>(text, base); number<unsigned>(text, base); }
  for (const char *text : integers) { number<unsigned short>(text); number<long>(text); number<unsigned long>(text); number<long long>(text); number<unsigned long long>(text); }
  number<int>(" 5", std::ios::dec);
  const char *reals[] = {"1.5", "-2.25e3 x", ".5", "5.", "1e", "1e+", "", "abc", "0x1.8p3", "1.2.3", "+7", "-", "12,5"};
  for (const char *text : reals) { number<double>(text); number<float>(text); number<long double>(text); }
  number<bool>("1"); number<bool>("0"); number<bool>("2 "); number<bool>("x"); number<bool>("true", std::ios::boolalpha | std::ios::skipws); number<bool>("false z", std::ios::boolalpha); number<bool>("tru", std::ios::boolalpha); number<bool>("fx", std::ios::boolalpha);
  { std::istringstream in("a  b\tcd ef"); char c; in >> c; printf("%c", c); in >> c; printf("%c", c); in >> std::noskipws >> c; printf("[%c]", c); in >> std::skipws >> std::setw(1); std::string s; in >> s; printf("%s %d ", s.c_str(), (int)in.width()); in >> s; printf("%s ", s.c_str()); in >> s; printf("%s %d ", s.c_str(), in.eof()); in >> s; printf("%s %d\n", s.c_str(), in.fail()); }
  { std::istringstream in("abcdefgh ij"); char a[4]; in >> a; printf("%s ", a); in >> std::setw(3) >> a; printf("%s ", a); unsigned char u; signed char s; in >> u >> s; printf("%c%c\n", u, s); }
  { std::istringstream in("one\ntwo;three\n\nlast"); std::string s; while (std::getline(in, s)) printf("<%s>", s.c_str()); printf(" %d%d ", in.eof(), in.fail()); in.clear(); in.seekg(4); std::getline(in, s, ';'); printf("%s %d\n", s.c_str(), (int)in.tellg()); }
  { std::istringstream in("abc\ndef\nghijkl"); char b[8]; in.getline(b, 8); printf("%s %d ", b, (int)in.gcount()); in.get(b, 3); printf("%s %d ", b, (int)in.gcount()); in.get(b, 8); printf("%s %d ", b, (int)in.gcount()); in.get(b, 8); printf("[%s] %d %d ", b, (int)in.gcount(), in.fail()); in.clear(); printf("%d ", in.get()); in.getline(b, 4); printf("%s %d %d ", b, (int)in.gcount(), in.fail()); in.clear(); in.getline(b, 4); printf("%s %d %d%d\n", b, (int)in.gcount(), in.fail(), in.eof()); }
  { std::istringstream in("0123456789"); char b[16]; in.read(b, 4); printf("%d ", (int)in.gcount()); in.ignore(2); printf("%c ", in.peek()); in.putback('5'); in.unget(); int ch = in.get(); printf("%c %d ", ch, (int)in.gcount()); printf("%d ", (int)in.readsome(b, 2)); in.ignore(100, '8'); int count = (int)in.gcount(); printf("%d %c ", count, in.peek()); in.read(b, 9); printf("%d %d%d ", (int)in.gcount(), in.eof(), in.fail()); in.clear(); int next = in.peek(); printf("%d %d%d\n", next, in.eof(), in.fail()); }
  { std::istringstream in("x y"); in.putback('z'); printf("%d ", in.fail()); std::ostringstream o; in.clear(); in >> o.rdbuf(); printf("%s %d ", o.str().c_str(), in.eof()); in.clear(); in >> o.rdbuf(); printf("%d ", in.fail()); std::istringstream d("ab,cd"); d.get(*o.rdbuf(), ','); printf("%s %d\n", o.str().c_str(), (int)d.gcount()); }
  { std::istringstream in("  \n 5"); in >> std::ws; printf("%c ", in.peek()); int n; in >> n; in >> std::ws; printf("%d %d%d\n", n, in.eof(), in.fail()); }
  { void *p = &p; std::ostringstream o; o << p; std::istringstream in(o.str()); void *q = nullptr; in >> q; printf("%d\n", p == q); }
  { std::string word("old"); std::istringstream(" fresh") >> word; printf("%s ", word.c_str()); std::istringstream("") >> word; printf("%s ", word.c_str()); int n = 0; std::istringstream("9") >> n; printf("%d\n", n); }
  { std::istringstream in("\"a \\\"q\\\" \\\\ b\" plain 'x''y'"); std::string a, b, c; in >> std::quoted(a) >> std::quoted(b) >> std::quoted(c, '\'', '\''); printf("%s|%s|%s\n", a.c_str(), b.c_str(), c.c_str()); std::ostringstream o; const std::string k = "k\"k"; o << std::setw(8) << std::quoted(k) << std::quoted("s$s", '$', '!') << std::quoted(std::string_view("v")); printf("%s\n", o.str().c_str()); }
  return recorded();
}
'''),
    ('states-exceptions-and-buffers', 323385376, r'''
#include <iostream>
#include <iomanip>
#include <sstream>
#include <stdexcept>
''' + RECORDER + r'''
struct Failing : std::streambuf { int calls = 0; int overflow(int) override { ++calls; throw std::runtime_error("full"); } int sync() override { return -1; } int underflow() override { throw 5; } };
struct Small : std::streambuf { char room[4]; Small() { setp(room, room + 4); } };
struct Counting : std::stringbuf { int syncs = 0; int sync() override { ++syncs; return 0; } };
struct Money { int cents; };
std::ostream &operator<<(std::ostream &o, const Money &m) { const std::ios_base::fmtflags f = o.flags(); const char c = o.fill('0'); o << m.cents / 100 << '.' << std::setw(2) << m.cents % 100; o.fill(c); o.flags(f); return o; }
std::istream &operator>>(std::istream &i, Money &m) { int a, b; char dot; if (i >> a >> dot >> b) { if (dot == '.') m.cents = a * 100 + b; else i.setstate(std::ios::failbit); } return i; }
std::ostream &twice(std::ostream &o) { return o << "2x"; }
std::ios_base &octal(std::ios_base &b) { b.setf(std::ios_base::oct, std::ios_base::basefield); return b; }
int cpp_test_entry() {
  { std::ostream none(nullptr); printf("%d%d ", none.bad(), none.good()); none << 1; printf("%d %d\n", none.fail(), none.rdbuf() == nullptr); try { none.exceptions(std::ios::badbit); printf("no\n"); } catch (const std::ios_base::failure &e) { printf("failure %d\n", (int)none.exceptions()); } }
  { Failing b; std::ostream o(&b); o << 12; printf("%d %d%d ", b.calls, o.bad(), o.fail()); o.clear(); o << "text"; o.clear(); o << 'c'; printf("%d ", b.calls); o.clear(); o.flush(); printf("%d ", o.bad()); o.clear(); o.exceptions(std::ios::badbit); try { o << 3.5; } catch (const std::runtime_error &e) { printf("%s %d ", e.what(), o.bad()); } o.exceptions(std::ios::goodbit); o.clear(); o.exceptions(std::ios::failbit); try { o << 4; printf("quiet %d", o.bad()); } catch (const std::ios_base::failure &) { printf("failure "); } catch (...) { printf("other"); } printf("\n"); }
  { Failing b; std::istream i(&b); int n; i >> std::noskipws >> n; printf("%d %d", i.bad(), i.eof()); i.clear(); i.exceptions(std::ios::badbit); try { i.get(); } catch (int v) { printf(" int %d %d\n", v, i.bad()); } }
  { Small b; std::ostream o(&b); o << "abc" << 12 << 'z'; printf("%d %d\n", o.bad(), o.fail()); }
  { std::ostringstream o; o.setstate(std::ios::failbit); o << 5; printf("[%s]", o.str().c_str()); o.clear(); o << Money{1205} << ' ' << Money{7} << twice << octal << 8; printf("%s\n", o.str().c_str()); std::istringstream i("12.50 3,4"); Money m{0}; i >> m; printf("%d ", m.cents); i >> m; printf("%d %d %d\n", m.cents, i.fail(), !i); }
  { Counting b; std::ostream o(&b); o << std::unitbuf << 1 << 2 << std::nounitbuf << 3; printf("%d ", b.syncs); o << std::endl; printf("%d ", b.syncs); std::istringstream in("5"); printf("%d ", in.tie() == nullptr); in.tie(&o); int n; in >> n; printf("%d %d\n", b.syncs, n); }
  { std::ios plain(nullptr); std::ostringstream o; o << std::hex << std::setprecision(3) << std::setfill('#'); plain.copyfmt(o); std::ostringstream p; p.copyfmt(plain); p << std::setw(5) << 255; printf("%s %d\n", p.str().c_str(), (int)p.precision()); }
  { std::ostringstream a, b; a << "first" << std::hex; b << "second"; a.swap(b); a << 10; b << 10; printf("%s %s\n", a.str().c_str(), b.str().c_str()); std::ostringstream c(std::move(a)); c << "+"; printf("%s ", c.str().c_str()); b = std::move(c); b << "more"; printf("%s\n", b.str().c_str()); }
  { std::ostringstream o; std::streambuf *old = std::cout.rdbuf(o.rdbuf()); std::cout << "captured" << 1; std::cout.rdbuf(old); printf("%s %d\n", o.str().c_str(), std::cout.good()); }
  try { throw std::ios_base::failure("bad", std::make_error_code(std::io_errc::stream)); } catch (const std::system_error &e) { printf("%s %d %d\n", e.code().category().name(), e.code().value(), e.code() == std::io_errc::stream); }
  return recorded();
}
'''),
    ('string-streams', 42499510, r'''
#include <sstream>
#include <stdio.h>
#include <string>
''' + RECORDER + r'''
void both(std::ios_base::openmode mode, const char *name) {
  std::stringstream s("hello world", mode); s << "XY"; std::string w; s.clear(); s >> w; int g = (int)s.tellg(), p = (int)s.tellp();
#ifdef PCC_PORTABLE_STREAM_REFERENCE
  // There is no output sequence in input-only mode: libc++ reports 0 and libstdc++ reports -1.
  if (mode == std::ios::in) { printf("%s [%s] [%s] g%d no-put:%d\n", name, s.str().c_str(), w.c_str(), g, p == -1 || p == 0); return; }
#endif
  printf("%s [%s] [%s] g%d p%d\n", name, s.str().c_str(), w.c_str(), g, p);
}
int cpp_test_entry() {
  both(std::ios::in | std::ios::out, "inout"); both(std::ios::in | std::ios::out | std::ios::ate, "ate"); both(std::ios::in | std::ios::out | std::ios::app, "app"); both(std::ios::in, "in"); both(std::ios::out, "out");
  std::stringstream s; for (int i = 0; i < 100; ++i) s << i << ' '; int sum = 0, v; while (s >> v) sum += v; printf("%d %zu\n", sum, s.str().size());
  s.clear(); s.str("abc def"); std::string a, b; s >> a >> b; printf("%s %s %d\n", a.c_str(), b.c_str(), s.eof()); s.clear(); s << "gh"; printf("%s\n", s.str().c_str());
  std::ostringstream o; o << "0123456789"; o.seekp(3); o << "abc"; printf("%s %d ", o.str().c_str(), (int)o.tellp()); o.seekp(-1, std::ios::end); o << "ZZ"; printf("%s ", o.str().c_str()); o.seekp(-2, std::ios::cur); o << '!'; printf("%s ", o.str().c_str()); o.seekp(100); printf("%d %d\n", o.fail(), (int)o.tellp());
  std::istringstream i("0123456789"); i.seekg(-3, std::ios::end); printf("%c ", i.get()); i.seekg(-2, std::ios::cur); int ch = i.get(); printf("%c %d ", ch, (int)i.tellg()); while (i.get() != EOF) {} printf("%d ", (int)i.tellg()); i.seekg(0); printf("%d ", i.fail()); i.clear(); i.seekg(0); printf("%c\n", i.peek());
  std::stringbuf buffer("start", std::ios::in | std::ios::out); printf("%d%d ", (int)buffer.in_avail(), buffer.sgetc()); buffer.sputc('S'); buffer.sputn("TART and more", 13); printf("%s ", buffer.str().c_str()); char t[20] = {}; printf("%d %s ", (int)buffer.sgetn(t, 19), t); int putback = buffer.sputbackc('?'); printf("%d %c ", putback == '?', buffer.sgetc()); int pos = (int)buffer.pubseekoff(2, std::ios::beg, std::ios::in); printf("%d %d\n", pos, (int)buffer.pubseekoff(0, std::ios::cur));
  std::istringstream fixed("ro"); fixed.get(); printf("%d ", fixed.rdbuf()->sputbackc('x') == EOF); printf("%d %s\n", fixed.rdbuf()->sputbackc('r') == 'r', fixed.str().c_str());
  std::stringstream grown; std::string line(5000, 'q'); grown << line << '\n' << line; std::string back; std::getline(grown, back); printf("%d ", back == line); std::getline(grown, back); printf("%d %d\n", back == line, grown.eof());
  std::wostringstream w; w << L"wide " << 42 << ' ' << 1.5 << " narrow" << 'c' << L'd'; std::wstring ws = w.str(); printf("%zu ", ws.size()); for (wchar_t c : ws) printf("%c", (char)c); std::wistringstream wi(L"17 word"); int n; std::wstring word; wi >> n >> word; printf(" %d %zu\n", n, word.size());
  std::stringstream one("5"), two("6 7"); one.swap(two); int x, y; one >> x >> y; printf("%d %d ", x, y); two >> x; printf("%d ", x); std::stringstream moved(static_cast<std::stringstream &&>(one)); moved.clear(); moved << " 8"; moved >> x; printf("%d [%s]\n", x, moved.str().c_str());
#if __cplusplus >= 202002L
  printf("%zu %s\n", moved.view().size(), std::string(moved.view()).c_str());
#endif
  return recorded();
}
'''),
    ('file-streams-and-iterators', 604445542, r'''
#include <algorithm>
#include <stdio.h>
#include <fstream>
#include <iterator>
#include <sstream>
#include <vector>
''' + RECORDER + r'''
extern "C" int mkstemp(char *); extern "C" int close(int);
int cpp_test_entry() {
  char pattern[] = "/tmp/pcc-fstream-XXXXXX"; close(mkstemp(pattern)); const std::string name = pattern;
  { std::ofstream out(name); printf("%d\n", out.is_open()); for (int i = 0; i < 2000; ++i) out << i << '\n'; }
  { std::ifstream in(name); long sum = 0; int v, n = 0; while (in >> v) { sum += v; ++n; } printf("%d %ld %d %d\n", n, sum, in.eof(), in.bad()); }
  { std::ofstream more(name, std::ios::app); more << "tail " << more.tellp() << '\n'; }
  { std::fstream both(name); both.seekp(4); both << "XY"; both.seekg(0); std::string a, b, c; both >> a >> b >> c; printf("%s %s %s %lld\n", a.c_str(), b.c_str(), c.c_str(), (long long)both.tellg());
    both.seekg(-6, std::ios::end); std::getline(both, a); printf("[%s] %d\n", a.c_str(), both.good()); both.unget(); printf("%d\n", both.get() == '\n'); std::getline(both, a); printf("%d %d\n", both.eof(), both.fail()); }
  { std::ifstream in(name, std::ios::binary | std::ios::ate); printf("%lld\n", (long long)in.tellg()); in.seekg(0); std::ostringstream all; all << in.rdbuf(); printf("%zu\n", all.str().size()); }
  { std::ifstream in(name); std::string text((std::istreambuf_iterator<char>(in)), std::istreambuf_iterator<char>()); printf("%zu %d\n", text.size(), (int)std::count(text.begin(), text.end(), '\n')); }
  { std::ifstream missing("/tmp/no/such/file"); printf("%d %d %d\n", missing.is_open(), missing.fail(), bool(missing)); }
  { std::ofstream a(name), b; b = std::move(a); b << "moved"; printf("%d %d\n", a.is_open(), b.is_open()); b.close(); std::ifstream c(name); std::string s; c >> s; printf("%s\n", s.c_str()); c.close(); c.close(); printf("%d\n", c.fail()); }
  std::istringstream numbers("4 5 6 x"); std::vector<int> v((std::istream_iterator<int>(numbers)), std::istream_iterator<int>());
  std::ostringstream joined; std::copy(v.begin(), v.end(), std::ostream_iterator<int>(joined, ", ")); printf("%s\n", joined.str().c_str());
  std::copy_n("raw", 3, std::ostreambuf_iterator<char>(joined)); printf("%s\n", joined.str().c_str());
  { std::fstream log(name, std::ios::in | std::ios::out | std::ios::trunc); for (int i = 0; i < 3000; ++i) log << i << ' '; log.seekg(0); long sum = 0; for (int i = 0, n; i < 3000; ++i) { log >> n; sum += n; } printf("%ld ", sum); log.seekp(0, std::ios::end); log << "end"; log.seekg(-3, std::ios::end); std::string w; log >> w; printf("%s %d\n", w.c_str(), log.eof()); }
  { std::filebuf f; bool unopenable = f.open(name, std::ios::trunc) == nullptr; printf("%d%d ", unopenable, f.open("/no/dir/x", std::ios::out) == nullptr); f.open(name, std::ios::out | std::ios::trunc | std::ios::binary); printf("%d ", f.is_open()); char room[3]; f.sputn("abcdefgh", 8); printf("%d ", (int)f.pubseekoff(2, std::ios::beg)); f.sputc('!'); bool closed = f.close() == &f; printf("%d %d ", closed, f.close() == nullptr); f.open(name, std::ios::in); f.pubsetbuf(room, 3); std::string t; int c; while ((c = f.sbumpc()) != EOF) t += (char)c; printf("%s %d\n", t.c_str(), f.sputc('x') == EOF); }
  { std::ofstream o(name); o << "one\ntwo\n"; o.flush(); std::ifstream i(name); std::string l; std::getline(i, l); std::ifstream k(static_cast<std::ifstream &&>(i)); std::getline(k, l); printf("%s %d %d ", l.c_str(), i.is_open(), k.is_open()); std::ifstream z; z.swap(k); std::getline(z, l); printf("%d %d\n", z.eof(), z.fail()); z.close(); z.open(name); printf("%d %d\n", z.good(), z.get()); }
  remove(name.c_str());
  return recorded();
}
'''),
    ('standard-streams', 1434502088, r'''
#include <stdio.h>
#include <iostream>
#include <string>
''' + RECORDER + r'''
extern "C" { int dup(int); int dup2(int, int); int close(int); int mkstemp(char *); }
struct Early { Early() { std::cout << std::hex; std::clog << std::dec; } ~Early() { std::cout.width(0); } };
Early early;
int cpp_test_entry() {
  char name[] = "/tmp/pcc-console-XXXXXX"; close(mkstemp(name));
  fflush(stdout); fflush(stderr); const int out = dup(1), err = dup(2), in = dup(0);
  freopen(name, "w", stdout); dup2(1, 2);
  std::cout << 255 << std::dec << " out" << std::endl; fputs("stdio ", stdout); std::cout << "mixed "; std::cerr << "error " << 1.5; std::clog << " log" << std::endl; std::wcout << L"wide " << 5 << std::endl; std::cout.write("raw\nword 42 tail", 16).flush();
  fflush(stdout); fflush(stderr); freopen(name, "r", stdin);
  std::string first, line; std::cin >> first; std::getline(std::cin, line); std::string second, third; std::getline(std::cin, second); std::getline(std::cin, third); std::string raw, word; int n = 0; std::cin >> raw >> word >> n; const int c = std::cin.get(), d = std::cin.get(); std::cin.unget(); const int e = std::cin.peek(); std::string tail; std::cin >> tail;
  const bool end = std::cin.eof(), tied = std::cin.tie() == &std::cout && std::cerr.tie() == &std::cout && std::clog.tie() == nullptr;
  dup2(out, 1); dup2(err, 2); dup2(in, 0); remove(name);
  printf("[%s][%s][%s][%s] %s %s %d %c%c%c %s %d %d\n", first.c_str(), line.c_str(), second.c_str(), third.c_str(), raw.c_str(), word.c_str(), n, c, d, e, tail.c_str(), end, tied);
  return recorded();
}
'''),
    ('smart-pointers', 726276522, r'''
#include <memory>
#include <sstream>
''' + RECORDER + r'''
struct Closer { int *closed; void operator()(void *) const { ++*closed; } };
int cpp_test_entry() {
  int closed = 0, value = 3; { std::unique_ptr<void, Closer> handle(&value, Closer{&closed}); std::unique_ptr<void, void (*)(void *)> other(nullptr, nullptr); printf("%d %d\n", handle.get() == &value, bool(other)); }
  std::shared_ptr<int> shared = std::make_shared<int>(4); std::unique_ptr<int> unique(new int(5)); std::ostringstream a, b, c, d; a << shared; b << shared.get(); printf("%d %d\n", closed, a.str() == b.str());
#if __cplusplus >= 202002L
  c << unique; d << unique.get(); printf("%d\n", c.str() == d.str());
#endif
  return recorded();
}
'''),
)
# The original hashes above are exact Darwin arm64 owned/reference fingerprints.
# Linux still exercises the same operations, normalizing only the documented
# library/ABI differences. Both libstdc++ and libc++ produce this one transcript.
PORTABLE_REFERENCE = {
    'integer-and-text-output': 2022410460,
    'floating-point-output': 692503938,
    'formatted-input': 513284498,
    'string-streams': 1897300604,
}

INVALID = (
    '#include <ostream>\nstd::ostream out;',
    '#include <sstream>\nvoid f(std::ostringstream &a) { std::ostringstream b(a); }',
    '#include <sstream>\nvoid f(std::ostringstream &a, std::ostringstream &b) { a = b; }',
    "#include <ostream>\nvoid f(std::ostream &o) { o << L'x'; }",
    '#include <ostream>\nvoid f(std::ostream &o) { o << L"x"; }',
    '#include <ostream>\nstruct S {}; void f(std::ostream &o, S s) { o << s; }',
    '#include <istream>\nvoid f(std::istream &i) { i >> 5; }',
    '#include <istream>\nvoid f(std::istream &i, char *p) { i >> p; }',
    '#include <ios>\nstd::ios_base base;',
    '#include <ios>\nint f(std::ios &s) { return s; }',
)


def units(source, target='arm64-apple-darwin', standard='c++20'):
    return (('unit.cpp', preprocess_cpp(source, target_triple=target, source_name='unit.cpp',
                                        cpp_args=['-std=' + standard])),)


# These unchanged programs produce stable fully linked Linux artifacts.
# The artifact-only fixture does not supply strtod/strtof/strtold (formatted
# input), FILE/stdio state, or the filesystem functions used by the excluded
# programs; their real native Darwin and independent reference tests stay.
LINUX = tuple(row for row in PROGRAMS if row[0] in (
    'integer-and-text-output', 'floating-point-output', 'string-streams', 'smart-pointers',
))


# An empty target-specific subset is not a test case; PROGRAMS still owns
# the native Darwin and reference obligations.
if LINUX:
    @pytest.mark.parametrize('name,expected,source', LINUX, ids=[row[0] for row in LINUX])
    def test_programs_compile_to_stable_linux_artifacts(owned_only, name, expected, source):
        linux = units(source, 'x86_64-unknown-linux-gnu')
        artifact = compile_host_cpp(linux, owned_support_assembly=(LIBRARY,))
        assert artifact == compile_host_cpp(linux, owned_support_assembly=(LIBRARY,))


@pytest.mark.parametrize('name,expected,source', PROGRAMS, ids=[row[0] for row in PROGRAMS])
@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_source_group(legacy='cpp-darwin-native', name='cpp-darwin-owned')
@pytest.mark.pcc_gate(unavailable=UNAVAILABLE)
def test_programs_run_natively_with_owned_compile_assemble_and_link(name, expected, source, tmp_path, monkeypatch):
    assert run_owned_cpp(units(source), tmp_path, monkeypatch) == expected


@pytest.mark.parametrize('name,expected,source', PROGRAMS, ids=[row[0] for row in PROGRAMS])
@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_gate(unavailable=REFERENCE_UNAVAILABLE)
def test_reference_compiler_returns_the_same_value(name, expected, source, tmp_path):
    if sys.platform == 'linux' and name in PORTABLE_REFERENCE:
        source = '#define PCC_PORTABLE_STREAM_REFERENCE 1\n' + source
        expected = PORTABLE_REFERENCE[name]
    assert run_reference_cpp((('unit.cpp', source),), tmp_path, 'c++20') == expected


@pytest.mark.parametrize('source', INVALID)
def test_invalid_programs_are_rejected(source):
    with pytest.raises(CppDiagnostic):
        CppParser('arm64-apple-darwin').parse(units(source)[0][1])


@pytest.mark.parametrize('source', INVALID)
@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_gate(unavailable=REFERENCE_UNAVAILABLE)
def test_reference_compiler_rejects_the_same_programs(source, tmp_path):
    rejected, message = reference_rejects((('unit.cpp', source),), tmp_path, 'c++20')
    assert rejected, message
