// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

//@section algorithm numeric iterator functional utility charconv system_error filesystem fstream thread
template <class It, class It2, class P = __ftl_eq_pred> It find_first_of(It f, It l, It2 sf, It2 sl, P p = P()) {
  for (; f != l; ++f)
    for (It2 k = sf; k != sl; ++k)
      if (p(*f, *k)) return f;
  return l;
}
template <class A, class B, class O, class F> O transform(A f1, A l1, B f2, O out, F op) {
  for (; f1 != l1; ++f1, (void)++f2, ++out) *out = op(*f1, *f2);
  return out;
}
template <class It, class P> It find_if_not(It f, It l, P p) {
  for (; f != l; ++f)
    if (!p(*f)) return f;
  return l;
}
template <class It, class It2, class P = __ftl_eq_pred> It find_end(It f, It l, It2 sf, It2 sl, P p = P()) {
  if (sf == sl) return l;
  if constexpr (__ftl_rand_it<It> && __ftl_rand_it<It2>) {
    long n = sl - sf;
    for (It at = l; at - f >= n; --at) {
      It a = at;
      It2 b = sl;
      while (b != sf && p(*(a - 1), *(b - 1))) --a, (void)--b;
      if (b == sf) return at - n;
    }
    return l;
  }
  It res = l;
  for (;; ++f) {
    It a = f;
    It2 b = sf;
    for (;; ++a, (void)++b) {
      if (b == sl) { res = f; break; }
      if (a == l) return res;
      if (!p(*a, *b)) break;
    }
  }
  return res;
}
template <class It, class Size, class T, class P = __ftl_eq_pred> It search_n(It f, It l, Size count, const T& v, P p = P()) {
  if (count <= 0) return f;
  const unsigned long n = count;
  if constexpr (__ftl_rand_it<It>) if (n > 1) {
    for (It seen = f; (unsigned long)(l - f) >= n;) {
      It end = f + (long)n, a = end;
      while (a != seen && p(*(a - 1), v)) --a;
      if (a == seen) return f;
      f = a, seen = end;
    }
    return l;
  }
  for (; f != l; ++f) {
    if (!p(*f, v)) continue;
    It s = f;
    for (unsigned long c = 1;; ++c) {
      if (c == n) return s;
      if (++f == l) return l;
      if (!p(*f, v)) break;
    }
  }
  return l;
}
template <class It, class O, class T> O replace_copy(It f, It l, O out, const T& a, const T& b) {
  for (; f != l; ++f, (void)++out)
    if (*f == a) *out = b;
    else *out = *f;
  return out;
}
template <class It, class O, class P, class T> O replace_copy_if(It f, It l, O out, P p, const T& b) {
  for (; f != l; ++f, (void)++out)
    if (p(*f)) *out = b;
    else *out = *f;
  return out;
}
template <class It, class P> bool is_partitioned(It f, It l, P p) {
  for (; f != l && p(*f); ++f) {}
  if (f == l) return true;
  while (++f != l)
    if (p(*f)) return false;
  return true;
}
template <class It, class O1, class O2, class P> pair<O1, O2> partition_copy(It f, It l, O1 a, O2 b, P p) {
  for (; f != l; ++f) {
    if (p(*f)) { *a = *f; ++a; }
    else { *b = *f; ++b; }
  }
  return pair<O1, O2>(a, b);
}
template <class It, class P> It partition_point(It f, It l, P p) { return __ftl_bound_search(f, l, p); }
template <class It, class R, class C> R partial_sort_copy(It f, It l, R rf, R rl, C c) {
  typedef __ftl_val_t<R> V;
  long cap = rl - rf, k = 0;
  for (; k < cap && f != l; ++f, ++k) *(rf + k) = *f;
  if (k == 0) return rf;
  __ftl_heap_build<V>(rf, k, c);
  for (; f != l; ++f)
    if (c(*f, *rf)) {
      *rf = *f;
      V v = static_cast<V&&>(*rf);
      __ftl_heap_down<V>(rf, 0, k, static_cast<V&&>(v), c);
    }
  __ftl_heap_drain<V>(rf, k, c);
  return rf + k;
}
template <class It, class R> R partial_sort_copy(It f, It l, R rf, R rl) { return partial_sort_copy(f, l, rf, rl, __ftl_lt()); }
template <class It, class C> It is_heap_until(It f, It l, C c) { return f + __ftl_heap_extent(f, l - f, c); }
template <class It> It is_heap_until(It f, It l) { return is_heap_until(f, l, __ftl_lt()); }
template <class It, class S, class O, class G> O __ftl_sample(It f, S l, O out, long n, G&& g) {
  constexpr bool multipass = [] {
    if constexpr (requires { typename It::iterator_concept; })
      return is_base_of_v<forward_iterator_tag, typename It::iterator_concept>;
    else if constexpr (requires { typename iterator_traits<It>::iterator_category; })
      return is_base_of_v<forward_iterator_tag, typename iterator_traits<It>::iterator_category>;
    else return false;
  }();
  if (n <= 0) return out;
  if constexpr (multipass) {
    long unseen = 0;
    for (It i = f; i != l; ++i) unseen++;
    long need = n;
    for (; need > 0 && f != l; ++f, unseen--)
      if ((long)__ftl_uniform_u(g, (unsigned long)(unseen - 1)) < need) {
        *out = *f;
        ++out;
        need--;
      }
    return out;
  } else {
    long kept = 0;
    for (; kept < n && f != l; ++f) out[kept++] = *f;
    for (long seen = kept; f != l; ++f) {
      seen++;
      long j = (long)__ftl_uniform_u(g, (unsigned long)(seen - 1));
      if (j < n) out[j] = *f;
    }
    return out + kept;
  }
}
template <class It, class O, class G> O sample(It f, It l, O out, long n, G&& g) { return __ftl_sample(f, l, out, n, g); }
template <class T> struct make_unsigned;
template <class T> requires(is_arithmetic_v<T> && !is_same_v<T, bool>) T midpoint(T a, T b) {
  if constexpr ((T)0.5 != 0) {
    T lo = numeric_limits<T>::min() * 2, hi = numeric_limits<T>::max() / 2;
    T aa = a < 0 ? -a : a, ab = b < 0 ? -b : b;
    if (aa <= hi && ab <= hi) return (a + b) / 2;
    if (aa < lo) return a + b / 2;
    if (ab < lo) return a / 2 + b;
    return a / 2 + b / 2;
  } else {
    using U = typename make_unsigned<T>::type;
    return a <= b ? (T)(a + (T)((U)((U)b - (U)a) / 2)) : (T)(a - (T)((U)((U)a - (U)b) / 2));
  }
}
template <class T> requires is_object_v<T> T* midpoint(T* a, T* b) { return a + (b - a) / 2; }
inline double lerp(double a, double b, double t) {
  if ((a <= 0 && b >= 0) || (a >= 0 && b <= 0)) return t * b + (1 - t) * a;
  if (t == 1) return b;
  double x = a + t * (b - a);
  return (t > 1) == (b > a) ? (b < x ? x : b) : (x < b ? x : b);
}
template <class It, class C> pair<It, It> minmax_element(It first, It last, C cmp) {
  It lo = first, hi = first;
  if (first == last || ++first == last) return pair<It, It>(lo, hi);
  if (cmp(*first, *lo)) lo = first;
  else hi = first;
  while (++first != last) {
    It i = first;
    if (++first == last) {
      if (cmp(*i, *lo)) lo = i;
      else if (!cmp(*i, *hi)) hi = i;
      break;
    }
    if (cmp(*first, *i)) {
      if (cmp(*first, *lo)) lo = first;
      if (!cmp(*i, *hi)) hi = i;
    } else {
      if (cmp(*i, *lo)) lo = i;
      if (!cmp(*first, *hi)) hi = first;
    }
  }
  return pair<It, It>(lo, hi);
}
template <class It, class T, class R, class U> T transform_reduce(It first, It last, T init, R reduce, U transform) {
  return __ftl_transform_reduce(first, last, init, reduce, transform);
}
template <class I1, class I2, class T, class R, class M> T transform_reduce(I1 f1, I1 l1, I2 f2, T init, R reduce, M mul) {
  return __ftl_transform_reduce2(f1, l1, f2, init, reduce, mul);
}
//@section algorithm numeric iterator functional utility charconv system_error filesystem fstream thread future mutex condition_variable shared_mutex stop_token locale ios iomanip sstream iostream istream ostream streambuf syncstream spanstream format print
enum class errc {
  address_family_not_supported = 97, address_in_use = 98, address_not_available = 99, already_connected = 106,
  argument_list_too_long = 7, argument_out_of_domain = 33, bad_address = 14, bad_file_descriptor = 9,
  bad_message = 74, broken_pipe = 32, connection_aborted = 103, connection_already_in_progress = 114,
  connection_refused = 111, connection_reset = 104, cross_device_link = 18, destination_address_required = 89,
  device_or_resource_busy = 16, directory_not_empty = 39, executable_format_error = 8, file_exists = 17,
  file_too_large = 27, filename_too_long = 36, function_not_supported = 38, host_unreachable = 113,
  identifier_removed = 43, illegal_byte_sequence = 84, inappropriate_io_control_operation = 25, interrupted = 4,
  invalid_argument = 22, invalid_seek = 29, io_error = 5, is_a_directory = 21, message_size = 90, network_down = 100,
  network_reset = 102, network_unreachable = 101, no_buffer_space = 105, no_child_process = 10, no_link = 67,
  no_lock_available = 37, no_message_available = 61, no_message = 42, no_protocol_option = 92,
  no_space_on_device = 28, no_stream_resources = 63, no_such_device_or_address = 6, no_such_device = 19,
  no_such_file_or_directory = 2, no_such_process = 3, not_a_directory = 20, not_a_socket = 88, not_a_stream = 60,
  not_connected = 107, not_enough_memory = 12, not_supported = 95, operation_canceled = 125,
  operation_in_progress = 115, operation_not_permitted = 1, operation_not_supported = 95, operation_would_block = 11,
  owner_dead = 130, permission_denied = 13, protocol_error = 71, protocol_not_supported = 93,
  read_only_file_system = 30, resource_deadlock_would_occur = 35, resource_unavailable_try_again = 11,
  result_out_of_range = 34, state_not_recoverable = 131, stream_timeout = 62, text_file_busy = 26, timed_out = 110,
  too_many_files_open_in_system = 23, too_many_files_open = 24, too_many_links = 31,
  too_many_symbolic_link_levels = 40, value_too_large = 75, wrong_protocol_type = 91
};
//@section algorithm numeric iterator functional utility charconv system_error filesystem fstream thread
struct from_chars_result {
  const char* ptr;
  errc ec;
  friend bool operator==(const from_chars_result& a, const from_chars_result& b) { return a.ptr == b.ptr && a.ec == b.ec; }
};
struct to_chars_result {
  char* ptr;
  errc ec;
  friend bool operator==(const to_chars_result& a, const to_chars_result& b) { return a.ptr == b.ptr && a.ec == b.ec; }
};
enum class chars_format { scientific = 1, fixed = 2, hex = 4, general = 3 };
constexpr chars_format operator|(chars_format a, chars_format b) { return chars_format((int)a | (int)b); }
constexpr chars_format operator&(chars_format a, chars_format b) { return chars_format((int)a & (int)b); }
constexpr chars_format operator^(chars_format a, chars_format b) { return chars_format((int)a ^ (int)b); }
constexpr chars_format operator~(chars_format a) { return chars_format(~(int)a); }
constexpr chars_format& operator|=(chars_format& a, chars_format b) { return a = a | b; }
constexpr chars_format& operator&=(chars_format& a, chars_format b) { return a = a & b; }
constexpr chars_format& operator^=(chars_format& a, chars_format b) { return a = a ^ b; }
int __ftl_u64_base(unsigned long v, int base, char* p);
int __ftl_u64_dec_fast(unsigned long v, char* p);
int __ftl_u128_dec(unsigned long lo, unsigned long hi, char* p);
long __ftl_parse_u64(const char* f, const char* l, int base, unsigned long* out, int* ovf);
int __ftl_shortest_f64(double d, int fmt, char* p);
int __ftl_shortest_f32(double d, int fmt, char* p);
long __ftl_parse_double(const char* f, const char* l, int fl, double* out);
__attribute__((always_inline)) inline unsigned long __ftl_dec_prefix8(const char* p, long len) {
  unsigned long w;
  if (len >= 8) {
    memcpy(&w, p, 8);
  } else {
    unsigned lo, hi;
    memcpy(&lo, p, 4);
    memcpy(&hi, p + len - 4, 4);
    w = lo | (unsigned long)hi << (8 * (len - 4));
  }
  unsigned long a = w - 0x3030303030303030UL;
  unsigned long bad = (a | (a + 0x7676767676767676UL)) & 0x8080808080808080UL;
  int n = bad ? __builtin_ctzl(bad) >> 3 : 8;
  if (n == 0) return 0;
  a <<= 64 - 8 * n;
  a = (a * 10 + (a >> 8)) & 0x00ff00ff00ff00ffUL;
  a = (a * 100 + (a >> 16)) & 0x0000ffff0000ffffUL;
  return ((a * 10000 + (a >> 32)) & 0xffffffffUL) << 4 | (unsigned long)n;
}
template <class T> requires(is_integral_v<T> && !is_same_v<T, bool>) from_chars_result from_chars(const char* f, const char* l, T& value, int base = 10) {
  from_chars_result r;
  r.ptr = f;
  r.ec = errc::invalid_argument;
  const char* p = f;
  bool neg = false;
  if ((T)-1 < (T)0 && p < l && *p == '-') {
    neg = true;
    ++p;
  }
  if constexpr (sizeof(T) > 8) {
    unsigned __int128 w = 0, lim = (T)-1 < (T)0 ? ((unsigned __int128)1 << 127) - !neg : ~(unsigned __int128)0;
    bool over = false;
    const char* q = p;
    for (unsigned c, d; q < l; ++q) {
      c = (unsigned)*q, d = c - '0' < 10 ? c - '0' : (c | 32) - 'a' < 26 ? (c | 32) - 'a' + 10 : 99;
      if (d >= (unsigned)base) break;
      over |= w > (lim - d) / (unsigned)base, w = w * (unsigned)base + d;
    }
    if (q == p) return r;
    r.ptr = q;
    r.ec = over ? errc::result_out_of_range : errc();
    if (!over) value = neg ? (T)(0 - w) : (T)w;
    return r;
  }
  unsigned long u = 0;
  int ovf = 0;
  long nd;
  const char* q = p;
  unsigned long a = 0;
  if (base == 10) {
    if (l - p >= 4) {
      unsigned long r8 = __ftl_dec_prefix8(p, l - p);
      q = p + (r8 & 15), a = r8 >> 4;
    }
    const char* e = l - p > 19 ? p + 19 : l;
    while (q < e && (unsigned)(*q - '0') < 10) a = a * 10 + (unsigned)(*q++ - '0');
  }
  if (base == 10 && (q != p + 19 || q == l || (unsigned)(*q - '0') >= 10)) nd = q - p, u = a;
  else nd = __ftl_parse_u64(p, l, base, &u, &ovf);
  if (nd == 0) return r;
  r.ptr = p + nd;
  int bits = (int)sizeof(T) * 8;
  unsigned long lim;
  if ((T)-1 < (T)0) lim = (1UL << (bits - 1)) - 1 + (neg ? 1 : 0);
  else lim = bits >= 64 ? ~0UL : (1UL << bits) - 1;
  if (ovf || u > lim) {
    r.ec = errc::result_out_of_range;
    return r;
  }
  value = neg ? (T)(0UL - u) : (T)u;
  r.ec = errc();
  return r;
}
inline from_chars_result __ftl_od_fc_double(const char* f, const char* l, double& value, int to_float = 0) {
  double v;
  long n = __ftl_parse_double(f, l, to_float, &v);
  if (n > 0) value = v;
  return {f + (n < 0 ? -n : n), n > 0 ? errc() : n ? errc::result_out_of_range : errc::invalid_argument};
}
inline from_chars_result from_chars(const char* f, const char* l, double& value) { return __ftl_od_fc_double(f, l, value); }
inline from_chars_result from_chars(const char* f, const char* l, float& value) {
  double d;
  from_chars_result r = __ftl_od_fc_double(f, l, d, 1);
  if (r.ec == errc()) value = (float)d;
  return r;
}
inline to_chars_result __ftl_tc_put(char* f, char* l, const char* buf, int n) {
  to_chars_result r;
  if (n > l - f) {
    r.ptr = l;
    r.ec = errc::value_too_large;
    return r;
  }
  memcpy(f, buf, n);
  r.ptr = f + n;
  r.ec = errc();
  return r;
}
template <class T> to_chars_result __ftl_to_chars_any(char* f, char* l, T value, int base) {
  if constexpr (sizeof(T) > 8) {
    char b[129], *p = b + 129;
    unsigned __int128 w = (T)-1 < (T)0 && value < 0 ? 0 - (unsigned __int128)value : (unsigned __int128)value;
    if (base == 10) {
      int n = __ftl_u128_dec((unsigned long)w, (unsigned long)(w >> 64), b + 1);
      if ((T)-1 < (T)0 && value < 0) return b[0] = '-', __ftl_tc_put(f, l, b, n + 1);
      return __ftl_tc_put(f, l, b + 1, n);
    }
    do *--p = "0123456789abcdefghijklmnopqrstuvwxyz"[(int)(w % (unsigned)base)];
    while (w /= (unsigned)base);
    if ((T)-1 < (T)0 && value < 0) *--p = '-';
    return __ftl_tc_put(f, l, p, (int)(b + 129 - p));
  }
  char buf[72];
  int n = 0;
  unsigned long u;
  if ((T)-1 < (T)0 && value < 0) {
    buf[0] = '-';
    n = 1;
    u = 0UL - (unsigned long)(long)value;
  } else {
    u = (unsigned long)value;
  }
  if (base == 10 && (l - f >= 21 || (l - f >= n + 10 && u < 10000000000UL))) {
    char* p = f;
    if (n) *p++ = '-';
    to_chars_result r;
    r.ptr = p + __ftl_u64_dec_fast(u, p);
    r.ec = errc();
    return r;
  }
  if ((base & (base - 1)) == 0) {
    constexpr short inv[] = {0, 2048, 1024, 683, 512, 410};
    int sh = __builtin_ctz(base), nd = (64 - __builtin_clzl(u | 1) + sh - 1) * inv[sh] >> 11;
    if (n + nd > l - f) return {l, errc::value_too_large};
    char* p = f + n;
    if (n) *f = '-';
    for (char* q = p + nd; q != p; u >>= sh) *--q = "0123456789abcdefghijklmnopqrstuvwxyz"[u & (unsigned)(base - 1)];
    return {p + nd, errc()};
  }
  n += __ftl_u64_base(u, base, buf + n);
  return __ftl_tc_put(f, l, buf, n);
}
template <class T> requires(is_integral_v<T> && !is_same_v<T, bool>) inline to_chars_result to_chars(char* f, char* l, T value, int base = 10) {
  if (base == 10 && (value >= 0 || (T)-1 > (T)0) && value < 100 && l - f >= 2) {
    unsigned v = (unsigned)value;
    to_chars_result r;
    r.ec = errc();
    if (v < 10) {
      *f = (char)('0' + v);
      r.ptr = f + 1;
      return r;
    }
    unsigned q = v / 10;
    f[0] = (char)('0' + q);
    f[1] = (char)('0' + (v - q * 10));
    r.ptr = f + 2;
    return r;
  }
  return __ftl_to_chars_any(f, l, value, base);
}
inline to_chars_result __ftl_od_tc_short(char* f, char* l, double v, bool isf) {
  char buf[40];
  return __ftl_tc_put(f, l, buf, isf ? __ftl_shortest_f32(v, 0, buf) : __ftl_shortest_f64(v, 0, buf));
}
inline to_chars_result to_chars(char* f, char* l, double v) { return __ftl_od_tc_short(f, l, v, false); }
inline to_chars_result to_chars(char* f, char* l, float v) { return __ftl_od_tc_short(f, l, v, true); }
//@section charconv
int __ftl_shortest_ld(const void* lv, int fmt, char* p);
void __ftl_sink_open_n(void* save, char* buf, long n);
long __ftl_sink_end(void* save);
inline to_chars_result __ftl_od_tc_fmt(char* f, char* l, double v, const long double* ld, chars_format fmt, int prec,
                                    bool isf, char* buf = nullptr) {
  if (prec < 0 && fmt != chars_format::hex)
    return __ftl_tc_put(f, l, buf, ld ? __ftl_shortest_ld(ld, (int)fmt, buf)
                                   : isf ? __ftl_shortest_f32(v, (int)fmt, buf)
                                         : __ftl_shortest_f64(v, (int)fmt, buf));
  int t = fmt == chars_format::hex ? 'a' : fmt == chars_format::fixed ? 'f' : fmt == chars_format::scientific ? 'e' : 'g';
  long save[16];
  __ftl_sink_open_n(save, f, l - f);
  if (ld) __ftl_fmt_ldp(ld, ' ', 0, 0, 0, 0, 0, prec, t);
  else if (isf) __ftl_fmt_f32(v, ' ', 0, 0, 0, 0, 0, prec, t);
  else __ftl_fmt_f64(v, ' ', 0, 0, 0, 0, 0, prec, t);
  long k = __ftl_sink_end(save);
  if (k > l - f) return {l, errc::value_too_large};
  return {f + k, errc()};
}
inline to_chars_result to_chars(char* f, char* l, double v, chars_format fmt) {
  char buf[400];
  return __ftl_od_tc_fmt(f, l, v, nullptr, fmt, -1, false, buf);
}
inline to_chars_result to_chars(char* f, char* l, float v, chars_format fmt) {
  char buf[400];
  return __ftl_od_tc_fmt(f, l, v, nullptr, fmt, -1, true, buf);
}
inline to_chars_result to_chars(char* f, char* l, double v, chars_format fmt, int prec) {
  return __ftl_od_tc_fmt(f, l, v, nullptr, fmt, prec < 0 ? (fmt == chars_format::hex ? -1 : 6) : prec, false);
}
inline to_chars_result to_chars(char* f, char* l, float v, chars_format fmt, int prec) {
  return __ftl_od_tc_fmt(f, l, v, nullptr, fmt, prec < 0 ? (fmt == chars_format::hex ? -1 : 6) : prec, true);
}
inline to_chars_result to_chars(char* f, char* l, long double v) { return to_chars(f, l, v, chars_format{}); }
inline to_chars_result to_chars(char* f, char* l, long double v, chars_format fmt) {
  char buf[5000];
  return __ftl_od_tc_fmt(f, l, 0, &v, fmt, -1, false, buf);
}
inline to_chars_result to_chars(char* f, char* l, long double v, chars_format fmt, int prec) {
  return __ftl_od_tc_fmt(f, l, 0, &v, fmt, prec < 0 ? (fmt == chars_format::hex ? -1 : 6) : prec, false);
}
int __ftl_od_sf_2s(_Float128 x, int p, int emin, int fmt, char* out);
unsigned long __ftl_od_f128_chars(char* out, unsigned long cap, _Float128 x, int type, int prec, int flags);
long __ftl_od_sf_parse(const char* f, const char* l, int fmt, int p, _Float128* out);
template <class T> requires(is_same_v<T, _Float16> || is_same_v<T, __bf16> || is_same_v<T, _Float128>)
inline constexpr int __ftl_sf_prec = is_same_v<T, _Float16> ? 11 : is_same_v<T, __bf16> ? 8 : 113;
template <class T, int P = __ftl_sf_prec<T>> to_chars_result to_chars(char* f, char* l, T v, chars_format fmt = {}) {
  char b[5000];
  return __ftl_tc_put(f, l, b, __ftl_od_sf_2s(v, P, P == 11 ? -14 : P == 8 ? -126 : -16382, (int)fmt, b));
}
template <class T, int P = __ftl_sf_prec<T>> to_chars_result to_chars(char* f, char* l, T v, chars_format fmt, int prec) {
  if constexpr (P < 113) return to_chars(f, l, (float)v, fmt, prec);
  int t = fmt == chars_format::hex ? 'a' : fmt == chars_format::fixed ? 'f' : fmt == chars_format::scientific ? 'e' : 'g';
  if (prec < 0 && t == 'a') return to_chars(f, l, v, fmt);
  unsigned long n = __ftl_od_f128_chars(f, l - f, v, t, prec < 0 ? 6 : prec, 0);
  if (n > (unsigned long)(l - f)) return {l, errc::value_too_large};
  return {f + n, errc()};
}
template <class T, int P = __ftl_sf_prec<T>>
from_chars_result from_chars(const char* f, const char* l, T& value, chars_format fmt = chars_format::general) {
  _Float128 r;
  long n = __ftl_od_sf_parse(f, l, (int)fmt, P, &r);
  if (n > 0) value = (T)r;
  return {f + (n < 0 ? -n : n), n > 0 ? errc() : n ? errc::result_out_of_range : errc::invalid_argument};
}
template <class T, class F = conditional_t<sizeof(T) == 4, float, double>> requires(is_same_v<T, _Float32> || is_same_v<T, _Float64>)
from_chars_result from_chars(const char* f, const char* l, T& value, chars_format fmt = chars_format::general) {
  F x;
  from_chars_result r = from_chars(f, l, x, fmt);
  if (r.ec == errc()) value = x;
  return r;
}
inline from_chars_result __ftl_fc_hex(const char* f, const char* l, double& value, int bits, int emin, int emax) {
  from_chars_result r{f, errc::invalid_argument};
  const char* p = f;
  bool neg = p != l && *p == '-', sticky = false, any = false, dot = false;
  if (neg) ++p;
  unsigned long mant = 0;
  long e2 = 0;
  for (; p != l; ++p) {
    int c = *p, dg = __ftl_hexval(c);
    if (c == '.' && !dot) {
      dot = true;
      continue;
    }
    if (dg < 0) break;
    any = true;
    if (mant >> 60) sticky |= dg != 0, e2 += dot ? 0 : 4;
    else mant = mant * 16 + dg, e2 -= dot ? 4 : 0;
  }
  if (!any) return r;
  if (p != l && (*p | 32) == 'p') {
    const char* q = p + 1;
    bool eneg = q != l && *q == '-';
    if (q != l && (*q == '-' || *q == '+')) ++q;
    if (q != l && *q >= '0' && *q <= '9') {
      long pe = 0;
      for (; q != l && *q >= '0' && *q <= '9'; ++q)
        if (pe < 100000000) pe = pe * 10 + (*q - '0');
      e2 += eneg ? -pe : pe, p = q;
    }
  }
  r.ptr = p, r.ec = errc();
  double v = 0;
  if (mant) {
    int lz = __builtin_clzl(mant);
    mant <<= lz;
    long e = e2 - lz + 63;
    int keep = e < emin ? bits - (int)(emin - e < 100 ? emin - e : 100) : bits, shift = 64 - keep;
    if (e > emax || shift > 64) return r.ec = errc::result_out_of_range, r;
    unsigned long q = shift == 64 ? 0 : mant >> shift, half = 1UL << (shift - 1), rem = shift == 64 ? mant : mant & (2 * half - 1);
    if (rem > half || (rem == half && (sticky || (q & 1)))) ++q;
    v = ldexp((double)q, (int)(e - keep + 1));
    if (q == 0 || v - v != 0 || (bits == 24 && v > 3.4028234663852886e38)) return r.ec = errc::result_out_of_range, r;
  }
  value = neg ? -v : v;
  return r;
}
inline from_chars_result __ftl_od_fc_fmt(const char* f, const char* l, double& value, chars_format fmt, int bits) {
  if (fmt == chars_format::general) return __ftl_od_fc_double(f, l, value, bits == 24);
  const char* p = f;
  if (p != l && *p == '-') ++p;
  if (p != l && ((*p | 32) == 'i' || (*p | 32) == 'n')) return __ftl_od_fc_double(f, l, value, bits == 24);
  if (fmt == chars_format::hex) return __ftl_fc_hex(f, l, value, bits, bits == 24 ? -126 : -1022, bits == 24 ? 127 : 1023);
  while (p != l && *p >= '0' && *p <= '9') ++p;
  if (p != l && *p == '.')
    for (++p; p != l && *p >= '0' && *p <= '9';) ++p;
  if (fmt == chars_format::fixed) return __ftl_od_fc_double(f, p, value, bits == 24);
  if (p == l || (*p | 32) != 'e') return from_chars_result{f, errc::invalid_argument};
  const char* q = p + 1;
  if (q != l && (*q == '-' || *q == '+')) ++q;
  if (q == l || *q < '0' || *q > '9') return from_chars_result{f, errc::invalid_argument};
  return __ftl_od_fc_double(f, l, value, bits == 24);
}
inline from_chars_result from_chars(const char* f, const char* l, double& value, chars_format fmt) { return __ftl_od_fc_fmt(f, l, value, fmt, 53); }
inline from_chars_result __ftl_od_fc_ld(const char* f, const char* l, long double& value, chars_format fmt) {
  double d;
  from_chars_result r = fmt == chars_format::general ? __ftl_od_fc_double(f, l, d) : __ftl_od_fc_fmt(f, l, d, fmt, 53);
  if (r.ec == errc::invalid_argument) return r;
  long n = r.ptr - f;
  char b[256], *t = n > 200 ? (char*)malloc((unsigned long)n + 4) : b, *p = t;
  if (!t) {
    if (r.ec == errc()) value = d;
    return r;
  }
  bool special = (*f | 32) == 'i' || (*f | 32) == 'n' || (*f == '-' && n > 1 && ((f[1] | 32) == 'i' || (f[1] | 32) == 'n'));
  const char* s = f;
  if (fmt == chars_format::hex && !special) {
    if (*s == '-') *p++ = *s++;
    *p++ = '0', *p++ = 'x';
  }
  __builtin_memcpy(p, s, (unsigned long)(r.ptr - s));
  p[r.ptr - s] = 0;
  long double v = strtold(t, nullptr);
  if (t != b) free(t);
  bool zero = true;
  for (const char* q = f; q != r.ptr && (*q < 'a' || fmt == chars_format::hex) && (fmt == chars_format::hex || (*q | 32) != 'e') && *q != 'p' && *q != 'P'; ++q)
    if ((*q >= '1' && *q <= '9') || (fmt == chars_format::hex && ((*q | 32) >= 'a' && (*q | 32) <= 'f'))) zero = false;
  if (!special && ((v == 0 && !zero) || v - v != 0)) r.ec = errc::result_out_of_range;
  else r.ec = errc(), value = v;
  return r;
}
inline from_chars_result from_chars(const char* f, const char* l, long double& value, chars_format fmt = chars_format::general) {
  return __ftl_od_fc_ld(f, l, value, fmt);
}
inline from_chars_result from_chars(const char* f, const char* l, float& value, chars_format fmt) {
  double d;
  from_chars_result r = __ftl_od_fc_fmt(f, l, d, fmt, 24);
  if (r.ec == errc()) value = (float)d;
  return r;
}
//@section algorithm numeric iterator functional utility charconv system_error filesystem fstream

