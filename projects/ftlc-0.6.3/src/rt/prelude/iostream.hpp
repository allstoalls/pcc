// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

//@section iterator locale ios iomanip sstream iostream fstream istream ostream streambuf filesystem syncstream spanstream
inline ostream& __ftl_put_pad(ostream& o, const char* s, long n, long pfx, long w);
inline ostream& (*__ftl_put_pad_p)(ostream& o, const char* s, long n, long pfx, long w) = nullptr;
inline void (*__ftl_ios_fail_p)() = nullptr;
inline char (*__ftl_loc_ct)(const locale& l, char c, char d, bool widen);
inline const unsigned short* (*__ftl_loc_tab)(const locale& l);
class ios_base {
 public:
  typedef int fmtflags;
  typedef int iostate;
  typedef int openmode;
  typedef int seekdir;
  static constexpr fmtflags boolalpha = 1, dec = 2, fixed = 4, hex = 8, internal = 16, left = 32, oct = 64,
                            right = 128, scientific = 256, showbase = 512, showpoint = 1024, showpos = 2048,
                            skipws = 4096, unitbuf = 8192, uppercase = 16384, adjustfield = 176, basefield = 74,
                            floatfield = 260;
  static constexpr iostate goodbit = 0, badbit = 1, eofbit = 2, failbit = 4;
  static constexpr openmode app = 1, ate = 2, binary = 4, in = 8, out = 16, trunc = 32, noreplace = 64;
  static constexpr seekdir beg = 0, cur = 1, end = 2;
  typedef class __ftl_ios_failure failure;
  struct Init {};
  enum event { erase_event, imbue_event, copyfmt_event };
  typedef void (*event_callback)(event, ios_base&, int);
  static bool sync_with_stdio(bool s = true) { bool o = __sync; __sync = s; return o; }
  static inline bool __sync = true;
  fmtflags flags() const { return __fl; }
  fmtflags flags(fmtflags f) { fmtflags o = __fl; __fl = f, __slow = (__slow & ~unitbuf) | (f & unitbuf); return o; }
  fmtflags setf(fmtflags f) { fmtflags o = __fl; __fl |= f, __slow |= f & unitbuf; return o; }
  fmtflags setf(fmtflags f, fmtflags m) { fmtflags o = __fl; __fl = (__fl & ~m) | (f & m), __slow = (__slow & ~unitbuf) | (__fl & unitbuf); return o; }
  void unsetf(fmtflags m) { __fl &= ~m, __slow &= ~(m & unitbuf); }
  long precision() const { return __prec; }
  long precision(long p) { long o = __prec; __prec = p; return o; }
  long width() const { return __w; }
  long width(long w) {
    long o = __w;
    __w = w, __slow = (__slow & ~2) | (w != 0) << 1;
    if (w) __ftl_put_pad_p = __ftl_put_pad;
    return o;
  }
  locale getloc() const { return __loc; }
  locale imbue(const locale& l) { locale o = __loc; __loc = l, __lc = l.__r != nullptr, __slow = (__slow & ~1) | __lc; __call(imbue_event); return o; }
  static int xalloc() { static int n = 4; return __ftl_afetch<0>(&n, 1); }
  long& iword(int i) { return __slot(i)->w; }
  void*& pword(int i) { return __slot(i)->p; }
  void register_callback(event_callback f, int i) { __cbs = new __cb{f, i, __cbs}; }
  virtual ~ios_base() {
    __call(erase_event);
    for (__cb* c = __cbs; c;) { __cb* n = c->next; delete c; c = n; }
    if (__xw) free(__xw);
  }
  ios_base(const ios_base&) = delete;
  ios_base& operator=(const ios_base&) = delete;

  fmtflags __fl;
  bool __lc = false;
  iostate __st, __ex;
  int __slow;
  long __prec, __w;
  struct __xslot { long w; void* p; };
  __xslot* __xw = nullptr;
  long __nxw = 0;
  struct __cb { event_callback f; int i; __cb* next; };
  __cb* __cbs = nullptr;
  locale __loc;
  __xslot* __slot(int i) {
    static __xslot dummy;
    if (i < 0) {
      if ((__st |= badbit) & __ex) __ftl_ios_fail_p();
      return &(dummy = {});
    }
    if (i >= __nxw) {
      long n = __nxw ? __nxw : 8;
      while (n <= i) n *= 2;
      __xw = (__xslot*)realloc(__xw, n * sizeof(__xslot));
      memset(__xw + __nxw, 0, (n - __nxw) * sizeof(__xslot));
      __nxw = n;
    }
    return __xw + i;
  }
  void __call(event e) { for (__cb* c = __cbs; c; c = c->next) c->f(e, *this, c->i); }
  void __copy_state(const ios_base& o) {
    __fl = o.__fl, __prec = o.__prec, __w = o.__w, __loc = o.__loc, __lc = o.__lc;
    if (o.__nxw) {
      __xw = (__xslot*)realloc(__xw, o.__nxw * sizeof(__xslot));
      memcpy(__xw, o.__xw, o.__nxw * sizeof(__xslot));
    }
    __nxw = o.__nxw;
    for (__cb* c = __cbs; c;) { __cb* n = c->next; delete c; c = n; }
    __cb** t = &__cbs;
    for (__cb* c = o.__cbs; c; c = c->next) *t = new __cb{c->f, c->i, nullptr}, t = &(*t)->next;
    *t = nullptr;
  }
  void __move_state(ios_base& o) {
    __fl = o.__fl, __prec = o.__prec, __w = o.__w, __st = o.__st, __ex = o.__ex, __loc = o.__loc, __lc = o.__lc;
    std::swap(__xw, o.__xw), std::swap(__nxw, o.__nxw), std::swap(__cbs, o.__cbs);
  }
  void __swap_state(ios_base& o) noexcept {
    std::swap(__fl, o.__fl), std::swap(__prec, o.__prec), std::swap(__w, o.__w), std::swap(__st, o.__st);
    std::swap(__ex, o.__ex), std::swap(__loc, o.__loc), std::swap(__lc, o.__lc);
    std::swap(__xw, o.__xw), std::swap(__nxw, o.__nxw), std::swap(__cbs, o.__cbs);
  }

 protected:
  ios_base() {}
};
void __ftl_throw_ios_failure();
void __ftl_terminate_report(const char* name, const char* what);
[[gnu::cold, gnu::noinline]] inline void __ftl_ios_fail() {
  if constexpr (__builtin_ftl_exceptions()) __ftl_throw_ios_failure();
  else __ftl_terminate_report("std::ios_base::failure[abi:cxx11]", "basic_ios::clear: iostream error");
}
inline void __ftl_tie_flush(ostream* t);
inline void (*__ftl_tie_flush_p)(ostream* t) = nullptr;
inline ios_base& boolalpha(ios_base& s) { s.setf(ios_base::boolalpha); return s; }
inline ios_base& noboolalpha(ios_base& s) { s.unsetf(ios_base::boolalpha); return s; }
inline ios_base& showbase(ios_base& s) { s.setf(ios_base::showbase); return s; }
inline ios_base& noshowbase(ios_base& s) { s.unsetf(ios_base::showbase); return s; }
inline ios_base& showpoint(ios_base& s) { s.setf(ios_base::showpoint); return s; }
inline ios_base& noshowpoint(ios_base& s) { s.unsetf(ios_base::showpoint); return s; }
inline ios_base& showpos(ios_base& s) { s.setf(ios_base::showpos); return s; }
inline ios_base& noshowpos(ios_base& s) { s.unsetf(ios_base::showpos); return s; }
inline ios_base& skipws(ios_base& s) { s.setf(ios_base::skipws); return s; }
inline ios_base& noskipws(ios_base& s) { s.unsetf(ios_base::skipws); return s; }
inline ios_base& uppercase(ios_base& s) { s.setf(ios_base::uppercase); return s; }
inline ios_base& nouppercase(ios_base& s) { s.unsetf(ios_base::uppercase); return s; }
inline ios_base& unitbuf(ios_base& s) { s.setf(ios_base::unitbuf); return s; }
inline ios_base& nounitbuf(ios_base& s) { s.unsetf(ios_base::unitbuf); return s; }
inline ios_base& internal(ios_base& s) { s.setf(ios_base::internal, ios_base::adjustfield); return s; }
inline ios_base& left(ios_base& s) { s.setf(ios_base::left, ios_base::adjustfield); return s; }
inline ios_base& right(ios_base& s) { s.setf(ios_base::right, ios_base::adjustfield); return s; }
inline ios_base& dec(ios_base& s) { s.setf(ios_base::dec, ios_base::basefield); return s; }
inline ios_base& hex(ios_base& s) { s.setf(ios_base::hex, ios_base::basefield); return s; }
inline ios_base& oct(ios_base& s) { s.setf(ios_base::oct, ios_base::basefield); return s; }
inline ios_base& fixed(ios_base& s) { s.setf(ios_base::fixed, ios_base::floatfield); return s; }
inline ios_base& scientific(ios_base& s) { s.setf(ios_base::scientific, ios_base::floatfield); return s; }
inline ios_base& hexfloat(ios_base& s) { s.setf(ios_base::fixed | ios_base::scientific, ios_base::floatfield); return s; }
inline ios_base& defaultfloat(ios_base& s) { s.unsetf(ios_base::floatfield); return s; }

template <class C, class Tr> class basic_streambuf {
 public:
  typedef C char_type;
  typedef Tr traits_type;
  typedef typename Tr::int_type int_type;
  typedef long pos_type;
  typedef long off_type;
  virtual ~basic_streambuf() {}
  int_type sgetc() { return __g < __eg ? Tr::to_int_type(*__g) : underflow(); }
  int_type sbumpc() { return __g < __eg ? Tr::to_int_type(*__g++) : uflow(); }
  int_type snextc() { return Tr::eq_int_type(sbumpc(), Tr::eof()) ? Tr::eof() : sgetc(); }
  long sgetn(C* s, long n) { return xsgetn(s, n); }
  int_type sputbackc(C c) {
    return __g > __eb && Tr::eq(c, __g[-1]) ? Tr::to_int_type(*--__g) : pbackfail(Tr::to_int_type(c));
  }
  int_type sungetc() { return __g > __eb ? Tr::to_int_type(*--__g) : pbackfail(Tr::eof()); }
  long in_avail() { return __g < __eg ? __eg - __g : showmanyc(); }
  basic_streambuf* pubsetbuf(C* s, long n) { return setbuf(s, n); }
  long pubseekoff(long off, int dir, int which = 24) { return seekoff(off, dir, which); }
  long pubseekpos(long pos, int which = 24) { return seekpos(pos, which); }
  int pubsync() { return sync(); }
  locale pubimbue(const locale& l) { locale o = __loc; imbue(l); __loc = l; return o; }
  locale getloc() const { return __loc; }
  int_type sputc(C c) { return __p < __ep ? Tr::to_int_type(*__p++ = c) : overflow(Tr::to_int_type(c)); }
  long sputn(const C* s, long n) { return xsputn(s, n); }

 protected:
  C *__eb = nullptr, *__g = nullptr, *__eg = nullptr, *__pb = nullptr, *__p = nullptr, *__ep = nullptr;
  locale __loc;
  basic_streambuf() {}
  basic_streambuf(const basic_streambuf&) = default;
  basic_streambuf& operator=(const basic_streambuf&) = default;
  void swap(basic_streambuf& o) { basic_streambuf t = *this; *this = o, o = t; }
  C* eback() const { return __eb; }
  C* gptr() const { return __g; }
  C* egptr() const { return __eg; }
  void gbump(int n) { __g += n; }
  void setg(C* b, C* g, C* e) { __eb = b, __g = g, __eg = e; }
  C* pbase() const { return __pb; }
  C* pptr() const { return __p; }
  C* epptr() const { return __ep; }
  void pbump(int n) { __p += n; }
  void setp(C* b, C* e) { __pb = __p = b, __ep = e; }
  virtual void imbue(const locale&) {}
  virtual basic_streambuf* setbuf(C*, long) { return this; }
  virtual long seekoff(long, int, int = 24) { return -1; }
  virtual long seekpos(long, int = 24) { return -1; }
  virtual long showmanyc() { return 0; }
  virtual int_type overflow(int_type = Tr::eof()) { return Tr::eof(); }
  virtual long xsputn(const C* s, long n) {
    long i = 0;
    while (i < n) {
      long k = __ep - __p < n - i ? __ep - __p : n - i;
      if (k > 0) Tr::copy(__p, s + i, (unsigned long)k), __p += k, i += k;
      else if (Tr::eq_int_type(overflow(Tr::to_int_type(s[i])), Tr::eof())) break;
      else ++i;
    }
    return i;
  }
  virtual int sync() { return 0; }
  virtual int_type underflow() { return Tr::eof(); }
  virtual int_type uflow() {
    int_type c = underflow();
    if (!Tr::eq_int_type(c, Tr::eof()) && __g < __eg) ++__g;
    return c;
  }
  virtual int_type pbackfail(int_type = Tr::eof()) { return Tr::eof(); }
  virtual long xsgetn(C* s, long n) {
    long i = 0;
    while (i < n) {
      long k = __eg - __g < n - i ? __eg - __g : n - i;
      if (k > 0) {
        Tr::copy(s + i, __g, (unsigned long)k), __g += k, i += k;
      } else {
        int_type c = uflow();
        if (Tr::eq_int_type(c, Tr::eof())) break;
        s[i++] = Tr::to_char_type(c);
      }
    }
    return i;
  }
};
template <> class basic_streambuf<char, char_traits<char>> {
  friend class basic_ostream<char, char_traits<char>>;

 public:
  typedef char char_type;
  typedef char_traits<char> traits_type;
  typedef int int_type;
  typedef long pos_type;
  typedef long off_type;
  virtual ~basic_streambuf() {}
  locale pubimbue(const locale& l) { locale o = __loc; imbue(l); __loc = l; return o; }
  locale getloc() const { return __loc; }
  basic_streambuf* pubsetbuf(char* s, long n) { return setbuf(s, n); }
  long pubseekoff(long off, int dir, int which = 24) { return seekoff(off, dir, which); }
  long pubseekpos(long p, int which = 24) { return seekpos(p, which); }
  int pubsync() { return sync(); }
  long in_avail() { return __g < __eg ? __eg - __g : showmanyc(); }
  int snextc() { return sbumpc() == -1 ? -1 : sgetc(); }
  int sbumpc() { return __g < __eg ? (unsigned char)*__g++ : uflow(); }
  int sgetc() { return __g < __eg ? (unsigned char)*__g : underflow(); }
  long sgetn(char* s, long n) { return xsgetn(s, n); }
  int sputbackc(char c) { return __g > __eb && __g[-1] == c ? (unsigned char)*--__g : pbackfail((unsigned char)c); }
  int sungetc() { return __g > __eb ? (unsigned char)*--__g : pbackfail(-1); }
  int sputc(char c) { return __p < __ep ? (unsigned char)(*__p++ = c) : overflow((unsigned char)c); }
  long sputn(const char* s, long n) { return xsputn(s, n); }
  void swap(basic_streambuf& o) {
    std::swap(__eb, o.__eb), std::swap(__g, o.__g), std::swap(__eg, o.__eg);
    std::swap(__pb, o.__pb), std::swap(__p, o.__p), std::swap(__ep, o.__ep), std::swap(__loc, o.__loc);
  }

 protected:
  basic_streambuf() {}
  basic_streambuf(const basic_streambuf& o) = default;
  basic_streambuf& operator=(const basic_streambuf& o) = default;
  char* eback() const { return __eb; }
  char* gptr() const { return __g; }
  char* egptr() const { return __eg; }
  void gbump(int n) { __g += n; }
  void setg(char* b, char* g, char* e) { __eb = b, __g = g, __eg = e; }
  char* pbase() const { return __pb; }
  char* pptr() const { return __p; }
  char* epptr() const { return __ep; }
  void pbump(int n) { __p += n; }
  void setp(char* b, char* e) { __pb = __p = b, __ep = e; }
  virtual void imbue(const locale&) {}
  virtual basic_streambuf* setbuf(char*, long) { return this; }
  virtual long seekoff(long, int, int = 24) { return -1; }
  virtual long seekpos(long, int = 24) { return -1; }
  virtual int sync() { return 0; }
  virtual long showmanyc() { return 0; }
  virtual long xsgetn(char* s, long n) {
    long k = 0;
    while (k < n) {
      if (__g < __eg) {
        long m = __eg - __g < n - k ? __eg - __g : n - k;
        memcpy(s + k, __g, m), __g += m, k += m;
      } else {
        int c = uflow();
        if (c == -1) break;
        s[k++] = (char)c;
      }
    }
    return k;
  }
  virtual int underflow() { return -1; }
  virtual int uflow() {
    if (underflow() == -1) return -1;
    return (unsigned char)*__g++;
  }
  virtual int pbackfail(int = -1) { return -1; }
  virtual long xsputn(const char* s, long n) {
    long k = 0;
    while (k < n) {
      if (__p < __ep) {
        long m = __ep - __p < n - k ? __ep - __p : n - k;
        memcpy(__p, s + k, m), __p += m, k += m;
      } else if (overflow((unsigned char)s[k]) == -1) {
        break;
      } else {
        ++k;
      }
    }
    return k;
  }
  virtual int overflow(int = -1) { return -1; }

 public:
  char *__eb = nullptr, *__g = nullptr, *__eg = nullptr, *__pb = nullptr, *__p = nullptr, *__ep = nullptr;
  locale __loc;
  bool __quiet = false;
  bool __stable = false;
  bool __spare = false;
};

