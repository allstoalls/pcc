// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

//@section regex
int __ftl_rx_compile(const char* pat, long len, int flags, void** out, int* ngroups);
int __ftl_rx_exec(void* prog, const char* base, const char* start, const char* end, int mode, long* caps);
void __ftl_rx_free(void* prog);
void __ftl_rx_ref(void* prog);
template <class It> struct __ftl_rx_it {
  using value_type = typename It::value_type;
  using difference_type = typename It::difference_type;
};
template <class T> struct __ftl_rx_it<T*> {
  using value_type = T;
  using difference_type = long;
};
template <class T> struct __ftl_rx_it<const T*> {
  using value_type = T;
  using difference_type = long;
};
namespace regex_constants {
  enum syntax_option_type : int {};
  enum match_flag_type : int {};
  using error_type = int;
#define __FTL_RX_BITMASK(T)                                                                                      \
  constexpr T operator|(T a, T b) { return T((int)a | (int)b); }                                                \
  constexpr T operator&(T a, T b) { return T((int)a & (int)b); }                                                \
  constexpr T operator^(T a, T b) { return T((int)a ^ (int)b); }                                                \
  constexpr T operator~(T a) { return T(~(int)a); }                                                             \
  constexpr T& operator|=(T& a, T b) { return a = a | b; }                                                      \
  constexpr T& operator&=(T& a, T b) { return a = a & b; }                                                      \
  constexpr T& operator^=(T& a, T b) { return a = a ^ b; }
  __FTL_RX_BITMASK(syntax_option_type)
  __FTL_RX_BITMASK(match_flag_type)
#undef __FTL_RX_BITMASK
  inline constexpr syntax_option_type icase{1}, nosubs{2}, optimize{4}, collate{8}, ECMAScript{16}, basic{32},
      extended{64}, awk{128}, grep{256}, egrep{512}, multiline{2048};
  inline constexpr match_flag_type match_default{0}, match_not_bol{1}, match_not_eol{2}, match_not_bow{4},
      match_not_eow{8}, match_any{16}, match_not_null{32}, match_continuous{64}, match_prev_avail{128},
      format_default{0}, format_sed{256}, format_no_copy{512}, format_first_only{1024};
  inline constexpr int error_collate = 0, error_ctype = 1, error_escape = 2, error_backref = 3, error_brack = 4,
                   error_paren = 5, error_brace = 6, error_badbrace = 7, error_range = 8, error_space = 9,
                   error_badrepeat = 10, error_complexity = 11, error_stack = 12;
}
class regex_error : public runtime_error {
 public:
  int __code;
  regex_error(int code) : runtime_error(__ftl_rx_msg(code)), __code(code) {}
  regex_error(int code, const char* msg) : runtime_error(msg), __code(code) {}
  int code() const { return __code; }
  static const char* __ftl_rx_msg(int c) {
    static const char* const m[] = {"Invalid collating element in regular expression",
                                    "Invalid character class in regular expression",
                                    "Invalid escape in regular expression",
                                    "Invalid back reference in regular expression",
                                    "Mismatched '[' and ']' in regular expression",
                                    "Mismatched '(' and ')' in regular expression",
                                    "Mismatched '{' and '}' in regular expression",
                                    "Invalid range in '{}' in regular expression",
                                    "Invalid character range in regular expression",
                                    "Insufficient memory to compile regular expression",
                                    "Invalid '?', '*', or '+' in regular expression",
                                    "Complexity of regex match exceeded implementation limits",
                                    "Insufficient memory to determine regex match"};
    return c >= 0 && c <= 12 ? m[c] : "regex_error";
  }
  static const char* __ftl_rx_parse_msg(int c) {
    return c == 2   ? "Invalid escape at end of regular expression"
         : c == 4   ? "Unexpected character within '[...]' in regular expression"
         : c == 8   ? "Invalid range in bracket expression."
                    : __ftl_rx_msg(c);
  }
};
struct locale;
template <class C> struct regex_traits {
  using char_type = C;
  using string_type = basic_string<C>;
  using locale_type = locale;
  using char_class_type = unsigned;
  locale_type imbue(locale_type) { return locale_type(); }
  locale_type getloc() const { return locale_type(); }
  static unsigned long length(const C* p) { return char_traits<C>::length(p); }
  C translate(C c) const { return c; }
  static constexpr int __code(C c) {
    return sizeof(C) == 1 ? (unsigned char)c : (unsigned long)c < 128 ? (int)c : -1;
  }
  C translate_nocase(C c) const { return __code(c) < 0 ? c : (C)tolower(__code(c)); }
  template <class It, class It2> string_type transform(It f, It2 l) const { return string_type(f, (It)l); }
  template <class It, class It2> string_type transform_primary(It f, It2 l) const { return string_type(f, (It)l); }
  template <class It, class It2> string_type lookup_collatename(It f, It2 l) const {
    string_type n(f, (It)l);
    return n.size() == 1 ? n : string_type();
  }
  template <class It, class It2> char_class_type lookup_classname(It f, It2 l, bool icase = false) const {
    static const char* const names[] = {"upper", "lower", "alpha", "digit", "xdigit", "space", "blank", "cntrl", "punct", "graph", "print", "alnum", "d", "s", "w"};
    static const unsigned bits[] = {1, 2, 4, 8, 16, 32, 64, 128, 256, 512, 1024, 12, 8, 32, 12 | 2048};
    string n;
    for (; f != l; ++f) n += (char)tolower(__code(*f));
    for (int i = 0; i < 15; ++i)
      if (n == names[i]) return icase && i < 2 ? 4 : bits[i];
    return 0;
  }
  bool isctype(C ch, char_class_type m) const {
    int c = __code(ch);
    return ((m & 1) && isupper(c)) || ((m & 2) && islower(c)) || ((m & 4) && isalpha(c)) || ((m & 8) && isdigit(c)) || ((m & 16) && isxdigit(c)) || ((m & 32) && isspace(c)) || ((m & 64) && (c == ' ' || c == '\t'))
           || ((m & 128) && iscntrl(c)) || ((m & 256) && ispunct(c)) || ((m & 512) && isgraph(c)) || ((m & 1024) && isprint(c)) || ((m & 2048) && c == '_');
  }
  int value(C ch, int radix) const {
    int c = __code(ch), v = c < 128 ? __ftl_hexval(c) : -1;
    return v < radix ? v : -1;
  }
};

