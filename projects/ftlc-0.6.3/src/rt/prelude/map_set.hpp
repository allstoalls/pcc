// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

//@section map set unordered_map unordered_set
struct __ftl_none {};
template <class A> struct pair<A, __ftl_none> {
  typedef A first_type;
  typedef __ftl_none second_type;
  A first;
  __ftl_no_unique_address __ftl_none second;
  pair() : first() {}
  template <class U> pair(U&& a, __ftl_none) : first(static_cast<U&&>(a)) {}
};
template <class N> inline constexpr long __ftl_node_bytes = (long)sizeof(N) + (alignof(N) > 16 ? 1L << 20 : 0);
template <class N> N* __ftl_node_make() {
  using V = remove_all_extents_t<decltype(N::kv.second)>;
  if constexpr (alignof(N) > 16) return (N*)memset(__ftl_alloc_aligned(alignof(N), sizeof(N)), 0, sizeof(N));
  else if constexpr (is_class_v<V> && !is_trivially_default_constructible_v<V>) return (N*)__ftl_node_alloc(sizeof(N));
  else return (N*)__ftl_node_take(sizeof(N));
}
struct __ftl_node_guard {
  char* p;
  long sz;
  ~__ftl_node_guard() {
    if (p) __ftl_node_free(p, sz);
  }
};
template <bool mv, class K> inline void __ftl_node_key(void* nd, long sz, void* dst, const K& k) {
  static_assert(mv || is_copy_constructible_v<K>, "this inserts a copy of the key, and the key type cannot be copied");
  if constexpr (mv && !is_move_constructible_v<K>) {
    __builtin_unreachable();
  } else if constexpr (mv ? is_nothrow_move_constructible_v<K> : is_nothrow_copy_constructible_v<K>) {
    if constexpr (mv) new (dst) K(std::move(*const_cast<K*>(&k)));
    else new (dst) K(k);
  } else {
    __ftl_node_guard g{(char*)nd, sz};
    if constexpr (mv) new (dst) K(std::move(*const_cast<K*>(&k)));
    else new (dst) K(k);
    g.p = nullptr;
  }
}

template <class D, class Node, class V> struct __ftl_value_maker {
  struct fresh_guard {
    D* t;
    Node* nd;
    ~fresh_guard() {
      if (nd) t->drop_fresh(nd);
    }
  };
  template <class A> void __make_kv(Node* nd, A&& a) { make_value(nd, static_cast<A&&>(a)); }
  template <class... A> inline void make_value(Node* nd, A&&... a) {
    if constexpr (is_nothrow_constructible_v<V, A&&...>) {
      new (&nd->kv.second) V(static_cast<A&&>(a)...);
    } else {
      fresh_guard g{static_cast<D*>(this), nd};
      new (&nd->kv.second) V(static_cast<A&&>(a)...);
      g.nd = nullptr;
    }
  }
  static void freeNode(Node* t) {
    t->kv.~pair();
    __ftl_node_free((char*)t, __ftl_node_bytes<Node>);
  }
  void erase_node(Node* t) {
    static_cast<D*>(this)->detach(t);
    freeNode(t);
  }
  void drop_fresh(Node* nd) {
    static_cast<D*>(this)->detach(nd);
    using K = decltype(Node::kv.first);
    nd->kv.first.~K();
    __ftl_node_free((char*)nd, __ftl_node_bytes<Node>);
  }
};
//@section map set
template <class K, class V>
struct __ftl_tnode {
  pair<K, V> kv;
  int h;
  __ftl_tnode* l;
  __ftl_tnode* r;
  __ftl_tnode* up;
  __ftl_tnode* prev;
  __ftl_tnode* next;
};

template <class K, class C>
inline constexpr int __ftl_bsent = !is_same_v<C, less<void>> && !is_same_v<C, greater<void>> && !requires { typename C::__ftl_primary; } ? 0
    : is_same_v<C, less<K>> || is_same_v<C, less<void>>       ? 1
    : is_same_v<C, greater<K>> || is_same_v<C, greater<void>> ? 2
                                                              : 0;
template <class K>
inline constexpr bool __ftl_enum_key = is_enum_v<K> && !requires(K a) { operator<(a, a); } && !requires(K a) { operator>(a, a); };
template <class K, class V, class C = less<K>,
          bool B = ((is_arithmetic_v<K> && sizeof(K) <= 8) || __ftl_enum_key<K> || is_pointer_v<K>) && __ftl_bsent<K, C> != 0 &&
                   __builtin_ftl_fast_maps() && __SIZEOF_POINTER__ == 8>
struct __ftl_tree : __ftl_value_maker<__ftl_tree<K, V, C, B>, __ftl_tnode<K, V>, V> {
  using __ftl_relocatable = void;
  C cmp{};
  typedef __ftl_tnode<K, V> Node;
  Node* root = nullptr;
  Node* head = nullptr;
  Node* tail = nullptr;
  long n = 0;
  int height = 0;
  static int ht(Node* t) { return t ? t->h : 0; }
  Node*& parent_slot(Node* t) { return t->up ? (t->up->l == t ? t->up->l : t->up->r) : root; }
  static void fix(Node* t) {
    int a = ht(t->l), b = ht(t->r);
    t->h = (a > b ? a : b) + 1;
  }
  static Node* rotL(Node* t) {
    Node* r = t->r;
    t->r = r->l;
    if (r->l) r->l->up = t;
    r->l = t;
    r->up = t->up;
    t->up = r;
    fix(t);
    fix(r);
    return r;
  }
  static Node* rotR(Node* t) {
    Node* l = t->l;
    t->l = l->r;
    if (l->r) l->r->up = t;
    l->r = t;
    l->up = t->up;
    t->up = l;
    fix(t);
    fix(l);
    return l;
  }
  void rebalance(Node* t) {
    while (t) {
      Node* p = t->up;
      int old = t->h, a = ht(t->l), b = ht(t->r);
      if ((unsigned)(a - b + 1) > 2u) {
        Node*& lk = parent_slot(t);
        if (a > b) {
          if (ht(t->l->l) < ht(t->l->r)) t->l = rotL(t->l);
          t = rotR(t);
        } else {
          if (ht(t->r->r) < ht(t->r->l)) t->r = rotR(t->r);
          t = rotL(t);
        }
        lk = t;
        if (t->h == old) return;
      } else {
        int h = (a > b ? a : b) + 1;
        if (h == old) return;
        t->h = h;
      }
      t = p;
    }
  }
  template <bool mv = false> Node* attach(const K& k, Node* nd, Node* p, bool left, Node* lo, Node* hi) {
    if (!nd) {
      nd = (Node*)__ftl_node_make<Node>();
      __ftl_node_key<mv>(nd, __ftl_node_bytes<Node>, (void*)&nd->kv.first, k);
    }
    nd->l = nd->r = nullptr;
    nd->h = 1;
    nd->up = p;
    (p ? (left ? p->l : p->r) : root) = nd;
    nd->prev = lo;
    nd->next = hi;
    (lo ? lo->next : head) = nd;
    (hi ? hi->prev : tail) = nd;
    n++;
    rebalance(p);
    return nd;
  }
  template <bool mv = false> Node* insert(const K& k, Node* nd = nullptr) {
    Node* t = root;
    Node *p = nullptr, *lo = nullptr, *hi = nullptr;
    while (t) {
      p = t;
      if (cmp(t->kv.first, k)) { lo = t; t = t->r; }
      else { hi = t; t = t->l; }
    }
    if (hi && !cmp(k, hi->kv.first)) return hi;
    return attach<mv>(k, nd, p, p && p == hi, lo, hi);
  }
  template <bool mv = false> Node* insert_multi(const K& k, Node* nd = nullptr, bool before = false) {
    Node* t = root;
    Node *p = nullptr, *lo = nullptr, *hi = nullptr;
    while (t) {
      p = t;
      if (before ? cmp(t->kv.first, k) : !cmp(k, t->kv.first)) { lo = t; t = t->r; }
      else { hi = t; t = t->l; }
    }
    return attach<mv>(k, nd, p, p && p == hi, lo, hi);
  }
  struct place_t {
    Node *p, *lo, *hi, *eq;
  };
  template <bool multi> place_t place(const K& k) const {
    Node* t = root;
    Node *p = nullptr, *lo = nullptr, *hi = nullptr;
    while (t) {
      p = t;
      if (multi ? !cmp(k, t->kv.first) : cmp(t->kv.first, k)) { lo = t; t = t->r; }
      else { hi = t; t = t->l; }
    }
    return {p, lo, hi, !multi && hi && !cmp(k, hi->kv.first) ? hi : nullptr};
  }
  Node* attach_at(const place_t& q, Node* nd) { return attach<true>(nd->kv.first, nd, q.p, q.p && q.p == q.hi, q.lo, q.hi); }
  template <bool mv = false> Node* attach_before(const K& k, Node* nd, Node* h) {
    if (!h) return attach<mv>(k, nd, tail, false, tail, nullptr);
    if (!h->l) return attach<mv>(k, nd, h, true, h->prev, h);
    return attach<mv>(k, nd, h->prev, false, h->prev, h);
  }
  template <bool mv = false> Node* insert_hint(const K& k, Node* h, bool multi, Node* nd = nullptr) {
    if (!h) {
      if (!tail || (multi ? !cmp(k, tail->kv.first) : cmp(tail->kv.first, k))) return attach_before<mv>(k, nd, nullptr);
    } else if (multi ? !cmp(h->kv.first, k) : cmp(k, h->kv.first)) {
      if (!h->prev || (multi ? !cmp(k, h->prev->kv.first) : cmp(h->prev->kv.first, k))) return attach_before<mv>(k, nd, h);
    } else if (multi) {
      if (!h->next || !cmp(h->next->kv.first, k)) return attach_before<mv>(k, nd, h->next);
      return insert_multi<mv>(k, nd, true);
    } else if (cmp(h->kv.first, k) && (!h->next || cmp(k, h->next->kv.first))) {
      return attach_before<mv>(k, nd, h->next);
    }
    return multi ? insert_multi<mv>(k, nd) : insert<mv>(k, nd);
  }
  void detach(Node* t) {
    (t->prev ? t->prev->next : head) = t->next;
    (t->next ? t->next->prev : tail) = t->prev;
    n--;
    Node*& lk = parent_slot(t);
    if (t->l && t->r) {
      Node* s = t->next;
      Node* from = s;
      if (s->up != t) {
        from = s->up;
        from->l = s->r;
        if (s->r) s->r->up = from;
        s->r = t->r;
        t->r->up = s;
      }
      s->l = t->l;
      t->l->up = s;
      s->h = t->h;
      s->up = t->up;
      lk = s;
      rebalance(from);
    } else {
      Node* c = t->l ? t->l : t->r;
      if (c) c->up = t->up;
      lk = c;
      rebalance(t->up);
    }
  }
  void freeAll() {
    for (Node* t = tail; t;) {
      Node* nx = t->prev;
      this->freeNode(t);
      t = nx;
    }
    root = head = tail = nullptr;
    n = 0;
  }
  __ftl_tree() = default;
  explicit __ftl_tree(const C& c) : cmp(c) {}
  ~__ftl_tree() { freeAll(); }
  void clear() { freeAll(); }
  Node* clone(const Node* s) {
    if (!s) return nullptr;
    Node* l = clone(s->l);
    Node* nd = (Node*)__ftl_node_make<Node>();
    if constexpr (is_nothrow_copy_constructible_v<pair<K, V>>) new (&nd->kv) pair<K, V>(s->kv);
    else {
      __ftl_node_guard g{(char*)nd, __ftl_node_bytes<Node>};
      new (&nd->kv) pair<K, V>(s->kv);
      g.p = nullptr;
    }
    nd->h = s->h;
    nd->up = nd->next = nullptr;
    if ((nd->l = l)) l->up = nd;
    nd->prev = tail;
    (tail ? tail->next : head) = nd;
    tail = nd;
    if ((nd->r = clone(s->r))) nd->r->up = nd;
    return nd;
  }
  struct copy_guard {
    __ftl_tree* t;
    ~copy_guard() {
      if (t) t->freeAll();
    }
  };
  void assign(const __ftl_tree& o) {
    if (this == &o) return;
    freeAll();
    if constexpr (is_nothrow_copy_constructible_v<pair<K, V>>) root = clone(o.root);
    else {
      copy_guard g{this};
      root = clone(o.root);
      g.t = nullptr;
    }
    n = o.n;
  }
  long erase(const K& k, bool multi) {
    Node* t = lower(k);
    if (!t || cmp(k, t->kv.first)) return 0;
    Node* end = multi ? upper_bound_node(k) : t->next;
    long c = 0;
    while (t != end) {
      Node* nx = t->next;
      this->erase_node(t);
      c++;
      t = nx;
    }
    return c;
  }
  Node* first() const { return head; }
  Node* last() const { return tail; }
  static Node* next(const Node* x) { return x->next; }
  Node* erase_and_next(Node* x) {
    Node* nx = x->next;
    this->erase_node(x);
    return nx;
  }
  template <class T> static Node* inc(Node* x, T*&) { return x->next; }
  template <class T> static Node* dec(Node* x, T*& t) { return x ? x->prev : t->last(); }
  template <class T> static T* seed(T* t) { return t; }
  template <class Q> Node* find(const Q& k, unsigned long* = nullptr) const {
    Node* t = lower(k);
    return t && !cmp(k, t->kv.first) ? t : nullptr;
  }
  template <class Q> Node* lower(const Q& k, unsigned long* = nullptr) const {
    Node* t = root;
    Node* best = nullptr;
    while (t) {
      if (cmp(t->kv.first, k)) t = t->r;
      else { best = t; t = t->l; }
    }
    return best;
  }
  template <class Q> Node* upper_bound_node(const Q& k, unsigned long* = nullptr) const {
    Node* t = root;
    Node* best = nullptr;
    while (t) {
      if (cmp(k, t->kv.first)) { best = t; t = t->l; }
      else t = t->r;
    }
    return best;
  }
};