template <> class basic_ios<char, char_traits<char>> : public ios_base {
 public:
  typedef char char_type;
  typedef char_traits<char> traits_type;
  typedef int int_type;
  typedef long pos_type;
  typedef long off_type;
  explicit basic_ios(streambuf* sb) { init(sb); }
  explicit operator bool() const { return !(__st & 5); }
  bool operator!() const { return __st & 5; }
  iostate rdstate() const { return __st; }
  void clear(iostate s = goodbit) {
    __st = __sb ? s : s | badbit;
    if (__st & __ex) __ftl_ios_fail_p();
  }
  void setstate(iostate s) { clear(__st | s); }
  void __caught(iostate b = badbit) {
    __st |= b;
    if constexpr (__builtin_ftl_exceptions())
      if (__ex & b) throw;
  }
  bool good() const { return !__st; }
  bool eof() const { return __st & eofbit; }
  bool fail() const { return __st & 5; }
  bool bad() const { return __st & badbit; }
  iostate exceptions() const { return __ex; }
  void exceptions(iostate e) { __ex = e, __ftl_ios_fail_p = __ftl_ios_fail; clear(__st); }
  ostream* tie() const { return __tie; }
  ostream* tie(ostream* t) { ostream* o = __tie; __tie = t, __ftl_tie_flush_p = __ftl_tie_flush; __resync(); return o; }
  streambuf* rdbuf() const { return __sb; }
  streambuf* rdbuf(streambuf* sb) { streambuf* o = __sb; __sb = sb; clear(); return o; }
  basic_ios& copyfmt(const basic_ios& o) {
    if (this == &o) return *this;
    __call(erase_event);
    __fill = o.__fill, __tie = o.__tie;
    __copy_state(o);
    __call(copyfmt_event);
    exceptions(o.__ex);
    __resync();
    return *this;
  }
  char fill() const { return __fill; }
  char fill(char c) { char o = __fill; __fill = c; return o; }
  locale imbue(const locale& l) {
    locale o = ios_base::imbue(l);
    if (__sb) __sb->pubimbue(l);
    return o;
  }
  char narrow(char c, char d) const { return __lc && __ftl_loc_ct ? __ftl_loc_ct(__loc, c, d, false) : c; }
  char widen(char c) const { return __lc && __ftl_loc_ct ? __ftl_loc_ct(__loc, c, c, true) : c; }
  basic_ios(const basic_ios&) = delete;
  basic_ios& operator=(const basic_ios&) = delete;

  streambuf* __sb = nullptr;
  ostream* __tie;
  char __fill;
  void __resync() { __slow = (__fl & unitbuf) | (__w != 0) << 1 | __lc | (__tie != nullptr) << 2; }

 protected:
  basic_ios() {}
  void init(streambuf* sb) {
    __sb = sb, __tie = nullptr, __fill = ' ', __st = sb ? goodbit : badbit, __ex = 0;
    __fl = skipws | dec, __prec = 6, __w = 0, __slow = __lc = __loc.__r != nullptr;
  }
  void move(basic_ios& o) {
    __move_state(o);
    __fill = o.__fill, __tie = o.__tie, o.__tie = nullptr;
    __sb = nullptr;
    __resync(), o.__resync();
  }
  void move(basic_ios&& o) { move(o); }
  void swap(basic_ios& o) noexcept {
    __swap_state(o);
    std::swap(__fill, o.__fill), std::swap(__tie, o.__tie);
    __resync(), o.__resync();
  }
  void set_rdbuf(streambuf* sb) { __sb = sb; }
};

int __ftl_u64_dec_fast(unsigned long v, char* p);
int __ftl_fmt_u64(char* b, unsigned long v);
inline int __ftl_fmt_uint(char* b, unsigned long u, bool neg, int fl) {
  int bf = fl & ios_base::basefield;
  int base = bf == ios_base::oct ? 8 : bf == ios_base::hex ? 16 : 10;
  char t[32];
  int i = 32;
  const char* dg = fl & ios_base::uppercase ? "0123456789ABCDEF" : "0123456789abcdef";
  if (base == 10) {
    int n = __ftl_u64_dec_fast(u, t);
    int k = 0;
    if (neg) b[k++] = '-';
    else if (fl & ios_base::showpos) b[k++] = '+';
    memcpy(b + k, t, n);
    return k + n;
  }
  do t[--i] = dg[u % base], u /= base; while (u);
  int k = 0;
  if ((fl & ios_base::showbase) && !(i == 31 && t[31] == '0')) {
    b[k++] = '0';
    if (base == 16) b[k++] = fl & ios_base::uppercase ? 'X' : 'x';
  }
  memcpy(b + k, t + i, 32 - i);
  return k + 32 - i;
}
void __ftl_sink_open(void* save, char* buf, unsigned long n);
int __ftl_sink_close(void* save);
void __ftl_put_fmt_f64(double v, int width, int flags, int prec, int mode);
void __ftl_put_fmt_hexf(double v, int width, int flags, int prec, int upper);
int __ftl_od_g_short(char* out, double v, int prec, int upper);
inline int __ftl_od_fmt_float(char* b, int bn, double v, long double lv, bool ld, int fl, long prec) {
  int ff = fl & ios_base::floatfield;
  bool up = fl & ios_base::uppercase;
  int p = prec < 0 ? 6 : (int)prec;
  if (!ld) {
    int mode = ff == ios_base::fixed ? 'f' : ff == ios_base::scientific ? 'e' : ff ? 'a' : 'g';
    int f = (fl & ios_base::showpos ? 4 : 0) | (fl & ios_base::showpoint ? 256 : 0) | (up ? 64 : 0);
    long save[16];
    __ftl_sink_open(save, b, bn);
    if (mode == 'a') __ftl_put_fmt_hexf(v, 0, f & ~64, -1, up);
    else __ftl_put_fmt_f64(v, 0, f, p, mode);
    return __ftl_sink_close(save);
  }
  char f[16], *q = f;
  *q++ = '%';
  if (fl & ios_base::showpos) *q++ = '+';
  if (fl & ios_base::showpoint) *q++ = '#';
  if (ff != (ios_base::fixed | ios_base::scientific)) *q++ = '.', *q++ = '*';
  *q++ = 'L';
  *q++ = ff == ios_base::fixed ? (up ? 'F' : 'f') : ff == ios_base::scientific ? (up ? 'E' : 'e')
       : ff ? (up ? 'A' : 'a') : (up ? 'G' : 'g');
  *q = 0;
  if (ff == (ios_base::fixed | ios_base::scientific)) return snprintf(b, bn, f, lv);
  return snprintf(b, bn, f, p, lv);
}

