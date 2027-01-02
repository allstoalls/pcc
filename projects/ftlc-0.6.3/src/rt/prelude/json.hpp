// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

//@section ftl/json.h
namespace ftl::json {
class value;
class slot;
template <class T> bool __in(struct __reader& r, T& x);
template <class T> void __out(struct __writer& w, const T& x);

struct __asked {
  bool is_null(this const auto& s) { return s.__get().__v.index() == 0; }
  bool is_bool(this const auto& s) { return s.__get().__v.index() == 1; }
  bool is_number(this const auto& s) { return s.__get().__v.index() - 2 < 3; }
  bool is_string(this const auto& s) { return s.__get().__v.index() == 5; }
  bool is_array(this const auto& s) { return s.__get().__v.index() == 6; }
  bool is_object(this const auto& s) { return s.__get().__v.index() == 7; }
  template <class T> optional<T> as(this const auto& s) { return s.__get().template __as<T>(); }
  template <class T> auto value_or(this const auto& s, T other) {
    if constexpr (is_convertible_v<T, string_view>) return s.template as<string>().value_or(string(string_view(other)));
    else return s.template as<T>().value_or(other);
  }
  size_t size(this const auto& s) { return s.__get().__size(); }
  bool empty(this const auto& s) { return s.size() == 0; }
  bool contains(this const auto& s, string_view key) { return s.__get().__find(key) != nullptr; }
  span<const value> items(this const auto& s) { return s.__get().__items(); }
  span<const pair<string, value>> members(this const auto& s) { return s.__get().__members(); }
};
struct array : vector<value> {
  using vector<value>::vector;
  array(initializer_list<value> v);
};
class object {
 public:
  object() = default;
  object(initializer_list<pair<string, value>> v);
  object(object&&) = default;
  object(const object& o);
  object& operator=(object&&) = default;
  object& operator=(const object& o) { return *this = object(o); }
  value* find(string_view key) { return const_cast<value*>(as_const(*this).find(key)); }
  const value* find(string_view key) const;
  pair<value*, bool> insert(string_view key);
  bool erase(string_view key);
  const vector<pair<string, value>>& members() const { return __m; }
  void reserve(size_t n) { __m.reserve(n); }

 private:
  static constexpr size_t __few = 16;
  static size_t __hash(string_view s) {
    static const unsigned long secret = [] {
      unsigned long x;
      arc4random_buf(&x, sizeof x);
      return x | 1;
    }();
    unsigned long h = secret ^ s.size(), w;
    for (; !s.empty(); s.remove_prefix(min<size_t>(8, s.size()))) {
      w = 0, memcpy(&w, s.data(), min<size_t>(8, s.size()));
      unsigned __int128 m = (unsigned __int128)(h ^ w) * (secret ^ 0x9E3779B97F4A7C15);
      h = (unsigned long)m ^ (unsigned long)(m >> 64);
    }
    return h;
  }
  friend struct __reader;
  value& __add(string_view key);
  void __index(size_t size);
  void __note(size_t i);
  vector<pair<string, value>> __m;
  unique_ptr<vector<unsigned>> __table;
};
class value : public __asked {
 public:
  value() = default;
  value(nullptr_t) {}
  template <class T>
    requires is_arithmetic_v<T>
  value(T x) {
    if constexpr (is_same_v<T, bool>) __v = x;
    else if constexpr (is_floating_point_v<T>) __v = (double)x;
    else if constexpr (is_signed_v<T>) __v = (long)x;
    else if ((unsigned long)x >> 63) __v = (unsigned long)x;
    else __v = (long)x;
  }
  value(string s) : __v(move(s)) {}
  value(string_view s) : __v(string(s)) {}
  value(const char* s) : __v(string(s)) {}
  value(array a) : __v(move(a)) {}
  value(object o) : __v(move(o)) {}
  value(initializer_list<pair<string, value>> v) : __v(object(v)) {}
  value(const slot& s);
  const value& operator[](string_view key) const {
    const value* p = __find(key);
    return p ? *p : __none();
  }
  const value& operator[](integral auto i) const {
    return cmp_less(i, __items().size()) && i >= 0 ? __items()[(size_t)i] : __none();
  }
  slot operator[](string_view key);
  slot operator[](integral auto i);
  value& push_back(value x);
  bool erase(string_view key) {
    auto* o = get_if<object>(&__v);
    return o && o->erase(key);
  }
  friend bool operator==(const value& a, const value& b);
  const value& __get() const { return *this; }
  static const value& __none() {
    static const value none;
    return none;
  }
  template <class T> optional<T> __as() const;
  const value* __find(string_view key) const {
    auto* o = get_if<object>(&__v);
    return o ? o->find(key) : nullptr;
  }
  size_t __size() const { return __v.index() == 6 ? __items().size() : __members().size(); }
  span<const value> __items() const {
    auto* a = get_if<array>(&__v);
    return a ? span<const value>(a->data(), a->size()) : span<const value>();
  }
  span<const pair<string, value>> __members() const {
    auto* o = get_if<object>(&__v);
    return o ? span<const pair<string, value>>(o->members()) : span<const pair<string, value>>();
  }
  value& __at(string_view key) {
    if (__v.index() != 7) __v = object();
    return *std::get<7>(__v).insert(key).first;
  }
  value& __at(size_t i) {
    if (__v.index() != 6) __v = array();
    auto& a = std::get<6>(__v);
    if (i >= a.size()) a.resize(i + 1);
    return a[i];
  }
  variant<nullptr_t, bool, long, unsigned long, double, string, array, object> __v;
};
class slot : public __asked {
 public:
  slot(const slot&) = delete;
  template <class T>
    requires is_constructible_v<value, T>
  value& operator=(T&& x) && {
    value v(std::forward<T>(x));
    return __make() = move(v);
  }
  value& operator=(const slot& s) && { return move(*this) = value(s); }
  value& operator=(initializer_list<pair<string, value>> v) && { return __make() = value(v); }
  value& push_back(value x) && { return __make().push_back(move(x)); }
  bool erase(string_view key) && { return !is_null() && __make().erase(key); }
  slot operator[](string_view key) && { return slot(this, nullptr, key); }
  slot operator[](integral auto i) && { return slot(this, nullptr, i < 0 ? ~0ul : (size_t)i); }
  operator const value&() const { return __get(); }
  friend bool operator==(const slot& a, const value& b);
  const value& __get() const {
    const value& v = __up ? __up->__get() : *__root;
    return __index == __by_key ? v[__key] : v[__index];
  }

