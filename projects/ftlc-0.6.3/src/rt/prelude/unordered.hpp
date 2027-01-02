// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

//@cuda
//@section unordered_map unordered_set functional thread optional string_view string filesystem experimental/propagate_const bitset typeindex vector memory variant system_error coroutine chrono fstream iostream iterator random sstream
//@else
//@section unordered_map unordered_set functional thread optional string_view string filesystem experimental/propagate_const bitset typeindex vector memory variant system_error coroutine
//@end-cuda
template <class T> requires(is_integral_v<T> || is_enum_v<T> || is_same_v<T, __int128> || is_same_v<T, unsigned __int128>)
unsigned long __ftl_hash(T v) { return (unsigned long)v; }
template <class T> unsigned long __ftl_hash(T* p) { return (unsigned long)p; }
template <class T> requires is_null_pointer_v<T> unsigned long __ftl_hash(T) noexcept { return 0; }
unsigned long __ftl_hash_bytes(const char* p, long len) {
  unsigned long mul = (0xc6a4a793UL << 32) + 0x5bd1e995UL;
  unsigned long h = 0xc70f6907UL ^ ((unsigned long)len * mul);
  long aligned = len & ~7L;
  for (long i = 0; i < aligned; i += 8) {
    unsigned long d;
    memcpy(&d, p + i, 8);
    d = d * mul;
    d = (d ^ (d >> 47)) * mul;
    h ^= d;
    h *= mul;
  }
  if (long r = len & 7) {
    const char* q = p + aligned;
    unsigned long d;
    if (len >= 8) {
      memcpy(&d, p + len - 8, 8);
      d >>= 64 - 8 * r;
    } else if (r >= 4) {
      unsigned lo, hi;
      memcpy(&lo, q, 4);
      memcpy(&hi, q + r - 4, 4);
      d = lo | (unsigned long)hi << (8 * (r - 4));
    } else if (r >= 2) {
      unsigned short lo, hi;
      memcpy(&lo, q, 2);
      memcpy(&hi, q + r - 2, 2);
      d = lo | (unsigned long)hi << (8 * (r - 2));
    } else {
      d = (unsigned char)q[0];
    }
    h ^= d;
    h *= mul;
  }
  h = (h ^ (h >> 47)) * mul;
  return h ^ (h >> 47);
}
#ifdef __FTL_STRICT_STD
template <class T> requires is_same_v<T, string>
unsigned long __ftl_hash(const T& s) { return __ftl_hash_bytes(s.data(), s.size()); }
#else
template <class T> requires is_same_v<T, string>
unsigned long __ftl_hash(const T& s) { return __ftl_str_hash((__ftl_string*)(void*)&s); }
#endif
template <class T> requires(is_same_v<T, bool>) unsigned long __ftl_hash(const vector<T>& v) {
  return __ftl_hash_bytes((const char*)v.data(), (long)v.size());
}
template <class T> requires(is_floating_point_v<T> && !is_same_v<T, long double>)
unsigned long __ftl_hash(T v) {
  if (v == 0) return 0;
  return __ftl_hash_bytes((const char*)&v, sizeof(T));
}
template <class T> requires is_same_v<T, long double> unsigned long __ftl_hash(T v) {
  constexpr bool x87 = sizeof(T) == 16 && (T)1 + (T)0x1p-64L == (T)1;
  constexpr long used = x87 ? 10 : (long)sizeof(T);
  if (v == 0) v = 0;
  char b[sizeof(T)];
  memcpy(b, &v, sizeof(T));
  return __ftl_hash_bytes(b, used);
}
template <class T = void>
struct hash {
  hash() = delete;
  hash(const hash&) = delete;
  hash& operator=(const hash&) = delete;
};
template <class T> requires(is_same_v<T, remove_cvref_t<T>> && !is_array_v<T> && requires(const T& v) { __ftl_hash(v); })
struct hash<T> {
  using __ftl_primary = T;
  unsigned long operator()(const T& v) const noexcept(noexcept(__ftl_hash(v))) { return __ftl_hash(v); }
};
//@section unordered_map unordered_set

__attribute__((noinline)) inline void* __ftl_buckets(unsigned long cnt, void (*undo)(void*), void* arg) {
  void* p = malloc(cnt * sizeof(void*));
  if (!p) {
    if (undo) undo(arg);
    throw bad_alloc();
  }
  return __builtin_memset(p, 0, cnt * sizeof(void*));
}
template <class K, class H> constexpr bool __ftl_hcache =
    !(is_same_v<H, hash<K>> && (is_integral_v<K> || ((is_enum_v<K> || is_pointer_v<K>)
                                                    && requires(const H& h, const K& k) { { h(k) } noexcept; })));
