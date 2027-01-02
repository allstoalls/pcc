// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

//@section format print
[[ftl::hooks(lib_format_rt = __ftl_format_rt, lib_fmt_check = __ftl_fmt_check)]];
struct __ftl_fmt_spec {
  int fill = ' ', align = 0, sign = 0, alt = 0, zero = 0, width = 0, prec = -1, type = 0;
  int __sgn = 0, __bad = 0, __loc = 0;
  int __wa = -1, __pa = -1;
  const char* __num(const char* p, const char* e, int& v) {
    long n = 0;
    while (p != e && *p >= '0' && *p <= '9') {
      n = n * 10 + (*p++ - '0');
      if (n > 2147483647) __bad = 1, n = 0;
    }
    v = (int)n;
    return p;
  }
  const char* __wp(const char* p, const char* e, int& v, int& id) {
    if (p != e && *p == '{') {
      id = -2, v = 0;
      if (++p != e && *p != '}') p = __num(p, e, id);
      __bad |= p == e || *p != '}';
      if (p != e && *p == '}') ++p;
    } else p = __num(p, e, v);
    __bad |= p != e && (*p == '{' || (*p >= '0' && *p <= '9'));
    return p;
  }
  const char* parse(const char* b, const char* e) {
    const char* p = b;
    if (p == e || *p == '}') return p;
    int u = (unsigned char)*p, len = u < 0xc0 ? 1 : u < 0xe0 ? 2 : u < 0xf0 ? 3 : 4;
    if (e - p > len && (p[len] == '<' || p[len] == '>' || p[len] == '^')) {
      fill = len == 1 ? u : u & (0x7f >> len);
      for (int k = 1; k < len; ++k) fill = fill << 6 | (p[k] & 0x3f);
      align = p[len];
      p += len + 1;
    } else if (*p == '<' || *p == '>' || *p == '^') {
      align = *p;
      ++p;
    }
    if (p != e && (*p == '+' || *p == '-' || *p == ' ')) {
      sign = *p == '-' ? 0 : *p;
      __sgn = 1;
      ++p;
    }
    if (p != e && *p == '#') { alt = 1; ++p; }
    if (p != e && *p == '0') {
      zero = 1;
      ++p;
      __bad = p != e && *p == '0';
    }
    p = __wp(p, e, width, __wa);
    if (p != e && *p == '.') {
      ++p;
      __bad |= p == e || ((*p < '0' || *p > '9') && *p != '{');
      p = __wp(p, e, prec, __pa);
    }
    if (p != e && *p == 'L') __loc = 1, ++p;
    if (p != e && *p != '}') type = *p++;
    return p;
  }
};
template <class T, class C = char> struct formatter;
class format_error : public runtime_error {
 public:
  format_error(const string& w) : runtime_error(w) {}
  format_error(const char* w) : runtime_error(w) {}
};
template <class C> struct basic_format_parse_context {
  using char_type = C;
  using iterator = const C*;
  using const_iterator = const C*;
  const C* __b;
  const C* __e;
  long __nargs = 0, __next = 0;
  int __manual = -1;
  template <class V> requires requires(const V& v) { { v.data() } -> convertible_to<const C*>; v.size(); }
  constexpr explicit basic_format_parse_context(const V& s, long nargs = 0) noexcept
      : __b(s.data()), __e(s.data() + s.size()), __nargs(nargs) {}
  constexpr explicit basic_format_parse_context(const C* p, long nargs = 0) noexcept : __b(p), __e(p), __nargs(nargs) {
    while (*__e) ++__e;
  }
  constexpr basic_format_parse_context(const C* b, const C* e) noexcept : __b(b), __e(e) {}
  basic_format_parse_context(const basic_format_parse_context&) = delete;
  basic_format_parse_context& operator=(const basic_format_parse_context&) = delete;
  constexpr const C* begin() const noexcept { return __b; }
  constexpr const C* end() const noexcept { return __e; }
  constexpr void advance_to(const C* p) { __b = p; }
  constexpr long next_arg_id() {
    if (__manual == 1) throw format_error("format error: conflicting indexing style in format string");
    __manual = 0;
    return __next++;
  }
  constexpr void check_arg_id(long id) {
    if (__manual == 0) throw format_error("format error: conflicting indexing style in format string");
    __manual = 1;
    (void)id;
  }
};
template <class V> basic_format_parse_context(const V&, long = 0)
    -> basic_format_parse_context<remove_cvref_t<decltype(*declval<const V&>().data())>>;
using format_parse_context = basic_format_parse_context<char>;
struct __ftl_fmt_iter {
  using difference_type = long;
  string* s;
  __ftl_fmt_iter& operator*() { return *this; }
  __ftl_fmt_iter& operator++() { return *this; }
  __ftl_fmt_iter operator++(int) { return *this; }
  __ftl_fmt_iter& operator=(char c) {
    s->push_back(c);
    return *this;
  }
};
template <class Ctx> class basic_format_arg {
 public:
  class handle {
   public:
    const void* __p;
    void (*__f)(const void*, basic_format_parse_context<typename Ctx::char_type>&, Ctx&);
    void format(basic_format_parse_context<typename Ctx::char_type>& pc, Ctx& fc) const { __f(__p, pc, fc); }
  };
  int __t = 0;
  long long __i = 0;
  unsigned long long __u = 0;
  long double __d = 0;
  const void* __p = nullptr;
  unsigned long __n = 0;
  handle __h{};
  basic_format_arg() noexcept {}
  explicit operator bool() const noexcept { return __t != 0; }
  template <class V> decltype(auto) visit(V&& v) const {
    switch (__t) {
      case 1: return v((bool)__i);
      case 2: return v((typename Ctx::char_type)__i);
      case 3: return v((int)__i);
      case 4: return v((unsigned)__u);
      case 5: return v((long long)__i);
      case 6: return v((unsigned long long)__u);
      case 7: return v((float)__d);
      case 8: return v((double)__d);
      case 9: return v((long double)__d);
      case 10: return v((const typename Ctx::char_type*)__p);
      case 11: return v(basic_string_view<typename Ctx::char_type>((const typename Ctx::char_type*)__p, __n));
      case 12: return v(__p);
      case 13: return v(__h);
      default: return v(monostate{});
    }
  }
};
template <class V, class Ctx> decltype(auto) visit_format_arg(V&& vis, basic_format_arg<Ctx> a) { return a.visit((V&&)vis); }
template <class Out, class C> struct basic_format_context {
  using iterator = Out;
  using char_type = C;
  template <class T> using formatter_type = formatter<T, C>;
  Out __o;
  Out out() { return __o; }
  void advance_to(Out o) { __o = o; }
  basic_format_arg<basic_format_context> arg(unsigned long) const noexcept { return {}; }
};
template <class Ctx> struct basic_format_args;
template <> struct basic_format_context<__ftl_fmt_iter, char> {
  using iterator = __ftl_fmt_iter;
  using char_type = char;
  template <class T> using formatter_type = formatter<T, char>;
  string* __s;
  const basic_format_args<basic_format_context>* __args = nullptr;
  __ftl_fmt_iter out() { return __ftl_fmt_iter{__s}; }
  void advance_to(__ftl_fmt_iter) {}
  basic_format_arg<basic_format_context> arg(unsigned long id) const noexcept;
};
using format_context = basic_format_context<__ftl_fmt_iter, char>;
using format_args = basic_format_args<format_context>;
[[ftl::hooks(rt_fmt_put = __ftl_fmt_put)]];
template <class C> struct __ftl_bi_of : back_insert_iterator<C> {
  static constexpr C* back_insert_iterator<C>::*member = &__ftl_bi_of::container;
};
template <class O> O __ftl_fmt_put(O o, const string& s) {
  if constexpr (is_same_v<O, __ftl_fmt_iter>) {
    o.s->append(s);
    return o;
  } else if constexpr (is_same_v<O, back_insert_iterator<string>>) {
    (o.*__ftl_bi_of<string>::member)->append(s);
    return o;
  } else if constexpr (is_same_v<O, char*>) {
    return (char*)memcpy(o, s.data(), s.size()) + s.size();
  }
  for (long i = 0; i < (long)s.size(); ++i) {
    *o = s[i];
    ++o;
  }
  return o;
}
void __ftl_fmt_f128(_Float128 v, int fill, int align, int sign, int alt, int zero, int width, int prec, int type);
inline string __ftl_fmt_run_str(const char* p, long n, const __ftl_fmt_spec& s) {
  string t;
  __ftl_fmt_capture_begin((__ftl_string*)(void*)&t);
  __ftl_fmt_str(p, n, s.fill, s.align, s.width, s.prec);
  __ftl_fmt_end();
  return t;
}
inline string __ftl_fmt_run_int(long v, int uns, const __ftl_fmt_spec& s) {
  string t;
  __ftl_fmt_capture_begin((__ftl_string*)(void*)&t);
  __ftl_fmt_int(v, uns, s.fill, s.align, s.sign, s.alt, s.zero, s.width, s.type);
  __ftl_fmt_end();
  return t;
}
inline string __ftl_od_fmt_run_f128(_Float128 v, const __ftl_fmt_spec& s) {
  string t;
  __ftl_fmt_capture_begin((__ftl_string*)(void*)&t);
  __ftl_fmt_f128(v, s.fill, s.align, s.sign, s.alt, s.zero, s.width, s.prec, s.type);
  __ftl_fmt_end();
  return t;
}
inline string __ftl_od_fmt_run_f64(double v, const __ftl_fmt_spec& s, bool isf, const void* ld) {
  string t;
  __ftl_fmt_capture_begin((__ftl_string*)(void*)&t);
  if (ld) __ftl_fmt_ldp(ld, s.fill, s.align, s.sign, s.alt, s.zero, s.width, s.prec, s.type);
  else if (isf) __ftl_fmt_f32(v, s.fill, s.align, s.sign, s.alt, s.zero, s.width, s.prec, s.type);
  else __ftl_fmt_f64(v, s.fill, s.align, s.sign, s.alt, s.zero, s.width, s.prec, s.type);
  __ftl_fmt_end();
  return t;
}
template <class = void>
[[gnu::noinline]] string __ftl_fmt_quoted(const string& v, char q = '"') {
  string t;
  __ftl_fmt_capture_begin((__ftl_string*)(void*)&t);
  __ftl_fmt_esc(v.data(), (long)v.size(), q);
  __ftl_fmt_end();
  return t;
}
template <class T> concept __ftl_fmt_text =
    is_same_v<T, string> || is_same_v<T, string_view>
    || (is_same_v<typename T::traits_type::char_type, char> && requires(const T& v) { string_view(v.data(), v.size()); });
