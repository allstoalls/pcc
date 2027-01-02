// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

//@section syncstream
inline int __ftl_emit_locks[16];
inline thread_local unsigned __ftl_emit_held;
template <class C, class Tr> struct __ftl_syncbuf_any : public basic_streambuf<C, Tr> {
  virtual bool __emit() = 0;
  virtual void __emit_on_sync(bool) = 0;
};
template <class C, class Tr, class A> class basic_syncbuf : public __ftl_syncbuf_any<C, Tr> {
 public:
  typedef C char_type;
  typedef Tr traits_type;
  typedef typename basic_streambuf<C, Tr>::int_type int_type;
  typedef long pos_type;
  typedef long off_type;
  typedef A allocator_type;
  typedef basic_streambuf<C, Tr> streambuf_type;
  __ftl_no_unique_address A __a;
  static constexpr bool __alloc = !is_base_of_v<allocator<C>, A>;
  using __text = conditional_t<__alloc, basic_string<C, Tr, A>, basic_string<C, Tr>>;
  static __text __mk(const A& a) {
    if constexpr (__alloc) return __text(a);
    else return __text();
  }
  __text __t = __mk(__a);
  streambuf_type* __w = nullptr;
  bool __on_sync = false, __flush = false;
  basic_syncbuf() {}
  explicit basic_syncbuf(streambuf_type* w) : __w(w) {}
  basic_syncbuf(streambuf_type* w, const A& a) : __a(a), __t(__mk(a)), __w(w) {}
  basic_syncbuf(basic_syncbuf&& o) : __a(o.__a), __t(static_cast<__text&&>(o.__t)), __w(o.__w), __on_sync(o.__on_sync), __flush(o.__flush) {
    o.__t.clear(), o.__w = nullptr, o.__flush = false;
  }
  ~basic_syncbuf() {
    try { emit(); } catch (...) {}
  }
  basic_syncbuf& operator=(basic_syncbuf&& o) {
    emit();
    __t = static_cast<__text&&>(o.__t), __w = o.__w, __on_sync = o.__on_sync, __flush = o.__flush;
    if constexpr (allocator_traits<A>::propagate_on_container_move_assignment::value) __a = o.__a;
    o.__t.clear(), o.__w = nullptr, o.__flush = false;
    return *this;
  }
  void swap(basic_syncbuf& o) {
    ::std::swap(__t, o.__t), ::std::swap(__w, o.__w), ::std::swap(__on_sync, o.__on_sync), ::std::swap(__flush, o.__flush);
    if constexpr (allocator_traits<A>::propagate_on_container_swap::value) ::std::swap(__a, o.__a);
  }
  bool emit() {
    if (!__w) return false;
    unsigned i = (unsigned long)__w >> 4 & 15, bit = 1u << i;
    int* l = __ftl_emit_held & bit ? nullptr : &__ftl_emit_locks[i];
    if (l) __ftl_mutex_lock(l), __ftl_emit_held |= bit;
    bool ok;
    {
      struct __unlock {
        int* l;
        unsigned bit;
        ~__unlock() {
          if (l) __ftl_emit_held &= ~bit, __ftl_mutex_unlock(l);
        }
      } __u{l, bit};
      ok = __t.empty() || __w->sputn(__t.data(), (long)__t.size()) == (long)__t.size();
      if (__flush && __w->pubsync() == -1) ok = false;
    }
    __t.clear(), __flush = false;
    return ok;
  }
  streambuf_type* get_wrapped() const noexcept { return __w; }
  A get_allocator() const noexcept { return __a; }
  void set_emit_on_sync(bool b) noexcept { __on_sync = b; }
  bool __emit() override { return emit(); }
  void __emit_on_sync(bool b) override { __on_sync = b; }

 protected:
  long xsputn(const C* s, long n) override {
    __t.append(s, (unsigned long)n);
    return n;
  }
  int_type overflow(int_type c) override {
    if (!Tr::eq_int_type(c, Tr::eof())) __t += Tr::to_char_type(c);
    return Tr::not_eof(c);
  }
  int sync() override {
    __flush = true;
    if (__on_sync && !emit()) return -1;
    return 0;
  }
};
template <class C, class Tr, class A> void swap(basic_syncbuf<C, Tr, A>& a, basic_syncbuf<C, Tr, A>& b) { a.swap(b); }
template <class C, class Tr, class A> class basic_osyncstream : public basic_ostream<C, Tr> {
  using __os = basic_ostream<C, Tr>;

 public:
  typedef C char_type;
  typedef Tr traits_type;
  typedef typename Tr::int_type int_type;
  typedef long pos_type;
  typedef long off_type;
  typedef A allocator_type;
  typedef basic_streambuf<C, Tr> streambuf_type;
  typedef basic_syncbuf<C, Tr, A> syncbuf_type;
  syncbuf_type __sbuf;
  basic_osyncstream(streambuf_type* w, const A& a) : __os(&__sbuf), __sbuf(w, a) {}
  explicit basic_osyncstream(streambuf_type* w) : basic_osyncstream(w, A()) {}
  basic_osyncstream(__os& os, const A& a) : basic_osyncstream(os.rdbuf(), a) {}
  explicit basic_osyncstream(__os& os) : basic_osyncstream(os, A()) {}
  basic_osyncstream(basic_osyncstream&& o) noexcept : __os((__os&&)o), __sbuf(static_cast<syncbuf_type&&>(o.__sbuf)) {
    this->set_rdbuf(&__sbuf);
  }
  basic_osyncstream& operator=(basic_osyncstream&& o) noexcept(false) {
    __os::operator=((__os&&)o);
    __sbuf = static_cast<syncbuf_type&&>(o.__sbuf);
    return *this;
  }
  void emit() {
#ifdef __FTL_STRICT_STD
    if (!__sbuf.emit()) this->setstate(ios_base::failbit);
#else
    if (!__sbuf.emit()) this->setstate(ios_base::badbit);
#endif
  }
  streambuf_type* get_wrapped() const noexcept { return __sbuf.get_wrapped(); }
  syncbuf_type* rdbuf() const noexcept { return const_cast<syncbuf_type*>(&__sbuf); }
};
template <class C, class Tr> basic_ostream<C, Tr>& __ftl_emit_on_sync(basic_ostream<C, Tr>& os, bool on) {
  if (auto* b = dynamic_cast<__ftl_syncbuf_any<C, Tr>*>(os.rdbuf())) b->__emit_on_sync(on);
  return os;
}
template <class C, class Tr> basic_ostream<C, Tr>& emit_on_flush(basic_ostream<C, Tr>& os) { return __ftl_emit_on_sync(os, true); }
template <class C, class Tr> basic_ostream<C, Tr>& noemit_on_flush(basic_ostream<C, Tr>& os) { return __ftl_emit_on_sync(os, false); }
template <class C, class Tr> basic_ostream<C, Tr>& flush_emit(basic_ostream<C, Tr>& os) {
  os.flush();
  if (auto* b = dynamic_cast<__ftl_syncbuf_any<C, Tr>*>(os.rdbuf()))
    if (!b->__emit()) os.setstate(ios_base::badbit);
  return os;
}
//@section spanstream
template <class C, class Tr> class basic_spanbuf : public basic_streambuf<C, Tr> {
 public:
  C* __d = nullptr;
  unsigned long __n = 0;
  int __mode = ios_base::in | ios_base::out;
  basic_spanbuf() {}
  explicit basic_spanbuf(int mode) : __mode(mode) {}
  explicit basic_spanbuf(std::span<C> s, int mode = ios_base::in | ios_base::out) : __mode(mode) { span(s); }
  std::span<C> span() const { return __mode & ios_base::out ? std::span<C>(this->pbase(), this->pptr()) : std::span<C>(__d, __n); }
  void span(std::span<C> s) {
    __d = s.data(), __n = s.size();
    if (__mode & ios_base::out) this->setp(__d, __d + __n), this->pbump(__mode & ios_base::ate ? (int)__n : 0);
    if (__mode & ios_base::in) this->setg(__d, __d, __d + __n);
  }
  void swap(basic_spanbuf& o) {
    basic_streambuf<C, Tr>::swap(o);
    std::swap(__d, o.__d), std::swap(__n, o.__n), std::swap(__mode, o.__mode);
  }

 protected:
  long seekoff(long off, int dir, int which = ios_base::in | ios_base::out) override {
    bool in = (which & ios_base::in) != 0, out = (which & ios_base::out) != 0;
    if ((!in && !out) || (in && out && dir == 1)) return -1;
#ifdef __FTL_STRICT_STD
    bool put = !in;
#else
    bool put = dir == 1 ? out : !(__mode & ios_base::in) && (__mode & ios_base::out);
#endif
    long at = put ? this->pptr() - this->pbase() : dir == 1 ? this->gptr() - this->eback() : (long)__n;
    long p = (dir == 0 ? 0 : at) + off;
    if (p < 0 || p > (long)__n || (p && ((in && !this->gptr()) || (out && !this->pptr())))) return -1;
    if (in && this->gptr()) this->setg(__d, __d + p, __d + __n);
    if (out && this->pptr()) this->setp(__d, __d + __n), this->pbump((int)p);
    return p;
  }
  long seekpos(long pos, int which = ios_base::in | ios_base::out) override { return seekoff(pos, 0, which); }
  basic_streambuf<C, Tr>* setbuf(C* s, long n) override {
    span(std::span<C>(s, (unsigned long)n));
    return this;
  }
};
template <class C, class Tr> class basic_ispanstream : public basic_istream<C, Tr> {
  using __is = basic_istream<C, Tr>;
  using __buf = basic_spanbuf<C, Tr>;

 public:
  typedef C char_type;
  typedef Tr traits_type;
  typedef typename Tr::int_type int_type;
  typedef long pos_type;
  typedef long off_type;
  __buf __sp;
  explicit basic_ispanstream(std::span<C> s, int m = ios_base::in) : __is(&__sp), __sp(s, m | ios_base::in) {}
  template <class R> requires((is_lvalue_reference_v<R> || requires { typename remove_cvref_t<R>::__ftl_borrows; })
           && !is_convertible_v<R, std::span<C>> && is_convertible_v<R, std::span<const C>>)
  explicit basic_ispanstream(R&& r) : basic_ispanstream(std::span<C>(const_cast<C*>(std::span<const C>(r).data()), std::span<const C>(r).size())) {}
  basic_ispanstream(const basic_ispanstream&) = delete;
  basic_ispanstream(basic_ispanstream&& o) : __is((__is&&)o), __sp((__buf&&)o.__sp) { this->set_rdbuf(&__sp); }
  basic_ispanstream& operator=(basic_ispanstream&& o) { __is::operator=((__is&&)o); __sp = (__buf&&)o.__sp; return *this; }
  void swap(basic_ispanstream& o) { __is::swap(o); std::swap(__sp, o.__sp); this->set_rdbuf(&__sp), o.set_rdbuf(&o.__sp); }
  std::span<const C> span() const { return std::span<const C>(__sp.span()); }
  void span(std::span<const C> s) { __sp.span(std::span<C>(const_cast<C*>(s.data()), s.size())); }
  __buf* rdbuf() const { return const_cast<__buf*>(&__sp); }
};
//@expand
#define __FTL_SPANSTREAM(CLS, S, D, ADD)                                                                             \
template <class C, class Tr> class CLS : public S<C, Tr> {                                                           \
  using __str = S<C, Tr>;                                                                                             \
  using __buf = basic_spanbuf<C, Tr>;                                                                                \
                                                                                                                     \
 public:                                                                                                             \
  typedef C char_type;                                                                                               \
  typedef Tr traits_type;                                                                                            \
  typedef typename Tr::int_type int_type;                                                                            \
  typedef long pos_type;                                                                                             \
  typedef long off_type;                                                                                             \
  __buf __sp;                                                                                                        \
  explicit CLS(std::span<C> s, int m = D) : __str(&__sp), __sp(s, m ADD) {}                                           \
  CLS(const CLS&) = delete;                                                                                          \
  CLS(CLS&& o) : __str((__str&&)o), __sp((__buf&&)o.__sp) { this->set_rdbuf(&__sp); }                                  \
  CLS& operator=(CLS&& o) { __str::operator=((__str&&)o); __sp = (__buf&&)o.__sp; return *this; }                      \
  void swap(CLS& o) { __str::swap(o); std::swap(__sp, o.__sp); this->set_rdbuf(&__sp), o.set_rdbuf(&o.__sp); }        \
  std::span<C> span() const { return __sp.span(); }                                                                  \
  void span(std::span<C> s) { __sp.span(s); }                                                                        \
  __buf* rdbuf() const { return const_cast<__buf*>(&__sp); }                                                         \
};
__FTL_SPANSTREAM(basic_ospanstream, basic_ostream, ios_base::out, | ios_base::out)
__FTL_SPANSTREAM(basic_spanstream, basic_iostream, ios_base::in | ios_base::out, )
//@section *
constexpr int __ftl_len_cmp(unsigned long a, unsigned long b) {
  long d = (long)(a - b);
  return d > 2147483647L ? 2147483647 : d < -2147483648L ? (int)-2147483648L : (int)d;
}
template <class Tr> constexpr auto __ftl_str_order(int c) noexcept {
  if constexpr (requires { typename Tr::comparison_category; }) return static_cast<typename Tr::comparison_category>(c <=> 0);
  else return static_cast<weak_ordering>(c <=> 0);
}
template <class T, class C, class Tr>
concept __ftl_usv_like = is_convertible_v<const T&, __ftl_ustring_view<C, Tr>> && !is_convertible_v<const T&, const C*>;
template <class C, class Tr, class A> class basic_string {
  using __ftl_lazy_members = void;
  vector<C> d;
  void term() { d.push_back(C()); }

 public:
  using value_type = C;
  using traits_type = Tr;
  using allocator_type = A;
  using reference = C&;
  using const_reference = const C&;
  using difference_type = long;
  using size_type = unsigned long;
  using pointer = C*;
  using const_pointer = const C*;
  using iterator = __ftl_contig_iter<C>;
  using const_iterator = __ftl_contig_iter<const C>;
  using reverse_iterator = std::reverse_iterator<iterator>;
  using const_reverse_iterator = std::reverse_iterator<const_iterator>;
  static const size_type npos = (size_type)-1;
  basic_string() noexcept { term(); }
  basic_string(const basic_string&) = default;
  basic_string(basic_string&& o) noexcept : d(static_cast<vector<C>&&>(o.d)) { o.term(); }
  basic_string& operator=(const basic_string&) = default;
  basic_string& operator=(basic_string&& o) noexcept {
    d.swap(o.d);
    o.clear();
    return *this;
  }
  basic_string& operator=(C c) { return *this = basic_string(1, c); }
  basic_string(size_type n, C c) : d(n, c) { term(); }
  basic_string(const C* p, size_type n) : d(p, p + n) { term(); }
  basic_string(const C* p) : basic_string(p, Tr::length(p)) {}
//@cuda
  explicit basic_string(const A&) noexcept : basic_string() {}
  basic_string(const C* p, size_type n, const A&) : basic_string(p, n) {}
  basic_string(const C* p, const A&) : basic_string(p, Tr::length(p)) {}
  basic_string(const basic_string& o, const A&) : basic_string(o) {}
//@end-cuda
  basic_string(nullptr_t) = delete;
  basic_string& operator=(nullptr_t) = delete;
  basic_string& operator=(initializer_list<C> l) { return *this = basic_string(l); }
  template <class It> requires __ftl_iter_arg<It> basic_string(It b, It e) {
    if constexpr (__ftl_direct_v<It>) {
      d.reserve((size_type)(__ftl_raw_it(e) - __ftl_raw_it(b)) + 1);
      for (auto f = __ftl_raw_it(b), l = __ftl_raw_it(e); f != l; ++f) d.push_back(*f);
    } else
      for (; b != e; ++b) d.push_back(*b);
    term();
  }
  template <class It> requires __ftl_iter_arg<It> basic_string(It b, It e, const A&) : basic_string(b, e) {}
  basic_string(initializer_list<C> l) : d(l.begin(), l.end()) { term(); }
  template <class T> static constexpr bool __svl = __ftl_usv_like<T, C, Tr> && !is_convertible_v<const T*, const basic_string*>;
  template <class P> static constexpr bool __itp = is_convertible_v<P, __ftl_contig_iter<const C>>;
  template <class T> static basic_string __sv(const T& t) {
    __ftl_ustring_view<C, Tr> v = t;
    return basic_string(v.data(), v.size());
  }
  template <class T> requires __svl<T> explicit basic_string(const T& t) : basic_string(__sv(t)) {}
  template <class T> requires __svl<T>
  basic_string(const T& t, size_type pos, size_type n) : basic_string(__sv(t), pos, n) {}
  template <class T> requires __svl<T> basic_string& operator=(const T& t) { return *this = __sv(t); }
  template <class T> requires __svl<T> basic_string& operator+=(const T& t) { return append(__sv(t)); }
  template <class T, class... X> requires __svl<T> basic_string& append(const T& t, X... x) { return append(__sv(t), x...); }
  template <class T, class... X> requires __svl<T> basic_string& assign(const T& t, X... x) { return assign(__sv(t), x...); }
  template <class T, class... X> requires __svl<T> basic_string& insert(size_type p, const T& t, X... x) {
    return insert(p, __sv(t), x...);
  }
  template <class T, class... X> requires __svl<T> basic_string& replace(size_type p, size_type n, const T& t, X... x) {
    return replace(p, n, __sv(t), x...);
  }
  template <class P, class T> requires(__itp<P> && __svl<T>) basic_string& replace(P f, const_iterator l, const T& t) {
    return replace(f, l, __sv(t));
  }
  template <class T, class... X> requires __svl<T> int compare(size_type p, size_type n, const T& t, X... x) const {
    return compare(p, n, __sv(t), x...);
  }
  template <class T> requires __svl<T> int compare(const T& t) const { return compare(__sv(t)); }
  template <class T> requires __svl<T> size_type find(const T& t, size_type p = 0) const { return find(__sv(t), p); }
  template <class T> requires __svl<T> size_type rfind(const T& t, size_type p = npos) const { return rfind(__sv(t), p); }
  template <class T> requires __svl<T> size_type find_first_of(const T& t, size_type p = 0) const { return find_first_of(__sv(t), p); }
  template <class T> requires __svl<T> size_type find_last_of(const T& t, size_type p = npos) const { return find_last_of(__sv(t), p); }
  template <class T> requires __svl<T> size_type find_first_not_of(const T& t, size_type p = 0) const {
    return find_first_not_of(__sv(t), p);
  }
  template <class T> requires __svl<T> size_type find_last_not_of(const T& t, size_type p = npos) const {
    return find_last_not_of(__sv(t), p);
  }
  template <class T> requires __svl<T> bool starts_with(const T& t) const { return starts_with(__sv(t)); }
  template <class T> requires __svl<T> bool ends_with(const T& t) const { return ends_with(__sv(t)); }
  template <class T> requires __svl<T> bool contains(const T& t) const { return contains(__sv(t)); }
  size_type size() const { return d.size() - 1; }
  size_type length() const { return size(); }
  bool empty() const { return size() == 0; }
  void clear() {
    d.clear();
    term();
  }
  C* data() { return d.data(); }
  const C* data() const { return d.data(); }
  const C* c_str() const { return d.data(); }
  iterator begin() { return iterator(d.data()); }
  iterator end() { return iterator(d.data() + size()); }
  const_iterator begin() const { return const_iterator(d.data()); }
  const_iterator end() const { return const_iterator(d.data() + size()); }
  C& operator[](size_type i) { return d[i]; }
  const C& operator[](size_type i) const { return d[i]; }
  C& at(size_type i) {
    if (i >= size()) __ftl_sv_range("basic_string::at: __n (which is %lu) >= this->size() (which is %lu)", i, size());
    return d[i];
  }
  C& front() { return d[0]; }
  C& back() { return d[size() - 1]; }
  const C& back() const { return d[size() - 1]; }
  void push_back(C c) {
    d.back() = c;
    term();
  }
  void pop_back() {
    d.pop_back();
    d.back() = C();
  }
  template <class Op> void resize_and_overwrite(size_type n, Op op) {
    __room(n == npos ? n - 1 : n);
    d.__resize_uninit((long)n + 1);
    size_type k = (size_type)static_cast<Op&&>(op)(d.data(), static_cast<size_type&&>(n));
    d.resize(k + 1);
    d[k] = C();
  }
  void resize(size_type n, C c = C()) {
    d.pop_back();
    d.resize(n, c);
    term();
  }
  void reserve(size_type n) { d.reserve(n + 1); }
  void __room(size_type n) {
    if (n >= d.capacity()) d.reserve(n + 1 > 2 * d.capacity() ? n + 1 : 2 * d.capacity());
  }
  basic_string& append(const C* p, size_type n) {
    if (n == 1) return push_back(*p), *this;
    size_type k = size(), at = (size_type)(p - d.data());
    bool own = p >= d.data() && p <= d.data() + k;
    __room(k + n);
    d.resize(k + n + 1);
    if (n) __builtin_memmove(d.data() + k, own ? d.data() + at : p, n * sizeof(C));
    d[k + n] = C();
    return *this;
  }
  basic_string& append(const basic_string& o) { return &o == this ? append(basic_string(o)) : append(o.data(), o.size()); }
  basic_string& append(size_type n, C c) {
    __room(size() + n);
    resize(size() + n, c);
    return *this;
  }
  basic_string& operator+=(C c) {
    push_back(c);
    return *this;
  }
  basic_string& operator+=(const basic_string& o) { return append(o); }
  basic_string& operator+=(const C* p) { return append(basic_string(p)); }
  basic_string substr(size_type pos = 0, size_type n = npos) const {
    __pos(pos, "basic_string::substr: __pos (which is %lu) > this->size() (which is %lu)");
    if (n > size() - pos) n = size() - pos;
    return basic_string(data() + pos, n);
  }
  size_type find(C c, size_type pos = 0) const noexcept {
    if (pos >= size()) return npos;
    const C* r = Tr::find(data() + pos, size() - pos, c);
    return r ? (size_type)(r - data()) : npos;
  }
  size_type find(const basic_string& o, size_type pos = 0) const {
    return __ftl_ustring_view<C, Tr>(data(), size()).find(__ftl_ustring_view<C, Tr>(o.data(), o.size()), pos);
  }
  size_type rfind(C c, size_type pos = npos) const {
    if (empty()) return npos;
    for (size_type i = pos < size() ? pos + 1 : size(); i-- > 0;)
      if (Tr::eq(d[i], c)) return i;
    return npos;
  }
  size_type rfind(const basic_string& o, size_type pos = npos) const {
    if (o.size() > size()) return npos;
    size_type i = size() - o.size();
    if (pos < i) i = pos;
    for (++i; i-- > 0;)
      if (compare_at(i, o)) return i;
    return npos;
  }
  int compare(const basic_string& o) const {
    size_type n = size() < o.size() ? size() : o.size();
    if (int r = Tr::compare(data(), o.data(), n)) return r;
    return __ftl_len_cmp(size(), o.size());
  }
  int compare(size_type pos, size_type n, const basic_string& o) const {
    __pos(pos, "basic_string::compare: __pos (which is %lu) > this->size() (which is %lu)");
    n = __lim(pos, n);
    if (int r = Tr::compare(data() + pos, o.data(), n < o.size() ? n : o.size())) return r;
    return __ftl_len_cmp(n, o.size());
  }
  bool contains(C c) const { return find(c) != npos; }
  bool contains(const basic_string& o) const { return find(o) != npos; }
  void swap(basic_string& o) { d.swap(o.d); }
  size_type capacity() const { return d.capacity() - 1; }
  size_type max_size() const { return 0x7fffffffffffffffUL / sizeof(C) - 1; }
  void shrink_to_fit() {}
  const C& front() const { return d[0]; }
  const C& at(size_type i) const {
    if (i >= size()) __ftl_sv_range("basic_string::at: __n (which is %lu) >= this->size() (which is %lu)", i, size());
    return d[i];
  }
  basic_string& assign(const basic_string& o) { return *this = o; }
  basic_string& assign(size_type n, C c) { return *this = basic_string(n, c); }
  basic_string& append(const C* p) { return append(basic_string(p)); }
  friend bool operator==(const basic_string& a, const basic_string& b) noexcept { return a.compare(b) == 0; }
  friend bool operator!=(const basic_string& a, const basic_string& b) noexcept { return a.compare(b) != 0; }
  friend bool operator<(const basic_string& a, const basic_string& b) noexcept { return a.compare(b) < 0; }
  friend bool operator>(const basic_string& a, const basic_string& b) noexcept { return a.compare(b) > 0; }
  friend bool operator<=(const basic_string& a, const basic_string& b) noexcept { return a.compare(b) <= 0; }
  friend bool operator>=(const basic_string& a, const basic_string& b) noexcept { return a.compare(b) >= 0; }
  friend auto operator<=>(const basic_string& a, const basic_string& b) noexcept { return __ftl_str_order<Tr>(a.compare(b)); }
  friend auto operator<=>(const basic_string& a, const C* b) { return __ftl_str_order<Tr>(a.compare(basic_string(b))); }
  friend basic_string operator+(const basic_string& a, const basic_string& b) { return static_cast<basic_string&&>(basic_string(a).append(b)); }
  friend basic_string operator+(basic_string&& a, const basic_string& b) { return static_cast<basic_string&&>(a.append(b)); }
  friend basic_string operator+(const basic_string& a, basic_string&& b) { return static_cast<basic_string&&>(b.insert(0, a)); }
  friend basic_string operator+(basic_string&& a, basic_string&& b) { return static_cast<basic_string&&>(a.append(b)); }
  template <class Ch> requires is_same_v<Ch, C> friend basic_string operator+(basic_string a, Ch c) {
    a.push_back(c);
    return a;
  }
  basic_string& erase(size_type pos = 0, size_type n = npos) {
    __pos(pos, "basic_string::erase: __pos (which is %lu) > this->size() (which is %lu)");
    if (n > size() - pos) n = size() - pos;
    d.erase(const_iterator(d.data() + pos), const_iterator(d.data() + pos + n));
    return *this;
  }
  basic_string& insert(size_type pos, const basic_string& o) {
    __pos(pos, "basic_string::replace: __pos (which is %lu) > this->size() (which is %lu)");
    if (&o == this) return insert(pos, basic_string(o));
    d.insert(const_iterator(d.data() + pos), o.data(), o.data() + o.size());
    return *this;
  }
  basic_string& insert(size_type pos, size_type n, C c) {
    __pos(pos, "basic_string::insert: __pos (which is %lu) > this->size() (which is %lu)");
    return insert(pos, basic_string(n, c));
  }
  basic_string& replace(size_type pos, size_type n, const basic_string& o) {
    __pos(pos, "basic_string::replace: __pos (which is %lu) > this->size() (which is %lu)");
    if (&o == this) return replace(pos, n, basic_string(o));
    n = __lim(pos, n);
    size_type k = n < o.size() ? n : o.size();
    Tr::copy(data() + pos, o.data(), k);
    if (k < n) return erase(pos + k, n - k);
    if (k < o.size()) d.insert(d.begin() + pos + k, o.begin() + k, o.end());
    return *this;
  }
  reverse_iterator rbegin() { return reverse_iterator(end()); }
  reverse_iterator rend() { return reverse_iterator(begin()); }
  const_reverse_iterator rbegin() const { return const_reverse_iterator(end()); }
  const_reverse_iterator rend() const { return const_reverse_iterator(begin()); }
  bool starts_with(const basic_string& o) const { return o.size() <= size() && compare_at(0, o); }
  bool ends_with(const basic_string& o) const { return o.size() <= size() && compare_at(size() - o.size(), o); }
  bool compare_at(size_type pos, const basic_string& o) const {
    for (size_type i = 0; i < o.size(); ++i)
      if (!Tr::eq(d[pos + i], o[i])) return false;
    return true;
  }
  size_type __pos(size_type pos, const char* fn) const {
    if (pos > size()) __ftl_sv_range(fn, pos, size());
    return pos;
  }
  size_type __lim(size_type pos, size_type n) const { return n < size() - pos ? n : size() - pos; }
  static size_type __len(const C* p) { return Tr::length(p); }
  basic_string(const basic_string& o, size_type pos, size_type n = npos)
      : basic_string(o.data() + o.__pos(pos, "basic_string::basic_string: __pos (which is %lu) > this->size() (which is %lu)"),
                     o.__lim(pos, n)) {}
  const_iterator cbegin() const { return begin(); }
  const_iterator cend() const { return end(); }
  size_type __off(const_iterator i) const { return (size_type)(i.p - d.data()); }
  const_reverse_iterator crbegin() const { return rbegin(); }
  const_reverse_iterator crend() const { return rend(); }
  A get_allocator() const { return A(); }
  size_type copy(C* p, size_type n, size_type pos = 0) const {
    __pos(pos, "basic_string::copy: __pos (which is %lu) > this->size() (which is %lu)");
    n = __lim(pos, n);
    for (size_type i = 0; i < n; ++i) p[i] = d[pos + i];
    return n;
  }
  basic_string& append(const basic_string& o, size_type pos, size_type n = npos) {
    o.__pos(pos, "basic_string::append: __pos (which is %lu) > this->size() (which is %lu)");
    return &o == this ? append(basic_string(o, pos, n)) : append(o.data() + pos, o.__lim(pos, n));
  }
  template <class It> requires __ftl_iter_arg<It> basic_string& append(It f, It l) { return append(basic_string(f, l)); }
  basic_string& append(initializer_list<C> l) { return append(l.begin(), l.size()); }
  basic_string& operator+=(initializer_list<C> l) { return append(l.begin(), l.size()); }
  basic_string& assign(const C* p) { return *this = basic_string(p); }
  basic_string& assign(const C* p, size_type n) { return *this = basic_string(p, n); }
  basic_string& assign(const basic_string& o, size_type pos, size_type n = npos) {
    o.__pos(pos, "basic_string::assign: __pos (which is %lu) > this->size() (which is %lu)");
    return *this = basic_string(o, pos, n);
  }
  template <class It> requires __ftl_iter_arg<It> basic_string& assign(It f, It l) { return *this = basic_string(f, l); }
  basic_string& assign(initializer_list<C> l) { return *this = basic_string(l); }
  basic_string& insert(size_type pos, const C* p) { return insert(pos, basic_string(p)); }
  basic_string& insert(size_type pos, const C* p, size_type n) { return insert(pos, basic_string(p, n)); }
  basic_string& insert(size_type pos, const basic_string& o, size_type pos2, size_type n = npos) {
    o.__pos(pos2, "basic_string::insert: __pos (which is %lu) > this->size() (which is %lu)");
    return insert(pos, basic_string(o, pos2, n));
  }
  iterator insert(const_iterator p, C c) { return insert(p, 1, c); }
  template <class P> requires __itp<P> iterator insert(P p, size_type n, C c) {
    size_type at = __off(p);
    insert(at, n, c);
    return iterator(d.data() + at);
  }
  template <class It> requires __ftl_iter_arg<It> iterator insert(const_iterator p, It f, It l) {
    size_type at = __off(p);
    insert(at, basic_string(f, l));
    return iterator(d.data() + at);
  }
  iterator insert(const_iterator p, initializer_list<C> l) { return insert(p, l.begin(), l.end()); }
  template <class P> requires __itp<P> iterator erase(P p) {
    const_iterator i = p;
    return erase(i, const_iterator(i.p + 1));
  }
  template <class P> requires __itp<P> iterator erase(P f, const_iterator l) {
    size_type at = __off(f);
    erase(at, __off(l) - at);
    return iterator(d.data() + at);
  }
  basic_string& replace(size_type pos, size_type n, const C* p) { return replace(pos, n, basic_string(p)); }
  basic_string& replace(size_type pos, size_type n, const C* p, size_type n2) { return replace(pos, n, basic_string(p, n2)); }
  basic_string& replace(size_type pos, size_type n, size_type n2, C c) { return replace(pos, n, basic_string(n2, c)); }
  basic_string& replace(size_type pos, size_type n, const basic_string& o, size_type pos2, size_type n2 = npos) {
    o.__pos(pos2, "basic_string::replace: __pos (which is %lu) > this->size() (which is %lu)");
    return replace(pos, n, basic_string(o, pos2, n2));
  }
  template <class P> requires __itp<P> basic_string& replace(P f, const_iterator l, const basic_string& o) { return replace(__off(f), __off(l) - __off(f), o); }
  template <class P> requires __itp<P> basic_string& replace(P f, const_iterator l, const C* p) { return replace(__off(f), __off(l) - __off(f), basic_string(p)); }
  template <class P> requires __itp<P> basic_string& replace(P f, const_iterator l, const C* p, size_type n) { return replace(__off(f), __off(l) - __off(f), basic_string(p, n)); }
  template <class P> requires __itp<P> basic_string& replace(P f, const_iterator l, size_type n, C c) { return replace(__off(f), __off(l) - __off(f), basic_string(n, c)); }
  template <class It> requires __ftl_iter_arg<It> basic_string& replace(const_iterator f, const_iterator l, It b, It e) {
    return replace(__off(f), __off(l) - __off(f), basic_string(b, e));
  }
  size_type find(const C* p, size_type pos, size_type n) const { return find(basic_string(p, n), pos); }
  size_type find(const C* p, size_type pos = 0) const { return find(basic_string(p), pos); }
  size_type rfind(const C* p, size_type pos, size_type n) const { return rfind(basic_string(p, n), pos); }
  size_type rfind(const C* p, size_type pos = npos) const { return rfind(basic_string(p), pos); }
  size_type __first(const C* p, size_type n, size_type pos, bool in) const {
    for (size_type i = pos; i < size(); ++i)
      if ((Tr::find(p, n, d[i]) != nullptr) == in) return i;
    return npos;
  }
  size_type __last(const C* p, size_type n, size_type pos, bool in) const {
    if (empty()) return npos;
    for (size_type i = pos < size() ? pos + 1 : size(); i-- > 0;)
      if ((Tr::find(p, n, d[i]) != nullptr) == in) return i;
    return npos;
  }
  size_type find_first_of(const basic_string& o, size_type pos = 0) const { return __first(o.data(), o.size(), pos, true); }
  size_type find_first_of(const C* p, size_type pos, size_type n) const { return __first(p, n, pos, true); }
  size_type find_first_of(const C* p, size_type pos = 0) const { return __first(p, __len(p), pos, true); }
  size_type find_first_of(C c, size_type pos = 0) const { return find(c, pos); }
  size_type find_last_of(const basic_string& o, size_type pos = npos) const { return __last(o.data(), o.size(), pos, true); }
  size_type find_last_of(const C* p, size_type pos, size_type n) const { return __last(p, n, pos, true); }
  size_type find_last_of(const C* p, size_type pos = npos) const { return __last(p, __len(p), pos, true); }
  size_type find_last_of(C c, size_type pos = npos) const { return rfind(c, pos); }
  size_type find_first_not_of(const basic_string& o, size_type pos = 0) const { return __first(o.data(), o.size(), pos, false); }
  size_type find_first_not_of(const C* p, size_type pos, size_type n) const { return __first(p, n, pos, false); }
  size_type find_first_not_of(const C* p, size_type pos = 0) const { return __first(p, __len(p), pos, false); }
  size_type find_first_not_of(C c, size_type pos = 0) const { return __first(&c, 1, pos, false); }
  size_type find_last_not_of(const basic_string& o, size_type pos = npos) const { return __last(o.data(), o.size(), pos, false); }
  size_type find_last_not_of(const C* p, size_type pos, size_type n) const { return __last(p, n, pos, false); }
  size_type find_last_not_of(const C* p, size_type pos = npos) const { return __last(p, __len(p), pos, false); }
  size_type find_last_not_of(C c, size_type pos = npos) const { return __last(&c, 1, pos, false); }
  int compare(const C* p) const { return compare(basic_string(p)); }
  int compare(size_type pos, size_type n, const C* p) const { return compare(pos, n, basic_string(p)); }
  int compare(size_type pos, size_type n, const C* p, size_type n2) const { return compare(pos, n, basic_string(p, n2)); }
  int compare(size_type pos, size_type n, const basic_string& o, size_type pos2, size_type n2 = npos) const {
    __pos(pos, "basic_string::compare: __pos (which is %lu) > this->size() (which is %lu)");
    o.__pos(pos2, "basic_string::compare: __pos (which is %lu) > this->size() (which is %lu)");
    return substr(pos, n).compare(o.substr(pos2, n2));
  }
  bool starts_with(C c) const { return !empty() && Tr::eq(d[0], c); }
  bool ends_with(C c) const { return !empty() && Tr::eq(d[size() - 1], c); }
  bool starts_with(const C* p) const { return starts_with(basic_string(p)); }
  bool ends_with(const C* p) const { return ends_with(basic_string(p)); }
  template <class Ch> requires is_same_v<Ch, C> friend basic_string operator+(Ch c, const basic_string& b) { return basic_string(1, c).append(b); }
  friend unsigned long __ftl_hash(const basic_string& s) requires is_same_v<Tr, char_traits<C>> {
    return __ftl_hash_bytes(reinterpret_cast<const char*>(s.data()), static_cast<long>(s.size() * sizeof(C)));
  }
};
using u16string = basic_string<char16_t>;
using u32string = basic_string<char32_t>;
using u8string = basic_string<char8_t>;
using wstring = basic_string<wchar_t>;
template <class C> basic_string(const C*) -> basic_string<C>;
template <class C> basic_string(const C*, unsigned long) -> basic_string<C>;
template <class C> requires(!is_pointer_v<C> && !__ftl_alloc_like<C>) basic_string(unsigned long, C) -> basic_string<C>;
template <class It> requires(!is_arithmetic_v<It>) basic_string(It, It) -> basic_string<remove_cvref_t<decltype(*declval<It>())>>;
template <class C, class A> requires __ftl_alloc_like<A> basic_string(const C*, const A&) -> basic_string<C, char_traits<C>, A>;
template <class C, class A> requires __ftl_alloc_like<A>
basic_string(const C*, unsigned long, const A&) -> basic_string<C, char_traits<C>, A>;
template <class C, class A> requires(!is_pointer_v<C> && __ftl_alloc_like<A>)
basic_string(unsigned long, C, const A&) -> basic_string<C, char_traits<C>, A>;
template <class It, class A> requires(!is_arithmetic_v<It> && __ftl_alloc_like<A>)
basic_string(It, It, const A&) -> basic_string<remove_cvref_t<decltype(*declval<It>())>, char_traits<remove_cvref_t<decltype(*declval<It>())>>, A>;
template <class C> basic_string(initializer_list<C>) -> basic_string<C>;
template <class C, class A> requires __ftl_alloc_like<A>
basic_string(initializer_list<C>, const A&) -> basic_string<C, char_traits<C>, A>;
template <class V> requires is_same_v<V, string_view> basic_string(V) -> basic_string<char>;
template <class V> requires is_same_v<V, string_view> basic_string(V, unsigned long, unsigned long) -> basic_string<char>;
template <class V, class A> requires(is_same_v<V, string_view> && __ftl_alloc_like<A>)
basic_string(V, const A&) -> basic_string<char, char_traits<char>, A>;
template <class V, class A> requires(is_same_v<V, string_view> && __ftl_alloc_like<A>)
basic_string(V, unsigned long, unsigned long, const A&) -> basic_string<char, char_traits<char>, A>;
template <class C, class Tr> basic_string(__ftl_ustring_view<C, Tr>) -> basic_string<C, Tr>;
template <class C, class Tr> basic_string(__ftl_ustring_view<C, Tr>, unsigned long, unsigned long) -> basic_string<C, Tr>;
template <class C, class Tr, class A> requires __ftl_alloc_like<A>
basic_string(__ftl_ustring_view<C, Tr>, const A&) -> basic_string<C, Tr, A>;
template <class C, class Tr, class A> requires __ftl_alloc_like<A>
basic_string(__ftl_ustring_view<C, Tr>, unsigned long, unsigned long, const A&) -> basic_string<C, Tr, A>;
template <class C, class Tr, class A> basic_string(const basic_string<C, Tr, A>&) -> basic_string<C, Tr, A>;
template <class C, class Tr, class A, class A2> requires __ftl_alloc_like<A2>
basic_string(const basic_string<C, Tr, A>&, const A2&) -> basic_string<C, Tr, A>;
template <class C, class Tr, class A> basic_string(const basic_string<C, Tr, A>&, unsigned long) -> basic_string<C, Tr, A>;
template <class C, class Tr, class A> basic_string(const basic_string<C, Tr, A>&, unsigned long, unsigned long) -> basic_string<C, Tr, A>;
template <class C, class Tr, class A, class A2> requires __ftl_alloc_like<A2>
basic_string(const basic_string<C, Tr, A>&, unsigned long, const A2&) -> basic_string<C, Tr, A>;
template <class C, class Tr, class A, class A2> requires __ftl_alloc_like<A2>
basic_string(const basic_string<C, Tr, A>&, unsigned long, unsigned long, const A2&) -> basic_string<C, Tr, A>;
//@section string
template <class R> basic_string(from_range_t, R&&) -> basic_string<__ftl_rv_t<R>>;
template <class R, class A> requires __ftl_alloc_like<A> basic_string(from_range_t, R&&, A) -> basic_string<__ftl_rv_t<R>, char_traits<__ftl_rv_t<R>>, A>;
//@section *
template <class T, class S> unsigned long __ftl_copy_ascii(T& r, const S* p, unsigned long n) {
  unsigned long k = 0;
  while (k < n && (unsigned)p[k] < 0x80) ++k;
  r.resize(k);
  auto* d = r.data();
  for (unsigned long i = 0; i < k; ++i) d[i] = (typename T::value_type)p[i];
  return k;
}
template <class C> string __ftl_wnarrow(const C* p, unsigned long n) {
  string r;
  r.reserve(n);
  for (unsigned long i = __ftl_copy_ascii(r, p, n); i < n; ++i) {
    unsigned long c = sizeof(C) == 1 ? (unsigned long)(unsigned char)p[i] : (unsigned long)(unsigned)p[i];
    if (sizeof(C) == 2 && c >= 0xD800 && c < 0xDC00 && i + 1 < n && ((unsigned)p[i + 1] & 0xFC00) == 0xDC00)
      c = 0x10000 + ((c - 0xD800) << 10) + ((unsigned long)(unsigned)p[++i] - 0xDC00);
    if (sizeof(C) == 1 || c < 0x80) {
      r += (char)c;
    } else if (c < 0x800) {
      r += (char)(0xC0 | (c >> 6));
      r += (char)(0x80 | (c & 63));
    } else if (c < 0x10000) {
      r += (char)(0xE0 | (c >> 12));
      r += (char)(0x80 | ((c >> 6) & 63));
      r += (char)(0x80 | (c & 63));
    } else {
      r += (char)(0xF0 | (c >> 18));
      r += (char)(0x80 | ((c >> 12) & 63));
      r += (char)(0x80 | ((c >> 6) & 63));
      r += (char)(0x80 | (c & 63));
    }
  }
  return r;
}
template <class C> basic_string<C> __ftl_widen(const char* p, unsigned long n) {
  basic_string<C> r;
  r.reserve(n);
  for (unsigned long k = __ftl_copy_ascii(r, p, n); k < n;) {
    unsigned b = (unsigned char)p[k++];
    unsigned long v = b;
    int more = sizeof(C) == 1 ? 0 : b >= 0xf0 ? 3 : b >= 0xe0 ? 2 : b >= 0xc0 ? 1 : 0;
    if (more) v = b & (0x3f >> more);
    for (int m = 0; m < more && k < n; ++m) v = (v << 6) | ((unsigned char)p[k++] & 0x3f);
    if (sizeof(C) == 2 && v >= 0x10000) {
      r.push_back((C)(0xD800 + ((v - 0x10000) >> 10)));
      r.push_back((C)(0xDC00 + (v & 0x3FF)));
    } else {
      r.push_back((C)v);
    }
  }
  return r;
}
template <class T> requires is_arithmetic_v<T> basic_string<wchar_t> to_wstring(T v) {
  string s = to_string(v);
  return __ftl_widen<wchar_t>(s.data(), s.size());
}
inline string __ftl_wnum(const basic_string<wchar_t>& s, int base) {
  unsigned long i = 0, n = s.size();
  const wchar_t* p = s.data();
  while (i < n && (p[i] == L' ' || (p[i] >= L'\t' && p[i] <= L'\r'))) ++i;
  if (i < n && (p[i] == L'+' || p[i] == L'-')) ++i;
  for (unsigned long from = i; i < n; ++i) {
    int c = (int)p[i], v = c >= '0' && c <= '9' ? c - '0' : (c | 32) >= 'a' && (c | 32) <= 'z' ? (c | 32) - 'a' + 10 : 99;
    if (v >= (base ? base : 16) && (i != from + 1 || v == 99)) break;
  }
  return __ftl_wnarrow(p, i);
}
inline string __ftl_wflt(const basic_string<wchar_t>& s) {
  unsigned long i = 0, n = s.size();
  const wchar_t* p = s.data();
  while (i < n && (p[i] == L' ' || (p[i] >= L'\t' && p[i] <= L'\r'))) ++i;
  bool any = false;
  for (unsigned long from = i; i < n; ++i) {
    int c = (int)p[i];
    if ((c >= '0' && c <= '9') || c == '.' || c == '+' || c == '-') continue;
    any |= c == '(';
    if (c <= 0 || c > 127) break;
    if (!any && i >= from + 9 && ((c | 32) < 'a' || (c | 32) > 'f') && (c | 32) != 'p') break;
  }
  return __ftl_wnarrow(p, i);
}
inline int stoi(const basic_string<wchar_t>& s, unsigned long* idx = nullptr, int base = 10) {
  return stoi(__ftl_wnum(s, base), idx, base);
}
inline long stol(const basic_string<wchar_t>& s, unsigned long* idx = nullptr, int base = 10) {
  return stol(__ftl_wnum(s, base), idx, base);
}
inline long long stoll(const basic_string<wchar_t>& s, unsigned long* idx = nullptr, int base = 10) {
  return stoll(__ftl_wnum(s, base), idx, base);
}
inline unsigned long stoul(const basic_string<wchar_t>& s, unsigned long* idx = nullptr, int base = 10) {
  return stoul(__ftl_wnum(s, base), idx, base);
}
inline unsigned long long stoull(const basic_string<wchar_t>& s, unsigned long* idx = nullptr, int base = 10) {
  return stoull(__ftl_wnum(s, base), idx, base);
}
inline double stod(const basic_string<wchar_t>& s, unsigned long* idx = nullptr) {
  return stod(__ftl_wflt(s), idx);
}
inline float stof(const basic_string<wchar_t>& s, unsigned long* idx = nullptr) {
  return stof(__ftl_wflt(s), idx);
}
inline long double stold(const basic_string<wchar_t>& s, unsigned long* idx = nullptr) {
  return stold(__ftl_wflt(s), idx);
}
template <class C, class Tr = char_traits<C>> class __ftl_ustring_view {
  const C* p_ = nullptr;
  unsigned long n_ = 0;

 public:
  using value_type = C;
  using traits_type = Tr;
  using size_type = unsigned long;
  using pointer = C*;
  using const_pointer = const C*;
  using reference = C&;
  using const_reference = const C&;
  using difference_type = long;
  using iterator = const C*;
  using const_iterator = const C*;
  using reverse_iterator = __ftl_rev<const C>;
  using const_reverse_iterator = __ftl_rev<const C>;
  using __ftl_borrows = void;
  static const size_type npos = (size_type)-1;
  constexpr __ftl_ustring_view() noexcept {}
  constexpr __ftl_ustring_view(const C* p, size_type n) : p_(p), n_(n) {}
  constexpr __ftl_ustring_view(const C* p) : p_(p), n_(Tr::length(p)) {}
  __ftl_ustring_view(decltype(nullptr)) = delete;
  template <class It, class End> requires __ftl_sv_iter<It, End, C>
  constexpr __ftl_ustring_view(It f, End l) : p_(to_address(f)), n_(l - f) {}
  template <class R> requires __ftl_sv_from_range<R, C, __ftl_ustring_view, basic_string<C, Tr>>
  constexpr explicit __ftl_ustring_view(R&& r) : p_(__ftl_sv_rdata(r)), n_(__ftl_sv_rsize(r)) {}
  template <class A> __ftl_ustring_view(const basic_string<C, Tr, A>& s) noexcept : p_(s.data()), n_(s.size()) {}
  constexpr size_type size() const { return n_; }
  constexpr size_type length() const { return n_; }
  constexpr bool empty() const { return n_ == 0; }
  constexpr const C* data() const { return p_; }
  constexpr const C* begin() const { return p_; }
  __ftl_rev<const C> rbegin() const { return __ftl_make_rev(p_ + n_); }
  __ftl_rev<const C> rend() const { return __ftl_make_rev(p_); }
  __ftl_rev<const C> crbegin() const { return __ftl_make_rev(p_ + n_); }
  __ftl_rev<const C> crend() const { return __ftl_make_rev(p_); }
  constexpr const C* end() const { return p_ + n_; }
  constexpr const C& operator[](size_type i) const { return p_[i]; }
  constexpr const C& front() const { return p_[0]; }
  constexpr const C& back() const { return p_[n_ - 1]; }
  constexpr void remove_prefix(size_type k) { p_ += k, n_ -= k; }
  constexpr void remove_suffix(size_type k) { n_ -= k; }
  constexpr __ftl_ustring_view substr(size_type pos = 0, size_type k = npos) const {
    if (pos > n_) __ftl_sv_range("basic_string_view::substr: __pos (which is %lu) > __size (which is %lu)", pos, n_);
    return __ftl_ustring_view(p_ + pos, k < n_ - pos ? k : n_ - pos);
  }
  constexpr int compare(__ftl_ustring_view o) const {
    size_type k = n_ < o.n_ ? n_ : o.n_;
    if (int r = Tr::compare(p_, o.p_, k)) return r;
    return __ftl_len_cmp(n_, o.n_);
  }
  constexpr bool starts_with(__ftl_ustring_view o) const { return o.n_ <= n_ && Tr::compare(p_, o.p_, o.n_) == 0; }
  constexpr bool ends_with(__ftl_ustring_view o) const {
    return o.n_ <= n_ && Tr::compare(p_ + n_ - o.n_, o.p_, o.n_) == 0;
  }
  constexpr bool starts_with(C c) const { return n_ && Tr::eq(p_[0], c); }
  constexpr bool ends_with(C c) const { return n_ && Tr::eq(p_[n_ - 1], c); }
  constexpr bool starts_with(const C* p) const { return starts_with(__ftl_ustring_view(p)); }
  constexpr bool ends_with(const C* p) const { return ends_with(__ftl_ustring_view(p)); }
  constexpr bool contains(__ftl_ustring_view o) const { return find(o) != npos; }
  constexpr bool contains(C c) const { return find(c) != npos; }
  constexpr bool contains(const C* p) const { return find(__ftl_ustring_view(p)) != npos; }
  constexpr const C& at(size_type i) const {
    if (i >= n_) __ftl_sv_range("basic_string_view::at: __pos (which is %lu) >= this->size() (which is %lu)", i, n_);
    return p_[i];
  }
  constexpr const C* cbegin() const { return p_; }
  constexpr const C* cend() const { return p_ + n_; }
  constexpr size_type max_size() const { return ((size_type)-1 - 16) / sizeof(C) / 4; }
  constexpr void swap(__ftl_ustring_view& o) {
    __ftl_ustring_view t = *this;
    *this = o, o = t;
  }
  constexpr size_type copy(C* d, size_type k, size_type pos = 0) const {
    if (pos > n_) __ftl_sv_range("basic_string_view::copy: __pos (which is %lu) > __size (which is %lu)", pos, n_);
    if (k > n_ - pos) k = n_ - pos;
    Tr::copy(d, p_ + pos, k);
    return k;
  }
  constexpr int compare(size_type pos, size_type k, __ftl_ustring_view o) const { return substr(pos, k).compare(o); }
  constexpr int compare(size_type pos, size_type k, __ftl_ustring_view o, size_type pos2, size_type k2) const {
    return substr(pos, k).compare(o.substr(pos2, k2));
  }
  constexpr int compare(const C* p) const { return compare(__ftl_ustring_view(p)); }
  constexpr int compare(size_type pos, size_type k, const C* p) const { return substr(pos, k).compare(__ftl_ustring_view(p)); }
  constexpr int compare(size_type pos, size_type k, const C* p, size_type k2) const {
    return substr(pos, k).compare(__ftl_ustring_view(p, k2));
  }
  constexpr size_type find(const C* p, size_type pos, size_type k) const { return find(__ftl_ustring_view(p, k), pos); }
  constexpr size_type find(const C* p, size_type pos = 0) const { return find(__ftl_ustring_view(p), pos); }
  constexpr size_type rfind(C c, size_type pos = npos) const {
    if (!n_) return npos;
    for (size_type i = pos < n_ - 1 ? pos : n_ - 1;; --i) {
      if (Tr::eq(p_[i], c)) return i;
      if (!i) return npos;
    }
  }
  constexpr size_type rfind(__ftl_ustring_view o, size_type pos = npos) const {
    if (o.n_ > n_) return npos;
    for (size_type i = pos < n_ - o.n_ ? pos : n_ - o.n_;; --i) {
      if (Tr::compare(p_ + i, o.p_, o.n_) == 0) return i;
      if (!i) return npos;
    }
  }
  constexpr size_type rfind(const C* p, size_type pos = npos) const { return rfind(__ftl_ustring_view(p), pos); }
  constexpr size_type rfind(const C* p, size_type pos, size_type k) const { return rfind(__ftl_ustring_view(p, k), pos); }
  constexpr size_type __scan(__ftl_ustring_view set, size_type pos, bool in, bool back) const {
    if (!n_) return npos;
    if (!back) {
      for (size_type i = pos; i < n_; ++i)
        if ((Tr::find(set.p_, set.n_, p_[i]) != nullptr) == in) return i;
      return npos;
    }
    for (size_type i = pos < n_ - 1 ? pos : n_ - 1;; --i) {
      if ((Tr::find(set.p_, set.n_, p_[i]) != nullptr) == in) return i;
      if (!i) return npos;
    }
  }
  constexpr size_type find_first_of(__ftl_ustring_view s, size_type pos = 0) const { return __scan(s, pos, true, false); }
  constexpr size_type find_last_of(__ftl_ustring_view s, size_type pos = npos) const { return __scan(s, pos, true, true); }
  constexpr size_type find_first_not_of(__ftl_ustring_view s, size_type pos = 0) const {
    return __scan(s, pos, false, false);
  }
  constexpr size_type find_last_not_of(__ftl_ustring_view s, size_type pos = npos) const {
    return __scan(s, pos, false, true);
  }
  constexpr size_type find_first_of(const C* p, size_type pos, size_type k) const { return __scan({p, k}, pos, true, false); }
  constexpr size_type find_last_of(const C* p, size_type pos, size_type k) const { return __scan({p, k}, pos, true, true); }
  constexpr size_type find_first_not_of(const C* p, size_type pos, size_type k) const { return __scan({p, k}, pos, false, false); }
  constexpr size_type find_last_not_of(const C* p, size_type pos, size_type k) const { return __scan({p, k}, pos, false, true); }
  constexpr size_type find_first_of(C c, size_type pos = 0) const { return __scan(__ftl_ustring_view(&c, 1), pos, true, false); }
  constexpr size_type find_last_of(C c, size_type pos = npos) const { return __scan(__ftl_ustring_view(&c, 1), pos, true, true); }
  constexpr size_type find_first_not_of(C c, size_type pos = 0) const {
    return __scan(__ftl_ustring_view(&c, 1), pos, false, false);
  }
  constexpr size_type find_last_not_of(C c, size_type pos = npos) const {
    return __scan(__ftl_ustring_view(&c, 1), pos, false, true);
  }
  constexpr size_type find(C c, size_type pos = 0) const noexcept {
    if (pos >= n_) return npos;
    const C* r = Tr::find(p_ + pos, n_ - pos, c);
    return r ? (size_type)(r - p_) : npos;
  }
  constexpr size_type find(__ftl_ustring_view o, size_type pos = 0) const {
    if (o.n_ == 0) return pos <= n_ ? pos : npos;
    for (size_type i = pos; o.n_ <= n_ && i <= n_ - o.n_; ++i) {
      const C* r = Tr::find(p_ + i, n_ - o.n_ + 1 - i, o.p_[0]);
      if (!r) return npos;
      i = (size_type)(r - p_);
      if (Tr::compare(r + 1, o.p_ + 1, o.n_ - 1) == 0) return i;
    }
    return npos;
  }
  friend constexpr bool operator==(__ftl_ustring_view a, __ftl_ustring_view b) {
    return a.n_ == b.n_ && a.compare(b) == 0;
  }
  friend constexpr bool operator!=(__ftl_ustring_view a, __ftl_ustring_view b) { return !(a == b); }
  friend unsigned long __ftl_hash(__ftl_ustring_view v) requires is_same_v<Tr, char_traits<C>> {
    return __ftl_hash_bytes(reinterpret_cast<const char*>(v.p_), static_cast<long>(v.n_ * sizeof(C)));
  }
  friend constexpr bool operator<(__ftl_ustring_view a, __ftl_ustring_view b) { return a.compare(b) < 0; }
  friend constexpr bool operator>(__ftl_ustring_view a, __ftl_ustring_view b) { return a.compare(b) > 0; }
  friend constexpr bool operator<=(__ftl_ustring_view a, __ftl_ustring_view b) { return a.compare(b) <= 0; }
  friend constexpr bool operator>=(__ftl_ustring_view a, __ftl_ustring_view b) { return a.compare(b) >= 0; }
  friend constexpr auto operator<=>(__ftl_ustring_view a, __ftl_ustring_view b) { return __ftl_str_order<Tr>(a.compare(b)); }
  template <class A> friend bool operator==(const basic_string<C, Tr, A>& a, __ftl_ustring_view b) {
    return __ftl_ustring_view(a) == b;
  }
  template <class A> friend auto operator<=>(const basic_string<C, Tr, A>& a, __ftl_ustring_view b) { return __ftl_ustring_view(a) <=> b; }
};
template <class It, class End> requires(contiguous_iterator<It> && sized_sentinel_for<End, It>)
__ftl_ustring_view(It, End) -> __ftl_ustring_view<iter_value_t<It>>;
template <class R> requires contiguous_iterator<decltype(begin(declval<R&>()))>
__ftl_ustring_view(R&&) -> __ftl_ustring_view<iter_value_t<decltype(begin(declval<R&>()))>>;
using u16string_view = __ftl_ustring_view<char16_t>;
using u32string_view = __ftl_ustring_view<char32_t>;
using u8string_view = __ftl_ustring_view<char8_t>;
using wstring_view = __ftl_ustring_view<wchar_t>;
template <class C> requires(!is_same_v<C, char>)
constexpr __ftl_ustring_view<C> operator""sv(const C* s, unsigned long n) { return __ftl_ustring_view<C>(s, n); }
template <class C> requires(!is_same_v<C, char>)
basic_string<C> operator""s(const C* s, unsigned long n) { return basic_string<C>(s, n); }
