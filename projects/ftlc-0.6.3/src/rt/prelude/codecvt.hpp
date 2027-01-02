// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

//@section locale
struct codecvt_base {
  enum result { ok, partial, error, noconv };
};
struct __ftl_coding {
  bool bytes16 = false;
  bool pairs = false;
  unsigned max = 0x10ffff;
  int mode = 0;
  bool libc = false;
  int encoding = 0, max_length = 4;
  static constexpr unsigned cut = -2, bad = -1;
  static constexpr int fresh = 0x3ff, done = 0x400;
  static bool surrogate(unsigned c) { return c - 0xd800 < 0x800; }
  template <class E> unsigned get8(const E*& p, const E* e) const {
    unsigned c = (unsigned char)*p;
    long n = c < 0x80 ? 1 : c < 0xc2 ? 0 : c < 0xe0 ? 2 : c < 0xf0 ? 3 : c < 0xf5 && max > 0xffff ? 4 : 0;
    if (!n || (c >= 0x80 && libc && max < 0x80)) return bad;
    if (n > 1) c &= 0x7f >> n;
    for (long k = 1; k < n; k++) {
      if (p + k >= e) return cut;
      unsigned b = (unsigned char)p[k];
      c = c << 6 | (b & 63);
      if ((b & 0xc0) != 0x80 || (k == 1 && (n == 3 ? c < 0x20 || c - 0x360 < 0x20 : n == 4 && c - 0x10 >= 0x100))) return bad;
    }
    if (c <= max) p += n;
    return c;
  }
  template <class E> static bool put8(E*& p, E* e, unsigned c) {
    long n = c < 0x80 ? 1 : c < 0x800 ? 2 : c < 0x10000 ? 3 : 4;
    if (e - p < n) return false;
    *p = (E)(n == 1 ? c : (0xf00 >> n & 0xff) | c >> 6 * (n - 1));
    for (long k = 1; k < n; k++) p[k] = (E)(0x80 | (c >> 6 * (n - 1 - k) & 63));
    p += n;
    return true;
  }
  template <class E> static unsigned unit(const E* p, int le) {
    return (unsigned)(unsigned char)p[!le] | (unsigned)(unsigned char)p[le] << 8;
  }
  template <class E> static void put_unit(E*& p, unsigned u, int le) { p[!le] = (E)(u & 255), p[le] = (E)(u >> 8), p += 2; }
  template <class E> unsigned get16(const E*& p, const E* e, int le) const {
    if (e - p < 2) return cut;
    unsigned c = unit(p, le), n = 2;
    if (surrogate(c)) {
      if (c >= 0xdc00) return bad;
      if (e - p < 4) return cut;
      unsigned lo = unit(p + 2, le);
      if (lo - 0xdc00 >= 0x400) return bad;
      c = 0x10000 + ((c - 0xd800) << 10) + (lo - 0xdc00), n = 4;
    }
    if (c <= max) p += n;
    return c;
  }
  template <class E> static bool put16(E*& p, E* e, unsigned c, int le) {
    if (e - p < (c > 0xffff ? 4 : 2)) return false;
    if (c > 0xffff) c -= 0x10000, put_unit(p, 0xd800 + (c >> 10), le), c = 0xdc00 + (c & 0x3ff);
    put_unit(p, c, le);
    return true;
  }
  template <class E> static bool starts(const E* p, const E* e, const char* h, long n) {
    return e - p >= n && !memcmp(p, h, (unsigned long)n);
  }
  template <class E, class S> int read_header(S& st, const E*& p, const E* e) const {
    int le = mode & 1;
    if (!(mode & 4)) return le;
    int* mark = nullptr;
    if constexpr (is_same_v<S, mbstate_t>) mark = &st.__count;
    if (mark && (*mark & ~1) == done) return *mark & 1;
    if (e - p < (bytes16 ? 2 : 3)) return le;
    if (!bytes16) p += starts(p, e, "\xef\xbb\xbf", 3) * 3;
    else if (starts(p, e, "\xfe\xff", 2)) p += 2, le = 0;
    else if (starts(p, e, "\xff\xfe", 2)) p += 2, le = 1;
    if (mark && *mark == fresh) *mark = done | le;
    return le;
  }
  template <class E, class S> bool write_header(S& st, E*& p, E* e) const {
    if (!(mode & 2)) return true;
    if constexpr (is_same_v<S, mbstate_t>) {
      if ((st.__count & ~1) == done) return true;
      if (st.__count == fresh && e - p >= 3) st.__count = done;
    }
    return bytes16 ? put16(p, e, 0xfeff, mode & 1) : put8(p, e, 0xfeff);
  }
  template <class E> unsigned get(const E*& p, const E* e, int le) const { return bytes16 ? get16(p, e, le) : get8(p, e); }
  template <class E> unsigned resume(mbstate_t& st, const E*& p, const E* e) const {
    E t[4];
    int n = st.__count;
    for (int k = 0; k < n; k++) t[k] = (E)(st.__value >> 8 * k);
    for (;;) {
      if (p == e) return keep(st, t, n), cut;
      t[n++] = *p++;
      const E* q = t;
      unsigned c = get8(q, t + n);
      if (c == bad) return --p, c;
      if (c != cut) return st = mbstate_t(), c;
    }
  }
  template <class E> static void keep(mbstate_t& st, const E* p, long n) {
    st = mbstate_t(), st.__count = (int)n;
    for (long k = 0; k < n; k++) st.__value |= (unsigned)(unsigned char)p[k] << 8 * k;
  }
  template <bool Count, class I, class E, class S>
  codecvt_base::result in(S& st, const E*& p, const E* e, I*& t, I* te) const {
    auto store = [&](unsigned c) {
      if (pairs && c > 0xffff) {
        if (te - t < 2) return false;
        if (!Count) *t = (I)(0xd800 + ((c - 0x10000) >> 10)), t[1] = (I)(0xdc00 + (c & 0x3ff));
        return t += 2, true;
      }
      if (!Count) *t = (I)c;
      return ++t, true;
    };
    if constexpr (is_same_v<S, mbstate_t>) {
      if (libc && st.__count && p < e && t < te) {
        unsigned c = resume(st, p, e);
        if (c == cut) return codecvt_base::ok;
        if (c > max) return codecvt_base::error;
        store(c);
      }
    }
    int le = read_header(st, p, e);
    const bool ucs2 = sizeof(I) == 2 && !pairs;
    for (long unit = bytes16 ? 2 : 1; e - p >= unit;) {
      if (t == te) return codecvt_base::partial;
      if (!bytes16)
        for (unsigned long w; e - p >= 8 && te - t >= 8; p += 8, t += 8) {
          memcpy(&w, p, 8);
          if (w & 0x8080808080808080UL || max < 0x7f) break;
          if (!Count)
            for (int k = 0; k < 8; k++) t[k] = (I)p[k];
        }
      if (e == p || t == te) continue;
      const E* at = p;
      unsigned c = get(p, e, le);
      if (c == cut) {
        if constexpr (is_same_v<S, mbstate_t>)
          if (libc) return keep(st, p, e - p), p = e, codecvt_base::ok;
        return ucs2 && bytes16 ? codecvt_base::error : codecvt_base::partial;
      }
      if (c > max) return codecvt_base::error;
      if (!store(c)) return p = at, codecvt_base::partial;
    }
    return p == e ? codecvt_base::ok : codecvt_base::partial;
  }
  template <class I, class E, class S> codecvt_base::result out(S& st, const I*& p, const I* e, E*& t, E* te) const {
    if (!write_header(st, t, te)) return codecvt_base::partial;
    const bool room_first = libc || (bytes16 && sizeof(I) == 2);
    while (p < e) {
      if (room_first && te - t < 1 + bytes16) return codecvt_base::partial;
      unsigned c = (unsigned)*p;
      long n = 1;
      if (c < 0x80 && c <= max && !bytes16) {
        if (t == te) return codecvt_base::partial;
        *t++ = (E)c, ++p;
        continue;
      }
      if (surrogate(c)) {
        if (!pairs || c >= 0xdc00) return codecvt_base::error;
        if (e - p < 2) return codecvt_base::partial;
        unsigned lo = (unsigned)p[1];
        if (lo - 0xdc00 >= 0x400) return codecvt_base::error;
        c = 0x10000 + ((c - 0xd800) << 10) + (lo - 0xdc00), n = 2;
      }
      if (c > max) return codecvt_base::error;
      if (!(bytes16 ? put16(t, te, c, mode & 1) : put8(t, te, c))) return codecvt_base::partial;
      p += n;
    }
    return codecvt_base::ok;
  }
};
template <class I, class E, class S> struct codecvt : locale::facet, codecvt_base {
  using intern_type = I;
  using extern_type = E;
  using state_type = S;
  using __ftl_std_facet = codecvt;
  static inline locale::id id;
  explicit codecvt(unsigned long refs = 0) : locale::facet(refs) {}
  codecvt(const __ftl_coding& c, unsigned long refs) : locale::facet(refs), __c(c) {}
  result out(S& st, const I* from, const I* from_end, const I*& from_next, E* to, E* to_end, E*& to_next) const {
    return do_out(st, from, from_end, from_next, to, to_end, to_next);
  }
  result unshift(S& st, E* to, E* to_end, E*& to_next) const { return do_unshift(st, to, to_end, to_next); }
  result in(S& st, const E* from, const E* from_end, const E*& from_next, I* to, I* to_end, I*& to_next) const {
    return do_in(st, from, from_end, from_next, to, to_end, to_next);
  }
  int encoding() const noexcept { return do_encoding(); }
  bool always_noconv() const noexcept { return do_always_noconv(); }
  int length(S& st, const E* from, const E* end, unsigned long max) const { return do_length(st, from, end, max); }
  int max_length() const noexcept { return do_max_length(); }
  static const codecvt& __ftl_in(const locale& l) {
    static const codecvt* c = new codecvt();
    if constexpr (__wide) {
      static const codecvt* u = new codecvt(__ftl_coding{.libc = true, .max_length = 6}, 1);
      if (l.__utf8()) return *u;
    }
    return *c;
  }
  S __ftl_start_state() const {
    S s = S();
    if constexpr (is_same_v<S, mbstate_t>)
      if (__c.mode & 6) s.__count = __ftl_coding::fresh;
    return s;
  }

 protected:
  static constexpr bool __same = sizeof(I) == 1, __wide = is_same_v<I, wchar_t> && is_same_v<E, char>;
  __ftl_coding __c = __same || __wide ? __ftl_coding{.max = 0x7f, .libc = __wide, .encoding = 1, .max_length = 1}
                                      : __ftl_coding{.pairs = sizeof(I) == 2};
  ~codecvt() override {}
  virtual result do_in(S& st, const E* from, const E* from_end, const E*& from_next, I* to, I* to_end, I*& to_next) const {
    from_next = from, to_next = to;
    if constexpr (__same) return noconv;
    else return __c.template in<false>(st, from_next, from_end, to_next, to_end);
  }
  virtual result do_out(S& st, const I* from, const I* from_end, const I*& from_next, E* to, E* to_end, E*& to_next) const {
    from_next = from, to_next = to;
    if constexpr (__same) return noconv;
    else return __c.out(st, from_next, from_end, to_next, to_end);
  }
  virtual result do_unshift(S&, E* to, E*, E*& to_next) const {
    to_next = to;
    return noconv;
  }
  virtual int do_encoding() const noexcept { return __c.encoding; }
  virtual bool do_always_noconv() const noexcept { return __same; }
  virtual int do_length(S& st, const E* from, const E* end, unsigned long max) const {
    if constexpr (__same) return (int)((unsigned long)(end - from) < max ? (unsigned long)(end - from) : max);
    else {
      const E* p = from;
      I* n = nullptr;
      __c.template in<true>(st, p, end, n, n + (max < 0x1000000 ? max : 0x1000000));
      return (int)(p - from);
    }
  }
  virtual int do_max_length() const noexcept { return __c.max_length; }
};
//@section codecvt
enum codecvt_mode { consume_header = 4, generate_header = 2, little_endian = 1 };
template <class Elem, unsigned long Maxcode = 0x10ffff, codecvt_mode Mode = (codecvt_mode)0>
struct codecvt_utf8 : codecvt<Elem, char, mbstate_t> {
  static constexpr bool __two = sizeof(Elem) == 2;
  explicit codecvt_utf8(unsigned long refs = 0)
      : codecvt<Elem, char, mbstate_t>({.max = (unsigned)(__two && Maxcode > 0xffff ? 0xffff : Maxcode), .mode = Mode,
                                        .max_length = (__two ? 3 : 4) + (Mode & consume_header ? 3 : 0)}, refs) {}
  ~codecvt_utf8() {}
};
template <class Elem, unsigned long Maxcode = 0x10ffff, codecvt_mode Mode = (codecvt_mode)0>
struct codecvt_utf16 : codecvt<Elem, char, mbstate_t> {
  static constexpr bool __two = sizeof(Elem) == 2;
  explicit codecvt_utf16(unsigned long refs = 0)
      : codecvt<Elem, char, mbstate_t>({.bytes16 = true, .max = (unsigned)(__two && Maxcode > 0xffff ? 0xffff : Maxcode),
                                        .mode = Mode, .max_length = (__two ? 2 : 4) + (Mode & consume_header ? 2 : 0)}, refs) {}
  ~codecvt_utf16() {}
};
template <class Elem, unsigned long Maxcode = 0x10ffff, codecvt_mode Mode = (codecvt_mode)0>
struct codecvt_utf8_utf16 : codecvt<Elem, char, mbstate_t> {
  explicit codecvt_utf8_utf16(unsigned long refs = 0)
      : codecvt<Elem, char, mbstate_t>({.pairs = true, .max = (unsigned)Maxcode, .mode = Mode,
                                        .max_length = 4 + (Mode & consume_header ? 3 : 0)}, refs) {}
  ~codecvt_utf8_utf16() {}
};
//@section locale
template <class Codecvt, class Elem = wchar_t, class WA = allocator<Elem>, class BA = allocator<char>> class wstring_convert {
 public:
  typedef basic_string<char, char_traits<char>, BA> byte_string;
  typedef basic_string<Elem, char_traits<Elem>, WA> wide_string;
  typedef typename Codecvt::state_type state_type;
  typedef typename wide_string::traits_type::int_type int_type;
  wstring_convert() : wstring_convert(new Codecvt) {}
  explicit wstring_convert(Codecvt* p) : __cv(p) { __check("wstring_convert"); }
  wstring_convert(Codecvt* p, state_type s) : __cv(p), __st(s), __keep(true) { __check("std::wstring_convert"); }
  explicit wstring_convert(const byte_string& berr, const wide_string& werr = wide_string())
      : __cv(new Codecvt), __berr(berr), __werr(werr), __errs(true) {}
  wstring_convert(const wstring_convert&) = delete;
  wstring_convert& operator=(const wstring_convert&) = delete;
  ~wstring_convert() { delete __cv; }
  wide_string from_bytes(char c) { return from_bytes(&c, &c + 1); }
  wide_string from_bytes(const char* s) { return from_bytes(s, s + strlen(s)); }
  wide_string from_bytes(const byte_string& s) { return from_bytes(s.data(), s.data() + s.size()); }
  wide_string from_bytes(const char* f, const char* l) {
    wide_string o;
    if (__run<true>(f, l, o)) return o;
    if (!__errs) throw range_error("wstring_convert::from_bytes");
    return __werr;
  }
  byte_string to_bytes(Elem c) { return to_bytes(&c, &c + 1); }
  byte_string to_bytes(const Elem* s) { return to_bytes(s, s + char_traits<Elem>::length(s)); }
  byte_string to_bytes(const wide_string& s) { return to_bytes(s.data(), s.data() + s.size()); }
  byte_string to_bytes(const Elem* f, const Elem* l) {
    byte_string o;
    if (__run<false>(f, l, o)) return o;
    if (!__errs) throw range_error("wstring_convert::to_bytes");
    return __berr;
  }
  unsigned long converted() const noexcept { return __n; }
  state_type state() const { return __st; }

 private:
  Codecvt* __cv;
  state_type __st = state_type();
  byte_string __berr;
  wide_string __werr;
  unsigned long __n = 0;
  bool __keep = false, __errs = false;
  void __check(const char* m) {
    if (!__cv) throw logic_error(m);
  }
  template <bool In, class F, class S> bool __run(const F* f, const F* l, S& o) {
    if (!__keep) __st = state_type();
    const F* n = f;
    const long most = In && sizeof(S) && l - f > 4 ? 1 : __cv->max_length() + 1;
    unsigned long k = 0;
    codecvt_base::result r = codecvt_base::ok;
    while (n != l) {
      o.resize(o.size() + (unsigned long)((l - n) * most));
      auto *b = o.data(), *e = b + o.size(), *t = b + k;
      if constexpr (In) r = __cv->in(__st, n, l, n, t, e, t);
      else r = __cv->out(__st, n, l, n, t, e, t);
      k = (unsigned long)(t - b);
      if (r != codecvt_base::partial || e - t >= __cv->max_length() + 1) break;
    }
    if (r == codecvt_base::noconv) o.assign(f, l), n = l;
    else o.resize(k);
    __n = (unsigned long)(n - f);
    return r != codecvt_base::error;
  }
};
//@section &wide locale
template <class Codecvt, class Elem = wchar_t, class Tr = char_traits<Elem>>
class wbuffer_convert : public basic_streambuf<Elem, Tr> {
 public:
  typedef typename Codecvt::state_type state_type;
  typedef typename Tr::int_type int_type;
  wbuffer_convert() : wbuffer_convert(nullptr) {}
  explicit wbuffer_convert(streambuf* b, Codecvt* p = new Codecvt) : wbuffer_convert(b, p, __start(p)) {}
  wbuffer_convert(streambuf* b, Codecvt* p, state_type s) : __f(b), __cv(p), __st(s) {
    if (!p) throw logic_error("std::wbuffer_convert");
    if (b) this->setp(__put, __put + __size);
  }
  wbuffer_convert(const wbuffer_convert&) = delete;
  wbuffer_convert& operator=(const wbuffer_convert&) = delete;
  ~wbuffer_convert() { delete __cv; }
  streambuf* rdbuf() const noexcept { return __f; }
  streambuf* rdbuf(streambuf* b) noexcept {
    streambuf* o = __f;
    __f = b;
    if (b && !this->__pb) this->setp(__put, __put + __size);
    return o;
  }
  state_type state() const noexcept { return __st; }