template <class E> string __ftl_fmt_welem(const E& x, const char* ub, const char* ue);
template <class R> string __ftl_fmt_wchars(R& r, int t);
template <class C = char, class E> string __ftl_fmt_elem(const E& x) {
  if constexpr (is_same_v<C, wchar_t>) return __ftl_fmt_welem(x, nullptr, nullptr);
  else if constexpr (__ftl_fmt_text<E>) return __ftl_fmt_quoted(string(x.data(), x.size()));
  else if constexpr (is_same_v<E, const char*> || is_same_v<E, char*>) return __ftl_fmt_quoted(string(x));
  else if constexpr (is_same_v<E, char>) return __ftl_fmt_quoted(string(1, x), '\'');
  else if constexpr (is_arithmetic_v<E>) return format("{}", x);
  else if constexpr (requires { x.__ftl_fmt_path(0); }) return x.__ftl_fmt_path('?');
  else return __ftl_fmt_user(x, "}", 0, true);
}
template <class C, class T, unsigned long... I> void __ftl_fmt_tuple(string& r, const T& v, index_sequence<I...>) {
  ((I ? void(r += ", ") : void(), r += __ftl_fmt_elem<C>(get<I>(v))), ...);
}
template <class T> concept __ftl_fmt_rng = requires(T& v) { v.begin(); v.end(); };
template <class T> auto& __ftl_fmt_mut(const T& v) {
  if constexpr (__ftl_fmt_rng<const T>) return v;
  else return const_cast<T&>(v);
}
template <class T> concept __ftl_fmt_pair = requires(const T& v) { v.first; v.second; };
enum class range_format { disabled, map, set, sequence, string, debug_string };
template <class R> constexpr range_format __ftl_fmt_kind() {
  using U = remove_cvref_t<decltype(*declval<R&>().begin())>;
  if constexpr (is_same_v<U, R>) return range_format::disabled;
  else if constexpr (requires { typename R::key_type; })
    return requires { typename R::mapped_type; } && __ftl_fmt_pair<U> ? range_format::map : range_format::set;
  else return range_format::sequence;
}
template <class R> constexpr range_format format_kind = __ftl_fmt_kind<R>();
template <class T> constexpr range_format __ftl_fmt_kind_of() {
  if constexpr (__ftl_fmt_rng<T>) return format_kind<T>;
  else return range_format::disabled;
}
template <class C = char, class E> string __ftl_fmt_elem(const E& x, const char* ub, const char* ue) {
  if (!ub) return __ftl_fmt_elem<C>(x);
  if constexpr (is_same_v<C, wchar_t>) return __ftl_fmt_welem(x, ub, ue);
  else if constexpr (is_arithmetic_v<E> && !is_same_v<E, bool> && !is_same_v<E, char>) {
    __ftl_fmt_spec s;
    s.parse(ub, ue);
    return __ftl_fmt_one(x, s);
  } else {
    return __ftl_fmt_user(x, ub, ue - ub);
  }
}
inline const char* __ftl_fmt_rparse(const char* q, const char* e, __ftl_fmt_spec& s, bool& rn, int& rt,
                                    const char*& ub, const char*& ue);
inline const char* __ftl_fmt_tparse(const char* q, const char* e, __ftl_fmt_spec& s, bool& n, int& t) {
  const char *ub = nullptr, *ue = nullptr, *r = __ftl_fmt_rparse(q, e, s, n, t, ub, ue);
  if (ub || (t && (n || t != 'm')) || (r != e && *r != '}')) throw format_error("format error: failed to parse format-spec");
  return r;
}
template <class C = char, class T> string __ftl_fmt_compound(const T& v, bool nb = false, int rt = 0,
                                                             const char* ub = nullptr, const char* ue = nullptr) {
  string r;
  constexpr range_format k = __ftl_fmt_kind_of<T>();
  if constexpr (k == range_format::string || k == range_format::debug_string) {
    if (rt != 's' && rt != '?') rt = k == range_format::string ? 's' : '?';
  }
  if constexpr (__ftl_fmt_rng<T>) {
    auto& w = __ftl_fmt_mut(v);
    using E = remove_cvref_t<decltype(*w.begin())>;
    if constexpr (is_same_v<E, C>) {
      if (rt == 's' || rt == '?') {
        if constexpr (is_same_v<C, wchar_t>) return __ftl_fmt_wchars(w, rt);
        else {
          for (auto i = w.begin(); i != w.end(); ++i) r += *i;
          return rt == '?' ? __ftl_fmt_quoted(r) : r;
        }
      }
    }
    bool map = false, set = k == range_format::set;
    constexpr bool tup2 = !__ftl_fmt_pair<E> && !__ftl_fmt_rng<E> && !__ftl_fmt_text<E> && requires { requires tuple_size<E>::value == 2; };
    if constexpr (__ftl_fmt_pair<E> || tup2) map = k == range_format::map || rt == 'm';
    __ftl_fmt_spec ps;
    bool pn = false;
    int pt = 0;
    if (map && ub) __ftl_fmt_tparse(ub, ue, ps, pn, pt);
    auto kv = [&](const string& s) { return __ftl_fmt_run_str(s.data(), (long)s.size(), ps); };
    r = map || set ? "{" : "[";
    bool first = true;
    for (auto i = w.begin(); i != w.end(); ++i) {
      if (!first) r += ", ";
      first = false;
      if constexpr (__ftl_fmt_pair<E>)
        if (map) {
          r += kv(__ftl_fmt_elem<C>((*i).first) + ": " + __ftl_fmt_elem<C>((*i).second));
          continue;
        }
      if constexpr (tup2)
        if (map) {
          const E e = *i;
          r += kv(__ftl_fmt_elem<C>(__builtin_ftl_field<0>(e)) + ": " + __ftl_fmt_elem<C>(__builtin_ftl_field<1>(e)));
          continue;
        }
      r += __ftl_fmt_elem<C>(*i, ub, ue);
    }
    r += map || set ? "}" : "]";
  } else if constexpr (__ftl_fmt_pair<T>) {
    if (rt == 'm') return __ftl_fmt_elem<C>(v.first) + ": " + __ftl_fmt_elem<C>(v.second);
    r = "(" + __ftl_fmt_elem<C>(v.first) + ", " + __ftl_fmt_elem<C>(v.second) + ")";
  } else {
    if constexpr (tuple_size_v<T> == 2)
      if (rt == 'm')
        return __ftl_fmt_elem<C>(__builtin_ftl_field<0>(v)) + ": " + __ftl_fmt_elem<C>(__builtin_ftl_field<1>(v));
    r = "(";
    __ftl_fmt_tuple<C>(r, v, make_index_sequence<tuple_size_v<T>>{});
    r += ")";
  }
  if (nb) r = r.substr(1, r.size() - 2);
  return r;
}
template <class T> concept __ftl_fmt_i128 = is_same_v<T, __int128> || is_same_v<T, unsigned __int128>;
template <class T> concept __ftl_fmt_cmpd = !is_arithmetic_v<T> && !is_pointer_v<T> && !is_array_v<T> && !__ftl_fmt_i128<T> && !requires { typename T::__ftl_opt_view; }
    && !__ftl_fmt_text<T> && !requires { T::__ftl_unit(); } && !requires(const T& v) { v.__ftl_fmt_path(0); }
    && (__ftl_fmt_rng<T> || __ftl_fmt_pair<T> || requires { tuple_size<T>::value; });