inline bool __ftl_lazy_sync;
__attribute__((noinline)) ostream& __ftl_put_slow(ostream& o, const char* s, long n, long pfx);
inline ostream& (*__ftl_loc_put)(ostream& o, const void* v, int kind);
inline bool (*__ftl_loc_get)(istream& is, void* v, int kind);
template <class S> int __ftl_sb_copy(S* f, S* t, int d, long& k) {
  int c;
  while ((c = f->sgetc()) != -1 && c != d) {
    long n = f->__eg - f->__g, w;
    if (n <= 0) {
      if (t->sputc((char)c) == -1) break;
      f->sbumpc(), ++k;
      continue;
    }
    if (const char* q = d < 0 ? nullptr : (const char*)memchr(f->__g, d, n)) n = q - f->__g;
    w = t->sputn(f->__g, n), f->__g += w, k += w;
    if (w < n) break;
  }
  return c;
}
__attribute__((noinline)) ostream& __ftl_int_slow(ostream& o, long v, unsigned long uv, int kind);
template <> class basic_ostream<char, char_traits<char>> : virtual public basic_ios<char> {
 public:
  explicit basic_ostream(streambuf* sb) { this->init(sb); }
  struct __std_err { basic_ostream* t; };
  basic_ostream(streambuf* sb, __std_err e) { this->init(sb), __tie = e.t, __fl |= unitbuf, __slow = unitbuf | 4, __ftl_tie_flush_p = __ftl_tie_flush; }
  virtual ~basic_ostream() {}
  class sentry {
    basic_ostream& __os;

   public:
    bool __ok;
    explicit sentry(basic_ostream& os) : __os(os) {
      if (!os.__st && os.__tie) __ftl_tie_flush_p(os.__tie);
      __ok = !os.__st;
      if (os.__st & badbit) os.clear(os.__st | failbit);
    }
    ~sentry() {
      if (!(__os.__fl & unitbuf) || __os.__st) return;
      if constexpr (__builtin_ftl_exceptions())
        if (uncaught_exceptions()) return;
      if (__os.__sb && __os.__sb->sync() == -1) __os.__st |= badbit;
    }
    explicit operator bool() const { return __ok; }
    sentry(const sentry&) = delete;
    sentry& operator=(const sentry&) = delete;
  };
  [[gnu::always_inline]] streambuf* __plain(long n, int m = 0) {
    basic_ios<char>& i = *this;
    streambuf* b = i.__sb;
    return !(i.__st | i.__slow | (i.__fl & m)) && b->__ep - b->__p >= n ? b : nullptr;
  }
  [[gnu::always_inline]] basic_ostream& __put(const char* s, long n) {
    if (streambuf* b = __plain(n)) {
      memcpy(b->__p, s, n), b->__p += n;
      return *this;
    }
    return __ftl_put_slow(*this, s, n, 0);
  }
  basic_ostream& __put_slow_(const char* s, long n, long pfx) {
    sentry k(*this);
    if (!k.__ok) return *this;
    long w = __w;
    __w = 0;
    if (w) return __ftl_put_pad_p(*this, s, n, pfx, w);
    try {
      if (__sb->xsputn(s, n) != n) clear(__st | badbit);
    } catch (...) {
      __caught();
    }
    return *this;
  }
  basic_ostream& __put_pad_(const char* s, long n, long pfx, long w) {
    this->__resync();
    try {
      long pad = w - n;
      int a = __fl & adjustfield;
      bool ok = true;
      auto fill = [&] { for (long i = 0; i < pad && ok; ++i) ok = __sb->sputc(__fill) != -1; };
      if (a == left) ok = __sb->sputn(s, n) == n, fill();
      else if (a == internal && pad > 0) ok = __sb->sputn(s, pfx) == pfx, fill(), ok = ok && __sb->sputn(s + pfx, n - pfx) == n - pfx;
      else fill(), ok = ok && __sb->sputn(s, n) == n;
      if (!ok) setstate(badbit);
    } catch (...) {
      __caught();
    }
    return *this;
  }
  [[gnu::always_inline]] basic_ostream& __int(long v, unsigned long uv, bool sgn, bool ll = false) {
    streambuf* b;
    if ((b = __plain(24, (basefield & ~dec) | (sgn ? showpos : 0)))) {
      bool neg = sgn && v < 0;
      unsigned long u = !sgn ? uv : neg ? 0UL - (unsigned long)v : (unsigned long)v;
      char t[48];
      int i = __ftl_fmt_u64(t, u);
      t[i - 1] = '-';
      i -= neg;
      if (b->__spare) memcpy(b->__p, t + i, 24);
      else memcpy(b->__p, t + i, 24 - i);
      b->__p += 24 - i;
      return *this;
    }
    return __ftl_int_slow(*this, v, uv, sgn | ll << 1);
  }
  basic_ostream& __int_slow_(long v, unsigned long uv, int kind) {
    const bool sgn = kind & 1;
    char b[40];
    int f = __fl;
    bool dec10 = (f & basefield) != oct && (f & basefield) != hex;
    bool neg = sgn && dec10 && v < 0;
    unsigned long u = !dec10 || !sgn ? uv : neg ? 0UL - (unsigned long)v : (unsigned long)v;
    if (__lc && __ftl_loc_put) return __ftl_loc_put(*this, sgn && dec10 ? (const void*)&v : &uv, kind);
    if (!sgn || !dec10) f &= ~showpos;
    int n = __ftl_fmt_uint(b, u, neg, f);
    long pfx = neg || (f & showpos) ? 1 : !dec10 && (f & showbase) && b[0] == '0' && n > 1 && (b[1] | 32) == 'x' ? 2 : 0;
    return __ftl_put_slow(*this, b, n, pfx);
  }
  basic_ostream& operator<<(bool v) {
    if (__lc && __ftl_loc_put) return __ftl_loc_put(*this, &v, 4);
    if (__fl & boolalpha) return __ftl_put_slow(*this, v ? "true" : "false", 5 - v, 0);
    return __int(v, v, true);
  }
  basic_ostream& operator<<(short v) { return __int(v, (unsigned short)v, true); }
  basic_ostream& operator<<(unsigned short v) { return __int(v, v, false); }
  basic_ostream& operator<<(int v) {
    unsigned uv = (unsigned)v, neg = uv >> 31, m = (uv ^ (0u - neg)) + neg;
    streambuf* b;
    if ((b = __plain(24, (basefield & ~dec) | showpos))) {
      char t[48];
      int i = __ftl_fmt_u64(t, m);
      t[i - 1] = '-';
      i -= (int)neg;
      if (b->__spare) memcpy(b->__p, t + i, 24);
      else memcpy(b->__p, t + i, 24 - i);
      b->__p += 24 - i;
      return *this;
    }
    return __ftl_int_slow(*this, neg ? -(long)m : (long)m, uv, true);
  }
  basic_ostream& operator<<(unsigned v) { return __int(v, v, false); }
  basic_ostream& operator<<(long v) { return __int(v, (unsigned long)v, true); }
  basic_ostream& operator<<(unsigned long v) { return __int((long)v, v, false); }
  basic_ostream& operator<<(long long v) { return __int(v, (unsigned long)v, true, true); }
  basic_ostream& operator<<(unsigned long long v) { return __int((long)v, v, false, true); }
  basic_ostream& operator<<(double v) { return __flt_(v, 0, false); }
  basic_ostream& operator<<(float v) { return __flt_(v, 0, false); }
  basic_ostream& operator<<(long double v) { return __flt_(0, v, true); }
  template <class F> requires(is_floating_point_v<F> && !is_same_v<F, float> && !is_same_v<F, double>
                              && !is_same_v<F, long double>)
  basic_ostream& operator<<(F v) {
    if constexpr (sizeof(F) <= 8) return __flt_((double)v, 0, false);
    else return __flt_(0, (long double)v, true);
  }
  basic_ostream& __flt_(double v, long double lv, bool ld) {
    if (streambuf* sb = ld || (unsigned long)__prec > 17 ? nullptr : __plain(32, floatfield | showpoint | showpos))
      if (int n = __ftl_od_g_short(sb->__p, v, (int)__prec, __fl & uppercase); n >= 0)
        return sb->__p += n, *this;
    if (__lc && __ftl_loc_put) return __ftl_loc_put(*this, ld ? (const void*)&lv : &v, ld ? 6 : 5);
    char b[512];
    int n = __ftl_od_fmt_float(b, sizeof b, v, lv, ld, __fl, __prec);
    if (n >= (int)sizeof b) {
      string s(n, 0);
      __ftl_od_fmt_float(&s[0], n + 1, v, lv, ld, __fl, __prec);
      return __ftl_put_slow(*this, s.data(), n, s[0] == '-' || s[0] == '+');
    }
    if (streambuf* sb = __plain(n)) return memcpy(sb->__p, b, n), sb->__p += n, *this;
    return __ftl_put_slow(*this, b, n, b[0] == '-' || b[0] == '+' ? 1 : n > 1 && b[0] == '0' && (b[1] | 32) == 'x' ? 2 : 0);
  }
  basic_ostream& operator<<(const void* p) {
    if (__lc && __ftl_loc_put) return __ftl_loc_put(*this, &p, 7);
    int f = __fl;
    char b[40];
    int n = __ftl_fmt_uint(b, (unsigned long)p, false, (f & ~(basefield | uppercase)) | hex | showbase);
    return __ftl_put_slow(*this, b, n, n > 1 ? 2 : 0);
  }
  basic_ostream& operator<<(const volatile void* p) { return *this << const_cast<const void*>(p); }
  basic_ostream& operator<<(decltype(nullptr)) { return __ftl_put_slow(*this, "nullptr", 7, 0); }
  basic_ostream& operator<<(basic_ostream& (*f)(basic_ostream&)) { return f(*this); }
  basic_ostream& operator<<(basic_ios<char>& (*f)(basic_ios<char>&)) { f(*this); return *this; }
  basic_ostream& operator<<(ios_base& (*f)(ios_base&)) { f(*this); return *this; }
  basic_ostream& operator<<(streambuf* sb) {
    sentry k(*this);
    if (!sb) return setstate(badbit), *this;
    if (!k) return *this;
    long n = 0;
    try {
      __ftl_sb_copy(sb, __sb, -1, n);
    } catch (...) { __caught(failbit); }
    if (!n) setstate(failbit);
    return *this;
  }
  basic_ostream& put(char c) {
    if (streambuf* b = __plain(1)) return *b->__p++ = c, *this;
    sentry k(*this);
    if (k.__ok) {
      try {
        if (__sb->sputc(c) == -1) clear(__st | badbit);
      } catch (...) { __caught(); }
    }
    return *this;
  }
  basic_ostream& write(const char* s, long n) {
    if (streambuf* b = __plain(n)) return memcpy(b->__p, s, n), b->__p += n, *this;
    sentry k(*this);
    if (k) {
      try {
        if (__sb->sputn(s, n) != n) setstate(badbit);
      } catch (...) { __caught(); }
    }
    return *this;
  }
  basic_ostream& flush() {
    if (__sb) {
      sentry k(*this);
      if (k.__ok) {
        try {
          if (__sb->sync() == -1) clear(__st | badbit);
        } catch (...) { __caught(); }
      }
    }
    return *this;
  }
  long tellp() {
    sentry k(*this);
    return fail() ? -1 : __sb->pubseekoff(0, cur, out);
  }
  basic_ostream& seekp(long p) {
    sentry k(*this);
    if (!fail() && __sb->pubseekpos(p, out) == -1) setstate(failbit);
    return *this;
  }
  basic_ostream& seekp(long off, seekdir d) {
    sentry k(*this);
    if (!fail() && __sb->pubseekoff(off, d, out) == -1) setstate(failbit);
    return *this;
  }

 protected:
  basic_ostream(basic_ostream&& o) { this->move(o); }
  struct __noinit {};
  explicit basic_ostream(__noinit) {}
  basic_ostream& operator=(basic_ostream&& o) { this->swap(o); return *this; }
  void swap(basic_ostream& o) { basic_ios<char>::swap(o); }
  basic_ostream(const basic_ostream&) = delete;
};
[[gnu::noinline]] inline ostream& __ftl_put_pad(ostream& o, const char* s, long n, long pfx, long w) {
  return o.__put_pad_(s, n, pfx, w);
}
__attribute__((noinline)) inline ostream& __ftl_put_slow(ostream& o, const char* s, long n, long pfx) {
  return o.__put_slow_(s, n, pfx);
}
__attribute__((noinline)) inline ostream& __ftl_int_slow(ostream& o, long v, unsigned long uv, int kind) {
  return o.__int_slow_(v, uv, kind);
}
[[gnu::noinline]] inline void __ftl_tie_flush_slow(ostream* t) { __ftl_lazy_sync = true, t->flush(), __ftl_lazy_sync = false; }
extern long __ftl_osynced, __ftl_olen;
inline void __ftl_tie_flush(ostream* t) {
  streambuf* b = t->__sb;
  if (!b || !b->__quiet || b->__p != b->__pb || (ios_base::__sync && __ftl_olen != __ftl_osynced)) __ftl_tie_flush_slow(t);
}
inline ostream& operator<<(ostream& os, char c) {
  if (streambuf* b = os.__plain(1)) return *b->__p++ = c, os;
  return __ftl_put_slow(os, &c, 1, 0);
}
inline ostream& operator<<(ostream& os, signed char c) { return os << (char)c; }
inline ostream& operator<<(ostream& os, unsigned char c) { return os << (char)c; }
inline ostream& operator<<(ostream& os, const char* s) {
  if (!s) return os.clear(os.__st | ios_base::badbit), os;
  return os.__put(s, (long)strlen(s));
}
inline ostream& operator<<(ostream& os, const signed char* s) { return os << (const char*)s; }
inline ostream& operator<<(ostream& os, const unsigned char* s) { return os << (const char*)s; }
template <class Tr, class Tr2, class A>
basic_ostream<char, Tr>& operator<<(basic_ostream<char, Tr>& os, const basic_string<char, Tr2, A>& s) {
  return os.__put(s.data(), (long)s.size());
}
template <class Tr> basic_ostream<char, Tr>& operator<<(basic_ostream<char, Tr>& os, string_view s) {
  return os.__put(s.data(), (long)s.size());
}
template <class S, class T> requires(is_convertible_v<S*, ostream*> && !is_lvalue_reference_v<S>)
S&& operator<<(S&& os, const T& x) {
  (ostream&)os << x;
  return (S&&)os;
}
template <class C> concept __ftl_wide_char = is_same_v<C, wchar_t> || is_same_v<C, char8_t> || is_same_v<C, char16_t> || is_same_v<C, char32_t>;
template <__ftl_wide_char C> void operator<<(ostream&, C) = delete;
template <__ftl_wide_char C> void operator<<(ostream&, const C*) = delete;
//@section iterator locale ios iomanip sstream iostream fstream istream ostream streambuf filesystem syncstream spanstream ?endl
[[gnu::noinline]] inline void __ftl_unf(ostream& os, bool sync) {
  ostream::sentry k(os);
  if (k.__ok) {
    try {
      if ((sync ? os.__sb->sync() : os.__sb->sputc(os.widen('\n'))) == -1) os.clear(os.__st | ios_base::badbit);
    } catch (...) { os.__caught(); }
  }
}
//@cuda
//@else
int __ftl_endl_lazy();
//@end-cuda
[[gnu::noinline]] inline ostream& endl(ostream& os) {
  if (streambuf* b = os.__plain(1)) *b->__p++ = '\n';
  else __ftl_unf(os, false);
//@cuda
  if (os.__sb) __ftl_unf(os, true);
//@else
  if (os.__sb) __ftl_lazy_sync = __ftl_endl_lazy(), __ftl_unf(os, true), __ftl_lazy_sync = false;
//@end-cuda
  return os;
}
//@section iterator locale ios iomanip sstream iostream fstream istream ostream streambuf filesystem syncstream spanstream
inline ostream& ends(ostream& os) { return os.put('\0'); }
//@section iterator locale ios iomanip sstream iostream fstream istream ostream streambuf filesystem syncstream spanstream ?flush
inline ostream& flush(ostream& os) { return os.flush(); }
//@section iterator locale ios iomanip sstream iostream fstream istream ostream streambuf filesystem syncstream spanstream

const char* __ftl_dec_parse(const char* p, const char* l, int neg, int fl, double* v);
inline const char* __ftl_od_dec_parse(const char* p, const char* l, int neg, int fl, double* v) {
  return __ftl_dec_parse(p, l, neg, fl, v);
}
template <class T> T __ftl_od_strto(const char* s, char** e) {
  if constexpr (is_same_v<T, float>) return strtof(s, e);
  else if constexpr (is_same_v<T, double>) return strtod(s, e);
  else return strtold(s, e);
}
inline streambuf* __ftl_cin_sb = nullptr;
extern char __ftl_ibuf[65536];
extern __thread long __ftl_ipos, __ftl_ilen, __ftl_idrop;
inline long __ftl_cin_pos, __ftl_cin_drop;
inline void __ftl_cin_give(streambuf* b) {
  if (b->__g) __ftl_ipos = __ftl_cin_pos = b->__g - __ftl_ibuf;
}
[[gnu::noinline]] int __ftl_cin_fast(istream& is, unsigned long* u);
inline void __ftl_cin_check(streambuf* b) {
  if (b->__g && (__ftl_ipos != __ftl_cin_pos || __ftl_idrop != __ftl_cin_drop)) b->__eb = b->__g = b->__eg = nullptr;
}