 protected:
  static constexpr long __size = 32, __back = 3;
  streambuf* __f;
  Codecvt* __cv;
  state_type __st;
  Elem __put[__size], __get[__size + __back];
  char __x[__size];
  long __xn = 0;
  static state_type __start(const Codecvt* p) {
    if constexpr (requires { p->__ftl_start_state(); }) return p ? p->__ftl_start_state() : state_type();
    else return state_type();
  }
  bool __send() {
    const Elem *p = this->__pb, *e = this->__p;
    while (p < e) {
      char x[4 * __size], *xn = x;
      const Elem* from = p;
      auto r = __cv->out(__st, from, e, p, x, x + sizeof x, xn);
      if (r == codecvt_base::noconv)
        for (p = from; p < e;) *xn++ = (char)*p++;
      if (r == codecvt_base::error || (xn > x && __f->sputn(x, xn - x) != xn - x)) return false;
      if (p == from) break;
    }
    long left = e - p;
    Tr::move(this->__pb, p, (unsigned long)left);
    return this->__p = this->__pb + left, left < __size;
  }
  int sync() override { return __f && __send() && __f->pubsync() == 0 ? 0 : -1; }
  int_type overflow(int_type c = Tr::eof()) override {
    if (!__f || !__send()) return Tr::eof();
    return Tr::eq_int_type(c, Tr::eof()) ? Tr::not_eof(c) : this->sputc(Tr::to_char_type(c));
  }
  int_type underflow() override {
    if (this->__g < this->__eg) return Tr::to_int_type(*this->__g);
    if (!__f) return Tr::eof();
    long back = this->__g - this->__eb;
    if (back > __back) back = __back;
    Elem *b = __get + __back, *bn = b;
    Tr::move(b - back, this->__g - back, (unsigned long)back);
    while (bn == b) {
      long n = __f->sgetn(__x + __xn, __xn ? 1 : __size);
      if (n <= 0 || __xn + n > __size) return Tr::eof();
      __xn += n;
      const char *p = __x, *e = __x + __xn;
      auto r = __cv->in(__st, p, e, p, b, b + __size, bn);
      if (r == codecvt_base::noconv)
        for (p = __x, bn = b; p < e;) *bn++ = (Elem)*p++;
      __xn = e - p;
      memmove(__x, p, (unsigned long)__xn);
      if (bn > b) this->setg(b - back, b, bn);
      if (r == codecvt_base::error) return Tr::eof();
    }
    return Tr::to_int_type(*b);
  }
};
