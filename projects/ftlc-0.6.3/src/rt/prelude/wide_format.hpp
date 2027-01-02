// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

//@section &wfmt format print
inline string __ftl_fmt_narrow(const wchar_t* p, unsigned long n) {
  string r;
  unsigned long from = 0;
  for (unsigned long i = 0; i < n; ++i) {
    unsigned c = (unsigned)p[i];
    if (c < 0xD800 || !(c < 0xE000 || c > 0x10FFFF || (c == 0xFFFD && i + 1 < n && (unsigned)p[i + 1] - 0xFE00 < 16)))
      continue;
    wchar_t t[9] = {(wchar_t)0xFFFD};
    for (int k = 1; k < 9; ++k) t[k] = (wchar_t)(0xFE00 + (c >> (32 - 4 * k) & 15));
    r += __ftl_wnarrow(p + from, i - from) + __ftl_wnarrow(t, 9);
    from = i + 1;
  }
  return from ? r + __ftl_wnarrow(p + from, n - from) : __ftl_wnarrow(p, n);
}
inline wstring __ftl_fmt_widen(const string& s, bool dbg = false) {
  wstring w = __ftl_widen<wchar_t>(s.data(), s.size()), r;
  if (w.find((wchar_t)0xFFFD) == wstring::npos) return w;
  for (unsigned long i = 0, n = w.size(); i < n; ++i) {
    unsigned v = 0, k = 0;
    if ((unsigned)w[i] == 0xFFFD)
      for (; k < 8 && i + k + 1 < n && (unsigned)w[i + k + 1] - 0xFE00 < 16; ++k)
        v = v << 4 | ((unsigned)w[i + k + 1] & 15);
    if (k == 8) i += 8;
    else v = (unsigned)w[i];
    if (k == 8 && dbg && v != 0xFFFD) {
      char b[16];
      r += __ftl_widen<wchar_t>(b, (unsigned long)snprintf(b, 16, "\\x{%x}", v));
    } else r += (wchar_t)v;
  }
  return r;
}
struct __ftl_fmt_witer {
  using difference_type = long;
  wstring* s;
  __ftl_fmt_witer& operator*() { return *this; }
  __ftl_fmt_witer& operator++() { return *this; }
  __ftl_fmt_witer operator++(int) { return *this; }
  __ftl_fmt_witer& operator=(wchar_t c) {
    s->push_back(c);
    return *this;
  }
};
using wformat_parse_context = basic_format_parse_context<wchar_t>;
using wformat_context = basic_format_context<__ftl_fmt_witer, wchar_t>;
using wformat_args = basic_format_args<wformat_context>;
template <class... A> using wformat_string = basic_format_string<wchar_t, type_identity_t<A>...>;
template <> struct basic_format_context<__ftl_fmt_witer, wchar_t> {
  using iterator = __ftl_fmt_witer;
  using char_type = wchar_t;
  template <class T> using formatter_type = formatter<T, wchar_t>;
  wstring* __s;
  const basic_format_arg<basic_format_context>* __a = nullptr;
  long __n = 0;
  __ftl_fmt_witer out() { return __ftl_fmt_witer{__s}; }
  void advance_to(__ftl_fmt_witer) {}
  basic_format_arg<basic_format_context> arg(unsigned long i) const noexcept {
    return i < (unsigned long)__n ? __a[i] : basic_format_arg<basic_format_context>();
  }
};
template <class O> O __ftl_fmt_put(O o, const wstring& s) {
  if constexpr (is_same_v<O, __ftl_fmt_witer>) o.s->append(s);
  else
    for (wchar_t c : s) *o = c, ++o;
  return o;
}
template <class O> format_to_n_result<O> __ftl_fmt_put_n(O o, long n, const wstring& s) {
#ifdef __FTL_STRICT_STD
  if (n < 0) n = 0x7fffffffffffffffL;
#endif
  long size = (long)s.size(), k = size < n ? size : n < 0 ? 0 : n;
  for (long i = 0; i < k; ++i) *o = s[i], ++o;
  return format_to_n_result<O>{static_cast<O&&>(o), size};
}