template <class C, class Tr = regex_traits<C>> class basic_regex {
 public:
  using value_type = C;
  using traits_type = Tr;
  using string_type = basic_string<C>;
  using flag_type = regex_constants::syntax_option_type;
  using locale_type = typename Tr::locale_type;
  void* __prog = nullptr;
  int __groups = 1;
  int __flags = ECMAScript;
  string __pat;
  static constexpr flag_type icase = regex_constants::icase, nosubs = regex_constants::nosubs,
                            optimize = regex_constants::optimize, collate = regex_constants::collate,
                            ECMAScript = regex_constants::ECMAScript, basic = regex_constants::basic,
                            extended = regex_constants::extended, awk = regex_constants::awk,
                            grep = regex_constants::grep, egrep = regex_constants::egrep,
                            multiline = regex_constants::multiline;
  void __compile() {
    if (__flags & (basic | extended | awk | grep | egrep)) throw regex_error(11, "FTLC does not support the std::regex POSIX grammars (basic, extended, awk, grep, egrep)");
    void* p = nullptr;
    int e = __ftl_rx_compile(__pat.c_str(), (long)__pat.size(), ((__flags & 1) ? 1 : 0) | ((__flags & multiline) ? 2 : 0) | ((__flags & nosubs) ? 8 : 0), &p, &__groups);
    if (e) throw regex_error(e - 1, regex_error::__ftl_rx_parse_msg(e - 1));
    __ftl_rx_free(__prog);
    __prog = p;
  }
  basic_regex() noexcept {}
  basic_regex(const basic_regex& o) : __prog(o.__prog), __groups(o.__groups), __flags(o.__flags), __pat(o.__pat) {
    if (__prog) __ftl_rx_ref(__prog);
  }
  basic_regex(basic_regex&& o) noexcept
      : __prog(o.__prog), __groups(o.__groups), __flags(o.__flags), __pat(static_cast<string&&>(o.__pat)) {
    o.__prog = nullptr;
  }
  basic_regex& operator=(const basic_regex& o) {
    if (this != &o) {
      basic_regex t(o);
      swap(t);
    }
    return *this;
  }
  basic_regex& operator=(basic_regex&& o) noexcept {
    swap(o);
    return *this;
  }
  ~basic_regex() { __ftl_rx_free(__prog); }
  explicit basic_regex(const char* p, flag_type f = ECMAScript) : __flags(f), __pat(p) { __compile(); }
  basic_regex(const char* p, unsigned long n, flag_type f = ECMAScript) : __flags(f), __pat(p, n) { __compile(); }
  template <class ST, class SA>
  explicit basic_regex(const basic_string<char, ST, SA>& p, flag_type f = ECMAScript) : __flags(f), __pat(p.data(), p.size()) {
    __compile();
  }
  template <class It> basic_regex(It b, It e, flag_type f = ECMAScript) : __flags(f), __pat(b, e) { __compile(); }
  basic_regex(initializer_list<char> il, flag_type f = ECMAScript) : __flags(f), __pat(il.begin(), il.end()) { __compile(); }
  basic_regex& operator=(const char* p) { return assign(p); }
  basic_regex& operator=(initializer_list<char> il) { return assign(il); }
  template <class ST, class SA> basic_regex& operator=(const basic_string<char, ST, SA>& p) { return assign(p); }
  basic_regex& assign(const basic_regex& o) { return *this = o; }
  basic_regex& assign(basic_regex&& o) noexcept { return *this = static_cast<basic_regex&&>(o); }
  basic_regex& assign(const char* p, flag_type f = ECMAScript) { return *this = basic_regex(p, f); }
  basic_regex& assign(const char* p, unsigned long n, flag_type f = ECMAScript) { return *this = basic_regex(p, n, f); }
  template <class ST, class SA> basic_regex& assign(const basic_string<char, ST, SA>& p, flag_type f = ECMAScript) {
    return *this = basic_regex(p, f);
  }
  template <class It> basic_regex& assign(It b, It e, flag_type f = ECMAScript) { return *this = basic_regex(b, e, f); }
  basic_regex& assign(initializer_list<char> il, flag_type f = ECMAScript) { return *this = basic_regex(il, f); }
  void swap(basic_regex& o) {
    std::swap(__prog, o.__prog);
    std::swap(__groups, o.__groups);
    std::swap(__flags, o.__flags);
    __pat.swap(o.__pat);
  }
  unsigned mark_count() const { return (__flags & nosubs) ? 0 : (unsigned)(__groups - 1); }
  flag_type flags() const { return flag_type(__flags); }
  locale imbue(locale) {
    __ftl_rx_free(__prog), __prog = nullptr, __groups = 1;
    return locale();
  }
  locale getloc() const { return locale(); }
};
typedef basic_regex<char> regex;
template <class C, class Tr> void swap(basic_regex<C, Tr>& a, basic_regex<C, Tr>& b) { a.swap(b); }
template <class It> basic_regex(It, It, regex_constants::syntax_option_type = regex_constants::ECMAScript)
    -> basic_regex<typename __ftl_rx_it<It>::value_type>;
