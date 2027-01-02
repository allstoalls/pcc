// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

//@section &wprim iterator locale ios iomanip sstream iostream fstream istream ostream streambuf filesystem syncstream spanstream
template <class C, class Tr> constexpr bool __ftl_generic_stream = !is_same_v<C, char> || !is_same_v<Tr, char_traits<char>>;
template <class F> bool __ftl_facet_usable(const locale& l) {
  if constexpr (__builtin_ftl_exceptions()) return true;
  else return has_facet<F>(l);
}
template <class C, class Tr> class basic_ios : public ios_base {
 public:
  typedef C char_type;
  typedef Tr traits_type;
  typedef typename Tr::int_type int_type;
  typedef typename Tr::pos_type pos_type;
  typedef typename Tr::off_type off_type;
  using __buf = basic_streambuf<C, Tr>;
  explicit basic_ios(__buf* sb) { init(sb); }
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
  basic_ostream<C, Tr>* tie() const { return __tie; }
  basic_ostream<C, Tr>* tie(basic_ostream<C, Tr>* t) { basic_ostream<C, Tr>* o = __tie; __tie = t; return o; }
  __buf* rdbuf() const { return __sb; }
  __buf* rdbuf(__buf* sb) { __buf* o = __sb; __sb = sb; clear(); return o; }
  basic_ios& copyfmt(const basic_ios& o) {
    if (this == &o) return *this;
    __call(erase_event);
    __fill = o.fill(), __filled = true, __tie = o.__tie, __ct = nullptr;
    __copy_state(o);
    __call(copyfmt_event);
    exceptions(o.__ex);
    return *this;
  }
  C fill() const {
    if (!__filled) __fill = widen(' '), __filled = true;
    return __fill;
  }
  C fill(C c) { C o = fill(); __fill = c; return o; }
  locale imbue(const locale& l) {
    __ct = nullptr;
    locale o = ios_base::imbue(l);
    if (__sb) __sb->pubimbue(l);
    return o;
  }
  char narrow(C c, char d) const { return __ctype().narrow(c, d); }
  C widen(char c) const { return __ctype().widen(c); }
  basic_ios(const basic_ios&) = delete;
  basic_ios& operator=(const basic_ios&) = delete;

  __buf* __sb = nullptr;
  basic_ostream<C, Tr>* __tie;
  mutable C __fill{};
  mutable bool __filled;
  mutable const ctype<C>* __ct;
  const ctype<C>& __ctype() const {
    if (!__ct) __ct = &use_facet<ctype<C>>(__loc);
    return *__ct;
  }
  bool __classifies() const { return __ftl_facet_usable<ctype<C>>(__loc); }

 protected:
  basic_ios() {}
  void init(__buf* sb) {
    __sb = sb, __tie = nullptr, __filled = false, __ct = nullptr, __st = sb ? goodbit : badbit, __ex = 0;
    __fl = skipws | dec, __prec = 6, __w = 0, __slow = 0;
    __loc = locale();
  }
  void move(basic_ios& o) {
    __move_state(o);
    __fill = o.__fill, __filled = o.__filled, __tie = o.__tie, __ct = nullptr;
    o.__tie = nullptr;
    __sb = nullptr;
  }
  void move(basic_ios&& o) { move(o); }
  void swap(basic_ios& o) noexcept {
    __swap_state(o);
    std::swap(__fill, o.__fill), std::swap(__filled, o.__filled), std::swap(__tie, o.__tie);
    __ct = o.__ct = nullptr;
  }
  void set_rdbuf(__buf* sb) { __sb = sb; }
};
template <class C, class Tr> class basic_ostream : virtual public basic_ios<C, Tr> {
  using __ios = basic_ios<C, Tr>;
  using __buf = basic_streambuf<C, Tr>;
  using iostate = ios_base::iostate;

 public:
  typedef C char_type;
  typedef Tr traits_type;
  typedef typename Tr::int_type int_type;
  typedef typename Tr::pos_type pos_type;
  typedef typename Tr::off_type off_type;
  explicit basic_ostream(__buf* sb) { this->init(sb); }
  basic_ostream(__buf* sb, basic_ostream* tie, int flags) : basic_ostream(sb) { this->__tie = tie, this->__fl |= flags; }
  virtual ~basic_ostream() {}
  class sentry {
    basic_ostream& __os;

   public:
    bool __ok;
    explicit sentry(basic_ostream& os) : __os(os) {
      if (!os.__st && os.__tie) os.__tie->__flush_lazily();
      __ok = !os.__st;
      if (os.__st & ios_base::badbit) os.setstate(ios_base::failbit);
    }
    ~sentry() {
      if (!(__os.__fl & ios_base::unitbuf) || __os.__st) return;
      if constexpr (__builtin_ftl_exceptions())
        if (uncaught_exceptions()) return;
      if (__os.__sb && __os.__sb->pubsync() == -1) __os.__st |= ios_base::badbit;
    }
    explicit operator bool() const { return __ok; }
    sentry(const sentry&) = delete;
    sentry& operator=(const sentry&) = delete;
  };
  template <class F> basic_ostream& __do(F op, iostate caught = ios_base::badbit) {
    sentry k(*this);
    if (!k.__ok) return *this;
    bool ok;
    try {
      ok = op();
    } catch (...) {
      this->__caught(caught);
      return *this;
    }
    if (!ok) this->setstate(ios_base::badbit);
    return *this;
  }
  bool __pad(long n) {
    if (n > 0 && !this->__filled && !this->__classifies()) return false;
    if (n <= 0) return true;
    C b[32];
    const C c = this->fill();
    for (long i = 0; i < 32 && i < n; ++i) b[i] = c;
    for (; n > 0; n -= 32)
      if (long k = n < 32 ? n : 32; this->__sb->sputn(b, k) != k) return false;
    return true;
  }
  bool __insert(const C* s, long n) {
    long pad = this->__w - n;
    bool left = (this->__fl & ios_base::adjustfield) == ios_base::left;
    bool ok = (left || __pad(pad)) && this->__sb->sputn(s, n) == n && (!left || __pad(pad));
    this->width(0);
    return ok;
  }
  basic_ostream& __put(const C* s, long n) { return __do([&] { return __insert(s, n); }); }
  basic_ostream& __put_widened(const char* s, long n) {
    return __do([&] {
      if (!this->__classifies()) return false;
      basic_string<C, Tr> t((unsigned long)n, C());
      for (long i = 0; i < n; ++i) t[(unsigned long)i] = this->widen(s[i]);
      return __insert(t.data(), n);
    });
  }
  template <class T> basic_ostream& __num(T v) {
    return __do([&] {
      using It = ostreambuf_iterator<C, Tr>;
      return __ftl_facet_usable<num_put<C, It>>(this->__loc)
          && !use_facet<num_put<C, It>>(this->__loc).put(It(this->__sb), *this, this->fill(), v).failed();
    });
  }
  template <class U, class T> basic_ostream& __int(T v) {
    int b = this->__fl & ios_base::basefield;
    return __num(b == ios_base::oct || b == ios_base::hex ? (long)(U)v : (long)v);
  }
  basic_ostream& operator<<(bool v) { return __num(v); }
  basic_ostream& operator<<(short v) { return __int<unsigned short>(v); }
  basic_ostream& operator<<(unsigned short v) { return __num((unsigned long)v); }
  basic_ostream& operator<<(int v) { return __int<unsigned>(v); }
  basic_ostream& operator<<(unsigned v) { return __num((unsigned long)v); }
  basic_ostream& operator<<(long v) { return __num(v); }
  basic_ostream& operator<<(unsigned long v) { return __num(v); }
  basic_ostream& operator<<(long long v) { return __num(v); }
  basic_ostream& operator<<(unsigned long long v) { return __num(v); }
  basic_ostream& operator<<(double v) { return __num(v); }
  basic_ostream& operator<<(float v) { return __num((double)v); }
  basic_ostream& operator<<(long double v) { return __num(v); }
  template <class F> requires(is_floating_point_v<F> && !is_same_v<F, float> && !is_same_v<F, double>
                              && !is_same_v<F, long double>)
  basic_ostream& operator<<(F v) { return __num((conditional_t<sizeof(F) <= 8, double, long double>)v); }
  basic_ostream& operator<<(const void* p) { return __num(p); }
  basic_ostream& operator<<(const volatile void* p) { return __num(const_cast<const void*>(p)); }
  basic_ostream& operator<<(decltype(nullptr)) { return *this << "nullptr"; }
  basic_ostream& operator<<(basic_ostream& (*f)(basic_ostream&)) { return f(*this); }
  basic_ostream& operator<<(__ios& (*f)(__ios&)) { f(*this); return *this; }
  basic_ostream& operator<<(ios_base& (*f)(ios_base&)) { f(*this); return *this; }
  basic_ostream& operator<<(__buf* sb) {
    if (!sb) return __do([] { return false; });
    long n = 0;
    bool ran = false;
    __do([&] { return __ftl_copy_buf(sb, this->__sb, n), ran = true; }, ios_base::failbit);
    if (ran && !n) this->setstate(ios_base::failbit);
    return *this;
  }
  basic_ostream& put(C c) { return __do([&] { return !Tr::eq_int_type(this->__sb->sputc(c), Tr::eof()); }); }
  basic_ostream& write(const C* s, long n) { return __do([&] { return this->__sb->sputn(s, n) == n; }); }
  basic_ostream& flush() { return this->__sb ? __do([&] { return this->__sb->pubsync() != -1; }) : *this; }
  basic_ostream& __flush_lazily() {
    __ftl_lazy_sync = true, flush(), __ftl_lazy_sync = false;
    return *this;
  }
  pos_type tellp() {
    sentry k(*this);
    return this->fail() ? pos_type(-1) : pos_type(this->__sb->pubseekoff(0, ios_base::cur, ios_base::out));
  }
  basic_ostream& seekp(pos_type p) {
    sentry k(*this);
    if (!this->fail() && this->__sb->pubseekpos(p, ios_base::out) == -1) this->setstate(ios_base::failbit);
    return *this;
  }
  basic_ostream& seekp(off_type off, ios_base::seekdir d) {
    sentry k(*this);
    if (!this->fail() && this->__sb->pubseekoff(off, d, ios_base::out) == -1) this->setstate(ios_base::failbit);
    return *this;
  }

 protected:
  basic_ostream(basic_ostream&& o) { this->move(o); }
  struct __noinit {};
  explicit basic_ostream(__noinit) {}
  basic_ostream& operator=(basic_ostream&& o) { this->swap(o); return *this; }
  void swap(basic_ostream& o) { __ios::swap(o); }
  basic_ostream(const basic_ostream&) = delete;
};
//@section &wide iterator locale ios iomanip sstream iostream fstream istream ostream streambuf filesystem syncstream spanstream
template <class C, class Tr> bool __ftl_copy_buf(basic_streambuf<C, Tr>* f, basic_streambuf<C, Tr>* t, long& k) {
  typename Tr::int_type c;
  for (; !Tr::eq_int_type(c = f->sgetc(), Tr::eof()); f->sbumpc(), ++k)
    if (Tr::eq_int_type(t->sputc(Tr::to_char_type(c)), Tr::eof())) return true;
  return false;
}
template <class C, class Tr> requires __ftl_generic_stream<C, Tr>
basic_ostream<C, Tr>& operator<<(basic_ostream<C, Tr>& os, C c) { return os.__put(&c, 1); }
template <class C, class Tr> requires(!is_same_v<C, char>)
basic_ostream<C, Tr>& operator<<(basic_ostream<C, Tr>& os, char c) {
  return os.__do([&] {
    if (!os.__classifies()) return false;
    const C w = os.widen(c);
    return os.__insert(&w, 1);
  });
}
template <class Tr, class B> requires(__ftl_generic_stream<char, Tr> && (is_same_v<B, signed char> || is_same_v<B, unsigned char>))
basic_ostream<char, Tr>& operator<<(basic_ostream<char, Tr>& os, B c) { return os << (char)c; }
template <class C, class Tr> requires __ftl_generic_stream<C, Tr>
basic_ostream<C, Tr>& operator<<(basic_ostream<C, Tr>& os, const C* s) {
  if (!s) return os.setstate(ios_base::badbit), os;
  return os.__put(s, (long)Tr::length(s));
}
template <class C, class Tr> requires(!is_same_v<C, char>)
basic_ostream<C, Tr>& operator<<(basic_ostream<C, Tr>& os, const char* s) {
  if (!s) return os.setstate(ios_base::badbit), os;
  return os.__put_widened(s, (long)strlen(s));
}
template <class Tr, class B> requires(__ftl_generic_stream<char, Tr> && (is_same_v<B, signed char> || is_same_v<B, unsigned char>))
basic_ostream<char, Tr>& operator<<(basic_ostream<char, Tr>& os, const B* s) { return os << (const char*)s; }
template <class C, class Tr, class A> requires(!is_same_v<C, char>)
basic_ostream<C, Tr>& operator<<(basic_ostream<C, Tr>& os, const basic_string<C, Tr, A>& s) {
  return os.__put(s.data(), (long)s.size());
}
template <class C, class Tr> basic_ostream<C, Tr>& operator<<(basic_ostream<C, Tr>& os, __ftl_ustring_view<C, Tr> s) {
  return os.__put(s.data(), (long)s.size());
}
template <class C, class Tr, __ftl_wide_char D>
requires(__ftl_generic_stream<C, Tr> && (is_same_v<C, char> || is_same_v<C, wchar_t>) && !is_same_v<C, D>)
void operator<<(basic_ostream<C, Tr>&, D) = delete;
template <class C, class Tr, __ftl_wide_char D>
requires(__ftl_generic_stream<C, Tr> && (is_same_v<C, char> || is_same_v<C, wchar_t>) && !is_same_v<C, D>)
void operator<<(basic_ostream<C, Tr>&, const D*) = delete;
template <class S, class T>
requires(is_convertible_v<S*, ios_base*> && !is_lvalue_reference_v<S> && !is_convertible_v<S*, ostream*>)
S&& operator<<(S&& os, const T& x) {
  os << x;
  return (S&&)os;
}
template <class C, class Tr> basic_ostream<C, Tr>& flush(basic_ostream<C, Tr>& os) { return os.flush(); }
//@cuda
//@else
int __ftl_endl_lazy();
//@end-cuda
template <class C, class Tr> basic_ostream<C, Tr>& endl(basic_ostream<C, Tr>& os) {
  os.put(os.widen('\n'));
//@cuda
  return os.flush();
//@else
  return __ftl_endl_lazy() ? os.__flush_lazily() : os.flush();
//@end-cuda
}
template <class C, class Tr> basic_ostream<C, Tr>& ends(basic_ostream<C, Tr>& os) { return os.put(C()); }