template <class T> concept __ftl_fmt_wchar = is_same_v<T, wchar_t> || is_same_v<T, char>;
template <class T> using __ftl_fmt_wnt =
    conditional_t<__ftl_fmt_wchar<T>, char, conditional_t<__ftl_fmt_wtext<T>, string, T>>;
template <class T> string __ftl_fmt_wone(const T& v, const __ftl_fmt_spec& s) {
  string t;
  if constexpr (__ftl_fmt_wchar<T>) {
    wchar_t c = is_same_v<T, char> ? (wchar_t)(unsigned char)v : (wchar_t)v;
    if (s.type && s.type != 'c' && s.type != '?') return __ftl_fmt_run_int((long)(unsigned)c, 1, s);
    t = __ftl_fmt_narrow(&c, 1);
  } else if constexpr (requires { v.data(); }) t = __ftl_fmt_narrow(v.data(), v.size());
  else t = __ftl_fmt_narrow(&v[0], char_traits<wchar_t>::length(&v[0]));
  if (s.type == '?') {
    wstring q = __ftl_fmt_widen(__ftl_fmt_quoted(t, __ftl_fmt_wchar<T> ? '\'' : '"'), true);
    t = __ftl_wnarrow(q.data(), q.size());
  }
  return __ftl_fmt_run_str(t.data(), (long)t.size(), s);
}
template <class T> string __ftl_fmt_wcode(T v, const __ftl_fmt_spec& s) {
  if ((T)(wchar_t)v != v || (v < 0) != ((wchar_t)v < 0))
    throw format_error("format error: integer not representable as character");
  return __ftl_fmt_wone((wchar_t)v, s);
}
template <class R> string __ftl_fmt_wchars(R& r, int t) {
  wstring s;
  for (auto i = r.begin(); i != r.end(); ++i) s += *i;
  return __ftl_fmt_wone(s, __ftl_fmt_spec{.type = t == '?' ? '?' : 0});
}
struct __ftl_fmt_wspec {
  string __t;
  format_parse_context __n;
  wformat_parse_context& __w;
  __ftl_fmt_wspec(wformat_parse_context& w)
      : __t(__ftl_fmt_narrow(w.begin(), (unsigned long)(w.end() - w.begin()))),
        __n(__t.data(), __t.data() + __t.size()),
        __w(w) {
    __n.__nargs = w.__nargs, __n.__next = w.__next, __n.__manual = w.__manual;
  }
  const wchar_t* at(const char* p) const { return __w.begin() + __ftl_fmt_widen(string(__t.data(), p)).size(); }
  const wchar_t* end(const char* p) {
    __w.__next = __n.__next, __w.__manual = __n.__manual;
    return at(p);
  }
};
template <class T> concept __ftl_fmt_wstd =
    __ftl_fmt_wchar<T> || __ftl_fmt_wtext<T> || __ftl_fmt_i128<T> || __ftl_fmt_cmpd<T> || requires(const T& v) {
      v.__ftl_fmt_text();
    } || (__ftl_fmt_builtin<T> && !__ftl_fmt_text<T> && !is_same_v<remove_cv_t<remove_pointer_t<decay_t<T>>>, char>);