inline bool __ftl_space(int c) { return c == ' ' || unsigned(c - '\t') < 5; }
inline bool __ftl_space(int c, const unsigned short* tab) { return tab ? tab[c] & 1 : __ftl_space(c); }
inline const unsigned short* __ftl_ctab(const ios_base& s) { return s.__lc && __ftl_loc_tab ? __ftl_loc_tab(s.__loc) : nullptr; }
template <class T> istream& __ftl_num_general(istream& is, T& v);
template <> class basic_istream<char, char_traits<char>> : virtual public basic_ios<char> {
 public:
  explicit basic_istream(streambuf* sb) { this->init(sb); }
  basic_istream(streambuf* sb, ostream* t) { this->init(sb), __tie = t, __slow = 4, __ftl_tie_flush_p = __ftl_tie_flush; }
  virtual ~basic_istream() {}
  class sentry {
    bool __ok;
    basic_istream& __is;

   public:
    ~sentry() { if (__is.__sb == __ftl_cin_sb && __ftl_cin_sb) __ftl_cin_give(__ftl_cin_sb); }
    explicit sentry(basic_istream& is, bool noskip = false) : __is(is) {
      if (is.__sb == __ftl_cin_sb && __ftl_cin_sb) __ftl_cin_check(__ftl_cin_sb);
      if (is.good()) {
        if (is.__tie) __ftl_tie_flush(is.__tie);
        if (!noskip && (is.__fl & skipws)) try {
          streambuf* b = is.__sb;
          const unsigned short* tab = __ftl_ctab(is);
          for (;;) {
            char *p = b->__g, *e = b->__eg;
            while (p < e && __ftl_space((unsigned char)*p, tab)) ++p;
            b->__g = p;
            if (p < e) break;
            int c = b->sgetc();
            if (c == -1) {
              is.setstate(eofbit | failbit);
              break;
            }
            if (!__ftl_space(c, tab)) break;
            if (b->__g == b->__eg) b->sbumpc();
          }
        } catch (...) {
          if (is.__st & is.__ex) throw;
          is.__caught();
        }
      }
      __ok = is.good();
      if (!__ok) is.setstate(failbit);
    }
    explicit operator bool() const { return __ok; }
    sentry(const sentry&) = delete;
    sentry& operator=(const sentry&) = delete;
  };
  string __scan_overflow;
  int __scan(char* b, int n, bool flt, int base) {
    streambuf* sb = __sb;
    int k = 0, c = sb->sgetc();
    auto take = [&] {
      if (k < n - 1) b[k++] = (char)c;
      else __scan_overflow += (char)c;
      sb->sbumpc();
      c = sb->sgetc();
    };
    if (c == '+' || c == '-') take();
    if (!flt) {
      if ((base == 0 || base == 16) && c == '0') {
        take();
        if (c == 'x' || c == 'X') { take(); base = 16; }
        else if (!base) base = 8;
      }
      if (!base) base = 10;
      for (; c != -1; take()) {
        int d = c >= '0' && c <= '9' ? c - '0' : (c | 32) >= 'a' && (c | 32) <= 'f' ? (c | 32) - 'a' + 10 : 99;
        if (d >= base) break;
      }
    } else {
      bool dot = false, expo = false, dig = false;
      for (; c != -1;) {
        if (c >= '0' && c <= '9') dig = true, take();
        else if (c == '.' && !dot && !expo) dot = true, take();
        else if ((c == 'e' || c == 'E') && !expo && dig) {
          expo = true, take();
          if (c == '+' || c == '-') take();
        } else break;
      }
    }
    if (c == -1) __st |= eofbit;
    b[k] = 0;
    return k;
  }
  template <class T> basic_istream& __num(T& v) {
    sentry k(*this);
    if (!k) return *this;
    if (__lc && __ftl_loc_get) {
      constexpr int kind = is_same_v<T, bool> ? 0 : is_same_v<T, short> ? 1 : is_same_v<T, unsigned short> ? 2
          : is_same_v<T, int> ? 3 : is_same_v<T, unsigned> ? 4 : is_same_v<T, long> ? 5 : is_same_v<T, unsigned long> ? 6
          : is_same_v<T, long long> ? 7 : is_same_v<T, unsigned long long> ? 8 : is_same_v<T, float> ? 9
          : is_same_v<T, double> ? 10 : is_same_v<T, long double> ? 11 : -1;
      if constexpr (kind >= 0)
        if (__ftl_loc_get(*this, &v, kind)) return *this;
    }
    try {
    if constexpr (is_same_v<T, double>) {
      streambuf* sb = __sb;
      const char *p = sb->__g, *e = sb->__eg, *d = p + (p < e && (*p == '+' || *p == '-'));
      double r;
      const char* q = d < e && ((unsigned)(*d - '0') < 10 || *d == '.') ? __ftl_od_dec_parse(d, e, *p == '-', 2, &r) : 0;
      bool n = q && !(q < e && (*q | 32) == 'e');
      if (n && q == e && sb->__stable) {
        sb->__g = (char*)e;
        bool end = sb->sgetc() == -1;
        sb->__g = (char*)p;
        if (end) setstate(eofbit);
        else n = 0;
      }
      if (n && (q < e || (__st & eofbit))) {
        sb->__g = (char*)q;
        if (r - r != 0) v = r > 0 ? numeric_limits<double>::max() : -numeric_limits<double>::max(), setstate(failbit);
        else v = r;
        return *this;
      }
    }
    if constexpr (is_integral_v<T>)
      if ((__fl & basefield) && (__fl & basefield) != oct && (__fl & basefield) != hex) {
        streambuf* sb = __sb;
        int c = sb->sgetc();
        bool neg = c == '-', any = false, ovf = false;
        int nd = 0;
        if (c == '-' || c == '+') {
          if (sb->__g < sb->__eg) ++sb->__g;
          else sb->sbumpc();
          c = sb->__g < sb->__eg ? (unsigned char)*sb->__g : sb->sgetc();
        }
        unsigned long u = 0;
        while (c != -1 && (unsigned)(c - '0') < 10) {
          char *p = sb->__g, *e = sb->__eg;
          char one = (char)c;
          bool unbuf = p == e;
          if (unbuf) p = &one, e = p + 1;
          while (p < e && (unsigned)(*p - '0') < 10) {
            unsigned d = (unsigned)(*p++ - '0');
            if (nd < 19) u = u * 10 + d, nd += u != 0;
            else if (u > 1844674407370955161UL || (u == 1844674407370955161UL && d > 5)) ovf = true;
            else u = u * 10 + d;
          }
          any = true;
          if (unbuf) {
            sb->sbumpc(), c = sb->sgetc();
            continue;
          }
          sb->__g = p;
          c = p < e ? (unsigned char)*p : sb->sgetc();
        }
        int err = c == -1 ? eofbit : goodbit;
        if (!any) {
          v = 0;
          setstate(err | failbit);
          return *this;
        }
        bool bad;
        if constexpr (is_unsigned_v<T>) {
          bad = ovf || u > (T)-1;
          v = bad ? (T)-1 : neg ? (T)(0 - (T)u) : (T)u;
        } else {
          unsigned long lim = neg ? (unsigned long)numeric_limits<T>::max() + 1 : (unsigned long)numeric_limits<T>::max();
          bad = ovf || u > lim;
          v = bad ? (neg ? numeric_limits<T>::min() : numeric_limits<T>::max()) : neg ? (T)(0 - u) : (T)u;
        }
        if (bad) err |= failbit;
        if (err) setstate(err);
        return *this;
      }
    return __ftl_num_general(*this, v);
    } catch (...) {
      if (__st & __ex) throw;
      __caught();
      return *this;
    }
  }
  template <class T> basic_istream& __num_general(T& v) {
    int err = 0;
    try {
      char b[400];
      int bf = __fl & basefield;
      int base = bf == oct ? 8 : bf == hex ? 16 : bf ? 10 : 0;
      constexpr bool flt = is_floating_point_v<T>;
      int n = __scan(b, sizeof b, flt, base);
      string all;
      const char* src = b;
      if (!__scan_overflow.empty()) all.assign(b, n), all += __scan_overflow, __scan_overflow.clear(), src = all.c_str(), n = (int)all.size();
      char* e = nullptr;
      if constexpr (flt) {
        errno = 0;
        T r = __ftl_od_strto<T>(src, &e);
        if (!n || e != src + n) v = 0, err = failbit;
        else if (errno == ERANGE && (r > 1 || r < -1))
          v = r > 0 ? numeric_limits<T>::max() : -numeric_limits<T>::max(), err = failbit;
        else v = r;
      } else {
        errno = 0;
        if (!n || ((src[0] == '+' || src[0] == '-') && n == 1)) {
          v = 0, err = failbit;
        } else if constexpr (is_unsigned_v<T>) {
          bool neg = src[0] == '-';
          unsigned long long r = strtoull(src + (src[0] == '-' || src[0] == '+'), &e, base);
          if (e != src + n) v = 0, err = failbit;
          else if (errno == ERANGE || r > (T)-1) v = (T)-1, err = failbit;
          else v = neg ? (T)(0 - (T)r) : (T)r;
        } else {
          long long r = strtoll(src, &e, base);
          if (e != src + n) v = 0, err = failbit;
          else if (errno == ERANGE || r > numeric_limits<T>::max() || r < numeric_limits<T>::min())
            v = r > 0 ? numeric_limits<T>::max() : numeric_limits<T>::min(), err = failbit;
          else v = (T)r;
        }
      }
    } catch (...) {
      __caught();
      return *this;
    }
    if (err) setstate(err);
    else if (__st & eofbit) setstate(eofbit);
    return *this;
  }
  template <class T> basic_istream& __int_in(T& v) {
    unsigned long u;
    int neg;
    if (__sb != __ftl_cin_sb || (neg = __ftl_cin_fast(*this, &u)) < 0) return __num(v);
    if constexpr (is_unsigned_v<T>) {
      if (u > (T)-1) v = (T)-1, setstate(failbit);
      else v = neg ? (T)(0 - (T)u) : (T)u;
    } else {
      unsigned long lim = (unsigned long)numeric_limits<T>::max() + neg;
      if (u > lim) v = neg ? numeric_limits<T>::min() : numeric_limits<T>::max(), setstate(failbit);
      else v = neg ? (T)(0 - u) : (T)u;
    }
    return *this;
  }
  basic_istream& operator>>(short& v) { return __int_in(v); }
  basic_istream& operator>>(unsigned short& v) { return __int_in(v); }
  basic_istream& operator>>(int& v) { return __int_in(v); }
  basic_istream& operator>>(unsigned& v) { return __int_in(v); }
  basic_istream& operator>>(long& v) { return __int_in(v); }
  basic_istream& operator>>(unsigned long& v) { return __int_in(v); }
  basic_istream& operator>>(long long& v) { return __int_in(v); }
  basic_istream& operator>>(unsigned long long& v) { return __int_in(v); }
  basic_istream& operator>>(float& v) { return __num(v); }
  basic_istream& operator>>(double& v) { return __num(v); }
  basic_istream& operator>>(long double& v) { return __num(v); }
  template <class T> requires(is_same_v<T, _Float16> || is_same_v<T, __bf16> || is_same_v<T, _Float32> || is_same_v<T, _Float64>)
  basic_istream& operator>>(T& v) {
    conditional_t<sizeof(T) == 8, double, float> x = 0, most = numeric_limits<T>::max();
    __num(x);
    if (x > most || x < -most) x = x > 0 ? most : -most, setstate(failbit);
    v = (T)x;
    return *this;
  }
  basic_istream& operator>>(bool& v) {
    if (__lc && __ftl_loc_get) {
      if (sentry k(*this); k) __ftl_loc_get(*this, &v, 0);
      return *this;
    }
    if (!(__fl & boolalpha)) {
      constexpr long untouched = -0x7ffffffffffffffeL;
      long l = untouched;
      __num(l);
      if (l == untouched && fail()) return *this;
      if (fail()) v = l != 0;
      else if (l == 0 || l == 1) v = l;
      else v = true, setstate(failbit);
      return *this;
    }
    sentry k(*this);
    if (!k) return *this;
    const char* t = "true"; const char* f = "false";
    int i = 0, c = 0;
    bool mt = true, mf = true;
    try {
      for (; (c = __sb->sgetc()) != -1; ++i) {
        bool a = mt && t[i] == c, b = mf && f[i] == c;
        if (!a && !b) break;
        mt = a, mf = b;
        __sb->sbumpc();
        if ((mt && !t[i + 1]) || (mf && !f[i + 1])) { ++i; break; }
      }
    } catch (...) { return __caught(badbit), *this; }
    if (mt && i == 4) v = true;
    else if (mf && i == 5) v = false;
    else v = false, setstate(failbit);
    if (c == -1) setstate(eofbit);
    return *this;
  }
  template <class P> requires is_same_v<P, void*>
  basic_istream& operator>>(P& p) {
    sentry k(*this);
    if (!k) return *this;
    if (__lc && __ftl_loc_get && __ftl_loc_get(*this, &p, 12)) return *this;
    char b[64];
    int n = 0;
    try {
      n = __scan(b, sizeof b, false, 16);
    } catch (...) { return __caught(badbit), *this; }
    __scan_overflow.clear();
    char* e;
    unsigned long u = strtoul(b, &e, 16);
    if (!n || e != b + n) p = nullptr, setstate(failbit);
    else p = (void*)u;
    return *this;
  }
  basic_istream& operator>>(basic_istream& (*f)(basic_istream&)) { return f(*this); }
  basic_istream& operator>>(basic_ios<char>& (*f)(basic_ios<char>&)) { f(*this); return *this; }
  basic_istream& operator>>(ios_base& (*f)(ios_base&)) { f(*this); return *this; }
  basic_istream& operator>>(streambuf* sb) {
    __gc = 0;
    sentry k(*this, false);
    if (!k) return *this;
    if (!sb) return setstate(failbit), *this;
    try {
      if (__ftl_sb_copy(__sb, sb, -1, __gc) == -1) setstate(eofbit);
    } catch (...) { __caught(failbit); }
    if (!__gc) setstate(failbit);
    return *this;
  }
  long gcount() const { return __gc; }
  int get() {
    __gc = 0;
    sentry k(*this, true);
    int c = -1;
    if (k) {
      try {
        c = __sb->sbumpc();
      } catch (...) { __caught(), setstate(failbit); return c; }
      if (c == -1) setstate(eofbit | failbit);
      else __gc = 1;
    }
    return c;
  }
  basic_istream& get(char& c) {
    int r = this->get();
    if (r != -1) c = (char)r;
    return *this;
  }
  basic_istream& get(char* s, long n, char d) {
    __gc = 0;
    sentry k(*this, true);
    int err = 0;
    if (k) {
      int c = 0;
      try {
        for (c = __sb->sgetc(); __gc < n - 1 && c != -1 && c != (unsigned char)d; c = __sb->snextc()) s[__gc++] = (char)c;
      } catch (...) { if (n > 0) s[__gc] = 0; __caught(); }
      if (c == -1) err = eofbit;
    }
    if (n > 0) s[__gc] = 0;
    if (!__gc) err |= failbit;
    if (err) setstate(err);
    return *this;
  }
  basic_istream& get(char* s, long n) { return this->get(s, n, widen('\n')); }
  basic_istream& get(streambuf& sb, char d) {
    __gc = 0;
    sentry k(*this, true);
    int err = 0;
    if (k) {
      int c = 0;
      long n = 0;
      try {
        while ((c = __sb->sgetc()) != -1 && c != (unsigned char)d && sb.sputc((char)c) != -1) __sb->sbumpc(), ++n;
        __gc = n;
      } catch (...) { __caught(); }
      if (c == -1) err = eofbit;
    }
    if (!__gc) err |= failbit;
    if (err) setstate(err);
    return *this;
  }
  basic_istream& get(streambuf& sb) { return this->get(sb, widen('\n')); }
  basic_istream& getline(char* s, long n, char d) {
    __gc = 0;
    sentry k(*this, true);
    int err = 0;
    long m = 0;
    if (k) {
      try {
        for (;;) {
          int c = __sb->sgetc();
          if (c == -1) { err = eofbit; break; }
          if (c == (unsigned char)d) { __sb->sbumpc(), ++__gc; break; }
          if (m >= n - 1) { err = failbit; break; }
          s[m++] = (char)c, __sb->sbumpc(), ++__gc;
        }
      } catch (...) { if (n > 0) s[m] = 0; __caught(); }
    }
    if (n > 0) s[m] = 0;
    if (!__gc) err |= failbit;
    if (err) setstate(err);
    return *this;
  }
  basic_istream& getline(char* s, long n) { return getline(s, n, widen('\n')); }
  basic_istream& ignore(long n = 1, int d = -1) {
    __gc = 0;
    sentry k(*this, true);
    if (k) {
      int c = 0;
      try {
        while (n == numeric_limits<long>::max() || __gc < n) {
          if ((c = __sb->sbumpc()) == -1) break;
          ++__gc;
          if (c == d) break;
        }
      } catch (...) { __caught(); }
      if (c == -1) setstate(eofbit);
    }
    return *this;
  }
  int peek() {
    __gc = 0;
    sentry k(*this, true);
    int c = -1;
    if (k) {
      try {
        c = __sb->sgetc();
      } catch (...) { __caught(); return c; }
      if (c == -1) setstate(eofbit);
    }
    return c;
  }
  basic_istream& read(char* s, long n) {
    __gc = 0;
    sentry k(*this, true);
    if (k) {
      try {
        __gc = __sb->sgetn(s, n);
      } catch (...) { __caught(); return *this; }
      if (__gc != n) setstate(eofbit | failbit);
    }
    return *this;
  }
  long readsome(char* s, long n) {
    __gc = 0;
    sentry k(*this, true);
    if (k) {
      long a = 0;
      try {
        if ((a = __sb->in_avail()) > 0) __gc = __sb->sgetn(s, a < n ? a : n);
      } catch (...) { __caught(); }
      if (a == -1) setstate(eofbit);
    }
    return __gc;
  }
  basic_istream& putback(char c) {
    __gc = 0;
    clear(__st & ~eofbit);
    sentry k(*this, true);
    try {
      if (k && __sb->sputbackc(c) == -1) setstate(badbit);
    } catch (...) { __caught(); }
    return *this;
  }
  basic_istream& unget() {
    __gc = 0;
    clear(__st & ~eofbit);
    sentry k(*this, true);
    try {
      if (k && __sb->sungetc() == -1) setstate(badbit);
    } catch (...) { __caught(); }
    return *this;
  }
  int sync() {
    if (!__sb) return -1;
    sentry k(*this, true);
    if (!k) return -1;
    int r = -1;
    try {
      r = __sb->pubsync();
    } catch (...) { __caught(); return r; }
    if (r == -1) setstate(badbit);
    return r == -1 ? -1 : 0;
  }
  long tellg() {
    sentry k(*this, true);
    try {
      if (!fail()) return __sb->pubseekoff(0, cur, in);
    } catch (...) { __caught(); }
    return -1;
  }
  basic_istream& seekg(long p) {
    clear(__st & ~eofbit);
    sentry k(*this, true);
    try {
      p = fail() ? 0 : __sb->pubseekpos(p, in);
    } catch (...) { return __caught(), *this; }
    if (p == -1) setstate(failbit);
    return *this;
  }
  basic_istream& seekg(long off, seekdir d) {
    clear(__st & ~eofbit);
    sentry k(*this, true);
    try {
      off = fail() ? 0 : __sb->pubseekoff(off, d, in);
    } catch (...) { return __caught(), *this; }
    if (off == -1) setstate(failbit);
    return *this;
  }
  long __gc = 0;

 protected:
  basic_istream(basic_istream&& o) : __gc(o.__gc) { this->move(o); o.__gc = 0; }
  basic_istream& operator=(basic_istream&& o) { swap(o); return *this; }
  void swap(basic_istream& o) { basic_ios<char>::swap(o); std::swap(__gc, o.__gc); }
  basic_istream(const basic_istream&) = delete;
};
[[gnu::noinline]] inline int __ftl_cin_fast(istream& is, unsigned long* u) {
  if (is.__st | is.__lc | ((is.__fl & (ios_base::skipws | ios_base::basefield)) ^ (ios_base::skipws | ios_base::dec)))
    return -1;
  streambuf* b = is.__sb;
  char *p = b->__g, *e = b->__eg;
  if (!p || __ftl_ipos != __ftl_cin_pos || __ftl_idrop != __ftl_cin_drop) return -1;
  while (p < e && __ftl_space((unsigned char)*p)) ++p;
  if (p == e) return -1;
  int neg = *p == '-';
  p += neg | (*p == '+');
  char* q = p;
  unsigned long m = 0;
  while (q < e && (unsigned)(*q - '0') < 10) m = m * 10 + (unsigned)(*q++ - '0');
  if (q == p || q == e || q - p > 18) return -1;
  if (is.__tie) __ftl_tie_flush(is.__tie);
  b->__g = q, __ftl_ipos = __ftl_cin_pos = q - __ftl_ibuf;
  *u = m;
  return neg;
}
template <class T> istream& __ftl_num_general(istream& is, T& v) {
  return is.__num_general(v);
}
inline istream& operator>>(istream& is, char& c) {
  istream::sentry k(is);
  if (k) {
    int r;
    try {
      r = is.__sb->sbumpc();
    } catch (...) { is.__caught(); return is; }
    if (r == -1) is.setstate(ios_base::eofbit | ios_base::failbit);
    else c = (char)r;
  }
  return is;
}
inline istream& operator>>(istream& is, signed char& c) { return is >> (char&)c; }
inline istream& operator>>(istream& is, unsigned char& c) { return is >> (char&)c; }
template <unsigned long N> istream& operator>>(istream& is, char (&s)[N]) {
  istream::sentry k(is);
  long n = 0, w = is.width() > 0 && is.width() < (long)N ? is.width() : (long)N;
  if (k) {
    int c = 0;
    const unsigned short* tab = __ftl_ctab(is);
    try {
      while (n < w - 1 && (c = is.__sb->sgetc()) != -1 && !__ftl_space(c, tab)) s[n++] = (char)c, is.__sb->sbumpc();
    } catch (...) { is.__caught(); }
    if (n < w - 1 && c == -1) is.setstate(ios_base::eofbit);
    s[n] = 0;
    is.width(0);
  }
  if (!n) is.setstate(ios_base::failbit);
  return is;
}
template <unsigned long N> istream& operator>>(istream& is, unsigned char (&s)[N]) { return is >> (char (&)[N])s; }
template <unsigned long N> istream& operator>>(istream& is, signed char (&s)[N]) { return is >> (char (&)[N])s; }
template <class Tr, class A> istream& operator>>(istream& is, basic_string<char, Tr, A>& s) {
  istream::sentry k(is);
  if (k) {
    s.clear();
    long w = is.width() > 0 ? is.width() : (long)s.max_size();
    streambuf* b = is.__sb;
    const unsigned short* tab = __ftl_ctab(is);
    int c = 0;
    long n = 0;
    try {
      for (; n < w; ++n) {
        if (b->__g < b->__eg) {
          char *p = b->__g, *e = b->__eg;
          long m = 0;
          while (p + m < e && n + m < w && !__ftl_space((unsigned char)p[m], tab)) ++m;
          s.append(p, m), b->__g += m, n += m;
          if (n >= w || p + m < e) break;
          --n;
          continue;
        }
        c = b->sgetc();
        if (c == -1 || __ftl_space(c, tab)) break;
        s += (char)c, b->sbumpc();
      }
    } catch (...) { is.__caught(); }
    if (c == -1) is.setstate(ios_base::eofbit);
    is.width(0);
    if (!n) is.setstate(ios_base::failbit);
  }
  return is;
}
template <class Tr, class A> istream& getline(istream& is, basic_string<char, Tr, A>& s, char d) {
  istream::sentry k(is, true);
  if (!k) return is;
  s.clear();
  streambuf* b = is.__sb;
  long n = 0;
  int err = 0;
  try {
    for (;;) {
      if (b->__g < b->__eg) {
        char *p = b->__g, *e = b->__eg;
        char* q = (char*)memchr(p, d, e - p);
        if (q) {
          s.append(p, q - p), b->__g = q + 1, n += q - p + 1;
          break;
        }
        s.append(p, e - p), b->__g = e, n += e - p;
        continue;
      }
      int c = b->sbumpc();
      if (c == -1) { err = ios_base::eofbit; break; }
      ++n;
      if (c == (unsigned char)d) break;
      s += (char)c;
    }
  } catch (...) { is.__caught(); }
  if (!n) err |= ios_base::failbit;
  if (err) is.setstate(err);
  return is;
}
template <class Tr, class A> istream& getline(istream& is, basic_string<char, Tr, A>& s) { return getline(is, s, is.widen('\n')); }
template <class Tr, class A> istream& getline(istream&& is, basic_string<char, Tr, A>& s, char d) { return getline(is, s, d); }
template <class Tr, class A> istream& getline(istream&& is, basic_string<char, Tr, A>& s) { return getline(is, s, is.widen('\n')); }
template <class S, class T> requires(is_convertible_v<S*, istream*> && !is_lvalue_reference_v<S>)
S&& operator>>(S&& is, T&& x) {
  (istream&)is >> (T&&)x;
  return (S&&)is;
}
//@section iterator locale ios iomanip sstream iostream fstream istream ostream streambuf filesystem syncstream spanstream ?ws
inline istream& ws(istream& is) {
  istream::sentry k(is, true);
  if (k) {
    int c = 0;
    const unsigned short* tab = __ftl_ctab(is);
    try {
      while ((c = is.__sb->sgetc()) != -1 && __ftl_space(c, tab)) is.__sb->sbumpc();
    } catch (...) { is.__caught(); }
    if (c == -1) is.setstate(ios_base::eofbit);
  }
  return is;
}
//@section iterator locale ios iomanip sstream iostream fstream istream ostream streambuf filesystem syncstream spanstream
template <> class basic_iostream<char, char_traits<char>> : public basic_istream<char>, public basic_ostream<char> {
 public:
  explicit basic_iostream(streambuf* sb) : basic_istream<char>(sb), basic_ostream<char>(sb) {}
  virtual ~basic_iostream() {}

 protected:
  basic_iostream(basic_iostream&& o) : basic_istream<char>((basic_istream<char>&&)o), basic_ostream<char>(basic_ostream<char>::__noinit{}) {}
  basic_iostream& operator=(basic_iostream&& o) { swap(o); return *this; }
  void swap(basic_iostream& o) { basic_istream<char>::swap(o); }
  basic_iostream(const basic_iostream&) = delete;
};