template <class It> class sub_match : public pair<It, It> {
 public:
  using iterator = It;
  using value_type = typename __ftl_rx_it<It>::value_type;
  using difference_type = typename __ftl_rx_it<It>::difference_type;
  using string_type = basic_string<value_type>;
  bool matched = false;
  constexpr sub_match() : pair<It, It>() {}
  difference_type length() const { return matched ? (difference_type)std::distance(this->first, this->second) : 0; }
  string_type str() const { return matched ? string_type(this->first, this->second) : string_type(); }
  operator string_type() const { return str(); }
  auto __view() const {
    if constexpr (contiguous_iterator<It>) return basic_string_view<value_type>(to_address(this->first), length());
    else return str();
  }
  int compare(const string_type& s) const { return __view().compare(s); }
  int compare(const sub_match& s) const { return __view().compare(s.__view()); }
  int compare(const value_type* s) const { return __view().compare(s); }
  void swap(sub_match& s) {
    pair<It, It>::swap(s);
    std::swap(matched, s.matched);
  }
  bool operator==(const sub_match& o) const { return compare(o) == 0; }
  template <class ST, class SA> bool operator==(const basic_string<value_type, ST, SA>& s) const {
    return __view().compare(basic_string_view<value_type>(s.data(), s.size())) == 0;
  }
  bool operator==(const value_type* s) const { return compare(s) == 0; }
  bool operator==(const value_type& c) const { return compare(string_type(1, c)) == 0; }
  strong_ordering operator<=>(const sub_match& o) const { return compare(o) <=> 0; }
  bool operator<(const sub_match& o) const { return compare(o) < 0; }
  bool operator>(const sub_match& o) const { return compare(o) > 0; }
  bool operator<=(const sub_match& o) const { return compare(o) <= 0; }
  bool operator>=(const sub_match& o) const { return compare(o) >= 0; }
  template <class ST, class SA> strong_ordering operator<=>(const basic_string<value_type, ST, SA>& s) const {
    return compare(string_type(s.data(), s.size())) <=> 0;
  }
  strong_ordering operator<=>(const value_type* s) const { return compare(s) <=> 0; }
  strong_ordering operator<=>(const value_type& c) const { return compare(string_type(1, c)) <=> 0; }
};
typedef sub_match<const char*> csub_match;
typedef sub_match<string::const_iterator> ssub_match;
template <class C, class Tr, class It>
basic_ostream<C, Tr>& operator<<(basic_ostream<C, Tr>& os, const sub_match<It>& m) { return os << m.str(); }
template <class It> string operator+(const string& a, const sub_match<It>& b) { return a + b.str(); }
template <class It> string operator+(const sub_match<It>& a, const string& b) { return a.str() + b; }
template <class It> string operator+(const char* a, const sub_match<It>& b) { return string(a) + b.str(); }
template <class It> string operator+(const sub_match<It>& a, const char* b) { return a.str() + string(b); }