//@section &wprim iterator locale ios iomanip sstream iostream fstream istream ostream streambuf filesystem syncstream spanstream
template <class C, class Tr> class basic_istream : virtual public basic_ios<C, Tr> {
  using __ios = basic_ios<C, Tr>;
  using __buf = basic_streambuf<C, Tr>;
  using iostate = ios_base::iostate;
  static bool __end(typename Tr::int_type c) { return Tr::eq_int_type(c, Tr::eof()); }

 public:
  typedef C char_type;
  typedef Tr traits_type;
  typedef typename Tr::int_type int_type;
  typedef typename Tr::pos_type pos_type;
  typedef typename Tr::off_type off_type;
  explicit basic_istream(__buf* sb) { this->init(sb); }
  basic_istream(__buf* sb, basic_ostream<C, Tr>* tie) : basic_istream(sb) { this->__tie = tie; }
  virtual ~basic_istream() {}
  class sentry {
    bool __ok = false;

   public:
    explicit sentry(basic_istream& is, bool noskip = false) {
      iostate err = ios_base::goodbit;
      if (is.good()) try {
        if (is.__tie) is.__tie->__flush_lazily();
        if (!noskip && (is.__fl & ios_base::skipws)) is.__skip(err);
      } catch (...) { is.__caught(); }
      if (is.good() && !err) __ok = true;
      else is.setstate(err | ios_base::failbit);
    }
    explicit operator bool() const { return __ok; }
    sentry(const sentry&) = delete;
    sentry& operator=(const sentry&) = delete;
  };
  void __skip(iostate& err) {
    if (!this->__classifies()) return void(err = ios_base::badbit);
    const ctype<C>& ct = this->__ctype();
    int_type c = this->__sb->sgetc();
    while (!__end(c) && ct.is(ctype_base::space, Tr::to_char_type(c))) c = this->__sb->snextc();
    if (__end(c)) err |= ios_base::eofbit;
  }
  template <class F> int __run(bool noskip, F op, iostate caught = ios_base::badbit) {
    iostate err = ios_base::goodbit;
    sentry k(*this, noskip);
    if (!k) return ios_base::failbit;
    try {
      op(err);
    } catch (...) {
      this->__caught(caught);
      return -1;
    }
    return err;
  }
  template <class F> basic_istream& __do(bool noskip, F op, iostate caught = ios_base::badbit) {
    if (int e = __run(noskip, op, caught); e > 0) this->setstate(e);
    return *this;
  }
  template <class T> basic_istream& __num(T& v) {
    return __do(false, [&](iostate& err) {
      using It = istreambuf_iterator<C, Tr>;
      if (!__ftl_facet_usable<num_get<C, It>>(this->__loc)) return void(err = ios_base::badbit);
      use_facet<num_get<C, It>>(this->__loc).get(It(this->__sb), It(), *this, err, v);
    });
  }
  template <class T> basic_istream& __int(T& v) {
    return __do(false, [&](iostate& err) {
      using It = istreambuf_iterator<C, Tr>;
      if (!__ftl_facet_usable<num_get<C, It>>(this->__loc)) return void(err = ios_base::badbit);
      long l;
      use_facet<num_get<C, It>>(this->__loc).get(It(this->__sb), It(), *this, err, l);
      constexpr long lo = numeric_limits<T>::min(), hi = numeric_limits<T>::max();
      if (l < lo || l > hi) err |= ios_base::failbit;
      v = (T)(l < lo ? lo : l > hi ? hi : l);
    });
  }
  basic_istream& operator>>(bool& v) { return __num(v); }
  basic_istream& operator>>(short& v) { return __int(v); }
  basic_istream& operator>>(unsigned short& v) { return __num(v); }
  basic_istream& operator>>(int& v) { return __int(v); }
  basic_istream& operator>>(unsigned& v) { return __num(v); }
  basic_istream& operator>>(long& v) { return __num(v); }
  basic_istream& operator>>(unsigned long& v) { return __num(v); }
  basic_istream& operator>>(long long& v) { return __num(v); }
  basic_istream& operator>>(unsigned long long& v) { return __num(v); }
  basic_istream& operator>>(float& v) { return __num(v); }
  basic_istream& operator>>(double& v) { return __num(v); }
  basic_istream& operator>>(long double& v) { return __num(v); }
  template <class P> requires is_same_v<P, void*> basic_istream& operator>>(P& p) { return __num(p); }
  basic_istream& operator>>(basic_istream& (*f)(basic_istream&)) { return f(*this); }
  basic_istream& operator>>(__ios& (*f)(__ios&)) { f(*this); return *this; }
  basic_istream& operator>>(ios_base& (*f)(ios_base&)) { f(*this); return *this; }
  basic_istream& operator>>(__buf* sb) {
    __gc = 0;
    return __do(false, [&](iostate& err) {
      if (sb && !__ftl_copy_buf(this->__sb, sb, __gc)) err |= ios_base::eofbit;
      if (!__gc) err |= ios_base::failbit;
    }, ios_base::failbit);
  }
  long gcount() const { return __gc; }
  int_type get() {
    int_type c = Tr::eof();
    __gc = 0;
    int e = __run(true, [&](iostate& err) {
      c = this->__sb->sbumpc();
      if (__end(c)) err = ios_base::eofbit;
      else __gc = 1;
    });
    if (!__gc) this->setstate((e < 0 ? 0 : e) | ios_base::failbit);
    return c;
  }
  basic_istream& get(C& c) {
    int_type r = this->get();
    if (!__end(r)) c = Tr::to_char_type(r);
    return *this;
  }
  basic_istream& get(C* s, long n, C d) {
    __gc = 0;
    int e = __run(true, [&](iostate& err) {
      int_type c = this->__sb->sgetc();
      for (; __gc < n - 1 && !__end(c) && !Tr::eq_int_type(c, Tr::to_int_type(d)); c = this->__sb->snextc())
        s[__gc++] = Tr::to_char_type(c);
      if (__end(c)) err = ios_base::eofbit;
    });
    if (n > 0) s[__gc] = C();
    if ((e = (e < 0 ? 0 : e) | (__gc ? 0 : ios_base::failbit))) this->setstate(e);
    return *this;
  }
  basic_istream& get(C* s, long n) { return this->get(s, n, this->widen('\n')); }
  basic_istream& get(__buf& sb, C d) {
    __gc = 0;
    long n = 0;
    int e = __run(true, [&](iostate& err) {
      int_type c;
      for (; !__end(c = this->__sb->sgetc()) && !Tr::eq_int_type(c, Tr::to_int_type(d)); this->__sb->sbumpc(), ++n)
        if (__end(sb.sputc(Tr::to_char_type(c)))) break;
      __gc = n;
      if (__end(c)) err = ios_base::eofbit;
    });
    if ((e = (e < 0 ? 0 : e) | (__gc ? 0 : ios_base::failbit))) this->setstate(e);
    return *this;
  }
  basic_istream& get(__buf& sb) { return this->get(sb, this->widen('\n')); }
  basic_istream& getline(C* s, long n, C d) {
    __gc = 0;
    long m = 0;
    int e = __run(true, [&](iostate& err) {
      for (;; ++__gc) {
        int_type c = this->__sb->sgetc();
        if (__end(c)) return void(err = ios_base::eofbit);
        if (Tr::eq_int_type(c, Tr::to_int_type(d))) return this->__sb->sbumpc(), void(++__gc);
        if (m >= n - 1) return void(err = ios_base::failbit);
        s[m++] = Tr::to_char_type(c), this->__sb->sbumpc();
      }
    });
    if (n > 0) s[m] = C();
    if ((e = (e < 0 ? 0 : e) | (__gc ? 0 : ios_base::failbit))) this->setstate(e);
    return *this;
  }
  basic_istream& getline(C* s, long n) { return getline(s, n, this->widen('\n')); }
  basic_istream& ignore(long n = 1, int_type d = Tr::eof()) {
    __gc = 0;
    return __do(true, [&](iostate& err) {
      while (n == numeric_limits<long>::max() || __gc < n) {
        int_type c = this->__sb->sbumpc();
        if (__end(c)) return void(err = ios_base::eofbit);
        ++__gc;
        if (Tr::eq_int_type(c, d)) return;
      }
    });
  }
  int_type peek() {
    int_type c = Tr::eof();
    __gc = 0;
    __do(true, [&](iostate& err) {
      if (__end(c = this->__sb->sgetc())) err = ios_base::eofbit;
    });
    return c;
  }
  basic_istream& read(C* s, long n) {
    __gc = 0;
    return __do(true, [&](iostate& err) {
      if ((__gc = this->__sb->sgetn(s, n)) != n) err = ios_base::eofbit | ios_base::failbit;
    });
  }
  long readsome(C* s, long n) {
    __gc = 0;
    __do(true, [&](iostate& err) {
      long a = this->__sb->in_avail();
      if (a == -1) err = ios_base::eofbit;
      else if (a > 0) __gc = this->__sb->sgetn(s, a < n ? a : n);
    });
    return __gc;
  }
  template <class F> basic_istream& __back(F op) {
    __gc = 0;
    this->clear(this->__st & ~ios_base::eofbit);
    return __do(true, [&](iostate& err) { if (__end(op())) err = ios_base::badbit; });
  }
  basic_istream& putback(C c) { return __back([&] { return this->__sb->sputbackc(c); }); }
  basic_istream& unget() { return __back([&] { return this->__sb->sungetc(); }); }
  int sync() {
    int r = -1;
    if (this->__sb) __do(true, [&](iostate& err) {
      if (this->__sb->pubsync() == -1) err = ios_base::badbit;
      else r = 0;
    });
    return r;
  }
  pos_type tellg() {
    sentry k(*this, true);
    return this->fail() ? pos_type(-1) : pos_type(this->__sb->pubseekoff(0, ios_base::cur, ios_base::in));
  }
  template <class F> basic_istream& __seek(F op) {
    this->clear(this->__st & ~ios_base::eofbit);
    sentry k(*this, true);
    if (!this->fail() && op() == -1) this->setstate(ios_base::failbit);
    return *this;
  }
  basic_istream& seekg(pos_type p) { return __seek([&] { return this->__sb->pubseekpos(p, ios_base::in); }); }
  basic_istream& seekg(off_type off, ios_base::seekdir d) {
    return __seek([&] { return this->__sb->pubseekoff(off, d, ios_base::in); });
  }
  template <class S, class F> basic_istream& __word(long n, S start, F each) {
    long k = 0;
    int e = __run(false, [&](iostate& err) {
      start();
      if (!this->__classifies()) return void(err = ios_base::badbit);
      const ctype<C>& ct = this->__ctype();
      int_type c = this->__sb->sgetc();
      for (; k < n && !__end(c) && !ct.is(ctype_base::space, Tr::to_char_type(c)); c = this->__sb->snextc(), ++k)
        each(Tr::to_char_type(c));
      if (k < n && __end(c)) err = ios_base::eofbit;
      this->width(0);
    });
    if ((e = (e < 0 ? 0 : e) | (k ? 0 : ios_base::failbit))) this->setstate(e);
    return *this;
  }
  long __gc = 0;

 protected:
  basic_istream(basic_istream&& o) : __gc(o.__gc) { this->move(o); o.__gc = 0; }
  basic_istream& operator=(basic_istream&& o) { swap(o); return *this; }
  void swap(basic_istream& o) { __ios::swap(o); std::swap(__gc, o.__gc); }
  basic_istream(const basic_istream&) = delete;
};
//@section &wide iterator locale ios iomanip sstream iostream fstream istream ostream streambuf filesystem syncstream spanstream
template <class C, class Tr> requires __ftl_generic_stream<C, Tr>
basic_istream<C, Tr>& operator>>(basic_istream<C, Tr>& is, C& c) {
  return is.__do(false, [&](ios_base::iostate& err) {
    typename Tr::int_type r = is.__sb->sbumpc();
    if (Tr::eq_int_type(r, Tr::eof())) err = ios_base::eofbit | ios_base::failbit;
    else c = Tr::to_char_type(r);
  });
}
template <class Tr, class B> requires(__ftl_generic_stream<char, Tr> && (is_same_v<B, signed char> || is_same_v<B, unsigned char>))
basic_istream<char, Tr>& operator>>(basic_istream<char, Tr>& is, B& c) { return is >> (char&)c; }
template <class C, class Tr, unsigned long N> requires __ftl_generic_stream<C, Tr>
basic_istream<C, Tr>& operator>>(basic_istream<C, Tr>& is, C (&s)[N]) {
  long w = is.width(), k = 0;
  return is.__word((w > 0 && w < (long)N ? w : (long)N) - 1, [&] { s[0] = C(); }, [&](C c) { s[k++] = c, s[k] = C(); });
}
template <class Tr, class B, unsigned long N>
requires(__ftl_generic_stream<char, Tr> && (is_same_v<B, signed char> || is_same_v<B, unsigned char>))
basic_istream<char, Tr>& operator>>(basic_istream<char, Tr>& is, B (&s)[N]) { return is >> (char (&)[N])s; }
template <class C, class Tr, class A> requires __ftl_generic_stream<C, Tr>
basic_istream<C, Tr>& operator>>(basic_istream<C, Tr>& is, basic_string<C, Tr, A>& s) {
  return is.__word(is.width() > 0 ? is.width() : numeric_limits<long>::max(), [&] { s.clear(); }, [&](C c) { s += c; });
}
template <class C, class Tr, class A> requires __ftl_generic_stream<C, Tr>
basic_istream<C, Tr>& getline(basic_istream<C, Tr>& is, basic_string<C, Tr, A>& s, C d) {
  long n = 0;
  int e = is.__run(true, [&](ios_base::iostate& err) {
    s.clear();
    for (;;) {
      typename Tr::int_type c = is.__sb->sbumpc();
      if (Tr::eq_int_type(c, Tr::eof())) return void(err = ios_base::eofbit);
      ++n;
      if (Tr::eq_int_type(c, Tr::to_int_type(d))) return;
      s += Tr::to_char_type(c);
    }
  });
  if ((e = (e < 0 ? 0 : e) | (n ? 0 : ios_base::failbit))) is.setstate(e);
  return is;
}
template <class C, class Tr, class A> requires __ftl_generic_stream<C, Tr>
basic_istream<C, Tr>& getline(basic_istream<C, Tr>& is, basic_string<C, Tr, A>& s) { return getline(is, s, is.widen('\n')); }
template <class C, class Tr, class A> requires __ftl_generic_stream<C, Tr>
basic_istream<C, Tr>& getline(basic_istream<C, Tr>&& is, basic_string<C, Tr, A>& s, C d) { return getline(is, s, d); }
template <class C, class Tr, class A> requires __ftl_generic_stream<C, Tr>
basic_istream<C, Tr>& getline(basic_istream<C, Tr>&& is, basic_string<C, Tr, A>& s) { return getline(is, s); }
template <class S, class T>
requires(is_convertible_v<S*, ios_base*> && !is_lvalue_reference_v<S> && !is_convertible_v<S*, istream*>)
S&& operator>>(S&& is, T&& x) {
  is >> (T&&)x;
  return (S&&)is;
}
template <class C, class Tr> basic_istream<C, Tr>& ws(basic_istream<C, Tr>& is) {
  return is.__do(true, [&](ios_base::iostate& err) { is.__skip(err); });
}
//@section &wprim iterator locale ios iomanip sstream iostream fstream istream ostream streambuf filesystem syncstream spanstream
template <class C, class Tr> class basic_iostream : public basic_istream<C, Tr>, public basic_ostream<C, Tr> {
  using __in = basic_istream<C, Tr>;
  using __out = basic_ostream<C, Tr>;

 public:
  typedef C char_type;
  typedef Tr traits_type;
  typedef typename Tr::int_type int_type;
  typedef typename Tr::pos_type pos_type;
  typedef typename Tr::off_type off_type;
  explicit basic_iostream(basic_streambuf<C, Tr>* sb) : __in(sb), __out(sb) {}
  virtual ~basic_iostream() {}

 protected:
  basic_iostream(basic_iostream&& o) : __in((__in&&)o), __out(typename __out::__noinit{}) {}
  basic_iostream& operator=(basic_iostream&& o) { swap(o); return *this; }
  void swap(basic_iostream& o) { __in::swap(o); }
  basic_iostream(const basic_iostream&) = delete;
};
//@section &wide iterator locale ios iomanip sstream iostream fstream istream ostream streambuf filesystem syncstream spanstream
template <class C> struct __ftl_setfill_c { C c; };
template <class C> __ftl_setfill_c<C> setfill(C c) { return {c}; }
template <class S, class C> requires is_base_of_v<ios_base, remove_reference_t<S>>
S&& operator<<(S&& s, __ftl_setfill_c<C> m) { s.fill(m.c); return (S&&)s; }
template <class S, class C> requires is_base_of_v<ios_base, remove_reference_t<S>>
S&& operator>>(S&& s, __ftl_setfill_c<C> m) { s.fill(m.c); return (S&&)s; }
//@section &wide iomanip filesystem
template <class C> struct __ftl_quoted_c {
  const C* p;
  unsigned long n;
  C delim, esc;
};
template <class S, class C> struct __ftl_quoted_in_c {
  S& s;
  C delim, esc;
};
template <class C> requires(!is_same_v<C, char>) __ftl_quoted_c<C> quoted(const C* s, C delim = C('"'), C esc = C('\\')) {
  return {s, char_traits<C>::length(s), delim, esc};
}
template <class C, class Tr, class A> requires(!is_same_v<C, char>)
__ftl_quoted_c<C> quoted(const basic_string<C, Tr, A>& s, C delim = C('"'), C esc = C('\\')) {
  return {s.data(), s.size(), delim, esc};
}
template <class C, class Tr, class A> requires(!is_same_v<C, char>)
__ftl_quoted_in_c<basic_string<C, Tr, A>, C> quoted(basic_string<C, Tr, A>& s, C delim = C('"'), C esc = C('\\')) {
  return {s, delim, esc};
}
template <class C, class Tr> requires(!is_same_v<C, char>)
__ftl_quoted_c<C> quoted(__ftl_ustring_view<C, Tr> s, C delim = C('"'), C esc = C('\\')) {
  return {s.data(), s.size(), delim, esc};
}
template <class C, class Tr>
basic_ostream<C, Tr>& operator<<(basic_ostream<C, Tr>& os, const __ftl_quoted_c<C>& q) {
  basic_string<C, Tr> r(1, q.delim);
  for (unsigned long i = 0; i < q.n; ++i) {
    if (Tr::eq(q.p[i], q.delim) || Tr::eq(q.p[i], q.esc)) r += q.esc;
    r += q.p[i];
  }
  r += q.delim;
  return os.__put(r.data(), (long)r.size());
}
template <class C, class Tr, class S>
basic_ostream<C, Tr>& operator<<(basic_ostream<C, Tr>& os, const __ftl_quoted_in_c<S, C>& q) {
  return os << __ftl_quoted_c<C>{q.s.data(), q.s.size(), q.delim, q.esc};
}
template <class Tr, class S> requires __ftl_generic_stream<char, Tr>
basic_ostream<char, Tr>& operator<<(basic_ostream<char, Tr>& os, const __ftl_quoted_in<S>& q) {
  return os << __ftl_quoted_c<char>{q.target->data(), q.target->size(), q.delim, q.esc};
}
template <class Tr> requires __ftl_generic_stream<char, Tr>
basic_ostream<char, Tr>& operator<<(basic_ostream<char, Tr>& os, const __ftl_quoted& q) {
  return os << __ftl_quoted_c<char>{q.text.data(), q.text.size(), q.delim, q.esc};
}
template <class C, class Tr, class S>
basic_istream<C, Tr>& operator>>(basic_istream<C, Tr>& is, const __ftl_quoted_in_c<S, C>& q) {
  C c;
  if (!(is >> c)) return is;
  if (!Tr::eq(c, q.delim)) return is.unget() >> q.s;
  q.s.clear();
  while (is.get(c)) {
    if (Tr::eq(c, q.esc) ? !is.get(c) : Tr::eq(c, q.delim)) break;
    q.s += c;
  }
  return is;
}
template <class Tr, class S> requires __ftl_generic_stream<char, Tr>
basic_istream<char, Tr>& operator>>(basic_istream<char, Tr>& is, const __ftl_quoted_in<S>& q) {
  return is >> __ftl_quoted_in_c<S, char>{*q.target, q.delim, q.esc};
}
//@section &wide iomanip
template <class C> struct __ftl_put_time_c { const tm* t; const C* fmt; };
template <class C> struct __ftl_get_time_c { tm* t; const C* fmt; };
template <class C> __ftl_put_time_c<C> put_time(const tm* t, const C* fmt) { return {t, fmt}; }
template <class C> __ftl_get_time_c<C> get_time(tm* t, const C* fmt) { return {t, fmt}; }
template <class C, class Tr>
basic_ostream<C, Tr>& operator<<(basic_ostream<C, Tr>& os, __ftl_put_time_c<C> p) {
  return os.__do([&] {
    using It = ostreambuf_iterator<C, Tr>;
    return __ftl_facet_usable<time_put<C, It>>(os.__loc) && !use_facet<time_put<C, It>>(os.__loc).put(It(os), os, os.fill(), p.t, p.fmt, p.fmt + Tr::length(p.fmt)).failed();
  });
}
template <class C, class Tr>
basic_istream<C, Tr>& operator>>(basic_istream<C, Tr>& is, __ftl_get_time_c<C> p) {
  return is.__do(false, [&](ios_base::iostate& err) {
    using It = istreambuf_iterator<C, Tr>;
    if (!__ftl_facet_usable<time_get<C, It>>(is.__loc)) return void(err = ios_base::badbit);
    use_facet<time_get<C, It>>(is.__loc).get(It(is), It(), is, err, p.t, p.fmt, p.fmt + Tr::length(p.fmt));
  });
}
template <class Tr> requires __ftl_generic_stream<char, Tr>
basic_ostream<char, Tr>& operator<<(basic_ostream<char, Tr>& os, const __ftl_put_time& p) {
  return os << __ftl_put_time_c<char>{p.t, p.fmt};
}
template <class Tr> requires __ftl_generic_stream<char, Tr>
basic_istream<char, Tr>& operator>>(basic_istream<char, Tr>& is, const __ftl_get_time& p) {
  return is >> __ftl_get_time_c<char>{p.t, p.fmt};
}