template <class C, class Tr, class A> class basic_stringbuf : public basic_streambuf<C, Tr> {
  template <class SA> using __bs = basic_string<C, Tr, SA>;
  using __sbstr = conditional_t<requires(const A& x) { x == x; }, basic_string<C, Tr, A>, basic_string<C, Tr>>;
  template <class S> static A __alloc_of(const S& s) {
    if constexpr (is_constructible_v<A, decltype(s.get_allocator())>) return A(s.get_allocator());
    else return A();
  }
  static __sbstr __mk(const C* p, unsigned long n, const A& a) {
    if constexpr (is_same_v<__sbstr, basic_string<C, Tr>>) return __sbstr(p, n);
    else return __sbstr(p, n, a);
  }
  static __sbstr __empty(const A& a) {
    if constexpr (is_same_v<__sbstr, basic_string<C, Tr>>) return __sbstr();
    else return __sbstr(a);
  }
  using __base = basic_streambuf<C, Tr>;

 public:
  typedef C char_type;
  typedef Tr traits_type;
  typedef typename Tr::int_type int_type;
  typedef long pos_type;
  typedef long off_type;
  typedef A allocator_type;
  basic_stringbuf() { __at_end(); }
  explicit basic_stringbuf(int mode) : __mode(mode) { __at_end(); }
  explicit basic_stringbuf(const A& a) : __s(__empty(a)), __a(a) { __at_end(); }
  basic_stringbuf(int mode, const A& a) : __s(__empty(a)), __mode(mode), __a(a) { __at_end(); }
  explicit basic_stringbuf(const __bs<A>& s, int mode = ios_base::in | ios_base::out)
      : __s(__mk(s.data(), s.size(), __alloc_of(s))), __mode(mode), __a(__alloc_of(s)) { __at_end(); }
  explicit basic_stringbuf(__bs<A>&& s, int mode = ios_base::in | ios_base::out)
      : __s(__take((__bs<A>&&)s)), __mode(mode), __a(__alloc_of(s)) { __at_end(); }
  template <class SA> basic_stringbuf(const __bs<SA>& s, const A& a) : basic_stringbuf(s, ios_base::in | ios_base::out, a) {}
  template <class SA> basic_stringbuf(const __bs<SA>& s, int mode, const A& a) : __s(__mk(s.data(), s.size(), a)), __mode(mode), __a(a) { __at_end(); }
  template <class SA> requires(!is_same_v<SA, A>)
  explicit basic_stringbuf(const __bs<SA>& s, int mode = ios_base::in | ios_base::out) : __s(s.data(), s.size()), __mode(mode) { __at_end(); }
  basic_stringbuf(basic_stringbuf&& o, const A& a) : basic_stringbuf((basic_stringbuf&&)o) { __a = a; }
  basic_stringbuf(basic_stringbuf&& o) : __base(o), __s((__sbstr&&)o.__s), __mode(o.__mode), __a(o.__a) {
    __areas(o.__gpos(), o.__ppos(), o.__gend());
    o.__s.clear(), o.__areas(0, 0);
  }
  basic_stringbuf& operator=(basic_stringbuf&& o) {
    long r = o.__gpos(), w = o.__ppos(), ge = o.__gend();
    __base::operator=(o);
    __s = (__sbstr&&)o.__s, __mode = o.__mode, __a = o.__a;
    __areas(r, w, ge);
    o.__s.clear(), o.__areas(0, 0);
    return *this;
  }
  void swap(basic_stringbuf& o) {
    basic_stringbuf t((basic_stringbuf&&)o);
    o = (basic_stringbuf&&)*this;
    *this = (basic_stringbuf&&)t;
  }
  A get_allocator() const noexcept { return __a; }
  __bs<A> str() const& { return __make(__a); }
  template <class SA> requires requires(SA& a) { typename SA::value_type; a.allocate(0ul); }
  __bs<SA> str(const SA& sa) const { return __make(sa); }
  __bs<A> str() && {
    __bs<A> r = __give();
    __s.clear();
    __areas(0, 0);
    return r;
  }
  basic_string_view<C, Tr> view() const noexcept { return basic_string_view<C, Tr>(__s.data(), __s.size()); }
  void str(const __bs<A>& s) { __set(s.data(), s.size()); }
  template <class SA> requires(!is_same_v<SA, A>) void str(const __bs<SA>& s) { __set(s.data(), s.size()); }
  void str(__bs<A>&& s) { __s = __take((__bs<A>&&)s), __at_end(); }

 protected:
  __sbstr __s;
  int __mode = ios_base::in | ios_base::out;
  __ftl_no_unique_address A __a;
  long __gpos() const { return this->__g ? this->__g - this->__eb : 0; }
  long __ppos() const { return this->__p ? this->__p - this->__pb : 0; }
  long __gend() const { return this->__g ? this->__eg - this->__eb : 0; }
  void __areas(long r, long w, long ge = -1) {
    C* d = const_cast<C*>(__s.data());
    C* e = d + __s.size();
    if (__mode & ios_base::in) this->setg(d, d + r, ge < 0 ? e : d + ge);
    else this->setg(nullptr, nullptr, nullptr);
    if (__mode & ios_base::out) this->setp(d, e), this->__p = d + w;
    else this->setp(nullptr, nullptr);
  }
  void __at_end() { __areas(0, __mode & (ios_base::app | ios_base::ate) ? (long)__s.size() : 0); }
  static __sbstr __take(__bs<A>&& s) {
    if constexpr (is_same_v<__bs<A>, __sbstr>) return (__sbstr&&)s;
    else return __sbstr(s.data(), s.size());
  }
  __bs<A> __give() {
    if constexpr (is_same_v<__bs<A>, __sbstr>) return (__sbstr&&)__s;
    else return __make(__a);
  }
  template <class SA> __bs<SA> __make(const SA& a) const {
    if constexpr (is_same_v<SA, allocator<C>>) return __bs<SA>(__s.data(), __s.size());
    else return __bs<SA>(__s.data(), __s.size(), a);
  }
  void __set(const C* p, unsigned long n) { __s.assign(p, n), __at_end(); }
  int_type underflow() override {
    if (this->__g && this->__g >= this->__eg) this->__eg = const_cast<C*>(__s.data()) + __s.size();
    return this->__g && this->__g < this->__eg ? Tr::to_int_type(*this->__g) : Tr::eof();
  }
  long showmanyc() override { return this->__g ? (long)__s.size() - __gpos() : -1; }
  int_type pbackfail(int_type c) override {
    if (!this->__g || this->__g <= this->__eb) return Tr::eof();
    if (Tr::eq_int_type(c, Tr::eof())) return --this->__g, Tr::not_eof(c);
    if (!Tr::eq(Tr::to_char_type(c), this->__g[-1])) {
      if (!(__mode & ios_base::out)) return Tr::eof();
      this->__g[-1] = Tr::to_char_type(c);
    }
    return --this->__g, c;
  }
  long xsputn(const C* p, long n) override {
    if (!(__mode & ios_base::out)) return 0;
    long r = __gpos(), w = __ppos();
    long over = (long)__s.size() - w < n ? (long)__s.size() - w : n;
    Tr::copy(const_cast<C*>(__s.data()) + w, p, (unsigned long)over);
    __s.append(p + over, (unsigned long)(n - over));
    __areas(r, w + n, __gend());
    return n;
  }
  int_type overflow(int_type c) override {
    if (Tr::eq_int_type(c, Tr::eof())) return Tr::not_eof(c);
    C ch = Tr::to_char_type(c);
    return xsputn(&ch, 1) == 1 ? c : Tr::eof();
  }
  long seekoff(long off, int dir, int which = ios_base::in | ios_base::out) override {
    bool in = which & ios_base::in, out = which & ios_base::out;
    if ((!in && !out) || (in && out && dir == ios_base::cur) || (which & (ios_base::in | ios_base::out) & ~__mode)) return -1;
    long p = (dir == ios_base::beg ? 0 : dir == ios_base::end ? (long)__s.size() : in ? __gpos() : __ppos()) + off;
    if (p < 0 || p > (long)__s.size()) return -1;
    __areas(in ? p : __gpos(), out ? p : __ppos());
    return p;
  }
  long seekpos(long pos, int which = ios_base::in | ios_base::out) override { return seekoff(pos, ios_base::beg, which); }
};
template <class C, class Tr, class A, class... X> basic_stringbuf(const basic_string<C, Tr, A>&, X...) -> basic_stringbuf<C, Tr, A>;
template <> class basic_stringbuf<char, char_traits<char>, allocator<char>> : public streambuf {
 public:
  typedef allocator<char> allocator_type;
  basic_stringbuf() : basic_stringbuf(ios_base::in | ios_base::out) {}
  explicit basic_stringbuf(int m) : __m(m) {
    __stable = __spare = true, __hw = 0;
    if (m & ios_base::in) __eb = __g = __eg = __d;
    if (m & ios_base::out) __pb = __p = __d, __ep = __d + __cap;
  }
  explicit basic_stringbuf(const string& s, int m = ios_base::in | ios_base::out) : __m(m) {
    __stable = __spare = true, __set(s.data(), s.size());
  }
  template <class SA> requires(!is_same_v<SA, allocator<char>>)
  explicit basic_stringbuf(const basic_string<char, char_traits<char>, SA>& s, int m = ios_base::in | ios_base::out)
      : __m(m) {
    __stable = __spare = true, __set(s.data(), s.size());
  }
  basic_stringbuf(basic_stringbuf&& o) : streambuf(o), __m(o.__m) { __take(o); }
  basic_stringbuf& operator=(basic_stringbuf&& o) {
    if (this != &o) __take(o);
    return *this;
  }
  ~basic_stringbuf() override {
    if (__d != __sso) free(__d);
  }
  void swap(basic_stringbuf& o) {
    basic_stringbuf t(0);
    t.__take(*this), __take(o), o.__take(t);
  }
  basic_stringbuf(const basic_stringbuf&) = delete;
  string str() const& { return string(__d, __hi()); }
  string str() && {
    long n = __hi();
    string r;
    if (__d != __sso && n > 22 && __cap > n) {
      __d[n] = 0;
      __ftl_string* t = (__ftl_string*)(void*)&r;
      t->p = __d, t->n = n, t->cap = __cap | (1L << 63);
      __d = __sso, __cap = sizeof __sso;
    } else {
      r.assign(__d, n);
    }
    __set(nullptr, 0);
    return r;
  }
  string_view view() const noexcept { return string_view(__d, __hi()); }
  void str(const string& s) { __set(s.data(), s.size()); }
  template <class SA> requires(!is_same_v<SA, allocator<char>>)
  void str(const basic_string<char, char_traits<char>, SA>& s) { __set(s.data(), s.size()); }
  template <class SA> requires requires(SA& a) { typename SA::value_type; a.allocate(0ul); }
  basic_string<char, char_traits<char>, SA> str(const SA& a) const {
    return basic_string<char, char_traits<char>, SA>(__d, __hi(), a);
  }
  allocator_type get_allocator() const noexcept { return {}; }

 protected:
  int underflow() override {
    if (!__eb) return -1;
    long hi = __hi();
    if (__eb + hi > __eg) __eg = __eb + hi;
    return __g < __eg ? (unsigned char)*__g : -1;
  }
  int pbackfail(int c) override {
    if (!__eb || __g == __eb) return -1;
    if (c == -1) return --__g, 0;
    if (__g[-1] == (char)c) return (unsigned char)*--__g;
    if (!(__m & ios_base::out)) return -1;
    *--__g = (char)c;
    return c;
  }
  int overflow(int c) override {
    if (!(__m & ios_base::out)) return -1;
    if (c == -1) return 0;
    bool grow = __p == __d + __cap;
    if (grow) __grow(1);
    *__p++ = (char)c;
    if (grow) __sync_g();
    __fix_ep();
    return c;
  }
  long xsputn(const char* s, long n) override {
    if (!(__m & ios_base::out)) return 0;
    bool grow = __d + __cap - __p < n;
    if (grow) __grow(n);
    memcpy(__p, s, n), __p += n;
    if (grow) __sync_g();
    __fix_ep();
    return n;
  }
  long seekoff(long off, int dir, int which = ios_base::in | ios_base::out) override {
    bool in = which & ios_base::in, out = which & ios_base::out;
    if ((!in && !out) || (in && out && dir == ios_base::cur) || (which & (ios_base::in | ios_base::out) & ~__m)) return -1;
    long hi = __hi();
    long ng = (dir == ios_base::beg ? 0 : dir == ios_base::cur ? __g - __eb : hi) + off;
    long np = (dir == ios_base::beg ? 0 : dir == ios_base::cur ? __p - __pb : hi) + off;
    if ((in && !__eb && ng) || (out && !__pb && np)) return -1;
    if ((in && (ng < 0 || ng > hi)) || (out && (np < 0 || np > hi))) return -1;
    if (in && __eb) __eg = __eb + hi, __g = __eb + ng;
    if (out && __pb) __hw = hi, __p = __pb + np, __fix_ep();
    return in ? ng : np;
  }
  long seekpos(long p, int which = ios_base::in | ios_base::out) override { return seekoff(p, ios_base::beg, which); }
  long showmanyc() override {
    if (!(__m & ios_base::in) || !__eb) return -1;
    long hi = __hi();
    return __eb + hi > __g ? __eb + hi - __g : 0;
  }

 public:
  int __m;
  char* __d = __sso;
  long __cap = sizeof __sso, __hw = 0;
  char __sso[48];
  void __take(basic_stringbuf& o) {
    if (__d != __sso) free(__d);
    __loc = o.__loc, __m = o.__m;
    long g = o.__g - o.__eb, eg = o.__eg - o.__eb, p = o.__p - o.__pb, hi = o.__hi();
    if (o.__d == o.__sso) memcpy(__sso, o.__sso, sizeof __sso), __d = __sso, __cap = sizeof __sso;
    else __d = o.__d, __cap = o.__cap;
    __eb = __g = __eg = __pb = __p = __ep = nullptr;
    __wire(g, eg, p, hi);
    o.__d = o.__sso, o.__cap = sizeof o.__sso;
    o.__eb = o.__g = o.__eg = o.__pb = o.__p = o.__ep = nullptr;
    o.__wire(0, 0, 0, 0);
  }
  long __hi() const {
    long p = __pb ? __p - __pb : 0, e = __eb ? __eg - __eb : 0;
    long h = p > __hw ? p : __hw;
    return h > e ? h : e;
  }
  void __fix_ep() {
    if (__pb) __ep = __d + __cap, __spare = __p - __pb >= __hi();
  }
  void __sync_g() {
    if (__eb && __p - __pb > __eg - __eb) __eg = __eb + (__p - __pb);
  }
  void __wire(long g, long eg, long p, long hi) {
    __hw = hi;
    if (__m & ios_base::in) setg(__d, __d + g, __d + eg);
    if (__m & ios_base::out) __pb = __d, __p = __d + p, __ep = __d + __cap, __fix_ep();
  }
  void __set(const char* s, long n) {
    if (n > __cap) {
      if (__d != __sso) free(__d);
      __d = (char*)malloc(n + 1), __cap = n + 1;
    }
    if (n) memcpy(__d, s, n);
    __wire(0, __m & ios_base::in ? n : 0, __m & (ios_base::app | ios_base::ate) ? n : 0, n);
  }
  void __grow(long need) {
    long g = __g - __eb, eg = __eg - __eb, p = __p - __pb, hi = __hi();
    long cap = __cap * 2;
    if (cap < p + need) cap = p + need;
    if (__d == __sso) {
      char* d = (char*)malloc(cap);
      memcpy(d, __sso, sizeof __sso);
      __d = d;
    } else {
      __d = (char*)realloc(__d, cap);
    }
    __cap = cap;
    __wire(g, eg, p, hi);
  }
};
//@expand
#define __FTL_SSTREAM(N, S, D, ADD)                                                                                  \
  template <> class N<char, char_traits<char>, allocator<char>> : public S {                                        \
   public:                                                                                                           \
    using allocator_type = allocator<char>;                                                                          \
    N() : N(D) {}                                                                                                    \
    explicit N(int m) : S(&__b), __b(m ADD) {}                                                                       \
    explicit N(const string& s, int m = D) : S(&__b), __b(s, m ADD) {}                                               \
    N(N&& o) : S((S&&)o), __b((stringbuf&&)o.__b) { this->set_rdbuf(&__b); }                                         \
    N& operator=(N&& o) { S::operator=((S&&)o); __b = (stringbuf&&)o.__b; return *this; }                            \
    void swap(N& o) { S::swap(o); __b.swap(o.__b); }                                                                 \
    stringbuf* rdbuf() const { return (stringbuf*)&__b; }                                                            \
    string str() const& { return __b.str(); }                                                                        \
    string str() && { return ((stringbuf&&)__b).str(); }                                                             \
    template <class SA> requires requires(SA& a) { typename SA::value_type; a.allocate(0ul); }                       \
    basic_string<char, char_traits<char>, SA> str(const SA& sa) const { return __b.str(sa); }                        \
    string_view view() const noexcept { return __b.view(); }                                                         \
    void str(const string& s) { __b.str(s); }                                                                        \
    template <class SA> requires(!is_same_v<SA, allocator<char>>)                                                    \
    void str(const basic_string<char, char_traits<char>, SA>& s) { __b.str(s); }                                     \
    stringbuf __b;                                                                                                   \
  };
