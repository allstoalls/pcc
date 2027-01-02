// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

//@section @wregex
template <class C> constexpr unsigned __ftl_rx_code(C c) {
  return sizeof(C) == 1 ? (unsigned char)c : sizeof(C) == 2 ? (unsigned short)c : (unsigned)c;
}
class __ftl_rx_spread {
  const unsigned* __p;
  static bool __in(const char* s, unsigned c) {
    for (; *s; ++s)
      if ((unsigned char)*s == c) return true;
    return false;
  }
  unsigned __esc() {
    unsigned c = *__p++;
    switch (c) {
      case 'n': return '\n';
      case 't': return '\t';
      case 'r': return '\r';
      case 'f': return '\f';
      case 'v': return '\v';
      case '0': return 0;
      case 'x': return __p += 2, (unsigned)(__ftl_hexval((int)__p[-2]) * 16 + __ftl_hexval((int)__p[-1]));
      case 'c':
        if ((*__p | 32) >= 'a' && (*__p | 32) <= 'z') return *__p++ % 32;
        return --__p, '\\';
      default: return c;
    }
  }
  unsigned __char() { return *__p++ == '\\' ? __esc() : __p[-1]; }
  void __hex(unsigned c) { __out += "\\x", __out += "0123456789abcdef"[c >> 4], __out += "0123456789abcdef"[c & 15]; }
  void __box(unsigned long a, unsigned long b) {
    for (int j = 6; j < 36; j += 6) {
      unsigned long m = (1ul << j) - 1;
      if ((a | m) == (b | m)) continue;
      if (a & m) return __box(a, a | m), __box((a | m) + 1, b);
      if ((b & m) != m) return __box(a, (b & ~m) - 1), __box(b & ~m, b);
    }
    char x[7] = {}, y[7] = {};
    __put(x, (unsigned)a), __put(y, (unsigned)b);
    for (int j = 0; j < 6; ++j) __out += j ? "[" : "|[", __out += x[j], __out += '-', __out += y[j], __out += ']';
  }
  void __class() {
    bool neg = *__p == '^', high = false;
    __p += neg;
    string set, ascii;
    set.swap(__out);
    unsigned c;
    vector<unsigned> wide;
    while ((c = *__p) != ']') {
      if (c == '[' && __p[1] == ':') {
        do ascii += (char)*__p; while (*__p++ != ']');
        continue;
      }
      if (c == '\\' && __in("dDwWsS", __p[1])) {
        ascii += '\\', ascii += (char)__p[1];
        high |= __p[1] < 'a';
        __p += 2;
        continue;
      }
      unsigned a, b;
      if (c == '[' && (__p[1] == '.' || __p[1] == '=')) a = __p[2], __p += 5;
      else if (c == '\\' && __p[1] == 'b') a = 8, __p += 2;
      else a = __char();
      b = a;
      if (*__p == '-' && __p[1] != ']') ++__p, b = __char();
      if (b < a) throw regex_error(8, regex_error::__ftl_rx_parse_msg(8));
      if (a < 128) __hex(a), __out += '-', __hex(b < 128 ? b : 127);
      if (b >= 128) wide.push_back(a < 128 ? 128 : a), wide.push_back(b);
      ascii += __out, __out.clear();
    }
    ++__p;
    if (!high)
      for (unsigned long i = 0; i < wide.size(); i += 2) __box(wide[i], wide[i + 1]);
    if (neg && !__out.empty()) set += "(?:(?!" + __out.substr(1) + ")", __out.clear();
    else set += "(?:";
    __out = set + (neg ? "[^" : "[") + ascii + "][^]{5}" + __out + ")";
  }