constexpr unsigned long __ftl_hash_mul = 0x9d0c6a52c20bd06fUL;
template <class K, class V, bool C>
struct __ftl_cnode {
  pair<K, V> kv;
  __ftl_cnode* bn;
  unsigned long code;
  __ftl_cnode* next;
  __ftl_cnode* prev;
};
template <class K, class V>
struct __ftl_cnode<K, V, false> {
  pair<K, V> kv;
  __ftl_cnode* bn;
  __ftl_cnode* next;
  __ftl_cnode* prev;
};
template <class K, class V, class H = hash<K>, class E = equal_to<K>, bool M = false, bool IB = true>
struct __ftl_otable : __ftl_value_maker<__ftl_otable<K, V, H, E, M, IB>, __ftl_cnode<K, V, __ftl_hcache<K, H>>, V> {
  using __ftl_lazy_members = void;
  using __ftl_relocatable = void;
  __ftl_no_unique_address H __h{};
  __ftl_no_unique_address E __e{};
  __ftl_otable() {}
  __ftl_otable(const H& h, const E& e) : __h(h), __e(e) {}
  static constexpr bool __plain_eq = is_same_v<E, equal_to<K>> && requires { typename E::__ftl_primary; };
  bool __eq(const K& a, const K& b) const {
    if constexpr (__plain_eq) return a == b;
    else return __e(a, b);
  }
  static constexpr bool cache = __ftl_hcache<K, H>;
  typedef __ftl_cnode<K, V, __ftl_hcache<K, H>> Node;
  Node** b = nullptr;
  unsigned long nb = 2;
  int sh = 63;
  int ls = 0;
  long n = 0;
  Node* head = nullptr;
  Node* tail = nullptr;
  __ftl_no_unique_address conditional_t<IB, Node* [2], __ftl_none> ib = {};
  unsigned long code(const K& k) const { return __h(k) * __ftl_hash_mul; }
  unsigned long codeOf(const Node* p) const {
    if constexpr (cache) return p->code;
    else return code(p->kv.first);
  }
  static constexpr long tiny = 4;
  Node* const* bk() const {
    if constexpr (IB) return nb == 2 ? ib : b;
    else {
      static Node* const none[2] = {};
      return nb == 2 ? none : b;
    }
  }
  Node* findCode(const K& k, unsigned long c) const {
    for (Node* p = bk()[c >> sh]; p; p = p->bn) {
      if constexpr (cache) {
        if (p->code == c && __eq(p->kv.first, k)) return p;
      } else {
        if (__eq(p->kv.first, k)) return p;
      }
    }
    return nullptr;
  }
  Node* find(const K& k) const { return findCode(k, code(k)); }
  unsigned long codeFrom(const Node* p) const {
    if constexpr (cache && is_empty_v<H>) return p->code;
    else return code(p->kv.first);
  }
  template <class Q> Node* findT(const Q& q) const {
    unsigned long c = __h(q) * __ftl_hash_mul;
    Node* p = bk()[c >> sh];
    for (; p; p = p->bn) {
      if constexpr (cache) {
        if (p->code == c && __e(p->kv.first, q)) break;
      } else {
        if (__e(p->kv.first, q)) break;
      }
    }
    return p;
  }
  Node* findChars(const char* p, long len) const {
#ifdef __FTL_STRICT_STD
    unsigned long c = __ftl_hash_bytes(p, len) * __ftl_hash_mul;
#else
    unsigned long c = __ftl_hash_str(p, len) * __ftl_hash_mul;
#endif
    for (Node* q = bk()[c >> sh]; q; q = q->bn)
      if (q->code == c && __ftl_str_eq_raw((__ftl_string*)(void*)&q->kv.first, p, len)) return q;
    return nullptr;
  }
  template <class Q>
  static constexpr bool __chars_probe = is_same_v<K, string> && is_same_v<H, hash<string>>
      && is_same_v<E, equal_to<string>>
      && (is_same_v<Q, const char*> || is_same_v<Q, char*> || is_same_v<Q, string_view>
          || (is_array_v<Q> && is_same_v<remove_cv_t<remove_extent_t<Q>>, char> && extent_v<Q> > 23));
  template <class Q> static long __probe_chars(const Q& q, const char*& p) {
    if constexpr (is_same_v<Q, string_view>) return p = q.data(), (long)q.size();
    else return p = q, (long)strlen(q);
  }
  template <class Q> Node* __findq(const Q& q) const {
    if constexpr (requires { typename H::is_transparent; typename E::is_transparent; } && !is_same_v<Q, K>) {
      return findT(q);
    } else if constexpr (__chars_probe<Q>) {
      const char* p;
      long len = __probe_chars(q, p);
      if (len > 22) return findChars(p, len);
      return find(K(p, (unsigned long)len));
    } else {
      return find(K(q));
    }
  }
  void place(Node* p, unsigned long c) {
    Node** q = (Node**)bk() + (c >> sh);
    p->bn = *q;
    *q = p;
  }
  void unplace(Node* p, unsigned long c) {
    Node** q = (Node**)bk() + (c >> sh);
    while (*q != p) q = &(*q)->bn;
    *q = p->bn;
  }
  void reindex(unsigned long cnt) {
    Node** fresh = (Node**)__ftl_buckets(cnt, nullptr, nullptr);
    if (nb != 2) ::free(b);
    b = fresh;
    nb = cnt;
    sh = 64 - __builtin_ctzl(cnt);
    for (Node* p = tail; p; p = p->prev) place(p, codeOf(p));
  }
  void __cap(unsigned long cnt, int s) const {
    if (cnt > (1UL << 40) >> s) throw bad_alloc();
  }
  void reserve(unsigned long cnt) {
    __cap(cnt, ls);
    cnt <<= ls;
    if (cnt > (nb == 2 ? (unsigned long)(ls ? 0 : tiny) : nb)) reindex(16UL << (cnt > 16 ? 60 - __builtin_clzl(cnt - 1) : 0));
  }
  void grow() {
    if (nb == 2 ? n >= tiny || ls : (unsigned long)n << ls >= nb) reindex(nb == 2 ? 16 : nb * 2);
  }
  template <bool mv> Node* newKey(const K& k) {
    static_assert(!mv || is_move_constructible_v<K>, "this moves the key into the container, and the key type cannot be moved");
    Node* nd = (Node*)__ftl_node_make<Node>();
    __ftl_node_key<mv>(nd, __ftl_node_bytes<Node>, (void*)&nd->kv.first, k);
    return nd;
  }
  template <bool S, class... A> Node* make_node(A&&... a) {
    Node* nd = (Node*)__ftl_node_make<Node>();
    __ftl_node_guard sg{(char*)nd, __ftl_node_bytes<Node>};
    if constexpr (S) new ((void*)&nd->kv.first) K(static_cast<A&&>(a)...);
    else new ((void*)&nd->kv) __ftl_kv_of<K, V, A&&...>(static_cast<A&&>(a)...);
    sg.p = nullptr;
    return nd;
  }
  static void drop_made(void* p) { drop_node((Node*)p); }
  static void drop_node(Node* p) {
    p->kv.~pair();
    __ftl_node_free((char*)p, __ftl_node_bytes<Node>);
  }
  Node* __near(Node* f, Node* hint, const K& k) const {
    if constexpr (M) return f && hint && __eq(hint->kv.first, k) ? hint : nullptr;
    else return nullptr;
  }
  template <bool mv = false> Node* insert(const K& k, bool multi = false, Node* hint = nullptr) {
    unsigned long c = code(k);
    Node* f = findCode(k, c);
    if (f && !multi) return f;
    hint = __near(f, hint, k);
    grow();
    Node* nd = newKey<mv>(k);
    attach(nd, c, f, hint);
    return nd;
  }
  Node* insertNode(Node* nd, bool multi, Node* hint = nullptr) {
    unsigned long c = code(nd->kv.first);
    Node* f = findCode(nd->kv.first, c);
    if (f && !multi) return f;
    hint = __near(f, hint, nd->kv.first);
    grow();
    attach(nd, c, f, hint);
    return nd;
  }
  Node* insertMade(Node* nd, bool multi) {
    if constexpr (__plain_eq && requires(const H& h, const K& k) {
                    { h(k) } noexcept;
                    { k == k } noexcept;
                  }) {
      unsigned long c = code(nd->kv.first);
      Node* f = findCode(nd->kv.first, c);
      if (f && !multi) return f;
      insertMadeAt(nd, c, f);
      return nd;
    } else {
      unsigned long c;
      Node* f;
      try {
        c = code(nd->kv.first);
        f = findCode(nd->kv.first, c);
        if (!f || multi) grow();
      } catch (...) {
        drop_node(nd);
        throw;
      }
      if (f && !multi) return f;
      attach(nd, c, f, nullptr);
      return nd;
    }
  }
  void insertMadeAt(Node* nd, unsigned long c, Node* f) {
    if constexpr (__builtin_ftl_exceptions()) {
      if (nb == 2 ? n >= tiny || ls : (unsigned long)n << ls >= nb) {
        unsigned long cnt = nb == 2 ? 16 : nb * 2;
        Node** fresh = (Node**)__ftl_buckets(cnt, drop_made, nd);
        if (nb != 2) ::free(b);
        b = fresh;
        nb = cnt;
        sh = 64 - __builtin_ctzl(cnt);
        for (Node* p = tail; p; p = p->prev) place(p, codeOf(p));
      }
    } else {
      grow();
    }
    attach(nd, c, f, nullptr);
  }
  void insertNodeAt(Node* nd, unsigned long c, Node* f, Node* hint = nullptr) {
    grow();
    attach(nd, c, f, hint);
  }
  void attach(Node* nd, unsigned long c, Node* f, Node* hint) {
    if constexpr (cache) nd->code = c;
    if constexpr (M) {
      if (f) return linkBefore(nd, c, hint ? hint->next : f, hint != nullptr);
    }
    nd->next = nullptr;
    nd->prev = tail;
    if (tail) tail->next = nd;
    else head = nd;
    tail = nd;
    place(nd, c);
    n++;
  }
  void linkBefore(Node* nd, unsigned long c, Node* f, bool same) {
    nd->next = f;
    nd->prev = f ? f->prev : tail;
    (nd->prev ? nd->prev->next : head) = nd;
    (f ? f->prev : tail) = nd;
    if (same) {
      nd->bn = nd->prev->bn;
      nd->prev->bn = nd;
    } else {
      place(nd, c);
    }
    n++;
  }
  void detach(Node* p) {
    if (M && p->prev && p->prev->bn == p) p->prev->bn = p->bn;
    else unplace(p, codeOf(p));
    unlist(p);
  }
  void unlist(Node* p) {
    Node *pv = p->prev, *nx = p->next;
    if (pv) pv->next = nx;
    else head = nx;
    if (nx) nx->prev = pv;
    else tail = pv;
    n--;
  }
  long erase(const K& k, bool multi = false) {
    if constexpr (!M) {
      unsigned long c = code(k);
      for (Node** q = (Node**)bk() + (c >> sh); Node* p = *q; q = &p->bn) {
        if constexpr (cache)
          if (p->code != c) continue;
        if (!__eq(p->kv.first, k)) continue;
        *q = p->bn;
        unlist(p);
        this->freeNode(p);
        return 1;
      }
      return 0;
    }
    Node* p = find(k);
    if (!p) return 0;
    Node* e = multi ? groupEnd(p) : p->next;
    long c = 0;
    while (p != e) {
      Node* nx = p->next;
      this->erase_node(p);
      c++;
      p = nx;
    }
    return c;
  }
  Node* groupEnd(Node* p) const {
    Node* e = p->next;
    while (e && __eq(e->kv.first, p->kv.first)) e = e->next;
    return e;
  }
  Node* first() const { return head; }
  void freeNodes() {
    for (Node* p = head; p;) {
      Node* nx = p->next;
      if constexpr (!(is_trivially_destructible_v<K> && is_trivially_destructible_v<V>)) p->kv.~pair();
      __ftl_node_free((char*)p, __ftl_node_bytes<Node>);
      p = nx;
    }
  }
  void wipe() {
    if constexpr (cache || is_integral_v<K> || requires { requires is_same_v<typename H::__ftl_primary, K>; }) {
      if ((unsigned long)n < nb >> 6) {
        for (Node* p = head; p; p = p->next) b[codeOf(p) >> sh] = nullptr;
        return;
      }
    }
    memset((void*)bk(), 0, nb * sizeof(Node*));
  }
  void clear() {
    if (!n) return;
    wipe();
    freeNodes();
    head = tail = nullptr;
    n = 0;
  }
  struct spares {
    Node* p;
    ~spares() {
      for (Node* nx; p; p = nx) {
        nx = p->next;
        drop_node(p);
      }
    }
  };
  void assign(const __ftl_otable& o) {
    if (this == &o) return;
    clear();
    if (o.n) reserve((unsigned long)o.n);
    for (Node* s = o.head; s; s = s->next) {
      const bool same = M && tail && __eq(tail->kv.first, s->kv.first);
      Node* nd = (Node*)__ftl_node_make<Node>();
      __ftl_node_guard sg{(char*)nd, __ftl_node_bytes<Node>};
      new ((void*)&nd->kv) pair<K, V>(static_cast<const pair<K, V>&>(s->kv));
      sg.p = nullptr;
      unsigned long c = o.codeOf(s);
      if constexpr (M) {
        if constexpr (cache) nd->code = c;
        linkBefore(nd, c, nullptr, same);
      } else {
        attach(nd, c, nullptr, nullptr);
      }
    }
  }
  void assign_reusing(const __ftl_otable& o) {
    if (this == &o) return;
    spares old{head};
    if (n) {
      wipe();
      head = tail = nullptr;
      n = 0;
    }
    if (o.n) reserve((unsigned long)o.n);
    for (Node* s = o.head; s; s = s->next) {
      const bool same = M && tail && __eq(tail->kv.first, s->kv.first);
      Node* nd = old.p;
      if (nd) {
        old.p = nd->next;
        nd->kv.~pair();
      } else {
        nd = (Node*)__ftl_node_make<Node>();
      }
      __ftl_node_guard sg{(char*)nd, __ftl_node_bytes<Node>};
      new ((void*)&nd->kv) pair<K, V>(static_cast<const pair<K, V>&>(s->kv));
      sg.p = nullptr;
      unsigned long c = o.codeOf(s);
      if constexpr (M) {
        if constexpr (cache) nd->code = c;
        linkBefore(nd, c, nullptr, same);
      } else {
        attach(nd, c, nullptr, nullptr);
      }
    }
  }
  ~__ftl_otable() {
    freeNodes();
    if (nb != 2) ::free(b);
  }
  unsigned long bucket_count() const { return nb == 2 ? tiny : nb; }
  unsigned long bucket(const K& k) const { return code(k) >> (nb == 2 ? 62 : sh); }
  Node* skip(Node* p, unsigned long i) const {
    if (nb == 2)
      while (p && codeOf(p) >> 62 != i) p = p->bn;
    return p;
  }
  unsigned long bucket_size(unsigned long i) const {
    unsigned long cnt = 0;
    for (Node* p = localFirst(i); p; p = localNext(p, i)) cnt++;
    return cnt;
  }
  Node* localFirst(unsigned long i) const { return i < bucket_count() ? skip(bk()[nb == 2 ? i >> 1 : i], i) : nullptr; }
  Node* localNext(Node* p, unsigned long i) const { return skip(p->bn, i); }
  void rehash_req(unsigned long cnt) {
    if (nb == 2 && cnt <= tiny && n <= tiny && !ls) return;
    __cap(cnt, 0);
    unsigned long c = 16;
    while (c < cnt || c < (unsigned long)n << ls) c <<= 1;
    if (c != nb) reindex(c);
  }
};