template <__ftl_fmt_wstd T> const wchar_t* __ftl_fmt_wparse(formatter<T, wchar_t>& f, wformat_parse_context& pc) {
  __ftl_fmt_wspec s(pc);
  formatter<__ftl_fmt_wnt<T>, char> n;
  const wchar_t* e = s.end(n.parse(s.__n));
  f.__s = n.__s, f.__cb = pc.begin(), f.__ce = e;
  return e;
}
template <class T, class FC> auto __ftl_fmt_wformat(const formatter<T, wchar_t>& f, const T& v, FC& fc) {
  string b;
  constexpr bool code = is_integral_v<T> && !is_same_v<T, bool> && !__ftl_fmt_i128<T>;
  if constexpr (__ftl_fmt_wchar<T> || __ftl_fmt_wtext<T>) b = __ftl_fmt_wone(v, f.__s);
  else if (code && f.__s.type == 'c') {
    if constexpr (code) b = __ftl_fmt_wcode(v, f.__s);
  } else {
    string t = __ftl_fmt_narrow(f.__cb, (unsigned long)(f.__ce - f.__cb));
    formatter<T, char> n;
    format_parse_context pc(t.data(), t.data() + t.size());
    n.parse(pc);
    n.__s.__wa = n.__s.__pa = -1, n.__s.width = f.__s.width, n.__s.prec = f.__s.prec;
    if constexpr (__ftl_fmt_cmpd<T>) {
      b = __ftl_fmt_compound<wchar_t>(v, n.__rn, n.__rt, n.__ub, n.__ue);
      b = __ftl_fmt_run_str(b.data(), (long)b.size(), n.__s);
    } else {
      format_context c{&b};
      n.format(v, c);
    }
  }
  return __ftl_fmt_put(fc.out(), __ftl_fmt_widen(b));
}
template <class T, class F> void __ftl_fmt_wrun(F& f, const T& v, wformat_context& fc) {
  if constexpr (requires { f.format(v, fc); }) f.format(v, fc);
  else f.format(const_cast<T&>(v), fc);
}
inline void __ftl_fmt_wend(const wformat_parse_context& pc, const wchar_t* p) {
  if (p != pc.end() && *p != L'}') throw format_error("format error: failed to parse format-spec");
}
template <class E> string __ftl_fmt_welem(const E& x, const char* ub, const char* ue) {
  wstring s = (ub ? __ftl_fmt_widen(string(ub, ue)) : wstring()) + L'}', o;
  wformat_parse_context pc(s.data(), s.data() + s.size());
  wformat_context fc{&o};
  formatter<E, wchar_t> f;
  __ftl_fmt_wend(pc, f.parse(pc));
  if constexpr (requires { f.set_debug_format(); })
    if (!ub) f.set_debug_format();
  __ftl_fmt_wrun(f, x, fc);
  return __ftl_fmt_narrow(o.data(), o.size());
}
template <class T> struct __ftl_fmt_tupf<T, wchar_t> : __ftl_fmt_gate<T, wchar_t> {
  using __ftl_primary_of = T;
  __ftl_fmt_spec __s;
  wstring_view __d[3] = {L", ", L"(", L")"};
  constexpr void set_separator(wstring_view s) noexcept { __d[0] = s; }
  constexpr void set_brackets(wstring_view o, wstring_view c) noexcept { __d[1] = o, __d[2] = c; }
  constexpr const wchar_t* parse(wformat_parse_context& pc) {
    __ftl_fmt_wspec s(pc);
    bool n = false;
    int t = 0;
    const char* r = __ftl_fmt_tparse(s.__n.begin(), s.__n.end(), __s, n, t);
    if (t == 'm') __d[0] = L": ";
    if (n || t == 'm') __d[1] = __d[2] = L"";
    return s.end(r);
  }
  template <class FC> decltype(declval<FC&>().out()) format(const T& v, FC& fc) const {
    string d[3];
    for (int i = 0; i < 3; ++i) d[i] = __ftl_fmt_narrow(__d[i].data(), __d[i].size());
    string b = d[1];
    [&]<unsigned long... I>(index_sequence<I...>) {
      ((b += (I ? d[0] : string()) + __ftl_fmt_elem<wchar_t>(__builtin_ftl_field<I>(v))), ...);
    }(make_index_sequence<tuple_size_v<T>>{});
    b += d[2];
    return __ftl_fmt_put(fc.out(), __ftl_fmt_widen(__ftl_fmt_run_str(b.data(), (long)b.size(), __s)));
  }
};
template <class T> requires is_same_v<remove_cvref_t<T>, T> class range_formatter<T, wchar_t> {
  formatter<T, wchar_t> __u;
  wstring_view __sep = L", ", __open = L"[", __close = L"]";
  __ftl_fmt_spec __s;
  bool __n = false;
  int __t = 0;

 public:
  constexpr void set_separator(wstring_view s) noexcept { __sep = s; }
  constexpr void set_brackets(wstring_view o, wstring_view c) noexcept { __open = o, __close = c; }
  constexpr formatter<T, wchar_t>& underlying() noexcept { return __u; }
  constexpr const formatter<T, wchar_t>& underlying() const noexcept { return __u; }
  constexpr const wchar_t* parse(wformat_parse_context& pc) {
    __ftl_fmt_wspec s(pc);
    const char *ub = nullptr, *ue = nullptr, *q = __ftl_fmt_rparse(s.__n.begin(), s.__n.end(), __s, __n, __t, ub, ue);
    if (__t == 'm') set_brackets(L"{", L"}");
    const wchar_t* e = s.at(q);
    wformat_parse_context up(ub ? s.at(ub) : e, ub ? s.at(ue) : e);
    up.__nargs = pc.__nargs, up.__next = pc.__next, up.__manual = pc.__manual;
    __ftl_fmt_wend(up, __u.parse(up));
    pc.__next = up.__next, pc.__manual = up.__manual;
    if constexpr (requires { __u.set_debug_format(); })
      if (!ub && __t != 's' && __t != '?') __u.set_debug_format();
    return e;
  }
  template <class R, class FC> decltype(declval<FC&>().out()) format(R&& r, FC& fc) const {
    wstring w;
    string b;
    if constexpr (is_same_v<T, wchar_t>)
      if (__t == 's' || __t == '?') {
        b = __ftl_fmt_wchars(r, __t);
        return __ftl_fmt_put(fc.out(), __ftl_fmt_widen(__ftl_fmt_run_str(b.data(), (long)b.size(), __s)));
      }
    wformat_context f{&w};
    if constexpr (requires { fc.__a; }) f.__a = fc.__a, f.__n = fc.__n;
    if (!__n) w += __open;
    bool first = true;
    for (auto&& e : r) {
      if (!first) w += __sep;
      first = false;
      __u.format(e, f);
    }
    if (!__n) w += __close;
    b = __ftl_fmt_narrow(w.data(), w.size());
    return __ftl_fmt_put(fc.out(), __ftl_fmt_widen(__ftl_fmt_run_str(b.data(), (long)b.size(), __s)));
  }
};