template <class T> string __ftl_fmt_one(const T& v, const __ftl_fmt_spec& s) {
  if constexpr (is_same_v<T, bool>) {
    if (s.type == 0 || s.type == 's') return __ftl_fmt_run_str(v ? "true" : "false", v ? 4 : 5, s);
    return __ftl_fmt_run_int(v, 1, s);
  } else if constexpr (is_same_v<T, char>) {
    if (s.type == 0 || s.type == 'c') return __ftl_fmt_run_str(&v, 1, s);
    if (s.type == '?') {
      string q = __ftl_fmt_quoted(string(1, v), '\'');
      return __ftl_fmt_run_str(q.data(), (long)q.size(), s);
    }
    return __ftl_fmt_run_int((unsigned char)v, 1, s);
  } else if constexpr (is_integral_v<T>) {
    return __ftl_fmt_run_int((long)v, !is_signed_v<T>, s);
  } else if constexpr (is_same_v<T, _Float128>) {
    return __ftl_od_fmt_run_f128(v, s);
  } else if constexpr (is_floating_point_v<T>) {
    return __ftl_od_fmt_run_f64(v, s, sizeof(T) <= 4, sizeof(T) > 8 ? &v : nullptr);
  } else if constexpr (__ftl_fmt_text<T>) {
    if (s.type == '?') {
      string q = __ftl_fmt_quoted(string(v.data(), v.size()));
      return __ftl_fmt_run_str(q.data(), (long)q.size(), s);
    }
    return __ftl_fmt_run_str(v.data(), (long)v.size(), s);
  } else if constexpr (is_same_v<T, const char*> || is_same_v<T, char*> || is_array_v<T>) {
    const char* p = &v[0];
    if (s.type == '?') return __ftl_fmt_one(string(p), s);
    return __ftl_fmt_run_str(p, (long)strlen(p), s);
  } else if constexpr (is_pointer_v<T> || is_null_pointer_v<T>) {
    __ftl_fmt_spec h = s;
    h.type = s.type == 'P' ? 'X' : 'x', h.alt = 1;
    return __ftl_fmt_run_int((long)(unsigned long)v, 1, h);
  } else if constexpr (requires { v.__ftl_fmt_path(0); }) {
    string b = v.__ftl_fmt_path(s.type);
    return __ftl_fmt_run_str(b.data(), (long)b.size(), __ftl_fmt_spec{.fill = s.fill, .align = s.align, .width = s.width});
  } else if constexpr (requires { v.__ftl_fmt_text(); }) {
    string b = v.__ftl_fmt_text();
    return __ftl_fmt_run_str(b.data(), (long)b.size(), __ftl_fmt_spec{.fill = s.fill, .align = s.align, .width = s.width});
  } else if constexpr (requires { T::__ftl_unit(); }) {
    string b;
    if constexpr (is_floating_point_v<decltype(v.count())>) {
      char t[64];
      if constexpr (sizeof(v.count()) <= sizeof(double)) snprintf(t, sizeof t, "%g", (double)v.count());
      else snprintf(t, sizeof t, "%Lg", (long double)v.count());
      b = t;
    } else if constexpr (is_integral_v<decltype(v.count())>) b = __ftl_fmt_one(+v.count(), __ftl_fmt_spec{});
    else b = __ftl_fmt_one(v.count(), __ftl_fmt_spec{});
    b += T::__ftl_unit();
    __ftl_fmt_spec w = s;
    w.prec = -1;
    return __ftl_fmt_run_str(b.data(), (long)b.size(), w);
  } else {
    string b = __ftl_fmt_compound(v);
    return __ftl_fmt_run_str(b.data(), (long)b.size(), s);
  }
}
inline const char* __ftl_fmt_rparse(const char* q, const char* e, __ftl_fmt_spec& s, bool& rn, int& rt,
                                    const char*& ub, const char*& ue) {
  const char* b = q;
  int u = q != e ? (unsigned char)*q : 0, f = u < 0xc0 ? 1 : u < 0xe0 ? 2 : u < 0xf0 ? 3 : 4;
  if (e - q > f && *q != ':' && (q[f] == '<' || q[f] == '>' || q[f] == '^')) q += f + 1;
  else if (q != e && (*q == '<' || *q == '>' || *q == '^')) ++q;
  while (q != e && *q >= '0' && *q <= '9') ++q;
  s.parse(b, q);
  if (q != e && *q == 'n') rn = true, ++q;
  if (e - q >= 2 && *q == '?' && q[1] == 's') rt = '?', q += 2;
  else if (q != e && (*q == 's' || *q == 'm')) rt = *q++;
  if (q != e && *q == ':') {
    ub = ++q;
    for (int d = 0; q != e && (d || *q != '}'); ++q) d += *q == '{' ? 1 : *q == '}' ? -1 : 0;
    ue = q;
  }
  return q;
}
template <class T> void __ftl_fmt_check_type(const char* spec, long n, const T* v = nullptr);
template <class T> concept __ftl_fmt_wtext =
    is_same_v<T, wchar_t> || is_same_v<T, wchar_t*> || is_same_v<T, const wchar_t*>
    || (is_array_v<T> && is_same_v<remove_extent_t<T>, wchar_t>)
    || (is_same_v<typename T::traits_type::char_type, wchar_t>
        && requires(const T& v) { basic_string_view<wchar_t>(v.data(), v.size()); });
struct __ftl_fmt_on {};
struct __ftl_fmt_off {
  __ftl_fmt_off() = delete;
  __ftl_fmt_off(const __ftl_fmt_off&) = delete;
  __ftl_fmt_off& operator=(const __ftl_fmt_off&) = delete;
};
template <class T> concept __ftl_fmt_builtin = (is_arithmetic_v<T> && !is_same_v<T, wchar_t> && !is_same_v<T, char8_t>
    && !is_same_v<T, char16_t> && !is_same_v<T, char32_t>) || is_same_v<T, string> || is_same_v<T, string_view>
    || is_same_v<remove_cv_t<remove_pointer_t<decay_t<T>>>, char> || is_same_v<remove_cv_t<remove_pointer_t<T>>, void>
    || is_null_pointer_v<T> || requires(const T& v) { __ftl_chrono_parts(v); } || requires(const T& v) { v.__ftl_fmt_path(0); };