template <class K, class V, class N, bool C = false>
struct __ftl_umap_iter {
  N* p = nullptr;
  using iterator_category = forward_iterator_tag;
  using value_type = pair<const K, V>;
  using difference_type = long;
  using pointer = conditional_t<C, const value_type*, value_type*>;
  using reference = conditional_t<C, const value_type&, value_type&>;
  __ftl_umap_iter() {}
  template <bool C2> requires(C && !C2) __ftl_umap_iter(const __ftl_umap_iter<K, V, N, C2>& o) : p(o.p) {}
  reference operator*() const { return *(value_type*)(void*)&p->kv; }
  pointer operator->() const { return (value_type*)(void*)&p->kv; }
  __ftl_umap_iter& operator++() { p = p->next; return *this; }
  __ftl_umap_iter operator++(int) { __ftl_umap_iter old = *this; p = p->next; return old; }
  template <bool C2> bool operator==(const __ftl_umap_iter<K, V, N, C2>& o) const { return p == o.p; }
  template <bool C2> bool operator!=(const __ftl_umap_iter<K, V, N, C2>& o) const { return p != o.p; }
};
template <class K, class N>
struct __ftl_uset_iter {
  N* p = nullptr;
  using iterator_category = forward_iterator_tag;
  using value_type = K;
  using difference_type = long;
  using pointer = const K*;
  using reference = const K&;
  const K& operator*() const { return p->kv.first; }
  const K* operator->() const { return std::addressof(p->kv.first); }
  __ftl_uset_iter& operator++() { p = p->next; return *this; }
  __ftl_uset_iter operator++(int) { __ftl_uset_iter old = *this; p = p->next; return old; }
  bool operator==(const __ftl_uset_iter& o) const { return p == o.p; }
  bool operator!=(const __ftl_uset_iter& o) const { return p != o.p; }
};
template <class It, class T>
struct __ftl_ulocal_iter {
  using __ftl_lazy_class = void;
  It i;
  const T* t = nullptr;
  unsigned long n = 0;
  using iterator_category = forward_iterator_tag;
  using value_type = typename It::value_type;
  using difference_type = long;
  using pointer = typename It::pointer;
  using reference = typename It::reference;
  __ftl_ulocal_iter() {}
  __ftl_ulocal_iter(It a, const T* b, unsigned long c) : i(a), t(b), n(c) {}
  template <class J> requires(!is_same_v<J, It> && is_convertible_v<J, It>) __ftl_ulocal_iter(const __ftl_ulocal_iter<J, T>& o) : i(o.i), t(o.t), n(o.n) {}
  reference operator*() const { return *i; }
  pointer operator->() const { return i.operator->(); }
  __ftl_ulocal_iter& operator++() {
    i.p = t->localNext(i.p, n);
    return *this;
  }
  __ftl_ulocal_iter operator++(int) {
    __ftl_ulocal_iter o = *this;
    ++*this;
    return o;
  }
  template <class J> bool operator==(const __ftl_ulocal_iter<J, T>& o) const { return i.p == o.i.p; }
  template <class J> bool operator!=(const __ftl_ulocal_iter<J, T>& o) const { return i.p != o.i.p; }
};

template <class It> concept __ftl_uiter = !is_arithmetic_v<It> && requires(It& i) { *i; ++i; };
template <class X, bool C> struct __ftl_gcc_hnode {
  void* n;
  X v;
  unsigned long h;
};
template <class X> struct __ftl_gcc_hnode<X, false> {
  void* n;
  X v;
};
#define __FTL_UASSOC_CTORS(X, ...)                                                                                     \
  typedef H hasher;                                                                                                    \
  typedef E key_equal;                                                                                                 \
  unsigned long bucket_count() const { return this->t.bucket_count(); }                                                \
  unsigned long max_bucket_count() const { return 1UL << 40; }                                                         \
  unsigned long bucket(const K& k) const { return this->t.bucket(k); }                                                 \
  unsigned long bucket_size(unsigned long i) const { return this->t.bucket_size(i); }                                  \
  typedef __ftl_ulocal_iter<iterator, typename B::Core> local_iterator;                                                \
  typedef __ftl_ulocal_iter<const_iterator, typename B::Core> const_local_iterator;                                    \
  float load_factor() const { return float(this->t.n) / float(this->t.bucket_count()); }                               \
  float max_load_factor() const { return this->__mlf; }                                                              \
  void max_load_factor(float f) { \
    this->__mlf = f;                                                                                                 \
    int s = 0;                                                                                                         \
    for (float x = 1.0f; x > f && s < 20; x *= 0.5f) s++;                                                              \
    this->t.ls = s;                                                                                                    \
    if ((unsigned long)this->t.n << s > this->t.nb) this->t.rehash_req(0);                                             \
    else if (s > 4 && this->t.nb == 2) this->t.reserve(1); \
  }                                                                                                                    \
  void reserve(unsigned long n) { this->t.reserve(n); }                                                                \
  void rehash(unsigned long n) { this->t.rehash_req(n); }                                                              \
  H hash_function() const { return this->t.__h; }                                                                      \
  E key_eq() const { return this->t.__e; }                                                                             \
  explicit X(unsigned long n) { this->t.reserve(n); }                                                                  \
  explicit X(unsigned long n, const H& h, const E& e = E()) : B(h, e) { this->t.reserve(n); }                          \
  template <class It> requires __ftl_uiter<It> X(It f, It l, unsigned long n = 0, const H& h = H(), const E& e = E()) : B(h, e) { \
    if (n) this->t.reserve(n);                                                                                         \
    this->__put_range(f, l, !n);                                                                                       \
  }                                                                                                                    \
  template <class R> requires __ftl_compat_range<R, value_type> X(from_range_t, R&& r, unsigned long n = 0, const H& h = H(), const E& e = E()) : B(h, e) {       \
    if (n) this->t.reserve(n);                                                                                         \
    this->__put_range(__ftl_rb(r), __ftl_re(r), !n);                                                                   \
  }                                                                                                                    \
  void insert(initializer_list<__VA_ARGS__> il) {                                                                      \
    for (const __VA_ARGS__& v : il) this->__put_copy(v);                                                               \
  }                                                                                                                    \
  template <class Il> requires(is_same_v<Il, initializer_list<value_type>>) \
  void insert(const Il& il) { this->__put_range(il.begin(), il.end()); }                                               \
  X& operator=(initializer_list<__VA_ARGS__> il) { \
    this->clear();                                                                                                     \
    insert(il);                                                                                                        \
    return *this;                                                                                                      \
  }                                                                                                                    \
  template <class Il> requires(is_same_v<Il, initializer_list<value_type>>) \
  X& operator=(const Il& il) {                                                                                         \
    this->clear();                                                                                                     \
    insert(il);                                                                                                        \
    return *this;                                                                                                      \
  }                                                                                                                    \
  X(initializer_list<__VA_ARGS__> il, unsigned long n = 0, const H& h = H(), const E& e = E()) : B(h, e) {             \
    if (n) this->t.reserve(n);                                                                                         \
    for (const __VA_ARGS__& v : il) this->__put_copy(v);                                                               \
  }                                                                                                                    \
  template <class Il> requires(is_same_v<Il, initializer_list<value_type>> && !is_same_v<value_type, __VA_ARGS__>)     \
  X(const Il& il, unsigned long n, const H& h = H(), const E& e = E()) : X(il.begin(), il.end(), n, h, e) {}           \
  template <class It> void insert(It f, It l) { this->__put_range(f, l, true); }
#define __FTL_USTD_CTORS(X)                                                                                            \
  \
  unsigned long max_size() const {                                                                                     \
    constexpr bool c = !is_same_v<H, hash<K>> || is_same_v<K, string> || is_same_v<K, string_view>                     \
                       || is_same_v<K, long double>;                                                                   \
    return ~0UL / sizeof(__ftl_gcc_hnode<typename B::__ftl_vt, c>);                                                    \
  }                                                                                                                    \
  X() noexcept(is_nothrow_default_constructible_v<H> && is_nothrow_default_constructible_v<E>) {}                      \
  using allocator_type = allocator<value_type>;                                                                        \
  allocator_type get_allocator() const noexcept { return {}; }                                                         \
  explicit X(const allocator_type&) noexcept {}                                                                        \
  X(unsigned long n, const allocator_type&) : X(n) {}                                                                  \
  X(unsigned long n, const H& h, const allocator_type&) : X(n, h) {}                                                   \
  explicit X(unsigned long n, const H& h, const E& e, const allocator_type&) : X(n, h, e) {}                           \
  template <class It> requires __ftl_uiter<It> X(It f, It l, const allocator_type&) : X(f, l) {}                       \
  template <class It> requires __ftl_uiter<It> X(It f, It l, unsigned long n, const allocator_type&) : X(f, l, n) {}   \
  template <class It> requires __ftl_uiter<It> X(It f, It l, unsigned long n, const H& h, const allocator_type&) : X(f, l, n, h) {} \
  template <class It> requires __ftl_uiter<It>                                                                         \
  X(It f, It l, unsigned long n, const H& h, const E& e, const allocator_type&) : X(f, l, n, h, e) {}                  \
  X(initializer_list<value_type> il, const allocator_type&) : X(il.begin(), il.end()) {}                               \
  X(initializer_list<value_type> il, unsigned long n, const allocator_type&) : X(il.begin(), il.end(), n) {}           \
  X(initializer_list<value_type> il, unsigned long n, const H& h, const allocator_type&)                               \
      : X(il.begin(), il.end(), n, h) {}                                                                               \
  X(initializer_list<value_type> il, unsigned long n, const H& h, const E& e, const allocator_type&)                   \
      : X(il.begin(), il.end(), n, h, e) {}                                                                            \
  X(const X& o, const type_identity_t<allocator_type>&) : X(o) {}                                                      \
  X(X&& o, const type_identity_t<allocator_type>&) : X(static_cast<X&&>(o)) {}                                         \
  template <class R> requires __ftl_compat_range<R, value_type> X(from_range_t, R&& r, const allocator_type&) : X(from_range, static_cast<R&&>(r)) {}             \
  template <class R> requires __ftl_compat_range<R, value_type> X(from_range_t, R&& r, unsigned long n, const allocator_type&) : X(from_range, static_cast<R&&>(r), n) {} \
  template <class R> requires __ftl_compat_range<R, value_type>                                                                                                   \
  X(from_range_t, R&& r, unsigned long n, const H& h, const allocator_type&) : X(from_range, static_cast<R&&>(r), n, h) {}\
  template <class R> requires __ftl_compat_range<R, value_type>                                                                                                   \
  X(from_range_t, R&& r, unsigned long n, const H& h, const E& e, const allocator_type&) : X(from_range, static_cast<R&&>(r), n, h, e) {}
