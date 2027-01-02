// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

//@section locale iomanip
struct ctype_base {
  typedef unsigned short mask;
  static constexpr mask space = 1, print = 2, cntrl = 4, upper = 8, lower = 16, alpha = 32, digit = 64, punct = 128,
                        xdigit = 256, blank = 512, alnum = alpha | digit, graph = alnum | punct;
};
inline constexpr unsigned short __ftl_ctype_classic[256] = {
    4, 4, 4, 4, 4, 4, 4, 4, 4, 517, 5, 5, 5, 5, 4, 4,
    4, 4, 4, 4, 4, 4, 4, 4, 4, 4, 4, 4, 4, 4, 4, 4,
    515, 130, 130, 130, 130, 130, 130, 130, 130, 130, 130, 130, 130, 130, 130, 130,
    322, 322, 322, 322, 322, 322, 322, 322, 322, 322, 130, 130, 130, 130, 130, 130,
    130, 298, 298, 298, 298, 298, 298, 42, 42, 42, 42, 42, 42, 42, 42, 42,
    42, 42, 42, 42, 42, 42, 42, 42, 42, 42, 42, 130, 130, 130, 130, 130,
    130, 306, 306, 306, 306, 306, 306, 50, 50, 50, 50, 50, 50, 50, 50, 50,
    50, 50, 50, 50, 50, 50, 50, 50, 50, 50, 50, 130, 130, 130, 130, 4,
};
template <class C> ctype_base::mask __ftl_ctype_of(C c) {
  if constexpr (sizeof(C) == 1) return __ftl_ctype_classic[(unsigned char)c];
  else return (unsigned long)c < 128 ? __ftl_ctype_classic[(unsigned long)c] : 0;
}
template <class C> C __ftl_ascii_upper(C c) { return c >= 'a' && c <= 'z' ? static_cast<C>(c - 32) : c; }
template <class C> C __ftl_ascii_lower(C c) { return c >= 'A' && c <= 'Z' ? static_cast<C>(c + 32) : c; }
//@section locale
template <class C> constexpr bool __ftl_classic_char = is_same_v<C, char> || is_same_v<C, wchar_t>;
template <class C, class It, class Base> constexpr bool __ftl_classic_iter = __ftl_classic_char<C> && is_same_v<It, Base>;
template <class C> struct ctype : locale::facet, ctype_base {
  typedef C char_type;
  using __ftl_std_facet = conditional_t<__ftl_classic_char<C>, ctype, void>;
  static inline locale::id id;
  explicit ctype(unsigned long refs = 0) : locale::facet(refs) {}
  bool is(mask m, C c) const { return do_is(m, c); }
  const C* is(const C* lo, const C* hi, mask* v) const { return do_is(lo, hi, v); }
  const C* scan_is(mask m, const C* lo, const C* hi) const { return do_scan_is(m, lo, hi); }
  const C* scan_not(mask m, const C* lo, const C* hi) const { return do_scan_not(m, lo, hi); }
  C toupper(C c) const { return do_toupper(c); }
  const C* toupper(C* lo, const C* hi) const { return do_toupper(lo, hi); }
  C tolower(C c) const { return do_tolower(c); }
  const C* tolower(C* lo, const C* hi) const { return do_tolower(lo, hi); }
  C widen(char c) const { return do_widen(c); }
  const char* widen(const char* lo, const char* hi, C* to) const { return do_widen(lo, hi, to); }
  char narrow(C c, char dfault) const { return do_narrow(c, dfault); }
  const C* narrow(const C* lo, const C* hi, char dfault, char* to) const { return do_narrow(lo, hi, dfault, to); }

 protected:
  ~ctype() override {}
  virtual bool do_is(mask m, C c) const { return (__ftl_ctype_of(c) & m) != 0; }
  virtual const C* do_is(const C* lo, const C* hi, mask* v) const {
    for (; lo != hi; ++lo) *v++ = __ftl_ctype_of(*lo);
    return hi;
  }
  virtual const C* do_scan_is(mask m, const C* lo, const C* hi) const {
    for (; lo != hi && !is(m, *lo); ++lo) {}
    return lo;
  }
  virtual const C* do_scan_not(mask m, const C* lo, const C* hi) const {
    for (; lo != hi && is(m, *lo); ++lo) {}
    return lo;
  }
  virtual C do_toupper(C c) const { return __ftl_ascii_upper(c); }
  virtual const C* do_toupper(C* lo, const C* hi) const {
    for (; lo != hi; ++lo) *lo = __ftl_ascii_upper(*lo);
    return hi;
  }
  virtual C do_tolower(C c) const { return __ftl_ascii_lower(c); }
  virtual const C* do_tolower(C* lo, const C* hi) const {
    for (; lo != hi; ++lo) *lo = __ftl_ascii_lower(*lo);
    return hi;
  }
  virtual C do_widen(char c) const { return static_cast<C>((unsigned char)c); }
  virtual const char* do_widen(const char* lo, const char* hi, C* to) const {
    for (; lo != hi; ++lo) *to++ = do_widen(*lo);
    return hi;
  }
  virtual char do_narrow(C c, char dfault) const { return (unsigned long)c < 128 ? static_cast<char>(c) : dfault; }
  virtual const C* do_narrow(const C* lo, const C* hi, char dfault, char* to) const {
    for (; lo != hi; ++lo) *to++ = do_narrow(*lo, dfault);
    return hi;
  }
};
inline char __ftl_loc_ct_impl(const locale& l, char c, char d, bool widen);
inline const unsigned short* __ftl_loc_tab_impl(const locale& l);
template <> struct ctype<char> : locale::facet, ctype_base {
  typedef char char_type;
  using __ftl_std_facet = ctype;
  static inline locale::id id;
  static constexpr unsigned long table_size = 256;
  explicit ctype(const mask* tab = nullptr, bool del = false, unsigned long refs = 0)
      : locale::facet(refs), __tab(tab ? tab : classic_table()), __del(tab && del) {
    __ftl_loc_ct = __ftl_loc_ct_impl, __ftl_loc_tab = __ftl_loc_tab_impl;
  }
  bool is(mask m, char c) const { return (__tab[(unsigned char)c] & m) != 0; }
  const char* is(const char* lo, const char* hi, mask* v) const {
    for (; lo != hi; ++lo) *v++ = __tab[(unsigned char)*lo];
    return hi;
  }
  const char* scan_is(mask m, const char* lo, const char* hi) const {
    for (; lo != hi && !is(m, *lo); ++lo) {}
    return lo;
  }
  const char* scan_not(mask m, const char* lo, const char* hi) const {
    for (; lo != hi && is(m, *lo); ++lo) {}
    return lo;
  }
  char toupper(char c) const { return do_toupper(c); }
  const char* toupper(char* lo, const char* hi) const { return do_toupper(lo, hi); }
  char tolower(char c) const { return do_tolower(c); }
  const char* tolower(char* lo, const char* hi) const { return do_tolower(lo, hi); }
  char widen(char c) const { return do_widen(c); }
  const char* widen(const char* lo, const char* hi, char* to) const { return do_widen(lo, hi, to); }
  char narrow(char c, char dfault) const { return do_narrow(c, dfault); }
  const char* narrow(const char* lo, const char* hi, char dfault, char* to) const {
    return do_narrow(lo, hi, dfault, to);
  }
  const mask* table() const noexcept { return __tab; }
  static const mask* classic_table() noexcept { return __ftl_ctype_classic; }

 protected:
  ~ctype() override {
    if (__del) delete[] __tab;
  }
  virtual char do_toupper(char c) const { return __ftl_ascii_upper(c); }
  virtual const char* do_toupper(char* lo, const char* hi) const {
    for (; lo != hi; ++lo) *lo = __ftl_ascii_upper(*lo);
    return hi;
  }
  virtual char do_tolower(char c) const { return __ftl_ascii_lower(c); }
  virtual const char* do_tolower(char* lo, const char* hi) const {
    for (; lo != hi; ++lo) *lo = __ftl_ascii_lower(*lo);
    return hi;
  }
  virtual char do_widen(char c) const { return c; }
  virtual const char* do_widen(const char* lo, const char* hi, char* to) const {
    for (; lo != hi; ++lo) *to++ = *lo;
    return hi;
  }
  virtual char do_narrow(char c, char) const { return c; }
  virtual const char* do_narrow(const char* lo, const char* hi, char, char* to) const {
    for (; lo != hi; ++lo) *to++ = *lo;
    return hi;
  }

 private:
  const mask* __tab;
  bool __del;
};
template <class F> const F& use_facet(const locale& l);
template <class C> bool __ftl_ctype_is(C c, const locale& l, ctype_base::mask m) {
  return l.__r ? use_facet<ctype<C>>(l).is(m, c) : (__ftl_ctype_of(c) & m) != 0;
}
template <class C> bool isalpha(C c, const locale& l) { return __ftl_ctype_is(c, l, ctype_base::alpha); }
template <class C> bool isdigit(C c, const locale& l) { return __ftl_ctype_is(c, l, ctype_base::digit); }
template <class C> bool isalnum(C c, const locale& l) { return __ftl_ctype_is(c, l, ctype_base::alnum); }
template <class C> bool isspace(C c, const locale& l) { return __ftl_ctype_is(c, l, ctype_base::space); }
template <class C> bool ispunct(C c, const locale& l) { return __ftl_ctype_is(c, l, ctype_base::punct); }
template <class C> bool isupper(C c, const locale& l) { return __ftl_ctype_is(c, l, ctype_base::upper); }
template <class C> bool islower(C c, const locale& l) { return __ftl_ctype_is(c, l, ctype_base::lower); }
template <class C> bool isxdigit(C c, const locale& l) { return __ftl_ctype_is(c, l, ctype_base::xdigit); }
template <class C> bool iscntrl(C c, const locale& l) { return __ftl_ctype_is(c, l, ctype_base::cntrl); }
template <class C> bool isprint(C c, const locale& l) { return __ftl_ctype_is(c, l, ctype_base::print); }
template <class C> bool isgraph(C c, const locale& l) { return __ftl_ctype_is(c, l, ctype_base::graph); }
template <class C> bool isblank(C c, const locale& l) { return __ftl_ctype_is(c, l, ctype_base::blank); }
template <class C> C toupper(C c, const locale& l) { return l.__r ? use_facet<ctype<C>>(l).toupper(c) : __ftl_ascii_upper(c); }
template <class C> C tolower(C c, const locale& l) { return l.__r ? use_facet<ctype<C>>(l).tolower(c) : __ftl_ascii_lower(c); }
template <class C> struct collate : locale::facet {
  typedef C char_type;
  typedef basic_string<C> string_type;
  using __ftl_std_facet = conditional_t<__ftl_classic_char<C>, collate, void>;
  static inline locale::id id;
  explicit collate(unsigned long refs = 0) : locale::facet(refs) {}
  int compare(const C* lo1, const C* hi1, const C* lo2, const C* hi2) const { return do_compare(lo1, hi1, lo2, hi2); }
  string_type transform(const C* lo, const C* hi) const { return do_transform(lo, hi); }
  long hash(const C* lo, const C* hi) const { return do_hash(lo, hi); }

 protected:
  ~collate() override {}
  virtual int do_compare(const C* lo1, const C* hi1, const C* lo2, const C* hi2) const {
    if constexpr (sizeof(C) == 1) {
      int r = __ftl_cmp_bytes((const char*)lo1, hi1 - lo1, (const char*)lo2, hi2 - lo2);
      return (r > 0) - (r < 0);
    }
    for (; lo1 != hi1 && lo2 != hi2; ++lo1, (void)++lo2)
      if (*lo1 != *lo2) return *lo1 < *lo2 ? -1 : 1;
    return lo1 != hi1 ? 1 : lo2 != hi2 ? -1 : 0;
  }
  virtual string_type do_transform(const C* lo, const C* hi) const { return string_type(lo, hi); }
  virtual long do_hash(const C* lo, const C* hi) const {
    unsigned long h = 0;
    for (; lo != hi; ++lo) h = (unsigned long)*lo + (h << 7 | h >> (sizeof(long) * 8 - 7));
    return (long)h;
  }
};
inline ostream& __ftl_loc_put_impl(ostream& o, const void* v, int kind);
inline bool __ftl_loc_get_impl(istream& is, void* p, int kind);
template <class C> struct numpunct : locale::facet {
  using char_type = C;
  using string_type = basic_string<C>;
  using __ftl_std_facet = conditional_t<__ftl_classic_char<C>, numpunct, void>;
  static inline locale::id id;
  explicit numpunct(unsigned long refs = 0) : locale::facet(refs) {
    if constexpr (sizeof(C) == 1) __ftl_loc_put = __ftl_loc_put_impl, __ftl_loc_get = __ftl_loc_get_impl;
  }
  C decimal_point() const { return do_decimal_point(); }
  C thousands_sep() const { return do_thousands_sep(); }
  string grouping() const { return do_grouping(); }
  string_type truename() const { return do_truename(); }
  string_type falsename() const { return do_falsename(); }

 protected:
  virtual C do_decimal_point() const { return static_cast<C>('.'); }
  virtual C do_thousands_sep() const { return static_cast<C>(','); }
  virtual string do_grouping() const { return string(); }
  virtual string_type do_truename() const { return string_type(__ftl_widen<C>("true", 4)); }
  virtual string_type do_falsename() const { return string_type(__ftl_widen<C>("false", 5)); }
};
template <class F> constexpr bool __ftl_std_facet_v = false;
template <class F> requires is_same_v<typename F::__ftl_std_facet, F> constexpr bool __ftl_std_facet_v<F> = true;
template <class F> bool has_facet(const locale& l) {
  if constexpr (__ftl_std_facet_v<F>) return true;
  else if constexpr (requires { F::id.__slot(); }) return dynamic_cast<const F*>(l.__find(F::id)) != nullptr;
  else return true;
}
template <class F> const F& use_facet(const locale& l) {
  if constexpr (requires { F::id.__slot(); }) {
    const F* f = dynamic_cast<const F*>(l.__find(F::id));
    if constexpr (__ftl_std_facet_v<F> && requires { F::__ftl_in(l); }) {
      if (!f) f = &F::__ftl_in(l);
    } else if constexpr (__ftl_std_facet_v<F>) {
      static const F* c = new F();
      if (!f) f = c;
    }
    if (!f) __ftl_throw_bad_cast();
    return *f;
  } else {
    static F f;
    return f;
  }
}
inline char __ftl_loc_ct_impl(const locale& l, char c, char d, bool widen) {
  const ctype<char>& f = use_facet<ctype<char>>(l);
  return widen ? f.widen(c) : f.narrow(c, d);
}
inline const unsigned short* __ftl_loc_tab_impl(const locale& l) { return use_facet<ctype<char>>(l).table(); }
template <class C, class OutIt> OutIt __ftl_put_chars(OutIt s, const C* p, unsigned long n) {
  if constexpr (requires { typename OutIt::streambuf_type; s.__f; }) {
    if (!s.__f && s.__sb->sputn(p, (long)n) != (long)n) s.__f = true;
  } else
    for (; n; n--) *s++ = *p++;
  return s;
}
template <class C, class OutIt> OutIt __ftl_put_pad(OutIt s, ios_base& f, C fill, const C* o, unsigned long n,
                                                    unsigned long at) {
  long w = f.width(), adj = f.flags() & ios_base::adjustfield;
  f.width(0);
  unsigned long pad = w > (long)n ? (unsigned long)w - n : 0;
  if (!pad) return __ftl_put_chars(s, o, n);
  at = adj == ios_base::left ? n : adj == ios_base::internal ? at : 0;
  s = __ftl_put_chars(s, o, at);
  C b[32];
  for (unsigned long i = 0; i < 32 && i < pad; i++) b[i] = fill;
  for (unsigned long k; pad; pad -= k) k = pad < 32 ? pad : 32, s = __ftl_put_chars(s, b, k);
  return __ftl_put_chars(s, o + at, n - at);
}
template <class C, class OutIt> OutIt __ftl_put_num(OutIt s, ios_base& f, C fill, const char* b, int n, bool flt) {
  locale l = f.getloc();
  const numpunct<C>& np = use_facet<numpunct<C>>(l);
  string g = np.grouping();
  int i = 0;
  C w[64];
  if (g.empty() && n <= 64) {
    for (; i < n; i++) w[i] = b[i] == '.' && flt ? np.decimal_point() : (C)b[i];
    i = b[0] == '+' || b[0] == '-';
    return __ftl_put_pad(s, f, fill, w, n, i || n < 2 || b[0] != '0' || (b[1] | 32) != 'x' ? i : 2);
  }
  basic_string<C> o;
  if (i < n && (b[i] == '+' || b[i] == '-')) o += (C)b[i++];
  bool hex = n - i >= 2 && b[i] == '0' && (b[i + 1] == 'x' || b[i + 1] == 'X');
  if (hex) o += (C)b[i], o += (C)b[i + 1], i += 2;
  unsigned long at = hex && o.size() == 3 ? 1 : o.size();
  if (!flt && n - i > 1 && b[i] == '0' && (f.flags() & (ios_base::basefield | ios_base::showbase)) == (ios_base::oct | ios_base::showbase))
    o += (C)b[i++];
  int d = i;
  while (d < n && (unsigned(b[d] - '0') < 10 || ((hex || !flt) && unsigned((b[d] | 32) - 'a') < 6))) d++;
  if (!g.empty() && (signed char)g[0] > 0 && (signed char)g[0] < 127) {
    basic_string<C> r;
    unsigned long gi = 0;
    int cnt = 0, gs = (signed char)g[0];
    for (int k = d - 1; k >= i; k--, cnt++) {
      if (gs > 0 && gs < 127 && cnt == gs) {
        r += np.thousands_sep(), cnt = 0;
        if (gi + 1 < g.size()) gs = (signed char)g[++gi];
      }
      r += (C)b[k];
    }
    o.append(r.rbegin(), r.rend());
  } else {
    for (int k = i; k < d; k++) o += (C)b[k];
  }
  for (int k = d; k < n; k++) o += b[k] == '.' && flt ? np.decimal_point() : (C)b[k];
  return __ftl_put_pad(s, f, fill, o.data(), o.size(), at);
}
template <class C, class OutIt, class T> OutIt __ftl_put_int(OutIt s, ios_base& f, C fill, T v) {
  int fl = f.flags(), base = fl & ios_base::basefield;
  bool sgn = is_signed_v<T> && base != ios_base::oct && base != ios_base::hex, neg = sgn && v < 0;
  char b[40];
  int n = __ftl_fmt_uint(b, neg ? 0UL - (unsigned long)v : (unsigned long)v, neg, sgn ? fl : fl & ~ios_base::showpos);
  return __ftl_put_num(s, f, fill, b, n, false);
}
template <class C, class OutIt, class T> OutIt __ftl_put_flt(OutIt s, ios_base& f, C fill, T v) {
  constexpr bool ld = is_same_v<T, long double>;
  char sb[64], *b = sb;
  int n = __ftl_od_fmt_float(b, sizeof sb, ld ? 0 : (double)v, ld ? v : 0, ld, f.flags(), f.precision());
  if (n >= (int)sizeof sb) {
    b = (char*)malloc((unsigned long)n + 1);
    __ftl_od_fmt_float(b, n + 1, ld ? 0 : (double)v, ld ? v : 0, ld, f.flags(), f.precision());
  }
  s = __ftl_put_num(s, f, fill, b, n, true);
  if (b != sb) free(b);
  return s;
}
template <class C, class OutIt = ostreambuf_iterator<C>> struct num_put : locale::facet {
  typedef C char_type;
  typedef OutIt iter_type;
  using __ftl_std_facet = conditional_t<__ftl_classic_iter<C, OutIt, ostreambuf_iterator<C>>, num_put, void>;
  static inline locale::id id;
  explicit num_put(unsigned long refs = 0) : locale::facet(refs) {
    if constexpr (is_same_v<OutIt, ostreambuf_iterator<char>>) __ftl_loc_put = __ftl_loc_put_impl;
  }
  OutIt put(OutIt s, ios_base& f, C fill, bool v) const { return do_put(s, f, fill, v); }
  OutIt put(OutIt s, ios_base& f, C fill, long v) const { return do_put(s, f, fill, v); }
  OutIt put(OutIt s, ios_base& f, C fill, long long v) const { return do_put(s, f, fill, v); }
  OutIt put(OutIt s, ios_base& f, C fill, unsigned long v) const { return do_put(s, f, fill, v); }
  OutIt put(OutIt s, ios_base& f, C fill, unsigned long long v) const { return do_put(s, f, fill, v); }
  OutIt put(OutIt s, ios_base& f, C fill, double v) const { return do_put(s, f, fill, v); }
  OutIt put(OutIt s, ios_base& f, C fill, long double v) const { return do_put(s, f, fill, v); }
  OutIt put(OutIt s, ios_base& f, C fill, const void* v) const { return do_put(s, f, fill, v); }

 protected:
  ~num_put() override {}
  virtual OutIt do_put(OutIt s, ios_base& f, C fill, bool v) const {
    if (!(f.flags() & ios_base::boolalpha)) return do_put(s, f, fill, (long)v);
    locale l = f.getloc();
    const numpunct<C>& np = use_facet<numpunct<C>>(l);
    basic_string<C> t = v ? np.truename() : np.falsename();
    return __ftl_put_pad(s, f, fill, t.data(), t.size(), 0);
  }
  virtual OutIt do_put(OutIt s, ios_base& f, C fill, long v) const { return __ftl_put_int(s, f, fill, v); }
  virtual OutIt do_put(OutIt s, ios_base& f, C fill, long long v) const { return __ftl_put_int(s, f, fill, v); }
  virtual OutIt do_put(OutIt s, ios_base& f, C fill, unsigned long v) const { return __ftl_put_int(s, f, fill, v); }
  virtual OutIt do_put(OutIt s, ios_base& f, C fill, unsigned long long v) const {
    return __ftl_put_int(s, f, fill, v);
  }
  virtual OutIt do_put(OutIt s, ios_base& f, C fill, double v) const { return __ftl_put_flt(s, f, fill, v); }
  virtual OutIt do_put(OutIt s, ios_base& f, C fill, long double v) const { return __ftl_put_flt(s, f, fill, v); }
  virtual OutIt do_put(OutIt s, ios_base& f, C fill, const void* v) const {
    char b[24];
    int n = v ? snprintf(b, sizeof b, "%#lx", (unsigned long)v) : (b[0] = '0', 1);
    return __ftl_put_num(s, f, fill, b, n, false);
  }
};
struct __ftl_num_scan {
  string a, g;
  unsigned char grp[64];
  int ng = 0, dc = 0;
  void group() {
    if (ng < 64) grp[ng++] = (unsigned char)dc;
    dc = 0;
  }
  bool grouping_ok(bool last) {
    if (g.empty() || !ng) return true;
    if (last) group();
    if (ng < 2) return true;
    unsigned long gi = 0;
    for (int k = ng - 1; k > 0; k--) {
      int gs = (signed char)g[gi];
      if (gs <= 0 || gs >= 127 || grp[k] != gs) return false;
      if (gi + 1 < g.size()) gi++;
    }
    int gs = (signed char)g[gi];
    return grp[0] > 0 && (gs <= 0 || gs >= 127 || grp[0] <= gs);
  }
};
inline int __ftl_num_atom(unsigned long c, int n) {
  static const char atoms[] = "0123456789abcdefABCDEFxX+-pPiInN";
  if (c - '0' < 10) return (int)(c - '0');
  if (c < '+') return -1;
  for (int i = 10; i < n; i++)
    if ((unsigned long)(unsigned char)atoms[i] == c) return i;
  return -1;
}
template <class C, class It> int __ftl_scan_int(It& in, It end, ios_base& f, ios_base::iostate& err, __ftl_num_scan& z) {
  int bf = f.flags() & ios_base::basefield;
  int base = bf == ios_base::oct ? 8 : bf == ios_base::hex ? 16 : bf == 0 ? 0 : 10;
  locale l = f.getloc();
  const numpunct<C>& np = use_facet<numpunct<C>>(l);
  z.g = np.grouping();
  if (!z.g.empty() && !((signed char)z.g[0] > 0 && (signed char)z.g[0] < 127)) z.g.clear();
  C sep = np.thousands_sep();
  int nd = 0, cb = base ? base : 10;
  bool px = false;
  for (; in != end; ++in) {
    C c = *in;
    if (!z.g.empty() && c == sep) {
      if (!z.dc) {
        z.a.clear();
        break;
      }
      z.group();
      continue;
    }
    int i = __ftl_num_atom((unsigned long)c, 26);
    if (i < 0) break;
    if (i >= 24) {
      if (!z.a.empty()) break;
      z.a += "+-"[i - 24];
      continue;
    }
    if (i >= 22) {
      if ((base == 16 || base == 0) && nd == 1 && z.a.back() == '0' && !px) {
        z.a += 'x', cb = 16, z.dc = 0, px = true;
        continue;
      }
      break;
    }
    int d = i < 16 ? i : i - 6;
    if (d >= cb) break;
    z.a += (char)c, nd++, z.dc++;
    if (nd == 1 && d == 0 && (base == 0 || base == 8)) cb = 8, z.dc = 0;
  }
  if (in == end) err |= ios_base::eofbit;
  return base;
}
template <class C, class It> bool __ftl_scan_flt(It& in, It end, ios_base& f, ios_base::iostate& err, __ftl_num_scan& z) {
  locale l = f.getloc();
  const numpunct<C>& np = use_facet<numpunct<C>>(l);
  z.g = np.grouping();
  if (!z.g.empty() && !((signed char)z.g[0] > 0 && (signed char)z.g[0] < 127)) z.g.clear();
  C sep = np.thousands_sep(), pt = np.decimal_point();
  bool units = true;
  bool ex = false, digits = false;
  for (; in != end; ++in) {
    C c = *in;
    if (c == sep && !z.g.empty()) {
      if (!units) break;
      if (!z.dc) {
        z.a.clear();
        break;
      }
      z.group();
      continue;
    }
    if (c == pt) {
      if (!units) break;
      units = false, z.a += '.';
      if (!z.g.empty()) z.group();
      continue;
    }
    int i = __ftl_num_atom((unsigned long)c, 26);
    if (i < 0) break;
    char x = "0123456789abcdefABCDEFxX+-"[i];
    if (i >= 10 && i < 24 && (x & ~32) != 'E') break;
    if (x == '-' || x == '+') {
      if (z.a.empty() || (z.a.back() & ~32) == 'E') {
        z.a += x;
        continue;
      }
      break;
    }
    if (x == 'e' || x == 'E') {
      if (ex || !digits) break;
      ex = true;
      if (units) {
        units = false;
        if (!z.g.empty()) z.group();
      }
    }
    z.a += x;
    if (i < 10) z.dc++, digits = true;
  }
  if (in == end) err |= ios_base::eofbit;
  return units;
}
template <class T> void __ftl_get_conv(const __ftl_num_scan& z, int base, ios_base::iostate& err, T& v) {
  const char* p = z.a.c_str();
  char* e = nullptr;
  errno = 0;
  if constexpr (is_floating_point_v<T>) {
    T r = is_same_v<T, float> ? strtof(p, &e) : is_same_v<T, double> ? strtod(p, &e) : strtold(p, &e);
    if (!*p || *e) r = 0, err |= ios_base::failbit;
    else if (r == numeric_limits<T>::infinity() || r == -numeric_limits<T>::infinity())
      r = r > 0 ? numeric_limits<T>::max() : -numeric_limits<T>::max(), err |= ios_base::failbit;
    v = r;
  } else if constexpr (is_signed_v<T>) {
    long long r = strtoll(p, &e, base);
    if (!*p || *e) v = 0, err |= ios_base::failbit;
    else if (errno == 34 || r < (long long)numeric_limits<T>::min() || r > (long long)numeric_limits<T>::max())
      v = r > 0 ? numeric_limits<T>::max() : numeric_limits<T>::min(), err |= ios_base::failbit;
    else v = (T)r;
  } else {
    bool neg = *p == '-';
    p += neg;
    unsigned long long r = strtoull(p, &e, base);
    if (!*p || *e) v = 0, err |= ios_base::failbit;
    else if (errno == 34 || r > (unsigned long long)numeric_limits<T>::max())
      v = numeric_limits<T>::max(), err |= ios_base::failbit;
    else v = neg ? (T)(0 - (T)r) : (T)r;
  }
}
template <class C, class InIt = istreambuf_iterator<C>> struct num_get : locale::facet {
  typedef C char_type;
  typedef InIt iter_type;
  using __ftl_std_facet = conditional_t<__ftl_classic_iter<C, InIt, istreambuf_iterator<C>>, num_get, void>;
  static inline locale::id id;
  explicit num_get(unsigned long refs = 0) : locale::facet(refs) {
    if constexpr (is_same_v<InIt, istreambuf_iterator<char>>) __ftl_loc_get = __ftl_loc_get_impl;
  }
  InIt get(InIt in, InIt end, ios_base& f, ios_base::iostate& err, bool& v) const { return do_get(in, end, f, err, v); }
  InIt get(InIt in, InIt end, ios_base& f, ios_base::iostate& err, long& v) const { return do_get(in, end, f, err, v); }
  InIt get(InIt in, InIt end, ios_base& f, ios_base::iostate& err, long long& v) const {
    return do_get(in, end, f, err, v);
  }
  InIt get(InIt in, InIt end, ios_base& f, ios_base::iostate& err, unsigned short& v) const {
    return do_get(in, end, f, err, v);
  }
  InIt get(InIt in, InIt end, ios_base& f, ios_base::iostate& err, unsigned int& v) const {
    return do_get(in, end, f, err, v);
  }
  InIt get(InIt in, InIt end, ios_base& f, ios_base::iostate& err, unsigned long& v) const {
    return do_get(in, end, f, err, v);
  }
  InIt get(InIt in, InIt end, ios_base& f, ios_base::iostate& err, unsigned long long& v) const {
    return do_get(in, end, f, err, v);
  }
  InIt get(InIt in, InIt end, ios_base& f, ios_base::iostate& err, float& v) const { return do_get(in, end, f, err, v); }
  InIt get(InIt in, InIt end, ios_base& f, ios_base::iostate& err, double& v) const {
    return do_get(in, end, f, err, v);
  }
  InIt get(InIt in, InIt end, ios_base& f, ios_base::iostate& err, long double& v) const {
    return do_get(in, end, f, err, v);
  }
  InIt get(InIt in, InIt end, ios_base& f, ios_base::iostate& err, void*& v) const { return do_get(in, end, f, err, v); }

 protected:
  ~num_get() override {}
  template <class T> InIt __int(InIt in, InIt end, ios_base& f, ios_base::iostate& err, T& v) const {
    __ftl_num_scan z;
    int base = __ftl_scan_int<C>(in, end, f, err, z);
    __ftl_get_conv(z, base, err, v);
    if (!z.grouping_ok(true)) err |= ios_base::failbit;
    return in;
  }
  template <class T> InIt __flt(InIt in, InIt end, ios_base& f, ios_base::iostate& err, T& v) const {
    __ftl_num_scan z;
    bool units = __ftl_scan_flt<C>(in, end, f, err, z);
    __ftl_get_conv(z, 10, err, v);
    if (!z.grouping_ok(units)) err |= ios_base::failbit;
    return in;
  }
  virtual InIt do_get(InIt in, InIt end, ios_base& f, ios_base::iostate& err, bool& v) const {
    if (!(f.flags() & ios_base::boolalpha)) {
      long lv = -1;
      in = do_get(in, end, f, err, lv);
      v = lv != 0;
      if (lv != 0 && lv != 1) err |= ios_base::failbit;
      return in;
    }
    locale l = f.getloc();
    const numpunct<C>& np = use_facet<numpunct<C>>(l);
    basic_string<C> t = np.truename(), fn = np.falsename();
    bool ot = true, of = true, eof = false;
    unsigned long i = 0;
    for (; ot && i < t.size() || of && i < fn.size(); ++i) {
      if (in == end) {
        eof = true;
        break;
      }
      C c = *in;
      const bool nt = ot && i < t.size() && t[i] == c, nf = of && i < fn.size() && fn[i] == c;
      if (!nt && !nf) break;
      ot = nt, of = nf, ++in;
    }
    bool is_t = ot && i == t.size(), is_f = of && i == fn.size();
    if (is_t && !is_f && i) v = true;
    else if (is_f && !is_t && i) v = false;
    else v = false, err |= ios_base::failbit;
    if (eof) err |= ios_base::eofbit;
    return in;
  }
  virtual InIt do_get(InIt in, InIt end, ios_base& f, ios_base::iostate& err, long& v) const {
    return __int(in, end, f, err, v);
  }
  virtual InIt do_get(InIt in, InIt end, ios_base& f, ios_base::iostate& err, long long& v) const {
    return __int(in, end, f, err, v);
  }
  virtual InIt do_get(InIt in, InIt end, ios_base& f, ios_base::iostate& err, unsigned short& v) const {
    return __int(in, end, f, err, v);
  }
  virtual InIt do_get(InIt in, InIt end, ios_base& f, ios_base::iostate& err, unsigned int& v) const {
    return __int(in, end, f, err, v);
  }
  virtual InIt do_get(InIt in, InIt end, ios_base& f, ios_base::iostate& err, unsigned long& v) const {
    return __int(in, end, f, err, v);
  }
  virtual InIt do_get(InIt in, InIt end, ios_base& f, ios_base::iostate& err, unsigned long long& v) const {
    return __int(in, end, f, err, v);
  }
  virtual InIt do_get(InIt in, InIt end, ios_base& f, ios_base::iostate& err, float& v) const {
    return __flt(in, end, f, err, v);
  }
  virtual InIt do_get(InIt in, InIt end, ios_base& f, ios_base::iostate& err, double& v) const {
    return __flt(in, end, f, err, v);
  }
  virtual InIt do_get(InIt in, InIt end, ios_base& f, ios_base::iostate& err, long double& v) const {
    return __flt(in, end, f, err, v);
  }
  virtual InIt do_get(InIt in, InIt end, ios_base& f, ios_base::iostate& err, void*& v) const {
    __ftl_num_scan z;
    int fl = f.flags();
    f.flags((fl & ~ios_base::basefield) | ios_base::hex);
    __ftl_scan_int<C>(in, end, f, err, z);
    f.flags(fl);
    unsigned long u = 0;
    __ftl_get_conv(z, 16, err, u);
    v = (void*)u;
    return in;
  }
};
inline ostream& __ftl_loc_put_impl(ostream& o, const void* v, int kind) {
  ostream::sentry k(o);
  if (!k) return o;
  try {
    const num_put<char>& np = use_facet<num_put<char>>(o.__loc);
    auto put = [&](auto x) { return np.put(ostreambuf_iterator<char>(o), o, o.fill(), x).failed(); };
    if (kind == 0 ? put(*(unsigned long*)v) : kind == 1 ? put(*(long*)v) : kind == 2 ? put(*(unsigned long long*)v)
        : kind == 3 ? put(*(long long*)v) : kind == 4 ? put(*(bool*)v) : kind == 5 ? put(*(double*)v)
        : kind == 6 ? put(*(long double*)v) : put(*(const void**)v))
      o.setstate(ios_base::badbit);
  } catch (...) {
    o.__caught();
  }
  return o;
}
template <class T> void __ftl_loc_get_as_long(const num_get<char>& g, istreambuf_iterator<char> in, istream& is,
                                              ios_base::iostate& err, T& v) {
  long l = 0;
  g.get(in, istreambuf_iterator<char>(), is, err, l);
  if (l < (long)numeric_limits<T>::min()) v = numeric_limits<T>::min(), err |= ios_base::failbit;
  else if (l > (long)numeric_limits<T>::max()) v = numeric_limits<T>::max(), err |= ios_base::failbit;
  else v = (T)l;
}
inline bool __ftl_loc_get_impl(istream& is, void* p, int kind) {
  ios_base::iostate err = 0;
  istreambuf_iterator<char> in(is), end;
  try {
    const num_get<char>& g = use_facet<num_get<char>>(is.getloc());
    switch (kind) {
      case 0: g.get(in, end, is, err, *(bool*)p); break;
      case 1: __ftl_loc_get_as_long(g, in, is, err, *(short*)p); break;
      case 2: g.get(in, end, is, err, *(unsigned short*)p); break;
      case 3: __ftl_loc_get_as_long(g, in, is, err, *(int*)p); break;
      case 4: g.get(in, end, is, err, *(unsigned*)p); break;
      case 5: g.get(in, end, is, err, *(long*)p); break;
      case 6: g.get(in, end, is, err, *(unsigned long*)p); break;
      case 7: g.get(in, end, is, err, *(long long*)p); break;
      case 8: g.get(in, end, is, err, *(unsigned long long*)p); break;
      case 9: g.get(in, end, is, err, *(float*)p); break;
      case 10: g.get(in, end, is, err, *(double*)p); break;
      case 11: g.get(in, end, is, err, *(long double*)p); break;
      default: g.get(in, end, is, err, *(void**)p); break;
    }
  } catch (...) {
    is.__caught();
    return true;
  }
  if (err) is.setstate(err);
  return true;
}
inline bool __ftl_loc_put_time_impl(ostream& os, const tm* t, const char* fmt);
template <class C, class OutIt = ostreambuf_iterator<C>> struct time_put : locale::facet {
  typedef C char_type;
  typedef OutIt iter_type;
  using __ftl_std_facet = conditional_t<__ftl_classic_iter<C, OutIt, ostreambuf_iterator<C>>, time_put, void>;
  static inline locale::id id;
  explicit time_put(unsigned long refs = 0) : locale::facet(refs) {
    if constexpr (is_same_v<OutIt, ostreambuf_iterator<char>>) __ftl_loc_put_time = __ftl_loc_put_time_impl;
  }
  OutIt put(OutIt out, ios_base& f, C fill, const tm* t, char format, char modifier = 0) const {
    return do_put(out, f, fill, t, format, modifier);
  }
  OutIt put(OutIt out, ios_base& f, C fill, const tm* t, const C* pb, const C* pe) const {
    for (; pb != pe; ++pb) {
      if (*pb != C('%')) {
        *out++ = *pb;
        continue;
      }
      if (pe - pb < 2) break;
      char m = 0, c = (char)*++pb;
      if ((c == 'E' || c == 'O') && pe - pb >= 2) m = c, c = (char)*++pb;
      out = do_put(out, f, fill, t, c, m);
    }
    return out;
  }

 protected:
  ~time_put() override {}
  virtual OutIt do_put(OutIt out, ios_base&, C, const tm* t, char format, char modifier) const {
    char fm[4] = {'%', modifier ? modifier : format, modifier ? format : '\0', '\0'};
    char buf[256];
    unsigned long n = strftime(buf, sizeof buf, fm, t);
    for (unsigned long i = 0; i < n; i++) *out++ = (C)(unsigned char)buf[i];
    return out;
  }
};
inline bool __ftl_loc_put_time_impl(ostream& os, const tm* t, const char* fmt) {
  using F = time_put<char>;
  if (!os.__loc.__find(F::id)) return false;
  ostream::sentry k(os);
  if (!k) return true;
  try {
    if (use_facet<F>(os.__loc).put(ostreambuf_iterator<char>(os), os, os.fill(), t, fmt, fmt + strlen(fmt)).failed())
      os.setstate(ios_base::badbit);
  } catch (...) {
    os.__caught();
  }
  return true;
}
struct time_base {
  enum dateorder { no_order, dmy, mdy, ymd, ydm };
};
//@section locale iomanip
inline constexpr const char* __ftl_time_names[] = {
    "Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sun", "Mon", "Tue", "Wed", "Thu",
    "Fri", "Sat", "January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
    "November", "December", "Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec",
    "AM", "PM"};