__FTL_SSTREAM(basic_istringstream, istream, ios_base::in, | ios_base::in)
__FTL_SSTREAM(basic_ostringstream, ostream, ios_base::out, | ios_base::out)
__FTL_SSTREAM(basic_stringstream, iostream, ios_base::in | ios_base::out, )
template <class S, int __default_mode, int __added_mode, class A> class __ftl_astream : public S {
  using C = typename S::char_type;
  using Tr = typename S::traits_type;
  using __buf = basic_stringbuf<C, Tr, A>;
  template <class SA> using __bs = basic_string<C, Tr, SA>;
 public:
  using allocator_type = A;
  __ftl_astream() : S(&__b), __b(__default_mode | __added_mode) {}
  explicit __ftl_astream(int m) : S(&__b), __b(m | __added_mode) {}
  __ftl_astream(int m, const A& a) : S(&__b), __b(m | __added_mode, a) {}
  explicit __ftl_astream(const __bs<A>& s, int m = __default_mode) : S(&__b), __b(s, m | __added_mode) {}
  __ftl_astream(const __bs<A>& s, const A& a) : S(&__b), __b(s, __default_mode | __added_mode, a) {}
  __ftl_astream(const __bs<A>& s, int m, const A& a) : S(&__b), __b(s, m | __added_mode, a) {}
  explicit __ftl_astream(__bs<A>&& s, int m = __default_mode) : S(&__b), __b((__bs<A>&&)s, m | __added_mode) {}
  template <class SA> requires(!is_same_v<SA, A>)
  explicit __ftl_astream(const __bs<SA>& s, int m = __default_mode) : S(&__b), __b(s, m | __added_mode) {}
  __ftl_astream(__ftl_astream&& o) : S((S&&)o), __b((__buf&&)o.__b) { this->set_rdbuf(&__b); }
  __ftl_astream& operator=(__ftl_astream&& o) { S::operator=((S&&)o); __b = (__buf&&)o.__b; return *this; }
  void swap(__ftl_astream& o) { S::swap(o); __b.swap(o.__b); }
  __buf* rdbuf() const { return (__buf*)&__b; }
  __bs<A> str() const& { return __b.str(); }
  __bs<A> str() && { return ((__buf&&)__b).str(); }
  template <class SA> requires requires(SA& a) { typename SA::value_type; a.allocate(0ul); }
  __bs<SA> str(const SA& sa) const { return __b.str(sa); }
  basic_string_view<C, Tr> view() const noexcept { return __b.view(); }
  void str(const __bs<A>& s) { __b.str(s); }
  template <class SA> requires(!is_same_v<SA, A>) void str(const __bs<SA>& s) { __b.str(s); }
  void str(__bs<A>&& s) { __b.str((__bs<A>&&)s); }
  __buf __b;
};
//@expand
#define __FTL_ASSTREAM(CLS, S, D, ADD)                                                                               \
template <class C, class Tr, class A> class CLS : public __ftl_astream<S<C, Tr>, D, ADD, A> {                         \
  using __B = __ftl_astream<S<C, Tr>, D, ADD, A>;                                                                    \
                                                                                                                     \
 public:                                                                                                             \
  using __B::__B;                                                                                                    \
  CLS(CLS&& o) : __B((__B&&)o) {}                                                                                    \
  CLS& operator=(CLS&& o) { __B::operator=((__B&&)o); return *this; }                                                \
};                                                                                                                   \
template <class C, class Tr, class A, class... X> CLS(const basic_string<C, Tr, A>&, X...) -> CLS<C, Tr, A>;
__FTL_ASSTREAM(basic_istringstream, basic_istream, ios_base::in, ios_base::in)
__FTL_ASSTREAM(basic_ostringstream, basic_ostream, ios_base::out, ios_base::out)
__FTL_ASSTREAM(basic_stringstream, basic_iostream, ios_base::in | ios_base::out, 0)
template <class S> requires is_base_of_v<ios_base, S> void swap(S& a, S& b) { a.swap(b); }