#define __FTL_UMAP_API(X)                                                                                              \
  typedef V mapped_type;                                                                                               \
  typedef pair<const K, V> value_type;                                                                                 \
  typedef typename B::iterator iterator;                                                                               \
  typedef typename B::const_iterator const_iterator;                                                                   \
  __FTL_UASSOC_CTORS(X, pair<K, V>)                                                                                    \
  typedef typename B::node_type node_type;                                                                             \
  typename B::insert_return_type insert(node_type&& nh) {                                                              \
    typename B::insert_return_type r = this->__reinsert(nh);                                                           \
    if (!r.inserted) r.node = static_cast<node_type&&>(nh);                                                            \
    return r;                                                                                                          \
  }                                                                                                                    \
  iterator insert(const_iterator, node_type&& nh) { return insert(static_cast<node_type&&>(nh)).position; }            \
  template <class P> X(initializer_list<P> il) {                                                                       \
    for (const P& kv : il) this->__put_copy(pair<K, V>(kv.first, kv.second));                                          \
  }                                                                                                                    \
  pair<iterator, bool> insert(const pair<K, V>& kv) { return this->__put_copy(kv); }                                   \
  pair<iterator, bool> insert(pair<K, V>&& kv) { return this->__put_move(kv); }  \
  \
  template <class Q> requires(is_same_v<remove_cvref_t<Q>, pair<const K, V>>)                                         \
  pair<iterator, bool> insert(Q&& kv) {                                                                                \
    if constexpr (is_same_v<Q, pair<const K, V>>) return this->template __put_move<false>(kv);                         \
    else return this->__put_copy(*(const pair<K, V>*)(const void*)&kv);                                                \
  }                                                                                                                    \
  template <class P> requires __ftl_map_conv_ins<P, K, V> pair<iterator, bool> insert(P&& p) {                         \
    \
    if constexpr (requires { get<1>(static_cast<P&&>(p)); }) return emplace(get<0>(static_cast<P&&>(p)), get<1>(static_cast<P&&>(p))); \
    else {                                                                                                             \
      typename B::insert_return_type r = this->__emplace_node(static_cast<P&&>(p));                                    \
      return pair<iterator, bool>(r.position, r.inserted);                                                             \
    }                                                                                                                  \
  }                                                                                                                    \
  template <class H, class P> requires((__ftl_map_conv_ins<P, K, V> || is_same_v<P, pair<const K, V>>) && is_convertible_v<H, const_iterator>)  \
  iterator insert(H, P&& p) { return insert(static_cast<P&&>(p)).first; } \
  iterator insert(const_iterator, const pair<K, V>& kv) { return this->__put_copy(kv).first; }                         \
  iterator insert(const_iterator, pair<K, V>&& kv) { return this->__put_move(kv).first; }                              \
  pair<iterator, bool> emplace(const pair<K, V>& kv) { return this->__put_copy(kv); }                                  \
  pair<iterator, bool> emplace() { auto r = this->__emplace_node(); return {r.position, r.inserted}; }                 \
  template <class A, class C> pair<iterator, bool> emplace(A&& a, C&& b) {                                             \
    if constexpr (is_same_v<remove_cvref_t<A>, K> && !requires { this->t.__link_new(nullptr, nullptr); }) {            \
      unsigned long c = this->t.code(a);  \
      if (auto* p = this->t.findCode(a, c)) return pair<iterator, bool>(this->mk(p), false);                           \
      auto* nd = this->t.template make_node<false>(static_cast<A&&>(a), static_cast<C&&>(b));                          \
      this->t.insertMadeAt(nd, c, nullptr);                                                                            \
      return pair<iterator, bool>(this->mk(nd), true);                                                                 \
    } else {                                                                                                           \
      if constexpr (is_same_v<remove_cvref_t<A>, K>)  \
        return this->__try_it(this->__try_pair(static_cast<A&&>(a), static_cast<C&&>(b)));                             \
      typename B::insert_return_type r = this->__emplace_node(static_cast<A&&>(a), static_cast<C&&>(b));               \
      return pair<iterator, bool>(r.position, r.inserted);                                                             \
    }                                                                                                                  \
  }                                                                                                                    \
  template <class Q>                                                                                                   \
    requires(is_same_v<Q, pair<K, V>> || is_same_v<Q, pair<const K, V>>)  \
  pair<iterator, bool> emplace(Q&& kv) {                                                                               \
    return this->template __put_move<!is_same_v<Q, pair<const K, V>>>(kv);  \
  }                                                                                                                    \
  template <class P> requires __ftl_map_conv_ins<P, K, V> pair<iterator, bool> emplace(P&& p) {                        \
    return insert(static_cast<P&&>(p));                                                                                \
  }                                                                                                                    \
  template <class TA, class TB> pair<iterator, bool> emplace(piecewise_construct_t, TA ta, TB tb) {                    \
    typename B::insert_return_type r = this->__emplace_node(piecewise_construct, static_cast<TA&&>(ta), static_cast<TB&&>(tb)); \
    return pair<iterator, bool>(r.position, r.inserted);                                                               \
  }                                                                                                                    \
  template <class... A> iterator emplace_hint(const_iterator, A&&... a) { return emplace(static_cast<A&&>(a)...).first; } \
  V& at(const K& k) {                                                                                                  \
    Node* p = this->t.find(k);                                                                                         \
    if (!p) throw out_of_range("unordered_map::at");  \
    return p->kv.second;                                                                                               \
  }                                                                                                                    \
  const V& at(const K& k) const { return const_cast<X*>(this)->at(k); }                                                \
  \
  template <class Q> static constexpr bool __cstr_probe = B::Core::template __chars_probe<Q> && !is_same_v<Q, string_view>; \
  template <class Q> requires(__cstr_probe<Q>) V& at(const Q& q) {                                                     \
    Node* p = this->t.__findq(q);                                                                                      \
    if (!p) throw out_of_range("unordered_map::at");  \
    return p->kv.second;                                                                                               \
  }                                                                                                                    \
  template <class Q> requires(__cstr_probe<Q>) const V& at(const Q& q) const { return const_cast<X*>(this)->at(q); }   \
  template <class Q> requires(__cstr_probe<Q>) V& operator[](const Q& q) {                                             \
    const char* p;                                                                                                     \
    long len = B::Core::__probe_chars(q, p);                                                                           \
    if (len > 22)                                                                                                      \
      if (Node* nd = this->t.findChars(p, len)) return nd->kv.second;                                                  \
    return (*this)[K(p, (unsigned long)len)];  \
  }                                                                                                                    \
  template <class... A> iterator try_emplace(const_iterator, const K& a, A&&... b) {                                   \
    return try_emplace(a, static_cast<A&&>(b)...).first;                                                               \
  }                                                                                                                    \
  template <class C> iterator insert_or_assign(const_iterator, const K& k, C&& b) {                                    \
    return insert_or_assign(k, static_cast<C&&>(b)).first;                                                             \
  }                                                                                                                    \
  template <class... A> iterator try_emplace(const_iterator, K&& a, A&&... b) {  \
    return try_emplace(static_cast<K&&>(a), static_cast<A&&>(b)...).first;                                             \
  }                                                                                                                    \
  template <class C> iterator insert_or_assign(const_iterator, K&& k, C&& b) {                                         \
    return insert_or_assign(static_cast<K&&>(k), static_cast<C&&>(b)).first;                                           \
  }
#define __FTL_USET_API(X)                                                                                              \
  typedef K value_type;                                                                                                \
  typedef typename B::iterator iterator;                                                                               \
  typedef iterator const_iterator;                                                                                     \
  __FTL_UASSOC_CTORS(X, K)                                                                                             \
  typedef typename B::node_type node_type;                                                                             \
  typename B::insert_return_type insert(node_type&& nh) {                                                              \
    typename B::insert_return_type r = this->__reinsert(nh);                                                           \
    if (!r.inserted) r.node = static_cast<node_type&&>(nh);                                                            \
    return r;                                                                                                          \
  }                                                                                                                    \
  iterator insert(const_iterator, node_type&& nh) { return insert(static_cast<node_type&&>(nh)).position; }            \
  pair<iterator, bool> insert(const K& k) { return this->__put_copy(k); }                                              \
  pair<iterator, bool> insert(K&& k) { return this->__put_move(k); }  \
  iterator insert(const_iterator, const K& k) { return this->__put_copy(k).first; }                                    \
  iterator insert(const_iterator, K&& k) { return this->__put_move(k).first; }                                         \
  template <class... A> pair<iterator, bool> emplace(A&&... a) {                                                       \
    if constexpr (sizeof...(A) == 1 && (is_same_v<remove_cvref_t<A>, K> && ...)                                        \
                  && !requires { this->t.__link_new(nullptr, nullptr); }) {  \
      unsigned long c = this->t.code(a...);                                                                            \
      if (auto* p = this->t.findCode(a..., c)) return pair<iterator, bool>(this->mk(p), false);                        \
      auto* nd = this->t.template make_node<true>(static_cast<A&&>(a)...);                                             \
      this->t.insertMadeAt(nd, c, nullptr);                                                                            \
      return pair<iterator, bool>(this->mk(nd), true);                                                                 \
    } else {                                                                                                           \
      if constexpr (sizeof...(A) == 1 && (is_same_v<remove_cvref_t<A>, K> && ...))  \
        return this->__put_alloc(static_cast<A&&>(a)..., nullptr);                                                     \
      typename B::insert_return_type r = this->__emplace_node(static_cast<A&&>(a)...);                                 \
      return pair<iterator, bool>(r.position, r.inserted);                                                             \
    }                                                                                                                  \
  }                                                                                                                    \
  template <class... A> iterator emplace_hint(const_iterator, A&&... a) { return emplace(static_cast<A&&>(a)...).first; }