struct __ftl_fmt_wprobe {
  wstring* __s;
  __ftl_fmt_witer out() { return __ftl_fmt_witer{__s}; }
  void advance_to(__ftl_fmt_witer) {}
};
template <class T> constexpr bool __ftl_fmt_wok() {
  using U = remove_cvref_t<T>;
  if constexpr (__ftl_fmt_own<U, wchar_t>)
    return requires(formatter<U, wchar_t> f, const formatter<U, wchar_t> cf, remove_reference_t<T>& v,
                    __ftl_fmt_wprobe& fc, wformat_parse_context& pc) {
      f.parse(pc);
      cf.format(v, fc);
    };
  else if constexpr (__ftl_fmt_cmpd<U> && !__ftl_fmt_wtext<U>)
    return __ftl_fmt_elems_ok<remove_reference_t<T>, wchar_t>();
  else return __ftl_fmt_wstd<U>;
}

template <class T> concept __ftl_fmt_wable =
    requires(formatter<remove_const_t<T>, wchar_t>& f, wformat_parse_context& pc) { f.parse(pc); };
using __ftl_fmt_warg = basic_format_arg<wformat_context>;
template <class T> void __ftl_fmt_whandle(const void* p, wformat_parse_context& pc, wformat_context& fc) {
  formatter<T, wchar_t> f;
  pc.advance_to(f.parse(pc));
  __ftl_fmt_wend(pc, pc.begin());
  __ftl_fmt_wrun(f, *(const T*)p, fc);
}
template <class T> __ftl_fmt_warg __ftl_fmt_mk_warg(const T& v) {
  __ftl_fmt_warg a;
  if constexpr (__ftl_fmt_wchar<T>) a.__t = 2, a.__i = is_same_v<T, char> ? (long long)(unsigned char)v : (long long)v;
  else if constexpr (is_pointer_v<T> && __ftl_fmt_wtext<T>) a.__t = 10, a.__p = v;
  else if constexpr (is_array_v<T>) a.__t = 10, a.__p = &v[0];
  else if constexpr (__ftl_fmt_wtext<T>) a.__t = 11, a.__p = v.data(), a.__n = v.size();
  else if constexpr ((is_arithmetic_v<T> || is_pointer_v<T> || is_null_pointer_v<T>) && !__ftl_fmt_i128<T>) {
    auto n = __ftl_fmt_barg<T>(&v);
    a.__t = n.__t, a.__i = n.__i, a.__u = n.__u, a.__d = n.__d, a.__p = n.__p;
  } else
    a.__t = 13, a.__n = __ftl_fmt_own<T, wchar_t>, a.__h.__p = &v,
    a.__h.__f = &__ftl_fmt_whandle<T>;
  return a;
}
template <unsigned long N> struct __ftl_fmt_wstore {
  __ftl_fmt_warg __a[N ? N : 1];
};
template <class O> struct basic_format_args<basic_format_context<O, wchar_t>> {
  const __ftl_fmt_warg* __a;
  long __n;
  template <unsigned long N> basic_format_args(const __ftl_fmt_wstore<N>& s) noexcept : __a(s.__a), __n((long)N) {}
  basic_format_arg<basic_format_context<O, wchar_t>> get(unsigned long i) const noexcept {
    if (i >= (unsigned long)__n) return {};
    if constexpr (is_same_v<O, __ftl_fmt_witer>) return __a[i];
    else {
      basic_format_arg<basic_format_context<O, wchar_t>> r;
      const __ftl_fmt_warg& a = __a[i];
      r.__t = a.__t, r.__i = a.__i, r.__u = a.__u, r.__d = a.__d, r.__p = a.__p, r.__n = a.__n;
      return r;
    }
  }
};
template <unsigned long N> basic_format_args(__ftl_fmt_wstore<N>) -> basic_format_args<wformat_context>;
template <class Ctx, __ftl_fmt_wable... A> requires is_same_v<typename Ctx::char_type, wchar_t>
__ftl_fmt_wstore<sizeof...(A)> make_format_args(A&... a) {
  return __ftl_fmt_wstore<sizeof...(A)>{{__ftl_fmt_mk_warg(a)...}};
}
template <__ftl_fmt_wable... A> __ftl_fmt_wstore<sizeof...(A)> make_wformat_args(A&... a) {
  return make_format_args<wformat_context>(a...);
}

