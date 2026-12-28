// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

//@section &wfile iterator locale ios iomanip sstream iostream fstream istream ostream streambuf filesystem syncstream spanstream
inline void __ftl_file_fail(const char* m) {
  if constexpr (__builtin_ftl_exceptions()) throw __ftl_ios_failure(m);
}
template <class C, class Tr> class basic_filebuf : public basic_streambuf<C, Tr> {
  using __base = basic_streambuf<C, Tr>;
  using __facet = codecvt<C, char, typename Tr::state_type>;
  using __state = typename Tr::state_type;

 public:
  typedef C char_type;
  typedef Tr traits_type;
  typedef typename Tr::int_type int_type;
  typedef typename Tr::pos_type pos_type;
  typedef typename Tr::off_type off_type;
  basic_filebuf() {}
  basic_filebuf(basic_filebuf&& o) { swap(o); }
  basic_filebuf& operator=(basic_filebuf&& o) {
    close();
    swap(o);
    return *this;
  }
  void swap(basic_filebuf& o) {
    __base::swap(o), __f.swap(o.__f);
    std::swap(__b, o.__b), std::swap(__size, o.__size), std::swap(__own, o.__own), std::swap(__cv, o.__cv);
    std::swap(__xg, o.__xg), std::swap(__xn, o.__xn), std::swap(__xe, o.__xe);
    std::swap(__sg, o.__sg), std::swap(__sn, o.__sn), std::swap(__reading, o.__reading);
  }
  ~basic_filebuf() override {
    try { close(); } catch (...) {}
    delete[] __own;
  }
  bool is_open() const { return __f.is_open(); }
  template <class N> requires requires(filebuf& f, const N& n) { f.open(n, 0); }
  basic_filebuf* open(const N& name, int m) {
    if (!__f.open(name, m)) return nullptr;
    if (!__b) __b = __own = new C[(unsigned long)__size];
    __restart(__start());
    return this;
  }
  basic_filebuf* close() {
    if (!is_open()) return nullptr;
    bool ok;
    try {
      ok = __finish();
    } catch (...) {
      __f.close(), __restart(__state());
      throw;
    }
    __restart(__state());
    return __f.close() && ok ? this : nullptr;
  }

 protected:
  filebuf __f;
  C *__b = nullptr, *__own = nullptr;
  long __size = 8192;
  const __facet* __cv = nullptr;
  char *__xg = nullptr, *__xn = nullptr, *__xe = nullptr;
  __state __sg{}, __sn{};
  bool __reading = false;
  long __room() const { return __size > 1 ? __size - 1 : 1; }
  const __facet& __cvt() {
    if (!__cv) __cv = &use_facet<__facet>(this->__loc);
    return *__cv;
  }
  __state __start() { return __cvt().__ftl_start_state(); }
  void __restart(__state s) {
    this->setg(nullptr, nullptr, nullptr), this->setp(nullptr, nullptr);
    __xg = __xn = __xe = __f.__buf, __sn = s, __reading = false;
  }
  bool __reads() const { return __f.__fd >= 0 && (__f.__m & ios_base::in); }
  bool __writes() const { return __f.__fd >= 0 && (__f.__m & (ios_base::out | ios_base::app)); }
  bool __send(const char* s, long n) { return n <= 0 || __f.sputn(s, n) == n; }
  bool __convert() {
    const C *p = this->__pb, *e = this->__p;
    if (p == e) return true;
    long room = (e - p) * __cvt().max_length();
    char *x = (char*)malloc((unsigned long)room), *xn = x;
    if (!x) return false;
    codecvt_base::result r = codecvt_base::ok;
    bool sent = true;
    while (sent && p < e) {
      const C* from = p;
      r = __cvt().out(__sn, from, e, p, x, x + room, xn);
      if (r == codecvt_base::noconv)
        for (p = from; p < e;) *xn++ = (char)*p++;
      if (r == codecvt_base::error) break;
      sent = __send(x, xn - x);
      if (p == from && xn == x) break;
    }
    free(x);
    if (!sent) return false;
    if (r == codecvt_base::error) return __ftl_file_fail("basic_filebuf::_M_convert_to_external conversion error"), false;
    long left = e - p;
    Tr::move(this->__pb, p, (unsigned long)left);
    return this->__p = this->__pb + left, true;
  }
  bool __finish() {
    if (!this->__pb) return true;
    if (!__convert()) return false;
    char x[128], *xn;
    codecvt_base::result r;
    do {
      r = __cvt().unshift(__sn, x, x + sizeof x, xn);
      if (r == codecvt_base::error || !__send(x, xn - x)) return false;
    } while (r == codecvt_base::partial && xn > x);
    return this->setp(nullptr, nullptr), true;
  }
  long __behind(__state& s) {
    if (!this->__eb) return s = __sn, __reading ? __xn - __xe : 0;
    s = __sg;
    return __xg + __cvt().length(s, __xg, __xn, (unsigned long)(this->__g - this->__eb)) - __xe;
  }
  long __seek(long off, int dir, const __state& s) {
    if (!__finish() || __f.pubsync() == -1) return -1;
    long at = __f.pubseekoff(off, dir);
    if (at >= 0) __restart(s);
    return at;
  }
  int_type underflow() override {
    if (!__reads()) return Tr::eof();
    if (this->__g < this->__eg) return Tr::to_int_type(*this->__g);
    if (!__finish()) return Tr::eof();
    char* x = __f.__buf;
    const long left = __xe - __xn, enc = __cvt().encoding(), room = __room();
    long want = room * (enc > 1 ? enc : 1);
    want = (want < 60000 ? want : 60000) - left;
    memmove(x, __xn, (unsigned long)left);
    __xg = __xn = x, __xe = x + left, __sg = __sn;
    this->setg(nullptr, nullptr, nullptr);
    C* bn = __b;
    codecvt_base::result r = codecvt_base::ok;
    bool end = false;
    for (; bn == __b && !end && r != codecvt_base::error; want = 1) {
      if (want > 0) {
        long n = __xe + want > x + filebuf::__bs ? -1 : __ftl_retry([&] { return ::read(__f.__fd, __xe, (unsigned long)want); });
        if (n < 0) return __ftl_file_fail("basic_filebuf::underflow error reading the file"), Tr::eof();
        end = !n, __xe += n;
        if (__f.__fpos >= 0) __f.__fpos += n;
      }
      if (__xn == __xe) continue;
      const char* p = __xn;
      r = __cvt().in(__sn, p, __xe, p, __b, __b + room, bn);
      if (r == codecvt_base::noconv)
        for (p = __xn, bn = __b; p < __xe && bn < __b + room;) *bn++ = (C)*p++;
      __xn += p - __xn;
    }
    __reading = bn > __b || (__reading && !end);
    if (bn > __b) return this->setg(__b, __b, bn), Tr::to_int_type(*__b);
    if (!end) __ftl_file_fail("basic_filebuf::underflow invalid byte sequence in file");
    else if (r == codecvt_base::partial) __ftl_file_fail("basic_filebuf::underflow incomplete character in file");
    return Tr::eof();
  }
  int_type pbackfail(int_type c = Tr::eof()) override {
    if (!__reads() || !__finish()) return Tr::eof();
    if (this->__g > this->__eb) --this->__g;
    else if (seekoff(-1, ios_base::cur) == pos_type(-1) || Tr::eq_int_type(underflow(), Tr::eof())) return Tr::eof();
    if (!Tr::eq_int_type(c, Tr::eof())) *this->__g = Tr::to_char_type(c);
    return Tr::not_eof(c);
  }
  int_type overflow(int_type c = Tr::eof()) override {
    if (!__writes()) return Tr::eof();
    if (!this->__pb) {
      __state s;
      if (__reading) {
        if (__f.pubseekoff(__behind(s), ios_base::cur) < 0) return Tr::eof();
        __restart(s);
      }
      this->setp(__b, __b + __size - 1);
    }
    const bool put = !Tr::eq_int_type(c, Tr::eof());
    const bool full = this->__p >= this->__ep;
    if (put) *this->__p++ = Tr::to_char_type(c);
    if (!full) return Tr::not_eof(c);
    bool ok = false;
    try {
      ok = __convert();
    } catch (...) {
      this->__p -= put;
      throw;
    }
    if (!ok) this->__p -= put;
    return ok ? Tr::not_eof(c) : Tr::eof();
  }
  int sync() override { return !this->__pb || (__convert() && __f.pubsync() == 0) ? 0 : -1; }
  pos_type seekoff(off_type off, int dir, int = ios_base::in | ios_base::out) override {
    long width = __cvt().encoding();
    if (!is_open() || (off && width <= 0)) return pos_type(-1);
    const bool tell = dir == ios_base::cur && !off && (!this->__pb || __cvt().always_noconv());
    if (!tell && !__finish()) return pos_type(-1);
    __state s = __start();
    long by = off * width;
    if (dir == ios_base::cur) by += __behind(s);
    if (!tell) return pos_type(__seek(by, dir, s));
    long at = __f.pubseekoff(0, ios_base::cur);
    return pos_type(at < 0 ? -1 : at + by + (this->__p - this->__pb));
  }
  pos_type seekpos(pos_type p, int = ios_base::in | ios_base::out) override {
    return pos_type(is_open() ? __seek(off_type(p), ios_base::beg, __start()) : -1);
  }
  long showmanyc() override { return __reads() ? __f.in_avail() / __cvt().max_length() : -1; }
  __base* setbuf(C* s, long n) override {
    if (is_open()) return this;
    if (!s && !n) __size = 1;
    else if (s && n > 0) delete[] __own, __own = nullptr, __b = s, __size = n;
    return this;
  }
  void imbue(const locale& l) override {
    if (this->__eb) {
      __state s;
      __xn = __xe + __behind(s);
      this->setg(nullptr, nullptr, nullptr);
    }
    __finish();
    __cv = &use_facet<__facet>(l);
    __sn = __start();
  }
};
template <class C, class Tr> void swap(basic_filebuf<C, Tr>& a, basic_filebuf<C, Tr>& b) { a.swap(b); }
//@expand
#define __FTL_WFSTREAM(CLS, S, D, ADD)                                                                               \
template <class C, class Tr> class CLS : public S<C, Tr> {                                                           \
  using __base = S<C, Tr>;                                                                                           \
  using __buf = basic_filebuf<C, Tr>;                                                                                \
                                                                                                                     \
 public:                                                                                                             \
  CLS() : __base(&__b) {}                                                                                            \
  template <class N> requires requires(filebuf& f, const N& n) { f.open(n, 0); }                                     \
  explicit CLS(const N& n, int m = D) : __base(&__b) { open(n, m); }                                                 \
  CLS(CLS&& o) : __base((__base&&)o), __b((__buf&&)o.__b) { this->set_rdbuf(&__b); }                                 \
  CLS& operator=(CLS&& o) { __base::operator=((__base&&)o); __b = (__buf&&)o.__b; return *this; }                    \
  void swap(CLS& o) { __base::swap(o); __b.swap(o.__b); }                                                            \
  __buf* rdbuf() const { return (__buf*)&__b; }                                                                      \
  bool is_open() const { return __b.is_open(); }                                                                     \
  template <class N> requires requires(filebuf& f, const N& n) { f.open(n, 0); } void open(const N& n, int m = D) {  \
    if (__b.open(n, m ADD)) this->clear(); else this->setstate(ios_base::failbit);                                   \
  }                                                                                                                  \
  void close() { if (!__b.close()) this->setstate(ios_base::failbit); }                                              \
  __buf __b;                                                                                                         \
};
__FTL_WFSTREAM(basic_ifstream, basic_istream, ios_base::in, | ios_base::in)
__FTL_WFSTREAM(basic_ofstream, basic_ostream, ios_base::out, | ios_base::out)
__FTL_WFSTREAM(basic_fstream, basic_iostream, ios_base::in | ios_base::out, )
//@section &wcio iterator locale ios iomanip sstream iostream fstream istream ostream streambuf filesystem syncstream spanstream
long __ftl_mbenc(char* s, unsigned c);
long __ftl_mbdec(unsigned* out, const char* s, unsigned long n);
extern thread_local int __ftl_ieof;
void __ftl_put_wide(const char* p, long n);
void __ftl_wide_stdin();
struct __ftl_wide_stdbuf : wstreambuf {
  using __facet = codecvt<wchar_t, char, mbstate_t>;
  static constexpr int_type __eof = traits_type::eof();
  const __facet* __cv = nullptr;
  mbstate_t __st{};
  void imbue(const locale& l) override {
    __cv = l.__find(__facet::id) || l.__utf8() ? &use_facet<__facet>(l) : nullptr;
    __st = __cv ? __cv->__ftl_start_state() : mbstate_t();
  }
};
struct __ftl_wide_outbuf : __ftl_wide_stdbuf {
  const bool __err;
  explicit __ftl_wide_outbuf(bool err) : __err(err) {}
  bool __write(const char* b, long n) { return __err ? __ftl_write_fd(2, b, n) == n : (__ftl_put_wide(b, n), true); }
  int_type overflow(int_type c) override {
    wchar_t w = (wchar_t)c;
    return c == __eof ? 0 : xsputn(&w, 1) == 1 ? c : __eof;
  }
  long xsputn(const wchar_t* s, long n) override {
    if (__err) __ftl_flush_synced(), __ftl_before_stderr();
    char b[1024];
    const wchar_t *p = s, *const e = s + n;
    for (bool ok = true; ok && p < e;) {
      const wchar_t* from = p;
      char* t = b;
      if (__cv) {
        auto r = __cv->out(__st, from, e, p, b, b + sizeof b, t);
        if (r == codecvt_base::noconv)
          for (p = from; p < e && t < b + sizeof b;) *t++ = (char)*p++;
        ok = r != codecvt_base::error && p > from;
      } else
        for (; p < e && t < b + sizeof b - 4; ++p) {
          if ((unsigned)*p < 0x80) { *t++ = (char)*p; continue; }
          long k = __ftl_mbenc(t, (unsigned)*p);
          if (k < 0 && !(ok = ios_base::__sync)) break;
          if (k < 0) *t = '?', k = 1;
          t += k;
        }
      if (t > b && !__write(b, t - b)) return from - s;
    }
    return p - s;
  }
  int sync() override {
    if (__err) return 0;
    if (__ftl_osb_hook) __ftl_osb_hook(0);
    if (!__ftl_lazy_sync || __ftl_sync_eager()) __ftl_flush();
    else __ftl_osynced = __ftl_olen;
    return 0;
  }
};
struct __ftl_wide_inbuf : __ftl_wide_stdbuf {
  wchar_t __a[513];
  int_type __last = __eof;
  long __next(wchar_t* b, long most, const char*& end, mbstate_t& st) {
    char* e;
    __ftl_wide_stdin();
    while (char* g = __ftl_cin_window(&e)) {
      wchar_t* n = b;
      codecvt_base::result r = codecvt_base::ok;
      st = __st, end = g;
      if (__cv) {
        r = __cv->in(st, g, e, end, b, b + most, n);
        if (r == codecvt_base::noconv)
          for (end = g; end < e && n < b + most;) *n++ = (wchar_t)*end++;
      } else
        for (unsigned u; end < e && n < b + most; *n++ = (wchar_t)u) {
          long k = (signed char)*end > 0 ? (u = (unsigned)*end, 1) : __ftl_mbdec(&u, end, (unsigned long)(e - end));
          if (k < 0) { r = k == -2 ? codecvt_base::partial : codecvt_base::error; break; }
          end += k ? k : 1;
        }
      if (n > b || r == codecvt_base::error) return n - b;
      long left = e - g, got;
      const char before = g > __ftl_ibuf ? g[-1] : 0;
      if (left > 4096) return 0;
      memmove(__ftl_ibuf + 1, g, (unsigned long)left), __ftl_ibuf[0] = before;
      __ftl_idrop += __ftl_ipos - 1, __ftl_ipos = 1;
      got = ::read(0, __ftl_ibuf + 1 + left, 65535 - (unsigned long)left);
      __ftl_ilen = 1 + left + (got > 0 ? got : 0);
      if (got <= 0) return __ftl_ipos = __ftl_ilen, __ftl_ieof = 1, 0;
    }
    return 0;
  }
  int_type __one(bool take) {
    wchar_t w;
    const char* end;
    mbstate_t st;
    if (!__next(&w, 1, end, st)) return __eof;
    if (take) __ftl_cin_take(end), __st = st;
    return (int_type)w;
  }
  int_type underflow() override {
    if (__g < __eg) return (int_type)*__g;
    if (ios_base::__sync) return setg(nullptr, nullptr, nullptr), __one(false);
    const char* end;
    mbstate_t st;
    const bool had = __g > __eb;
    if (had) __a[0] = __g[-1];
    long n = __next(__a + 1, 512, end, st);
    if (!n) return __eof;
    __ftl_cin_take(end), __st = st;
    setg(__a + !had, __a + 1, __a + 1 + n);
    return (int_type)*__g;
  }
  int_type uflow() override {
    int_type c = underflow();
    if (c == __eof) return __last = c;
    return __g ? (int_type)*__g++ : (__last = __one(true));
  }
  int_type pbackfail(int_type c) override {
    if (__g > __eb) {
      --__g;
      if (c != __eof) *__g = (wchar_t)c;
      return 0;
    }
    if (c == __eof) c = __last;
    __last = __eof;
    if (c == __eof || __g || __ftl_isrc || __ftl_ifile) return __eof;
    char x[16], *t = x;
    const wchar_t w = (wchar_t)c, *p;
    mbstate_t st = __st;
    if (!__cv) t += __ftl_mbenc(x, (unsigned)c);
    else if (__cv->out(st, &w, &w + 1, p, x, x + sizeof x, t) == codecvt_base::noconv) *t++ = (char)c;
    const long k = t - x, left = __ftl_ilen - __ftl_ipos;
    if (k <= 0) return __eof;
    if (__ftl_ipos < k) {
      if (k + left > 65536) return __eof;
      memmove(__ftl_ibuf + k, __ftl_ibuf + __ftl_ipos, (unsigned long)left);
      __ftl_idrop -= k - __ftl_ipos, __ftl_ipos = k, __ftl_ilen = k + left;
    }
    memcpy(__ftl_ibuf + (__ftl_ipos -= k), x, (unsigned long)k);
    return c;
  }
};
inline __ftl_wide_outbuf __ftl_wcout_buf(false);
inline __ftl_wide_outbuf __ftl_wcerr_buf(true);
inline __ftl_wide_inbuf __ftl_wcin_buf{};
inline wostream wcout(&__ftl_wcout_buf);
inline wostream wcerr(&__ftl_wcerr_buf, &wcout, ios_base::unitbuf);
inline wostream wclog(&__ftl_wcerr_buf);
inline wistream wcin(&__ftl_wcin_buf, &wcout);