[[ftl::hooks(lib_map_btree = __ftl_btree)]];
template <class K, class V>
struct __ftl_bnode {
  void* leaf;
  pair<K, V> kv;
};
template <class K> union __ftl_bslot {
  K k;
  unsigned long w;
};
template <class K> struct __ftl_bpage {
  __ftl_bslot<K> key[31];
  unsigned char n;
  void* p[31];
  __ftl_bpage* up;
};
template <class K, class V, class C>
struct __ftl_btree : __ftl_value_maker<__ftl_btree<K, V, C>, __ftl_bnode<K, V>, V> {
  C cmp{};
  typedef __ftl_bnode<K, V> Node;
  typedef __ftl_bpage<K> Page;
  static constexpr int sk = __ftl_bsent<K, C>;
  static_assert(sizeof(Page) == 512 && __builtin_offsetof(Page, n) == 248 && __builtin_offsetof(Page, p) == 256
                && __builtin_offsetof(Page, up) == 504);
  Page* root = nullptr;
  Page* head = nullptr;
  Page* tail = nullptr;
  long n = 0;
  int height = 0;
  static unsigned long unused_slot_bits() {
    K s;
    if constexpr (is_pointer_v<K>) s = sk == 1 ? (K)~0ul : (K)0;
    else if constexpr (is_enum_v<K> && !is_scoped_enum_v<K> && sizeof(decltype(+K())) == sizeof(K)) {
      typedef decltype(+K()) U;
      s = (K)(sk == 1 ? numeric_limits<U>::max() : numeric_limits<U>::lowest());
    } else if constexpr (is_enum_v<K>) {
      typedef __underlying_type(K) U;
      s = (K)(sk == 1 ? numeric_limits<U>::max() : numeric_limits<U>::lowest());
    } else if constexpr (is_floating_point_v<K>) {
      s = sk == 1 ? numeric_limits<K>::infinity() : -numeric_limits<K>::infinity();
    } else {
      s = sk == 1 ? numeric_limits<K>::max() : numeric_limits<K>::lowest();
    }
    unsigned long b = 0;
    memcpy(&b, &s, sizeof(K));
    return b;
  }
  template <bool upper, class Q> long keys_before(const Page* g, long m, const Q& k) const {
    const __ftl_bslot<K>* key = g->key;
    long b;
    if constexpr (upper) {
      b = ((long)!cmp(k, key[7].k) + (long)!cmp(k, key[15].k) + (long)!cmp(k, key[23].k)) * 8;
      b += !cmp(k, key[b + 3].k) ? 4 : 0;
      b += !cmp(k, key[b + 1].k) ? 2 : 0;
      b += !cmp(k, key[b].k) ? 1 : 0;
    } else {
      b = ((long)cmp(key[7].k, k) + (long)cmp(key[15].k, k) + (long)cmp(key[23].k, k)) * 8;
      b += cmp(key[b + 3].k, k) ? 4 : 0;
      b += cmp(key[b + 1].k, k) ? 2 : 0;
      b += cmp(key[b].k, k) ? 1 : 0;
    }
    return b < m ? b : m;
  }
  template <bool upper, class Q> long locate(const Q& k, Page*& leaf) const {
    Page* g = root;
    for (int h = height;; h--) {
      long c = keys_before<upper>(g, g->n, k);
      if (h == 1) {
        leaf = g;
        return c;
      }
      g = (Page*)g->p[c > 0 ? c - 1 : 0];
    }
  }
  static Node* at(const Page* g, long i, unsigned long* h = nullptr) {
    if (i >= g->n) {
      g = (const Page*)g->p[30];
      i = 0;
      if (!g) return nullptr;
    }
    if (h) *h = (unsigned long)(i + 1) << 59;
    return (Node*)g->p[i];
  }
  template <class Q> Node* eq(const Page* g, long i, const Q& k, unsigned long* h = nullptr) const {
    if (i >= g->n) {
      g = (const Page*)g->p[30];
      i = 0;
      if (!g) return nullptr;
    }
    if (cmp(k, g->key[i].k)) return nullptr;
    if (h) *h = (unsigned long)(i + 1) << 59;
    return (Node*)g->p[i];
  }
  static int index_in_leaf(const Page* g, const Node* x) { return (int)__ftl_bt_index((void*)g, (void*)x); }
  static Node* next(const Node* x) {
    unsigned long w = 0;
    return (Node*)__ftl_bt_inc((void*)x, &w);
  }
  static Node* prev(const Node* x) {
    unsigned long w = 0;
    return (Node*)__ftl_bt_dec((void*)x, &w);
  }
  template <class T> static Node* inc(Node* x, T*& t) {
    unsigned long w = (unsigned long)t, i = w >> 59;
    const Page* g = (const Page*)x->leaf;
    if (i - 1 < (unsigned long)g->n - 1 && g->p[i - 1] == x) {
      t = (T*)(w + (1ul << 59));
      return (Node*)g->p[i];
    }
    return (Node*)__ftl_bt_inc((void*)x, (unsigned long*)(void*)&t);
  }
  template <class T> static Node* dec(Node* x, T*& t) {
    if (x) {
      unsigned long w = (unsigned long)t, i = w >> 59;
      const Page* g = (const Page*)x->leaf;
      if (i - 2 < (unsigned long)g->n - 1 && g->p[i - 1] == x) {
        t = (T*)(w - (1ul << 59));
        return (Node*)g->p[i - 2];
      }
      return (Node*)__ftl_bt_dec((void*)x, (unsigned long*)(void*)&t);
    }
    unsigned long w = (unsigned long)t & ((1ul << 59) - 1);
    const Page* g = ((T*)w)->tail;
    t = (T*)(w | (unsigned long)g->n << 59);
    return (Node*)g->p[g->n - 1];
  }
  template <class T> static T* seed(T* t) { return (T*)((unsigned long)t | 1ul << 59); }
  template <bool mv> Node* add(const K& k, Node* nd, Page* g, int i) {
    if (!nd) {
      nd = (Node*)__ftl_node_make<Node>();
      __ftl_node_key<mv>(nd, __ftl_node_bytes<Node>, (void*)&nd->kv.first, k);
    }
    unsigned long b = 0;
    memcpy(&b, &nd->kv.first, sizeof(K));
    __ftl_bt_link((void*)&root, (void*)g, i, (void*)nd, b, unused_slot_bits());
    return nd;
  }
  template <bool mv = false> Node* insert(const K& k, Node* nd = nullptr) {
    if (!root) return add<mv>(k, nd, nullptr, 0);
    Page* g;
    long i = locate<false>(k, g);
    Node* x = eq(g, i, k);
    return x ? x : add<mv>(k, nd, g, i);
  }
  template <bool mv = false> Node* insert_multi(const K& k, Node* nd = nullptr, bool before = false) {
    if (!root) return add<mv>(k, nd, nullptr, 0);
    Page* g;
    long i = before ? locate<false>(k, g) : locate<true>(k, g);
    return add<mv>(k, nd, g, i);
  }
  template <bool mv = false> Node* attach_before(const K& k, Node* nd, Node* h) {
    if (!root) return add<mv>(k, nd, nullptr, 0);
    if (!h) return add<mv>(k, nd, tail, tail->n);
    Page* g = (Page*)h->leaf;
    int i = index_in_leaf(g, h);
    if (i == 0) {
      K* s = (K*)(void*)__ftl_bt_lowsep((void*)g);
      if (s && cmp(k, *s)) *s = k;
    }
    return add<mv>(k, nd, g, i);
  }
  template <bool mv = false> Node* insert_hint(const K& k, Node* h, bool multi, Node* nd = nullptr) {
    if (!h) {
      Node* l = last();
      if (!l || (multi ? !cmp(k, l->kv.first) : cmp(l->kv.first, k))) return attach_before<mv>(k, nd, nullptr);
    } else if (multi ? !cmp(h->kv.first, k) : cmp(k, h->kv.first)) {
      Node* pv = prev(h);
      if (!pv || (multi ? !cmp(k, pv->kv.first) : cmp(pv->kv.first, k))) return attach_before<mv>(k, nd, h);
    } else if (multi) {
      Node* nx = next(h);
      if (!nx || !cmp(nx->kv.first, k)) return attach_before<mv>(k, nd, nx);
      return insert_multi<mv>(k, nd, true);
    } else if (cmp(h->kv.first, k)) {
      Node* nx = next(h);
      if (!nx || cmp(k, nx->kv.first)) return attach_before<mv>(k, nd, nx);
    }
    return multi ? insert_multi<mv>(k, nd) : insert<mv>(k, nd);
  }
  void detach(Node* t) { __ftl_bt_unlink((void*)&root, (void*)t); }
  Node* erase_and_next(Node* t) {
    Node* nx = (Node*)__ftl_bt_unlink((void*)&root, (void*)t);
    this->freeNode(t);
    return nx;
  }
  void freeAll() {
    for (Page* g = tail; g; g = (Page*)g->p[29])
      for (int i = g->n - 1; i >= 0; i--) this->freeNode((Node*)g->p[i]);
    if (root) __ftl_bt_free((void*)&root);
    head = tail = nullptr;
    n = 0;
  }
  __ftl_btree() = default;
  explicit __ftl_btree(const C& c) : cmp(c) {}
  ~__ftl_btree() { freeAll(); }
  void clear() { freeAll(); }
  void assign(const __ftl_btree& o) {
    if (this == &o) return;
    freeAll();
    for (const Page* s = o.head; s; s = (const Page*)s->p[30])
      for (int i = 0; i < s->n; i++) {
        Node* nd = (Node*)__ftl_node_make<Node>();
        if constexpr (is_nothrow_copy_constructible_v<pair<K, V>>) new (&nd->kv) pair<K, V>(((const Node*)s->p[i])->kv);
        else {
          __ftl_node_guard g{(char*)nd, __ftl_node_bytes<Node>};
          new (&nd->kv) pair<K, V>(((const Node*)s->p[i])->kv);
          g.p = nullptr;
        }
        add<false>(nd->kv.first, nd, tail, tail ? tail->n : 0);
      }
  }
  long erase(const K& k, bool multi) {
    Node* t = lower(k);
    if (!t || cmp(k, t->kv.first)) return 0;
    if (!multi) {
      this->erase_node(t);
      return 1;
    }
    Node* end = upper_bound_node(k);
    long c = 0;
    for (; t != end; c++) t = erase_and_next(t);
    return c;
  }
  Node* first() const { return root ? (Node*)head->p[0] : nullptr; }
  Node* last() const { return root ? (Node*)tail->p[tail->n - 1] : nullptr; }
  template <class Q> Node* find(const Q& k, unsigned long* h = nullptr) const {
    if (!root) return nullptr;
    Page* g;
    long i = locate<false>(k, g);
    return eq(g, i, k, h);
  }
  template <class Q> Node* lower(const Q& k, unsigned long* h = nullptr) const {
    if (!root) return nullptr;
    Page* g;
    long i = locate<false>(k, g);
    return at(g, i, h);
  }
  template <class Q> Node* upper_bound_node(const Q& k, unsigned long* h = nullptr) const {
    if (!root) return nullptr;
    Page* g;
    long i = locate<true>(k, g);
    return at(g, i, h);
  }
};

template <class K, class V, class C> struct __ftl_tree<K, V, C, true> : __ftl_btree<K, V, C> {
  using __ftl_btree<K, V, C>::__ftl_btree;
};