template <class It, class O, class P> O copy_if(It first, It last, O out, P p) {
  for (; first != last; ++first)
    if (p(*first)) { *out = *first; ++out; }
  return out;
}
template <class It, class P> It remove_if(It first, It last, P p) {
  for (; first != last && !p(*first); ++first) {}
  if (first == last) return first;
  It out = first;
  for (++first; first != last; ++first)
    if (!p(*first)) { *out = static_cast<remove_reference_t<decltype(*first)>&&>(*first); ++out; }
  return out;
}
template <class It, class T> It remove(It first, It last, const T& v) {
  for (; first != last && !(*first == v); ++first) {}
  if (first == last) return first;
  It out = first;
  for (++first; first != last; ++first)
    if (!(*first == v)) { *out = static_cast<remove_reference_t<decltype(*first)>&&>(*first); ++out; }
  return out;
}
template <class It, class T> void replace(It first, It last, const T& a, const T& b) {
  for (; first != last; ++first)
    if (*first == a) *first = b;
}
template <class It> pair<It, It> minmax_element(It first, It last) {
  if constexpr (__ftl_int_ptr_v<It>) {
    if (last - first >= 16) {
      decltype(+*first) lv = *first, hv = *first;
      for (It p = first + 1; p != last; ++p) lv = *p < lv ? *p : lv, hv = hv < *p ? *p : hv;
      It h = last;
      while (!(*--h == hv)) {}
      return pair<It, It>(find(first, last, lv), h);
    }
  }
  return std::minmax_element(first, last, [](auto&& a, auto&& b) { return a < b; });
}
template <class T> const T& as_const(T& t) { return t; }
template <class T> void as_const(const T&&) = delete;
[[noreturn]] inline void unreachable() { __builtin_unreachable(); }
template <class T, class U> using __ftl_like_t = conditional_t<is_const_v<remove_reference_t<T>>, const remove_reference_t<U>, remove_reference_t<U>>;
template <class T, class U> using __ftl_fwd_like_t = conditional_t<is_lvalue_reference_v<T&&>, __ftl_like_t<T, U>&, __ftl_like_t<T, U>&&>;
template <class T, class U> constexpr __ftl_fwd_like_t<T, U> forward_like(U&& x) noexcept {
  return static_cast<__ftl_fwd_like_t<T, U>>(x);
}
template <class T, class U = T>
T exchange(T& obj, U&& v) noexcept(is_nothrow_move_constructible_v<T> && is_nothrow_assignable_v<T&, U>) {
  T old = static_cast<T&&>(obj);
  obj = static_cast<U&&>(v);
  return old;
}
template <class A, class B, class O, class C = __ftl_lt> O set_union(A f1, A l1, B f2, B l2, O out, C c = C()) {
  while (f1 != l1 && f2 != l2) {
    if (c(*f1, *f2)) { *out = *f1; ++f1; }
    else if (c(*f2, *f1)) { *out = *f2; ++f2; }
    else { *out = *f1; ++f1; ++f2; }
    ++out;
  }
  for (; f1 != l1; ++f1, (void)++out) *out = *f1;
  for (; f2 != l2; ++f2, (void)++out) *out = *f2;
  return out;
}
template <class A, class B, class O, class C = __ftl_lt> O set_intersection(A f1, A l1, B f2, B l2, O out, C c = C()) {
  while (f1 != l1 && f2 != l2) {
    if (c(*f1, *f2)) ++f1;
    else if (c(*f2, *f1)) ++f2;
    else { *out = *f1; ++out; ++f1; ++f2; }
  }
  return out;
}
template <class A, class B, class O, class C = __ftl_lt> O set_difference(A f1, A l1, B f2, B l2, O out, C c = C()) {
  while (f1 != l1) {
    if (f2 == l2) { *out = *f1; ++out; ++f1; }
    else if (c(*f1, *f2)) { *out = *f1; ++out; ++f1; }
    else if (c(*f2, *f1)) ++f2;
    else { ++f1; ++f2; }
  }
  return out;
}
template <class A, class B, class O, class C = __ftl_lt> O set_symmetric_difference(A f1, A l1, B f2, B l2, O out, C c = C()) {
  while (f1 != l1 || f2 != l2) {
    if (f2 == l2 || (f1 != l1 && c(*f1, *f2))) { *out = *f1; ++out; ++f1; }
    else if (f1 == l1 || c(*f2, *f1)) { *out = *f2; ++out; ++f2; }
    else { ++f1; ++f2; }
  }
  return out;
}
//@section iterator list deque map set forward_list unordered_map unordered_set vector string array algorithm numeric functional utility charconv system_error format print ranges
template <class C> class back_insert_iterator {
 protected:
  C* container;
 public:
  using iterator_category = output_iterator_tag;
  using value_type = void;
  using difference_type = long;
  using pointer = void;
  using reference = void;
  using container_type = C;
  constexpr explicit back_insert_iterator(C& c) : container(std::addressof(c)) {}
  back_insert_iterator(const C&&) = delete;
  constexpr back_insert_iterator& operator*() { return *this; }
  constexpr back_insert_iterator& operator++() { return *this; }
  constexpr back_insert_iterator operator++(int) { return *this; }
  constexpr back_insert_iterator& operator=(const typename C::value_type& v) {
    container->push_back(v);
    return *this;
  }
  constexpr back_insert_iterator& operator=(typename C::value_type&& v) {
    container->push_back(static_cast<typename C::value_type&&>(v));
    return *this;
  }
};
template <class C> constexpr back_insert_iterator<C> back_inserter(C& c) { return back_insert_iterator<C>(c); }
template <class C> class front_insert_iterator {
 protected:
  C* container;
 public:
  using iterator_category = output_iterator_tag;
  using value_type = void;
  using difference_type = long;
  using pointer = void;
  using reference = void;
  using container_type = C;
  constexpr explicit front_insert_iterator(C& c) : container(std::addressof(c)) {}
  constexpr front_insert_iterator& operator*() { return *this; }
  constexpr front_insert_iterator& operator++() { return *this; }
  constexpr front_insert_iterator operator++(int) { return *this; }
  constexpr front_insert_iterator& operator=(const typename C::value_type& v) {
    container->push_front(v);
    return *this;
  }
  constexpr front_insert_iterator& operator=(typename C::value_type&& v) {
    container->push_front(static_cast<typename C::value_type&&>(v));
    return *this;
  }
};
template <class C> constexpr front_insert_iterator<C> front_inserter(C& c) { return front_insert_iterator<C>(c); }
template <class C> using __ftl_ins_it = decltype(std::begin(declval<C&>()));
template <class C> class insert_iterator {
 protected:
  C* container;
  __ftl_ins_it<C> iter;
 public:
  using iterator_category = output_iterator_tag;
  using value_type = void;
  using difference_type = long;
  using pointer = void;
  using reference = void;
  using container_type = C;
  constexpr insert_iterator(C& c, __ftl_ins_it<C> i) : container(std::addressof(c)), iter(i) {}
  constexpr insert_iterator& operator*() { return *this; }
  constexpr insert_iterator& operator++() { return *this; }
  constexpr insert_iterator& operator++(int) { return *this; }
  constexpr insert_iterator& operator=(const typename C::value_type& v) {
    iter = container->insert(iter, v);
    ++iter;
    return *this;
  }
  constexpr insert_iterator& operator=(typename C::value_type&& v) {
    iter = container->insert(iter, static_cast<typename C::value_type&&>(v));
    ++iter;
    return *this;
  }
};
template <class C, class It> constexpr insert_iterator<C> inserter(C& c, It i) {
  return insert_iterator<C>(c, __ftl_ins_it<C>(i));
}
//@section iterator list deque map set forward_list unordered_map unordered_set vector string array algorithm numeric functional utility charconv system_error format print ranges iostream istream ostream sstream fstream iomanip ios streambuf syncstream spanstream filesystem string_view memory memory_resource regex thread mutex condition_variable future chrono random span bitset stack queue valarray optional tuple variant expected generator stdexcept locale codecvt complex stacktrace cmath bit
template <class It> concept __ftl_ra_legacy =
    (!requires { typename It::iterator_category; }
     && requires { requires is_base_of_v<random_access_iterator_tag, typename iterator_traits<It>::iterator_category>; })
    || requires { requires is_base_of_v<random_access_iterator_tag, typename It::iterator_category>; }
    || (requires { typename It::iterator_concept; } && random_access_iterator<It>);