#define __FTL_UMMAP_API(X)                                                                                             \
  typedef V mapped_type;                                                                                               \
  typedef pair<const K, V> value_type;                                                                                 \
  typedef typename B::iterator iterator;                                                                               \
  typedef typename B::const_iterator const_iterator;                                                                   \
  __FTL_UASSOC_CTORS(X, pair<K, V>)                                                                                    \
  typedef typename B::node_type node_type;                                                                             \
  iterator insert(node_type&& nh) { return this->__reinsert(nh).position; }                                            \
  iterator insert(const_iterator h, node_type&& nh) { return this->__reinsert(nh, h.p, true).position; }               \
  template <class P> X(initializer_list<P> il) {                                                                       \
    for (const P& kv : il) this->__put_copy(pair<K, V>(kv.first, kv.second));                                          \
  }                                                                                                                    \
  iterator insert(const pair<K, V>& kv) { return this->__put_copy(kv).first; }                                         \
  iterator insert(pair<K, V>&& kv) { return this->__put_move(kv).first; }                                              \
  template <class Q> requires(is_same_v<remove_cvref_t<Q>, pair<const K, V>>)  \
  iterator insert(Q&& kv) {                                                                                           \
    if constexpr (is_same_v<Q, pair<const K, V>>) return this->template __put_move<false>(kv).first;                   \
    else return this->__put_copy(*(const pair<K, V>*)(const void*)&kv).first;                                          \
  }                                                                                                                    \
  template <class P> requires __ftl_map_conv_ins<P, K, V> iterator insert(P&& p) {                                     \
    return this->__emplace_node(static_cast<P&&>(p)).position;                                                         \
  }                                                                                                                    \
  template <class H, class P> requires((__ftl_map_conv_ins<P, K, V> || is_same_v<P, pair<const K, V>>) && is_convertible_v<H, const_iterator>)  \
  iterator insert(H, P&& p) { return insert(static_cast<P&&>(p)); } \
  iterator insert(const_iterator h, const pair<K, V>& kv) { return this->__put_copy(kv, h.p).first; }                  \
  iterator insert(const_iterator h, pair<K, V>&& kv) { return this->__put_move(kv, h.p).first; }                       \
  iterator emplace(const pair<K, V>& kv) { return this->__put_copy(kv).first; }                                        \
  iterator emplace() { return this->__emplace_node().position; }                                                     \
  template <class A, class C> iterator emplace(A&& a, C&& b) {                                                         \
    return this->__emplace_node(static_cast<A&&>(a), static_cast<C&&>(b)).position;                                    \
  }                                                                                                                    \
  template <class Q>                                                                                                   \
    requires(is_same_v<Q, pair<K, V>> || is_same_v<Q, pair<const K, V>>)  \
  iterator emplace(Q&& kv) {                                                                                           \
    return this->template __put_move<!is_same_v<Q, pair<const K, V>>>(kv).first;  \
  }                                                                                                                    \
  template <class P> requires __ftl_map_conv_ins<P, K, V> iterator emplace(P&& p) {                                    \
    return insert(static_cast<P&&>(p));                                                                                \
  }                                                                                                                    \
  template <class TA, class TB> iterator emplace(piecewise_construct_t, TA ta, TB tb) {                                \
    return this->__emplace_node(piecewise_construct, static_cast<TA&&>(ta), static_cast<TB&&>(tb)).position;           \
  }
#define __FTL_UMSET_API(X)                                                                                             \
  typedef K value_type;                                                                                                \
  typedef typename B::iterator iterator;                                                                               \
  typedef iterator const_iterator;                                                                                     \
  __FTL_UASSOC_CTORS(X, K)                                                                                             \
  typedef typename B::node_type node_type;                                                                             \
  iterator insert(node_type&& nh) { return this->__reinsert(nh).position; }                                            \
  iterator insert(const_iterator h, node_type&& nh) { return this->__reinsert(nh, h.p, true).position; }               \
  iterator insert(const K& k) { return this->__put_copy(k).first; }                                                    \
  iterator insert(K&& k) { return this->__put_move(k).first; }                                                         \
  iterator insert(const_iterator h, const K& k) { return this->__put_copy(k, h.p).first; }                             \
  iterator insert(const_iterator h, K&& k) { return this->__put_move(k, h.p).first; }                                  \
  template <class... A> iterator emplace(A&&... a) { return this->__emplace_node(static_cast<A&&>(a)...).position; }   \
  template <class... A> iterator emplace_hint(const_iterator h, A&&... a) {  \
    return this->__emplace_node_hint(h.p, static_cast<A&&>(a)...).position;                                            \
  }
template <class K, class V, class H = hash<K>, class E = equal_to<K>, class A = allocator<pair<const K, V>>> class unordered_map;
template <class K, class H = hash<K>, class E = equal_to<K>, class A = allocator<K>> class unordered_set;
template <class K, class V, class H = hash<K>, class E = equal_to<K>, class A = allocator<pair<const K, V>>> class unordered_multimap;
template <class K, class H = hash<K>, class E = equal_to<K>, class A = allocator<K>> class unordered_multiset;
template <class K, class V, class H, class E, class U>
class unordered_map<K, V, H, E, allocator<U>> : public __ftl_assoc<K, V, __ftl_otable<K, V, H, E, false>, __ftl_umap_iter<K, V, __ftl_cnode<K, V, __ftl_hcache<K, H>>>,
                     __ftl_umap_iter<K, V, __ftl_cnode<K, V, __ftl_hcache<K, H>>, true>, false, false, H, E> {
  using __ftl_lazy_members = void;
  using __ftl_member_swap = void;
  using __ftl_relocatable = void;
  typedef __ftl_assoc<K, V, __ftl_otable<K, V, H, E, false>, __ftl_umap_iter<K, V, __ftl_cnode<K, V, __ftl_hcache<K, H>>>,
                      __ftl_umap_iter<K, V, __ftl_cnode<K, V, __ftl_hcache<K, H>>, true>, false, false, H, E>
      B;
  typedef typename B::Node Node;
 public:
  __FTL_UMAP_API(unordered_map)
  __FTL_USTD_CTORS(unordered_map)
  V& operator[](const K& k) {
    long before = this->t.n;
    Node* nd = this->t.insert(k);
    if (this->t.n != before) this->t.make_value(nd);
    return nd->kv.second;
  }
  V& operator[](K&& k) {
    long before = this->t.n;
    Node* nd = this->t.template insert<true>(k);
    if (this->t.n != before) this->t.make_value(nd);
    return nd->kv.second;
  }
  template <class... C> pair<iterator, bool> try_emplace(const K& a, C&&... b) {
    long before = this->t.n;
    Node* nd = this->t.insert(a);
    bool added = this->t.n != before;
    if (added) this->t.make_value(nd, static_cast<C&&>(b)...);
    return pair<iterator, bool>(this->mk(nd), added);
  }
  template <class Q, class... C> requires(is_same_v<Q, K>) pair<iterator, bool> try_emplace(Q&& a, C&&... b) {
    long before = this->t.n;
    Node* nd = this->t.template insert<true>(a);
    bool added = this->t.n != before;
    if (added) this->t.make_value(nd, static_cast<C&&>(b)...);
    return pair<iterator, bool>(this->mk(nd), added);
  }
  template <class C> pair<iterator, bool> insert_or_assign(const K& k, C&& b) {
    long before = this->t.n;
    Node* nd = this->t.insert(k);
    bool added = this->t.n != before;
    if (added) this->t.make_value(nd, static_cast<C&&>(b));
    else nd->kv.second = static_cast<C&&>(b);
    return pair<iterator, bool>(this->mk(nd), added);
  }
  template <class Q, class C> requires(is_same_v<Q, K>) pair<iterator, bool> insert_or_assign(Q&& k, C&& b) {
    long before = this->t.n;
    Node* nd = this->t.template insert<true>(k);
    bool added = this->t.n != before;
    if (added) this->t.make_value(nd, static_cast<C&&>(b));
    else nd->kv.second = static_cast<C&&>(b);
    return pair<iterator, bool>(this->mk(nd), added);
  }
};

//@expand
#define __FTL_USETCLS(CLS, M, API)                                                                                   \
template <class K, class H, class E, class U>  \
class CLS<K, H, E, allocator<U>> : public __ftl_assoc<K, __ftl_none, __ftl_otable<K, __ftl_none, H, E, M>, __ftl_uset_iter<K, __ftl_cnode<K, __ftl_none, __ftl_hcache<K, H>>>, \
                     __ftl_uset_iter<K, __ftl_cnode<K, __ftl_none, __ftl_hcache<K, H>>>, M, true, H, E> {            \
  using __ftl_lazy_members = void;                                                                                   \
  using __ftl_member_swap = void;  \
  using __ftl_relocatable = void;                                                                                    \
  typedef __ftl_assoc<K, __ftl_none, __ftl_otable<K, __ftl_none, H, E, M>, __ftl_uset_iter<K, __ftl_cnode<K, __ftl_none, __ftl_hcache<K, H>>>, \
                      __ftl_uset_iter<K, __ftl_cnode<K, __ftl_none, __ftl_hcache<K, H>>>, M, true, H, E>             \
      B;                                                                                                             \
 public:                                                                                                             \
  API(CLS)                                                                                                           \
  __FTL_USTD_CTORS(CLS)                                                                                              \
};
__FTL_USETCLS(unordered_set, false, __FTL_USET_API)

template <class K, class V, class H, class E, class U>
class unordered_multimap<K, V, H, E, allocator<U>> : public __ftl_assoc<K, V, __ftl_otable<K, V, H, E, true>, __ftl_umap_iter<K, V, __ftl_cnode<K, V, __ftl_hcache<K, H>>>,
                     __ftl_umap_iter<K, V, __ftl_cnode<K, V, __ftl_hcache<K, H>>, true>, true, false, H, E> {
  using __ftl_lazy_members = void;
  using __ftl_member_swap = void;
  using __ftl_relocatable = void;
  typedef __ftl_assoc<K, V, __ftl_otable<K, V, H, E, true>, __ftl_umap_iter<K, V, __ftl_cnode<K, V, __ftl_hcache<K, H>>>,
                      __ftl_umap_iter<K, V, __ftl_cnode<K, V, __ftl_hcache<K, H>>, true>, true, false, H, E>
      B;
 public:
  __FTL_UMMAP_API(unordered_multimap)
  __FTL_USTD_CTORS(unordered_multimap)
  template <class... A> iterator emplace_hint(const_iterator h, A&&... a) {
    return this->__emplace_node_hint(h.p, static_cast<A&&>(a)...).position;
  }
};