template <class K, class V, class Tr = __ftl_tree<K, V>, bool __c = false>
struct __ftl_map_iter {
  typename Tr::Node* p;
  const Tr* t;
  __ftl_map_iter() : p(nullptr), t(nullptr) {}
  __ftl_map_iter(typename Tr::Node* n, const Tr* tr) : p(n), t(tr) {}
  template <bool C2> requires(__c && !C2) __ftl_map_iter(const __ftl_map_iter<K, V, Tr, C2>& o) : p(o.p), t(o.t) {}
  using iterator_category = bidirectional_iterator_tag;
  using value_type = pair<const K, V>;
  using difference_type = long;
  using pointer = conditional_t<__c, const value_type*, value_type*>;
  using reference = conditional_t<__c, const value_type&, value_type&>;
  reference operator*() const { return *(value_type*)(void*)&p->kv; }
  pointer operator->() const { return (value_type*)(void*)&p->kv; }
  __ftl_map_iter& operator++() { p = Tr::inc(p, t); return *this; }
  __ftl_map_iter operator++(int) { __ftl_map_iter old = *this; p = Tr::inc(p, t); return old; }
  __ftl_map_iter& operator--() { p = Tr::dec(p, t); return *this; }
  __ftl_map_iter operator--(int) { __ftl_map_iter old = *this; --*this; return old; }
  template <bool C2> bool operator==(const __ftl_map_iter<K, V, Tr, C2>& o) const { return p == o.p; }
  template <bool C2> bool operator!=(const __ftl_map_iter<K, V, Tr, C2>& o) const { return p != o.p; }
};
template <class K, class Tr = __ftl_tree<K, __ftl_none>>
struct __ftl_set_iter {
  typename Tr::Node* p;
  const Tr* t;
  __ftl_set_iter() : p(nullptr), t(nullptr) {}
  __ftl_set_iter(typename Tr::Node* n, const Tr* tr) : p(n), t(tr) {}
  using iterator_category = bidirectional_iterator_tag;
  using value_type = K;
  using difference_type = long;
  using pointer = const K*;
  using reference = const K&;
  const K& operator*() const { return p->kv.first; }
  const K* operator->() const { return std::addressof(p->kv.first); }
  __ftl_set_iter& operator++() { p = Tr::inc(p, t); return *this; }
  __ftl_set_iter operator++(int) { __ftl_set_iter old = *this; p = Tr::inc(p, t); return old; }
  __ftl_set_iter& operator--() { p = Tr::dec(p, t); return *this; }
  __ftl_set_iter operator--(int) { __ftl_set_iter old = *this; --*this; return old; }
  bool operator==(const __ftl_set_iter& o) const { return p == o.p; }
  bool operator!=(const __ftl_set_iter& o) const { return p != o.p; }
};

//@section map set unordered_map unordered_set
template <class NA, bool = is_empty_v<NA>> struct __ftl_abox {
  union {
    NA a;
  };
  __ftl_abox() {}
  ~__ftl_abox() {}
  NA& get() const { return const_cast<NA&>(a); }
};
template <class NA> struct __ftl_abox<NA, true> {
  NA& get() const { return *(NA*)(void*)this; }
};
template <class NA> void __ftl_abox_make(NA* p) {
  if constexpr (is_empty_v<NA>) ::new ((void*)p) NA;
  else ::new ((void*)p) NA();
}
template <class P, class K, class V> concept __ftl_map_conv_ins = is_constructible_v<pair<const K, V>, P&&>
    && !is_same_v<remove_cvref_t<P>, pair<K, V>> && !is_same_v<remove_cvref_t<P>, pair<const K, V>>;