template <class C, class... T> constexpr bool __ftl_fmt_all_on = (is_default_constructible_v<formatter<remove_cvref_t<T>, C>> && ...);
template <class T, class C> constexpr bool __ftl_fmt_enabled() {
  if constexpr (!__ftl_fmt_cmpd<T> || __ftl_fmt_wtext<T>)
    return __ftl_fmt_builtin<T> || __ftl_fmt_text<T> || __ftl_fmt_wtext<T> || __ftl_fmt_i128<T> || is_same_v<T, bool&>
        || requires(const T& v) { v.__ftl_fmt_text(); };
  else if constexpr (__ftl_fmt_rng<T>) {
    using E = remove_cvref_t<decltype(*declval<T&>().begin())>;
    if constexpr (is_same_v<E, T>) return true;
    else return __ftl_fmt_all_on<C, E>;
  } else if constexpr (__ftl_fmt_pair<T>) return __ftl_fmt_all_on<C, decltype(T::first), decltype(T::second)>;
  else return []<unsigned long... I>(index_sequence<I...>) {
    return __ftl_fmt_all_on<C, tuple_element_t<I, T>...>;
  }(make_index_sequence<tuple_size_v<T>>{});
}
template <class T, class C> using __ftl_fmt_gate = conditional_t<__ftl_fmt_enabled<T, C>(), __ftl_fmt_on, __ftl_fmt_off>;
template <class T, class C> struct formatter : __ftl_fmt_gate<T, C> {
  using __ftl_primary_of = T;
  __ftl_fmt_spec __s;
  const C* __cb = nullptr;
  const C* __ce = nullptr;
  bool __rn = false;
  int __rt = 0;
  const char* __ub = nullptr;
  const char* __ue = nullptr;
  constexpr void set_debug_format() requires(is_same_v<T, char> || __ftl_fmt_text<T> || is_same_v<T, const char*>
                                             || is_same_v<T, char*> || is_same_v<T, char[sizeof(T)]>
                                             || (!is_same_v<C, char> && __ftl_fmt_wtext<T>)) { __s.type = '?'; }
  constexpr const C* parse(basic_format_parse_context<C>& pc) requires requires(formatter& f) { __ftl_fmt_wparse(f, pc); } {
    return __ftl_fmt_wparse(*this, pc);
  }
  constexpr const char* parse(format_parse_context& pc) {
    const char* q = pc.begin();
    if constexpr (__ftl_fmt_cmpd<T>) return __ftl_fmt_rparse(q, pc.end(), __s, __rn, __rt, __ub, __ue);
    if constexpr (!requires(const T& v) { __ftl_chrono_parts(v); }) {
      const char* r = __s.parse(pc.begin(), pc.end());
      if constexpr (requires(const T& v) { v.__ftl_fmt_path(0); })
        if (__s.type == '?' && r != pc.end() && *r == 'g') __s.type = 'G', ++r;
      if constexpr (is_arithmetic_v<T> || is_same_v<T, string_view> || is_same_v<T, string> || is_same_v<T, const char*>)
        __ftl_fmt_check_type<T>(pc.begin(), r - pc.begin());
      if (__s.__wa == -2) __s.__wa = (int)pc.next_arg_id();
      if (__s.__pa == -2) __s.__pa = (int)pc.next_arg_id();
      return r;
    }
    if (pc.end() - q >= 2 && (q[1] == '<' || q[1] == '>' || q[1] == '^')) q += 2;
    while (q != pc.end() && *q != '}' && *q != '%') ++q;
    if constexpr (requires { __ftl_chrono_specs((const T*)nullptr); }) {
      __ftl_fmt_spec t;
      const char* r = t.parse(pc.begin(), q);
      bool dur = requires { T::__ftl_unit(); };
      bool dyn = false;
      for (const char* k = pc.begin(); k != q; ++k) dyn |= *k == '{';
      if (!dyn && ((r != q && *r != '}') || t.__bad || t.__sgn || t.alt || t.type || (t.prec >= 0 && !dur)))
        throw format_error("format error: invalid format-spec for a chrono type");
      if constexpr (requires { T::__ftl_unit(); })
        if (!dyn && t.prec >= 0 && !is_floating_point_v<decltype(declval<T>().count())>)
          throw format_error("format error: a precision for an integral duration");
      const char* ok = __ftl_chrono_specs((const T*)nullptr);
      for (const char* k = q; k != pc.end() && *k != '}'; ++k)
        if (*k == '%') {
          if (++k == pc.end()) break;
          char m = (*k == 'E' || *k == 'O') && k + 1 != pc.end() ? *k++ : 0;
          if (m && !strchr(m == 'E' ? "cCxXyYz" : "deHImMSuUVwWyz", *k))
            throw format_error("format error: invalid modifier for this conversion");
          if (*k != 'n' && *k != 't' && *k != '%' && !strchr(ok, *k))
            throw format_error("format error: invalid conversion for this chrono type");
        }
    }
    if (q == pc.end() || *q != '%') return __s.parse(pc.begin(), pc.end());
    __s.parse(pc.begin(), q);
    __s.type = 0;
    __cb = q;
    while (q != pc.end() && *q != '}') ++q;
    return __ce = q;
  }
  template <class FC> decltype(declval<FC&>().out()) format(const T& v, FC& fc) const {
    if constexpr (requires { fc.arg(0ul); })
    if (__s.__wa >= 0 || __s.__pa >= 0) {
      formatter f = *this;
      for (int* at : {&f.__s.__wa, &f.__s.__pa}) {
        if (*at < 0) continue;
        auto a = fc.arg((unsigned long)*at);
        if (a.__t < 3 || a.__t > 6) throw format_error("format error: width/precision argument is not an integer");
        long n = a.__t == 4 || a.__t == 6 ? (long)a.__u : (long)a.__i;
        if (n < 0) throw format_error("format error: negative width or precision");
        (at == &f.__s.__wa ? f.__s.width : f.__s.prec) = (int)n;
        *at = -1;
      }
      return f.format(v, fc);
    }
    if constexpr (is_same_v<C, char> && requires { __ftl_chrono_parts(v); }) {
      auto c = __ftl_chrono_parts(v);
      if (!__cb && !c.text.empty()) return __ftl_fmt_put(fc.out(), __ftl_fmt_run_str(c.text.data(), (long)c.text.size(), __s));
      if (__cb || c.dflt) {
        string b;
        const char* p = __cb ? __cb : c.dflt, *e = __cb ? __ce : c.dflt + strlen(c.dflt);
        if (c.neg) {
          const char* q = p;
#ifdef __FTL_STRICT_STD
          while (q + 1 < e && !(*q == '%' && q[1] != 'q' && q[1] != 'n' && q[1] != 't' && q[1] != '%')) q += *q == '%' ? 2 : 1;
#else
          while (q + 1 < e && *q != '%') ++q;
#endif
          __ftl_chrono_format(c, p, q, b);
          if (q + 1 < e) b += '-';
          p = q;
        }
        __ftl_chrono_format(c, p, e, b);
        __ftl_fmt_spec sp = __s;
        sp.prec = -1;
        return __ftl_fmt_put(fc.out(), __ftl_fmt_run_str(b.data(), (long)b.size(), sp));
      }
    }
    if constexpr (!is_same_v<C, char>) return __ftl_fmt_wformat(*this, v, fc);
    else if constexpr (requires { __ftl_chrono_parts(v); } && !requires { T::__ftl_unit(); }) return fc.out();
    else if constexpr (__ftl_fmt_i128<T>) {
      if (__s.type == 'c') __ftl_fmt_check(v, 1);
      bool neg = is_same_v<T, __int128> && v < 0;
      if (is_same_v<T, __int128> ? v == (T)(long)v : (unsigned __int128)v >> 64 == 0)
        return __ftl_fmt_put(fc.out(), __ftl_fmt_run_int((long)v, !is_same_v<T, __int128>, __s));
      unsigned __int128 u = neg ? (unsigned __int128)0 - (unsigned __int128)v : (unsigned __int128)v;
      int t = __s.type, base = t == 'b' || t == 'B' ? 2 : t == 'o' ? 8 : t == 'x' || t == 'X' ? 16 : 10;
      const char* dg = t == 'X' ? "0123456789ABCDEF" : "0123456789abcdef";
      char d[160];
      int i = 160;
      do d[--i] = dg[(int)(u % base)], u /= base; while (u != 0);
      string pre = neg ? "-" : __s.sign == '+' ? "+" : __s.sign == ' ' ? " " : "";
      if (__s.alt && base != 10) pre += base == 2 ? (t == 'B' ? "0B" : "0b") : base == 8 ? "0" : t == 'X' ? "0X" : "0x";
      string b = pre;
      if (__s.zero && !__s.align)
        for (long k = (long)pre.size() + 160 - i; k < __s.width; ++k) b += '0';
      b.append(d + i, 160 - i);
      __ftl_fmt_spec sp = __s;
      if (!sp.align) sp.align = '>';
      return __ftl_fmt_put(fc.out(), __ftl_fmt_run_str(b.data(), (long)b.size(), sp));
    } else if constexpr (__ftl_fmt_cmpd<T>) {
      string b = __ftl_fmt_compound(v, __rn, __rt, __ub, __ue);
      return __ftl_fmt_put(fc.out(), __ftl_fmt_run_str(b.data(), (long)b.size(), __s));
    } else return __ftl_fmt_put(fc.out(), __ftl_fmt_one(v, __s));
  }
};
template <class T, class C> struct __ftl_fmt_tupf : __ftl_fmt_gate<T, C> {
  using __ftl_lazy_members = void;
  using __ftl_primary_of = T;
  __ftl_fmt_spec __s;
  const char* __d[3] = {", ", "(", ")"};
  long __n[3] = {2, 1, 1};
  constexpr void set_separator(basic_string_view<C> s) noexcept { __d[0] = s.data(), __n[0] = (long)s.size(); }
  constexpr void set_brackets(basic_string_view<C> o, basic_string_view<C> c) noexcept {
    __d[1] = o.data(), __n[1] = (long)o.size(), __d[2] = c.data(), __n[2] = (long)c.size();
  }
  constexpr const char* parse(format_parse_context& pc) {
    bool n = false;
    int t = 0;
    const char* r = __ftl_fmt_tparse(pc.begin(), pc.end(), __s, n, t);
    if (t == 'm') __d[0] = ": ", __n[0] = 2;
    if (n || t == 'm') __n[1] = __n[2] = 0;
    return r;
  }
  template <unsigned long... I> void __put(string& b, const T& v, index_sequence<I...>) const {
    ((I ? void(b.append(__d[0], (unsigned long)__n[0])) : void(), b += __ftl_fmt_elem(__builtin_ftl_field<I>(v))), ...);
  }
  template <class FC> decltype(declval<FC&>().out()) format(const T& v, FC& fc) const {
    string b(__d[1], (unsigned long)__n[1]);
    __put(b, v, make_index_sequence<tuple_size_v<T>>{});
    b.append(__d[2], (unsigned long)__n[2]);
    return __ftl_fmt_put(fc.out(), __ftl_fmt_run_str(b.data(), (long)b.size(), __s));
  }
};
template <class A, class B, class C> struct formatter<pair<A, B>, C> : __ftl_fmt_tupf<pair<A, B>, C> {};
template <class... A, class C> struct formatter<tuple<A...>, C> : __ftl_fmt_tupf<tuple<A...>, C> {};
template <class T, class Ctr> class stack;
template <class T, class Ctr> class queue;
template <class T, class Ctr, class P> class priority_queue;
template <class A> struct __ftl_adaptor_c : A {
  static const typename A::container_type& get(const A& a) { return a.*&__ftl_adaptor_c::c; }
};
template <class A, class C> struct __ftl_fmt_adaptor : formatter<typename A::container_type, C> {
  template <class FC> requires is_default_constructible_v<formatter<typename A::container_type, C>>
  decltype(declval<FC&>().out()) format(const A& a, FC& fc) const {
    return formatter<typename A::container_type, C>::format(__ftl_adaptor_c<A>::get(a), fc);
  }
};
template <class T, class Ctr, class C> struct formatter<stack<T, Ctr>, C> : __ftl_fmt_adaptor<stack<T, Ctr>, C> {};
template <class T, class Ctr, class C> struct formatter<queue<T, Ctr>, C> : __ftl_fmt_adaptor<queue<T, Ctr>, C> {};
template <class T, class Ctr, class P, class C>
struct formatter<priority_queue<T, Ctr, P>, C> : __ftl_fmt_adaptor<priority_queue<T, Ctr, P>, C> {};
template <class T, class C = char> requires is_same_v<remove_cvref_t<T>, T>
class range_formatter {
  formatter<T, C> __u;
  string_view __sep = ", ", __open = "[", __close = "]";
  __ftl_fmt_spec __s;
  bool __n = false;
  int __t = 0;