__FTL_USETCLS(unordered_multiset, true, __FTL_UMSET_API)
template <class K, class V, class H, class E, bool M, class A> struct __ftl_aotable : __ftl_otable<K, V, H, E, M, false> {
  typedef typename __ftl_otable<K, V, H, E, M, false>::Node Node;
  typedef V mapped_type;
  static constexpr bool __m = M;
  using __NA = __ftl_rebind<A, Node>;
  using __BA = __ftl_rebind<A, Node*>;
  using __VT = conditional_t<is_same_v<V, __ftl_none>, K, pair<const K, V>>;
  __ftl_no_unique_address __ftl_abox<__NA> __nbox;
  __NA& __na() const { return __nbox.get(); }
  __ftl_aotable() {}
  __ftl_aotable(const H& h, const E& e) : __ftl_otable<K, V, H, E, M, false>(h, e) {}
  ~__ftl_aotable() {
    __release();
    __na().~__NA();
  }
  template <class X, class... Ar> void __acons(X* p, Ar&&... a) {
    __ftl_rebind<A, X> r(__na());
    allocator_traits<__ftl_rebind<A, X>>::construct(r, p, static_cast<Ar&&>(a)...);
  }
  void __afree(Node* p, bool built = true) {
    if (built) {
      __ftl_rebind<A, __VT> r(__na());
      allocator_traits<__ftl_rebind<A, __VT>>::destroy(r, (__VT*)(void*)&p->kv);
    }
    allocator_traits<__NA>::__dealloc(__na(), p, 1);
  }
  template <bool S, class... X> Node* make_node(X&&... a) {
    Node* nd = allocator_traits<__NA>::__alloc(__na(), 1);
    try {
      __acons((__VT*)(void*)&nd->kv, static_cast<X&&>(a)...);
    } catch (...) {
      __afree(nd, false);
      throw;
    }
    return nd;
  }
  void drop_node(Node* p) { __afree(p); }
  void erase_node(Node* p) {
    this->detach(p);
    __afree(p);
  }
  long erase(const K& k, bool multi = false) {
    Node* p = this->find(k);
    if (!p) return 0;
    Node* e = multi ? this->groupEnd(p) : p->next;
    long c = 0;
    for (Node* nx; p != e; p = nx, c++) {
      nx = p->next;
      erase_node(p);
    }
    return c;
  }
  void clear() {
    if (!this->n) return;
    this->wipe();
    for (Node *p = this->head, *nx; p; p = nx) {
      nx = p->next;
      __afree(p);
    }
    this->head = this->tail = nullptr;
    this->n = 0;
  }
  void __release() {
    clear();
    __BA r(__na());
    if (this->nb != 2) allocator_traits<__BA>::__dealloc(r, this->b, this->nb);
    this->nb = 2, this->sh = 63, this->b = nullptr;
  }
  void reindex(unsigned long cnt) {
    __BA r(__na());
    Node** nbk = allocator_traits<__BA>::__alloc(r, cnt);
    if (this->nb != 2) allocator_traits<__BA>::__dealloc(r, this->b, this->nb);
    __builtin_memset(this->b = nbk, 0, cnt * sizeof(Node*));
    this->nb = cnt;
    this->sh = 64 - __builtin_ctzl(cnt);
    for (Node* p = this->tail; p; p = p->prev) this->place(p, this->codeOf(p));
  }
  void reserve(unsigned long cnt) {
    this->__cap(cnt, this->ls);
    cnt <<= this->ls;
    if (cnt > (this->nb == 2 ? 0 : this->nb)) reindex(16UL << (cnt > 16 ? 60 - __builtin_clzl(cnt - 1) : 0));
  }
  void grow() {
    if (this->nb == 2 || (unsigned long)this->n << this->ls >= this->nb) reindex(this->nb == 2 ? 16 : this->nb * 2);
  }
  void rehash_req(unsigned long cnt) {
    if (this->nb == 2 && cnt <= this->tiny && !this->n && !this->ls) return;
    this->__cap(cnt, 0);
    unsigned long c = 16;
    while (c < cnt || c < (unsigned long)this->n << this->ls) c <<= 1;
    if (c != this->nb) reindex(c);
  }
  Node* insertNode(Node* nd, bool multi, Node* hint = nullptr) {
    unsigned long c = this->code(nd->kv.first);
    Node* f = this->findCode(nd->kv.first, c);
    if (f && !multi) return f;
    hint = this->__near(f, hint, nd->kv.first);
    grow();
    this->attach(nd, c, f, hint);
    return nd;
  }
  void insertNodeAt(Node* nd, unsigned long c, Node* f, Node* hint = nullptr) {
    grow();
    this->attach(nd, c, f, hint);
  }
  Node* __link_new(Node* nd, Node* hint) {
    unsigned long c;
    Node* f;
    try {
      c = this->code(nd->kv.first);
      f = this->findCode(nd->kv.first, c);
      hint = this->__near(f, hint, nd->kv.first);
    } catch (...) {
      drop_node(nd);
      throw;
    }
    return f && !M ? f : __link_coded(nd, c, f, hint);
  }
  Node* __link_coded(Node* nd, unsigned long c, Node* f, Node* hint) {
    try {
      grow();
    } catch (...) {
      drop_node(nd);
      throw;
    }
    this->attach(nd, c, f, hint);
    return nd;
  }
  struct __spare {
    __ftl_aotable* t;
    Node* p;
    ~__spare() {
      for (Node* nx; p; p = nx) {
        nx = p->next;
        t->__afree(p);
      }
    }
  };
  template <bool Mv, class T> void __fill(T& o, Node* old = nullptr) {
    __spare sp{this, old};
    if (o.n) reserve((unsigned long)o.n);
    for (Node* s = o.head; s; s = s->next) {
      const bool same = M && this->tail && this->__eq(this->tail->kv.first, s->kv.first);
      Node* nd;
      if constexpr (Mv) nd = make_node<false>(static_cast<__VT&&>(*(__VT*)(void*)&s->kv));
      else if (sp.p) {
        nd = sp.p;
        sp.p = nd->next;
        __ftl_rebind<A, __VT> r(__na());
        allocator_traits<__ftl_rebind<A, __VT>>::destroy(r, (__VT*)(void*)&nd->kv);
        try {
          __acons((__VT*)(void*)&nd->kv, *(const __VT*)(const void*)&s->kv);
        } catch (...) {
          __afree(nd, false);
          throw;
        }
      }
      else nd = make_node<false>(*(const __VT*)(const void*)&s->kv);
      unsigned long c = o.codeOf(s);
      if constexpr (M) {
        if constexpr (__ftl_otable<K, V, H, E, M, false>::cache) nd->code = c;
        this->linkBefore(nd, c, nullptr, same);
      } else {
        this->attach(nd, c, nullptr, nullptr);
      }
    }
  }
  void assign(const __ftl_aotable& o) {
    if (this == &o) return;
    Node* old = this->head;
    if (old) this->wipe();
    this->head = this->tail = nullptr;
    this->n = 0;
    __fill<false>(o, old);
  }
  void assign_reusing(const __ftl_aotable& o) { assign(o); }
};
template <class F> struct __ftl_ualloc : F {
  using __ftl_ub = __ftl_ualloc;
  using typename F::Node, typename F::Core, typename F::__ftl_vt, typename F::iterator;
  using NA = typename Core::__NA;
  using H = decltype(Core::__h);
  using E = decltype(Core::__e);
  using K = typename F::key_type;
  using V = typename Core::mapped_type;
  static constexpr bool S = is_same_v<V, __ftl_none>;
  using node_type = __ftl_anode_handle<K, conditional_t<S, K, V>, __ftl_vt, __ftl_rebind<NA, __ftl_vt>, Node>;
  using pointer = typename allocator_traits<__ftl_rebind<NA, __ftl_vt>>::pointer;
  using const_pointer = typename allocator_traits<__ftl_rebind<NA, __ftl_vt>>::const_pointer;
  using insert_return_type = __ftl_insert_return<iterator, node_type>;
  __ftl_ualloc() { __ftl_abox_make(&this->t.__na()); }
  __ftl_ualloc(const H& h, const E& e) : F(h, e) { __ftl_abox_make(&this->t.__na()); }
  template <class Al> __ftl_ualloc(const H& h, const E& e, Al&& a) : F(h, e) {
    ::new ((void*)&this->t.__na()) NA(static_cast<Al&&>(a));
  }
  __ftl_ualloc(const __ftl_ualloc& o)
      : __ftl_ualloc(o, allocator_traits<NA>::select_on_container_copy_construction(o.t.__na())) {}
  template <class Al> __ftl_ualloc(const __ftl_ualloc& o, const Al& a) : __ftl_ualloc(o.t.__h, o.t.__e, a) {
    this->__mlf = o.__mlf, this->t.ls = o.t.ls;
    this->t.assign(o.t);
  }
  __ftl_ualloc(__ftl_ualloc&& o) noexcept(is_nothrow_copy_constructible_v<H> && is_nothrow_copy_constructible_v<E>)
      : __ftl_ualloc(o.t.__h, o.t.__e, static_cast<NA&&>(o.t.__na())) {
    this->__mlf = o.__mlf;
    __tswap<false, false>(o);
    o.t.ls = this->t.ls;
  }
  template <class Al> __ftl_ualloc(__ftl_ualloc&& o, const Al& a) : __ftl_ualloc(o.t.__h, o.t.__e, a) {
    this->__mlf = o.__mlf, this->t.ls = o.t.ls;
    if (this->t.__na() == o.t.__na()) __tswap<false, false>(o);
    else __move_elems(o);
  }
  __ftl_ualloc& operator=(const __ftl_ualloc& o) {
    if constexpr (allocator_traits<NA>::propagate_on_container_copy_assignment::value)
      if (this != &o) {
        if (!(this->t.__na() == o.t.__na())) this->t.__release();
        this->t.__na() = o.t.__na();
      }
    F::operator=(o);
    return *this;
  }
  __ftl_ualloc& operator=(__ftl_ualloc&& o)
      noexcept(__ftl_move_assign_nx<NA> && is_nothrow_move_assignable_v<H> && is_nothrow_move_assignable_v<E>) {
    constexpr bool pocma = allocator_traits<NA>::propagate_on_container_move_assignment::value;
    if (this == &o) return *this;
    this->t.clear();
    this->__mlf = o.__mlf, this->t.ls = o.t.ls;
    if (pocma || this->t.__na() == o.t.__na()) {
      if constexpr (pocma) this->t.__release();
      if constexpr (is_move_assignable_v<H>) this->t.__h = static_cast<H&&>(o.t.__h);
      if constexpr (is_move_assignable_v<E>) this->t.__e = static_cast<E&&>(o.t.__e);
      __tswap<false, false>(o);
      if constexpr (pocma) this->t.__na() = static_cast<NA&&>(o.t.__na());
    } else {
      if constexpr (is_copy_assignable_v<H>) this->t.__h = o.t.__h;
      if constexpr (is_copy_assignable_v<E>) this->t.__e = o.t.__e;
      __move_elems(o);
    }
    return *this;
  }
  template <class O> requires(is_base_of_v<__ftl_ualloc, O> && !is_const_v<O>)
  void swap(O& o) noexcept(is_nothrow_swappable_v<H> && is_nothrow_swappable_v<E>) {
    __tswap<true, allocator_traits<NA>::propagate_on_container_swap::value>(o);
    auto f = this->__mlf;
    this->__mlf = o.__mlf, o.__mlf = f;
  }
  template <bool Fn, bool Al> void __tswap(__ftl_ualloc& o) {
    auto &x = this->t, &y = o.t;
    auto sw = [](auto& a, auto& b) { auto v = a; a = b, b = v; };
    if constexpr (Fn) __ftl_adl_swap(x.__h, y.__h), __ftl_adl_swap(x.__e, y.__e);
    sw(x.b, y.b), sw(x.nb, y.nb), sw(x.sh, y.sh), sw(x.ls, y.ls), sw(x.n, y.n), sw(x.head, y.head), sw(x.tail, y.tail);
    if constexpr (Al) __ftl_adl_swap(x.__na(), y.__na());
  }
  void __move_elems(__ftl_ualloc& o) {
    this->t.template __fill<true>(o.t);
    o.t.clear();
  }
  template <class... X> pair<iterator, bool> __emplace_at(Node* h, X&&... a) {
    Node* nd = this->t.template make_node<S>(static_cast<X&&>(a)...);
    Node* got = this->t.__link_new(nd, h);
    if (got != nd) this->t.drop_node(nd);
    return {this->mk(got), got == nd};
  }
  template <class... X> insert_return_type __emplace_node_hint(Node* h, X&&... a) {
    pair<iterator, bool> r = __emplace_at(h, static_cast<X&&>(a)...);
    return {r.first, r.second, node_type()};
  }
  template <class... X> insert_return_type __emplace_node(X&&... a) {
    return __emplace_node_hint(nullptr, static_cast<X&&>(a)...);
  }
  template <class Y> pair<iterator, bool> __put_alloc(Y&& v, Node* h) {
    using R = remove_cvref_t<Y>;
    if constexpr (!Core::__m && (is_same_v<R, K> || is_same_v<R, __ftl_vt> || is_same_v<R, pair<K, V>>)) {
      unsigned long c = this->t.code(F::key_of(v));
      if (Node* p = this->t.findCode(F::key_of(v), c)) return {this->mk(p), false};
      return {this->mk(this->t.__link_coded(this->t.template make_node<S>(static_cast<Y&&>(v)), c, nullptr, h)), true};
    }
    return __emplace_at(h, static_cast<Y&&>(v));
  }
  template <class X> pair<iterator, bool> __put_copy(const X& v, Node* h = nullptr, bool = false) { return __put_alloc(v, h); }
  template <bool = true, class X> pair<iterator, bool> __put_move(X& v, Node* h = nullptr, bool = false) {
    return __put_alloc(static_cast<X&&>(v), h);
  }
  template <class It, class Sn, class... B> void __put_range(It f, Sn l, B... counted) {
    if constexpr (sizeof...(B) && requires { l - f; })
      if ((counted && ...) && l - f > 0) this->t.reserve(__ftl_range_room(this->t.n, (unsigned long)(l - f), Core::__m));
    for (; f != l; ++f) __put_alloc(*f, nullptr);
  }
  template <class R> void insert_range(R&& r) { __put_range(__ftl_rb(r), __ftl_re(r), true); }
  template <class Q, class... X> pair<Node*, bool> __try_node(Q&& k, X&&... a) {
    unsigned long c = this->t.code(k);
    if (Node* p = this->t.findCode(k, c)) return {p, false};
    Node* nd = this->t.template make_node<false>(piecewise_construct, forward_as_tuple(static_cast<Q&&>(k)),
                                                 forward_as_tuple(static_cast<X&&>(a)...));
    return {this->t.__link_coded(nd, c, nullptr, nullptr), true};
  }
  template <class Q, class X> pair<Node*, bool> __try_pair(Q&& k, X&& a) {
    unsigned long c = this->t.code(k);
    if (Node* p = this->t.findCode(k, c)) return {p, false};
    Node* nd = this->t.template make_node<false>(static_cast<Q&&>(k), static_cast<X&&>(a));
    return {this->t.__link_coded(nd, c, nullptr, nullptr), true};
  }
  template <class... X> pair<iterator, bool> __try_it(pair<Node*, bool> r, X&&... assign) {
    if (!r.second) ((r.first->kv.second = static_cast<X&&>(assign)), ...);
    return {this->mk(r.first), r.second};
  }
  template <class X> node_type extract(X&& x) {
    Node* p;
    if constexpr (is_convertible_v<X&&, typename F::const_iterator>) p = typename F::const_iterator(x).p;
    else p = this->find(x).p;
    if (!p) return node_type();
    this->t.detach(p);
    return node_type(p, this->t.__na());
  }
  insert_return_type __reinsert(node_type& nh, Node* h = nullptr, bool = false) {
    Node* got = nh.__p ? this->t.insertNode(nh.__p, Core::__m, h) : nullptr;
    bool in = got && got == nh.__p;
    if (in) nh.__release();
    return {this->mk(got), in, node_type()};
  }
};
#define __FTL_UALLOC_CTORS(X)                                                                                          \
  unsigned long max_size() const {                                                                                     \
    constexpr bool c = !is_same_v<H, hash<K>> || is_same_v<K, string> || is_same_v<K, string_view>                     \
                       || is_same_v<K, long double>;                                                                   \
    __ftl_rebind<A, __ftl_gcc_hnode<typename B::__ftl_vt, c>> r(this->t.__na());                                         \
    return allocator_traits<decltype(r)>::max_size(r);                                                                 \
  }                                                                                                                    \
  X() noexcept(is_nothrow_default_constructible_v<H> && is_nothrow_default_constructible_v<E>                          \
               && is_nothrow_default_constructible_v<A>) {}                                                            \
  using allocator_type = A;                                                                                            \
  allocator_type get_allocator() const noexcept { return allocator_type(this->t.__na()); }                               \
  friend bool operator==(const X& a, const X& b) { return a.__eq(b); }                                                 \
  template <class Y> requires(is_base_of_v<X, Y>) \
  friend void swap(Y& a, Y& b) noexcept(is_nothrow_swappable_v<H> && is_nothrow_swappable_v<E>) { a.swap(b); }         \
  using B::swap;                                                                                                       \
  explicit X(const allocator_type& a) : B(H(), E(), a) {}                                                              \
  X(unsigned long n, const allocator_type& a) : X(n, H(), E(), a) {}                                                   \
  X(unsigned long n, const H& h, const allocator_type& a) : X(n, h, E(), a) {}                                         \
  explicit X(unsigned long n, const H& h, const E& e, const allocator_type& a) : B(h, e, a) { this->t.reserve(n); }    \
  template <class It> requires __ftl_uiter<It> X(It f, It l, const allocator_type& a) : X(f, l, 0, H(), E(), a) {}     \
  template <class It> requires __ftl_uiter<It> X(It f, It l, unsigned long n, const allocator_type& a) : X(f, l, n, H(), E(), a) {} \
  template <class It> requires __ftl_uiter<It> X(It f, It l, unsigned long n, const H& h, const allocator_type& a) : X(f, l, n, h, E(), a) {} \
  template <class It> requires __ftl_uiter<It> X(It f, It l, unsigned long n, const H& h, const E& e, const allocator_type& a) : B(h, e, a) { \
    if (n) this->t.reserve(n);                                                                                         \
    this->__put_range(f, l, !n);                                                                                       \
  }                                                                                                                    \
  X(initializer_list<value_type> il, const allocator_type& a) : X(il.begin(), il.end(), 0, H(), E(), a) {}             \
  X(initializer_list<value_type> il, unsigned long n, const allocator_type& a) : X(il.begin(), il.end(), n, H(), E(), a) {} \
  X(initializer_list<value_type> il, unsigned long n, const H& h, const allocator_type& a)                             \
      : X(il.begin(), il.end(), n, h, E(), a) {}                                                                       \
  X(initializer_list<value_type> il, unsigned long n, const H& h, const E& e, const allocator_type& a)                 \
      : X(il.begin(), il.end(), n, h, e, a) {}                                                                         \
  X(const X& o, const type_identity_t<allocator_type>& a) : B(o, a) {}                                                 \
  X(X&& o, const type_identity_t<allocator_type>& a) : B(static_cast<B&&>(o), a) {}                                    \
  template <class R> requires __ftl_compat_range<R, value_type> X(from_range_t, R&& r, const allocator_type& a) : X(from_range, static_cast<R&&>(r), 0, H(), E(), a) {}\
  template <class R> requires __ftl_compat_range<R, value_type> X(from_range_t, R&& r, unsigned long n, const allocator_type& a)                                  \
      : X(from_range, static_cast<R&&>(r), n, H(), E(), a) {}                                                          \
  template <class R> requires __ftl_compat_range<R, value_type> X(from_range_t, R&& r, unsigned long n, const H& h, const allocator_type& a)                      \
      : X(from_range, static_cast<R&&>(r), n, h, E(), a) {}                                                            \
  template <class R> requires __ftl_compat_range<R, value_type> X(from_range_t, R&& r, unsigned long n, const H& h, const E& e, const allocator_type& a) : B(h, e, a) { \
    if (n) this->t.reserve(n);                                                                                         \
    this->__put_range(__ftl_rb(r), __ftl_re(r), !n);                                                                   \
  }