template <class K, class V, class... A>
using __ftl_kv_of = conditional_t<sizeof...(A) == 1 && !is_constructible_v<pair<K, V>, A...>, pair<const K, V>, pair<K, V>>;
template <class N, bool S, class K, class V, class... A> N* __ftl_new_node(A&&... a) {
  N* nd = (N*)__ftl_node_make<N>();
  __ftl_node_guard g{(char*)nd, __ftl_node_bytes<N>};
  if constexpr (S) new (&nd->kv.first) K(static_cast<A&&>(a)...);
  else new ((void*)&nd->kv) __ftl_kv_of<K, V, A&&...>(static_cast<A&&>(a)...);
  g.p = nullptr;
  return nd;
}
template <class K, class V, bool S, class N> struct __ftl_node_nh {
  using __ftl_lazy_class = void;
  N* __p = nullptr;
  using key_type = K;
  using mapped_type = V;
  using value_type = conditional_t<S, K, pair<const K, V>>;
  using allocator_type = allocator<value_type>;
  __ftl_node_nh() noexcept {}
  explicit __ftl_node_nh(N* p) noexcept : __p(p) {}
  __ftl_node_nh(__ftl_node_nh&& o) noexcept : __p(o.__p) { o.__p = nullptr; }
  template <class N2> requires(is_same_v<N, __ftl_tnode<K, V>> ? is_same_v<N2, __ftl_bnode<K, V>>
                                                               : is_same_v<N, __ftl_bnode<K, V>> && is_same_v<N2, __ftl_tnode<K, V>>)
  __ftl_node_nh(__ftl_node_nh<K, V, S, N2>&& o) {
    if (!o.__p) return;
    if constexpr (S) __p = __ftl_new_node<N, S, K, V>(static_cast<K&&>(o.__p->kv.first));
    else __p = __ftl_new_node<N, S, K, V>(static_cast<pair<K, V>&&>(o.__p->kv));
    o.__reset();
  }
  __ftl_node_nh& operator=(__ftl_node_nh&& o) noexcept {
    if (this != &o) {
      __reset();
      __p = o.__p;
      o.__p = nullptr;
    }
    return *this;
  }
  ~__ftl_node_nh() { __reset(); }
  void __reset() {
    if (!__p) return;
    __p->kv.~pair();
    __ftl_node_free((char*)__p, __ftl_node_bytes<N>);
    __p = nullptr;
  }
  bool empty() const noexcept { return !__p; }
  explicit operator bool() const noexcept { return __p != nullptr; }
  allocator_type get_allocator() const { return allocator_type(); }
  K& key() const requires(!S) { return __p->kv.first; }
  V& mapped() const requires(!S) { return __p->kv.second; }
  K& value() const requires(S) { return __p->kv.first; }
  void swap(__ftl_node_nh& o) noexcept { std::swap(__p, o.__p); }
  friend void swap(__ftl_node_nh& a, __ftl_node_nh& b) noexcept { a.swap(b); }
};
template <class It, class N> struct __ftl_insert_return {
  using __ftl_lazy_class = void;
  It position;
  bool inserted;
  N node;
};
struct __ftl_no_mlf {
  constexpr __ftl_no_mlf(float) {}
};
constexpr unsigned long __ftl_range_room(unsigned long n, unsigned long d, bool multi) {
  unsigned long cap = n > 16384 ? n : 16384;
  return n + (multi || d < cap ? d : cap);
}
template <class K, class V, class Idx, class I, class CI, bool __multi, bool __set, class C, class E = __ftl_none>
struct __ftl_assoc {
  using __ftl_lazy_members = void;
  static constexpr bool __ord = is_same_v<E, __ftl_none>;
  using __ftl_relocatable = void;
  typedef Idx Core;
  typedef typename Core::Node Node;
  Core t;
  __ftl_no_unique_address conditional_t<__ord, __ftl_no_mlf, float> __mlf = 1.0f;
  typedef K key_type;
  typedef unsigned long size_type;
  typedef long difference_type;
  typedef conditional_t<__set, K, pair<const K, V>> __ftl_vt;
  typedef __ftl_vt& reference;
  typedef const __ftl_vt& const_reference;
  typedef __ftl_vt* pointer;
  typedef const __ftl_vt* const_pointer;
  typedef I iterator;
  typedef CI const_iterator;
  typedef __ftl_node_nh<K, V, __set, Node> node_type;
  typedef __ftl_insert_return<I, node_type> insert_return_type;
  I mk(Node* p) const {
    I it;
    it.p = p;
    if constexpr (__ord) it.t = &t;
    return it;
  }
  CI mkc(Node* p) const {
    CI it;
    it.p = p;
    if constexpr (__ord) it.t = &t;
    return it;
  }
  I mk(Node* p, unsigned long h) const { I it; it.p = p; it.t = (const Core*)((unsigned long)&t | h); return it; }
  CI mkc(Node* p, unsigned long h) const { CI it; it.p = p; it.t = (const Core*)((unsigned long)&t | h); return it; }
  static const K& key_of(const K& k) { return k; }
  template <class A, class B> static const K& key_of(const pair<A, B>& kv) { return kv.first; }
  template <class X> pair<I, bool> __put_copy(const X& v, Node* h = nullptr, bool hinted = false) {
    long before = t.n;
    const K& k = key_of(v);
    Node* nd;
    if constexpr (!__ord) nd = t.insert(k, __multi, h);
    else nd = hinted ? t.insert_hint(k, h, __multi) : __multi ? t.insert_multi(k) : t.insert(k);
    bool added = t.n != before;
    if constexpr (!__set) {
      if (added) {
        if constexpr (is_nothrow_copy_constructible_v<V>) new (&nd->kv.second) V(v.second);
        else t.make_value(nd, v.second);
      }
    }
    return pair<I, bool>(mk(nd), added);
  }
  template <class... X> pair<I, bool> __put_conv(Node* h, bool hinted, X&&... a) {
    if constexpr (sizeof...(X) == 1 && (is_same_v<X, pair<const K, V>> && ...))
      return __put_move<false>(a..., h, hinted);
    else {
      using T = conditional_t<__set, K, __ftl_kv_of<K, V, X&&...>>;
      T x(static_cast<X&&>(a)...);
      return __put_move<!is_same_v<T, pair<const K, V>>>(x, h, hinted);
    }
  }
  template <class X> pair<I, bool> __put_lv(X& v, Node* h = nullptr, bool hinted = false) {
    return __put_copy(*(const conditional_t<__set, K, pair<K, V>>*)(const void*)&v, h, hinted);
  }
  template <bool mvk = true, class X> pair<I, bool> __put_move(X& v, Node* h = nullptr, bool hinted = false) {
    long before = t.n;
    const K& k = key_of(v);
    Node* nd;
    if constexpr (!__ord) nd = t.template insert<mvk>(k, __multi, h);
    else nd = hinted ? t.template insert_hint<mvk>(k, h, __multi)
              : __multi ? t.template insert_multi<mvk>(k)
                        : t.template insert<mvk>(k);
    bool added = t.n != before;
    if constexpr (!__set) {
      if (added) {
        if constexpr (is_nothrow_move_constructible_v<V>) new (&nd->kv.second) V(std::move(v.second));
        else t.make_value(nd, std::move(v.second));
      }
    }
    return pair<I, bool>(mk(nd), added);
  }
  template <class It, class S, class... B> void __put_range(It f, S l, B... counted) {
    using R = remove_cvref_t<decltype(*f)>;
    using X = conditional_t<__set, K, pair<K, V>>;
    if constexpr (sizeof...(B) && requires { l - f; })
      if ((counted && ...) && l - f > 0) t.reserve(__ftl_range_room(t.n, (unsigned long)(l - f), __multi));
    for (; f != l; ++f) {
      if constexpr (is_lvalue_reference_v<decltype(*f)> && (is_same_v<R, X> || (!__set && is_same_v<R, pair<const K, V>>))) {
        __put_copy(*f, nullptr, true);
      } else if constexpr (is_constructible_v<X, decltype(*f)> && is_move_constructible_v<X>) {
        X x(*f);
        __put_move(x, nullptr, true);
      } else {
        __emplace_node(*f);
      }
    }
  }
  template <class R> void insert_range(R&& r) {
    if constexpr (__ord) __put_range(__ftl_rb(r), __ftl_re(r));
    else __put_range(__ftl_rb(r), __ftl_re(r), true);
  }
  __ftl_assoc() noexcept(is_nothrow_default_constructible_v<C> && is_nothrow_default_constructible_v<E>) {}
  explicit __ftl_assoc(const C& c) : t(c) {}
  __ftl_assoc(const C& h, const E& e) : t(h, e) {}
  __ftl_assoc(const __ftl_assoc& o) requires(__ord) : t(o.t.cmp) { t.assign(o.t); }
  __ftl_assoc(const __ftl_assoc& o) requires(!__ord) : t(o.t.__h, o.t.__e), __mlf(o.__mlf) {
    t.ls = o.t.ls;
    t.assign(o.t);
  }
  __ftl_assoc(__ftl_assoc&& o) noexcept(is_nothrow_copy_constructible_v<C>) requires(__ord) : t(o.t.cmp) {
    __ftl_adl_swap(t, o.t);
  }
  __ftl_assoc(__ftl_assoc&& o) noexcept(is_nothrow_copy_constructible_v<C> && is_nothrow_copy_constructible_v<E>)
    requires(!__ord) : t(o.t.__h, o.t.__e), __mlf(o.__mlf) {
    __ftl_adl_swap(t, o.t);
    o.t.ls = t.ls;
  }
  __ftl_assoc& operator=(const __ftl_assoc& o) {
    if constexpr (!__ord) {
      if constexpr (is_copy_assignable_v<C>) t.__h = o.t.__h;
      if constexpr (is_copy_assignable_v<E>) t.__e = o.t.__e;
      if (this != &o) {
        __mlf = o.__mlf;
        t.ls = o.t.ls;
      }
    } else t.cmp = o.t.cmp;
    if constexpr (!__ord) t.assign_reusing(o.t);
    else t.assign(o.t);
    return *this;
  }
  __ftl_assoc& operator=(__ftl_assoc&& o) noexcept(is_nothrow_move_assignable_v<C> && is_nothrow_move_assignable_v<E>) {
    if (this != &o) {
      t.clear();
      __ftl_adl_swap(t, o.t);
      if constexpr (!__ord) {
        auto f = __mlf;
        __mlf = o.__mlf;
        o.__mlf = f;
      }
    }
    return *this;
  }
  template <class O> requires(is_base_of_v<__ftl_assoc, O> && !is_const_v<O>)
  void swap(O& o) noexcept(is_nothrow_swappable_v<C> && is_nothrow_swappable_v<E>) {
    __ftl_adl_swap(t, o.t);
    if constexpr (!__ord) {
      auto f = __mlf;
      __mlf = o.__mlf;
      o.__mlf = f;
    }
  }
  unsigned long size() const { return t.n; }
  bool empty() const { return t.n == 0; }
  void clear() { t.clear(); }
  I begin() {
    I it = mk(t.first());
    if constexpr (__ord) it.t = Core::seed(it.t);
    return it;
  }
  I end() { return mk(nullptr); }
  CI begin() const {
    CI it = mkc(t.first());
    if constexpr (__ord) it.t = Core::seed(it.t);
    return it;
  }
  CI end() const { return mkc(nullptr); }
  CI cbegin() const { return begin(); }
  CI cend() const { return end(); }
  auto begin(unsigned long i) requires(!__ord) { return __ftl_ulocal_iter<I, Core>(mk(t.localFirst(i)), &t, i); }
  auto end(unsigned long i) requires(!__ord) { return __ftl_ulocal_iter<I, Core>(mk(nullptr), &t, i); }
  auto begin(unsigned long i) const requires(!__ord) { return __ftl_ulocal_iter<CI, Core>(mkc(t.localFirst(i)), &t, i); }
  auto end(unsigned long i) const requires(!__ord) { return __ftl_ulocal_iter<CI, Core>(mkc(nullptr), &t, i); }
  auto cbegin(unsigned long i) const requires(!__ord) { return begin(i); }
  auto cend(unsigned long i) const requires(!__ord) { return end(i); }
  __ftl_rev_it<I> rbegin() requires(__ord) { return __ftl_rev_it<I>(end()); }
  __ftl_rev_it<I> rend() requires(__ord) { return __ftl_rev_it<I>(begin()); }
  __ftl_rev_it<CI> rbegin() const requires(__ord) { return __ftl_rev_it<CI>(end()); }
  __ftl_rev_it<CI> rend() const requires(__ord) { return __ftl_rev_it<CI>(begin()); }
  __ftl_rev_it<CI> crbegin() const requires(__ord) { return rbegin(); }
  __ftl_rev_it<CI> crend() const requires(__ord) { return rend(); }
  static constexpr bool __transp = requires { typename C::is_transparent; } && (__ord || requires { typename E::is_transparent; });
  template <class Q> static constexpr bool __is_key_like() {
    if constexpr (is_same_v<Q, K> || __transp) return true;
    else if constexpr (__ord) return false;
    else if constexpr (Core::template __chars_probe<Q>) return is_convertible_v<const Q&, K>;
    else return false;
  }
  template <class Q> static constexpr bool __key_like = __is_key_like<Q>();
  template <class Q> requires(__key_like<Q>) I find(const Q& k) {
    if constexpr (!__ord) return mk(t.__findq(k));
    else {
      unsigned long h = 0;
      Node* p = t.find(k, &h);
      return mk(p, h);
    }
  }
  I find(const K& k) {
    if constexpr (!__ord) return mk(t.find(k));
    else {
      unsigned long h = 0;
      Node* p = t.find(k, &h);
      return mk(p, h);
    }
  }
  template <class Q> requires(__key_like<Q>) CI find(const Q& k) const {
    if constexpr (!__ord) return mkc(t.__findq(k));
    else {
      unsigned long h = 0;
      Node* p = t.find(k, &h);
      return mkc(p, h);
    }
  }
  CI find(const K& k) const {
    if constexpr (!__ord) return mkc(t.find(k));
    else {
      unsigned long h = 0;
      Node* p = t.find(k, &h);
      return mkc(p, h);
    }
  }
  I lower_bound(const K& k) requires(__ord) { unsigned long h = 0; Node* p = t.lower(k, &h); return mk(p, h); }
  I upper_bound(const K& k) requires(__ord) { unsigned long h = 0; Node* p = t.upper_bound_node(k, &h); return mk(p, h); }
  CI lower_bound(const K& k) const requires(__ord) { unsigned long h = 0; Node* p = t.lower(k, &h); return mkc(p, h); }
  CI upper_bound(const K& k) const requires(__ord) { unsigned long h = 0; Node* p = t.upper_bound_node(k, &h); return mkc(p, h); }
  template <class Q> requires(__ord && !is_same_v<Q, K> && __key_like<Q>)
  I lower_bound(const Q& k) { unsigned long h = 0; Node* p = t.lower(k, &h); return mk(p, h); }
  template <class Q> requires(__ord && !is_same_v<Q, K> && __key_like<Q>)
  I upper_bound(const Q& k) { unsigned long h = 0; Node* p = t.upper_bound_node(k, &h); return mk(p, h); }
  template <class Q> requires(__ord && !is_same_v<Q, K> && __key_like<Q>)
  CI lower_bound(const Q& k) const { unsigned long h = 0; Node* p = t.lower(k, &h); return mkc(p, h); }
  template <class Q> requires(__ord && !is_same_v<Q, K> && __key_like<Q>)
  CI upper_bound(const Q& k) const { unsigned long h = 0; Node* p = t.upper_bound_node(k, &h); return mkc(p, h); }
  static constexpr bool __one = !__multi && !__transp;
  template <class Q> Node* __range_hi(const Q& k, Node* lo) const {
    if constexpr (__one) return lo && !t.cmp(k, lo->kv.first) ? Core::next(lo) : lo;
    else return t.upper_bound_node(k);
  }
  template <class Q> requires(__ord ? __key_like<Q> : __transp) pair<I, I> equal_range(const Q& k) {
    if constexpr (!__ord) {
      Node* p = t.findT(k);
      if (!p) return pair<I, I>(mk(nullptr), mk(nullptr));
      return pair<I, I>(mk(p), mk(__multi ? t.groupEnd(p) : p->next));
    } else {
      unsigned long h = 0;
      Node* lo = t.lower(k, &h);
      return pair<I, I>(mk(lo, h), mk(__range_hi(k, lo)));
    }
  }
  template <class Q> requires(__ord ? __key_like<Q> : __transp) pair<CI, CI> equal_range(const Q& k) const {
    if constexpr (!__ord) {
      pair<I, I> r = const_cast<__ftl_assoc*>(this)->equal_range(k);
      return pair<CI, CI>(r.first, r.second);
    } else {
      unsigned long h = 0;
      Node* lo = t.lower(k, &h);
      return pair<CI, CI>(mkc(lo, h), mkc(__range_hi(k, lo)));
    }
  }
  pair<I, I> equal_range(const K& k) {
    if constexpr (!__ord) {
      Node* p = t.find(k);
      if (!p) return pair<I, I>(mk(nullptr), mk(nullptr));
      return pair<I, I>(mk(p), mk(__multi ? t.groupEnd(p) : p->next));
    } else return equal_range<K>(k);
  }
  pair<CI, CI> equal_range(const K& k) const {
    if constexpr (!__ord) {
      pair<I, I> r = const_cast<__ftl_assoc*>(this)->equal_range(k);
      return pair<CI, CI>(r.first, r.second);
    } else return equal_range<K>(k);
  }
  template <class Q> requires(__key_like<Q>) unsigned long count(const Q& k) const {
    if constexpr (!__ord) {
      if constexpr ((Core::template __chars_probe<Q> || __transp) && !__multi) return t.__findq(k) ? 1 : 0;
      else if constexpr (__transp) {
        Node* p = t.findT(k);
        unsigned long c = 0;
        if (p)
          for (Node* e = t.groupEnd(p); p != e; p = p->next) c++;
        return c;
      } else return count(K(k));
    } else {
      if constexpr (!is_same_v<Q, K> && !__one) {
        unsigned long c = 0;
        for (Node* p = t.lower(k); p && !t.cmp(k, p->kv.first); p = Core::next(p)) c++;
        return c;
      }
      Node* p = t.find(k);
      if (!__multi || !p) return p ? 1 : 0;
      unsigned long c = 0;
      for (; p && !t.cmp(k, p->kv.first); p = Core::next(p)) c++;
      return c;
    }
  }
  unsigned long count(const K& k) const {
    if constexpr (!__ord) {
      Node* p = t.find(k);
      if (!__multi || !p) return p ? 1 : 0;
      unsigned long c = 0;
      for (Node* e = t.groupEnd(p); p != e; p = p->next) c++;
      return c;
    } else return count<K>(k);
  }
  template <class Q> requires(__key_like<Q>) bool contains(const Q& k) const {
    if constexpr (!__ord) return t.__findq(k) != nullptr;
    else return t.find(k) != nullptr;
  }
  bool contains(const K& k) const { return t.find(k) != nullptr; }
  unsigned long erase(const K& k) { return (unsigned long)t.erase(k, __multi); }
  template <class Q> static constexpr bool __het_probe = __transp && !is_same_v<remove_cvref_t<Q>, K>
      && !is_convertible_v<Q, I> && !is_convertible_v<Q, CI>;
  template <class Q> requires(__het_probe<Q>) unsigned long erase(Q&& k) {
    if constexpr (!__ord) {
      unsigned long n = 0;
      Node* p = t.findT(k);
      for (Node* e = !p ? p : __multi ? t.groupEnd(p) : p->next; p != e; n++) {
        Node* nx = p->next;
        t.erase_node(p);
        p = nx;
      }
      return n;
    } else if constexpr (is_same_v<K, string> && is_same_v<C, less<>> && is_convertible_v<Q, string_view>) {
      return (unsigned long)t.erase(K(string_view(k)), __multi);
    } else {
      unsigned long n = 0;
      for (Node* p = t.lower(k); p && !t.cmp(k, p->kv.first); n++) p = t.erase_and_next(p);
      return n;
    }
  }
  template <class Q> requires(__het_probe<Q>) node_type extract(Q&& k) {
    Node* p;
    if constexpr (!__ord) p = t.__findq(k);
    else p = t.find(k);
    if (!p) return node_type();
    return extract(mk(p));
  }
//@cuda
  I erase(CI it) {
//@else
  I erase(const CI& it) {
//@end-cuda
    if constexpr (__ord) return mk(t.erase_and_next(it.p));
    else {
      Node* nx = it.p->next;
      t.erase_node(it.p);
      return mk(nx);
    }
  }
//@cuda
  I erase(I it) requires(!is_same_v<I, CI>) { return erase(CI(it)); }
//@else
  I erase(const I& it) requires(!is_same_v<I, CI>) { return erase(CI(it)); }
//@end-cuda
  I erase(CI f, const CI& l) {
    while (f.p != l.p) f = erase(f);
    return mk(f.p);
  }
  template <class P> long __erase_if(P& pr) {
    long c = 0;
    if constexpr (__ord) {
      for (CI it = begin(); it.p;) {
        Node* q = it.p;
        bool dead;
        if constexpr (__set) dead = pr(static_cast<const K&>(q->kv.first));
        else dead = pr(*(pair<const K, V>*)(void*)&q->kv);
        if (dead) {
          it = erase(it);
          c++;
        } else {
          ++it;
        }
      }
    } else {
      for (Node* q = t.first(); q;) {
        Node* nx = q->next;
        bool dead;
        if constexpr (__set) dead = pr(static_cast<const K&>(q->kv.first));
        else dead = pr(*(pair<const K, V>*)(void*)&q->kv);
        if (dead) {
          t.erase_node(q);
          c++;
        }
        q = nx;
      }
    }
    return c;
  }
  node_type extract(const CI& it) {
    t.detach(it.p);
    return node_type(it.p);
  }
  node_type extract(const K& k) {
    Node* p = t.find(k);
    if (!p) return node_type();
    return extract(mk(p));
  }
  insert_return_type __reinsert(node_type& nh, Node* h = nullptr, bool hint = false) {
    insert_return_type r{mk(nullptr), false, node_type()};
    if (!nh.__p) return r;
    Node* got;
    if constexpr (!__ord) got = t.insertNode(nh.__p, __multi, h);
    else got = hint ? t.template insert_hint<true>(nh.__p->kv.first, h, __multi, nh.__p)
               : __multi ? t.template insert_multi<true>(nh.__p->kv.first, nh.__p)
                         : t.template insert<true>(nh.__p->kv.first, nh.__p);
    r.position = mk(got);
    r.inserted = got == nh.__p;
    if (r.inserted) nh.__p = nullptr;
    return r;
  }
  template <class... A> insert_return_type __emplace_node(A&&... a) {
    if constexpr (!__ord) {
      Node* nd = t.template make_node<__set>(static_cast<A&&>(a)...);
      Node* got = t.insertMade(nd, __multi);
      if (got != nd) t.drop_node(nd);
      return insert_return_type{mk(got), got == nd, node_type()};
    } else {
      node_type nh(__ftl_new_node<Node, __set, K, V>(static_cast<A&&>(a)...));
      return __reinsert(nh);
    }
  }
  template <class... A> insert_return_type __emplace_node_hint(Node* h, A&&... a) {
    node_type nh(__ftl_new_node<Node, __set, K, V>(static_cast<A&&>(a)...));
    return __reinsert(nh, h, true);
  }
  template <class O> void merge(O& o) {
    if ((const void*)&o == (const void*)this) return;
    if constexpr (!__ord) {
      Node* last = nullptr;
      for (auto* q = o.t.first(); q;) {
        auto* nx = q->next;
        if constexpr (!is_same_v<decltype(q), Node*>) {
          unsigned long c = t.code(q->kv.first);
          Node* f = t.findCode(q->kv.first, c);
          if (__multi || !f) {
            t.grow();
            Node* nd;
            if constexpr (__set) nd = t.template make_node<true>(static_cast<K&&>(q->kv.first));
            else nd = t.template make_node<false>(static_cast<decltype(q->kv)&&>(q->kv));
            o.t.erase_node(q);
            t.insertNodeAt(nd, c, f);
          }
        } else if constexpr (requires { t.insertNodeAt(q, 0UL, q); }) {
          unsigned long c;
          if constexpr (is_same_v<decltype(o.t.__h), C>) c = t.codeFrom(q);
          else c = t.code(q->kv.first);
          Node* f = t.n ? t.findCode(q->kv.first, c) : nullptr;
          if (__multi || !f) {
            last = t.__near(f, last, q->kv.first);
            t.grow();
            o.t.detach(q);
            t.insertNodeAt(q, c, f, last), last = q;
          }
        } else if (__multi || !t.find(q->kv.first)) {
          o.t.detach(q);
          t.insertNode(q, __multi);
        }
        q = nx;
      }
    } else if constexpr (!is_same_v<typename O::Node, Node>) {
      for (auto it = o.begin(); it.p;)
        if (__multi || !t.find(key_of(*it))) {
          __emplace_node(static_cast<__ftl_vt&&>(const_cast<__ftl_vt&>(*it)));
          it = o.erase(it);
        } else ++it;
    } else
      for (auto it = o.begin(); it.p;) {
        Node* p = it.p;
        ++it;
        if constexpr (requires { t.template place<true>(p->kv.first); }) {
          auto q = t.template place<__multi>(p->kv.first);
          if (!q.eq) {
            o.t.detach(p);
            t.attach_at(q, p);
          }
          continue;
        }
        if (__multi || !t.find(p->kv.first)) {
          o.t.detach(p);
          if (__multi) t.template insert_multi<true>(p->kv.first, p);
          else t.template insert<true>(p->kv.first, p);
        }
      }
  }
  template <class O> void merge(O&& o) { merge(o); }
  bool __eq(const __ftl_assoc& b) const {
    const __ftl_assoc& a = *this;
    if (a.t.n != b.t.n) return false;
    auto same = [](const Node* x, const Node* y) {
      if constexpr (__set) return bool(x->kv.first == y->kv.first);
      else return x->kv.first == y->kv.first && x->kv.second == y->kv.second;
    };
    Node* y = b.t.first();
    auto at = [&](const Node* p) {
      return y && b.t.__eq(y->kv.first, p->kv.first) ? y : b.t.findCode(p->kv.first, b.t.codeFrom(p));
    };
    if constexpr (__multi) {
      for (Node *p = a.t.first(), *pe; p; p = pe) {
        Node* q = at(p);
        if (!q) return false;
        Node* qe = b.t.groupEnd(q);
        pe = a.t.groupEnd(p);
        y = qe;
        while (p != pe && q != qe && same(p, q)) {
          p = p->next;
          q = q->next;
        }
        long n = 0;
        for (Node* x = p; x != pe; x = x->next) n++;
        for (Node* x = q; x != qe; x = x->next) n--;
        if (n) return false;
        for (Node* x = p; x != pe; x = x->next) {
          Node* prev = p;
          while (prev != x && !same(prev, x)) prev = prev->next;
          if (prev != x) continue;
          long c = 1;
          for (Node* z = x->next; z != pe; z = z->next) c += same(z, x);
          for (Node* z = q; z != qe; z = z->next) c -= same(z, x);
          if (c) return false;
        }
      }
    } else {
      for (Node* p = a.t.first(); p; p = p->next) {
        Node* q = at(p);
        if (!q || !same(q, p)) return false;
        y = q->next;
      }
    }
    return true;
  }
};
//@section map set

#define __FTL_ASSOC_CTORS(X)                                                                                           \
  typedef Cmp key_compare;                                                                                             \
  typedef __ftl_rev_it<iterator> reverse_iterator;                                                                     \
  typedef __ftl_rev_it<const_iterator> const_reverse_iterator;                                                         \
  Cmp key_comp() const { return this->t.cmp; }                                                                         \
  unsigned long max_size() const { \
    return ~0UL / (4 * sizeof(void*) + ((sizeof(typename B::__ftl_vt) + 7) & ~7UL));                                   \
  }                                                                                                                    \
  X() noexcept(is_nothrow_default_constructible_v<Cmp>) {}                                                             \
  explicit X(const Cmp& c) : B(c) {}                                                                                   \
  using allocator_type = allocator<value_type>;                                                                        \
  allocator_type get_allocator() const noexcept { return {}; }                                                         \
  explicit X(const allocator_type&) noexcept {}                                                                        \
  X(const Cmp& c, const allocator_type&) : B(c) {}                                                                     \
  template <class It> X(It f, It l, const allocator_type&) : X(f, l) {}                                                \
  template <class It> X(It f, It l, const Cmp& c, const allocator_type&) : X(f, l, c) {}                               \
  X(initializer_list<value_type> il, const allocator_type&) : X(il) {}                                                 \
  X(initializer_list<value_type> il, const Cmp& c, const allocator_type&) : X(il, c) {}                                \
  X(const X& o, const type_identity_t<allocator_type>&) : X(o) {}                                                      \
  X(X&& o, const type_identity_t<allocator_type>&) : X(static_cast<X&&>(o)) {}                                         \
  template <class R> requires __ftl_compat_range<R, value_type> X(from_range_t, R&& r, const allocator_type&) : X(from_range, static_cast<R&&>(r)) {}             \
  template <class It> X(It f, It l) { this->__put_range(f, l); }                                                       \
  template <class It> X(It f, It l, const Cmp& c) : B(c) { this->__put_range(f, l); }                                  \
  template <class R> requires __ftl_compat_range<R, value_type> X(from_range_t, R&& r, const Cmp& c = Cmp()) : B(c) {                                             \
    this->__put_range(__ftl_rb(r), __ftl_re(r));                                                                       \
  }                                                                                                                    \
  X& operator=(initializer_list<value_type> il) { \
    this->clear();                                                                                                     \
    this->__put_range(il.begin(), il.end());                                                                           \
    return *this;                                                                                                      \
  }
#define __FTL_MAP_LIST_CTORS(X)                                                                                        \
  template <class P> X(initializer_list<P> il) {                                                                       \
    for (const P& kv : il) this->__put_copy(pair<K, V>(kv.first, kv.second), nullptr, true);                           \
  }                                                                                                                    \
  template <class P> X(initializer_list<P> il, const Cmp& c) : B(c) {                                                  \
    for (const P& kv : il) this->__put_copy(pair<K, V>(kv.first, kv.second), nullptr, true);                           \
  }                                                                                                                    \
  X(initializer_list<pair<K, V>> il) {                                                                                 \
    for (const pair<K, V>& kv : il) this->__put_copy(kv, nullptr, true);                                               \
  }                                                                                                                    \
  X(initializer_list<pair<K, V>> il, const Cmp& c) : B(c) {                                                            \
    for (const pair<K, V>& kv : il) this->__put_copy(kv, nullptr, true);                                               \
  }
template <class K, class V, class Cmp, class Tag> struct __ftl_map_value_compare {
  Cmp comp;
  bool operator()(const pair<const K, V>& a, const pair<const K, V>& b) const { return comp(a.first, b.first); }
};
#define __FTL_MAP_INSERTS                                                                                              \
  iterator insert(const_iterator h, const pair<K, V>& kv) { return this->__put_copy(kv, h.p, true).first; }            \
  iterator insert(const_iterator h, pair<K, V>&& kv) { return this->__put_move(kv, h.p, true).first; }                 \
  iterator insert(iterator h, const pair<K, V>& kv) { return this->__put_copy(kv, h.p, true).first; }                  \
  iterator insert(iterator h, pair<K, V>&& kv) { return this->__put_move(kv, h.p, true).first; }                       \
  template <class H, class Q> requires(is_convertible_v<H, const_iterator> && is_same_v<remove_cvref_t<Q>, pair<const K, V>>) \
  iterator insert(H h, Q&& kv) { \
    if constexpr (is_lvalue_reference_v<Q>) return this->__put_lv(kv, const_iterator(h).p, true).first;               \
    else return this->__put_conv(const_iterator(h).p, true, static_cast<Q&&>(kv)).first;                              \
  }                                                                                                                    \
  template <class It> void insert(It f, It l) {                                                                        \
    this->__put_range(f, l);                                                                                           \
  }                                                                                                                    \
  void insert(initializer_list<pair<K, V>> il) {                                                                       \
    for (const pair<K, V>& kv : il) this->__put_copy(kv, nullptr, true);                                               \
  }                                                                                                                    \
  template <class Il> requires(is_same_v<Il, initializer_list<value_type>>) \
  void insert(const Il& il) { this->__put_range(il.begin(), il.end()); }                                               \
  typedef __ftl_map_value_compare<K, V, Cmp, B> value_compare;                                                       \
  value_compare value_comp() const { return value_compare{this->t.cmp}; }
#define __FTL_SET_INSERTS                                                                                              \
  iterator insert(const_iterator h, const K& k) { return this->__put_copy(k, h.p, true).first; }                       \
  iterator insert(const_iterator h, K&& k) { return this->__put_move(k, h.p, true).first; }                            \
  template <class It> void insert(It f, It l) {                                                                        \
    this->__put_range(f, l);                                                                                           \
  }                                                                                                                    \
  void insert(initializer_list<K> il) {                                                                                \
    for (const K& k : il) this->__put_copy(k, nullptr, true);                                                          \
  }                                                                                                                    \
  Cmp value_comp() const { return this->t.cmp; }
template <class K, class V, class Cmp = less<K>, class A = allocator<pair<const K, V>>> class map;
#define __FTL_MAP_BODY(X)                                                                                              \
  pair<iterator, bool> insert(const pair<K, V>& kv) { return this->__put_copy(kv); }                                   \
  pair<iterator, bool> insert(pair<K, V>&& kv) { return this->__put_move(kv); } \
 \
  template <class Q> requires(is_same_v<Q, pair<K, V>> || is_same_v<remove_cvref_t<Q>, pair<const K, V>>) \
  pair<iterator, bool> insert(Q&& kv) {                                                                                \
    if constexpr (is_lvalue_reference_v<Q>) return this->__put_lv(kv);                                                 \
    else if constexpr (is_same_v<Q, pair<K, V>>) return this->__put_move(kv);                                          \
    else return this->__put_conv(nullptr, false, static_cast<Q&&>(kv));                                                \
  }                                                                                                                    \
  template <class P> requires __ftl_map_conv_ins<P, K, V> pair<iterator, bool> insert(P&& p) {                         \
 \
    if constexpr (requires { get<1>(static_cast<P&&>(p)); }) return emplace(get<0>(static_cast<P&&>(p)), get<1>(static_cast<P&&>(p))); \
    else {                                                                                                             \
      return this->__put_conv(nullptr, false, static_cast<P&&>(p));                                                    \
    }                                                                                                                  \
  }                                                                                                                    \
  template <class H, class P> requires(__ftl_map_conv_ins<P, K, V> && is_convertible_v<H, const_iterator>) iterator insert(H h, P&& p) { \
    return this->__put_conv(const_iterator(h).p, true, static_cast<P&&>(p)).first;                                     \
  }                                                                                                                    \
  __FTL_MAP_INSERTS                                                                                                    \
  typename B::insert_return_type insert(node_type&& nh) {                                                              \
    typename B::insert_return_type r = this->__reinsert(nh);                                                           \
    if (!r.inserted) r.node = static_cast<node_type&&>(nh);                                                            \
    return r;                                                                                                          \
  }                                                                                                                    \
  iterator insert(const_iterator h, node_type&& nh) { return this->__reinsert(nh, h.p, true).position; }               \
  template <class P> requires is_constructible_v<pair<const K, V>, P&&> pair<iterator, bool> emplace(P&& p) {          \
    if constexpr (is_same_v<P, pair<const K, V>>)  \
      if (auto i = this->find(p.first); i != this->end()) {                                                           \
        pair<K, V> drop(static_cast<P&&>(p));                                                                         \
        return pair<iterator, bool>(i, false);                                                                         \
      }                                                                                                                \
    return insert(static_cast<P&&>(p));                                                                                \
  }                                                                                                                    \
  pair<iterator, bool> emplace() { auto r = this->__emplace_node(); return {r.position, r.inserted}; }                 \
 \
 \
  template <class A, class C> pair<iterator, bool> emplace(A&& a, C&& b) {                                             \
    if constexpr (is_same_v<remove_cvref_t<A>, K>) {                                                                   \
      long before = this->t.n;                                                                                         \
      Node* nd = this->t.template insert<is_same_v<A, K>>(a); \
      if (this->t.n == before) return pair<iterator, bool>(this->mk(nd), false);                                       \
      this->t.__make_kv(nd, static_cast<C&&>(b)); \
      return pair<iterator, bool>(this->mk(nd), true);                                                                 \
    } else {                                                                                                           \
      typename B::insert_return_type r = this->__emplace_node(static_cast<A&&>(a), static_cast<C&&>(b));               \
      return pair<iterator, bool>(r.position, r.inserted);                                                             \
    }                                                                                                                  \
  }                                                                                                                    \
  template <class TA, class TB> pair<iterator, bool> emplace(piecewise_construct_t, TA ta, TB tb) {                    \
    typename B::insert_return_type r = this->__emplace_node(piecewise_construct, static_cast<TA&&>(ta), static_cast<TB&&>(tb)); \
    return pair<iterator, bool>(r.position, r.inserted);                                                               \
  }                                                                                                                    \
  template <class... A> iterator emplace_hint(const_iterator h, A&&... a) {                                            \
    return this->__emplace_node_hint(h.p, static_cast<A&&>(a)...).position;                                            \
  }                                                                                                                    \
  V& operator[](const K& k) {                                                                                          \
    long before = this->t.n;                                                                                           \
    Node* nd = this->t.insert(k);                                                                                      \
    if (this->t.n != before) this->t.make_value(nd);                                                                   \
    return nd->kv.second;                                                                                              \
  }                                                                                                                    \
  V& operator[](K&& k) {                                                                                               \
    long before = this->t.n;                                                                                           \
    Node* nd = this->t.template insert<true>(k);                                                                       \
    if (this->t.n != before) this->t.make_value(nd);                                                                   \
    return nd->kv.second;                                                                                              \
  }                                                                                                                    \
  V& at(const K& k) {                                                                                                  \
    Node* p = this->t.find(k);                                                                                         \
    if (!p) throw out_of_range("map::at");                                                                             \
    return p->kv.second;                                                                                               \
  }                                                                                                                    \
  const V& at(const K& k) const { return const_cast<X*>(this)->at(k); }                                                \
  template <class... A> pair<iterator, bool> try_emplace(const K& a, A&&... b) { \
    long before = this->t.n;                                                                                           \
    Node* nd = this->t.insert(a);                                                                                      \
    bool added = this->t.n != before;                                                                                  \
    if (added) this->t.make_value(nd, static_cast<A&&>(b)...);                                                         \
    return pair<iterator, bool>(this->mk(nd), added);                                                                  \
  }                                                                                                                    \
  template <class... A> pair<iterator, bool> try_emplace(K&& a, A&&... b) { \
    long before = this->t.n;                                                                                           \
    Node* nd = this->t.template insert<true>(a);                                                                       \
    bool added = this->t.n != before;                                                                                  \
    if (added) this->t.make_value(nd, static_cast<A&&>(b)...);                                                         \
    return pair<iterator, bool>(this->mk(nd), added);                                                                  \
  }                                                                                                                    \
  template <class... A> iterator try_emplace(const_iterator, const K& a, A&&... b) {                                   \
    return try_emplace(a, static_cast<A&&>(b)...).first;                                                               \
  }                                                                                                                    \
  template <class C> iterator insert_or_assign(const_iterator, const K& k, C&& b) {                                    \
    return insert_or_assign(k, static_cast<C&&>(b)).first;                                                             \
  }                                                                                                                    \
  template <class... A> iterator try_emplace(const_iterator, K&& a, A&&... b) { \
    return try_emplace(static_cast<K&&>(a), static_cast<A&&>(b)...).first;                                             \
  }                                                                                                                    \
  template <class C> iterator insert_or_assign(const_iterator, K&& k, C&& b) {                                         \
    return insert_or_assign(static_cast<K&&>(k), static_cast<C&&>(b)).first;                                           \
  }                                                                                                                    \
  template <class C> pair<iterator, bool> insert_or_assign(const K& k, C&& b) {                                        \
    long before = this->t.n;                                                                                           \
    Node* nd = this->t.insert(k);                                                                                      \
    bool added = this->t.n != before;                                                                                  \
    if (added) this->t.make_value(nd, static_cast<C&&>(b));                                                            \
    else nd->kv.second = static_cast<C&&>(b);                                                                          \
    return pair<iterator, bool>(this->mk(nd), added);                                                                  \
  }                                                                                                                    \
  template <class Q, class C> requires(is_same_v<Q, K>) pair<iterator, bool> insert_or_assign(Q&& k, C&& b) {          \
    long before = this->t.n;                                                                                           \
    Node* nd = this->t.template insert<true>(k);                                                                       \
    bool added = this->t.n != before;                                                                                  \
    if (added) this->t.make_value(nd, static_cast<C&&>(b));                                                            \
    else nd->kv.second = static_cast<C&&>(b);                                                                          \
    return pair<iterator, bool>(this->mk(nd), added);                                                                  \
  }
//@expand
#define __FTL_MAPCLS(CLS, MULTI, BODY, EXTRA)                                                                        \
template <class K, class V, class Cmp, class U>  \
class CLS<K, V, Cmp, allocator<U>> : public __ftl_assoc<K, V, __ftl_tree<K, V, Cmp>, __ftl_map_iter<K, V, __ftl_tree<K, V, Cmp>>, \
                      __ftl_map_iter<K, V, __ftl_tree<K, V, Cmp>, true>, MULTI, false, Cmp>, public __ftl_seq_ops<CLS<K, V, Cmp, allocator<U>>> { \
  using __ftl_lazy_members = void;                                                                                   \
  using __ftl_member_swap = void;  \
  using __ftl_relocatable = void;                                                                                    \
  typedef __ftl_assoc<K, V, __ftl_tree<K, V, Cmp>, __ftl_map_iter<K, V, __ftl_tree<K, V, Cmp>>,                      \
                      __ftl_map_iter<K, V, __ftl_tree<K, V, Cmp>, true>, MULTI, false, Cmp> B;                       \
  EXTRA                                                                                                              \
 public:                                                                                                             \
  typedef V mapped_type;                                                                                             \
  typedef pair<const K, V> value_type;                                                                               \
  typedef __ftl_map_iter<K, V, __ftl_tree<K, V, Cmp>> iterator;                                                      \
  typedef __ftl_map_iter<K, V, __ftl_tree<K, V, Cmp>, true> const_iterator;                                          \
  typedef typename B::node_type node_type;                                                                           \
  __FTL_ASSOC_CTORS(CLS)                                                                                             \
  __FTL_MAP_LIST_CTORS(CLS)                                                                                          \
  BODY(CLS)                                                                                                          \
};
__FTL_MAPCLS(map, false, __FTL_MAP_BODY, typedef typename B::Node Node;)

template <class K, class Cmp = less<K>, class A = allocator<K>> class set;
#define __FTL_SET_BODY(X)                                                                                              \
  pair<iterator, bool> insert(const K& k) { return this->__put_copy(k); }                                              \
  pair<iterator, bool> insert(K&& k) { return this->__put_move(k); } \
  __FTL_SET_INSERTS                                                                                                    \
  typename B::insert_return_type insert(node_type&& nh) {                                                              \
    typename B::insert_return_type r = this->__reinsert(nh);                                                           \
    if (!r.inserted) r.node = static_cast<node_type&&>(nh);                                                            \
    return r;                                                                                                          \
  }                                                                                                                    \
  iterator insert(const_iterator h, node_type&& nh) { return this->__reinsert(nh, h.p, true).position; }               \
  template <class... A> pair<iterator, bool> emplace(A&&... a) {                                                       \
    typename B::insert_return_type r = this->__emplace_node(static_cast<A&&>(a)...);                                   \
    return pair<iterator, bool>(r.position, r.inserted);                                                               \
  }                                                                                                                    \
  template <class... A> iterator emplace_hint(const_iterator h, A&&... a) {                                            \
    return this->__emplace_node_hint(h.p, static_cast<A&&>(a)...).position;                                            \
  }
//@expand
#define __FTL_SETCLS(CLS, MULTI, BODY)                                                                               \
template <class K, class Cmp, class U>  \
class CLS<K, Cmp, allocator<U>> : public __ftl_assoc<K, __ftl_none, __ftl_tree<K, __ftl_none, Cmp>, __ftl_set_iter<K, __ftl_tree<K, __ftl_none, Cmp>>, \
                      __ftl_set_iter<K, __ftl_tree<K, __ftl_none, Cmp>>, MULTI, true, Cmp>,                          \
            public __ftl_seq_ops<CLS<K, Cmp, allocator<U>>> {                                                        \
  using __ftl_lazy_members = void;                                                                                   \
  using __ftl_member_swap = void;  \
  using __ftl_relocatable = void;                                                                                    \
  typedef __ftl_assoc<K, __ftl_none, __ftl_tree<K, __ftl_none, Cmp>, __ftl_set_iter<K, __ftl_tree<K, __ftl_none, Cmp>>, \
                      __ftl_set_iter<K, __ftl_tree<K, __ftl_none, Cmp>>, MULTI, true, Cmp> B;                        \
 public:                                                                                                             \
  typedef K value_type;                                                                                              \
  typedef Cmp value_compare;                                                                                         \
  typedef __ftl_set_iter<K, __ftl_tree<K, __ftl_none, Cmp>> iterator;                                                \
  typedef iterator const_iterator;                                                                                   \
  typedef typename B::node_type node_type;                                                                           \
  __FTL_ASSOC_CTORS(CLS)                                                                                             \
  CLS(initializer_list<K> il) {                                                                                      \
    for (const K& k : il) this->__put_copy(k, nullptr, true);                                                        \
  }                                                                                                                  \
  CLS(initializer_list<K> il, const Cmp& c) : B(c) {                                                                 \
    for (const K& k : il) this->__put_copy(k, nullptr, true);                                                        \
  }                                                                                                                  \
  BODY(CLS)                                                                                                          \
};
__FTL_SETCLS(set, false, __FTL_SET_BODY)
#define __FTL_ASSOC_GUIDES(M, S)                                                                                       \
template <class K, class V, class C, class A, class P> unsigned long erase_if(M<K, V, C, A>& m, P p) { return (unsigned long)m.__erase_if(p); } \
template <class K> S(initializer_list<K>) -> S<K>;                                                                     \
template <class It> requires(!is_arithmetic_v<It>) S(It, It) -> S<remove_cvref_t<decltype(*declval<It>())>>;           \
template <class K, class V> M(initializer_list<pair<K, V>>) -> M<remove_const_t<K>, V>;                                \
template <class It> requires(!is_arithmetic_v<It>)                                                                     \
M(It, It) -> M<remove_cvref_t<decltype((*declval<It>()).first)>, remove_cvref_t<decltype((*declval<It>()).second)>>;   \
template <class It, class C> requires(!is_arithmetic_v<It> && !__ftl_alloc_like<C>) S(It, It, C) -> S<remove_cvref_t<decltype(*declval<It>())>, C>; \
template <class K, class C> requires(!__ftl_alloc_like<C>) S(initializer_list<K>, C) -> S<K, C>;                       \
template <class It, class C> requires(!is_arithmetic_v<It> && !__ftl_alloc_like<C>)                                    \
M(It, It, C) -> M<remove_cvref_t<decltype((*declval<It>()).first)>, remove_cvref_t<decltype((*declval<It>()).second)>, C>; \
template <class K, class V, class C> requires(!__ftl_alloc_like<C>) M(initializer_list<pair<K, V>>, C) -> M<remove_const_t<K>, V, C>; \
template <class It, class A> requires(!is_arithmetic_v<It> && __ftl_alloc_like<A>)                                     \
S(It, It, A) -> S<remove_cvref_t<decltype(*declval<It>())>, less<remove_cvref_t<decltype(*declval<It>())>>, A>;        \
template <class K, class A> requires __ftl_alloc_like<A> S(initializer_list<K>, A) -> S<K, less<K>, A>;               \
template <class K, class C, class A> requires __ftl_alloc_like<A> S(initializer_list<K>, C, A) -> S<K, C, A>;         \
template <class It, class A> requires(!is_arithmetic_v<It> && __ftl_alloc_like<A>)                                     \
M(It, It, A) -> M<remove_cvref_t<decltype((*declval<It>()).first)>, remove_cvref_t<decltype((*declval<It>()).second)>, \
                  less<remove_cvref_t<decltype((*declval<It>()).first)>>, A>;                                          \
template <class K, class V, class A> requires __ftl_alloc_like<A> M(initializer_list<pair<K, V>>, A) -> M<remove_const_t<K>, V, less<remove_const_t<K>>, A>; \
template <class K, class V, class C, class A> requires __ftl_alloc_like<A>                                             \
M(initializer_list<pair<K, V>>, C, A) -> M<remove_const_t<K>, V, C, A>;                                                \
template <class R> S(from_range_t, R&&) -> S<__ftl_rv_t<R>>;                                                           \
template <class R, class C> requires(!__ftl_alloc_like<C>) S(from_range_t, R&&, C) -> S<__ftl_rv_t<R>, C>;             \
template <class R, class C, class A> requires __ftl_alloc_like<A> S(from_range_t, R&&, C, A) -> S<__ftl_rv_t<R>, C, A>;\
template <class R, class A> requires __ftl_alloc_like<A> S(from_range_t, R&&, A) -> S<__ftl_rv_t<R>, less<__ftl_rv_t<R>>, A>;\
template <class R> M(from_range_t, R&&) -> M<__ftl_rk_t<R>, __ftl_rm_t<R>>;                                            \
template <class R, class C> requires(!__ftl_alloc_like<C>) M(from_range_t, R&&, C) -> M<__ftl_rk_t<R>, __ftl_rm_t<R>, C>;\
template <class R, class C, class A> requires __ftl_alloc_like<A>                                                      \
M(from_range_t, R&&, C, A) -> M<__ftl_rk_t<R>, __ftl_rm_t<R>, C, A>;                                                   \
template <class R, class A> requires __ftl_alloc_like<A>                                                               \
M(from_range_t, R&&, A) -> M<__ftl_rk_t<R>, __ftl_rm_t<R>, less<__ftl_rk_t<R>>, A>;                                    \
template <class K, class C, class A, class P> unsigned long erase_if(S<K, C, A>& m, P p) { return (unsigned long)m.__erase_if(p); }
__FTL_ASSOC_GUIDES(map, set)

template <class K, class V, class Cmp = less<K>, class A = allocator<pair<const K, V>>> class multimap;
#define __FTL_MMAP_BODY(X)                                                                                             \
  iterator insert(const pair<K, V>& kv) { return this->__put_copy(kv).first; }                                         \
  iterator insert(pair<K, V>&& kv) { return this->__put_move(kv).first; }                                              \
  template <class Q> requires(is_same_v<Q, pair<K, V>> || is_same_v<remove_cvref_t<Q>, pair<const K, V>>) \
  iterator insert(Q&& kv) {                                                                                            \
    if constexpr (is_lvalue_reference_v<Q>) return this->__put_lv(kv).first;                                           \
    else if constexpr (is_same_v<Q, pair<K, V>>) return this->__put_move(kv).first;                                    \
    else return this->__put_conv(nullptr, false, static_cast<Q&&>(kv)).first;                                          \
  }                                                                                                                    \
  template <class P> requires __ftl_map_conv_ins<P, K, V> iterator insert(P&& p) {                                     \
    return this->__put_conv(nullptr, false, static_cast<P&&>(p)).first;                                                \
  }                                                                                                                    \
  template <class H, class P> requires(__ftl_map_conv_ins<P, K, V> && is_convertible_v<H, const_iterator>) iterator insert(H h, P&& p) { \
    return this->__put_conv(const_iterator(h).p, true, static_cast<P&&>(p)).first;                                     \
  }                                                                                                                    \
  __FTL_MAP_INSERTS                                                                                                    \
  iterator insert(node_type&& nh) { return this->__reinsert(nh).position; }                                            \
  iterator insert(const_iterator h, node_type&& nh) { return this->__reinsert(nh, h.p, true).position; }               \
  template <class P> requires is_constructible_v<pair<const K, V>, P&&> iterator emplace(P&& p) {                    \
    return insert(static_cast<P&&>(p));                                                                                \
  }                                                                                                                    \
  iterator emplace() { return this->__emplace_node().position; }                                                     \
  template <class A, class C> iterator emplace(A&& a, C&& b) {                                                         \
    return this->__emplace_node(static_cast<A&&>(a), static_cast<C&&>(b)).position;                                    \
  }                                                                                                                    \
  template <class TA, class TB> iterator emplace(piecewise_construct_t, TA ta, TB tb) {                                \
    return this->__emplace_node(piecewise_construct, static_cast<TA&&>(ta), static_cast<TB&&>(tb)).position;           \
  }                                                                                                                    \
  template <class... A> iterator emplace_hint(const_iterator h, A&&... a) {                                            \
    return this->__emplace_node_hint(h.p, static_cast<A&&>(a)...).position;                                            \
  }
__FTL_MAPCLS(multimap, true, __FTL_MMAP_BODY, )

template <class K, class Cmp = less<K>, class A = allocator<K>> class multiset;
#define __FTL_MSET_BODY(X)                                                                                             \
  iterator insert(const K& k) { return this->__put_copy(k).first; }                                                    \
  iterator insert(K&& k) { return this->__put_move(k).first; }                                                         \
  __FTL_SET_INSERTS                                                                                                    \
  iterator insert(node_type&& nh) { return this->__reinsert(nh).position; }                                            \
  iterator insert(const_iterator h, node_type&& nh) { return this->__reinsert(nh, h.p, true).position; }               \
  template <class... A> iterator emplace(A&&... a) { return this->__emplace_node(static_cast<A&&>(a)...).position; }   \
  template <class... A> iterator emplace_hint(const_iterator h, A&&... a) {                                            \
    return this->__emplace_node_hint(h.p, static_cast<A&&>(a)...).position;                                            \
  }
__FTL_SETCLS(multiset, true, __FTL_MSET_BODY)

__FTL_ASSOC_GUIDES(multimap, multiset)

template <class K, class V, class C, class A> struct __ftl_aavl : __ftl_tree<K, V, C, false> {
  using T = __ftl_tree<K, V, C, false>;
  using typename T::Node;
  using __NA = __ftl_rebind<A, Node>;
  using __VT = conditional_t<is_same_v<V, __ftl_none>, K, pair<const K, V>>;
  __ftl_no_unique_address __ftl_abox<__NA> __nbox;
  __NA& __na() const { return __nbox.get(); }
  __ftl_aavl() {}
  explicit __ftl_aavl(const C& c) : T(c) {}
  ~__ftl_aavl() {
    clear();
    __na().~__NA();
  }
  template <class X, class... Ar> void __acons(X* p, Ar&&... a) {
    allocator_traits<__NA>::construct(__na(), p, static_cast<Ar&&>(a)...);
  }
  template <class X> void __adest(X* p) { allocator_traits<__NA>::destroy(__na(), p); }
  template <bool Key = false, class... X> Node* make_node(X&&... a) {
    Node* nd = allocator_traits<__NA>::__alloc(__na(), 1);
    try {
      if constexpr (Key) __acons(&nd->kv.first, static_cast<X&&>(a)...);
      else __acons((__VT*)(void*)&nd->kv, static_cast<X&&>(a)...);
    } catch (...) {
      allocator_traits<__NA>::__dealloc(__na(), nd, 1);
      throw;
    }
    return nd;
  }
  void drop_node(Node* p) {
    __adest((__VT*)(void*)&p->kv);
    allocator_traits<__NA>::__dealloc(__na(), p, 1);
  }
  template <class X> void __make_kv(Node* nd, X&& a) {
    const K* k = __pk;
    try {
      if (__pmv) __acons((__VT*)(void*)&nd->kv, static_cast<K&&>(const_cast<K&>(*k)), static_cast<X&&>(a));
      else __acons((__VT*)(void*)&nd->kv, *k, static_cast<X&&>(a));
    } catch (...) {
      this->detach(nd);
      allocator_traits<__NA>::__dealloc(__na(), nd, 1);
      throw;
    }
  }
  template <class... X> void make_value(Node* nd, X&&... a) {
    const K* k = __pk;
    try {
      if (__pmv)
        __acons((__VT*)(void*)&nd->kv, piecewise_construct, forward_as_tuple(static_cast<K&&>(const_cast<K&>(*k))),
                forward_as_tuple(static_cast<X&&>(a)...));
      else __acons((__VT*)(void*)&nd->kv, piecewise_construct, forward_as_tuple(*k), forward_as_tuple(static_cast<X&&>(a)...));
    } catch (...) {
      this->detach(nd);
      allocator_traits<__NA>::__dealloc(__na(), nd, 1);
      throw;
    }
  }
  template <bool mv> Node* __key_node(const K& k) {
    if constexpr (mv) return make_node<true>(static_cast<K&&>(const_cast<K&>(k)));
    else return make_node<true>(k);
  }
  Node* __link(Node* nd, Node* h, bool hint, bool multi) {
    Node* got;
    try {
      got = hint ? T::template insert_hint<true>(nd->kv.first, h, multi, nd)
          : multi ? T::template insert_multi<true>(nd->kv.first, nd)
                  : T::template insert<true>(nd->kv.first, nd);
    } catch (...) {
      drop_node(nd);
      throw;
    }
    if (got != nd) drop_node(nd);
    return got;
  }
  static inline thread_local const K* __pk;
  static inline thread_local bool __pmv;
  template <bool mv = false> Node* insert(const K& k, Node* nd = nullptr) {
    if (nd) return T::template insert<true>(k, nd);
    auto q = T::template place<false>(k);
    if (q.eq) return q.eq;
    if constexpr (is_same_v<V, __ftl_none>) return T::attach_at(q, __key_node<mv>(k));
    __pk = &k, __pmv = mv;
    return T::attach_at(q, allocator_traits<__NA>::__alloc(__na(), 1));
  }
  template <bool mv = false> Node* insert_multi(const K& k, Node* nd = nullptr, bool before = false) {
    if (nd) return T::template insert_multi<true>(k, nd, before);
    return __link(__key_node<mv>(k), nullptr, false, true);
  }
  template <bool mv = false> Node* insert_hint(const K& k, Node* h, bool multi, Node* nd = nullptr) {
    if (nd) return T::template insert_hint<true>(k, h, multi, nd);
    return __link(__key_node<mv>(k), h, true, multi);
  }
  void erase_node(Node* t) {
    this->detach(t);
    drop_node(t);
  }
  Node* erase_and_next(Node* x) {
    Node* nx = x->next;
    erase_node(x);
    return nx;
  }
  long erase(const K& k, bool multi) {
    Node* t = this->lower(k);
    if (!t || this->cmp(k, t->kv.first)) return 0;
    Node* e = multi ? this->upper_bound_node(k) : t->next;
    long c = 0;
    for (; t != e; c++) t = erase_and_next(t);
    return c;
  }
  void clear() {
    for (Node* t = this->tail; t;) {
      Node* p = t->prev;
      drop_node(t);
      t = p;
    }
    this->root = this->head = this->tail = nullptr;
    this->n = 0;
  }
  template <bool Mv> void __fill(const __ftl_aavl& o) {
    try {
      for (Node* s = o.head; s; s = s->next) {
        Node* nd;
        if constexpr (Mv) nd = make_node(static_cast<__VT&&>(*(__VT*)(void*)&s->kv));
        else nd = make_node(*(const __VT*)(const void*)&s->kv);
        T::template attach_before<true>(nd->kv.first, nd, nullptr);
      }
    } catch (...) {
      clear();
      throw;
    }
  }
  void assign(const __ftl_aavl& o) {
    if (this == &o) return;
    clear();
    __fill<false>(o);
  }
};
template <class K, class V, class C, class A, bool M, bool S, class Tr = __ftl_aavl<K, V, C, A>,
          class I = conditional_t<S, __ftl_set_iter<K, Tr>, __ftl_map_iter<K, V, Tr>>,
          class CI = conditional_t<S, I, __ftl_map_iter<K, V, Tr, true>>>
struct __ftl_oalloc : __ftl_assoc<K, V, Tr, I, CI, M, S, C> {
  using F = __ftl_assoc<K, V, Tr, I, CI, M, S, C>;
  using typename F::Node, typename F::__ftl_vt;
  using NA = typename Tr::__NA;
  using __ftl_relocatable = int;
  using allocator_type = A;
  using pointer = typename allocator_traits<__ftl_rebind<A, __ftl_vt>>::pointer;
  using const_pointer = typename allocator_traits<__ftl_rebind<A, __ftl_vt>>::const_pointer;
  using node_type = __ftl_anode_handle<K, conditional_t<S, K, V>, __ftl_vt, __ftl_rebind<A, __ftl_vt>, Node>;
  using insert_return_type = __ftl_insert_return<I, node_type>;
  allocator_type get_allocator() const noexcept { return allocator_type(this->t.__na()); }
  struct __gcc_node {
    void* w[4];
    __ftl_vt v;
  };
  unsigned long max_size() const noexcept {
    __ftl_rebind<A, __gcc_node> r(this->t.__na());
    return allocator_traits<decltype(r)>::max_size(r);
  }
  __ftl_oalloc() { __ftl_abox_make(&this->t.__na()); }
  template <class Al> __ftl_oalloc(const C& c, Al&& a) : F(c) { ::new ((void*)&this->t.__na()) NA(static_cast<Al&&>(a)); }
  __ftl_oalloc(const __ftl_oalloc& o)
      : __ftl_oalloc(o.t.cmp, allocator_traits<NA>::select_on_container_copy_construction(o.t.__na())) {
    this->t.assign(o.t);
  }
  __ftl_oalloc(const __ftl_oalloc& o, const A& a) : __ftl_oalloc(o.t.cmp, a) { this->t.assign(o.t); }
  __ftl_oalloc(__ftl_oalloc&& o) noexcept(is_nothrow_copy_constructible_v<C>)
      : __ftl_oalloc(o.t.cmp, static_cast<NA&&>(o.t.__na())) { __tswap(o); }
  __ftl_oalloc(__ftl_oalloc&& o, const A& a) : __ftl_oalloc(o.t.cmp, a) {
    if (this->t.__na() == o.t.__na()) {
      __tswap(o);
    } else if constexpr (__ftl_nt_move<__ftl_vt> || !is_copy_constructible_v<__ftl_vt>) {
      this->t.template __fill<true>(o.t);
      o.t.clear();
    } else {
      this->t.template __fill<false>(o.t);
    }
  }
  __ftl_oalloc& operator=(const __ftl_oalloc& o) {
    if (this == &o) return *this;
    if constexpr (allocator_traits<NA>::propagate_on_container_copy_assignment::value) {
      if (!(this->t.__na() == o.t.__na())) this->t.clear();
      this->t.__na() = o.t.__na();
    }
    this->t.cmp = o.t.cmp;
    this->t.assign(o.t);
    return *this;
  }
  __ftl_oalloc& operator=(__ftl_oalloc&& o) noexcept(__ftl_move_assign_nx<NA> && is_nothrow_move_assignable_v<C>) {
    constexpr bool pocma = allocator_traits<NA>::propagate_on_container_move_assignment::value;
    if (this == &o) return *this;
    this->t.clear();
    this->t.cmp = static_cast<C&&>(o.t.cmp);
    if (pocma || this->t.__na() == o.t.__na()) {
      if constexpr (pocma) this->t.__na() = static_cast<NA&&>(o.t.__na());
      __tswap(o);
    } else {
      this->t.template __fill<true>(o.t);
      o.t.clear();
    }
    return *this;
  }
  template <class O> requires(is_base_of_v<__ftl_oalloc, O> && !is_const_v<O>)
  void swap(O& o) noexcept(is_nothrow_swappable_v<C>) {
    __ftl_adl_swap(this->t.cmp, o.t.cmp);
    __tswap(o);
    if constexpr (allocator_traits<NA>::propagate_on_container_swap::value) __ftl_adl_swap(this->t.__na(), o.t.__na());
  }
  void __tswap(__ftl_oalloc& o) {
    auto &x = this->t, &y = o.t;
    auto sw = [](auto& a, auto& b) { auto v = a; a = b, b = v; };
    sw(x.root, y.root), sw(x.head, y.head), sw(x.tail, y.tail), sw(x.n, y.n);
  }
  insert_return_type __add(Node* nd, Node* h = nullptr, bool hint = false) {
    Node* got = this->t.__link(nd, h, hint, M);
    return {this->mk(got), got == nd, node_type()};
  }
  template <class Y> pair<I, bool> __put(Y&& v, Node* h, bool hinted) {
    using R = remove_cvref_t<Y>;
    if constexpr (!M && (is_same_v<R, K> || is_same_v<R, __ftl_vt> || is_same_v<R, pair<K, V>>))
      if (!hinted) {
        auto q = this->t.template place<false>(this->key_of(v));
        if (q.eq) return {this->mk(q.eq), false};
        return {this->mk(this->t.attach_at(q, this->t.make_node(static_cast<Y&&>(v)))), true};
      }
    insert_return_type r = __add(this->t.make_node(static_cast<Y&&>(v)), h, hinted);
    return {r.position, r.inserted};
  }
  template <class X> pair<I, bool> __put_copy(const X& v, Node* h = nullptr, bool hinted = false) {
    if constexpr (is_same_v<X, pair<K, V>>) return __put(*(const __ftl_vt*)(const void*)&v, h, hinted);
    else return __put(v, h, hinted);
  }
  template <class X> pair<I, bool> __put_move(X& v, Node* h = nullptr, bool hinted = false) {
    if constexpr (is_same_v<X, pair<K, V>> && is_copy_constructible_v<K>)
      return __put(static_cast<__ftl_vt&&>(*(__ftl_vt*)(void*)&v), h, hinted);
    else return __put(static_cast<X&&>(v), h, hinted);
  }
  template <class X> pair<I, bool> __put_lv(X& v, Node* h = nullptr, bool hinted = false) { return __put(v, h, hinted); }
  template <class... X> pair<I, bool> __put_conv(Node* h, bool hinted, X&&... a) {
    if constexpr (sizeof...(X) == 1) return __put(static_cast<X&&>(a)..., h, hinted);
    insert_return_type r = __add(this->t.make_node(static_cast<X&&>(a)...), h, hinted);
    return {r.position, r.inserted};
  }
  template <class It, class Sn> void __put_range(It f, Sn l) {
    using R = remove_cvref_t<decltype(*f)>;
    for (; f != l; ++f) {
      if constexpr (!M && (is_same_v<R, K> || is_same_v<R, __ftl_vt> || is_same_v<R, pair<K, V>>))
        if (this->t.find(this->key_of(*f))) continue;
      __put(*f, nullptr, true);
    }
  }
  template <class R> void insert_range(R&& r) { __put_range(__ftl_rb(r), __ftl_re(r)); }
  template <class... X> insert_return_type __emplace_node(X&&... a) { return __add(this->t.make_node(static_cast<X&&>(a)...)); }
  template <class... X> insert_return_type __emplace_node_hint(Node* h, X&&... a) {
    return __add(this->t.make_node(static_cast<X&&>(a)...), h, true);
  }
  template <class X> node_type extract(X&& x) {
    Node* p;
    if constexpr (is_convertible_v<X&&, CI>) p = CI(x).p;
    else if constexpr (F::__transp || is_same_v<remove_cvref_t<X>, K>) p = this->t.find(x);
    else p = this->t.find(static_cast<const K&>(K(static_cast<X&&>(x))));
    if (!p) return node_type();
    this->t.detach(p);
    return node_type(p, this->t.__na());
  }
  insert_return_type __reinsert(node_type& nh, Node* h = nullptr, bool hint = false) {
    if (!nh.__p) return {this->mk(nullptr), false, node_type()};
    Node* got = hint ? this->t.insert_hint(nh.__p->kv.first, h, M, nh.__p)
              : M    ? this->t.insert_multi(nh.__p->kv.first, nh.__p)
                     : this->t.insert(nh.__p->kv.first, nh.__p);
    bool in = got == nh.__p;
    if (in) nh.__release();
    return {this->mk(got), in, node_type()};
  }
};
#define __FTL_OALLOC_CTORS(X)                                                                                          \
  typedef Cmp key_compare;                                                                                             \
  typedef __ftl_rev_it<iterator> reverse_iterator;                                                                     \
  typedef __ftl_rev_it<const_iterator> const_reverse_iterator;                                                         \
  Cmp key_comp() const { return this->t.cmp; }                                                                         \
  X() noexcept(is_nothrow_default_constructible_v<Cmp> && is_nothrow_default_constructible_v<Al>) {}                   \
  explicit X(const Cmp& c, const Al& a = Al()) : B(c, a) {}                                                            \
  explicit X(const Al& a) : B(Cmp(), a) {}                                                                             \
  template <class It> X(It f, It l, const Cmp& c = Cmp(), const Al& a = Al()) : B(c, a) { this->__put_range(f, l); }   \
  template <class It> X(It f, It l, const Al& a) : B(Cmp(), a) { this->__put_range(f, l); }                            \
  template <class R> requires __ftl_compat_range<R, value_type> X(from_range_t, R&& r, const Cmp& c = Cmp(), const Al& a = Al()) : B(c, a) { this->insert_range(r); } \
  template <class R> requires __ftl_compat_range<R, value_type> X(from_range_t, R&& r, const Al& a) : B(Cmp(), a) { this->insert_range(r); }                      \
  X(initializer_list<value_type> il, const Cmp& c = Cmp(), const Al& a = Al()) : B(c, a) {                             \
    this->__put_range(il.begin(), il.end());                                                                           \
  }                                                                                                                    \
  X(initializer_list<value_type> il, const Al& a) : B(Cmp(), a) { this->__put_range(il.begin(), il.end()); }           \
  X(const X& o, const type_identity_t<Al>& a) : B(o, a) {}                                                             \
  X(X&& o, const type_identity_t<Al>& a) : B(static_cast<B&&>(o), a) {}                                                \
  X& operator=(initializer_list<value_type> il) {                                                                      \
    this->clear();                                                                                                     \
    this->__put_range(il.begin(), il.end());                                                                           \
    return *this;                                                                                                      \
  }
//@expand
#define __FTL_AOMAPCLS(CLS, MULTI, BODY, EXTRA)                                                                      \
template <class K, class V, class Cmp, class Al> class CLS : public __ftl_oalloc<K, V, Cmp, Al, MULTI, false> {      \
  using __ftl_lazy_members = void;                                                                                   \
  typedef __ftl_oalloc<K, V, Cmp, Al, MULTI, false> B;                                                               \
  EXTRA                                                                                                              \
 public:                                                                                                             \
  typedef V mapped_type;                                                                                             \
  typedef pair<const K, V> value_type;                                                                               \
  typedef __ftl_map_iter<K, V, __ftl_aavl<K, V, Cmp, Al>> iterator;                                                  \
  typedef __ftl_map_iter<K, V, __ftl_aavl<K, V, Cmp, Al>, true> const_iterator;                                      \
  typedef typename B::node_type node_type;                                                                           \
  __FTL_OALLOC_CTORS(CLS)                                                                                            \
  BODY(CLS)                                                                                                          \
};
//@expand
#define __FTL_AOSETCLS(CLS, MULTI, BODY)                                                                             \
template <class K, class Cmp, class Al> class CLS : public __ftl_oalloc<K, __ftl_none, Cmp, Al, MULTI, true> {      \
  using __ftl_lazy_members = void;                                                                                   \
  typedef __ftl_oalloc<K, __ftl_none, Cmp, Al, MULTI, true> B;                                                       \
 public:                                                                                                             \
  typedef K value_type;                                                                                              \
  typedef Cmp value_compare;                                                                                         \
  typedef __ftl_set_iter<K, __ftl_aavl<K, __ftl_none, Cmp, Al>> iterator;                                            \
  typedef iterator const_iterator;                                                                                   \
  typedef typename B::node_type node_type;                                                                           \
  __FTL_OALLOC_CTORS(CLS)                                                                                            \
  BODY(CLS)                                                                                                          \
};
__FTL_AOMAPCLS(__ftl_aomap, false, __FTL_MAP_BODY, typedef typename B::Node Node;)
__FTL_AOSETCLS(__ftl_aoset, false, __FTL_SET_BODY)
__FTL_AOMAPCLS(__ftl_aommap, true, __FTL_MMAP_BODY, )
__FTL_AOSETCLS(__ftl_aomset, true, __FTL_MSET_BODY)