int open(const char*, int, ...);
long read(int, void*, unsigned long);
long write(int, const void*, unsigned long);
long lseek(int, long, int);
int close(int);
template <class F> long __ftl_retry(F io) {
  long r;
  do r = io(); while (r < 0 && errno == 4);
  return r;
}
template <> class basic_filebuf<char, char_traits<char>> : public streambuf {
 public:
  basic_filebuf() {}
  basic_filebuf(basic_filebuf&& o)
      : streambuf(o), __fd(o.__fd), __m(o.__m), __unbuf(o.__unbuf), __fpos(o.__fpos), __buf(o.__buf) {
    o.__fd = -1, o.__buf = nullptr, o.setg(nullptr, nullptr, nullptr), o.setp(nullptr, nullptr);
  }
  basic_filebuf& operator=(basic_filebuf&& o) { close(); swap(o); return *this; }
  void swap(basic_filebuf& o) { streambuf::swap(o); std::swap(__fd, o.__fd), std::swap(__m, o.__m), std::swap(__fpos, o.__fpos), std::swap(__buf, o.__buf), std::swap(__unbuf, o.__unbuf); }
  ~basic_filebuf() override { close(); delete[] __buf; }
  bool is_open() const { return __fd >= 0; }
  basic_filebuf* open(const char* name, int m) {
    if (__fd >= 0) return nullptr;
    int b = m & ~(ios_base::binary | ios_base::ate), f;
    int nr = m & ios_base::noreplace ? 0200 : 0;
    b &= ~ios_base::noreplace;
    if (b == ios_base::out || b == (ios_base::out | ios_base::trunc)) f = 01 | 0100 | 01000 | nr;
    else if (b == ios_base::app || b == (ios_base::out | ios_base::app)) f = 01 | 0100 | 02000;
    else if (b == ios_base::in) f = 0;
    else if (b == (ios_base::in | ios_base::out)) f = 02;
    else if (b == (ios_base::in | ios_base::out | ios_base::trunc)) f = 02 | 0100 | 01000 | nr;
    else if (b == (ios_base::in | ios_base::app) || b == (ios_base::in | ios_base::out | ios_base::app)) f = 02 | 0100 | 02000;
    else return nullptr;
    if (nr && !(f & nr)) return nullptr;
    __fd = ::open(name, f | 02000000, 0666);
    if (__fd < 0) return nullptr;
    __m = m;
    if (!__buf) __buf = new char[__bs];
    __fpos = lseek(__fd, 0, (m & ios_base::ate) || (m & (ios_base::in | ios_base::app)) == ios_base::app ? 2 : 1);
    if ((m & ios_base::ate) && __fpos < 0) { close(); return nullptr; }
    return this;
  }
  basic_filebuf* open(const string& n, int m) { return open(n.c_str(), m); }
  template <class P> requires requires(const P& p) { p.c_str(); p.native(); }
  basic_filebuf* open(const P& p, int m) { return open(p.c_str(), m); }
  basic_filebuf* close() {
    if (__fd < 0) return nullptr;
    bool ok = __flush_out();
    if (::close(__fd) != 0) ok = false;
    __fd = -1;
    setg(nullptr, nullptr, nullptr), setp(nullptr, nullptr);
    return ok ? this : nullptr;
  }

 protected:
  bool __flush_out() {
    if (!__pb || __p == __pb) return true;
    long n = __p - __pb, k = 0;
    while (k < n) {
      long r = __ftl_retry([&] { return ::write(__fd, __pb + k, n - k); });
      if (r <= 0) return memmove(__pb, __pb + k, n - k), __p -= k, __fpos = -1, false;
      k += r;
    }
    __fpos = __fpos >= 0 && !(__m & ios_base::app) ? __fpos + n : -1;
    setp(nullptr, nullptr);
    return true;
  }
  bool __drop_in() {
    if (__eg > __g) {
      long at = lseek(__fd, __g - __eg, 1);
      if (at < 0) return false;
      __fpos = at;
    }
    return setg(nullptr, nullptr, nullptr), true;
  }
  int underflow() override {
    if (__fd < 0 || !(__m & ios_base::in)) return -1;
    if (__g < __eg) return (unsigned char)*__g;
    if (__pb && !__flush_out()) return -1;
    long r = __ftl_retry([&] { return ::read(__fd, __buf + 8, __rd); });
    __rd = __rd * 2 < __bs - 8 ? __rd * 2 : __bs - 8;
    if (r <= 0) return setg(nullptr, nullptr, nullptr), -1;
    if (__fpos >= 0) __fpos += r;
    setg(__buf + 8, __buf + 8, __buf + 8 + r);
    return (unsigned char)*__g;
  }
  int pbackfail(int c) override {
    if (__fd < 0 || !(__m & ios_base::in)) return -1;
    if (__g == __eb) {
      long at = __fpos - (__eg - __g), k = at < 8 ? at : 8;
      if (__fpos < 0 || __pb || at <= 0 || lseek(__fd, at - k, 0) < 0) return -1;
      long r = __ftl_retry([&] { return ::read(__fd, __buf + 8 - k, __rd); });
      if (r < k) return setg(nullptr, nullptr, nullptr), __fpos = lseek(__fd, at, 0), -1;
      __fpos = at - k + r;
      setg(__buf + 8 - k, __buf + 8, __buf + 8 - k + r);
    }
    if (c == -1) return --__g, 0;
    *--__g = (char)c;
    return c;
  }
  int overflow(int c) override {
    if (__fd < 0 || !(__m & (ios_base::out | ios_base::app))) return -1;
    if (__unbuf && c != -1) {
      char b = (char)c;
      return xsputn(&b, 1) == 1 ? c : -1;
    }
    if (!__drop_in()) return -1;
    if (c == -1) return __flush_out() ? 0 : -1;
    if (!__pb) setp(__buf, __buf + __bs);
    else if (__p == __ep && !__flush_out()) return -1;
    else if (!__pb) setp(__buf, __buf + __bs);
    if (c != -1) *__p++ = (char)c;
    return c == -1 ? 0 : c;
  }
  long xsputn(const char* s, long n) override {
    if ((n >= __bs || __unbuf) && __fd >= 0 && (__m & (ios_base::out | ios_base::app))) {
      if (!__drop_in() || !__flush_out()) return 0;
      long k = 0;
      while (k < n) {
        long r = __ftl_retry([&] { return ::write(__fd, s + k, n - k); });
        if (r <= 0) break;
        k += r;
      }
      __fpos = __fpos >= 0 && !(__m & ios_base::app) ? __fpos + k : -1;
      return k;
    }
    return streambuf::xsputn(s, n);
  }
  int sync() override {
    if (__fd < 0) return 0;
    if (__pb) return __flush_out() ? 0 : -1;
    __drop_in();
    return 0;
  }
  long seekoff(long off, int dir, int = ios_base::in | ios_base::out) override {
    if (__fd < 0) return -1;
    if (__eb && !__pb && __fpos >= 0 && dir == ios_base::cur) {
      long at = __fpos - (__eg - __g) + off, lo = __fpos - (__eg - (__buf + 8));
      if (at >= lo && at <= __fpos) return __g = __buf + 8 + (at - lo), at;
    }
    if (__pb && __fpos >= 0 && dir == ios_base::cur && !off && !(__m & ios_base::app)) return __fpos + (__p - __pb);
    if (dir == ios_base::cur && __eb) off -= __eg - __g;
    if (__pb && !__flush_out()) return -1;
    long at = lseek(__fd, off, dir);
    if (at < 0) return -1;
    setg(nullptr, nullptr, nullptr);
    __rd = 4096;
    return __fpos = at;
  }
  long seekpos(long p, int which = ios_base::in | ios_base::out) override { return seekoff(p, ios_base::beg, which); }
  basic_filebuf* setbuf(char* s, long n) override {
    if (__fd < 0) __unbuf = !s && !n;
    return this;
  }
  long showmanyc() override {
    if (__fd < 0 || !(__m & ios_base::in)) return -1;
    long cur = lseek(__fd, 0, 1), end = lseek(__fd, 0, 2);
    lseek(__fd, cur, 0);
    return end > cur ? end - cur : 0;
  }

 public:
  static constexpr long __bs = 65536;
  int __fd = -1, __m = 0;
  bool __unbuf = false;
  long __fpos = -1, __rd = __bs - 8;
  char* __buf = nullptr;
};
//@expand
#define __FTL_FSTREAM(CLS, S, D, ADD)                                                                                \
template <> class CLS<char, char_traits<char>> : public S {                                                          \
 public:                                                                                                             \
  CLS() : S(&__b) {}                                                                                                 \
  template <class N> requires(!is_base_of_v<ios_base, N>) explicit CLS(const N& n, int m = D) : S(&__b) { open(n, m); }\
  CLS(CLS&& o) : S((S&&)o), __b((filebuf&&)o.__b) { this->set_rdbuf(&__b); }                                         \
  CLS& operator=(CLS&& o) { S::operator=((S&&)o); __b = (filebuf&&)o.__b; return *this; }                            \
  void swap(CLS& o) { S::swap(o); __b.swap(o.__b); }                                                                 \
  filebuf* rdbuf() const { return (filebuf*)&__b; }                                                                  \
  bool is_open() const { return __b.is_open(); }                                                                     \
  template <class N> void open(const N& n, int m = D) {                                                              \
    if (__b.open(n, m ADD)) clear(); else setstate(failbit);                                                         \
  }                                                                                                                  \
  void close() { if (!__b.close()) setstate(failbit); }                                                              \
  filebuf __b;                                                                                                       \
};
__FTL_FSTREAM(basic_ifstream, istream, ios_base::in, | ios_base::in)
__FTL_FSTREAM(basic_ofstream, ostream, ios_base::out, | ios_base::out)
__FTL_FSTREAM(basic_fstream, iostream, ios_base::in | ios_base::out, )
void __ftl_put_str(const char* s, long n);
void __ftl_flush();
int __ftl_peekc();
void __ftl_before_stderr();