inline void __ftl_fmt_wfield(string& o, const void* p, const char* spec, long n, __ftl_fmt_rt* rt) {
  ((const __ftl_fmt_warg*)p)->visit([&](const auto& v) {
    using T = remove_cvref_t<decltype(v)>;
    if constexpr (is_same_v<T, __ftl_fmt_warg::handle>) {
      wstring s = __ftl_fmt_widen(string(spec, spec + n)) + L'}', w;
      wformat_parse_context pc(s.data(), s.data() + s.size());
      wformat_context fc{&w};
      if (rt) {
        pc.__nargs = fc.__n = rt->a->__n, pc.__next = rt->next, pc.__manual = rt->manual;
        fc.__a = (const __ftl_fmt_warg*)rt->a->__a[0].p;
      }
      v.format(pc, fc);
      if (rt) rt->next = pc.__next, rt->manual = pc.__manual;
      o += __ftl_fmt_narrow(w.data(), w.size());
    } else if constexpr (__ftl_fmt_wtext<T>) {
      __ftl_fmt_check_type<conditional_t<is_same_v<T, wchar_t>, char, const char*>>(spec, n);
      __ftl_fmt_spec s;
      s.parse(spec, spec + n);
      o += __ftl_fmt_wone(v, s);
    } else if constexpr (!is_same_v<T, monostate>) {
      if constexpr (is_integral_v<T> && !is_same_v<T, bool>)
        if (n && spec[n - 1] == 'c') {
          __ftl_fmt_check_type<T>(spec, n);
          __ftl_fmt_spec s;
          s.parse(spec, spec + n);
          o += __ftl_fmt_wcode(v, s);
          return;
        }
      __ftl_fmt_arg_fn<T>(o, &v, spec, n, nullptr);
    }
  });
}
inline long __ftl_fmt_wint(const void* p) {
  const __ftl_fmt_warg& a = *(const __ftl_fmt_warg*)p;
  if (a.__t < 3 || a.__t > 6) return __ftl_fmt_arg_iv<void>(p);
  return a.__t == 4 || a.__t == 6 ? (long)a.__u : (long)a.__i;
}
inline wstring vformat(wstring_view fmt, const wformat_args& args) {
  vector<__ftl_fmt_arg> v;
  v.reserve((unsigned long)args.__n);
  for (long i = 0; i < args.__n; ++i)
    v.push_back(__ftl_fmt_arg{&args.__a[i], &__ftl_fmt_wfield, &__ftl_fmt_wint, nullptr,
                              args.__a[i].__t == 13 && args.__a[i].__n});
  format_args a{__ftl_fmt_store<0>()};
  a.__a = v.data(), a.__n = args.__n;
  return __ftl_fmt_widen(vformat(__ftl_fmt_narrow(fmt.data(), fmt.size()), a));
}
inline wstring vformat(const locale&, wstring_view fmt, const wformat_args& args) { return vformat(fmt, args); }
template <class O> O vformat_to(O o, wstring_view fmt, const wformat_args& args) {
  return __ftl_fmt_put(static_cast<O&&>(o), vformat(fmt, args));
}
template <class O> O vformat_to(O o, const locale&, wstring_view fmt, const wformat_args& args) {
  return vformat_to(static_cast<O&&>(o), fmt, args);
}
inline wstring_view __ftl_fmt_wsv(wstring_view s) { return s; }
template <class S> requires requires(const S& s) {
  { s.__s.data() } -> same_as<const wchar_t*>;
} wstring_view __ftl_fmt_wsv(const S& s) {
  return s.__s;
}
template <class S> concept __ftl_fmt_wlike = requires(const S& s) { __ftl_fmt_wsv(s); };
template <__ftl_fmt_wlike F, __ftl_fmt_wable... A> wstring __ftl_format_rt(const F& f, const A&... a) {
  return vformat(__ftl_fmt_wsv(f), make_wformat_args(a...));
}
template <__ftl_fmt_wlike F, __ftl_fmt_wable... A> wstring format(const F& f, const A&... a) {
  return __ftl_format_rt(f, a...);
}
template <__ftl_fmt_wlike F, __ftl_fmt_wable... A> wstring format(const locale&, const F& f, const A&... a) {
  return __ftl_format_rt(f, a...);
}
template <__ftl_fmt_wlike F, __ftl_fmt_wable... A> unsigned long formatted_size(const F& f, const A&... a) {
  return __ftl_format_rt(f, a...).size();
}
template <__ftl_fmt_wlike F, __ftl_fmt_wable... A>
unsigned long formatted_size(const locale&, const F& f, const A&... a) {
  return __ftl_format_rt(f, a...).size();
}
//@section &wfmt chrono
template <class T> concept __ftl_cal_text = requires(char* b, const T& v) { __ftl_cal_put(b, v); };
template <class S> struct __ftl_wbytes {
  using char_type = wchar_t;
  S& __is;
  char __b[4];
  int __i = 0, __n = 0;
  int peek() {
    if (__i == __n) {
      auto c = __is.peek();
      if (c == S::traits_type::eof()) return -1;
      wchar_t w = S::traits_type::to_char_type(c);
      string s = __ftl_wnarrow(&w, 1);
      __i = 0, __n = (int)s.size();
      __builtin_memcpy(__b, s.data(), s.size());
    }
    return (unsigned char)__b[__i];
  }
  int get() {
    int c = peek();
    if (c < 0 || ++__i == __n) __is.get();
    return c;
  }
  bool eof() const { return __is.eof(); }
  auto getloc() const { return __is.getloc(); }
};
namespace chrono {
template <class Tr, class R, class P>
basic_ostream<wchar_t, Tr>& operator<<(basic_ostream<wchar_t, Tr>& os, const duration<R, P>& d) {
  string t = duration<R, P>::__ftl_unit();
  if (os.width() != 0) {
    if constexpr (__ftl_dur_num<R>) t = __ftl_dur_text(d, os.flags(), os.precision());
    else return os << __ftl_dur_str(os, d);
  } else if constexpr (is_integral_v<R>) os << +d.__r;
  else os << d.__r;
  wstring w = __ftl_widen<wchar_t>(t.data(), t.size());
  return os << basic_string_view<wchar_t, Tr>(w.data(), w.size());
}
template <class Tr, __ftl_cal_text T>
basic_ostream<wchar_t, Tr>& operator<<(basic_ostream<wchar_t, Tr>& os, const T& v) {
  char b[160];
  wstring w = __ftl_widen<wchar_t>(b, (unsigned long)__ftl_cal_put(b, v));
  return os << basic_string_view<wchar_t, Tr>(w.data(), w.size());
}
template <class Tr, class D, class TZ>
basic_ostream<wchar_t, Tr>& operator<<(basic_ostream<wchar_t, Tr>& os, const zoned_time<D, TZ>& t) {
  string s = __ftl_tp_text(t.get_local_time()) + ' ' + t.get_info().abbrev;
  wstring w = __ftl_widen<wchar_t>(s.data(), s.size());
  return os << basic_string_view<wchar_t, Tr>(w.data(), w.size());
}
template <class Tr, class T, class S = basic_string<wchar_t, Tr>> requires requires(const __ftl_chrono_t& c, T& x) {
  __ftl_parse_store(c, 0L, x);
} basic_istream<wchar_t, Tr>& from_stream(basic_istream<wchar_t, Tr>& is, const wchar_t* f, T& x, S* abbrev = nullptr,
                                          minutes* offset = nullptr) {
  __ftl_wbytes<basic_istream<wchar_t, Tr>> b{is};
  string ab;
  if (!__ftl_chrono_read(b, __ftl_wnarrow(f, char_traits<wchar_t>::length(f)).c_str(), x, &ab, offset))
    is.setstate(ios_base::failbit);
  else if (abbrev) *abbrev = __ftl_widen<wchar_t>(ab.data(), ab.size()).c_str();
  return is;
}
template <class T, class S> struct __ftl_wparse_manip {
  S __f;
  T* __x;
  S* __abbrev;
  minutes* __off;
  template <class Tr>
  friend basic_istream<wchar_t, Tr>& operator>>(basic_istream<wchar_t, Tr>& is, const __ftl_wparse_manip& m) {
    from_stream(is, m.__f.c_str(), *m.__x, m.__abbrev, m.__off);
    return is;
  }
};
template <class T> auto parse(const wchar_t* f, T& x) {
  return __ftl_wparse_manip<T, wstring>{f, &x, nullptr, nullptr};
}
template <class T> auto parse(const wchar_t* f, T& x, minutes& off) {
  return __ftl_wparse_manip<T, wstring>{f, &x, nullptr, &off};
}
template <class T, class Tr, class A> auto parse(const wchar_t* f, T& x, basic_string<wchar_t, Tr, A>& abbrev) {
  return __ftl_wparse_manip<T, basic_string<wchar_t, Tr, A>>{f, &x, &abbrev, nullptr};
}
template <class T, class Tr, class A>
auto parse(const wchar_t* f, T& x, basic_string<wchar_t, Tr, A>& abbrev, minutes& off) {
  return __ftl_wparse_manip<T, basic_string<wchar_t, Tr, A>>{f, &x, &abbrev, &off};
}
template <class Tr, class A, class T, class... R> auto parse(const basic_string<wchar_t, Tr, A>& f, T& x, R&... r)
    -> decltype(parse(f.c_str(), x, r...)) {
  return parse(f.c_str(), x, r...);
}
}