 public:
  constexpr void set_separator(string_view s) noexcept { __sep = s; }
  constexpr void set_brackets(string_view o, string_view c) noexcept { __open = o, __close = c; }
  constexpr formatter<T, C>& underlying() noexcept { return __u; }
  constexpr const formatter<T, C>& underlying() const noexcept { return __u; }
  constexpr const char* parse(format_parse_context& pc) {
    const char *ub = nullptr, *ue = nullptr;
    const char* q = __ftl_fmt_rparse(pc.begin(), pc.end(), __s, __n, __t, ub, ue);
    if (__t == 'm') set_brackets("{", "}");
    if (__n) set_brackets({}, {}), __n = false;
    format_parse_context up{ub ? ub : q, ub ? ue : q};
    up.__nargs = pc.__nargs, up.__next = pc.__next, up.__manual = pc.__manual;
    __u.parse(up);
    pc.__next = up.__next, pc.__manual = up.__manual;
    if constexpr (requires { __u.set_debug_format(); })
      if (!ub && __t != 's' && __t != '?') __u.set_debug_format();
    return q;
  }
  template <class R, class FC> decltype(declval<FC&>().out()) format(R&& r, FC& fc) const {
    string b;
    format_context f{&b};
    if constexpr (requires { fc.__args; }) f.__args = fc.__args;
    if constexpr (is_same_v<T, char>)
      if (__t == 's' || __t == '?') {
        for (char e : r) b += e;
        if (__t == '?') b = __ftl_fmt_quoted(b);
        return __ftl_fmt_put(fc.out(), __ftl_fmt_run_str(b.data(), (long)b.size(), __s));
      }
    if (!__n) b.append(__open.data(), __open.size());
    bool first = true;
    for (auto&& e : r) {
      if (!first) b.append(__sep.data(), __sep.size());
      first = false;
      __u.format(e, f);
    }
    if (!__n) b.append(__close.data(), __close.size());
    return __ftl_fmt_put(fc.out(), __ftl_fmt_run_str(b.data(), (long)b.size(), __s));
  }
};
struct __ftl_fmt_probe_ctx {
  string* __s;
  __ftl_fmt_iter out() { return __ftl_fmt_iter{__s}; }
  void advance_to(__ftl_fmt_iter) {}
};
template <class T, class C = char>
concept __ftl_fmt_own = !requires { requires is_same_v<typename formatter<T, C>::__ftl_primary_of, T>; };
template <class T> constexpr bool __ftl_fmt_wok();
template <class T, class C = char> constexpr bool __ftl_fmt_elems_ok();
template <class T, class C> concept formattable = (is_same_v<C, wchar_t> && __ftl_fmt_wok<T>())
    || is_same_v<C, char> && (__ftl_fmt_own<remove_cvref_t<T>>
    ? requires(formatter<remove_cvref_t<T>> f, const formatter<remove_cvref_t<T>> cf, remove_reference_t<T>& v,
               __ftl_fmt_probe_ctx& fc, format_parse_context& pc) { f.parse(pc); cf.format(v, fc); }
    : __ftl_fmt_builtin<remove_cvref_t<T>> || (__ftl_fmt_cmpd<remove_cvref_t<T>> && __ftl_fmt_elems_ok<remove_reference_t<T>>()));