int __ftl_stdout_is_tty();
int __ftl_sync_eager();
extern void (*__ftl_osb_hook)(int);
struct __ftl_stdoutbuf : streambuf {
  char __b[4096];
  explicit __ftl_stdoutbuf(int);
  void __drain() {
    long n = __p - __pb;
    if (n) __p = __pb, __ftl_put_str(__pb, n);
  }
  int overflow(int c) override {
    __drain();
    if (c != -1) {
      if (__p < __ep) *__p++ = (char)c;
      else { char b = (char)c; __ftl_put_str(&b, 1); }
    }
    return c == -1 ? 0 : c;
  }
  long xsputn(const char* s, long n) override {
    __drain();
    __ftl_put_str(s, n);
    return n;
  }
  int sync() override {
    if (__ftl_osb_hook) __ftl_osb_hook(0);
    if (!__ftl_lazy_sync || __ftl_sync_eager()) __ftl_flush();
    else __ftl_osynced = __ftl_olen;
    return 0;
  }
};
inline __ftl_stdoutbuf __ftl_outbuf_obj(0);
inline void __ftl_osb_op(int op) {
  __ftl_outbuf_obj.__drain();
  if (op) __ftl_outbuf_obj.setp(__ftl_outbuf_obj.__pb, __ftl_outbuf_obj.__pb);
}
inline __ftl_stdoutbuf::__ftl_stdoutbuf(int) {
  if (!__ftl_stdout_is_tty()) setp(__b, __b + sizeof __b), __quiet = __spare = true;
  __ftl_osb_hook = __ftl_osb_op;
}
long __ftl_write_fd(long fd, const char* p, long n);
void __ftl_flush_synced();
struct __ftl_stderrbuf : streambuf {
  int overflow(int c) override {
    char b = (char)c;
    return c == -1 ? 0 : xsputn(&b, 1) == 1 ? c : -1;
  }
  long xsputn(const char* s, long n) override {
    __ftl_flush_synced(), __ftl_before_stderr();
    return __ftl_write_fd(2, s, n);
  }
};
extern __thread char* __ftl_isrc;
struct __ftl_stream;
extern __thread __ftl_stream* __ftl_ifile;
inline char* __ftl_cin_window(char** end) {
  if (__ftl_isrc || __ftl_ifile || __ftl_peekc() < 0) return nullptr;
  *end = __ftl_ibuf + __ftl_ilen;
  return __ftl_ibuf + __ftl_ipos;
}
inline void __ftl_cin_take(const char* g) { __ftl_ipos = g - __ftl_ibuf; }
inline int __ftl_cin_unget(int c) {
  if (__ftl_isrc || __ftl_ifile || __ftl_ipos == 0) return -1;
  if (c >= 0) __ftl_ibuf[__ftl_ipos - 1] = (char)c;
  return (unsigned char)__ftl_ibuf[--__ftl_ipos];
}
struct __ftl_stdinbuf : streambuf {
  __ftl_stdinbuf() { __ftl_cin_sb = this; }
  int underflow() override {
    __leave();
    char* e;
    char* g = __ftl_cin_window(&e);
    if (!g) return -1;
    setg(g, g, e);
    __ftl_cin_drop = __ftl_idrop, __ftl_cin_pos = __ftl_ipos;
    return (unsigned char)*g;
  }
  void __leave() {
    if (__g) __ftl_cin_take(__g), setg(nullptr, nullptr, nullptr);
  }
  int pbackfail(int c) override { __leave(); return __ftl_cin_unget(c); }
  long showmanyc() override { return 0; }
  int sync() override { __leave(); return 0; }
};
inline streambuf* __ftl_errbuf() {
  static __ftl_stderrbuf b;
  return &b;
}
inline __ftl_stdinbuf* __ftl_inbuf() {
  static __ftl_stdinbuf b;
  return &b;
}
inline ostream cout(&__ftl_outbuf_obj);
inline ostream cerr(__ftl_errbuf(), ostream::__std_err{&cout});
inline ostream clog(__ftl_errbuf());
inline istream cin(__ftl_inbuf(), &cout);

struct __ftl_setw { int n; };
struct __ftl_setprec { int n; };
struct __ftl_setfill { char c; };
struct __ftl_setbase { int b; };
struct __ftl_setflags { int f; bool set; };
inline __ftl_setw setw(int n) { return {n}; }
inline __ftl_setprec setprecision(int n) { return {n}; }
inline __ftl_setfill setfill(char c) { return {c}; }
inline __ftl_setbase setbase(int b) { return {b}; }
inline __ftl_setflags setiosflags(int f) { return {f, true}; }
inline __ftl_setflags resetiosflags(int f) { return {f, false}; }
template <class S> requires is_base_of_v<ios_base, remove_reference_t<S>> S&& operator<<(S&& s, __ftl_setw m) { s.width(m.n); return (S&&)s; }
template <class S> requires is_base_of_v<ios_base, remove_reference_t<S>> S&& operator>>(S&& s, __ftl_setw m) { s.width(m.n); return (S&&)s; }
template <class S> requires is_base_of_v<ios_base, remove_reference_t<S>> S&& operator<<(S&& s, __ftl_setprec m) { s.precision(m.n); return (S&&)s; }
template <class S> requires is_base_of_v<ios_base, remove_reference_t<S>> S&& operator>>(S&& s, __ftl_setprec m) { s.precision(m.n); return (S&&)s; }
template <class S> requires is_base_of_v<ios_base, remove_reference_t<S>> S&& operator<<(S&& s, __ftl_setfill m) { s.fill(m.c); return (S&&)s; }
template <class S> requires is_base_of_v<ios_base, remove_reference_t<S>> S&& operator>>(S&& s, __ftl_setfill m) { s.fill(m.c); return (S&&)s; }
inline void __ftl_apply_base(ios_base& s, int b) {
  s.setf(b == 8 ? ios_base::oct : b == 10 ? ios_base::dec : b == 16 ? ios_base::hex : 0, ios_base::basefield);
}
template <class S> requires is_base_of_v<ios_base, remove_reference_t<S>> S&& operator<<(S&& s, __ftl_setbase m) { __ftl_apply_base(s, m.b); return (S&&)s; }
template <class S> requires is_base_of_v<ios_base, remove_reference_t<S>> S&& operator>>(S&& s, __ftl_setbase m) { __ftl_apply_base(s, m.b); return (S&&)s; }
template <class S> requires is_base_of_v<ios_base, remove_reference_t<S>> S&& operator<<(S&& s, __ftl_setflags m) {
  if (m.set) s.setf(m.f); else s.unsetf(m.f);
  return (S&&)s;
}
template <class S> requires is_base_of_v<ios_base, remove_reference_t<S>> S&& operator>>(S&& s, __ftl_setflags m) {
  if (m.set) s.setf(m.f); else s.unsetf(m.f);
  return (S&&)s;
}

//@section iosfwd locale iomanip algorithm numeric iterator functional string string_view vector deque list forward_list map set unordered_map unordered_set array span bitset queue stack iostream sstream fstream istream ostream memory chrono format print ranges random regex thread future complex valarray
template <class T, class C = char, class Tr = char_traits<C>, class D = long> class istream_iterator {
 public:
  using iterator_category = input_iterator_tag;
  using value_type = T;
  using difference_type = D;
  using pointer = const T*;
  using reference = const T&;
  using char_type = C;
  using traits_type = Tr;
  using istream_type = basic_istream<C, Tr>;
  constexpr istream_iterator() {}
  constexpr istream_iterator(default_sentinel_t) {}
  istream_iterator(istream_type& s) : __s(std::addressof(s)) { ++*this; }
  istream_iterator(const istream_iterator&) = default;
  const T& operator*() const { return __v; }
  const T* operator->() const { return std::addressof(__v); }
  istream_iterator& operator++() {
    if (!(*__s >> __v)) __s = nullptr;
    return *this;
  }
  istream_iterator operator++(int) {
    istream_iterator t = *this;
    ++*this;
    return t;
  }
  friend bool operator==(const istream_iterator& a, const istream_iterator& b) { return a.__s == b.__s; }
  friend bool operator==(const istream_iterator& i, default_sentinel_t) { return !i.__s; }
  istream_type* __s = nullptr;
  T __v{};
};
template <class T, class C = char, class Tr = char_traits<C>> class ostream_iterator {
 public:
  using iterator_category = output_iterator_tag;
  using value_type = void;
  using difference_type = long;
  using pointer = void;
  using reference = void;
  using char_type = C;
  using traits_type = Tr;
  using ostream_type = basic_ostream<C, Tr>;
  ostream_iterator(ostream_type& s, const C* d = nullptr) : __s(std::addressof(s)), __d(d) {}
  ostream_iterator& operator=(const T& v) {
    *__s << v;
    if (__d) *__s << __d;
    return *this;
  }
  ostream_iterator& operator*() { return *this; }
  ostream_iterator& operator++() { return *this; }
  ostream_iterator& operator++(int) { return *this; }
  ostream_type* __s;
  const C* __d;
};
template <class C = char, class Tr = char_traits<C>> class istreambuf_iterator {
 public:
  using iterator_category = input_iterator_tag;
  using value_type = C;
  using difference_type = long;
  using pointer = C*;
  using reference = C;
  using char_type = C;
  using traits_type = Tr;
  using int_type = typename Tr::int_type;
  using streambuf_type = basic_streambuf<C, Tr>;
  using istream_type = basic_istream<C, Tr>;
  struct __proxy {
    C __c;
    streambuf_type* __sb;
    C operator*() const { return __c; }
  };
  constexpr istreambuf_iterator() noexcept {}
  constexpr istreambuf_iterator(default_sentinel_t) noexcept {}
  istreambuf_iterator(istream_type& s) noexcept : __sb(s.rdbuf()) {}
  istreambuf_iterator(streambuf_type* s) noexcept : __sb(s) {}
  istreambuf_iterator(const __proxy& p) noexcept : __sb(p.__sb) {}
  C operator*() const { return Tr::to_char_type(__sb->sgetc()); }
  istreambuf_iterator& operator++() { __sb->sbumpc(); return *this; }
  __proxy operator++(int) { return __proxy{Tr::to_char_type(__sb->sbumpc()), __sb}; }
  bool __at_end() const { return !__sb || Tr::eq_int_type(__sb->sgetc(), Tr::eof()) ? (__sb = nullptr, true) : false; }
  bool equal(const istreambuf_iterator& b) const { return __at_end() == b.__at_end(); }
  friend bool operator==(const istreambuf_iterator& a, const istreambuf_iterator& b) { return a.equal(b); }
  friend bool operator==(const istreambuf_iterator& i, default_sentinel_t) { return i.__at_end(); }
  const C* __take_rest(const istreambuf_iterator& l, long& n) {
    if (!__sb || l.__sb || Tr::eq_int_type(__sb->sgetc(), Tr::eof())) return nullptr;
    const C* p = __sb->__g;
    n = __sb->__eg - p;
    if (n <= 0) return n = 1, &(__one = (C)__sb->sbumpc());
    __sb->__g += n;
    return p;
  }
  mutable streambuf_type* __sb = nullptr;
  C __one;
};
template <class C = char, class Tr = char_traits<C>> class ostreambuf_iterator {
 public:
  using iterator_category = output_iterator_tag;
  using value_type = void;
  using difference_type = long;
  using pointer = void;
  using reference = void;
  using char_type = C;
  using traits_type = Tr;
  using streambuf_type = basic_streambuf<C, Tr>;
  using ostream_type = basic_ostream<C, Tr>;
  ostreambuf_iterator(ostream_type& s) noexcept : __sb(s.rdbuf()), __f(!__sb) {}
  ostreambuf_iterator(streambuf_type* s) noexcept : __sb(s), __f(!s) {}
  ostreambuf_iterator& operator=(C c) {
    if (!__f && Tr::eq_int_type(__sb->sputc(c), Tr::eof())) __f = true;
    return *this;
  }
  ostreambuf_iterator& operator*() { return *this; }
  ostreambuf_iterator& operator++() { return *this; }
  ostreambuf_iterator& operator++(int) { return *this; }
  bool failed() const noexcept { return __f; }
  streambuf_type* __sb;
  bool __f = false;
};