template <class S, class MR>
void __ftl_rx_format(S& out, const MR& m, const S& fmt, regex_constants::match_flag_type f);
template <class It, class A = allocator<sub_match<It>>> class match_results {
 public:
  using value_type = sub_match<It>;
  using const_reference = const value_type&;
  using reference = value_type&;
  using const_iterator = typename vector<value_type, A>::const_iterator;
  using iterator = const_iterator;
  using difference_type = typename __ftl_rx_it<It>::difference_type;
  using size_type = unsigned long;
  using allocator_type = A;
  using char_type = typename __ftl_rx_it<It>::value_type;
  using string_type = basic_string<char_type>;
  vector<value_type, A> __s;
  value_type __pre, __suf, __null;
  It __base = It();
  bool __ready = false;
  match_results() : match_results(A()) {}
  explicit match_results(const A& a) : __s(a) {}
  match_results(const match_results& o) = default;
  match_results(match_results&& o) noexcept = default;
  match_results(const match_results& o, const A& a)
      : __s(o.__s, a), __pre(o.__pre), __suf(o.__suf), __null(o.__null), __base(o.__base), __ready(o.__ready) {}
  match_results(match_results&& o, const A& a)
      : __s(static_cast<vector<value_type, A>&&>(o.__s), a), __pre(o.__pre), __suf(o.__suf), __null(o.__null),
        __base(o.__base), __ready(o.__ready) {}
  match_results& operator=(const match_results& o) = default;
  match_results& operator=(match_results&& o) noexcept = default;
  size_type size() const { return __s.size(); }
  size_type max_size() const { return __s.max_size(); }
  bool empty() const { return __s.empty(); }
  bool ready() const { return __ready; }
  const_reference operator[](size_type i) const { return i < __s.size() ? __s[i] : __null; }
  string_type str(size_type i = 0) const { return (*this)[i].str(); }
  difference_type length(size_type i = 0) const { return (*this)[i].length(); }
  difference_type position(size_type i = 0) const { return (difference_type)std::distance(__base, (*this)[i].first); }
  const_reference prefix() const { return __pre; }
  const_reference suffix() const { return __suf; }
  const_iterator begin() const { return __s.begin(); }
  const_iterator end() const { return __s.end(); }
  const_iterator cbegin() const { return __s.begin(); }
  const_iterator cend() const { return __s.end(); }
  allocator_type get_allocator() const { return __s.get_allocator(); }
  void swap(match_results& o) {
    __s.swap(o.__s), __pre.swap(o.__pre), __suf.swap(o.__suf), __null.swap(o.__null);
    std::swap(__base, o.__base), std::swap(__ready, o.__ready);
  }
  template <class Out>
  Out format(Out out, const char_type* f, const char_type* l,
             regex_constants::match_flag_type fl = regex_constants::format_default) const {
    string_type r;
    __ftl_rx_format(r, *this, string_type(f, l), fl);
    for (char_type c : r) *out++ = c;
    return out;
  }
  template <class Out, class ST, class SA>
  Out format(Out out, const basic_string<char_type, ST, SA>& f,
             regex_constants::match_flag_type fl = regex_constants::format_default) const {
    return format(out, f.data(), f.data() + f.size(), fl);
  }
  template <class ST, class SA>
  basic_string<char_type, ST, SA> format(const basic_string<char_type, ST, SA>& f,
                                         regex_constants::match_flag_type fl = regex_constants::format_default) const {
    string_type r;
    __ftl_rx_format(r, *this, string_type(f.data(), f.size()), fl);
    return basic_string<char_type, ST, SA>(r.data(), r.size());
  }
  string_type format(const char_type* f, regex_constants::match_flag_type fl = regex_constants::format_default) const {
    string_type r;
    __ftl_rx_format(r, *this, string_type(f), fl);
    return r;
  }
  void __set(const regex& re, It base, It b, It e, const long* caps) {
    int ng = (re.__flags & regex_constants::nosubs) ? 1 : re.__groups;
    __s.clear();
    __s.reserve(ng);
    __base = base;
    for (int g = 0; g < ng; g++) {
      value_type m;
      if (caps[2 * g] >= 0 && caps[2 * g + 1] >= 0) {
        m.first = base + caps[2 * g];
        m.second = base + caps[2 * g + 1];
        m.matched = true;
      } else {
        m.first = m.second = e;
      }
      __s.push_back(m);
    }
    __pre.first = b;
    __pre.second = __s[0].first;
    __pre.matched = __pre.first != __pre.second;
    __suf.first = __s[0].second;
    __suf.second = e;
    __suf.matched = __suf.first != __suf.second;
    __null.first = __null.second = e;
    __ready = true;
  }
};
template <class It, class A> bool operator==(const match_results<It, A>& a, const match_results<It, A>& b) {
  if (!a.ready() && !b.ready()) return true;
  if (a.ready() != b.ready() || a.size() != b.size()) return false;
  if (a.empty()) return true;
  if (!(a.prefix() == b.prefix()) || !(a.suffix() == b.suffix())) return false;
  for (unsigned long i = 0; i < a.size(); i++)
    if (!(a[i] == b[i])) return false;
  return true;
}
template <class It, class A> void swap(match_results<It, A>& a, match_results<It, A>& b) { a.swap(b); }
typedef match_results<const char*> cmatch;
typedef match_results<string::const_iterator> smatch;