template <class T, class C> constexpr bool __ftl_fmt_elems_ok() {
  using U = remove_cv_t<T>;
  if constexpr (__ftl_fmt_rng<U>) {
    if constexpr (!__ftl_fmt_rng<T>) return false;
    else {
      using R = decltype(*declval<T&>().begin());
      if constexpr (is_same_v<remove_cvref_t<R>, U>) return false;
      else return formattable<R, C>;
    }
  } else if constexpr (__ftl_fmt_pair<U>) {
    return formattable<decltype((declval<T&>().first)), C> && formattable<decltype((declval<T&>().second)), C>;
  } else {
    return []<unsigned long... I>(index_sequence<I...>) {
      return (formattable<conditional_t<is_const_v<T>, const tuple_element_t<I, U>, tuple_element_t<I, U>>, C> && ...);
    }(make_index_sequence<tuple_size_v<U>>{});
  }
}
[[ftl::hooks(rt_fmt_user = __ftl_fmt_user)]];
struct __ftl_fmt_rt {
  const format_args* a;
  long next;
  int manual;
};
long __ftl_fmt_nargs(const format_args* a);
template <class T> void __ftl_fmt_user_to(string& out, const T& v, const char* spec, long n, __ftl_fmt_rt* rt = nullptr,
                                       bool dbg = false) {
  formatter<T> f;
  format_parse_context pc{spec, spec + n + 1};
  if (rt) pc.__nargs = __ftl_fmt_nargs(rt->a), pc.__next = rt->next, pc.__manual = rt->manual;
  f.parse(pc);
  if constexpr (requires { f.set_debug_format(); })
    if (dbg) f.set_debug_format();
  if (rt) rt->next = pc.__next, rt->manual = pc.__manual;
  format_context fc{&out, rt ? rt->a : nullptr};
  if constexpr (requires { f.format(v, fc); }) f.format(v, fc);
  else f.format(const_cast<T&>(v), fc);
}
template <class T> string __ftl_fmt_user(const T& v, const char* spec, long n, bool dbg = false) {
  string out;
  __ftl_fmt_user_to<T>(out, v, spec, n, nullptr, dbg);
  return out;
}
template <class T> long __ftl_fmt_check(const T& v, int chr) {
  if constexpr (is_integral_v<T> && !is_same_v<T, bool> && !is_same_v<T, char>) {
    if (chr ? (T)(char)v != v || (v < 0) != ((char)v < 0) : v < 0)
      throw format_error(chr ? "format error: integer not representable as character"
                             : "format error: negative width or precision");
    return (long)v;
  } else {
    throw format_error("format error: width/precision argument is not an integer");
  }
}
struct __ftl_fmt_arg {
  const void* p;
  void (*f)(string&, const void*, const char*, long, __ftl_fmt_rt*);
  long (*iv)(const void*);
  basic_format_arg<format_context> (*ba)(const void*);
  bool own;
  alignas(16) unsigned char __v[16];
  const void* ptr() const { return p ? p : __v; }
};
template <class T> long __ftl_fmt_arg_iv(const void* p) {
  if constexpr (is_integral_v<T> && !is_same_v<T, bool> && !is_same_v<T, char>) return (long)*(const T*)p;
  else throw format_error("format error: argument used for width or precision must be a non-negative integer");
}
template <class T> using __ftl_fmt_ivt = conditional_t<is_integral_v<T>, T, void>;
template <class T> constexpr bool __ftl_fmt_specialized() {
  if constexpr (requires { typename formatter<T>::__ftl_primary_of; }) {
    using P = typename formatter<T>::__ftl_primary_of;
    return !is_same_v<P, T>;
  } else {
    return true;
  }
}
template <class T> void __ftl_fmt_check_type(const char* spec, long n, const T* v) {
  __ftl_fmt_spec s;
  constexpr bool integ = is_integral_v<T> || is_enum_v<T>;
  constexpr bool text = is_same_v<T, string> || is_same_v<T, string_view> || is_array_v<T> || is_same_v<T, char*>
                     || is_same_v<T, const char*>;
  constexpr bool ptr = (is_pointer_v<T> && !text) || is_null_pointer_v<T>;
  constexpr bool scalar = integ || text || ptr || is_floating_point_v<T>;
  if constexpr (!scalar) {
    const char* q = spec;
    if (n >= 2 && (q[1] == '<' || q[1] == '>' || q[1] == '^')) q += 2;
    while (q != spec + n && *q != '%') ++q;
    if (q != spec + n) return;
  }
  bool rest = s.parse(spec, spec + n) != spec + n;
  bool as_text = text || (is_same_v<T, char> && (s.type == 0 || s.type == 'c' || s.type == '?'))
              || (is_same_v<T, bool> && (s.type == 0 || s.type == 's'));
  if (s.__bad || (scalar && rest) || (as_text && (s.__sgn || s.alt || s.zero)) || (integ && s.prec >= 0) || (text && s.__loc)
      || (ptr && (s.__sgn || s.alt || s.prec >= 0 || s.__loc || (s.type && s.type != 'p' && s.type != 'P'))))
    throw format_error("format error: failed to parse format-spec");
  if (s.type == 0) return;
  const char* ok = nullptr;
  if constexpr (is_same_v<T, bool>) ok = "sbBdoxX";
  else if constexpr (is_same_v<T, char>) ok = "c?bBdoxX";
  else if constexpr (integ) ok = "cbBdoxX";
  else if constexpr (is_floating_point_v<T>) ok = "aAeEfFgG";
  else if constexpr (text) ok = "s?";
  if (ok && !strchr(ok, s.type)) throw format_error("format error: failed to parse format-spec");
  if constexpr (is_integral_v<T> && !is_same_v<T, bool> && !is_same_v<T, char>)
    if (v && s.type == 'c') __ftl_fmt_check(*v, 1);
}
template <class T> void __ftl_fmt_arg_fn(string& o, const void* p, const char* spec, long n, __ftl_fmt_rt* rt) {
  const T& v = *(const T*)p;
  if constexpr (!__ftl_fmt_specialized<T>()) __ftl_fmt_check_type<T>(spec, n, &v);
  if constexpr (is_same_v<T, bool> || is_same_v<T, char>) __ftl_fmt_user_to<T>(o, v, spec, n);
  else if constexpr (is_enum_v<T>) {
    if constexpr (__ftl_fmt_specialized<T>()) __ftl_fmt_user_to<T>(o, v, spec, n, rt);
    else __ftl_fmt_user_to<long>(o, (long)v, spec, n);
  }
  else if constexpr (__ftl_fmt_i128<T>) __ftl_fmt_user_to<T>(o, v, spec, n, rt);
  else if constexpr (is_integral_v<T> && is_signed_v<T>) __ftl_fmt_user_to<long>(o, (long)v, spec, n);
  else if constexpr (is_integral_v<T>) __ftl_fmt_user_to<unsigned long>(o, (unsigned long)v, spec, n);
  else if constexpr (is_same_v<T, string_view>) __ftl_fmt_user_to<string>(o, string(v), spec, n);
  else __ftl_fmt_user_to<T>(o, v, spec, n, rt);
}
template <class T> void __ftl_fmt_arg_str(string& o, const void* p, const char* spec, long n, __ftl_fmt_rt*) {
  __ftl_fmt_check_type<const char*>(spec, n);
  __ftl_fmt_user_to<const char*>(o, (const char*)p, spec, n);
}
template <class T> void __ftl_fmt_handle(const void* p, format_parse_context& pc, format_context& fc) {
  formatter<T> f;
  pc.advance_to(f.parse(pc));
  fc.advance_to(f.format(*(const T*)p, fc));
}
template <class T> basic_format_arg<format_context> __ftl_fmt_barg(const void* p) {
  basic_format_arg<format_context> a;
  if constexpr (is_array_v<T> || is_same_v<T, char*> || is_same_v<T, const char*>) a.__t = 10, a.__p = p;
  else {
    const T& v = *(const T*)p;
    if constexpr (is_same_v<T, bool>) a.__t = 1, a.__i = v;
    else if constexpr (is_same_v<T, char>) a.__t = 2, a.__i = v;
    else if constexpr (__ftl_fmt_i128<T>) a.__t = 13, a.__h.__p = p, a.__h.__f = &__ftl_fmt_handle<T>;
    else if constexpr (is_integral_v<T> && is_signed_v<T>) a.__t = sizeof(T) <= 4 ? 3 : 5, a.__i = (long long)v;
    else if constexpr (is_integral_v<T>) a.__t = sizeof(T) <= 4 ? 4 : 6, a.__u = (unsigned long long)v;
    else if constexpr (is_floating_point_v<T> && sizeof(T) <= 4) a.__t = 7, a.__d = v;
    else if constexpr (is_same_v<T, double>) a.__t = 8, a.__d = v;
    else if constexpr (is_same_v<T, long double>) a.__t = 9, a.__d = v;
    else if constexpr (is_same_v<T, string> || is_same_v<T, string_view>) a.__t = 11, a.__p = v.data(), a.__n = v.size();
    else if constexpr (is_pointer_v<T> || is_null_pointer_v<T>) a.__t = 12, a.__p = (const void*)v;
    else a.__t = 13, a.__h.__p = p, a.__h.__f = &__ftl_fmt_handle<T>;
  }
  return a;
}
template <class T> __ftl_fmt_arg __ftl_fmt_mk_arg(const T& v) {
  if constexpr (is_array_v<T> || is_same_v<T, char*> || is_same_v<T, const char*>)
    return __ftl_fmt_arg{(const void*)&v[0], &__ftl_fmt_arg_str<const char*>, &__ftl_fmt_arg_iv<void>, &__ftl_fmt_barg<const char*>, false};
  else if constexpr (is_arithmetic_v<T> || is_pointer_v<T> || is_null_pointer_v<T> || is_same_v<T, string_view>) {
    __ftl_fmt_arg a{nullptr, &__ftl_fmt_arg_fn<T>, &__ftl_fmt_arg_iv<__ftl_fmt_ivt<T>>, &__ftl_fmt_barg<T>, false};
    __builtin_memcpy(a.__v, &v, sizeof(T));
    return a;
  } else
    return __ftl_fmt_arg{&v, &__ftl_fmt_arg_fn<T>, &__ftl_fmt_arg_iv<__ftl_fmt_ivt<T>>, &__ftl_fmt_barg<T>,
                         !is_arithmetic_v<T> && __ftl_fmt_specialized<T>()};
}
template <unsigned long N> struct __ftl_fmt_store {
  __ftl_fmt_arg __a[N ? N : 1];
};
template <class Ctx> struct basic_format_args {
  const __ftl_fmt_arg* __a = nullptr;
  long __n = 0;
  template <unsigned long N> basic_format_args(const __ftl_fmt_store<N>& s) noexcept : __a(s.__a), __n((long)N) {}
  basic_format_arg<Ctx> get(unsigned long i) const noexcept {
    if (i >= static_cast<unsigned long>(__n)) return {};
    basic_format_arg<format_context> a = __a[i].ba(__a[i].ptr());
    if constexpr (is_same_v<Ctx, format_context>) return a;
    else {
      basic_format_arg<Ctx> r;
      r.__t = a.__t, r.__i = a.__i, r.__u = a.__u, r.__d = a.__d, r.__p = a.__p, r.__n = a.__n;
      return r;
    }
  }
};
template <unsigned long N> basic_format_args(const __ftl_fmt_store<N>&) -> basic_format_args<format_context>;
inline long __ftl_fmt_nargs(const format_args* a) { return a->__n; }
inline basic_format_arg<format_context> format_context::arg(unsigned long id) const noexcept {
  if (!__args || id >= static_cast<unsigned long>(__args->__n)) return {};
  return __args->__a[id].ba(__args->__a[id].ptr());
}
template <class Ctx = format_context, class... A>
requires(!is_same_v<typename Ctx::char_type, wchar_t> && (is_lvalue_reference_v<A> && ...))
__ftl_fmt_store<sizeof...(A)> make_format_args(A&&... a) {
  return __ftl_fmt_store<sizeof...(A)>{{__ftl_fmt_mk_arg(a)...}};
}
inline string vformat(string_view fmt, const format_args& args) {
  string out;
  long next = 0;
  int manual = -1;
  auto pick = [&](long& i) {
    if (manual == (i >= 0 ? 0 : 1))
      throw format_error("format error: conflicting indexing style in format string");
    manual = i >= 0;
    if (i < 0) i = next++;
  };
  const char* p = fmt.data();
  const char* e = p + fmt.size();
  auto id = [&](const char*& q) {
    long i = -1;
    for (const char* b = q; q != e && *q >= '0' && *q <= '9'; ++q) {
      i = (i < 0 ? 0 : i * 10) + (*q - '0');
      if (i >= args.__n || (q != b && *b == '0')) throw format_error("format error: invalid arg-id in format string");
    }
    return i;
  };
  while (p != e) {
    char c = *p++;
    if (c == '}') {
      if (p == e || *p != '}') throw format_error("format error: unmatched '}' in format string");
      ++p;
      out.push_back('}');
      continue;
    }
    if (c != '{') {
      const char* q = p;
      while (q != e && *q != '{' && *q != '}') ++q;
      out.append(p - 1, (unsigned long)(q - p + 1));
      p = q;
      continue;
    }
    if (p != e && *p == '{') {
      ++p;
      out.push_back('{');
      continue;
    }
    long idx = id(p);
    pick(idx);
    const char* spec = p;
    if (p != e && *p == ':') spec = ++p;
    else if (p != e && *p != '}') throw format_error("format error: invalid arg-id in format string");
    bool nested = false;
    while (p != e && *p != '}') {
      if (*p == '{') {
        nested = true;
        while (p != e && *p != '}') ++p;
        if (p == e) break;
      }
      ++p;
    }
    if (p == e) throw format_error("format error: unmatched '{' in format string");
    if (idx >= args.__n) throw format_error("format error: invalid arg-id in format string");
    if (args.__a[idx].own) {
      __ftl_fmt_rt rt{&args, next, manual};
      args.__a[idx].f(out, args.__a[idx].ptr(), spec, (long)(p - spec), &rt);
      next = rt.next, manual = rt.manual;
    } else if (nested) {
      if (__ftl_fmt_spec t; (t.parse(spec, p) != p && !strchr("%:nms?", t.type)) || t.__bad)
        throw format_error("format error: failed to parse format-spec");
      string sp;
      for (const char* q = spec; q != p; ++q) {
        if (*q != '{') {
          sp.push_back(*q);
          continue;
        }
        long k = id(++q);
        pick(k);
        if (*q != '}' || k >= args.__n) throw format_error("format error: invalid arg-id in format string");
        long w = args.__a[k].iv(args.__a[k].ptr());
        if (w < 0) throw format_error("format error: argument used for width or precision must be a non-negative integer");
        if (w || (!sp.empty() && sp.back() == '.')) sp += to_string(w);
      }
      sp.push_back('}');
      args.__a[idx].f(out, args.__a[idx].ptr(), sp.data(), (long)sp.size() - 1, nullptr);
    } else {
      args.__a[idx].f(out, args.__a[idx].ptr(), spec, (long)(p - spec), nullptr);
    }
    ++p;
  }
  return out;
}
template <class C, class... A> struct basic_format_string {
  using __sv = conditional_t<is_same_v<C, char>, string_view, __ftl_ustring_view<C, char_traits<C>>>;
  __sv __s;
  template <class S> requires is_convertible_v<const S&, __sv> constexpr basic_format_string(const S& s) : __s(s) {}
  constexpr __sv get() const { return __s; }
};
template <class... A> using format_string = basic_format_string<char, type_identity_t<A>...>;
inline string_view __ftl_fmt_sv(const char* s) { return string_view(s); }
inline string_view __ftl_fmt_sv(string_view s) { return s; }
inline string_view __ftl_fmt_sv(const string& s) { return string_view(s); }
template <class S> requires requires(const S& s) {
  { s.__s.data() } -> same_as<const char*>;
} string_view __ftl_fmt_sv(const S& s) {
  return s.__s;
}
template <class S> concept __ftl_fmt_strlike = requires(const S& s) { __ftl_fmt_sv(s); };
template <class F, class... A> string __ftl_format_rt(const F& f, const A&... a) {
  return vformat(__ftl_fmt_sv(f), make_format_args(a...));
}
template <class F, class... A> requires __ftl_fmt_strlike<F> string format(const F& f, const A&... a) {
  return vformat(__ftl_fmt_sv(f), make_format_args(a...));
}
[[ftl::hooks(lib_print_os = __ftl_print_os)]];
inline void __ftl_print_os(ostream& os, const string& s, int nl) {
  os.write(s.data(), (long)s.size());
  if (nl) os.put('\n');
}
template <class F, class... A> requires __ftl_fmt_strlike<F> void print(ostream& os, const F& f, const A&... a) {
  __ftl_print_os(os, vformat(__ftl_fmt_sv(f), make_format_args(a...)), 0);
}
template <class F, class... A> requires __ftl_fmt_strlike<F> void println(ostream& os, const F& f, const A&... a) {
  __ftl_print_os(os, vformat(__ftl_fmt_sv(f), make_format_args(a...)), 1);
}
inline void println(ostream& os) { os.put('\n'); }
inline void vprint_unicode(ostream& os, string_view f, format_args a) { __ftl_print_os(os, vformat(f, a), 0); }
inline void vprint_nonunicode(ostream& os, string_view f, format_args a) { __ftl_print_os(os, vformat(f, a), 0); }
template <class F, class... A> requires __ftl_fmt_strlike<F> unsigned long formatted_size(const F& f, const A&... a) {
  return vformat(__ftl_fmt_sv(f), make_format_args(a...)).size();
}
struct locale;
template <class F, class... A> requires __ftl_fmt_strlike<F> auto format(const locale&, const F& f, const A&... a) { return format(f, a...); }
template <class F, class... A> requires __ftl_fmt_strlike<F> unsigned long formatted_size(const locale&, const F& f, const A&... a) {
  return formatted_size(f, a...);
}
inline string vformat(const locale&, string_view fmt, const format_args& args) { return vformat(fmt, args); }
template <class O> struct format_to_n_result {
  O out;
  long size;
};
[[ftl::hooks(rt_fmt_put_n = __ftl_fmt_put_n)]];
template <class O> format_to_n_result<O> __ftl_fmt_put_n(O o, long n, const string& s) {
#ifdef __FTL_STRICT_STD
  if (n < 0) n = 0x7fffffffffffffffL;
#endif
  long k = (long)s.size() < n ? (long)s.size() : n < 0 ? 0 : n;
  for (long i = 0; i < k; ++i) {
    *o = s[i];
    ++o;
  }
  return format_to_n_result<O>{static_cast<O&&>(o), (long)s.size()};
}
template <class O> format_to_n_result<O> __ftl_fmt_n_result(O o, long n, long size) {
  return format_to_n_result<O>{o + (size < n ? size : n < 0 ? 0 : n), size};
}
template <class O> O vformat_to(O o, string_view fmt, const format_args& args) { return __ftl_fmt_put(static_cast<O&&>(o), vformat(fmt, args)); }
template <class O> O vformat_to(O o, const locale&, string_view fmt, const format_args& args) { return vformat_to(static_cast<O&&>(o), fmt, args); }
[[noreturn]] inline void __ftl_print_error() {
  throw system_error(error_code(errno, system_category()), "failed to write formatted output");
}
//@section print
template <class F, class... A> requires __ftl_fmt_strlike<F> void print(const F& f, const A&... a) {
  string s = vformat(__ftl_fmt_sv(f), make_format_args(a...));
  __ftl_put_str(s.data(), (long)s.size());
}
template <class F, class... A> requires __ftl_fmt_strlike<F> void println(const F& f, const A&... a) {
  string s = vformat(__ftl_fmt_sv(f), make_format_args(a...));
  s.push_back('\n');
  __ftl_put_str(s.data(), (long)s.size());
}
inline void println() { __ftl_put_str("\n", 1); }
inline void println(FILE* fp) { fputc('\n', fp); }
template <class F, class... A> requires __ftl_fmt_strlike<F> void print(FILE* fp, const F& f, const A&... a) {
  __ftl_print_to(fp, vformat(__ftl_fmt_sv(f), make_format_args(a...)), 0);
}
template <class F, class... A> requires __ftl_fmt_strlike<F> void println(FILE* fp, const F& f, const A&... a) {
  __ftl_print_to(fp, vformat(__ftl_fmt_sv(f), make_format_args(a...)), 1);
}
inline void vprint_unicode(FILE* fp, string_view fmt, const format_args& args) { __ftl_print_to(fp, vformat(fmt, args), 0); }
inline void vprint_nonunicode(FILE* fp, string_view fmt, const format_args& args) { __ftl_print_to(fp, vformat(fmt, args), 0); }
inline void vprint_unicode(string_view fmt, const format_args& args) { vprint_unicode(stdout, fmt, args); }
inline void vprint_nonunicode(string_view fmt, const format_args& args) { vprint_nonunicode(stdout, fmt, args); }
//@section span spanstream mdspan ranges
constexpr unsigned long dynamic_extent = (unsigned long)-1;
template <unsigned long N> struct __ftl_span_n {
  constexpr __ftl_span_n() {}
  constexpr __ftl_span_n(long) {}
  constexpr operator long() const { return (long)N; }
};
template <class U, class T> concept __ftl_span_elem =
    (is_same_v<remove_cv_t<U>, remove_cv_t<T>> && (!is_const_v<U> || is_const_v<T>) &&
     (!is_volatile_v<U> || is_volatile_v<T>)) ||
    (!is_same_v<remove_cv_t<U>, remove_cv_t<T>> && (is_pointer_v<U> || is_member_pointer_v<U>) &&
     is_convertible_v<U (*)[], T (*)[]>);