template <class K, class V, class H, class E, class A>
class __ftl_aumap : public __ftl_ualloc<__ftl_assoc<K, V, __ftl_aotable<K, V, H, E, false, A>, __ftl_umap_iter<K, V, __ftl_cnode<K, V, __ftl_hcache<K, H>>>,
                     __ftl_umap_iter<K, V, __ftl_cnode<K, V, __ftl_hcache<K, H>>, true>, false, false, H, E>> {
  using __ftl_lazy_members = void;
  typedef typename __ftl_aumap::__ftl_ub B;
  typedef typename B::Node Node;
 public:
  __FTL_UMAP_API(__ftl_aumap)
  __FTL_UALLOC_CTORS(__ftl_aumap)
  V& operator[](const K& k) { return this->__try_node(k).first->kv.second; }
  V& operator[](K&& k) { return this->__try_node(static_cast<K&&>(k)).first->kv.second; }
  template <class... C> pair<iterator, bool> try_emplace(const K& a, C&&... b) {
    return this->__try_it(this->__try_node(a, static_cast<C&&>(b)...));
  }
  template <class Q, class... C> requires(is_same_v<Q, K>) pair<iterator, bool> try_emplace(Q&& a, C&&... b) {
    return this->__try_it(this->__try_node(static_cast<Q&&>(a), static_cast<C&&>(b)...));
  }
  template <class C> pair<iterator, bool> insert_or_assign(const K& k, C&& b) {
    return this->__try_it(this->__try_node(k, static_cast<C&&>(b)), static_cast<C&&>(b));
  }
  template <class Q, class C> requires(is_same_v<Q, K>) pair<iterator, bool> insert_or_assign(Q&& k, C&& b) {
    return this->__try_it(this->__try_node(static_cast<Q&&>(k), static_cast<C&&>(b)), static_cast<C&&>(b));
  }
};
//@expand
#define __FTL_AUSETCLS(CLS, M, API)                                                                                  \
template <class K, class H, class E, class A>                                                                        \
class CLS : public __ftl_ualloc<__ftl_assoc<K, __ftl_none, __ftl_aotable<K, __ftl_none, H, E, M, A>, __ftl_uset_iter<K, __ftl_cnode<K, __ftl_none, __ftl_hcache<K, H>>>, \
                     __ftl_uset_iter<K, __ftl_cnode<K, __ftl_none, __ftl_hcache<K, H>>>, M, true, H, E>> {           \
  using __ftl_lazy_members = void;                                                                                   \
  typedef typename CLS::__ftl_ub B;                                                                                  \
 public:                                                                                                             \
  API(CLS)                                                                                                           \
  __FTL_UALLOC_CTORS(CLS)                                                                                            \
};
__FTL_AUSETCLS(__ftl_auset, false, __FTL_USET_API)
template <class K, class V, class H, class E, class A>
class __ftl_aummap : public __ftl_ualloc<__ftl_assoc<K, V, __ftl_aotable<K, V, H, E, true, A>, __ftl_umap_iter<K, V, __ftl_cnode<K, V, __ftl_hcache<K, H>>>,
                     __ftl_umap_iter<K, V, __ftl_cnode<K, V, __ftl_hcache<K, H>>, true>, true, false, H, E>> {
  using __ftl_lazy_members = void;
  typedef typename __ftl_aummap::__ftl_ub B;
 public:
  __FTL_UMMAP_API(__ftl_aummap)
  __FTL_UALLOC_CTORS(__ftl_aummap)
  template <class... X> iterator emplace_hint(const_iterator h, X&&... a) {
    return this->__emplace_at(h.p, static_cast<X&&>(a)...).first;
  }
};
__FTL_AUSETCLS(__ftl_aumset, true, __FTL_UMSET_API)
template <class K, class V, class H, class E> bool operator==(const unordered_map<K, V, H, E>& a, const unordered_map<K, V, H, E>& b) { return a.__eq(b); }
template <class K, class V, class H, class E> bool operator==(const unordered_multimap<K, V, H, E>& a, const unordered_multimap<K, V, H, E>& b) { return a.__eq(b); }
template <class K, class H, class E> bool operator==(const unordered_set<K, H, E>& a, const unordered_set<K, H, E>& b) { return a.__eq(b); }
template <class K, class H, class E> bool operator==(const unordered_multiset<K, H, E>& a, const unordered_multiset<K, H, E>& b) { return a.__eq(b); }