 private:
  friend class value;
  static constexpr size_t __by_key = ~0ul - 1;
  slot(slot* up, value* root, string_view key) : __up(up), __root(root), __key(key), __index(__by_key) {}
  slot(slot* up, value* root, size_t i) : __up(up), __root(root), __index(i) {}
  value& __make() {
    value& v = __up ? __up->__make() : *__root;
    if (__index == __by_key) return v.__at(__key);
    if (__index > v.size() + 65536) throw out_of_range("json: an index far past the end");
    return v.__at(__index);
  }
  slot* __up;
  value* __root;
  string_view __key;
  size_t __index;
};
inline value::value(const slot& s) : value(s.__get()) {}
inline slot value::operator[](string_view key) { return slot(nullptr, this, key); }
inline slot value::operator[](integral auto i) { return slot(nullptr, this, i < 0 ? ~0ul : (size_t)i); }
inline value& value::push_back(value x) {
  if (__v.index() != 6) __v = array();
  return std::get<6>(__v).emplace_back(move(x));
}
inline array::array(initializer_list<value> v) : vector<value>(v) {}
inline object::object(initializer_list<pair<string, value>> v) {
  for (auto& [k, x] : v) *insert(k).first = x;
}
inline object::object(const object& o)
    : __m(o.__m), __table(o.__table ? make_unique<vector<unsigned>>(*o.__table) : nullptr) {}
inline const value* object::find(string_view key) const {
  if (!__table) {
    for (auto& m : __m)
      if (m.first == key) return &m.second;
    return nullptr;
  }
  auto& t = *__table;
  for (size_t at = __hash(key);; ++at) {
    unsigned i = t[at & (t.size() - 1)];
    if (!i) return nullptr;
    if (__m[i - 1].first == key) return &__m[i - 1].second;
  }
}
inline void object::__note(size_t i) {
  auto& t = *__table;
  size_t at = __hash(__m[i].first) & (t.size() - 1);
  while (t[at]) at = (at + 1) & (t.size() - 1);
  t[at] = (unsigned)i + 1;
}
inline void object::__index(size_t size) {
  __table = make_unique<vector<unsigned>>(size);
  for (size_t i = 0; i < __m.size(); ++i) __note(i);
}
inline value& object::__add(string_view key) {
  value& v = __m.emplace_back(key, nullptr).second;
  if (!__table ? __m.size() > __few : 2 * __m.size() > __table->size()) __index(4 * bit_ceil(__m.size()));
  else if (__table) __note(__m.size() - 1);
  return v;
}
inline pair<value*, bool> object::insert(string_view key) {
  if (value* v = find(key)) return {v, false};
  return {&__add(key), true};
}
inline bool object::erase(string_view key) {
  value* v = find(key);
  if (!v) return false;
  __m.erase(__m.begin() + ((pair<string, value>*)((char*)v - ((char*)&__m[0].second - (char*)&__m[0])) - &__m[0]));
  if (__table) __index(__table->size());
  return true;
}
inline bool operator==(const object& a, const object& b) {
  if (a.members().size() != b.members().size()) return false;
  for (auto& [k, v] : a.members())
    if (const value* w = b.find(k); !w || !(*w == v)) return false;
  return true;
}
inline bool __same(double d, auto i) {
  using T = decltype(i);
  constexpr double end = is_signed_v<T> ? 0x1p63 : 0x1p64;
  return d >= (is_signed_v<T> ? -0x1p63 : 0) && d < end && (T)d == i && (double)(T)d == d;
}
inline bool operator==(const value& a, const value& b) {
  return visit([](const auto& x, const auto& y) {
    using X = remove_cvref_t<decltype(x)>;
    using Y = remove_cvref_t<decltype(y)>;
    if constexpr (is_same_v<X, nullptr_t> && is_same_v<Y, nullptr_t>) return true;
    else if constexpr (is_same_v<X, Y>) return x == y;
    else if constexpr (is_same_v<X, double> && (is_same_v<Y, long> || is_same_v<Y, unsigned long>)) return __same(x, y);
    else if constexpr (is_same_v<Y, double> && (is_same_v<X, long> || is_same_v<X, unsigned long>)) return __same(y, x);
    else return false;
  }, a.__v, b.__v);
}
inline bool operator==(const slot& a, const value& b) { return a.__get() == b; }

struct __number {
  char kind;
  bool minus;
  unsigned long i;
  double d;
};
template <class T> optional<T> __fit(const __number& n) {
  if constexpr (is_floating_point_v<T>) {
    double d = n.kind == 'd' ? n.d : n.minus ? -(double)n.i : (double)n.i;
    if (is_same_v<T, float> && abs(d) > numeric_limits<float>::max()) return nullopt;
    return (T)d;
  } else {
    unsigned long i = n.i;
    bool minus = n.minus;
    if (n.kind == 'd') {
      minus = n.d < 0;
      double d = abs(n.d);
      if (!(d < 0x1p64) || (double)(unsigned long)d != d) return nullopt;
      i = (unsigned long)d;
    }
    unsigned long most = (unsigned long)numeric_limits<T>::max();
    if (minus && is_unsigned_v<T> && i) return nullopt;
    if (i > (minus && is_signed_v<T> ? most + 1 : most)) return nullopt;
    return (T)(minus ? -i : i);
  }
}
template <class T> optional<T> value::__as() const {
  if constexpr (is_same_v<T, value>) return *this;
  else if constexpr (is_same_v<T, bool> || is_same_v<T, string> || is_same_v<T, array> || is_same_v<T, object>) {
    auto* p = get_if<T>(&__v);
    return p ? optional<T>(*p) : nullopt;
  } else if constexpr (is_same_v<T, string_view>) {
    auto* p = get_if<string>(&__v);
    return p ? optional<T>(*p) : nullopt;
  } else {
    static_assert(is_arithmetic_v<T>, "as<T>: T is bool, a number, string, string_view, json::array or json::object");
    if (auto* p = get_if<long>(&__v))
      return __fit<T>({'i', *p < 0, *p < 0 ? -(unsigned long)*p : (unsigned long)*p, 0});
    if (auto* p = get_if<unsigned long>(&__v)) return __fit<T>({'i', false, *p, 0});
    if (auto* p = get_if<double>(&__v)) return __fit<T>({'d', false, 0, *p});
    return nullopt;
  }
}

inline unsigned long __load8(const char* p) {
  unsigned long w;
  memcpy(&w, p, 8);
  return w;
}
inline unsigned long __load(const char* p, size_t n) {
  unsigned a = 0;
  unsigned short b = 0;
  if (n & 4) memcpy(&a, p, 4);
  if (n & 2) memcpy(&b, p + (n & 4), 2);
  return a | (unsigned long)b << 8 * (n & 4) | (n & 1 ? (unsigned long)(unsigned char)p[n - 1] << 8 * (n - 1) : 0);
}
inline unsigned long __special(unsigned long w) {
  constexpr unsigned long ones = ~0ul / 255;
  unsigned long q = w ^ ones * '"', b = w ^ ones * '\\';
  return ((q - ones) | (b - ones) | (w - ones * 32)) & ones * 128;
}
__attribute__((always_inline)) inline const char* __plain(const char* p, const char* end) {
  for (; end - p >= 8; p += 8)
    if (unsigned long m = __special(__load8(p))) return p + countr_zero(m) / 8;
  while (p < end && (unsigned char)(*p - 32) < 96 && *p != '"' && *p != '\\') ++p;
  return p;
}
inline int __utf8(const char* p, const char* end) {
  auto at = [&](int i) { return end - p > i ? (unsigned char)p[i] : 0u; };
  unsigned a = at(0), b = at(1);
  int n = a >= 0xC2 && a < 0xE0 ? 2 : a >= 0xE0 && a < 0xF0 ? 3 : a >= 0xF0 && a < 0xF5 ? 4 : 0;
  if (!n || (a == 0xE0 && b < 0xA0) || (a == 0xED && b > 0x9F) || (a == 0xF0 && b < 0x90) || (a == 0xF4 && b > 0x8F))
    return 0;
  for (int i = 1; i < n; ++i)
    if ((at(i) & 0xC0) != 0x80) return 0;
  return n;
}
template <class T> constexpr string __about(string_view what) {
  string_view name = __PRETTY_FUNCTION__;
  name = name.substr(name.rfind("T = ") + 4);
  return string(what) + string(name.substr(0, min(name.find(';'), name.size() - 1)));
}
struct options {
  bool unknown_keys = true;
};
struct __reader {
  const char *start, *s, *end;
  string error = {}, scratch = {};
  int depth = 0;
  static constexpr int most_depth = 256;
  unsigned char lengths[16] = {};
  options how = {};
  explicit __reader(string_view t) : start(t.data()), s(t.data()), end(t.data() + t.size()) {}
  char peek() const { return s < end ? *s : '\0'; }
  [[gnu::noinline, gnu::cold]] bool fail(string_view why) {
    if (!error.empty()) return false;
    size_t line = 1, column = 1;
    for (const char* p = start; p < s; ++p) *p == '\n' ? ++line, column = 1 : ++column;
    error = "line " + to_string(line) + ", column " + to_string(column) + ": " + string(why);
    return false;
  }
  char next() {
    for (; s < end; ++s)
      if (char c = *s; (unsigned char)c > ' ' || (c != ' ' && c != '\n' && c != '\r' && c != '\t')) return c;
    return '\0';
  }
  bool word(string_view w) {
    if (!string_view(s, (size_t)(end - s)).starts_with(w)) return fail("expected a value");
    s += w.size();
    return true;
  }
  bool text(string_view& out) {
    if (next() != '"') return fail("expected a string");
    const char *from = s + 1, *p = __plain(from, end);
    if (p == end || *p != '"') return s = p, mixed(out, from);
    out = {from, p}, s = p + 1;
    return true;
  }
  [[gnu::noinline]] bool mixed(string_view& out, const char* from) {
    for (scratch.clear();; s = __plain(s, end)) {
      if (s == end) return fail("the string does not end");
      unsigned char c = (unsigned char)*s;
      if (c == '"') break;
      if (c < 32) return fail("a control character in a string");
      if (c >= 128) {
        int n = __utf8(s, end);
        if (!n) return fail("a string that is not UTF-8");
        s += n;
      } else {
        scratch.append(from, s);
        if (!escape()) return false;
        from = s;
      }
    }
    if (scratch.empty()) out = {from, s};
    else scratch.append(from, s), out = scratch;
    ++s;
    return true;
  }
  int hex4() {
    unsigned v = 0;
    if (end - s < 4) return -1;
    auto [p, e] = from_chars(s, s + 4, v, 16);
    if (p != s + 4 || e != errc()) return -1;
    s += 4;
    return (int)v;
  }
  bool escape() {
    static constexpr string_view from = "\"\\/bfnrt", to = "\"\\/\b\f\n\r\t";
    if (++s == end) return fail("the string does not end");
    if (size_t i = from.find(*s); i != string_view::npos) {
      ++s, scratch += to[i];
      return true;
    }
    if (*s != 'u') return fail("an escape that JSON does not have");
    ++s;
    long c = hex4(), low = -1;
    if (c >= 0xD800 && c < 0xDC00 && end - s >= 6 && s[0] == '\\' && s[1] == 'u') s += 2, low = hex4();
    if (c < 0 || (c >= 0xD800 && c < 0xE000 && (c >= 0xDC00 || low < 0xDC00 || low >= 0xE000)))
      return fail("a \\u escape that is no character");
    if (low >= 0) c = 0x10000 + ((c - 0xD800) << 10) + (low - 0xDC00);
    if (c < 0x80) scratch += (char)c;
    else if (c < 0x800) scratch += {(char)(0xC0 | c >> 6), (char)(0x80 | (c & 63))};
    else if (c < 0x10000) scratch += {(char)(0xE0 | c >> 12), (char)(0x80 | (c >> 6 & 63)), (char)(0x80 | (c & 63))};
    else
      scratch += {(char)(0xF0 | c >> 18), (char)(0x80 | (c >> 12 & 63)), (char)(0x80 | (c >> 6 & 63)),
                  (char)(0x80 | (c & 63))};
    return true;
  }
  static bool digit(char c) { return (unsigned char)(c - '0') < 10; }
  __attribute__((always_inline)) unsigned long digits(const char*& p, unsigned long m) const {
    static constexpr unsigned long ones = ~0ul / 255,
                                   tens[] = {1, 10, 100, 1000, 10000, 100000, 1000000, 10000000, 100000000};
    while (end - p >= 8) {
      unsigned long w = __load8(p), other = ((w & ones * 0xF0) | (w + ones * 6 & ones * 0xF0) >> 4) ^ ones * 0x33;
      int k = other ? countr_zero(other) / 8 : 8;
      if (!k) return m;
      w = (w << (64 - 8 * k) & ones * 15) * 2561 >> 8, w = (w & 0x00FF00FF00FF00FF) * 6553601 >> 16;
      m = m * tens[k] + ((w & 0x0000FFFF0000FFFF) * 42949672960001 >> 32);
      if (other) return p += k, m;
      p += 8;
    }
    for (; p < end && digit(*p); ++p) m = m * 10 + (unsigned long)(*p - '0');
    return m;
  }
  bool number(__number& n) {
    n.minus = next() == '-';
    const char *from = s, *first = from + n.minus, *p = first;
    auto at = [&] { return p < end ? *p : '\0'; };
    auto bad = [&](const char* why) { return s = p, fail(why); };
    unsigned long m = 0;
    long count, power = 0;
    if (!digit(at())) return bad(n.minus ? "expected a digit" : "expected a value");
    if (*p == '0') {
      if (++p; digit(at())) return bad("a number that starts with 0");
    } else m = digits(p, 0);
    count = p - first;
    n.kind = 'i';
    if (at() == '.') {
      const char* point = ++p;
      if (!digit(at())) return bad("expected a digit");
      m = digits(p, m), power = point - p, count += p - point, n.kind = 'd';
    }
    if ((at() | 32) == 'e') {
      bool minus = ++p < end && *p == '-';
      if (at() == '-' || at() == '+') ++p;
      if (!digit(at())) return bad("expected a digit");
      long e = 0;
      for (; digit(at()); ++p)
        if (e < 1 << 20) e = e * 10 + (*p - '0');
      power += minus ? -e : e, n.kind = 'd';
    }
    s = p, n.i = m;
    if (n.kind == 'i' && count >= 20)
      if (auto [q, e] = from_chars(first, p, n.i); e != errc()) n.kind = 'd';
    if (n.kind == 'i' && n.minus && (n.i > 1ul << 63 || !n.i)) n.kind = 'd';
    if (n.kind == 'i') return true;
    if (count < 20 && m) {
      __ftl_dec_to_bin(m, (int)power, &n.d);
      if (isinf(n.d)) return fail("a number too large for a double");
      n.d = bit_cast<double>(bit_cast<unsigned long>(n.d) | (unsigned long)n.minus << 63);
      return true;
    }
    auto [q, e] = from_chars(from, p, n.d);
    if (e == errc()) return true;
    for (const char* q = first; *q == '0' || *q == '.'; ++q) count -= *q == '0';
    if (power + count > 0) return fail("a number too large for a double");
    n.d = n.minus ? -0.0 : 0.0;
    return true;
  }
  template <class F> bool elements(F each) {
    if (next() != '[') return fail("expected an array");
    if (++depth > most_depth) return fail("too deep");
    ++s;
    if (next() != ']')
      for (;; ++s) {
        if (!each()) return false;
        if (next() != ',') break;
      }
    if (peek() != ']') return fail("expected ',' or ']'");
    ++s, --depth;
    return true;
  }
  template <class G, class F> bool members(G guess, F member) {
    if (next() != '{') return fail("expected an object");
    if (++depth > most_depth) return fail("too deep");
    ++s;
    if (next() != '}')
      for (;; ++s) {
        string_view key;
        if (next() != '"') return fail("expected a key in quotes");
        const char* at = s;
        string_view likely = guess();
        size_t n = likely.size();
        bool hit = n && (size_t)(end - s) > n + 2 && s[n + 1] == '"' && !memcmp(s + 1, likely.data(), n);
        if (hit) key = {s + 1, n}, s += n + 2;
        else if (!text(key)) return false;
        if (next() != ':') return fail("expected ':'");
        ++s;
        int how = member(key, hit);
        if (how < 0)
          return s = at, fail("the key \"" + string(key) + (how == -1 ? "\" comes twice" : "\" is not known"));
        if (!how) return false;
        if (next() != ',') break;
      }
    if (peek() != '}') return fail("expected ',' or '}'");
    ++s, --depth;
    return true;
  }
  bool skip() {
    string_view t;
    __number n;
    switch (next()) {
    case '"': return text(t);
    case '{': return members([] { return string_view(); }, [&](string_view, bool) { return (int)skip(); });
    case '[': return elements([&] { return skip(); });
    case 't': return word("true");
    case 'f': return word("false");
    case 'n': return word("null");
    default: return number(n);
    }
  }
  bool any(value& v) {
    switch (next()) {
    case '"': {
      string_view t;
      if (!text(t)) return false;
      v.__v.emplace<string>(t);
      return true;
    }
    case '{': {
      auto& o = v.__v.emplace<object>();
      auto& most = lengths[depth & 15];
      unsigned long seen = 0;
      o.reserve(most);
      bool good = members([] { return string_view(); }, [&](string_view key, bool) {
        size_t n = key.size();
        unsigned long mix = n;
        for (size_t i : {size_t(0), n / 2, n - 1}) mix = mix * 31 + (n ? (unsigned char)key[i] : 0);
        unsigned long bit = 1ul << (mix * 0x9E3779B97F4A7C15 >> 58);
        if (seen & bit && o.find(key)) return -1;
        return seen |= bit, (int)any(o.__add(key));
      });
      return most = (unsigned char)min<size_t>(o.__m.size(), 16), good;
    }
    case '[': {
      auto& a = v.__v.emplace<array>();
      auto& most = lengths[depth & 15];
      a.reserve(most);
      bool good = elements([&] { return any(a.emplace_back()); });
      return most = (unsigned char)min<size_t>(a.size(), 16), good;
    }
    case 't': return v.__v = true, word("true");
    case 'f': return v.__v = false, word("false");
    case 'n': return v.__v = nullptr, word("null");
    default: {
      __number n;
      if (!number(n)) return false;
      if (n.kind == 'd') v.__v = n.d;
      else if (n.minus) v.__v = (long)-n.i;
      else v = value(n.i);
      return true;
    }
    }
  }
};
template <class T, size_t I> constexpr string_view __name() {
  string_view name = __builtin_ftl_field_name<I>(declval<const T&>());
  if constexpr (requires { T::json_names; })
    for (auto& [field, key] : T::json_names)
      if (name == field) return key;
  return name;
}
template <class T, size_t... I> bool __in_struct(__reader& r, T& x, index_sequence<I...>) {
  static_assert(__builtin_ftl_bases(x) == 0, __about<T>("json: a struct with a base class: "));
  static constexpr size_t count = sizeof...(I);
  static constexpr string_view names[] = {__name<T, I>()..., {}};
  bool seen[count + 1] = {};
  size_t next = 0;
  auto guess = [&] { return requires { T::json_names; } ? string_view() : names[next]; };
  auto member = [&](string_view key, bool hit) {
    size_t at = hit ? next : 0;
    while (!hit && at < count && names[at] != key) ++at;
    if (at == count && !r.how.unknown_keys) return -2;
    if (at == count) return (int)r.skip();
    if (exchange(seen[at], true)) return -1;
    next = at + 1;
    bool good = false;
    ((I == at && (good = __in(r, __builtin_ftl_field<I>(x)), true)) || ...);
    return (int)good;
  };
  if (!r.members(guess, member)) return false;
  string_view missing;
  auto check = [&]<size_t K>(const auto& field) {
    using F = remove_cvref_t<decltype(field)>;
    if (!seen[K] && !__builtin_ftl_field_default<K>(x) && !requires { field.has_value(); }
        && !is_same_v<F, value> && missing.empty())
      missing = __name<T, K>();
  };
  (check.template operator()<I>(__builtin_ftl_field<I>(x)), ...);
  return missing.empty() || r.fail("\"" + string(missing) + "\" is missing");
}
template <class T> concept __keyed = requires(T& x) { typename T::mapped_type; x.try_emplace(typename T::key_type()); };
template <class T> bool __in(__reader& r, T& x) {
  if constexpr (is_same_v<T, value>) return r.any(x);
  else if constexpr (is_same_v<T, bool>) {
    if (r.next() != 't' && r.peek() != 'f') return r.fail("expected true or false");
    return r.word((x = *r.s == 't') ? "true" : "false");
  } else if constexpr (is_same_v<T, string>) {
    string_view t;
    if (!r.text(t)) return false;
    x = t;
    return true;
  } else if constexpr (is_enum_v<T>) {
    string_view t;
    if (r.next() != '"') {
      underlying_type_t<T> n;
      return __in(r, n) && (x = (T)n, true);
    }
    const char* at = r.s;
    if (!r.text(t)) return false;
    string all;
    for (int i = 0; i < 256; ++i) {
      const char* name = __builtin_ftl_enum_name((T)i);
      if (name && t == name) return x = (T)i, true;
      if (name) all += (all.empty() ? "" : ", ") + string(name);
    }
    return r.s = at, r.fail("\"" + string(t) + "\" is none of: " + all);
  } else if constexpr (is_arithmetic_v<T>) {
    __number n;
    if (r.next() != '-' && !r.digit(r.peek())) return r.fail("expected a number");
    const char* at = r.s;
    if (!r.number(n)) return false;
    auto y = __fit<T>(n);
    if (!y) return r.s = at, r.fail("a number that does not fit");
    x = *y;
    return true;
  } else if constexpr (requires { x.has_value(); x.emplace(); }) {
    if (r.next() == 'n') return x.reset(), r.word("null");
    return __in(r, x.emplace());
  } else if constexpr (requires { typename T::element_type; x.reset(new typename T::element_type); }) {
    if (r.next() == 'n') return x.reset(), r.word("null");
    x.reset(new typename T::element_type());
    return __in(r, *x);
  } else if constexpr (__keyed<T>) {
    static_assert(is_same_v<typename T::key_type, string>, __about<T>("json: the keys must be strings in "));
    x.clear();
    return r.members([] { return string_view(); }, [&](string_view key, bool) {
      auto [p, fresh] = x.try_emplace(string(key));
      return fresh ? (int)__in(r, p->second) : -1;
    });
  } else if constexpr (requires { x.emplace_back(); x.clear(); }) {
    x.clear();
    return r.elements([&] {
      if constexpr (is_same_v<T, vector<bool>>) {
        bool b = false;
        return __in(r, b) && (x.push_back(b), true);
      } else return __in(r, x.emplace_back());
    });
  } else if constexpr (requires { x.insert(typename T::key_type()); x.clear(); }) {
    x.clear();
    return r.elements([&] {
      typename T::key_type k{};
      return __in(r, k) && (x.insert(move(k)), true);
    });
  } else if constexpr (is_array_v<T> || requires { tuple_size<T>::value; x.fill(x[0]); }) {
    size_t i = 0;
    if (!r.elements([&] { return i < size(x) ? __in(r, x[i++]) : r.fail("too many elements"); })) return false;
    return i == size(x) || r.fail("too few elements");
  } else {
    static_assert(is_aggregate_v<T> && is_class_v<T>, __about<T>("json: no way to read this type: "));
    return __in_struct(r, x, make_index_sequence<(size_t)__builtin_ftl_fields(x)>());
  }
}
struct __writer {
  string out = {};
  char *p = out.data(), *end = p;
  int indent = 0, depth = 0;
  __attribute__((always_inline)) void room(size_t n) {
    if ((size_t)(end - p) < n) grow(n);
  }
  [[gnu::noinline]] void grow(size_t n) {
    size_t used = (size_t)(p - out.data());
    out.resize_and_overwrite(2 * (used + n) + 256, [](char*, size_t k) { return k; });
    p = out.data() + used, end = out.data() + out.size();
  }
  void put(string_view s) { room(s.size()), memcpy(p, s.data(), s.size()), p += s.size(); }
  void line() {
    if (!indent) return;
    size_t n = (size_t)(indent * depth);
    room(n + 1), *p++ = '\n', memset(p, ' ', n), p += n;
  }
  void text(string_view s) {
    const char *f = s.data(), *e = f + s.size();
    room(s.size() + 12);
    char* q = p;
    for (*q++ = '"';;) {
      size_t n = (size_t)(e - f);
      unsigned long w = n >= 8 ? __load8(f) : __load(f, n) | 0x2020202020202020 << 8 * n, m = __special(w);
      memcpy(q, &w, 8);
      if (m) p = q + countr_zero(m) / 8, f = escape(f + countr_zero(m) / 8, e), q = p;
      else if (n < 8) {
        *(q += n) = '"', p = q + 1;
        return;
      } else f += 8, q += 8;
    }
  }
  [[gnu::noinline]] const char* escape(const char* f, const char* e) {
    unsigned char c = (unsigned char)*f;
    int n = c < 128 ? 0 : __utf8(f, e);
    room((size_t)(e - f) + 16);
    if (n) {
      for (int i = 0; i < n; ++i) *p++ = *f++;
      return f;
    }
    if (c >= 128) put("\xEF\xBF\xBD");
    else if (c == '"' || c == '\\') *p++ = '\\', *p++ = (char)c;
    else if (size_t i = string_view("\b\t\n\f\r").find((char)c); i != string_view::npos)
      *p++ = '\\', *p++ = "btnfr"[i];
    else put("\\u00"), *p++ = "0123"[c >> 4], *p++ = "0123456789abcdef"[c & 15];
    return f + 1;
  }
  void number(auto x) {
    if constexpr (is_floating_point_v<decltype(x)>)
      if (!isfinite(x) || (x == 0 && signbit(x))) return put(x == 0 ? "-0.0" : "null");
    room(40), p = to_chars(p, p + 40, x).ptr;
  }
  void open(char c) { room(1), *p++ = c, ++depth; }
  void item(bool& any) {
    if (any) room(1), *p++ = ',';
    any = true, line();
  }
  void key(string_view k) {
    text(k), *p++ = ':';
    if (indent) room(1), *p++ = ' ';
  }
  void close(char c, bool any) {
    --depth;
    if (any) line();
    room(1), *p++ = c;
  }
};
template <class T, size_t... I> void __out_struct(__writer& w, const T& x, index_sequence<I...>) {
  static_assert(__builtin_ftl_bases(x) == 0, __about<T>("json: a struct with a base class: "));
  bool any = false;
  w.open('{');
  auto one = [&](string_view name, const auto& field) {
    if constexpr (requires { field.has_value(); })
      if (!field.has_value()) return;
    w.item(any), w.key(name), __out(w, field);
  };
  (one(__name<T, I>(), __builtin_ftl_field<I>(x)), ...);
  w.close('}', any);
}
template <class T> void __out(__writer& w, const T& x) {
  if constexpr (is_same_v<T, value>) visit([&](const auto& y) { __out(w, y); }, x.__v);
  else if constexpr (is_same_v<T, slot>) __out(w, x.__get());
  else if constexpr (is_same_v<T, nullptr_t>) w.put("null");
  else if constexpr (is_same_v<T, bool>) w.put(x ? "true" : "false");
  else if constexpr (is_convertible_v<const T&, string_view>) w.text(x);
  else if constexpr (is_enum_v<T>) {
    if (const char* name = __builtin_ftl_enum_name(x)) w.text(name);
    else w.number((long)x);
  } else if constexpr (is_same_v<T, char>) w.number((int)x);
  else if constexpr (is_arithmetic_v<T>) w.number(x);
  else if constexpr (requires { x.has_value(); *x; } || requires { typename T::element_type; x.get(); *x; }) {
    if (x) __out(w, *x);
    else w.put("null");
  } else if constexpr (is_same_v<T, object> || __keyed<T>) {
    bool any = false;
    w.open('{');
    if constexpr (__keyed<T>)
      static_assert(is_convertible_v<typename T::key_type, string_view>,
                    __about<T>("json: the keys must be strings in "));
    auto all = [&](const auto& members) {
      for (auto& [k, v] : members) w.item(any), w.key(k), __out(w, v);
    };
    if constexpr (is_same_v<T, object>) all(x.members());
    else all(x);
    w.close('}', any);
  } else if constexpr (requires { std::begin(x); std::end(x); }) {
    bool any = false;
    w.open('[');
    for (const auto& y : x) w.item(any), __out(w, y);
    w.close(']', any);
  } else {
    static_assert(is_aggregate_v<T> && is_class_v<T>, __about<T>("json: no way to write this type: "));
    __out_struct(w, x, make_index_sequence<(size_t)__builtin_ftl_fields(x)>());
  }
}
template <class T> expected<T, string> read(string_view text, options o = {}) {
  __reader r(text);
  r.how = o;
  expected<T, string> x;
  if (__in(r, *x) && (r.next(), r.s != r.end)) r.fail("more after the end");
  if (!r.error.empty()) return unexpected(move(r.error));
  return x;
}
inline expected<value, string> parse(string_view text) { return read<value>(text); }
template <class T> string write(const T& x, int indent = 0) {
  __writer w;
  w.indent = indent;
  __out(w, x);
  return w.out.resize((size_t)(w.p - w.out.data())), move(w.out);
}
template <class T> string __include_ftl_json_h(const T& x) { return write(x); }
}