template <class I, class T> concept __ftl_span_it = contiguous_iterator<I> && __ftl_span_elem<remove_reference_t<iter_reference_t<I>>, T>;
template <class T> constexpr bool __ftl_span_ar = false;
template <class T, unsigned long N> constexpr bool __ftl_span_ar<array<T, N>> = true;
template <class T> constexpr unsigned long __ftl_span_x = (unsigned long)-1;
template <class T, unsigned long N> constexpr unsigned long __ftl_span_x<array<T, N>> = N;
template <class R> constexpr auto __ftl_span_b(R& r) -> decltype(std::begin(r)) { return std::begin(r); }
template <class R> requires(!requires(R& r) { std::begin(r); }) constexpr auto __ftl_span_b(R& r) -> decltype(begin(r)) { return begin(r); }
template <class R> constexpr auto __ftl_span_end(R& r) -> decltype(std::end(r)) { return std::end(r); }
template <class R> requires(!requires(R& r) { std::end(r); }) constexpr auto __ftl_span_end(R& r) -> decltype(end(r)) { return end(r); }
template <class R> using __ftl_span_bt = decltype(__ftl_span_b(declval<R&>()));
template <class R, class T> concept __ftl_span_rng =
    !__ftl_span_ar<remove_cvref_t<R>> && !is_array_v<remove_cvref_t<R>> && !requires { typename remove_cvref_t<R>::__ftl_dyn; }
    && requires(R& r) { __ftl_span_end(r); } && __ftl_span_it<__ftl_span_bt<R>, T>
    && __ftl_rsized<R, __ftl_span_bt<R>, decltype(__ftl_span_end(declval<R&>()))>
    && (is_lvalue_reference_v<R> || is_const_v<T> || __ranges_enable_borrowed_range<remove_cvref_t<R>>);