 public:
  string __out = "(?![\\xc0-\\xff]|[^\\x80-\\xff](?![\\xc0-\\xff]))(?:";
  static char* __put(char* d, unsigned c) {
    bool ascii = c < 128;
    d[0] = (char)(ascii ? c : 0x80 | (c & 63));
    for (int j = 1; j < 6; ++j) d[j] = (char)(ascii ? 0xC0 : 0xC0 | ((unsigned long)c >> (6 * j) & 63));
    if (ascii) d[5] = (char)c;
    return d + 6;
  }
  __ftl_rx_spread(const vector<unsigned>& pat) : __p(pat.data()) {
    for (const unsigned* e = __p + pat.size() - 1; __p != e;) {
      unsigned c = *__p++;
      if (__in("()|^$*+?", c)) {
        __out += (char)c;
        if (c == '(' && *__p == '?') __out += '?', __out += (char)__p[1], __p += 2;
      } else if (c == '{') {
        for (__out += '{'; __p[-1] != '}'; ++__p) __out += (char)*__p;
      } else if (c == '[') {
        __class();
      } else if (c == '\\' && __in("dDwWsS", *__p)) {
        __out += "(?:\\", __out += (char)*__p++, __out += "[^]{5})";
      } else if (c == '\\' && __in("bB123456789", *__p)) {
        __out += '\\';
        do __out += (char)*__p++; while (__p[-1] < 'B' && __p != e && *__p >= '0' && *__p <= '9');
      } else {
        if (c == '\\') c = __esc();
        __out += "(?:";
        if (c < 128) {
          __hex(c), __out += "[^]{5}";
        } else {
          char d[6];
          __put(d, c), __out.append(d, 6);
        }
        __out += ')';
      }
    }
    __out += ')';
  }
};
struct __ftl_rx_wide {
  regex __n;
  vector<unsigned> __cut;
  int __k = 1;
  unsigned long __class(unsigned c) const {
    unsigned long lo = 0, hi = __cut.size();
    while (lo < hi) {
      unsigned long mid = (lo + hi) / 2;
      if (__cut[mid] <= c) lo = mid + 1;
      else hi = mid;
    }
    return lo;
  }
  void __cut_at(unsigned c) {
    unsigned long i = __class(c);
    if (c > 128 && !(i && __cut[i - 1] == c)) __cut.insert(__cut.begin() + i, c);
  }
  char* __put(char* d, unsigned c) const {
    if (__k == 6) return __ftl_rx_spread::__put(d, c);
    *d = (char)(c < 128 ? c : 128 + __class(c));
    return d + 1;
  }
  void __compile(const vector<unsigned>& t, regex::flag_type f) {
    vector<unsigned> pat;
    bool backref = false, in_class = false;
    for (unsigned long i = 0, n = t.size(); i < n;) {
      unsigned c = t[i++];
      if (c == '.' && !in_class) {
        for (unsigned x : {0x5bu, 0x5eu, 10u, 13u, 0x2028u, 0x2029u, 0x5du}) pat.push_back(x);
        continue;
      }
      pat.push_back(c);
      if (in_class && c == '[' && i < n && (t[i] == ':' || t[i] == '.' || t[i] == '=')) {
        for (int k = 0; i < n && (k < 2 || pat.back() != ']'); ++k) pat.push_back(t[i++]);
        continue;
      }
      in_class = in_class ? c != ']' : c == '[';
      if (c != '\\' || i == n) continue;
      unsigned long digits = t[i] == 'u' ? 4 : t[i] == 'x' ? 2 : 0, v = 0, k = 0;
      for (; k < digits && i + 1 + k < n && t[i + 1 + k] < 128 && __ftl_hexval((int)t[i + 1 + k]) >= 0; ++k)
        v = v * 16 + __ftl_hexval((int)t[i + 1 + k]);
      backref |= t[i] >= '1' && t[i] <= '9';
      if (!digits || k < digits) {
        pat.push_back(t[i++]);
        continue;
      }
      i += 1 + digits;
      if (v >= 128) pat.back() = (unsigned)v;
      else pat.push_back('x'), pat.push_back(t[i - 2]), pat.push_back(t[i - 1]);
    }
    for (unsigned c : pat)
      if (c >= 128) __cut_at(c), __cut_at(c + 1);
    string s;
    for (unsigned c : pat) s += (char)(c < 128 ? c : 128 + (__class(c) < 127 ? __class(c) : 127));
    __n = regex(s, f);
    if (!backref && __cut.size() < 128) return;
    __k = 6;
    __cut.clear();
    pat.push_back(0);
    __n = regex(__ftl_rx_spread(pat).__out, f);
  }
};
template <class C> auto __ftl_rx_char(C c) { return __ftl_np_wide_regex(c); }
template <class C> struct __ftl_rx_np {
  __ftl_rx_np() { __ftl_rx_char(C()); }
};
template <class C, class Tr> requires(!is_same_v<C, char>) class basic_regex<C, Tr> : public __ftl_rx_wide {
  [[no_unique_address]] __ftl_rx_np<C> __np;
 public:
  using value_type = C;
  using traits_type = Tr;
  using string_type = typename Tr::string_type;
  using flag_type = regex_constants::syntax_option_type;
  using locale_type = typename Tr::locale_type;
  static constexpr flag_type icase = regex_constants::icase, nosubs = regex_constants::nosubs,
                            optimize = regex_constants::optimize, collate = regex_constants::collate,
                            ECMAScript = regex_constants::ECMAScript, basic = regex_constants::basic,
                            extended = regex_constants::extended, awk = regex_constants::awk,
                            grep = regex_constants::grep, egrep = regex_constants::egrep,
                            multiline = regex_constants::multiline;
  basic_regex() {}
  explicit basic_regex(const C* p, flag_type f = ECMAScript) : basic_regex(p, p + char_traits<C>::length(p), f) {}
  basic_regex(const C* p, unsigned long n, flag_type f = ECMAScript) : basic_regex(p, p + n, f) {}
  template <class ST, class SA>
  explicit basic_regex(const basic_string<C, ST, SA>& p, flag_type f = ECMAScript)
      : basic_regex(p.begin(), p.end(), f) {}
  basic_regex(initializer_list<C> il, flag_type f = ECMAScript) : basic_regex(il.begin(), il.end(), f) {}
  template <class It> basic_regex(It b, It e, flag_type f = ECMAScript) {
    vector<unsigned> t;
    for (; b != e; ++b) t.push_back(__ftl_rx_code<C>(*b));
    __compile(t, f);
  }
  basic_regex& operator=(const C* p) { return assign(p); }
  basic_regex& operator=(initializer_list<C> il) { return assign(il); }
  template <class ST, class SA> basic_regex& operator=(const basic_string<C, ST, SA>& p) { return assign(p); }
  basic_regex& assign(const basic_regex& o) { return *this = o; }
  basic_regex& assign(basic_regex&& o) noexcept { return *this = static_cast<basic_regex&&>(o); }
  basic_regex& assign(const C* p, flag_type f = ECMAScript) { return *this = basic_regex(p, f); }
  basic_regex& assign(const C* p, unsigned long n, flag_type f = ECMAScript) { return *this = basic_regex(p, n, f); }
  template <class ST, class SA> basic_regex& assign(const basic_string<C, ST, SA>& p, flag_type f = ECMAScript) {
    return *this = basic_regex(p, f);
  }
  template <class It> basic_regex& assign(It b, It e, flag_type f = ECMAScript) { return *this = basic_regex(b, e, f); }
  basic_regex& assign(initializer_list<C> il, flag_type f = ECMAScript) { return *this = basic_regex(il, f); }
  void swap(basic_regex& o) { std::swap(*this, o); }
  unsigned mark_count() const { return this->__n.mark_count(); }
  flag_type flags() const { return this->__n.flags(); }
  locale_type imbue(locale_type l) { return this->__n.imbue(l); }
  locale_type getloc() const { return this->__n.getloc(); }
};
template <class C>
basic_regex(const C*, regex_constants::syntax_option_type = regex_constants::ECMAScript) -> basic_regex<C>;
template <class C>
basic_regex(const C*, unsigned long, regex_constants::syntax_option_type = regex_constants::ECMAScript)
    -> basic_regex<C>;