template <class It> using __ftl_gv_t = __ftl_val_t<conditional_t<__ftl_uiter<It>, It, pair<int, int>*>>;
template <class It> using __ftl_ik_t = remove_cvref_t<decltype(__builtin_ftl_field<0>(declval<__ftl_gv_t<It>&>()))>;
template <class It> using __ftl_im_t = remove_cvref_t<decltype(__builtin_ftl_field<1>(declval<__ftl_gv_t<It>&>()))>;
template <class H, class E, class A>
concept __ftl_guide_fns = !is_integral_v<H> && !__ftl_alloc_like<H> && !__ftl_alloc_like<E> && __ftl_alloc_like<A>;
//@expand
#define __FTL_UNORD_GUIDES(M, S)                                                                                       \
template <class It, class K = __ftl_ik_t<It>, class V = __ftl_im_t<It>, class H = hash<K>, class E = equal_to<K>, class A = allocator<pair<const K, V>>> requires __ftl_uiter<It> && __ftl_guide_fns<H, E, A>\
M(It, It, unsigned long = 0, H = H(), E = E(), A = A()) -> M<K, V, H, E, A>;                                           \
template <class It, class K = __ftl_ik_t<It>, class V = __ftl_im_t<It>, class A> requires __ftl_uiter<It> && __ftl_alloc_like<A>\
M(It, It, A) -> M<K, V, hash<K>, equal_to<K>, A>;                                                                      \
template <class It, class K = __ftl_ik_t<It>, class V = __ftl_im_t<It>, class A> requires __ftl_uiter<It> && __ftl_alloc_like<A>\
M(It, It, unsigned long, A) -> M<K, V, hash<K>, equal_to<K>, A>;                                                       \
template <class It, class K = __ftl_ik_t<It>, class V = __ftl_im_t<It>, class H, class A> requires __ftl_uiter<It> && __ftl_guide_fns<H, equal_to<K>, A>\
M(It, It, unsigned long, H, A) -> M<K, V, H, equal_to<K>, A>;                                                          \
template <class R, class K = __ftl_rk_t<R>, class V = __ftl_rm_t<R>, class H = hash<K>, class E = equal_to<K>, class A = allocator<pair<const K, V>>> requires __ftl_guide_fns<H, E, A>\
M(from_range_t, R&&, unsigned long = 0, H = H(), E = E(), A = A()) -> M<K, V, H, E, A>;                                \
template <class R, class K = __ftl_rk_t<R>, class V = __ftl_rm_t<R>, class A> requires __ftl_alloc_like<A>             \
M(from_range_t, R&&, A) -> M<K, V, hash<K>, equal_to<K>, A>;                                                           \
template <class R, class K = __ftl_rk_t<R>, class V = __ftl_rm_t<R>, class A> requires __ftl_alloc_like<A>             \
M(from_range_t, R&&, unsigned long, A) -> M<K, V, hash<K>, equal_to<K>, A>;                                            \
template <class R, class K = __ftl_rk_t<R>, class V = __ftl_rm_t<R>, class H, class A> requires __ftl_guide_fns<H, equal_to<K>, A>\
M(from_range_t, R&&, unsigned long, H, A) -> M<K, V, H, equal_to<K>, A>;                                               \
template <class K, class V, class H = hash<K>, class E = equal_to<K>, class A = allocator<pair<const K, V>>> requires(!is_const_v<K> && __ftl_guide_fns<H, E, A>)\
M(initializer_list<pair<K, V>>, unsigned long = 0, H = H(), E = E(), A = A()) -> M<K, V, H, E, A>;                     \
template <class K, class V, class A> requires(!is_const_v<K> && __ftl_alloc_like<A>)                                \
M(initializer_list<pair<K, V>>, A) -> M<K, V, hash<K>, equal_to<K>, A>;                                                \
template <class K, class V, class A> requires(!is_const_v<K> && __ftl_alloc_like<A>)                                \
M(initializer_list<pair<K, V>>, unsigned long, A) -> M<K, V, hash<K>, equal_to<K>, A>;                                 \
template <class K, class V, class H, class A> requires(!is_const_v<K> && __ftl_guide_fns<H, equal_to<K>, A>)        \
M(initializer_list<pair<K, V>>, unsigned long, H, A) -> M<K, V, H, equal_to<K>, A>;                                    \
template <class K, class V, class H = hash<K>, class E = equal_to<K>, class A = allocator<pair<const K, V>>> requires __ftl_guide_fns<H, E, A>\
M(initializer_list<pair<const K, V>>, unsigned long = 0, H = H(), E = E(), A = A()) -> M<K, V, H, E, A>;               \
template <class K, class V, class A> requires __ftl_alloc_like<A>                                                      \
M(initializer_list<pair<const K, V>>, A) -> M<K, V, hash<K>, equal_to<K>, A>;                                          \
template <class K, class V, class A> requires __ftl_alloc_like<A>                                                      \
M(initializer_list<pair<const K, V>>, unsigned long, A) -> M<K, V, hash<K>, equal_to<K>, A>;                           \
template <class K, class V, class H, class A> requires __ftl_guide_fns<H, equal_to<K>, A>                              \
M(initializer_list<pair<const K, V>>, unsigned long, H, A) -> M<K, V, H, equal_to<K>, A>;                              \
template <class It, class K = __ftl_gv_t<It>, class H = hash<K>, class E = equal_to<K>, class A = allocator<K>> requires __ftl_uiter<It> && __ftl_guide_fns<H, E, A>\
S(It, It, unsigned long = 0, H = H(), E = E(), A = A()) -> S<K, H, E, A>;                                              \
template <class It, class K = __ftl_gv_t<It>, class A> requires __ftl_uiter<It> && __ftl_alloc_like<A>                 \
S(It, It, A) -> S<K, hash<K>, equal_to<K>, A>;                                                                         \
template <class It, class K = __ftl_gv_t<It>, class A> requires __ftl_uiter<It> && __ftl_alloc_like<A>                 \
S(It, It, unsigned long, A) -> S<K, hash<K>, equal_to<K>, A>;                                                          \
template <class It, class K = __ftl_gv_t<It>, class H, class A> requires __ftl_uiter<It> && __ftl_guide_fns<H, equal_to<K>, A>\
S(It, It, unsigned long, H, A) -> S<K, H, equal_to<K>, A>;                                                             \
template <class R, class K = __ftl_rv_t<R>, class H = hash<K>, class E = equal_to<K>, class A = allocator<K>> requires __ftl_guide_fns<H, E, A>\
S(from_range_t, R&&, unsigned long = 0, H = H(), E = E(), A = A()) -> S<K, H, E, A>;                                   \
template <class R, class K = __ftl_rv_t<R>, class A> requires __ftl_alloc_like<A>                                      \
S(from_range_t, R&&, A) -> S<K, hash<K>, equal_to<K>, A>;                                                              \
template <class R, class K = __ftl_rv_t<R>, class A> requires __ftl_alloc_like<A>                                      \
S(from_range_t, R&&, unsigned long, A) -> S<K, hash<K>, equal_to<K>, A>;                                               \
template <class R, class K = __ftl_rv_t<R>, class H, class A> requires __ftl_guide_fns<H, equal_to<K>, A>              \
S(from_range_t, R&&, unsigned long, H, A) -> S<K, H, equal_to<K>, A>;                                                  \
template <class K, class H = hash<K>, class E = equal_to<K>, class A = allocator<K>> requires __ftl_guide_fns<H, E, A> \
S(initializer_list<K>, unsigned long = 0, H = H(), E = E(), A = A()) -> S<K, H, E, A>;                                 \
template <class K, class A> requires __ftl_alloc_like<A>                                                               \
S(initializer_list<K>, A) -> S<K, hash<K>, equal_to<K>, A>;                                                            \
template <class K, class A> requires __ftl_alloc_like<A>                                                               \
S(initializer_list<K>, unsigned long, A) -> S<K, hash<K>, equal_to<K>, A>;                                             \
template <class K, class H, class A> requires __ftl_guide_fns<H, equal_to<K>, A>                                       \
S(initializer_list<K>, unsigned long, H, A) -> S<K, H, equal_to<K>, A>;
__FTL_UNORD_GUIDES(unordered_map, unordered_set)
__FTL_UNORD_GUIDES(unordered_multimap, unordered_multiset)

template <class K, class V, class H, class E, class X, class P> unsigned long erase_if(unordered_multimap<K, V, H, E, X>& m, P p) { return (unsigned long)m.__erase_if(p); }
template <class K, class H, class E, class X, class P> unsigned long erase_if(unordered_multiset<K, H, E, X>& m, P p) { return (unsigned long)m.__erase_if(p); }