template <class It> struct __ftl_itd { using type = long; };
template <class It> requires requires { typename iterator_traits<It>::difference_type; }
struct __ftl_itd<It> { using type = typename iterator_traits<It>::difference_type; };
template <class It> requires requires(It i) { *i; ++i; } constexpr typename __ftl_itd<It>::type distance(It a, It b) {
  if constexpr (__ftl_ra_legacy<It> && requires { (long)(b - a); }) {
    return b - a;
  } else {
    typename __ftl_itd<It>::type n = 0;
    for (; a != b; ++a) n++;
    return n;
  }
}
template <class It, class D> constexpr void advance(It& a, D d) {
  typename __ftl_itd<It>::type n = d;
  if constexpr (__ftl_ra_legacy<It> && requires { a += n; }) {
    a += n;
  } else {
    for (; n > 0; n--) ++a;
    if constexpr (bidirectional_iterator<It> || requires { --a; requires is_base_of_v<bidirectional_iterator_tag, typename iterator_traits<It>::iterator_category>; })
      for (; n < 0; n++) --a;
  }
}
//@cuda
template <class It> requires requires(It i) { *i; ++i; } constexpr It next(It a, typename __ftl_itd<It>::type n = 1) {
//@else
template <class It> constexpr It next(It a, typename __ftl_itd<It>::type n = 1) {
//@end-cuda
  std::advance(a, n);
  return a;
}
//@cuda
template <class It> requires requires(It i) { *i; ++i; } constexpr It prev(It a, typename __ftl_itd<It>::type n = 1) {
//@else
template <class It> constexpr It prev(It a, typename __ftl_itd<It>::type n = 1) {
//@end-cuda
  std::advance(a, -n);
  return a;
}
template <class T> concept __ftl_bit_uint = is_unsigned_v<T> && !is_same_v<T, bool> && !is_same_v<T, char8_t>
    && !is_same_v<T, char16_t> && !is_same_v<T, char32_t> && !is_same_v<T, wchar_t>;
template <__ftl_bit_uint T> constexpr int popcount(T x) {
  return __builtin_popcountg(x);
}
template <__ftl_bit_uint T> constexpr int countl_zero(T x) {
  return __builtin_clzg(x, (int)sizeof(T) * 8);
}
template <__ftl_bit_uint T> constexpr int countr_zero(T x) {
  return __builtin_ctzg(x, (int)sizeof(T) * 8);
}
template <__ftl_bit_uint T> constexpr int countl_one(T x) { return countl_zero((T)~x); }
template <__ftl_bit_uint T> constexpr int countr_one(T x) { return countr_zero((T)~x); }
template <__ftl_bit_uint T> constexpr int bit_width(T x) { return (int)sizeof(T) * 8 - countl_zero(x); }
template <__ftl_bit_uint T> constexpr bool has_single_bit(T x) { return x != 0 && (x & (x - 1)) == 0; }
template <__ftl_bit_uint T> constexpr T bit_floor(T x) { return x == 0 ? (T)0 : (T)((T)1 << (bit_width(x) - 1)); }
template <__ftl_bit_uint T> constexpr T bit_ceil(T x) { return x <= 1 ? (T)1 : (T)((T)1 << bit_width((T)(x - 1))); }
template <__ftl_bit_uint T> constexpr T rotl(T x, int s) {
  int n = (int)sizeof(T) * 8;
  int r = (unsigned)s % n;
  if (r == 0) return x;
  return (T)((x << r) | (x >> (n - r)));
}
template <__ftl_bit_uint T> constexpr T rotr(T x, int s) {
  int n = (int)sizeof(T) * 8;
  int r = (unsigned)s % n;
  if (r == 0) return x;
  return (T)((x >> r) | (x << (n - r)));
}
template <class T> requires is_integral_v<T> constexpr T byteswap(T x) {
  if constexpr (sizeof(T) == 8) return (T)__builtin_bswap64((unsigned long long)x);
  else if constexpr (sizeof(T) == 4) return (T)__builtin_bswap32((unsigned)x);
  else if constexpr (sizeof(T) == 2) return (T)__builtin_bswap16((unsigned short)x);
  else if constexpr (sizeof(T) == 1) return x;
  else {
    T r = 0;
    for (unsigned long i = 0; i < sizeof(T); ++i) r = (T)((r << 8) | ((x >> (8 * i)) & 0xff));
    return r;
  }
}
template <class To, class From>
  requires(sizeof(To) == sizeof(From) && is_trivially_copyable_v<To> && is_trivially_copyable_v<From> && !is_array_v<To>)
constexpr To bit_cast(const From& f) { return __builtin_bit_cast(To, f); }
enum class endian { little = 0, big = 1, native = 0 };
//@section algorithm numeric iterator functional utility charconv system_error filesystem fstream
template <class It, class T> T reduce(It first, It last, T init) { return reduce(first, last, static_cast<T&&>(init), __ftl_add()); }
template <class It, class O, class F = __ftl_add> O partial_sum(It first, It last, O out, F op = F()) {
  if (first == last) return out;
  typename iterator_traits<It>::value_type acc = *first;
  *out = acc;
  ++out;
  for (++first; first != last; ++first) {
    acc = op(static_cast<decltype(acc)&&>(acc), *first);
    *out = acc;
    ++out;
  }
  return out;
}
template <class It, class It2, class T, class F = __ftl_add, class G = __ftl_mul> T inner_product(It f1, It l1, It2 f2, T init, F add = F(), G mul = G()) {
  for (; f1 != l1; ++f1, (void)++f2) init = add(static_cast<T&&>(init), mul(*f1, *f2));
  return init;
}
template <class It> void __ftl_rot_flip(It a, It b) {
  while (a != b) {
    if (a == --b) break;
    std::iter_swap(a, b);
    ++a;
  }
}
template <class It> It rotate(It first, It mid, It last) {
  if (first == mid) return last;
  if (mid == last) return first;
  if constexpr (__ftl_flat_v<It>) {
    if (last - mid == 1) {
      auto x = std::move(*mid);
      std::move_backward(first, mid, last);
      *first = std::move(x);
      return first + 1;
    }
    if (mid - first == 1) {
      auto x = std::move(*first);
      std::move(mid, last, first);
      *(last - 1) = std::move(x);
      return last - 1;
    }
  }
  It result = first;
  if constexpr (requires { first + (last - mid); }) result = first + (last - mid);
  else
    for (It i = mid; i != last; ++i) ++result;
  if constexpr (requires(It i) { i + 1; i - i; }) {
    long p = mid - first, q = last - mid;
    It at = first;
    while (p != q) {
      if (p < q) {
        for (long i = 0; i < p; i++) std::iter_swap(at + i, at + q + i);
        q -= p;
      } else {
        for (long i = 0; i < q; i++) std::iter_swap(at + i, at + p + i);
        at += q;
        p -= q;
      }
    }
    for (long i = 0; i < p; i++) std::iter_swap(at + i, at + p + i);
  } else if constexpr (requires(It i) { --i; }) {
    __ftl_rot_flip(first, mid);
    __ftl_rot_flip(mid, last);
    __ftl_rot_flip(first, last);
  } else {
    It lo = first, cut = mid;
    for (;;) {
      It a = lo, b = cut;
      while (a != cut && b != last) {
        std::iter_swap(a, b);
        ++a;
        ++b;
      }
      if (b == last) {
        if (a == cut) break;
        lo = a;
      } else {
        lo = cut;
        cut = b;
      }
    }
  }
  return result;
}
template <class It> It shift_left(It f, It l, long n) {
  if (n <= 0) return l;
  if (n >= std::distance(f, l)) return f;
  It out = f;
  for (It s = std::next(f, n); s != l; ++s, (void)++out) *out = std::move(*s);
  return out;
}
template <class It> It shift_right(It f, It l, long n) {
  if (n <= 0) return f;
  long len = std::distance(f, l);
  if (n >= len) return l;
  if constexpr (!requires(It i) { --i; }) {
    return std::rotate(f, std::next(f, len - n), l);
  } else {
    It out = l;
    for (It s = std::prev(l, n); s != f;) *--out = std::move(*--s);
    return out;
  }
}
template <class It, class C> bool is_sorted(It first, It last, C c) {
  if (first == last) return true;
  It nx = first;
  for (++nx; nx != last; ++first, (void)++nx)
    if (c(*nx, *first)) return false;
  return true;
}
template <class It> bool is_sorted(It first, It last) { return is_sorted(first, last, less<>()); }
template <class It, class C> void stable_sort(It first, It last, C c) {
  using T = remove_pointer_t<It>;
  if constexpr (is_pointer_v<It> && __ftl_cheap_cmp<T, C>
                && (is_same_v<T, int> || is_same_v<T, unsigned> || is_same_v<T, long> || is_same_v<T, unsigned long>)) {
    constexpr long radix_start = 256;
    if (last - first >= radix_start) return std::sort(first, last, c);
  }
  __ftl_stable_sort_cmp(first, last, c);
}
template <class It> void stable_sort(It first, It last) { __ftl_stable_sort_lt(first, last); }
template <class T, class C> void __ftl_heap_select(T* first, T* mid, T* last, C& cmp) {
  long k = mid - first;
  __ftl_heap_build<T>(first, k, cmp);
  for (T* i = mid; i < last; ++i)
    if (cmp(*i, *first)) __ftl_heap_take_top<T>(first, k, i, cmp);
}
template <class T, class C> void partial_sort(T* first, T* mid, T* last, C c) {
  __ftl_heap_select(first, mid, last, c);
  __ftl_heap_drain<T>(first, mid - first, c);
}
template <class T> void partial_sort(T* first, T* mid, T* last) { partial_sort(first, mid, last, __ftl_lt()); }
template <class T, class C> void nth_element(T* first, T* nth, T* last, C cmp) {
  if (nth >= last || last - first < 2) return;
  long budget = 2 * (63 - __builtin_clzl((unsigned long)(last - first)));
  while (last - first > __ftl_sort_cut) {
    if (budget-- == 0) {
      __ftl_heap_select(first, nth + 1, last, cmp);
      __ftl_adl_swap(*first, *nth);
      return;
    }
    T* p = __ftl_partition_step(first, last, cmp);
    if (p == nth) return;
    if (nth < p) last = p;
    else first = p + 1;
  }
  __ftl_insert_sort(first, last, cmp);
}
template <class T> void nth_element(T* first, T* nth, T* last) { nth_element(first, nth, last, __ftl_lt()); }
template <class It> concept __ftl_rand_obj_it = !is_pointer_v<It> && requires(It a, It b) { a - b; a[0]; };
template <__ftl_rand_obj_it It, class... C> void nth_element(It first, It nth, It last, C... c) {
  long k = nth - first;
  __ftl_staged(first, last, [&](auto* b, auto* e) { std::nth_element(b, b + k, e, c...); });
}
template <__ftl_rand_obj_it It, class... C> void partial_sort(It first, It mid, It last, C... c) {
  long k = mid - first;
  __ftl_staged(first, last, [&](auto* b, auto* e) { std::partial_sort(b, b + k, e, c...); });
}
template <__ftl_rand_obj_it It, class C = __ftl_lt> void push_heap(It first, It last, C c = C()) {
  __ftl_heap_grow<__ftl_val_t<It>>(first, last - first, c);
}
template <__ftl_rand_obj_it It> requires(!requires(It a) { a.__p; }) void stable_sort(It first, It last) {
  __ftl_staged(first, last, [&](auto* b, auto* e) { std::stable_sort(b, e); });
}
template <__ftl_rand_obj_it It, class C> requires(!requires(It a) { a.__p; }) void stable_sort(It first, It last, C c) {
  __ftl_staged(first, last, [&](auto* b, auto* e) { std::stable_sort(b, e, c); });
}
template <class T> const T& clamp(const T& v, const T& lo, const T& hi) { return v < lo ? lo : hi < v ? hi : v; }
template <class T, class C> const T& clamp(const T& v, const T& lo, const T& hi, C c) { return c(v, lo) ? lo : c(hi, v) ? hi : v; }