template <class C, class ST, class SA>
basic_regex(const basic_string<C, ST, SA>&, regex_constants::syntax_option_type = regex_constants::ECMAScript)
    -> basic_regex<C>;
template <class C>
basic_regex(initializer_list<C>, regex_constants::syntax_option_type = regex_constants::ECMAScript) -> basic_regex<C>;
using wregex = basic_regex<wchar_t>;
using wcsub_match = sub_match<const wchar_t*>;
using wssub_match = sub_match<wstring::const_iterator>;
using wcmatch = match_results<const wchar_t*>;
using wsmatch = match_results<wstring::const_iterator>;

inline const regex& __ftl_rx_narrow(const regex& re) { return re; }
inline const regex& __ftl_rx_narrow(const __ftl_rx_wide& re) { return re.__n; }
inline int __ftl_rx_width(const regex&) { return 1; }
inline int __ftl_rx_width(const __ftl_rx_wide& re) { return re.__k; }
inline char* __ftl_rx_put(const regex&, char* d, unsigned c) { return *d = (char)c, d + 1; }
inline char* __ftl_rx_put(const __ftl_rx_wide& re, char* d, unsigned c) { return re.__put(d, c); }
struct __ftl_rx_text {
  struct __rep {
    string s;
    int refs = 1;
  };
  __rep* __r = nullptr;
  const char *__b = nullptr, *__e = nullptr;
  int __k = 1;
  __ftl_rx_text() {}
  template <class It, class Re> __ftl_rx_text(It b, It e, const Re& re, regex_constants::match_flag_type f) {
    bool before = f & regex_constants::match_prev_avail;
    __k = __ftl_rx_width(re);
    __r = new __rep;
    __r->s.resize((unsigned long)(std::distance(b, e) + before) * __k);
    char* d = __r->s.data();
    if (before) {
      It p = b;
      d = __ftl_rx_put(re, d, __ftl_rx_code(*--p));
    }
    __b = d;
    for (; b != e; ++b) d = __ftl_rx_put(re, d, __ftl_rx_code(*b));
    __e = d;
  }
  __ftl_rx_text(const __ftl_rx_text& o) : __r(o.__r), __b(o.__b), __e(o.__e), __k(o.__k) {
    if (__r) __atomic_fetch_add(&__r->refs, 1, 0);
  }
  __ftl_rx_text& operator=(__ftl_rx_text o) {
    std::swap(__r, o.__r), std::swap(__b, o.__b), std::swap(__e, o.__e), std::swap(__k, o.__k);
    return *this;
  }
  ~__ftl_rx_text() {
    if (__r && __atomic_fetch_add(&__r->refs, -1, 4) == 1) delete __r;
  }
};
template <class C, class A> concept __ftl_rx_other = !is_same_v<C, char> || !is_same_v<A, allocator<typename A::value_type>>;
//@expand
#define __FTL_RX_WIDE(name)                                                                                          \
  template <class It, class A, class C, class Tr> requires __ftl_rx_other<C, A>                                      \
  bool name(It b, It e, match_results<It, A>& m, const basic_regex<C, Tr>& re,                                       \
            regex_constants::match_flag_type f = regex_constants::match_default) {                                   \
    cmatch c;                                                                                                        \
    __ftl_rx_text t(b, e, re, f);                                                                                    \
    bool r = name(t.__b, t.__e, c, __ftl_rx_narrow(re), f);                                                          \
    __ftl_rx_map(m, b, t.__b, c, t.__k);                                                                             \
    return r;                                                                                                        \
  }                                                                                                                  \
  template <class It, class C, class Tr> requires(!is_same_v<C, char>)                                               \
  bool name(It b, It e, const basic_regex<C, Tr>& re,                                                                \
            regex_constants::match_flag_type f = regex_constants::match_default) {                                   \
    __ftl_rx_text t(b, e, re, f);                                                                                    \
    return name(t.__b, t.__e, re.__n, f);                                                                            \
  }                                                                                                                  \
  template <class C, class A, class Tr> requires __ftl_rx_other<C, A>                                                \
  bool name(const C* s, match_results<const C*, A>& m, const basic_regex<C, Tr>& re,                                 \
            regex_constants::match_flag_type f = regex_constants::match_default) {                                   \
    return name(s, s + char_traits<C>::length(s), m, re, f);                                                         \
  }                                                                                                                  \
  template <class C, class Tr> requires(!is_same_v<C, char>)                                                         \
  bool name(const C* s, const basic_regex<C, Tr>& re,                                                                \
            regex_constants::match_flag_type f = regex_constants::match_default) {                                   \
    return name(s, s + char_traits<C>::length(s), re, f);                                                            \
  }                                                                                                                  \
  template <class C, class ST, class SA, class A, class Tr> requires __ftl_rx_other<C, A>                            \
  bool name(const basic_string<C, ST, SA>& s, match_results<typename basic_string<C, ST, SA>::const_iterator, A>& m, \
            const basic_regex<C, Tr>& re, regex_constants::match_flag_type f = regex_constants::match_default) {     \
    return name(s.begin(), s.end(), m, re, f);                                                                       \
  }                                                                                                                  \
  template <class C, class ST, class SA, class A, class Tr> requires __ftl_rx_other<C, A>                            \
  bool name(const basic_string<C, ST, SA>&&, match_results<typename basic_string<C, ST, SA>::const_iterator, A>&,    \
            const basic_regex<C, Tr>&, regex_constants::match_flag_type = regex_constants::match_default) = delete;  \
  template <class C, class ST, class SA, class Tr> requires(!is_same_v<C, char>)                                     \
  bool name(const basic_string<C, ST, SA>& s, const basic_regex<C, Tr>& re,                                          \
            regex_constants::match_flag_type f = regex_constants::match_default) {                                   \
    return name(s.begin(), s.end(), re, f);                                                                          \
  }