template <class R> constexpr long __ftl_span_size(R& r) {
  if constexpr (__ftl_msize<R>) return (long)r.size();
  else if constexpr (__ftl_asize<R>) return (long)size(r);
  else return (long)(__ftl_span_end(r) - __ftl_span_b(r));
}
template <class T, unsigned long Extent = (unsigned long)-1>
struct span {
  using __ftl_lazy_members = void;
  using element_type = T;
  using __ftl_borrows = void;
  using __ftl_dyn = span<T>;
  using value_type = remove_cv_t<T>;
  using size_type = unsigned long;
  using difference_type = long;
  using pointer = T*;
  using const_pointer = const T*;
  using reference = T&;
  using const_reference = const T&;
  using iterator = T*;
  using const_iterator = const T*;
  using reverse_iterator = __ftl_rev<T>;
  using const_reverse_iterator = __ftl_rev<const T>;
  static constexpr unsigned long extent = Extent;
  T* __p = nullptr;
  __ftl_no_unique_address conditional_t<Extent == (unsigned long)-1, long, __ftl_span_n<Extent>> __n = 0;
  span() noexcept requires(Extent == 0 || Extent == (unsigned long)-1) {}
  template <class I> requires(__ftl_span_it<I, T>)
  constexpr explicit(Extent != dynamic_extent) span(I f, size_type n) : __p(to_address(f)), __n((long)n) {}
  template <class I, class E> requires(__ftl_span_it<I, T> && sized_sentinel_for<E, I> && !is_convertible_v<E, unsigned long>)
  constexpr explicit(Extent != dynamic_extent) span(I f, E l) : __p(to_address(f)), __n((long)(l - f)) {}
  template <unsigned long M> requires(Extent == dynamic_extent || Extent == M)
  constexpr span(type_identity_t<T> (&a)[M]) noexcept : __p(a), __n((long)M) {}
  template <class U, unsigned long M> requires(__ftl_span_elem<U, T> && (Extent == dynamic_extent || Extent == M))
  constexpr span(array<U, M>& a) noexcept : __p(a.data()), __n((long)M) {}
  template <class U, unsigned long M> requires(__ftl_span_elem<const U, T> && (Extent == dynamic_extent || Extent == M))
  constexpr span(const array<U, M>& a) noexcept : __p(a.data()), __n((long)M) {}
  template <class R> requires(__ftl_span_rng<R, T>)
  constexpr explicit(Extent != dynamic_extent) span(R&& r) : __p(to_address(__ftl_span_b(r))), __n(__ftl_span_size(r)) {}
  template <class U, unsigned long M> requires(__ftl_span_elem<U, T> && (Extent == dynamic_extent || M == dynamic_extent || Extent == M))
  constexpr explicit(Extent != dynamic_extent && M == dynamic_extent) span(const span<U, M>& s) noexcept : __p(s.data()), __n((long)s.size()) {}
  constexpr explicit(Extent != dynamic_extent) span(initializer_list<value_type> l) requires(__builtin_ftl_cxx26() && is_const_v<T>)
      : __p(l.begin()), __n((long)l.size()) {}
  T* begin() const noexcept { return __p; }
  T* end() const noexcept { return __p + __n; }
  __ftl_rev<T> rbegin() const noexcept { return __ftl_make_rev(__p + __n); }
  __ftl_rev<T> rend() const noexcept { return __ftl_make_rev(__p); }
  const T* cbegin() const noexcept { return __p; }
  const T* cend() const noexcept { return __p + __n; }
  __ftl_rev<const T> crbegin() const noexcept { return __ftl_make_rev((const T*)__p + __n); }
  __ftl_rev<const T> crend() const noexcept { return __ftl_make_rev((const T*)__p); }
  size_type size() const noexcept { return (size_type)__n; }
  size_type size_bytes() const noexcept { return (size_type)__n * sizeof(T); }
  bool empty() const noexcept { return __n == 0; }
  T* data() const noexcept { return __p; }
  T& operator[](long i) const { return __p[(__builtin_ftl_hardened() ? __ftl_hard_index((long)i, (long)__n) : (long)i)]; }
  T& at(size_type i) const {
    if (i >= (size_type)__n) __ftl_sv_range("span::at(%lu) out-of-range for span of size %lu", i, (size_type)__n);
    return __p[i];
  }
  T& front() const { return __p[(__builtin_ftl_hardened() ? __ftl_hard_index((long)0, (long)__n) : (long)0)]; }
  T& back() const { return __p[(__builtin_ftl_hardened() ? __ftl_hard_index((long)(__n - 1), (long)__n) : (long)(__n - 1))]; }
  span<T> first(long k) const noexcept { return span<T>(__p, (__builtin_ftl_hardened() ? __ftl_hard_index((long)k, (long)(__n + 1)) : (long)k)); }
  span<T> last(long k) const noexcept { return span<T>(__p + __n - (__builtin_ftl_hardened() ? __ftl_hard_index((long)k, (long)(__n + 1)) : (long)k), k); }
  span<T> subspan(long off, long k = -1) const noexcept {
    return span<T>(__p + (__builtin_ftl_hardened() ? __ftl_hard_index((long)off, (long)(__n + 1)) : (long)off), k < 0 ? __n - off : (__builtin_ftl_hardened() ? __ftl_hard_index((long)k, (long)(__n - off + 1)) : (long)k));
  }
  template <unsigned long N> span<T, N> first() const noexcept { return span<T, N>(__p, (long)N); }
  template <unsigned long N> span<T, N> last() const noexcept { return span<T, N>(__p + __n - (long)N, (long)N); }
  template <unsigned long Off, unsigned long N = (unsigned long)-1>
  span<T, N != (unsigned long)-1 ? N : Extent == (unsigned long)-1 ? Extent : Extent - Off> subspan() const noexcept {
    using S = span<T, N != (unsigned long)-1 ? N : Extent == (unsigned long)-1 ? Extent : Extent - Off>;
    return S(__p + Off, (unsigned long)(N == (unsigned long)-1 ? __n - (long)Off : (long)N));
  }
};
template <class I, class E> requires(contiguous_iterator<I>) span(I, E) -> span<remove_reference_t<iter_reference_t<I>>>;
template <class T, unsigned long N> span(T (&)[N]) -> span<T, N>;
template <class R> struct __ftl_span_e {};
template <class R> requires(contiguous_iterator<__ftl_span_bt<R>>)
struct __ftl_span_e<R> { using type = remove_reference_t<iter_reference_t<__ftl_span_bt<R>>>; };
template <class R> span(R&&) -> span<typename __ftl_span_e<R>::type, __ftl_span_x<remove_cvref_t<R>>>;
enum class byte : unsigned char;
template <class T, unsigned long E> span<const byte, E == (unsigned long)-1 ? E : E * sizeof(T)> as_bytes(span<T, E> s) {
  return span<const byte, E == (unsigned long)-1 ? E : E * sizeof(T)>((const byte*)s.data(), s.size_bytes());
}
template <class T, unsigned long E> requires(!is_const_v<T>) span<byte, E == (unsigned long)-1 ? E : E * sizeof(T)> as_writable_bytes(span<T, E> s) {
  return span<byte, E == (unsigned long)-1 ? E : E * sizeof(T)>((byte*)s.data(), s.size_bytes());
}
//@section unordered_map unordered_set functional thread optional string_view
#ifdef __FTL_STRICT_STD
template <class T> requires is_same_v<T, string_view> unsigned long __ftl_hash(T s) { return __ftl_hash_bytes(s.__p, s.__n); }
#else
template <class T> requires is_same_v<T, string_view> unsigned long __ftl_hash(T s) { return __ftl_hash_str(s.__p, s.__n); }
#endif
//@section unordered_map unordered_set
template <class K, class V, class H, class E, class X, class P> unsigned long erase_if(unordered_map<K, V, H, E, X>& m, P p) { return (unsigned long)m.__erase_if(p); }
template <class K, class H, class E, class X, class P> unsigned long erase_if(unordered_set<K, H, E, X>& s, P p) { return (unsigned long)s.__erase_if(p); }
//@section *
[[ftl::hooks(lib_destroy_fwd = __ftl_destroy_fwd)]];
typedef decltype(nullptr) nullptr_t;
#if defined(__APPLE__)
using max_align_t = long double;
#else
struct max_align_t {
  long long __ll;
  alignas(16) long double __ld;
};
#endif
template <class T> void __ftl_destroy_fwd(T* p, long n) {
  for (long i = 0; i < n; i++) p[i].~T();
}
[[ftl::hooks(lib_print_to = __ftl_print_to)]];
[[noreturn]] inline void __ftl_print_error();
int __ftl_fd_write_nl(FILE* fp, const char* s, long n);
inline void __ftl_print_to(FILE* f, const string& s, int nl) {
  if (nl ? !__ftl_fd_write_nl(f, s.data(), (long)s.size()) : fwrite(s.c_str(), 1, s.size(), f) != s.size())
    __ftl_print_error();
}
typedef long streamsize;
typedef long streamoff;
typedef long streampos;
typedef long wstreampos, u8streampos, u16streampos, u32streampos;
template <class State> using fpos = long;
inline string operator""s(const char* s, unsigned long n) { return string(s, n); }
template <class C, class P> requires requires(C& c) { c.begin() + 1; } auto erase_if(C& c, P p) {
  long n = c.size(), w = 0;
  for (long i = 0; i < n; i++)
    if (!p(c[i])) {
      if (w != i) c[w] = std::move(c[i]);
      w++;
    }
  c.erase(c.begin() + w, c.end());
  return (decltype(c.size()))(n - w);
}
template <class C, class T> auto erase(C& c, const T& v) {
  long n = c.size(), w = 0;
  for (long i = 0; i < n; i++)
    if (!(c[i] == v)) {
      if (w != i) c[w] = std::move(c[i]);
      w++;
    }
  c.erase(c.begin() + w, c.end());
  return (decltype(c.size()))(n - w);
}