template <class C, class It> struct __ftl_tget {
  It& in;
  It end;
  ios_base::iostate& err;
  enum : int { got_year = 1, got_month = 2, got_day = 4, got_wday = 8, got_yday = 16, got_12h = 64, got_pm = 128 };
  int have = 0, cent = -1, yy = -1;
  bool icase = false;
  bool fail(int bits = ios_base::failbit) {
    err |= bits;
    return false;
  }
  void ws() {
    for (; in != end && (__ftl_ctype_of(*in) & ctype_base::space); ++in) {}
  }
  bool num(int& v, int lo, int hi, int digits, int* nd = nullptr) {
    if (in == end) return fail(ios_base::eofbit | ios_base::failbit);
    int n = 0, k = 0;
    for (; in != end && k < digits && unsigned(*in - C('0')) < 10; ++in, k++) n = n * 10 + int(*in - C('0'));
    if (!k || n < lo || n > hi) return fail();
    if (nd) *nd = k;
    v = n;
    return true;
  }
  bool name(int& v, int first, int count, int mod, bool any_case = false) {
    unsigned long alive = (1UL << count) - 1, i = 0;
    int best = -1;
    for (; in != end && alive; i++) {
      unsigned long next = 0;
      for (int k = 0; k < count; k++)
        if (alive >> k & 1) {
          const char* s = __ftl_time_names[first + k];
          long c = (long)*in;
          if (s[i] && (c == s[i] || ((icase || any_case) && __ftl_ascii_lower(c) == __ftl_ascii_lower((long)s[i])))) next |= 1UL << k;
        }
      if (!next) break;
      alive = next, ++in, best = -1;
      for (int k = 0; k < count; k++)
        if ((alive >> k & 1) && !__ftl_time_names[first + k][i + 1]) best = k;
    }
    if (best < 0) return fail(in == end ? ios_base::eofbit | ios_base::failbit : ios_base::failbit);
    v = best % mod;
    return true;
  }
  bool set(int ok, int bits) {
    if (ok) have |= bits;
    return ok;
  }
  bool year(tm* t, int digits) {
    int y, nd;
    if (!num(y, 0, 9999, digits ? digits : 4, &nd)) return false;
    t->tm_year = digits && nd <= 2 ? (y < 69 ? y + 100 : y) : y - 1900;
    if (digits == 2) yy = y;
    return century(t);
  }
  bool century(tm* t) {
    if (cent >= 0) t->tm_year = cent * 100 + (yy < 0 ? 0 : yy) - 1900;
    return set(1, got_year);
  }
  bool fmt(tm* t, const char* f) {
    for (; *f; f++)
      if (*f == ' ') ws();
      else if (*f != '%') {
        if (in == end || *in != C(*f)) return fail(in == end ? ios_base::eofbit | ios_base::failbit : ios_base::failbit);
        ++in;
      } else if (!one(t, *++f)) {
        return false;
      }
    return true;
  }
  bool one(tm* t, char c) {
    int v;
    switch (c) {
      case 'a': case 'A': return set(name(t->tm_wday, 0, 14, 7), got_wday);
      case 'b': case 'B': case 'h': return set(name(t->tm_mon, 14, 24, 12), got_month);
      case 'c': return fmt(t, "%a %b %d %H:%M:%S %Y");
      case 'C': return num(cent, 0, 99, 2) && century(t);
      case 'U': case 'W': return num(v, 0, 53, 2);
      case 'd': case 'e': ws(); return set(num(t->tm_mday, 1, 31, 2), got_day);
      case 'D': case 'x': return fmt(t, "%m/%d/%y");
      case 'H': have &= ~got_12h; return num(t->tm_hour, 0, 23, 2);
      case 'I': if (!num(v, 1, 12, 2)) return false; t->tm_hour = v % 12; return set(1, got_12h);
      case 'j': if (!num(v, 1, 366, 3)) return false; t->tm_yday = v - 1; return set(1, got_yday);
      case 'm': if (!num(v, 1, 12, 2)) return false; t->tm_mon = v - 1; return set(1, got_month);
      case 'M': return num(t->tm_min, 0, 59, 2);
      case 'n': case 't': ws(); return true;
      case 'p':
        if (!name(v, 38, 2, 2, true)) return false;
        have = v ? have | got_pm : have & ~got_pm;
        return true;
      case 'r': return fmt(t, "%I:%M:%S %p");
      case 'R': return fmt(t, "%H:%M");
      case 'S': return num(t->tm_sec, 0, 60, 2);
      case 'T': case 'X': return fmt(t, "%H:%M:%S");
      case 'w': return set(num(t->tm_wday, 0, 6, 1), got_wday);
      case 'y': return year(t, 2);
      case 'Y': return year(t, 0);
      case 1: return year(t, 4);
      case '%':
        if (in == end || *in != C('%')) return fail();
        ++in;
        return true;
      default: return fail();
    }
  }
  void finish(tm* t) {
    if ((have & (got_12h | got_pm)) == (got_12h | got_pm)) t->tm_hour += 12;
    constexpr int full_date = got_year | got_month | got_day;
    if ((have & full_date) != full_date) return;
    static const short before[12] = {0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334};
    long y = t->tm_year + 1900L;
    bool leap = (y % 4 == 0 && y % 100 != 0) || y % 400 == 0;
    int yd = before[t->tm_mon] + t->tm_mday - 1 + (leap && t->tm_mon > 1);
    if (!(have & got_yday)) t->tm_yday = yd;
    static const short shift[12] = {0, 3, 2, 5, 0, 3, 5, 1, 4, 6, 2, 4};
    long z = y - (t->tm_mon < 2);
    if (!(have & got_wday)) t->tm_wday = (int)(((z + z / 4 - z / 100 + z / 400 + shift[t->tm_mon] + t->tm_mday) % 7 + 7) % 7);
  }
  void pattern(tm* t, const C* fb, const C* fe) {
    icase = true;
    while (fb != fe && !(err & ios_base::failbit)) {
      if (__ftl_ctype_of(*fb) & ctype_base::space) {
        ws(), ++fb;
      } else if (*fb == C('%') && fe - fb >= 2) {
        char c = (char)*++fb;
        if ((c == 'E' || c == 'O') && fe - fb >= 2) c = (char)*++fb;
        one(t, c), ++fb;
      } else if (in == end) {
        err |= ios_base::eofbit | ios_base::failbit;
      } else if (__ftl_ascii_lower(*in) == __ftl_ascii_lower(*fb)) {
        ++in, ++fb;
      } else {
        err |= ios_base::failbit;
      }
    }
    finish(t);
    if (in == end) err |= ios_base::eofbit;
  }
};
struct __ftl_get_time {
  tm* t;
  const char* fmt;
};
inline __ftl_get_time get_time(tm* t, const char* fmt) { return __ftl_get_time{t, fmt}; }
inline istream& operator>>(istream& is, const __ftl_get_time& g) {
  if (is.fail()) return is;
  if (is.flags() & ios_base::skipws) is >> ws;
  istreambuf_iterator<char> in(is), end;
  ios_base::iostate err = ios_base::goodbit;
  __ftl_tget<char, istreambuf_iterator<char>>{in, end, err}.pattern(g.t, g.fmt, g.fmt + strlen(g.fmt));
  if (err) is.setstate(err);
  return is;
}
//@section locale
template <class C, class InIt = istreambuf_iterator<C>> struct time_get : locale::facet, time_base {
  typedef C char_type;
  typedef InIt iter_type;
  using __ftl_std_facet = conditional_t<__ftl_classic_iter<C, InIt, istreambuf_iterator<C>>, time_get, void>;
  static inline locale::id id;
  explicit time_get(unsigned long refs = 0) : locale::facet(refs) {}
  dateorder date_order() const { return do_date_order(); }
  InIt get_time(InIt in, InIt end, ios_base& f, ios_base::iostate& err, tm* t) const {
    return do_get_time(in, end, f, err, t);
  }
  InIt get_date(InIt in, InIt end, ios_base& f, ios_base::iostate& err, tm* t) const {
    return do_get_date(in, end, f, err, t);
  }
  InIt get_weekday(InIt in, InIt end, ios_base& f, ios_base::iostate& err, tm* t) const {
    return do_get_weekday(in, end, f, err, t);
  }
  InIt get_monthname(InIt in, InIt end, ios_base& f, ios_base::iostate& err, tm* t) const {
    return do_get_monthname(in, end, f, err, t);
  }
  InIt get_year(InIt in, InIt end, ios_base& f, ios_base::iostate& err, tm* t) const {
    return do_get_year(in, end, f, err, t);
  }
  InIt get(InIt in, InIt end, ios_base& f, ios_base::iostate& err, tm* t, char format, char modifier = 0) const {
    return do_get(in, end, f, err, t, format, modifier);
  }
  InIt get(InIt in, InIt end, ios_base& f, ios_base::iostate& err, tm* t, const C* fb, const C* fe) const {
    __ftl_tget<C, InIt>{in, end, err}.pattern(t, fb, fe);
    return in;
  }

 protected:
  ~time_get() override {}
  InIt __run(InIt in, InIt end, ios_base::iostate& err, tm* t, char c) const {
    __ftl_tget<C, InIt> g{in, end, err};
    if (g.one(t, c)) g.finish(t);
    if (in == end) err |= ios_base::eofbit;
    return in;
  }
  virtual dateorder do_date_order() const { return no_order; }
  virtual InIt do_get_time(InIt in, InIt end, ios_base&, ios_base::iostate& err, tm* t) const {
    return __run(in, end, err, t, 'X');
  }
  virtual InIt do_get_date(InIt in, InIt end, ios_base&, ios_base::iostate& err, tm* t) const {
    return __run(in, end, err, t, 'x');
  }
  virtual InIt do_get_weekday(InIt in, InIt end, ios_base&, ios_base::iostate& err, tm* t) const {
    return __run(in, end, err, t, 'a');
  }
  virtual InIt do_get_monthname(InIt in, InIt end, ios_base&, ios_base::iostate& err, tm* t) const {
    return __run(in, end, err, t, 'b');
  }
  virtual InIt do_get_year(InIt in, InIt end, ios_base&, ios_base::iostate& err, tm* t) const {
    return __run(in, end, err, t, 1);
  }
  virtual InIt do_get(InIt in, InIt end, ios_base&, ios_base::iostate& err, tm* t, char format, char) const {
    return __run(in, end, err, t, format);
  }
};
struct messages_base {
  typedef int catalog;
};
template <class C> struct messages : locale::facet, messages_base {
  typedef C char_type;
  typedef basic_string<C> string_type;
  using __ftl_std_facet = conditional_t<__ftl_classic_char<C>, messages, void>;
  static inline locale::id id;
  explicit messages(unsigned long refs = 0) : locale::facet(refs) {}
  catalog open(const string& name, const locale& l) const { return do_open(name, l); }
  string_type get(catalog c, int set, int msgid, const string_type& dfault) const {
    return do_get(c, set, msgid, dfault);
  }
  void close(catalog c) const { do_close(c); }

 protected:
  ~messages() override {}
  virtual catalog do_open(const string&, const locale&) const { return -1; }
  virtual string_type do_get(catalog, int, int, const string_type& dfault) const { return dfault; }
  virtual void do_close(catalog) const {}
};
//@section source_location contracts
struct source_location {
  struct __impl {
    const char *_M_file_name, *_M_function_name;
    unsigned _M_line, _M_column;
  };
  const char* __file = "";
  const char* __func = "";
  unsigned __line = 0, __col = 0;
  static constexpr source_location current(const char* __f = __builtin_FILE(),
                                           const char* __fn = __builtin_PRETTY_FUNCTION(),
                                           unsigned __l = __builtin_LINE(), unsigned __c = __builtin_COLUMN()) noexcept {
    source_location __s;
    __s.__file = __f, __s.__func = __fn, __s.__line = __l, __s.__col = __c;
    return __s;
  }
  constexpr const char* file_name() const noexcept { return __file; }
  constexpr const char* function_name() const noexcept { return __func; }
  constexpr unsigned line() const noexcept { return __line; }
  constexpr unsigned column() const noexcept { return __col; }
};
//@section contracts
namespace contracts {
enum class assertion_kind : unsigned short { pre = 1, post = 2, assert = 3 };
enum class evaluation_semantic : unsigned short { ignore = 1, observe = 2, enforce = 3, quick_enforce = 4 };
enum class detection_mode : unsigned short { predicate_false = 1, evaluation_exception = 2 };
class contract_violation {
  const char* __text;
  source_location __at;
  int __bits;
 public:
  contract_violation(const char* t, source_location at, int bits) noexcept : __text(t), __at(at), __bits(bits) {}
  contract_violation(const contract_violation&) = delete;
  contract_violation& operator=(const contract_violation&) = delete;
  const char* comment() const noexcept { return __text; }
  detection_mode mode() const noexcept { return detection_mode(__bits >> 8); }
  assertion_kind kind() const noexcept { return assertion_kind(__bits & 15); }
  evaluation_semantic semantic() const noexcept { return evaluation_semantic(__bits >> 4 & 15); }
  bool is_terminating() const noexcept { return semantic() >= evaluation_semantic::enforce; }
  source_location location() const noexcept { return __at; }
};
void invoke_default_contract_violation_handler(const contract_violation& v) noexcept {
  static constexpr const char* kinds[] = {"", "pre", "post", "assert"};
  static constexpr const char* semantics[] = {"", "ignore", "observe", "enforce", "quick_enforce"};
  char line[24];
  __ftl_msg_put(line, ":", v.location().line(), 1);
  const char* what = nullptr;
  const char* type = v.mode() == detection_mode::evaluation_exception ? __ftl_exc_current(&what) : nullptr;
  __ftl_before_stderr();
  for (const char* s : {"contract violation in function ", v.location().function_name(), " at ", v.location().file_name(),
                        (const char*)line, ": ", v.comment(), "\n[assertion_kind: ", kinds[int(v.kind())], ", semantic: ",
                        semantics[int(v.semantic())], ", mode: ", type ? "evaluation_exception" : "predicate_false",
                        type ? ": threw an instance of '" : "", type ? type : "", type ? "'" : "", what ? ", what: " : "",
                        what ? what : "", ", terminating: ", v.is_terminating() ? "yes" : "no", "]\n"})
    __ftl_err_puts(s);
}
}
void handle_contract_violation(const contracts::contract_violation& v) {
  contracts::invoke_default_contract_violation_handler(v);
}
[[ftl::hooks(rt_contract_violation = __ftl_contract_violation, rt_contract_stop = __ftl_contract_stop)]];
[[gnu::cold, gnu::noinline]] void __ftl_contract_violation(const char* text, const char* file, const char* func, int line,
                                                           int col, int bits) {
  contracts::contract_violation v(text, source_location::current(file, func, line, col), bits);
  handle_contract_violation(v);
}
[[gnu::cold, gnu::noinline, noreturn]] void __ftl_contract_stop() {
  terminate();
  abort();
}
//@section stacktrace
class stacktrace_entry {
public:
  using native_handle_type = unsigned long;
  constexpr stacktrace_entry() noexcept = default;
  constexpr native_handle_type native_handle() const noexcept { return 0; }
  constexpr explicit operator bool() const noexcept { return false; }
  string description() const { return string(); }
  string source_file() const { return string(); }
  unsigned long source_line() const { return 0; }
  friend constexpr bool operator==(const stacktrace_entry&, const stacktrace_entry&) noexcept { return true; }
  friend constexpr strong_ordering operator<=>(const stacktrace_entry&, const stacktrace_entry&) noexcept {
    return strong_ordering::equal;
  }
};
template <class A> class basic_stacktrace {
public:
  using value_type = stacktrace_entry;
  using const_reference = const stacktrace_entry&;
  using reference = stacktrace_entry&;
  using const_iterator = const stacktrace_entry*;
  using iterator = const_iterator;
  using size_type = unsigned long;
  using difference_type = long;
  using allocator_type = A;
  basic_stacktrace() noexcept = default;
  explicit basic_stacktrace(const A&) noexcept {}
  static basic_stacktrace current(const A& = A()) noexcept { return basic_stacktrace(); }
  static basic_stacktrace current(size_type, const A& = A()) noexcept { return basic_stacktrace(); }
  static basic_stacktrace current(size_type, size_type, const A& = A()) noexcept { return basic_stacktrace(); }
  allocator_type get_allocator() const noexcept { return A(); }
  const_iterator begin() const noexcept { return nullptr; }
  const_iterator end() const noexcept { return nullptr; }
  const_iterator cbegin() const noexcept { return nullptr; }
  const_iterator cend() const noexcept { return nullptr; }
  bool empty() const noexcept { return true; }
  size_type size() const noexcept { return 0; }
  size_type max_size() const noexcept { return 0; }
  const_reference operator[](size_type) const { __builtin_trap(); }
  const_reference at(size_type) const { throw out_of_range("basic_stacktrace::at"); }
  friend bool operator==(const basic_stacktrace&, const basic_stacktrace&) noexcept { return true; }
  friend strong_ordering operator<=>(const basic_stacktrace&, const basic_stacktrace&) noexcept {
    return strong_ordering::equal;
  }
  void swap(basic_stacktrace&) noexcept {}
};
using stacktrace = basic_stacktrace<allocator<stacktrace_entry>>;
inline string to_string(const stacktrace_entry&) { return string(); }
template <class A> string to_string(const basic_stacktrace<A>&) { return "<stack trace not available>"; }
inline ostream& operator<<(ostream& os, const stacktrace_entry& e) { return os << to_string(e); }
template <class A> ostream& operator<<(ostream& os, const basic_stacktrace<A>& s) { return os << to_string(s); }
template <class A> void swap(basic_stacktrace<A>& a, basic_stacktrace<A>& b) noexcept { a.swap(b); }

//@section new memory
#if defined(__aarch64__)
inline constexpr unsigned long hardware_destructive_interference_size = 256;
#else
inline constexpr unsigned long hardware_destructive_interference_size = 64;
#endif
inline constexpr unsigned long hardware_constructive_interference_size = 64;