inline int __ftl_rx_mode(int flags) {
  if (flags & 128) flags &= ~(1 | 4);
  int m = 0;
  if (flags & 1) m |= 8;
  if (flags & 2) m |= 16;
  if (flags & 4) m |= 32;
  if (flags & 8) m |= 64;
  if (flags & 32) m |= 4;
  if (flags & 64) m |= 1;
  return m | (flags & 128);
}
inline const char* __ftl_rx_ptr(const char* p) { return p; }
template <class C> const char* __ftl_rx_ptr(__ftl_string_iter<C> i) { return i.p; }
template <class It> inline bool __ftl_rx_run(const regex& re, It base, It b, It e, int mode, match_results<It>* m = nullptr) {
  long caps[40];
  long* cp = re.__groups <= 20 ? caps : (long*)__ftl_alloc(re.__groups * 16);
  int r = re.__prog ? __ftl_rx_exec(re.__prog, __ftl_rx_ptr(base), __ftl_rx_ptr(b), __ftl_rx_ptr(e), mode, cp) : 0;
  if (r > 0 && m) m->__set(re, base, b, e, cp);
  if (cp != caps) free(cp);
  if (r < 0) throw regex_error(11, "The complexity of an attempted match exceeded a predefined level.");
  if (!r && m) {
    m->__s.clear();
    m->__ready = true;
  }
  return r == 1;
}
#define __FTL_RX_ENTRY(name, extra_mode)                                                                                                                                                                                                       \
  inline bool name(const char* b, const char* e, cmatch& m, const regex& re, regex_constants::match_flag_type f = regex_constants::match_default) { return __ftl_rx_run(re, b, b, e, __ftl_rx_mode(f) extra_mode, &m); }                       \
  inline bool name(const char* b, const char* e, const regex& re, regex_constants::match_flag_type f = regex_constants::match_default) { return __ftl_rx_run(re, b, b, e, __ftl_rx_mode(f) extra_mode); }                             \
  template <class = void> bool name(const string&&, smatch&, const regex&, regex_constants::match_flag_type = regex_constants::match_default) = delete;                                                                                                                      \
  inline bool name(const string& s, smatch& m, const regex& re, regex_constants::match_flag_type f = regex_constants::match_default) { return __ftl_rx_run(re, s.begin(), s.begin(), s.end(), __ftl_rx_mode(f) extra_mode, &m); } \
  inline bool name(const string& s, const regex& re, regex_constants::match_flag_type f = regex_constants::match_default) { return __ftl_rx_run(re, s.c_str(), s.c_str(), s.c_str() + s.size(), __ftl_rx_mode(f) extra_mode); }       \
  inline bool name(const char* s, cmatch& m, const regex& re, regex_constants::match_flag_type f = regex_constants::match_default) { return name(s, s + strlen(s), m, re, f); }                                                                \
  inline bool name(const char* s, const regex& re, regex_constants::match_flag_type f = regex_constants::match_default) { return name(s, s + strlen(s), re, f); }
