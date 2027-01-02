// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

//@section filesystem
namespace filesystem {
using __str = string;
template <class P> struct __path_iter {
  using iterator_category = bidirectional_iterator_tag;
  using value_type = P;
  using difference_type = long;
  using pointer = const P*;
  using reference = const P&;
  const P* __p = nullptr;
  unsigned long __b = (unsigned long)-1;
  P __e;
  void __set(unsigned long b) {
    __b = b;
    const auto& s = __p->__s;
    if (b == (unsigned long)-1 || b == s.size()) __e.__s.clear();
    else if (s[b] == '/') __e.__s.assign(s.data(), s.find_first_not_of('/') == s.npos ? s.size() : 1);
    else {
      unsigned long e = s.find('/', b);
      __e.__s.assign(s.data() + b, (e == s.npos ? s.size() : e) - b);
    }
  }
  const P& operator*() const { return __e; }
  const P* operator->() const { return &__e; }
  __path_iter& operator++() {
    const auto& s = __p->__s;
    unsigned long n = (unsigned long)-1, e;
    if (__b == s.size()) {
    } else if (s[__b] == '/') n = s.find_first_not_of('/');
    else if ((e = s.find('/', __b)) != s.npos) n = s.find_first_not_of('/', e), n = n == s.npos ? s.size() : n;
    __set(n);
    return *this;
  }
  __path_iter operator++(int) {
    __path_iter t = *this;
    ++*this;
    return t;
  }
  __path_iter& operator--() {
    const auto& s = __p->__s;
    bool slashes = s.find_first_not_of('/') == s.npos;
    if (__b == (unsigned long)-1 && !slashes && s.back() == '/') return __set(s.size()), *this;
    unsigned long k = __b != (unsigned long)-1 ? s.find_last_not_of('/', __b - 1) : slashes ? s.npos : s.size() - 1;
    unsigned long r = k == s.npos ? s.npos : s.rfind('/', k);
    __set(r == s.npos ? 0 : r + 1);
    return *this;
  }
  __path_iter operator--(int) {
    __path_iter t = *this;
    --*this;
    return t;
  }
  bool operator==(const __path_iter& o) const { return __b == o.__b; }
};
void __not_unicode();
inline const __str& __unicode(const __str& s) {
  basic_string<char32_t> u = __ftl_widen<char32_t>(s.data(), s.size());
  bool ok = __ftl_wnarrow(u.data(), u.size()) == s;
  for (char32_t c : u) ok = ok && c < 0x110000 && c - 0xd800 >= 0x800;
  if (!ok) __not_unicode();
  return s;
}
template <class C> __str __narrow(const C* p, unsigned long n) { return __unicode(__ftl_wnarrow(p, n)); }
template <class C> basic_string<C> __widen(const __str& s) { return __unicode(s), __ftl_widen<C>(s.data(), s.size()); }
class path {
 public:
  __str __s;
  using value_type = char;
  using string_type = __str;
  static constexpr char preferred_separator = '/';
  enum format : unsigned char { native_format, generic_format, auto_format };
  path() noexcept {}
  path(const __str& s, format = auto_format) : __s(s) {}
  template <class Tr, class A> path(const basic_string<char, Tr, A>& s, format = auto_format) : __s(s.data(), s.size()) {}
  path(const char* s, format = auto_format) : __s(s) {}
  template <class S> requires is_same_v<S, string_view> path(const S& s, format = auto_format) : __s(s.data(), s.size()) {}
  template <class C, class Tr>
  requires(!is_same_v<basic_string_view<C, Tr>, string_view> && (is_same_v<C, char> || __ftl_wide_char<C>))
  path(const basic_string_view<C, Tr>& s, format = auto_format) : path(s.begin(), s.end()) {}
  path(const char8_t* s, format = auto_format) : __s((const char*)s) {}
  template <class C> requires is_same_v<C, char8_t>
  path(const basic_string<C>& s, format = auto_format) : __s((const char*)s.data(), s.size()) {}
  template <class C> requires(is_same_v<C, wchar_t> || is_same_v<C, char16_t> || is_same_v<C, char32_t>)
  path(const basic_string<C>& s, format = auto_format) : __s(__narrow(s.data(), s.size())) {}
  template <class C> requires(is_same_v<C, wchar_t> || is_same_v<C, char16_t> || is_same_v<C, char32_t>)
  path(const C* s, format = auto_format) : __s(__narrow(s, char_traits<C>::length(s))) {}
  template <class It, class C = remove_cvref_t<decltype(*declval<It&>())>>
  requires(is_same_v<C, char> || is_same_v<C, char8_t> || is_same_v<C, wchar_t> || is_same_v<C, char16_t> || is_same_v<C, char32_t>)
  path(It first, It last, format = auto_format) {
    if constexpr (sizeof(C) == 1)
      for (; first != last; ++first) __s.push_back((char)*first);
    else {
      basic_string<C> w;
      for (; first != last; ++first) w.push_back(*first);
      __s = __narrow(w.data(), w.size());
    }
  }
  template <class It, class C = typename iterator_traits<It>::value_type,
            class = typename iterator_traits<It>::iterator_category>
  requires(!is_pointer_v<It> && (is_same_v<C, char> || __ftl_wide_char<C>))
  path(It it, format = auto_format) {
    basic_string<C> w;
    for (; *it != C(); ++it) w.push_back(*it);
    *this = path(w.begin(), w.end());
  }
  auto wstring() const { return __widen<wchar_t>(__s); }
  auto u16string() const { return __widen<char16_t>(__s); }
  auto u32string() const { return __widen<char32_t>(__s); }
  auto generic_wstring() const { return generic_string<wchar_t>(); }
  template <class C, class Tr = char_traits<C>, class A = allocator<C>> basic_string<C, Tr, A> string(const A& a = A()) const {
    if constexpr (is_same_v<basic_string<C, Tr, A>, basic_string<C>> && sizeof(C) == 1)
      return basic_string<C>((const C*)__s.data(), __s.size());
    else if constexpr (sizeof(C) == 1) return basic_string<C, Tr, A>((const C*)__s.data(), __s.size(), a);
    else {
      basic_string<C> w = __widen<C>(__s);
      if constexpr (is_same_v<basic_string<C, Tr, A>, basic_string<C>>) return w;
      else return basic_string<C, Tr, A>(w.data(), w.size(), a);
    }
  }
  template <class C, class Tr = char_traits<C>, class A = allocator<C>>
  basic_string<C, Tr, A> generic_string(const A& a = A()) const { return path(generic_string()).string<C, Tr, A>(a); }
  auto generic_u16string() const { return generic_string<char16_t>(); }
  auto generic_u32string() const { return generic_string<char32_t>(); }
  const __str& native() const noexcept { return __s; }
  __str __ftl_fmt_path(int t) const { return t == '?' || t == 'G' ? __ftl_fmt_quoted(__s) : __s; }
  const char* c_str() const noexcept { return __s.c_str(); }
  __str string() const { return __s; }
  __str generic_string() const {
    if (__s.find("//") == __str::npos) return __s;
    __str r;
    for (char c : __s)
      if (c != '/' || r.empty() || r.back() != '/') r += c;
    return r;
  }
  basic_string<char8_t> u8string() const { return basic_string<char8_t>((const char8_t*)__s.data(), __s.size()); }
  basic_string<char8_t> generic_u8string() const { return generic_string<char8_t>(); }
  operator __str() const { return __s; }
  bool empty() const { return __s.empty(); }
  void clear() { __s.clear(); }
  bool is_absolute() const { return !__s.empty() && __s[0] == '/'; }
  bool is_relative() const { return !is_absolute(); }
  bool has_root_directory() const { return is_absolute(); }
  path root_directory() const { return is_absolute() ? path("/") : path(); }
  path root_name() const { return path(); }
  path root_path() const { return root_directory(); }
  bool has_root_path() const { return is_absolute(); }
  bool has_root_name() const { return false; }
  bool has_relative_path() const { return __s.find_first_not_of('/') != __str::npos; }
  bool has_stem() const { return has_filename(); }
  path filename() const {
    unsigned long k = __s.rfind('/');
    return k == __str::npos ? path(__s) : path(__s.substr(k + 1));
  }
  bool has_filename() const { return !__s.empty() && __s.back() != '/'; }
  path parent_path() const {
    unsigned long k = __s.rfind('/');
    if (k == __str::npos) return path();
    if (__s.find_first_not_of('/') == __str::npos) return *this;
    unsigned long e = k;
    while (e > 0 && __s[e - 1] == '/') --e;
    if (e == 0) return path("/");
    return path(__s.substr(0, e));
  }
  bool has_parent_path() const { return __s.find('/') != __str::npos; }
  path stem() const {
    __str f = filename().__s;
    if (f == "." || f == "..") return path(f);
    unsigned long d = f.rfind('.');
    return d == __str::npos || d == 0 ? path(f) : path(f.substr(0, d));
  }
  path extension() const {
    __str f = filename().__s;
    if (f == "." || f == "..") return path();
    unsigned long d = f.rfind('.');
    return d == __str::npos || d == 0 ? path() : path(f.substr(d));
  }
  bool has_extension() const {
    unsigned long d = __s.rfind('.');
    return d != __str::npos && d && __s[d - 1] != '/' && __s.find('/', d) == __str::npos
           && !(d + 1 == __s.size() && __s[d - 1] == '.' && (d == 1 || __s[d - 2] == '/'));
  }
  path relative_path() const {
    unsigned long k = 0;
    while (k < __s.size() && __s[k] == '/') ++k;
    return path(__s.substr(k));
  }
  path& operator/=(const path& p) {
    if (p.is_absolute()) {
      __s = p.__s;
      return *this;
    }
    if (!__s.empty() && __s.back() != '/') __s += '/';
    __s += p.__s;
    return *this;
  }
  path& append(const path& p) { return *this /= p; }
  path& assign(const path& p) {
    __s = p.__s;
    return *this;
  }
  template <class It> path& assign(It f, It l) { return assign(path(f, l)); }
  template <class It> path& append(It f, It l) { return *this /= path(f, l); }
  template <class It> path& concat(It f, It l) { return *this += path(f, l); }
  path& operator+=(const path& p) {
    __s += p.__s;
    return *this;
  }
  path& operator+=(char c) {
    __s += c;
    return *this;
  }
  template <class C> requires __ftl_wide_char<C> path& operator+=(C c) { return *this += path(&c, &c + 1); }
  path& concat(const path& p) { return *this += p; }
  path& remove_filename() {
    unsigned long k = __s.rfind('/');
    __s = k == __str::npos ? __str() : __s.substr(0, k + 1);
    return *this;
  }
  path& make_preferred() noexcept { return *this; }
  void swap(path& o) noexcept { __s.swap(o.__s); }
  path& replace_filename(const path& p) {
    remove_filename();
    return *this /= p;
  }
  path& replace_extension(const path& p = path()) {
    __str e = extension().__s;
    __s.resize(__s.size() - e.size());
    if (!p.empty() && p.__s[0] != '.') __s += '.';
    __s += p.__s;
    return *this;
  }
  vector<__str> __elements() const {
    vector<__str> r;
    unsigned long i = 0;
    if (is_absolute()) {
      r.push_back("/");
      while (i < __s.size() && __s[i] == '/') ++i;
    }
    while (i < __s.size()) {
      unsigned long e = __s.find('/', i);
      if (e == __str::npos) e = __s.size();
      r.push_back(__s.substr(i, e - i));
      while (e < __s.size() && __s[e] == '/') ++e;
      if (e == __s.size() && __s.back() == '/') r.push_back(__str());
      i = e;
    }
    return r;
  }
  path lexically_normal() const {
    if (__s.empty()) return path();
    vector<__str> parts;
    bool rooted = is_absolute(), slash = false;
    vector<__str> el = __elements();
    for (unsigned long i = rooted ? 1 : 0; i < el.size(); ++i) {
      const __str& e = el[i];
      slash = false;
      if (e.empty() || e == ".") {
        slash = true;
      } else if (e == "..") {
        if (!parts.empty() && parts.back() != "..") {
          parts.pop_back();
          slash = true;
        } else if (!rooted) {
          parts.push_back(e);
        }
      } else {
        parts.push_back(e);
      }
    }
    __str r = rooted ? __str("/") : __str();
    for (unsigned long i = 0; i < parts.size(); ++i) {
      if (i) r += '/';
      r += parts[i];
    }
    if (parts.empty()) return path(rooted ? __str("/") : __str("."));
    if (slash && parts.back() != "..") r += '/';
    return path(r);
  }
  path lexically_relative(const path& base) const {
    vector<__str> a = __elements(), b = base.__elements();
    if (is_absolute() != base.is_absolute()) return path();
    unsigned long i = 0;
    while (i < a.size() && i < b.size() && a[i] == b[i]) ++i;
    if (i == a.size() && i == b.size()) return path(".");
    long n = 0;
    for (unsigned long j = i; j < b.size(); ++j) {
      if (b[j] == "..") --n;
      else if (!b[j].empty() && b[j] != ".") ++n;
    }
    if (n < 0) return path();
    if (n == 0 && (i == a.size() || a[i].empty())) return path(".");
    path r;
    for (long k = 0; k < n; ++k) r /= path("..");
    for (unsigned long j = i; j < a.size(); ++j) r /= path(a[j]);
    return r;
  }
  path lexically_proximate(const path& base) const {
    path r = lexically_relative(base);
    return r.empty() ? *this : r;
  }
  int compare(const path& o) const noexcept {
    const __str &a = __s, &b = o.__s;
    if (a == b) return 0;
    long n = (long)a.size(), m = (long)b.size(), i = 0, j = 0;
    bool ra = n && a[0] == '/', rb = m && b[0] == '/';
    if (ra != rb) return ra ? 1 : -1;
    while (i < n && a[i] == '/') ++i;
    while (j < m && b[j] == '/') ++j;
    for (;;) {
      int ca = i == n ? -1 : a[i] == '/' ? 0 : (unsigned char)a[i] + 1;
      int cb = j == m ? -1 : b[j] == '/' ? 0 : (unsigned char)b[j] + 1;
      if (ca != cb) return ca < cb ? -1 : 1;
      if (ca < 0) return 0;
      for (++i, (void)++j; !ca && i < n && a[i] == '/';) ++i;
      while (!cb && j < m && b[j] == '/') ++j;
    }
  }
  using iterator = __path_iter<path>;
  using const_iterator = __path_iter<path>;
  __path_iter<path> begin() const {
    __path_iter<path> it;
    it.__p = this;
    if (!__s.empty()) it.__set(0);
    return it;
  }
  __path_iter<path> end() const {
    __path_iter<path> it;
    it.__p = this;
    return it;
  }
  template <class C, class Tr> friend basic_ostream<C, Tr>& operator<<(basic_ostream<C, Tr>& os, const path& p) {
    if constexpr (is_same_v<basic_ostream<C, Tr>, ostream>) return os << quoted(p.__s);
    else return os << quoted(p.string<C, Tr>());
  }
  template <class C, class Tr> friend basic_istream<C, Tr>& operator>>(basic_istream<C, Tr>& is, path& p) {
    basic_string<C, Tr> s;
    if (is >> quoted(s)) p = path(s.data(), s.data() + s.size());
    return is;
  }
};
template <class S> requires requires(const S& s) { path(s); } path u8path(const S& s) { return path(s); }
template <class It> requires(!is_same_v<It, __str>) path u8path(It f, It l) {
  __str s;
  for (; f != l; ++f) s.push_back((char)*f);
  return path(s);
}
inline path operator/(const path& a, const path& b) {
  path r = a;
  r /= b;
  return r;
}
inline unsigned long hash_value(const path& p) noexcept {
  unsigned long h = p.is_absolute();
  for (const auto& e : p.__elements()) h = h * 0x9e3779b97f4a7c15UL ^ __ftl_hash_bytes(e.data(), e.size());
  return h;
}
inline bool operator==(const path& a, const path& b) noexcept { return a.compare(b) == 0; }
inline bool operator!=(const path& a, const path& b) noexcept { return a.compare(b) != 0; }
inline bool operator<(const path& a, const path& b) noexcept { return a.compare(b) < 0; }
inline bool operator>(const path& a, const path& b) noexcept { return a.compare(b) > 0; }
inline bool operator<=(const path& a, const path& b) noexcept { return a.compare(b) <= 0; }
inline bool operator>=(const path& a, const path& b) noexcept { return a.compare(b) >= 0; }
inline strong_ordering operator<=>(const path& a, const path& b) noexcept { return a.compare(b) <=> 0; }

class filesystem_error : public system_error {
 public:
  path __p1, __p2;
  filesystem_error(const __str& what, error_code ec) noexcept(false) : system_error(ec, "filesystem error: " + what) {}
  filesystem_error(const __str& what, const path& p1, error_code ec) noexcept(false)
      : system_error(ec, "filesystem error: " + what), __p1(p1) { __msg += " [" + __p1.native() + "]"; }
  filesystem_error(const __str& what, const path& p1, const path& p2, error_code ec) noexcept(false)
      : system_error(ec, "filesystem error: " + what), __p1(p1), __p2(p2) {
    __msg += " [" + __p1.native() + "] [" + __p2.native() + "]";
  }
  const path& path1() const noexcept { return __p1; }
  const path& path2() const noexcept { return __p2; }
};
inline void __not_unicode() {
  throw filesystem_error("Cannot convert character sequence", make_error_code(errc::illegal_byte_sequence));
}

enum class file_type { none = 0, not_found = -1, regular = 1, directory = 2, symlink = 3, block = 4, character = 5,
                       fifo = 6, socket = 7, unknown = 8 };
enum class perms : unsigned {
  none = 0, owner_read = 0400, owner_write = 0200, owner_exec = 0100, owner_all = 0700, group_read = 040,
  group_write = 020, group_exec = 010, group_all = 070, others_read = 04, others_write = 02, others_exec = 01,
  others_all = 07, all = 0777, set_uid = 04000, set_gid = 02000, sticky_bit = 01000, mask = 07777, unknown = 0xFFFF
};
#define __FTL_FS_BITMASK(E)                                                                                     \
  constexpr E operator&(E a, E b) noexcept { return E((unsigned)a & (unsigned)b); }                         \
  constexpr E operator|(E a, E b) noexcept { return E((unsigned)a | (unsigned)b); }                         \
  constexpr E operator^(E a, E b) noexcept { return E((unsigned)a ^ (unsigned)b); }                         \
  constexpr E operator~(E a) noexcept { return E(~(unsigned)a); }                                           \
  constexpr E& operator&=(E& a, E b) noexcept { return a = a & b; }                                         \
  constexpr E& operator|=(E& a, E b) noexcept { return a = a | b; }                                         \
  constexpr E& operator^=(E& a, E b) noexcept { return a = a ^ b; }
__FTL_FS_BITMASK(perms)
enum class perm_options : unsigned { replace = 1, add = 2, remove = 4, nofollow = 8 };
__FTL_FS_BITMASK(perm_options)
enum class copy_options : unsigned short {
  none = 0, skip_existing = 1, overwrite_existing = 2, update_existing = 4, recursive = 8, copy_symlinks = 16,
  skip_symlinks = 32, directories_only = 64, create_symlinks = 128, create_hard_links = 256
};
__FTL_FS_BITMASK(copy_options)
inline bool __has(copy_options a, copy_options b) { return ((unsigned)a & (unsigned)b) != 0; }

class file_status {
 public:
  file_type __t = file_type::none;
  perms __p = perms::unknown;
  file_status() noexcept {}
  explicit file_status(file_type t, perms p = perms::unknown) noexcept : __t(t), __p(p) {}
  file_type type() const noexcept { return __t; }
  perms permissions() const noexcept { return __p; }
  void type(file_type t) noexcept { __t = t; }
  void permissions(perms p) noexcept { __p = p; }
  friend bool operator==(const file_status& a, const file_status& b) noexcept {
    return a.__t == b.__t && a.__p == b.__p;
  }
};
inline bool status_known(file_status s) noexcept { return s.type() != file_type::none; }
inline bool exists(file_status s) noexcept { return s.type() != file_type::none && s.type() != file_type::not_found; }
inline bool is_symlink(file_status s) noexcept { return s.type() == file_type::symlink; }

inline void __set_errno(error_code& ec) { ec.assign(errno, generic_category()); }
inline void __check(const char* what, const path& p, const error_code& ec) {
  if (ec) throw filesystem_error(what, p, ec);
}
inline void __check(const char* what, const path& p1, const path& p2, const error_code& ec) {
  if (ec) throw filesystem_error(what, p1, p2, ec);
}
#define __FTL_FS_THROWING(R, name, params, args, ...) \
  inline R name params {                              \
    error_code ec;                                    \
    R r = name args;                                  \
    __check(__VA_ARGS__, ec);                         \
    return r;                                         \
  }
#define __FTL_FS_THROWING_VOID(name, params, args, ...) \
  inline void name params {                           \
    error_code ec;                                    \
    name args;                                        \
    __check(__VA_ARGS__, ec);                         \
  }
inline constexpr file_type __fs_types[16] = {file_type::none, file_type::fifo, file_type::character, file_type::none,
    file_type::directory, file_type::none, file_type::block, file_type::none, file_type::regular, file_type::none,
    file_type::symlink, file_type::none, file_type::socket, file_type::none, file_type::none, file_type::none};
inline file_status __status(const path& p, error_code& ec, bool follow) {
  struct stat st;
  ec.clear();
  if ((follow ? ::stat(p.c_str(), &st) : ::lstat(p.c_str(), &st)) != 0) {
    __set_errno(ec);
    return errno == 2 || errno == 20 ? file_status(file_type::not_found) : file_status();
  }
  return file_status(__fs_types[st.st_mode >> 12 & 15], perms(st.st_mode & 07777));
}
inline file_status status(const path& p, error_code& ec) noexcept { return __status(p, ec, true); }
inline file_status symlink_status(const path& p, error_code& ec) noexcept { return __status(p, ec, false); }
inline file_status status(const path& p) {
  error_code ec;
  file_status s = status(p, ec);
  if (s.type() != file_type::not_found) __check("status", p, ec);
  return s;
}
inline file_status symlink_status(const path& p) {
  error_code ec;
  file_status s = symlink_status(p, ec);
  if (s.type() != file_type::not_found) __check("symlink_status", p, ec);
  return s;
}
inline bool exists(const path& p, error_code& ec) noexcept {
  file_status s = status(p, ec);
  if (s.type() != file_type::none) ec.clear();
  return exists(s);
}
inline bool exists(const path& p) { return exists(status(p)); }
inline bool is_symlink(const path& p, error_code& ec) noexcept { return is_symlink(symlink_status(p, ec)); }
inline bool is_symlink(const path& p) { return is_symlink(symlink_status(p)); }
#define __FTL_FS_IS(name, kind)                                                                          \
  inline bool name(file_status s) noexcept { return s.type() == file_type::kind; }                    \
  inline bool name(const path& p, error_code& ec) noexcept { return name(status(p, ec)); }             \
  inline bool name(const path& p) { return name(status(p)); }
__FTL_FS_IS(is_regular_file, regular)
__FTL_FS_IS(is_directory, directory)
__FTL_FS_IS(is_block_file, block)
__FTL_FS_IS(is_character_file, character)
__FTL_FS_IS(is_fifo, fifo)
__FTL_FS_IS(is_socket, socket)
#undef __FTL_FS_IS
inline bool is_other(file_status s) noexcept { return exists(s) && !is_regular_file(s) && !is_directory(s) && !is_symlink(s); }
inline bool is_other(const path& p, error_code& ec) noexcept { return is_other(status(p, ec)); }
inline bool is_other(const path& p) { return is_other(status(p)); }
inline unsigned long hard_link_count(const path& p, error_code& ec) noexcept {
  struct stat st;
  ec.clear();
  if (::stat(p.c_str(), &st) == 0) return (unsigned long)st.st_nlink;
  __set_errno(ec);
  return (unsigned long)-1;
}
__FTL_FS_THROWING(unsigned long, hard_link_count, (const path& p), (p, ec), "cannot get link count", p)

inline unsigned long file_size(const path& p, error_code& ec) noexcept {
  struct stat st;
  ec.clear();
  if (::stat(p.c_str(), &st) != 0) {
    __set_errno(ec);
    return (unsigned long)-1;
  }
  if ((st.st_mode & 0170000) != 0100000) {
    ec.assign((st.st_mode & 0170000) == 0040000 ? 21 : 95, generic_category());
    return (unsigned long)-1;
  }
  return (unsigned long)st.st_size;
}
__FTL_FS_THROWING(unsigned long, file_size, (const path& p), (p, ec), "cannot get file size", p)

using file_time_type = chrono::time_point<chrono::file_clock>;
inline file_time_type last_write_time(const path& p, error_code& ec) noexcept {
  struct stat st;
  ec.clear();
  if (::stat(p.c_str(), &st) != 0 || (st.st_mtim.tv_sec >= 9223372036L && (errno = 75))) {
    __set_errno(ec);
    return file_time_type::min();
  }
  return file_time_type(chrono::nanoseconds(st.st_mtim.tv_sec * 1000000000 + st.st_mtim.tv_nsec));
}
__FTL_FS_THROWING(file_time_type, last_write_time, (const path& p), (p, ec), "cannot get file time", p)
inline void last_write_time(const path& p, const file_time_type& t, error_code& ec) noexcept {
  struct timespec times[2];
  times[0].tv_sec = 0;
  times[0].tv_nsec = 0x3ffffffe;
  long s = t.__d.count() / 1000000000, n = t.__d.count() % 1000000000;
  if (n < 0) n += 1000000000, --s;
  times[1].tv_sec = s;
  times[1].tv_nsec = n;
  ec.clear();
  if (::utimensat(-100, p.c_str(), times, 0) != 0) __set_errno(ec);
}
__FTL_FS_THROWING_VOID(last_write_time, (const path& p, const file_time_type& t), (p, t, ec),
                       "cannot set file time", p)

inline path current_path(error_code& ec) {
  char buf[4096];
  ec.clear();
  if (!::getcwd(buf, sizeof buf)) {
    __set_errno(ec);
    return path();
  }
  return path(buf);
}
inline path current_path() {
  error_code ec;
  path p = current_path(ec);
  if (ec) throw filesystem_error("cannot get current path", ec);
  return p;
}
inline void current_path(const path& p, error_code& ec) noexcept {
  ec.clear();
  if (::chdir(p.c_str()) != 0) __set_errno(ec);
}
inline void current_path(const path& p) {
  error_code ec;
  current_path(p, ec);
  if (ec) throw filesystem_error("cannot set current path", ec);
}
inline path absolute(const path& p, error_code& ec) {
  ec.clear();
  if (p.empty()) {
    ec.assign(22, generic_category());
    return path();
  }
  return p.is_absolute() ? p : current_path(ec) / p;
}
__FTL_FS_THROWING(path, absolute, (const path& p), (p, ec), "cannot make absolute path", p)
inline path __temp_dir_candidate() {
  const char* t = nullptr;
  for (const char* v : {"TMPDIR", "TMP", "TEMP", "TEMPDIR"})
    if ((t = getenv(v))) break;
  return path(t ? t : "/tmp");
}
inline path temp_directory_path(error_code& ec) {
  path p = __temp_dir_candidate();
  file_status st = status(p, ec);
  if (!ec && !is_directory(st)) ec = make_error_code(errc::not_a_directory);
  return ec ? path() : p;
}
inline path temp_directory_path() {
  error_code ec;
  path p = temp_directory_path(ec), c = __temp_dir_candidate();
  if (ec && c.empty()) throw filesystem_error("temp_directory_path", ec);
  __check("temp_directory_path", c, ec);
  return p;
}
inline path canonical(const path& p, error_code& ec) {
  ec.clear();
  char* r = ::realpath(p.c_str(), (char*)0);
  if (!r) {
    __set_errno(ec);
    return path();
  }
  path out(r);
  free(r);
  return out;
}
__FTL_FS_THROWING(path, canonical, (const path& p), (p, ec), "cannot make canonical path", p)
inline path weakly_canonical(const path& p, error_code& ec) {
  ec.clear();
  path head = p;
  while (!head.empty()) {
    error_code e;
    path c = canonical(head, e);
    if (!e) {
      unsigned long i = head.__s.size();
      while (i < p.__s.size() && p.__s[i] == '/') i++;
      if (i == p.__s.size()) return head.__s.size() == i ? c : c / path("");
      return (c / path(p.__s.substr(i))).lexically_normal();
    }
    if (e != errc::no_such_file_or_directory && e != errc::not_a_directory) return ec = e, path();
    path up = head.parent_path();
    if (up == head) break;
    head = up;
  }
  return p.lexically_normal();
}
__FTL_FS_THROWING(path, weakly_canonical, (const path& p), (p, ec), "cannot make canonical path", p)
inline path relative(const path& p, const path& base, error_code& ec) {
  path a = weakly_canonical(p, ec);
  if (ec) return path();
  path b = weakly_canonical(base, ec);
  if (ec) return path();
  return a.lexically_relative(b);
}
__FTL_FS_THROWING(path, relative, (const path& p, const path& base), (p, base, ec),
                  "cannot make relative path", p, base)
inline path relative(const path& p, error_code& ec) { return relative(p, current_path(), ec); }
inline path relative(const path& p) { return relative(p, current_path()); }
inline path proximate(const path& p, const path& base, error_code& ec) {
  path a = weakly_canonical(p, ec);
  if (ec) return path();
  path b = weakly_canonical(base, ec);
  if (ec) return path();
  return a.lexically_proximate(b);
}
__FTL_FS_THROWING(path, proximate, (const path& p, const path& base = current_path()), (p, base, ec),
                  "cannot make proximate path", p, base)
inline path proximate(const path& p, error_code& ec) { return proximate(p, current_path(), ec); }
inline bool equivalent(const path& a, const path& b, error_code& ec) noexcept {
  struct stat sa, sb;
  ec.clear();
  bool ha = ::stat(a.c_str(), &sa) == 0, hb = ::stat(b.c_str(), &sb) == 0;
  if (!ha || !hb) {
    ec.assign(2, generic_category());
    return false;
  }
  return sa.st_dev == sb.st_dev && sa.st_ino == sb.st_ino;
}
__FTL_FS_THROWING(bool, equivalent, (const path& a, const path& b), (a, b, ec), "cannot check file equivalence", a, b)

inline bool __mkdir(const path& p, unsigned mode, error_code& ec) noexcept {
  ec.clear();
  if (::mkdir(p.c_str(), mode) == 0) return true;
  int e = errno;
  error_code e2;
  if (e == 17 && is_directory(p, e2)) return false;
  ec.assign(e, generic_category());
  return false;
}
inline bool create_directory(const path& p, error_code& ec) noexcept { return __mkdir(p, 0777, ec); }
__FTL_FS_THROWING(bool, create_directory, (const path& p), (p, ec), "cannot create directory", p)
inline bool create_directory(const path& p, const path& like, error_code& ec) noexcept {
  struct stat st;
  if (::stat(like.c_str(), &st) == 0) return __mkdir(p, st.st_mode & 07777, ec);
  __set_errno(ec);
  return false;
}
__FTL_FS_THROWING(bool, create_directory, (const path& p, const path& like), (p, like, ec),
                  "cannot create directory", p, like)
inline bool create_directories(const path& p, error_code& ec) {
  ec.clear();
  if (p.empty()) return false;
  file_status s = status(p, ec);
  if (s.type() == file_type::not_found) ec.clear();
  if (is_directory(s)) return false;
  if (exists(s)) {
    ec.assign(20, generic_category());
    return false;
  }
  path parent = p.parent_path();
  bool made = false;
  if (!parent.empty() && parent != p) {
    made = create_directories(parent, ec);
    if (ec) return false;
  }
  path f = p.filename();
  if (f.empty() || f.__s == "." || f.__s == "..") return made;
  return create_directory(p, ec);
}
__FTL_FS_THROWING(bool, create_directories, (const path& p), (p, ec), "cannot create directories", p)
inline bool remove(const path& p, error_code& ec) noexcept {
  ec.clear();
  if (::unlink(p.c_str()) == 0) return true;
  int e = errno;
  if (e == 21 || e == 1) {
    if (::rmdir(p.c_str()) == 0) return true;
    e = errno;
  }
  if (e == 2) return false;
  ec.assign(e, generic_category());
  return false;
}
__FTL_FS_THROWING(bool, remove, (const path& p), (p, ec), "cannot remove", p)
inline void rename(const path& from, const path& to, error_code& ec) noexcept {
  ec.clear();
  if (::rename(from.c_str(), to.c_str()) != 0) __set_errno(ec);
}
__FTL_FS_THROWING_VOID(rename, (const path& from, const path& to), (from, to, ec), "cannot rename", from, to)
inline void create_symlink(const path& target, const path& link, error_code& ec) noexcept {
  ec.clear();
  if (::symlink(target.c_str(), link.c_str()) != 0) __set_errno(ec);
}
__FTL_FS_THROWING_VOID(create_symlink, (const path& target, const path& link), (target, link, ec),
                       "cannot create symlink", target, link)
inline void create_directory_symlink(const path& target, const path& link, error_code& ec) noexcept { create_symlink(target, link, ec); }
inline void create_directory_symlink(const path& target, const path& link) { create_symlink(target, link); }
inline void create_hard_link(const path& target, const path& link, error_code& ec) noexcept {
  ec.clear();
  if (::link(target.c_str(), link.c_str()) != 0) __set_errno(ec);
}
__FTL_FS_THROWING_VOID(create_hard_link, (const path& target, const path& link), (target, link, ec),
                       "cannot create hard link", target, link)
inline path read_symlink(const path& p, error_code& ec) {
  ec.clear();
  string buf(255, char());
  for (;;) {
    long n = ::readlink(p.c_str(), buf.data(), buf.size());
    if (n < 0) {
      __set_errno(ec);
      return path();
    }
    if ((unsigned long)n < buf.size()) return buf.resize((unsigned long)n), path(buf);
    buf.resize(buf.size() * 4);
  }
}
__FTL_FS_THROWING(path, read_symlink, (const path& p), (p, ec), "read_symlink", p)
inline void copy_symlink(const path& from, const path& to, error_code& ec) noexcept {
  path t = read_symlink(from, ec);
  if (!ec) create_symlink(t, to, ec);
}
__FTL_FS_THROWING_VOID(copy_symlink, (const path& from, const path& to), (from, to, ec),
                       "cannot copy symlink", from, to)
inline void permissions(const path& p, perms prms, perm_options opts, error_code& ec) noexcept {
  ec.clear();
  unsigned want = (unsigned)prms & 07777;
  unsigned o = (unsigned)opts;
  if ((o & 7) != 1 && (o & 7) != 2 && (o & 7) != 4) return ec.assign(22, generic_category());
  if (o & 14) {
    file_status s = (o & 8) ? symlink_status(p, ec) : status(p, ec);
    if (ec) return;
    if (is_symlink(s)) return ec.assign(95, generic_category());
    unsigned have = (unsigned)s.permissions();
    if (o & 6) want = (o & 2) ? (have | want) : (have & ~want);
  }
  if (::chmod(p.c_str(), want) != 0) __set_errno(ec);
}
inline void permissions(const path& p, perms prms, error_code& ec) noexcept { permissions(p, prms, perm_options::replace, ec); }
__FTL_FS_THROWING_VOID(permissions, (const path& p, perms prms, perm_options opts = perm_options::replace),
                       (p, prms, opts, ec), "cannot set permissions", p)

class directory_entry {
 public:
  template <class C, class Tr> friend basic_ostream<C, Tr>& operator<<(basic_ostream<C, Tr>& os, const directory_entry& d) {
    return os << d.path();
  }
  path __p;
  file_type __ty = file_type::none;
  directory_entry() noexcept {}
  explicit directory_entry(const path& p) : __p(p) { refresh(); }
  directory_entry(const path& p, error_code& ec) : __p(p) {
    refresh(ec);
    if (ec) __p.clear();
  }
  directory_entry(const path& p, file_type t, int) : __p(p), __ty(t) {}
  const path& path() const noexcept { return __p; }
  operator const filesystem::path&() const noexcept { return __p; }
  void assign(const filesystem::path& p) { __p = p, refresh(); }
  void assign(const filesystem::path& p, error_code& ec) { __p = p, refresh(ec); }
  void replace_filename(const filesystem::path& p) { __p.replace_filename(p), refresh(); }
  void replace_filename(const filesystem::path& p, error_code& ec) { __p.replace_filename(p), refresh(ec); }
  void refresh(error_code& ec) noexcept { __ty = filesystem::symlink_status(__p, ec).type(); }
  void refresh() {
    error_code ec;
    refresh(ec);
    if (__ty != file_type::not_found) __check("directory_entry::refresh", __p, ec);
  }
  file_status __st(error_code* ec) const {
    if (__ty != file_type::none && __ty != file_type::symlink) {
      if (ec) ec->clear();
      return file_status(__ty);
    }
    return ec ? filesystem::status(__p, *ec) : filesystem::status(__p);
  }
  file_type __lty(error_code* ec) const {
    if (__ty != file_type::none) {
      if (ec) ec->clear();
      return __ty;
    }
    return (ec ? filesystem::symlink_status(__p, *ec) : filesystem::symlink_status(__p)).type();
  }
  bool exists() const { return filesystem::exists(__st(nullptr)); }
  bool exists(error_code& ec) const noexcept {
    return filesystem::exists(__st(&ec));
  }
#define __FTL_DE_IS(name)                                                                     \
  bool name() const { return filesystem::name(__st(nullptr)); }                             \
  bool name(error_code& ec) const noexcept { return filesystem::name(__st(&ec)); }
  __FTL_DE_IS(is_regular_file)
  __FTL_DE_IS(is_directory)
  __FTL_DE_IS(is_block_file)
  __FTL_DE_IS(is_character_file)
  __FTL_DE_IS(is_fifo)
  __FTL_DE_IS(is_socket)
  __FTL_DE_IS(is_other)
#undef __FTL_DE_IS
  bool is_symlink() const { return __lty(nullptr) == file_type::symlink; }
  bool is_symlink(error_code& ec) const noexcept { return __lty(&ec) == file_type::symlink; }
  unsigned long file_size() const { return filesystem::file_size(__p); }
  unsigned long file_size(error_code& ec) const noexcept { return filesystem::file_size(__p, ec); }
  unsigned long hard_link_count() const { return filesystem::hard_link_count(__p); }
  unsigned long hard_link_count(error_code& ec) const noexcept { return filesystem::hard_link_count(__p, ec); }
  file_status status() const { return filesystem::status(__p); }
  file_status status(error_code& ec) const noexcept { return filesystem::status(__p, ec); }
  file_status symlink_status() const { return filesystem::symlink_status(__p); }
  file_status symlink_status(error_code& ec) const noexcept { return filesystem::symlink_status(__p, ec); }
  file_time_type last_write_time() const { return filesystem::last_write_time(__p); }
  file_time_type last_write_time(error_code& ec) const noexcept { return filesystem::last_write_time(__p, ec); }
  bool operator==(const directory_entry& o) const noexcept { return __p == o.__p; }
  strong_ordering operator<=>(const directory_entry& o) const noexcept { return __p.compare(o.__p) <=> 0; }
};

enum class directory_options : unsigned char { none = 0, follow_directory_symlink = 1, skip_permission_denied = 2 };
__FTL_FS_BITMASK(directory_options)
#undef __FTL_FS_BITMASK
struct __dir_listing {
  vector<directory_entry> entries;
  long refs = 1;
};
inline void __list_dir(const path& dir, vector<directory_entry>& out, error_code& ec) {
  DIR* d = ::opendir(dir.c_str());
  if (!d) {
    __set_errno(ec);
    return;
  }
  for (struct dirent* e; errno = 0, (e = ::readdir(d));) {
    const char* n = e->d_name;
    if (n[0] == '.' && (n[1] == 0 || (n[1] == '.' && n[2] == 0))) continue;
    out.push_back(directory_entry(dir / path(n), __fs_types[e->d_type & 15], 0));
  }
  if (errno) __set_errno(ec);
  ::closedir(d);
}
struct __dir_element_proxy {
  directory_entry __e;
  const directory_entry& operator*() const& noexcept { return __e; }
  directory_entry operator*() && noexcept { return std::move(__e); }
};
class directory_iterator {
 public:
  using iterator_category = input_iterator_tag;
  using value_type = directory_entry;
  using difference_type = long;
  using pointer = const directory_entry*;
  using reference = const directory_entry&;
  __dir_listing* __l = nullptr;
  unsigned long __i = 0;
  directory_iterator() noexcept {}
  void __open(const path& p, error_code& ec, unsigned opts = 0) {
    ec.clear();
    __l = new __dir_listing;
    __list_dir(p, __l->entries, ec);
    if (ec.value() == 13 && (opts & 2)) ec.clear();
    if (ec || __l->entries.empty()) __release();
  }
  explicit directory_iterator(const path& p) noexcept(false) : directory_iterator(p, directory_options::none) {}
  directory_iterator(const path& p, directory_options o) noexcept(false) {
    error_code ec;
    __open(p, ec, (unsigned)o);
    __check("directory iterator cannot open directory", p, ec);
  }
  directory_iterator(const path& p, error_code& ec) noexcept(false) { __open(p, ec); }
  directory_iterator(const path& p, directory_options o, error_code& ec) noexcept(false) { __open(p, ec, (unsigned)o); }
  directory_iterator(directory_iterator&& o) noexcept : __l(o.__l), __i(o.__i) { o.__l = nullptr, o.__i = 0; }
  directory_iterator& operator=(directory_iterator&& o) noexcept {
    if (this != &o) __release(), __l = o.__l, __i = o.__i, o.__l = nullptr, o.__i = 0;
    return *this;
  }
  directory_iterator(const directory_iterator& o) noexcept : __l(o.__l), __i(o.__i) {
    if (__l) ++__l->refs;
  }
  directory_iterator& operator=(const directory_iterator& o) noexcept {
    __dir_listing* l = o.__l;
    unsigned long i = o.__i;
    if (l) ++l->refs;
    __release();
    __l = l;
    __i = i;
    return *this;
  }
  ~directory_iterator() { __release(); }
  void __release() {
    if (__l && --__l->refs == 0) delete __l;
    __l = nullptr;
    __i = 0;
  }
  const directory_entry& operator*() const { return __l->entries[__i]; }
  const directory_entry* operator->() const { return &__l->entries[__i]; }
  directory_iterator& operator++() {
    if (++__i >= __l->entries.size()) __release();
    return *this;
  }
  directory_iterator& increment(error_code& ec) {
    ec.clear();
    return ++*this;
  }
  __dir_element_proxy operator++(int) {
    __dir_element_proxy p{**this};
    ++*this;
    return p;
  }
  bool operator==(const directory_iterator& o) const noexcept { return __l == o.__l && __i == o.__i; }
  bool operator==(default_sentinel_t) const noexcept { return !__l; }
};
inline directory_iterator begin(directory_iterator it) noexcept { return it; }
inline directory_iterator end(const directory_iterator&) noexcept { return directory_iterator(); }
class recursive_directory_iterator {
 public:
  using iterator_category = input_iterator_tag;
  using value_type = directory_entry;
  using difference_type = long;
  using pointer = const directory_entry*;
  using reference = const directory_entry&;
  struct __state {
    vector<vector<directory_entry>> lv;
    vector<unsigned long> at;
    directory_options o = directory_options::none;
    bool norec = false;
    long refs = 1;
  };
  __state* __s = nullptr;
  recursive_directory_iterator() noexcept {}
  explicit recursive_directory_iterator(const path& p) noexcept(false) : recursive_directory_iterator(p, directory_options::none) {}
  recursive_directory_iterator(const path& p, directory_options o) noexcept(false) {
    error_code ec;
    __open(p, o, ec);
    __check("recursive directory iterator cannot open directory", p, ec);
  }
  recursive_directory_iterator(const path& p, error_code& ec) noexcept(false) { __open(p, directory_options::none, ec); }
  recursive_directory_iterator(const path& p, directory_options o, error_code& ec) noexcept(false) { __open(p, o, ec); }
  recursive_directory_iterator(recursive_directory_iterator&& o) noexcept : __s(o.__s) { o.__s = nullptr; }
  recursive_directory_iterator(const recursive_directory_iterator& o) noexcept : __s(o.__s) {
    if (__s) ++__s->refs;
  }
  recursive_directory_iterator& operator=(recursive_directory_iterator&& o) noexcept {
    if (this != &o) __release(), __s = o.__s, o.__s = nullptr;
    return *this;
  }
  recursive_directory_iterator& operator=(const recursive_directory_iterator& o) noexcept {
    __state* t = o.__s;
    if (t) ++t->refs;
    __release();
    __s = t;
    return *this;
  }
  ~recursive_directory_iterator() { __release(); }
  void __release() {
    if (__s && --__s->refs == 0) delete __s;
    __s = nullptr;
  }
  bool __push(const path& dir, error_code& ec) {
    vector<directory_entry> v;
    __list_dir(dir, v, ec);
    if (ec.value() == 13 && (__s->o & directory_options::skip_permission_denied) != directory_options::none) ec.clear();
    if (ec || v.empty()) return false;
    __s->lv.push_back(std::move(v));
    __s->at.push_back(0);
    return true;
  }
  void __open(const path& p, directory_options o, error_code& ec) {
    ec.clear();
    __s = new __state;
    __s->o = o;
    if (!__push(p, ec)) __release();
  }
  const directory_entry& operator*() const { return __s->lv.back()[__s->at.back()]; }
  const directory_entry* operator->() const { return &**this; }
  directory_options options() const { return __s->o; }
  int depth() const { return (int)__s->lv.size() - 1; }
  bool recursion_pending() const { return !__s->norec; }
  void disable_recursion_pending() { __s->norec = true; }
  void __advance() {
    while (++__s->at.back() >= __s->lv.back().size()) {
      __s->lv.pop_back(), __s->at.pop_back();
      if (__s->lv.empty()) return __release();
    }
  }
  recursive_directory_iterator& increment(error_code& ec) {
    ec.clear();
    const directory_entry& e = **this;
    bool rec = !__s->norec;
    __s->norec = false;
    if (rec) {
      error_code ignored;
      file_type t = e.__ty == file_type::none ? symlink_status(e.path(), ignored).type() : e.__ty;
      if (t == file_type::symlink && (__s->o & directory_options::follow_directory_symlink) != directory_options::none)
        t = status(e.path(), ignored).type();
      if (t == file_type::directory) {
        path dir = e.path();
        if (__push(dir, ec)) return *this;
        if (ec) {
          __release();
          return *this;
        }
      }
    }
    __advance();
    return *this;
  }
  recursive_directory_iterator& operator++() {
    error_code ec;
    path at = (**this).path();
    increment(ec);
    __check("cannot increment recursive directory iterator", at, ec);
    return *this;
  }
  __dir_element_proxy operator++(int) {
    __dir_element_proxy p{**this};
    ++*this;
    return p;
  }
  void pop(error_code& ec) {
    ec.clear();
    __s->lv.pop_back(), __s->at.pop_back();
    if (__s->lv.empty()) return __release();
    __advance();
  }
  void pop() {
    error_code ec;
    pop(ec);
  }
  bool operator==(const recursive_directory_iterator& o) const noexcept { return __s == o.__s; }
  bool operator==(default_sentinel_t) const noexcept { return !__s; }
};
inline recursive_directory_iterator begin(recursive_directory_iterator it) noexcept { return it; }
inline recursive_directory_iterator end(const recursive_directory_iterator&) noexcept { return recursive_directory_iterator(); }

#if defined(__ftl_host_os__)
inline long __fs_openat(int d, const char* n) { return __FTL_NR_openat(d, (long)n, O_DIRECTORY | O_NOFOLLOW | O_CLOEXEC, 0, 0, 0); }
inline long __fs_unlinkat(int d, const char* n, long fl) { return __FTL_NR_unlinkat(d, (long)n, fl, 0, 0, 0); }
inline long __fs_getdents(int d, char* b, long n) { return __FTL_NR_getdents64(d, (long)b, n, 0, 0, 0); }
inline void __fs_close(int d) { __FTL_NR_close(d, 0, 0, 0, 0, 0); }
#elif defined(__x86_64__)
inline long __fs_openat(int d, const char* n) { return __builtin_syscall(257, (long)d, (long)n, 0200000L | 0400000L | 02000000L, 0L); }
inline long __fs_unlinkat(int d, const char* n, long fl) { return __builtin_syscall(263, (long)d, (long)n, fl); }
inline long __fs_getdents(int d, char* b, long n) { return __builtin_syscall(217, (long)d, (long)b, n); }
inline void __fs_close(int d) { __builtin_syscall(3, (long)d); }
#elif defined(__aarch64__)
inline long __fs_openat(int d, const char* n) { return __builtin_syscall(56, (long)d, (long)n, 040000L | 0100000L | 02000000L, 0L); }
inline long __fs_unlinkat(int d, const char* n, long fl) { return __builtin_syscall(35, (long)d, (long)n, fl); }
inline long __fs_getdents(int d, char* b, long n) { return __builtin_syscall(61, (long)d, (long)b, n); }
inline void __fs_close(int d) { __builtin_syscall(57, (long)d); }
#elif defined(__wasi__)
inline long __fs_openat(int d, const char* n) { return __ftl_syscall(257, d, (long)n, 0200000L | 0400000L | 02000000L, 0, 0, 0); }
inline long __fs_unlinkat(int d, const char* n, long fl) { return __ftl_syscall(263, d, (long)n, fl, 0, 0, 0); }
inline long __fs_getdents(int d, char* b, long n) { return __ftl_syscall(217, d, (long)b, n, 0, 0, 0); }
inline void __fs_close(int d) { __ftl_syscall(3, d, 0, 0, 0, 0, 0); }
#endif
inline bool __fs_rm_at(int d, const char* name, unsigned long& n, error_code& ec, char* buf) {
  for (;;) {
    long r = __fs_unlinkat(d, name, 0);
    if (r == 0) return ++n, true;
    if (r == -2) return true;
    if (r != -21) return ec.assign((int)-r, generic_category()), false;
    long fd = __fs_openat(d, name);
    if (fd == -20 || fd == -40) continue;
    if (fd == -2) return true;
    if (fd < 0) return ec.assign((int)-fd, generic_category()), false;
    vector<__str> names;
    long k;
    while ((k = __fs_getdents(fd, buf, 4096)) > 0)
      for (long i = 0; i < k; i += *(unsigned short*)(buf + i + 16)) {
        const char* e = buf + i + __builtin_offsetof(struct dirent, d_name);
        if (!(e[0] == '.' && (e[1] == 0 || (e[1] == '.' && e[2] == 0)))) names.push_back(__str(e));
      }
    bool ok = k == 0 || (ec.assign((int)-k, generic_category()), false);
    for (unsigned long i = 0; ok && i < names.size(); i++) ok = __fs_rm_at((int)fd, names[i].c_str(), n, ec, buf);
    __fs_close((int)fd);
    if (!ok) return false;
    r = __fs_unlinkat(d, name, 0x200);
    if (r == 0) return ++n, true;
    if (r == -2) return true;
    return ec.assign((int)-r, generic_category()), false;
  }
}
inline unsigned long remove_all(const path& p, error_code& ec) {
  ec.clear();
  unsigned long n = 0;
  char buf[4096];
  return __fs_rm_at(-100, p.c_str(), n, ec, buf) ? n : (unsigned long)-1;
}
__FTL_FS_THROWING(unsigned long, remove_all, (const path& p), (p, ec), "cannot remove all", p)
inline bool is_empty(const path& p, error_code& ec) {
  file_status s = status(p, ec);
  if (ec) return false;
  if (is_directory(s)) {
    DIR* d = ::opendir(p.c_str());
    if (!d) return __set_errno(ec), false;
    bool empty = true;
    for (struct dirent* e; empty && (errno = 0, (e = ::readdir(d)));) {
      const char* n = e->d_name;
      empty = n[0] == '.' && (n[1] == 0 || (n[1] == '.' && n[2] == 0));
    }
    if (empty && errno) __set_errno(ec);
    ::closedir(d);
    return !ec && empty;
  }
  return file_size(p, ec) == 0;
}
__FTL_FS_THROWING(bool, is_empty, (const path& p), (p, ec), "cannot check if file is empty", p)
inline void resize_file(const path& p, unsigned long size, error_code& ec) noexcept {
#if defined(__ftl_host_os__)
  long r = __FTL_NR_truncate((long)p.c_str(), (long)size, 0, 0, 0, 0);
#elif defined(__x86_64__)
  long r = __builtin_syscall(76, (long)p.c_str(), (long)size);
#elif defined(__aarch64__)
  long r = __builtin_syscall(45, (long)p.c_str(), (long)size);
#elif defined(__wasi__)
  long r = __ftl_syscall(76, (long)p.c_str(), (long)size, 0, 0, 0, 0);
#endif
  if (r < 0) ec.assign((int)-r, generic_category());
  else ec.clear();
}
__FTL_FS_THROWING_VOID(resize_file, (const path& p, unsigned long size), (p, size, ec), "cannot resize file", p)
struct space_info {
  unsigned long capacity, free, available;
  bool operator==(const space_info&) const = default;
};
inline space_info space(const path& p, error_code& ec) noexcept {
  long st[15];
#if defined(__ftl_host_os__)
  long r = __FTL_NR_statfs((long)p.c_str(), (long)st, 0, 0, sizeof st, 0);
#elif defined(__x86_64__)
  long r = __builtin_syscall(137, (long)p.c_str(), (long)st);
#elif defined(__aarch64__)
  long r = __builtin_syscall(43, (long)p.c_str(), (long)st);
#elif defined(__wasi__)
  long r = __ftl_syscall(137, (long)p.c_str(), (long)st, 0, 0, 0, 0);
#endif
  if (r < 0) {
    ec.assign((int)-r, generic_category());
    return space_info{(unsigned long)-1, (unsigned long)-1, (unsigned long)-1};
  }
  ec.clear();
  unsigned long fr = (unsigned long)(st[9] ? st[9] : st[1]);
  return space_info{(unsigned long)st[2] * fr, (unsigned long)st[3] * fr, (unsigned long)st[4] * fr};
}
__FTL_FS_THROWING(space_info, space, (const path& p), (p, ec), "cannot get free space", p)
inline bool copy_file(const path& from, const path& to, copy_options opts, error_code& ec) {
  ec.clear();
  struct stat st, dt;
  if (::stat(from.c_str(), &st) != 0) {
    __set_errno(ec);
    return false;
  }
  bool dest = ::stat(to.c_str(), &dt) == 0;
  if ((st.st_mode & 0170000) != 0100000 || (dest && (dt.st_mode & 0170000) != 0100000)) {
    ec.assign(22, generic_category());
    return false;
  }
  if (dest) {
    if (st.st_dev == dt.st_dev && st.st_ino == dt.st_ino) {
      ec.assign(17, generic_category());
      return false;
    }
    if (__has(opts, copy_options::skip_existing)) return false;
    if (__has(opts, copy_options::update_existing)) {
      if (st.st_mtim.tv_sec < dt.st_mtim.tv_sec ||
          (st.st_mtim.tv_sec == dt.st_mtim.tv_sec && st.st_mtim.tv_nsec <= dt.st_mtim.tv_nsec))
        return false;
    } else if (!__has(opts, copy_options::overwrite_existing)) {
      ec.assign(17, generic_category());
      return false;
    }
  }
  int in = ::open(from.c_str(), 0, 0);
  if (in < 0) {
    __set_errno(ec);
    return false;
  }
  bool over = __has(opts, copy_options::overwrite_existing | copy_options::update_existing);
  int out = ::open(to.c_str(), 1 | 64 | (over ? 512 : 128), st.st_mode & 07777);
  if (out >= 0) ::fchmod(out, st.st_mode & 07777);
  if (out < 0) {
    __set_errno(ec);
    ::close(in);
    return false;
  }
#ifdef __linux__
  while (::sendfile(out, in, nullptr, 1L << 30) > 0) {}
#endif
  char buf[65536];
  long n;
  while (!ec && (n = ::read(in, buf, sizeof buf)) > 0)
    for (long off = 0; off < n;) {
      long w = ::write(out, buf + off, (unsigned long)(n - off));
      if (w <= 0) {
        __set_errno(ec);
        break;
      }
      off += w;
    }
  if (n < 0) __set_errno(ec);
  ::close(in);
  if (::close(out) != 0 && !ec) __set_errno(ec);
  return !ec;
}
inline bool copy_file(const path& from, const path& to, error_code& ec) { return copy_file(from, to, copy_options::none, ec); }
__FTL_FS_THROWING(bool, copy_file, (const path& from, const path& to, copy_options opts = copy_options::none),
                  (from, to, opts, ec), "cannot copy file", from, to)
inline void copy(const path& from, const path& to, copy_options opts, error_code& ec) {
  ec.clear();
  bool links = __has(opts, copy_options::copy_symlinks | copy_options::skip_symlinks | copy_options::create_symlinks);
  file_status f = links ? symlink_status(from, ec) : status(from, ec);
  if (ec) return;
  error_code e2;
  file_status t = __has(opts, copy_options::create_symlinks | copy_options::skip_symlinks) ? symlink_status(to, e2)
                                                                                          : status(to, e2);
  int err = !exists(f) ? 2 : exists(t) && equivalent(from, to, e2) ? 17 : is_other(f) || is_other(t) ? 22
          : is_directory(f) && is_regular_file(t) ? 21 : 0;
  if (err) return ec.assign(err, generic_category());
  if (is_symlink(f)) {
    if (__has(opts, copy_options::skip_symlinks)) return;
    if (exists(t) || !__has(opts, copy_options::copy_symlinks)) return ec.assign(22, generic_category());
    path target = read_symlink(from, ec);
    if (!ec) create_symlink(target, to, ec);
    return;
  }
  if (is_regular_file(f)) {
    if (__has(opts, copy_options::directories_only)) return;
    if (__has(opts, copy_options::create_symlinks)) return create_symlink(from, to, ec);
    if (__has(opts, copy_options::create_hard_links)) return create_hard_link(from, to, ec);
    copy_file(from, is_directory(t) ? to / from.filename() : to, opts, ec);
    return;
  }
  if (is_directory(f) && __has(opts, copy_options::create_symlinks)) return ec.assign(21, generic_category());
  if (is_directory(f) && (__has(opts, copy_options::recursive) || opts == copy_options::none)) {
    if (!exists(t) && !create_directory(to, from, ec) && ec) return;
    vector<directory_entry> entries;
    __list_dir(from, entries, ec);
    if (ec) return;
    for (const directory_entry& e : entries) {
      copy(e.path(), to / e.path().filename(), opts | copy_options(0x8000), ec);
      if (ec) return;
    }
  }
}
inline void copy(const path& from, const path& to, error_code& ec) { copy(from, to, copy_options::none, ec); }
__FTL_FS_THROWING_VOID(copy, (const path& from, const path& to, copy_options opts = copy_options::none),
                       (from, to, opts, ec), "cannot copy", from, to)
#undef __FTL_FS_THROWING
#undef __FTL_FS_THROWING_VOID
}
template <> struct hash<filesystem::path> {
  unsigned long operator()(const filesystem::path& p) const noexcept { return filesystem::hash_value(p); }
};