__FTL_RX_WIDE(regex_match)
__FTL_RX_WIDE(regex_search)

template <class It, class C, class Tr> class __ftl_rx_iter {
 public:
  using regex_type = basic_regex<C, Tr>;
  using value_type = match_results<It>;
  using difference_type = long;
  using pointer = const value_type*;
  using reference = const value_type&;
  using iterator_category = forward_iterator_tag;
  using iterator_concept = input_iterator_tag;
  It __b = It();
  __ftl_rx_text __t;
  cregex_iterator __it;
  value_type __m;
  __ftl_rx_iter() {}
  __ftl_rx_iter(It b, It e, const regex_type& re, regex_constants::match_flag_type f = regex_constants::match_default)
      : __b(b), __t(b, e, re, f), __it(__t.__b, __t.__e, __ftl_rx_narrow(re), f) {
    __it.__k = __t.__k;
    __map();
  }
  __ftl_rx_iter(It, It, const regex_type&&, regex_constants::match_flag_type = regex_constants::match_default) = delete;
  void __map() {
    if (!__it.__end) __ftl_rx_map(__m, __b, __t.__b, __it.__m, __t.__k);
  }
  const value_type& operator*() const { return __m; }
  const value_type* operator->() const { return &__m; }
  __ftl_rx_iter& operator++() {
    ++__it;
    __map();
    return *this;
  }
  __ftl_rx_iter operator++(int) {
    __ftl_rx_iter t = *this;
    ++*this;
    return t;
  }
  bool operator==(const __ftl_rx_iter& o) const {
    if (__it.__end || o.__it.__end) return __it.__end == o.__it.__end;
    return __b == o.__b && __it.__re == o.__it.__re && __it.__f == o.__it.__f && __m[0].first == o.__m[0].first
           && __m[0].second == o.__m[0].second && __m.suffix().second == o.__m.suffix().second;
  }
  bool operator==(default_sentinel_t) const { return __it.__end; }
};
template <class It, class C, class Tr> class __ftl_rx_token_iter {
 public:
  using regex_type = basic_regex<C, Tr>;
  using value_type = sub_match<It>;
  using difference_type = long;
  using pointer = const value_type*;
  using reference = const value_type&;
  using iterator_category = forward_iterator_tag;
  using iterator_concept = input_iterator_tag;
  using __flag = regex_constants::match_flag_type;
  It __b = It();
  __ftl_rx_text __t;
  cregex_token_iterator __it;
  value_type __cur;
  template <class S> void __init(It b, It e, const regex_type& re, const S& subs, __flag f) {
    __b = b, __t = __ftl_rx_text(b, e, re, f);
    __it = cregex_token_iterator(__t.__b, __t.__e, __ftl_rx_narrow(re), subs, f);
    __it.__it.__k = __t.__k;
    __map();
  }
  __ftl_rx_token_iter() {}
  __ftl_rx_token_iter(It b, It e, const regex_type& re, int sub = 0, __flag f = regex_constants::match_default) {
    __init(b, e, re, sub, f);
  }
  __ftl_rx_token_iter(It b, It e, const regex_type& re, const vector<int>& subs,
                      __flag f = regex_constants::match_default) {
    __init(b, e, re, subs, f);
  }
  __ftl_rx_token_iter(It b, It e, const regex_type& re, initializer_list<int> subs,
                      __flag f = regex_constants::match_default) {
    __init(b, e, re, subs, f);
  }
  template <unsigned long N>
  __ftl_rx_token_iter(It b, It e, const regex_type& re, const int (&subs)[N], __flag f = regex_constants::match_default) {
    __init(b, e, re, subs, f);
  }
  __ftl_rx_token_iter(It, It, const regex_type&&, int = 0, __flag = regex_constants::match_default) = delete;
  __ftl_rx_token_iter(It, It, const regex_type&&, const vector<int>&, __flag = regex_constants::match_default) = delete;
  __ftl_rx_token_iter(It, It, const regex_type&&, initializer_list<int>, __flag = regex_constants::match_default) = delete;
  template <unsigned long N>
  __ftl_rx_token_iter(It, It, const regex_type&&, const int (&)[N], __flag = regex_constants::match_default) = delete;
  void __map() {
    if (__it.__end) return;
    __cur.first = std::next(__b, (__it->first - __t.__b) / __t.__k);
    __cur.second = std::next(__b, (__it->second - __t.__b) / __t.__k);
    __cur.matched = __it->matched;
  }
  const value_type& operator*() const { return __cur; }
  const value_type* operator->() const { return &__cur; }
  __ftl_rx_token_iter& operator++() {
    ++__it;
    __map();
    return *this;
  }
  __ftl_rx_token_iter operator++(int) {
    __ftl_rx_token_iter t = *this;
    ++*this;
    return t;
  }
  bool operator==(const __ftl_rx_token_iter& o) const {
    if (__it.__end || o.__it.__end) return __it.__end == o.__it.__end;
    if (__it.__tail || o.__it.__tail) return __it.__tail == o.__it.__tail && __cur == o.__cur;
    const sregex_iterator &x = __it.__it, &y = o.__it.__it;
    return __b == o.__b && x.__e - x.__b == y.__e - y.__b && x.__re == y.__re && x.__f == y.__f && __it.__k == o.__it.__k
           && x.__m.position() == y.__m.position() && x.__m.length() == y.__m.length() && __it.__subs == o.__it.__subs;
  }
  bool operator==(default_sentinel_t) const { return __it.__end; }
};
template <class It, class C, class Tr> struct __ftl_rx_iter_of {
  using match = __ftl_rx_iter<It, C, Tr>;
  using token = __ftl_rx_token_iter<It, C, Tr>;
};
template <class It> requires (is_same_v<It, const char*> || is_same_v<It, string::const_iterator>)
struct __ftl_rx_iter_of<It, char, regex_traits<char>> {
  using match = __ftl_rx_cursor<It>;
  using token = __ftl_rx_tokens<It>;
};
template <class It, class C = typename __ftl_rx_it<It>::value_type, class Tr = regex_traits<C>>
using regex_iterator = typename __ftl_rx_iter_of<It, C, Tr>::match;
template <class It, class C = typename __ftl_rx_it<It>::value_type, class Tr = regex_traits<C>>
using regex_token_iterator = typename __ftl_rx_iter_of<It, C, Tr>::token;
using wcregex_iterator = regex_iterator<const wchar_t*>;
using wsregex_iterator = regex_iterator<wstring::const_iterator>;
using wcregex_token_iterator = regex_token_iterator<const wchar_t*>;
using wsregex_token_iterator = regex_token_iterator<wstring::const_iterator>;