__FTL_RX_ENTRY(regex_match, | 3)
__FTL_RX_ENTRY(regex_search, )
#undef __FTL_RX_ENTRY

template <class S, class MR>
void __ftl_rx_format(S& out, const MR& m, const S& fmt, regex_constants::match_flag_type f) {
  long n = (long)fmt.size();
  auto put = [&](const auto& s) {
    if (s.matched) out.append(s.first, s.second);
  };
  if (f & regex_constants::format_sed) {
    for (long i = 0; i < n; i++) {
      auto c = fmt[i];
      if (c == '&') put(m[0]);
      else if (c == '\\' && i + 1 < n) {
        auto d = fmt[++i];
        if (d >= '0' && d <= '9') {
          if ((unsigned long)(d - '0') < m.size()) put(m[d - '0']);
        } else out += d;
      } else out += c;
    }
    return;
  }
  for (long i = 0; i < n; i++) {
    auto c = fmt[i];
    if (c != '$' || i + 1 >= n) {
      out += c;
      continue;
    }
    auto d = fmt[i + 1];
    if (d == '$') { out += '$'; i++; }
    else if (d == '&') { put(m[0]); i++; }
    else if (d == '`') { put(m.prefix()); i++; }
    else if (d == '\'') { put(m.suffix()); i++; }
    else if (d >= '0' && d <= '9') {
      long g = d - '0';
      i++;
      if (i + 1 < n && fmt[i + 1] >= '0' && fmt[i + 1] <= '9') {
        g = g * 10 + (fmt[i + 1] - '0');
        i++;
      }
      if (g < (long)m.size()) put(m[g]);
    } else out += c;
  }
}
inline string regex_replace(const string& s, const regex& re, const string& fmt, regex_constants::match_flag_type f = regex_constants::match_default);
inline string regex_replace(const string& s, const regex& re, const char* fmt, regex_constants::match_flag_type f = regex_constants::match_default) { return regex_replace(s, re, string(fmt), f); }

template <class It> class __ftl_rx_cursor {
 public:
  using value_type = match_results<It>;
  using difference_type = long;
  using pointer = const value_type*;
  using reference = const value_type&;
  using iterator_category = forward_iterator_tag;
  using iterator_concept = input_iterator_tag;
  It __b{};
  It __e{};
  const regex* __re = nullptr;
  int __f = 0;
  int __k = 1;
  value_type __m;
  bool __end = true;
  __ftl_rx_cursor() {}
  __ftl_rx_cursor(It, It, const regex&&, regex_constants::match_flag_type = regex_constants::match_default) = delete;
  __ftl_rx_cursor(It b, It e, const regex& re, regex_constants::match_flag_type f = regex_constants::match_default) : __b(b), __e(e), __re(&re), __f(f) {
    __end = !__ftl_rx_run(re, b, b, e, __ftl_rx_mode(f), &__m);
  }
  const value_type& operator*() const { return __m; }
  const value_type* operator->() const { return &__m; }
  __ftl_rx_cursor& operator++() {
    It s = __m.__s[0].second;
    It prevEnd = s;
    int mode = __ftl_rx_mode(__f);
    if (__m.__s[0].first == __m.__s[0].second) {
      if (s == __e) {
        __end = true;
        return *this;
      }
      if (__ftl_rx_run(*__re, s, s, __e, mode | 1 | 4, &__m)) {
        __m.__base = __b;
        __m.__pre.first = s;
        __m.__pre.matched = false;
        return *this;
      }
      s += __k;
    }
    __f |= regex_constants::match_prev_avail;
    __end = !__ftl_rx_run(*__re, __b, s, __e, mode, &__m);
    if (!__end) {
      __m.__pre.first = prevEnd;
      __m.__pre.matched = prevEnd != __m.__pre.second;
    }
    return *this;
  }
  __ftl_rx_cursor operator++(int) {
    __ftl_rx_cursor t = *this;
    ++*this;
    return t;
  }
  bool operator==(const __ftl_rx_cursor& o) const {
    if (__end || o.__end) return __end == o.__end;
    return __b == o.__b && __e == o.__e && __re == o.__re && __f == o.__f && __m.__s[0].first == o.__m.__s[0].first && __m.__s[0].second == o.__m.__s[0].second;
  }
  bool operator==(default_sentinel_t) const { return __end; }
};
using cregex_iterator = __ftl_rx_cursor<const char*>;
using sregex_iterator = __ftl_rx_cursor<string::const_iterator>;
inline string __ftl_rx_replace(const char* b, const char* e, const regex& re, const string& fmt, regex_constants::match_flag_type f) {
  string out;
  const char* lastEnd = b;
  cregex_iterator it(b, e, re, f), end;
  for (; it != end; ++it) {
    if (!(f & 512)) out.append(it->prefix().first, (unsigned long)(it->prefix().second - it->prefix().first));
    __ftl_rx_format(out, *it, fmt, f);
    lastEnd = (*it)[0].second;
    if (f & 1024) break;
  }
  if (!(f & 512)) out.append(lastEnd, (unsigned long)(e - lastEnd));
  return out;
}
inline string regex_replace(const string& s, const regex& re, const string& fmt, regex_constants::match_flag_type f) {
  return __ftl_rx_replace(s.data(), s.data() + s.size(), re, fmt, f);
}
template <class It> string __ftl_rx_copy(It b, It e, int before) {
  string s(before, '\n');
  s.append(b, e);
  if constexpr (requires { --b; })
    if (before) s[0] = *--b;
  return s;
}
template <class Out, class It> Out regex_replace(Out out, It b, It e, const regex& re, const string& fmt, regex_constants::match_flag_type f = regex_constants::match_default) {
  int before = (f & regex_constants::match_prev_avail) != 0;
  string s = __ftl_rx_copy(b, e, before);
  string r = __ftl_rx_replace(s.data() + before, s.data() + s.size(), re, fmt, f);
  for (char c : r) {
    *out = c;
    ++out;
  }
  return out;
}
template <class Out, class It> Out regex_replace(Out out, It b, It e, const regex& re, const char* fmt, regex_constants::match_flag_type f = regex_constants::match_default) {
  return regex_replace(out, b, e, re, string(fmt), f);
}