template <class Out, class It, class C, class Tr, class ST, class SA> requires(!is_same_v<C, char>)
Out regex_replace(Out out, It b, It e, const basic_regex<C, Tr>& re, const basic_string<C, ST, SA>& fmt,
                  regex_constants::match_flag_type f = regex_constants::match_default) {
  auto copy = [&](It p, It q) {
    for (; !(f & regex_constants::format_no_copy) && p != q; ++p) *out = *p, ++out;
  };
  for (__ftl_rx_iter<It, C, Tr> it(b, e, re, f), end; it != end; ++it) {
    copy(it->prefix().first, it->prefix().second);
    out = it->format(out, fmt, f);
    b = (*it)[0].second;
    if (f & regex_constants::format_first_only) break;
  }
  copy(b, e);
  return out;
}
template <class Out, class It, class C, class Tr> requires(!is_same_v<C, char>)
Out regex_replace(Out out, It b, It e, const basic_regex<C, Tr>& re, const C* fmt,
                  regex_constants::match_flag_type f = regex_constants::match_default) {
  return regex_replace(out, b, e, re, basic_string<C>(fmt), f);
}
template <class C, class ST, class SA, class Tr, class FT, class FA> requires(!is_same_v<C, char>)
basic_string<C, ST, SA> regex_replace(const basic_string<C, ST, SA>& s, const basic_regex<C, Tr>& re,
                                      const basic_string<C, FT, FA>& fmt,
                                      regex_constants::match_flag_type f = regex_constants::match_default) {
  basic_string<C, ST, SA> r;
  regex_replace(back_inserter(r), s.begin(), s.end(), re, fmt, f);
  return r;
}
template <class C, class ST, class SA, class Tr> requires(!is_same_v<C, char>)
basic_string<C, ST, SA> regex_replace(const basic_string<C, ST, SA>& s, const basic_regex<C, Tr>& re, const C* fmt,
                                      regex_constants::match_flag_type f = regex_constants::match_default) {
  return regex_replace(s, re, basic_string<C>(fmt), f);
}
template <class C, class Tr, class ST, class SA> requires(!is_same_v<C, char>)
basic_string<C> regex_replace(const C* s, const basic_regex<C, Tr>& re, const basic_string<C, ST, SA>& fmt,
                              regex_constants::match_flag_type f = regex_constants::match_default) {
  return regex_replace(basic_string<C>(s), re, fmt, f);
}
template <class C, class Tr> requires(!is_same_v<C, char>)
basic_string<C> regex_replace(const C* s, const basic_regex<C, Tr>& re, const C* fmt,
                              regex_constants::match_flag_type f = regex_constants::match_default) {
  return regex_replace(basic_string<C>(s), re, basic_string<C>(fmt), f);
}