template <class It> class __ftl_rx_tokens {
 public:
  using value_type = sub_match<It>;
  using difference_type = long;
  using pointer = const value_type*;
  using reference = const value_type&;
  using iterator_category = forward_iterator_tag;
  using iterator_concept = input_iterator_tag;
  __ftl_rx_cursor<It> __it;
  vector<int> __subs;
  long __k = 0;
  value_type __cur;
  bool __end = true;
  bool __tail = false;
  void __settle() {
    if (__it.__end) {
      if (!__tail && __has(-1) && (!__any || __lastEnd != __it.__e)) {
        __tail = true;
        __cur.first = __lastEnd;
        __cur.second = __it.__e;
        __cur.matched = true;
        __end = false;
        return;
      }
      __end = true;
      return;
    }
    int s = __subs[__k];
    __cur = s == -1 ? __it.__m.prefix() : __it.__m[s];
    __end = false;
  }
  bool __has(int s) const {
    for (long i = 0; i < (long)__subs.size(); i++)
      if (__subs[i] == s) return true;
    return false;
  }
  It __lastEnd{};
  bool __any = false;
  __ftl_rx_tokens() {}
  __ftl_rx_tokens(It, It, const regex&&, int = 0, regex_constants::match_flag_type = regex_constants::match_default) = delete;
  __ftl_rx_tokens(It, It, const regex&&, initializer_list<int>, regex_constants::match_flag_type = regex_constants::match_default) = delete;
  __ftl_rx_tokens(It, It, const regex&&, const vector<int>&, regex_constants::match_flag_type = regex_constants::match_default) = delete;
  template <unsigned long N> __ftl_rx_tokens(It, It, const regex&&, const int (&)[N], regex_constants::match_flag_type = regex_constants::match_default) = delete;
  __ftl_rx_tokens(It b, It e, const regex& re, int sub = 0, regex_constants::match_flag_type f = regex_constants::match_default)
      : __ftl_rx_tokens(b, e, re, &sub, &sub + 1, f) {}
  __ftl_rx_tokens(It b, It e, const regex& re, initializer_list<int> subs, regex_constants::match_flag_type f = regex_constants::match_default)
      : __ftl_rx_tokens(b, e, re, subs.begin(), subs.end(), f) {}
  __ftl_rx_tokens(It b, It e, const regex& re, const vector<int>& subs,
                        regex_constants::match_flag_type f = regex_constants::match_default)
      : __ftl_rx_tokens(b, e, re, subs.data(), subs.data() + subs.size(), f) {}
  template <unsigned long N>
  __ftl_rx_tokens(It b, It e, const regex& re, const int (&subs)[N],
                        regex_constants::match_flag_type f = regex_constants::match_default)
      : __ftl_rx_tokens(b, e, re, subs + 0, subs + N, f) {}
  __ftl_rx_tokens(It b, It e, const regex& re, const int* sb, const int* se,
                        regex_constants::match_flag_type f)
      : __it(b, e, re, f) {
    for (const int* p = sb; p != se; ++p) __subs.push_back(*p);
    __lastEnd = b;
    __any = !__it.__end;
    __settle();
  }
  const value_type& operator*() const { return __cur; }
  const value_type* operator->() const { return &__cur; }
  __ftl_rx_tokens& operator++() {
    if (__tail) {
      __end = true;
      return *this;
    }
    if (++__k >= (long)__subs.size()) {
      __k = 0;
      __lastEnd = __it.__m.__s[0].second;
      ++__it;
    }
    __settle();
    return *this;
  }
  __ftl_rx_tokens operator++(int) {
    __ftl_rx_tokens t = *this;
    ++*this;
    return t;
  }
  bool operator==(const __ftl_rx_tokens& o) const {
    if (__end || o.__end) return __end == o.__end;
    if (__tail || o.__tail) return __tail == o.__tail && __cur == o.__cur;
    return __it == o.__it && __k == o.__k && __subs == o.__subs;
  }
  bool operator==(default_sentinel_t) const { return __end; }
};
using cregex_token_iterator = __ftl_rx_tokens<const char*>;
using sregex_token_iterator = __ftl_rx_tokens<string::const_iterator>;
template <class It, class A>
void __ftl_rx_map(match_results<It, A>& m, It b, const char* base, const cmatch& c, int k = 1) {
  m.__s.clear();
  m.__base = b;
  m.__ready = true;
  auto one = [&](sub_match<It>& d, const csub_match& x) {
    d.first = std::next(b, (x.first - base) / k), d.second = std::next(b, (x.second - base) / k), d.matched = x.matched;
  };
  for (const csub_match& x : c.__s) one(m.__s.emplace_back(), x);
  if (!c.__s.empty()) one(m.__pre, c.__pre), one(m.__suf, c.__suf), one(m.__null, c.__null);
}
template <class It> requires(!is_same_v<It, const char*>)
bool regex_search(It b, It e, match_results<It>& m, const regex& re, regex_constants::match_flag_type f = regex_constants::match_default) {
  if constexpr (requires { __ftl_rx_ptr(b); }) return __ftl_rx_run(re, b, b, e, __ftl_rx_mode(f) | 0, &m);
  else {
    int before = (f & regex_constants::match_prev_avail) != 0;
    string s = __ftl_rx_copy(b, e, before);
    cmatch c;
    bool r = regex_search(s.data() + before, s.data() + s.size(), c, re, f);
    __ftl_rx_map(m, b, s.data() + before, c);
    return r;
  }
}
template <class It> requires(!is_pointer_v<It>)
bool regex_search(It b, It e, const regex& re, regex_constants::match_flag_type f = regex_constants::match_default) {
  if constexpr (requires { __ftl_rx_ptr(b); }) return __ftl_rx_run(re, b, b, e, __ftl_rx_mode(f) | 0);
  else {
    int before = (f & regex_constants::match_prev_avail) != 0;
    string s = __ftl_rx_copy(b, e, before);
    return regex_search(s.data() + before, s.data() + s.size(), re, f);
  }
}
template <class It> requires(!is_same_v<It, const char*>)
bool regex_match(It b, It e, match_results<It>& m, const regex& re, regex_constants::match_flag_type f = regex_constants::match_default) {
  if constexpr (requires { __ftl_rx_ptr(b); }) return __ftl_rx_run(re, b, b, e, __ftl_rx_mode(f) | 3, &m);
  else {
    int before = (f & regex_constants::match_prev_avail) != 0;
    string s = __ftl_rx_copy(b, e, before);
    cmatch c;
    bool r = regex_match(s.data() + before, s.data() + s.size(), c, re, f);
    __ftl_rx_map(m, b, s.data() + before, c);
    return r;
  }
}
template <class It> requires(!is_pointer_v<It>)
bool regex_match(It b, It e, const regex& re, regex_constants::match_flag_type f = regex_constants::match_default) {
  if constexpr (requires { __ftl_rx_ptr(b); }) return __ftl_rx_run(re, b, b, e, __ftl_rx_mode(f) | 3);
  else {
    int before = (f & regex_constants::match_prev_avail) != 0;
    string s = __ftl_rx_copy(b, e, before);
    return regex_match(s.data() + before, s.data() + s.size(), re, f);
  }
}
