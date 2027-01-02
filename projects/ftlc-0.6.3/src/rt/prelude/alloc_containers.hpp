// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

//@section memory_resource scoped_allocator @alloc
struct allocator_arg_t { explicit allocator_arg_t() = default; };
template <class R, class F> decltype(auto) __ftl_with_range(R& r, F fn) {
  if constexpr (is_same_v<decltype(__ftl_rb(r)), decltype(__ftl_re(r))>) {
    return fn(__ftl_rb(r), __ftl_re(r));
  } else {
    vector<__ftl_rv_t<R>> t;
    for (auto i = __ftl_rb(r); i != __ftl_re(r); ++i) t.emplace_back(*i);
    return fn(make_move_iterator(t.begin()), make_move_iterator(t.end()));
  }
}
inline constexpr allocator_arg_t allocator_arg{};
template <class T, class A> struct uses_allocator : bool_constant<__ftl_uses_alloc<T, A>> {};
template <class T, class C> class stack;
template <class T, class C> class queue;
template <class T, class C, class P> class priority_queue;
template <class... Ts> struct tuple;
template <class... Ts, class A> struct uses_allocator<tuple<Ts...>, A> : true_type {};
template <class T, class C, class A> struct uses_allocator<stack<T, C>, A> : bool_constant<__ftl_uses_alloc<C, A>> {};
template <class T, class C, class A> struct uses_allocator<queue<T, C>, A> : bool_constant<__ftl_uses_alloc<C, A>> {};
template <class T, class C, class P, class A>
struct uses_allocator<priority_queue<T, C, P>, A> : bool_constant<__ftl_uses_alloc<C, A>> {};
template <class R> class promise;
template <class R, class A> struct uses_allocator<promise<R>, A> : true_type {};
template <class T, class A> inline constexpr bool uses_allocator_v = uses_allocator<T, A>::value;
template <class T> inline constexpr bool __ftl_is_pair = false;
template <class X, class Y> inline constexpr bool __ftl_is_pair<pair<X, Y>> = true;
template <class A, class X, class Y> void __ftl_ua_pair(const A& a, pair<X, Y>* p);
template <class A, class X, class Y, class U, class V> void __ftl_ua_pair(const A& a, pair<X, Y>* p, U&& u, V&& v);
template <class A, class X, class Y, class U, class V> void __ftl_ua_pair(const A& a, pair<X, Y>* p, const pair<U, V>& o);
template <class A, class X, class Y, class U, class V> void __ftl_ua_pair(const A& a, pair<X, Y>* p, pair<U, V>&& o);
template <class A, class X, class Y, class U, class V> void __ftl_ua_pair(const A& a, pair<X, Y>* p, pair<U, V>& o) {
  __ftl_ua_pair(a, p, o.first, o.second);
}
template <class A, class X, class Y, class TA, class TB>
void __ftl_ua_pair(const A& a, pair<X, Y>* p, piecewise_construct_t, TA ta, TB tb);
template <class A, class T, class... Args> void __ftl_ua_construct(const A& a, T* p, Args&&... args) {
  if constexpr (__ftl_is_pair<T>) __ftl_ua_pair(a, p, static_cast<Args&&>(args)...);
  else if constexpr (!uses_allocator_v<T, A>) ::new ((void*)p) T(static_cast<Args&&>(args)...);
  else if constexpr (is_constructible_v<T, allocator_arg_t, const A&, Args...>)
    ::new ((void*)p) T(allocator_arg, a, static_cast<Args&&>(args)...);
  else ::new ((void*)p) T(static_cast<Args&&>(args)..., a);
}
template <class T, class A, class... Args> T __ftl_make_ua(const A& a, Args&&... args) {
  if constexpr (!uses_allocator_v<remove_cv_t<T>, A>) return T(static_cast<Args&&>(args)...);
  else if constexpr (is_constructible_v<T, allocator_arg_t, const A&, Args...>) return T(allocator_arg, a, static_cast<Args&&>(args)...);
  else return T(static_cast<Args&&>(args)..., a);
}
template <class X> struct __ftl_ua_guard {
  X* p;
  ~__ftl_ua_guard() {
    if (p) p->~X();
  }
};
template <class A, class X, class Y> void __ftl_ua_pair(const A& a, pair<X, Y>* p) {
  __ftl_ua_construct(a, const_cast<remove_const_t<X>*>(&p->first));
  __ftl_ua_guard<remove_const_t<X>> g{const_cast<remove_const_t<X>*>(&p->first)};
  __ftl_ua_construct(a, &p->second);
  g.p = nullptr;
}
template <class A, class X, class Y, class U, class V> void __ftl_ua_pair(const A& a, pair<X, Y>* p, U&& u, V&& v) {
  __ftl_ua_construct(a, const_cast<remove_const_t<X>*>(&p->first), static_cast<U&&>(u));
  __ftl_ua_guard<remove_const_t<X>> g{const_cast<remove_const_t<X>*>(&p->first)};
  __ftl_ua_construct(a, &p->second, static_cast<V&&>(v));
  g.p = nullptr;
}
template <class A, class X, class Y, class U, class V> void __ftl_ua_pair(const A& a, pair<X, Y>* p, const pair<U, V>& o) {
  __ftl_ua_construct(a, const_cast<remove_const_t<X>*>(&p->first), o.first);
  __ftl_ua_guard<remove_const_t<X>> g{const_cast<remove_const_t<X>*>(&p->first)};
  __ftl_ua_construct(a, &p->second, o.second);
  g.p = nullptr;
}
template <class A, class X, class Y, class U, class V> void __ftl_ua_pair(const A& a, pair<X, Y>* p, pair<U, V>&& o) {
  __ftl_ua_construct(a, const_cast<remove_const_t<X>*>(&p->first), static_cast<U&&>(o.first));
  __ftl_ua_guard<remove_const_t<X>> g{const_cast<remove_const_t<X>*>(&p->first)};
  __ftl_ua_construct(a, &p->second, static_cast<V&&>(o.second));
  g.p = nullptr;
}
template <class A, class T, class Tup, unsigned long... I> void __ftl_ua_tuple(const A& a, T* p, Tup& t, index_sequence<I...>) {
  __ftl_ua_construct(a, p, __ftl_tfwd<I>(t)...);
}
template <class A, class X, class Y, class TA, class TB>
void __ftl_ua_pair(const A& a, pair<X, Y>* p, piecewise_construct_t, TA ta, TB tb) {
  __ftl_ua_tuple(a, const_cast<remove_const_t<X>*>(&p->first), ta, make_index_sequence<__ftl_tuple_size<TA>>{});
  __ftl_ua_guard<remove_const_t<X>> g{const_cast<remove_const_t<X>*>(&p->first)};
  __ftl_ua_tuple(a, &p->second, tb, make_index_sequence<__ftl_tuple_size<TB>>{});
  g.p = nullptr;
}
template <class X> void __ftl_aswap(X& a, X& b) {
  if constexpr (allocator_traits<X>::propagate_on_container_swap::value) __ftl_adl_swap(a, b);
}

namespace pmr {
class memory_resource {
public:
  virtual ~memory_resource() {}
  void* allocate(unsigned long bytes, unsigned long align = 16) { return do_allocate(bytes, align); }
  void deallocate(void* p, unsigned long bytes, unsigned long align = 16) { do_deallocate(p, bytes, align); }
  bool is_equal(const memory_resource& o) const noexcept { return do_is_equal(o); }
private:
  virtual void* do_allocate(unsigned long bytes, unsigned long align) = 0;
  virtual void do_deallocate(void* p, unsigned long bytes, unsigned long align) = 0;
  virtual bool do_is_equal(const memory_resource& o) const noexcept = 0;
};
inline bool operator==(const memory_resource& a, const memory_resource& b) noexcept { return &a == &b || a.is_equal(b); }
class __ftl_new_delete_res : public memory_resource {
  void* do_allocate(unsigned long bytes, unsigned long align) override {
    return align <= 16 ? ::operator new(bytes) : ::operator new(bytes, align_val_t(align));
  }
  void do_deallocate(void* p, unsigned long, unsigned long align) override {
    if (align <= 16) ::operator delete(p);
    else ::operator delete(p, align_val_t(align));
  }
  bool do_is_equal(const memory_resource& o) const noexcept override { return this == &o; }
};
class __ftl_null_res : public memory_resource {
  void* do_allocate(unsigned long, unsigned long) override { throw bad_alloc(); }
  void do_deallocate(void*, unsigned long, unsigned long) override {}
  bool do_is_equal(const memory_resource& o) const noexcept override { return this == &o; }
};
inline memory_resource* new_delete_resource() noexcept {
  alignas(8) static char buf[sizeof(__ftl_new_delete_res)];
  static memory_resource* r = ::new ((void*)buf) __ftl_new_delete_res;
  return r;
}
inline memory_resource* null_memory_resource() noexcept {
  alignas(8) static char buf[sizeof(__ftl_null_res)];
  static memory_resource* r = ::new ((void*)buf) __ftl_null_res;
  return r;
}
inline memory_resource* __ftl_default_res = nullptr;
inline memory_resource* get_default_resource() noexcept { return __ftl_default_res ? __ftl_default_res : new_delete_resource(); }
inline memory_resource* set_default_resource(memory_resource* r) noexcept {
  memory_resource* old = get_default_resource();
  __ftl_default_res = r;
  return old;
}

class monotonic_buffer_resource : public memory_resource {
  struct __chunk {
    unsigned long size;
    __chunk* next;
  };
  void* __cur = nullptr;
  unsigned long __avail = 0, __next_size = 1024;
  memory_resource* __up;
  void* __orig = nullptr;
  unsigned long __orig_size = 1024;
  __chunk* __head = nullptr;
  static unsigned long __grow(unsigned long n) { return n == 0 ? 1 : (unsigned long)((float)n * 1.5f); }
  void __free_chunks() {
    __chunk* c = __head;
    __head = nullptr;
    while (c) {
      __chunk* next = c->next;
      unsigned long size = c->size & ~63ul;
      __up->deallocate((char*)(c + 1) - size, size, 1ul << (c->size & 63));
      c = next;
    }
  }
protected:
  void* do_allocate(unsigned long bytes, unsigned long align) override {
    if (bytes == 0) bytes = 1;
    unsigned long pad = (0 - (unsigned long)__cur) & (align - 1);
    if (__avail < bytes || __avail - bytes < pad) {
      unsigned long n = bytes > __next_size ? bytes : __next_size;
      unsigned long m = align > 16 ? align : 16;
      unsigned long size = (n + sizeof(__chunk) + 63) & ~63ul;
      if (size < n) size = ~63ul;
      void* p = __up->allocate(size, m);
      __chunk* c = (__chunk*)((char*)p + size - sizeof(__chunk));
      c->size = size | (unsigned long)__builtin_ctzl(m);
      c->next = __head;
      __head = c;
      __cur = p;
      __avail = size - sizeof(__chunk);
      __next_size = (unsigned long)((float)__next_size * 1.5f);
      pad = 0;
    }
    void* r = (char*)__cur + pad;
    __cur = (char*)r + bytes;
    __avail -= pad + bytes;
    return r;
  }
  void do_deallocate(void*, unsigned long, unsigned long) override {}
  bool do_is_equal(const memory_resource& o) const noexcept override { return this == &o; }
public:
  explicit monotonic_buffer_resource(memory_resource* up) noexcept : __up(up) {}
  monotonic_buffer_resource(unsigned long initial, memory_resource* up) noexcept
      : __next_size(initial), __up(up), __orig_size(initial) {}
  monotonic_buffer_resource(void* buf, unsigned long size, memory_resource* up) noexcept
      : __cur(buf), __avail(size), __next_size(__grow(size)), __up(up), __orig(buf), __orig_size(size) {}
  monotonic_buffer_resource() noexcept : monotonic_buffer_resource(get_default_resource()) {}
  explicit monotonic_buffer_resource(unsigned long initial) noexcept
      : monotonic_buffer_resource(initial, get_default_resource()) {}
  monotonic_buffer_resource(void* buf, unsigned long size) noexcept
      : monotonic_buffer_resource(buf, size, get_default_resource()) {}
  monotonic_buffer_resource(const monotonic_buffer_resource&) = delete;
  monotonic_buffer_resource& operator=(const monotonic_buffer_resource&) = delete;
  ~monotonic_buffer_resource() override { __free_chunks(); }
  void release() noexcept {
    __free_chunks();
    __cur = __orig;
    if (__cur) {
      __avail = __orig_size;
      __next_size = __grow(__orig_size);
    } else {
      __avail = 0;
      __next_size = __orig_size;
    }
  }
  memory_resource* upstream_resource() const noexcept { return __up; }
};

struct pool_options {
  unsigned long max_blocks_per_chunk = 0;
  unsigned long largest_required_pool_block = 0;
};
inline constexpr unsigned int __ftl_pool_sizes[64] = {
    8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128,
    160, 192, 224, 256, 320, 384, 448, 512, 640, 768, 896, 1024,
    1280, 1536, 1792, 2048, 2560, 3072, 3584, 4096, 5120, 6144, 7168, 8192,
    10240, 12288, 14336, 16384, 20480, 24576, 28672, 32768, 40960, 49152, 57344, 65536,
    81920, 98304, 114688, 131072, 163840, 196608, 229376, 262144, 327680, 393216, 458752, 524288,
    655360, 786432, 917504, 1048576,
};
struct __ftl_pool_core {
  struct __chunk {
    char* p;
    unsigned int bytes, blocks, used, hint;
  };
  struct __pool {
    __chunk* v;
    unsigned int n, cap, last, next;
  };
  struct __big {
    char* p;
    unsigned long size;
  };
  memory_resource* up = nullptr;
  pool_options opt;
  __pool* pools = nullptr;
  unsigned long npools = 0;
  __big* bigs = nullptr;
  unsigned long nbig = 0, capbig = 0;
  static unsigned long __align(unsigned long bs) { return 1ul << (64 - __builtin_clzl(bs - 1)); }
  static unsigned long block(unsigned long bytes, unsigned long align) {
    unsigned long n = bytes > align ? bytes : align, r = (n + align - 1) & ~(align - 1);
    return r < n ? ~0ul : r;
  }
  void init(memory_resource* r, const pool_options& o) {
    up = r;
    opt = o;
    unsigned long& most = opt.max_blocks_per_chunk;
    most = most == 0 ? 4096 : most < 8 ? 8 : most > 65536 ? 65536 : most;
    unsigned long& big = opt.largest_required_pool_block;
    big = big == 0 ? 8192 : big > (1ul << 20) ? 1ul << 20 : (big + 7) & ~7ul;
    if (big < 32) big = 32;
    npools = 1;
    while (__ftl_pool_sizes[npools - 1] < big) ++npools;
  }
  void make_pools() {
    pools = static_cast<__pool*>(up->allocate(npools * sizeof(__pool), 8));
    for (unsigned long i = 0; i < npools; ++i) {
      unsigned long bs = __ftl_pool_sizes[i], n = 4096 / bs < 8 ? 8 : 4096 / bs;
      if (n > opt.max_blocks_per_chunk) n = opt.max_blocks_per_chunk;
      pools[i] = __pool{nullptr, 0, 0, 0, static_cast<unsigned int>(n)};
    }
  }
  bool pooled(unsigned long bs) const { return bs <= opt.largest_required_pool_block; }
  __pool& pool_of(unsigned long bs) {
    unsigned long i = 0;
    while (__ftl_pool_sizes[i] < bs) ++i;
    return pools[i];
  }
  void* small(unsigned long bs) {
    if (!pools) make_pools();
    __pool& pl = pool_of(bs);
    unsigned long pbs = __ftl_pool_sizes[&pl - pools];
    __chunk* c = pl.last < pl.n && pl.v[pl.last].used < pl.v[pl.last].blocks ? &pl.v[pl.last] : nullptr;
    for (unsigned int i = pl.n; i-- > 0 && !c;)
      if (pl.v[i].used < pl.v[i].blocks) c = &pl.v[i];
    if (!c) {
      unsigned long blocks = pl.next, words = (blocks + 63) / 64, bytes = blocks * pbs + words * 8;
      char* p = static_cast<char*>(up->allocate(bytes, __align(pbs)));
      __builtin_memset(p + blocks * pbs, 0, words * 8);
      if (pl.n == pl.cap) {
        unsigned int cap = pl.cap ? pl.cap + pl.cap / 2 : 8;
        __chunk* v = static_cast<__chunk*>(up->allocate(cap * sizeof(__chunk), 8));
        if (pl.n) __builtin_memcpy(v, pl.v, pl.n * sizeof(__chunk));
        if (pl.cap) up->deallocate(pl.v, pl.cap * sizeof(__chunk), 8);
        pl.v = v;
        pl.cap = cap;
      }
      unsigned int at = pl.n;
      for (; at > 0 && pl.v[at - 1].p > p; --at) pl.v[at] = pl.v[at - 1];
      pl.v[at] = __chunk{p, static_cast<unsigned int>(bytes), static_cast<unsigned int>(blocks), 0, 0};
      ++pl.n;
      c = &pl.v[at];
      if (blocks < opt.max_blocks_per_chunk)
        pl.next = static_cast<unsigned int>(blocks * 2 < opt.max_blocks_per_chunk ? blocks * 2 : opt.max_blocks_per_chunk);
    }
    pl.last = static_cast<unsigned int>(c - pl.v);
    unsigned long* bits = reinterpret_cast<unsigned long*>(c->p + static_cast<unsigned long>(c->blocks) * pbs);
    unsigned long w = c->hint;
    while (bits[w] == ~0ul) ++w;
    unsigned long bit = static_cast<unsigned long>(__builtin_ctzl(~bits[w]));
    bits[w] |= 1ul << bit;
    ++c->used;
    c->hint = static_cast<unsigned int>(w);
    return c->p + (w * 64 + bit) * pbs;
  }
  void unsmall(void* q, unsigned long bs) {
    __pool& pl = pool_of(bs);
    unsigned long pbs = __ftl_pool_sizes[&pl - pools];
    unsigned int lo = 0, hi = pl.n;
    while (hi - lo > 1) {
      unsigned int mid = (lo + hi) / 2;
      if (pl.v[mid].p <= static_cast<char*>(q)) lo = mid;
      else hi = mid;
    }
    __chunk& c = pl.v[lo];
    unsigned long i = static_cast<unsigned long>(static_cast<char*>(q) - c.p) / pbs;
    reinterpret_cast<unsigned long*>(c.p + static_cast<unsigned long>(c.blocks) * pbs)[i / 64] &= ~(1ul << (i % 64));
    --c.used;
    if (i / 64 < c.hint) c.hint = static_cast<unsigned int>(i / 64);
  }
  unsigned long big_at(void* q) const {
    unsigned long lo = 0, hi = nbig;
    while (lo < hi) {
      unsigned long mid = (lo + hi) / 2;
      if (bigs[mid].p < static_cast<char*>(q)) lo = mid + 1;
      else hi = mid;
    }
    return lo;
  }
  void* large(unsigned long bytes, unsigned long align) {
    if (nbig == capbig) {
      unsigned long cap = capbig ? capbig * 2 : 1;
      __big* v = static_cast<__big*>(up->allocate(cap * sizeof(__big), 8));
      if (nbig) __builtin_memcpy(v, bigs, nbig * sizeof(__big));
      if (capbig) up->deallocate(bigs, capbig * sizeof(__big), 8);
      bigs = v;
      capbig = cap;
    }
    unsigned long size = (bytes + 63) & ~63ul;
    if (size < bytes) size = ~63ul;
    char* p = static_cast<char*>(up->allocate(size, align));
    unsigned long at = big_at(p);
    __builtin_memmove(bigs + at + 1, bigs + at, (nbig - at) * sizeof(__big));
    bigs[at] = __big{p, size | static_cast<unsigned long>(__builtin_ctzl(align))};
    ++nbig;
    return p;
  }
  void unlarge(void* q) {
    unsigned long i = big_at(q);
    if (i == nbig || bigs[i].p != q) return;
    up->deallocate(q, bigs[i].size & ~63ul, 1ul << (bigs[i].size & 63));
    --nbig;
    __builtin_memmove(bigs + i, bigs + i + 1, (nbig - i) * sizeof(__big));
  }
  void release_pools() {
    if (!pools) return;
    for (unsigned long i = 0; i < npools; ++i) {
      __pool& pl = pools[i];
      for (unsigned int k = 0; k < pl.n; ++k) up->deallocate(pl.v[k].p, pl.v[k].bytes, __align(__ftl_pool_sizes[i]));
      if (pl.cap) up->deallocate(pl.v, pl.cap * sizeof(__chunk), 8);
    }
    up->deallocate(pools, npools * sizeof(__pool), 8);
    pools = nullptr;
  }
  void release_bigs() {
    for (unsigned long i = 0; i < nbig; ++i) up->deallocate(bigs[i].p, bigs[i].size & ~63ul, 1ul << (bigs[i].size & 63));
    if (capbig) up->deallocate(bigs, capbig * sizeof(__big), 8);
    bigs = nullptr;
    nbig = capbig = 0;
  }
};
class unsynchronized_pool_resource : public memory_resource {
  __ftl_pool_core __c;
protected:
  void* do_allocate(unsigned long bytes, unsigned long align) override {
    unsigned long bs = __ftl_pool_core::block(bytes, align);
    return __c.pooled(bs) ? __c.small(bs) : __c.large(bytes, align);
  }
  void do_deallocate(void* p, unsigned long bytes, unsigned long align) override {
    unsigned long bs = __ftl_pool_core::block(bytes, align);
    if (__c.pooled(bs)) __c.unsmall(p, bs);
    else __c.unlarge(p);
  }
  bool do_is_equal(const memory_resource& o) const noexcept override { return this == &o; }
public:
  unsynchronized_pool_resource(const pool_options& o, memory_resource* up) {
    __c.init(up, o);
    __c.make_pools();
  }
  unsynchronized_pool_resource() : unsynchronized_pool_resource(pool_options(), get_default_resource()) {}
  explicit unsynchronized_pool_resource(memory_resource* up) : unsynchronized_pool_resource(pool_options(), up) {}
  explicit unsynchronized_pool_resource(const pool_options& o) : unsynchronized_pool_resource(o, get_default_resource()) {}
  unsynchronized_pool_resource(const unsynchronized_pool_resource&) = delete;
  unsynchronized_pool_resource& operator=(const unsynchronized_pool_resource&) = delete;
  ~unsynchronized_pool_resource() override { release(); }
  void release() {
    __c.release_pools();
    __c.release_bigs();
  }
  memory_resource* upstream_resource() const noexcept { return __c.up; }
  pool_options options() const noexcept { return __c.opt; }
};
struct __ftl_spin_guard {
  char* l;
  explicit __ftl_spin_guard(char* k) : l(k) {
    while (__atomic_test_and_set(l, 5)) __builtin_ftl_asm(5, 0);
  }
  ~__ftl_spin_guard() { __atomic_clear(l, 5); }
};
class synchronized_pool_resource : public memory_resource {
  __ftl_pool_core __shared, __mine;
  void* __rec = nullptr;
  void* __rec_mine = nullptr;
  char __lock = 0;
protected:
  void* do_allocate(unsigned long bytes, unsigned long align) override {
    unsigned long bs = __ftl_pool_core::block(bytes, align);
    __ftl_spin_guard l(&__lock);
    if (!__rec) {
      __rec = __shared.up->allocate(32, 8);
      __shared.make_pools();
    }
    if (!__mine.pooled(bs)) return __shared.large(bytes, align);
    if (!__rec_mine) {
      __rec_mine = __shared.up->allocate(32, 8);
      __mine.make_pools();
    }
    return __mine.small(bs);
  }
  void do_deallocate(void* p, unsigned long bytes, unsigned long align) override {
    unsigned long bs = __ftl_pool_core::block(bytes, align);
    __ftl_spin_guard l(&__lock);
    if (__mine.pooled(bs)) __mine.unsmall(p, bs);
    else __shared.unlarge(p);
  }
  bool do_is_equal(const memory_resource& o) const noexcept override { return this == &o; }
public:
  synchronized_pool_resource(const pool_options& o, memory_resource* up) {
    __shared.init(up, o);
    __mine.init(up, o);
    __rec = up->allocate(32, 8);
    __shared.make_pools();
  }
  synchronized_pool_resource() : synchronized_pool_resource(pool_options(), get_default_resource()) {}
  explicit synchronized_pool_resource(memory_resource* up) : synchronized_pool_resource(pool_options(), up) {}
  explicit synchronized_pool_resource(const pool_options& o) : synchronized_pool_resource(o, get_default_resource()) {}
  synchronized_pool_resource(const synchronized_pool_resource&) = delete;
  synchronized_pool_resource& operator=(const synchronized_pool_resource&) = delete;
  ~synchronized_pool_resource() override { release(); }
  void release() {
    __ftl_spin_guard l(&__lock);
    __shared.release_pools();
    if (__rec) __shared.up->deallocate(__rec, 32, 8);
    __mine.release_pools();
    if (__rec_mine) __shared.up->deallocate(__rec_mine, 32, 8);
    __rec = __rec_mine = nullptr;
    __shared.release_bigs();
  }
  memory_resource* upstream_resource() const noexcept { return __shared.up; }
  pool_options options() const noexcept { return __shared.opt; }
};

template <class T = byte> class polymorphic_allocator {
  memory_resource* __r;
public:
  using value_type = T;
  using __ftl_may_throw = void;
  polymorphic_allocator() noexcept : __r(get_default_resource()) {}
  polymorphic_allocator(memory_resource* r) noexcept : __r(r) {}
  polymorphic_allocator(const polymorphic_allocator&) = default;
  template <class U> polymorphic_allocator(const polymorphic_allocator<U>& o) noexcept : __r(o.resource()) {}
  polymorphic_allocator& operator=(const polymorphic_allocator&) = delete;
  T* allocate(unsigned long n) {
    if (n > ~0UL / sizeof(T)) throw bad_array_new_length();
    return static_cast<T*>(__r->allocate(n * sizeof(T), alignof(T)));
  }
  void deallocate(T* p, unsigned long n) noexcept { __r->deallocate(p, n * sizeof(T), alignof(T)); }
  void* allocate_bytes(unsigned long n, unsigned long align = 16) { return __r->allocate(n, align); }
  void deallocate_bytes(void* p, unsigned long n, unsigned long align = 16) { __r->deallocate(p, n, align); }
  template <class U> U* allocate_object(unsigned long n = 1) {
    if (n > ~0UL / sizeof(U)) throw bad_array_new_length();
    return static_cast<U*>(__r->allocate(n * sizeof(U), alignof(U)));
  }
  template <class U> void deallocate_object(U* p, unsigned long n = 1) { __r->deallocate(p, n * sizeof(U), alignof(U)); }
  template <class U, class... Args> U* new_object(Args&&... args) {
    U* p = allocate_object<U>();
    try {
      construct(p, static_cast<Args&&>(args)...);
    } catch (...) {
      deallocate_object(p);
      throw;
    }
    return p;
  }
  template <class U> void delete_object(U* p) {
    p->~U();
    deallocate_object(p);
  }
  template <class U, class... Args> void construct(U* p, Args&&... args) {
    __ftl_ua_construct(*this, p, static_cast<Args&&>(args)...);
  }
  template <class U> void destroy(U* p) { p->~U(); }
  polymorphic_allocator select_on_container_copy_construction() const noexcept { return polymorphic_allocator(); }
  memory_resource* resource() const noexcept { return __r; }
  friend bool operator==(const polymorphic_allocator& a, const polymorphic_allocator& b) noexcept {
    return *a.resource() == *b.resource();
  }
};
template <class T, class U> bool operator==(const polymorphic_allocator<T>& a, const polymorphic_allocator<U>& b) noexcept {
  return *a.resource() == *b.resource();
}
}
template <class Outer, class... Inner> class scoped_allocator_adaptor;
template <class T, class A, class... Args> requires(!__ftl_is_pair<remove_cv_t<T>>)
auto uses_allocator_construction_args(const A& a, Args&&... args) noexcept {
  if constexpr (!uses_allocator_v<remove_cv_t<T>, A>) return forward_as_tuple(static_cast<Args&&>(args)...);
  else if constexpr (is_constructible_v<T, allocator_arg_t, const A&, Args...>)
    return tuple<allocator_arg_t, const A&, Args&&...>(allocator_arg, a, static_cast<Args&&>(args)...);
  else return forward_as_tuple(static_cast<Args&&>(args)..., a);
}
template <class T, class A, class TA, class TB> requires __ftl_is_pair<remove_cv_t<T>>
auto uses_allocator_construction_args(const A& a, piecewise_construct_t, TA&& x, TB&& y) noexcept {
  using T1 = typename T::first_type;
  using T2 = typename T::second_type;
  return make_tuple(
      piecewise_construct,
      apply([&a](auto&&... e) { return uses_allocator_construction_args<T1>(a, static_cast<decltype(e)&&>(e)...); }, static_cast<TA&&>(x)),
      apply([&a](auto&&... e) { return uses_allocator_construction_args<T2>(a, static_cast<decltype(e)&&>(e)...); }, static_cast<TB&&>(y)));
}
template <class T, class A> requires __ftl_is_pair<remove_cv_t<T>>
auto uses_allocator_construction_args(const A& a) noexcept {
  return uses_allocator_construction_args<T>(a, piecewise_construct, tuple<>(), tuple<>());
}
template <class T, class A, class U, class V> requires __ftl_is_pair<remove_cv_t<T>>
auto uses_allocator_construction_args(const A& a, U&& u, V&& v) noexcept {
  return uses_allocator_construction_args<T>(a, piecewise_construct, forward_as_tuple(static_cast<U&&>(u)), forward_as_tuple(static_cast<V&&>(v)));
}
template <class T, class A, class P> requires(__ftl_is_pair<remove_cv_t<T>> && __ftl_is_pair<remove_cvref_t<P>>)
auto uses_allocator_construction_args(const A& a, P&& pr) noexcept {
  return uses_allocator_construction_args<T>(a, piecewise_construct, forward_as_tuple(std::get<0>(static_cast<P&&>(pr))),
                                             forward_as_tuple(std::get<1>(static_cast<P&&>(pr))));
}
template <class T, class A, class... Args> T make_obj_using_allocator(const A& a, Args&&... args) {
  return make_from_tuple<T>(uses_allocator_construction_args<T>(a, static_cast<Args&&>(args)...));
}
template <class T, class A, class... Args> T* uninitialized_construct_using_allocator(T* p, const A& a, Args&&... args) {
  return apply([&](auto&&... x) { return ::new ((void*)p) T(static_cast<decltype(x)&&>(x)...); },
               uses_allocator_construction_args<T>(a, static_cast<Args&&>(args)...));
}
template <class A> concept __ftl_has_outer = requires(A& a) {
  a.outer_allocator();
  requires !is_same_v<remove_cvref_t<decltype(a.outer_allocator())>, A>;
};
template <class A> decltype(auto) __ftl_outermost(A& a) {
  if constexpr (__ftl_has_outer<A>) return __ftl_outermost(a.outer_allocator());
  else return (a);
}
template <class O, class I, class T, class... Args> void __ftl_saa_construct(O& o, const I& in, T* p, Args&&... args) {
  auto& out = __ftl_outermost(o);
  apply([&](auto&&... x) { allocator_traits<remove_cvref_t<decltype(out)>>::construct(out, p, static_cast<decltype(x)&&>(x)...); },
        uses_allocator_construction_args<T>(in, static_cast<Args&&>(args)...));
}
template <class T> constexpr bool __ftl_is_saa = false;
template <class O, class... I> constexpr bool __ftl_is_saa<scoped_allocator_adaptor<O, I...>> = true;
template <class Outer, class... Inner> class scoped_allocator_adaptor : public Outer {
public:
  using outer_allocator_type = Outer;
  using inner_allocator_type = scoped_allocator_adaptor;
  using value_type = typename Outer::value_type;
  using size_type = typename allocator_traits<Outer>::size_type;
  using difference_type = typename allocator_traits<Outer>::difference_type;
  using pointer = typename allocator_traits<Outer>::pointer;
  using const_pointer = typename allocator_traits<Outer>::const_pointer;
  using void_pointer = typename allocator_traits<Outer>::void_pointer;
  using const_void_pointer = typename allocator_traits<Outer>::const_void_pointer;
  using propagate_on_container_copy_assignment = bool_constant<allocator_traits<Outer>::propagate_on_container_copy_assignment::value>;
  using propagate_on_container_move_assignment = bool_constant<allocator_traits<Outer>::propagate_on_container_move_assignment::value>;
  using propagate_on_container_swap = bool_constant<allocator_traits<Outer>::propagate_on_container_swap::value>;
  using is_always_equal = bool_constant<allocator_traits<Outer>::is_always_equal::value>;
  using __ftl_may_throw = void;
  template <class U> struct rebind {
    using other = scoped_allocator_adaptor<__ftl_rebind<Outer, U>>;
  };
  scoped_allocator_adaptor() {}
  template <class O2> requires is_constructible_v<Outer, O2> && (!__ftl_is_saa<remove_cvref_t<O2>>)
  scoped_allocator_adaptor(O2&& o) : Outer(static_cast<O2&&>(o)) {}
  template <class O2> requires is_constructible_v<Outer, const O2&>
  scoped_allocator_adaptor(const scoped_allocator_adaptor<O2>& o) : Outer(o.outer_allocator()) {}
  template <class O2> requires is_constructible_v<Outer, O2>
  scoped_allocator_adaptor(scoped_allocator_adaptor<O2>&& o) : Outer(static_cast<O2&&>(o.outer_allocator())) {}
  Outer& outer_allocator() noexcept { return *this; }
  const Outer& outer_allocator() const noexcept { return *this; }
  scoped_allocator_adaptor& inner_allocator() noexcept { return *this; }
  const scoped_allocator_adaptor& inner_allocator() const noexcept { return *this; }
  typename allocator_traits<Outer>::pointer allocate(typename allocator_traits<Outer>::size_type n) {
    return allocator_traits<Outer>::allocate(outer_allocator(), n);
  }
  typename allocator_traits<Outer>::pointer allocate(typename allocator_traits<Outer>::size_type n,
                                                     typename allocator_traits<Outer>::const_void_pointer h) {
    return allocator_traits<Outer>::allocate(outer_allocator(), n, h);
  }
  template <class T, class... Args> void construct(T* p, Args&&... args) {
    __ftl_saa_construct(outer_allocator(), *this, p, static_cast<Args&&>(args)...);
  }
  template <class T> void destroy(T* p) { allocator_traits<Outer>::destroy(*this, p); }
  scoped_allocator_adaptor select_on_container_copy_construction() const {
    return scoped_allocator_adaptor(allocator_traits<Outer>::select_on_container_copy_construction(*this));
  }
};
template <class Outer, class I0, class... Inner>
class scoped_allocator_adaptor<Outer, I0, Inner...> : public Outer {
public:
  using outer_allocator_type = Outer;
  using inner_allocator_type = scoped_allocator_adaptor<I0, Inner...>;
  using value_type = typename Outer::value_type;
  using size_type = typename allocator_traits<Outer>::size_type;
  using difference_type = typename allocator_traits<Outer>::difference_type;
  using pointer = typename allocator_traits<Outer>::pointer;
  using const_pointer = typename allocator_traits<Outer>::const_pointer;
  using void_pointer = typename allocator_traits<Outer>::void_pointer;
  using const_void_pointer = typename allocator_traits<Outer>::const_void_pointer;
  using propagate_on_container_copy_assignment = bool_constant<allocator_traits<Outer>::propagate_on_container_copy_assignment::value
      || inner_allocator_type::propagate_on_container_copy_assignment::value>;
  using propagate_on_container_move_assignment = bool_constant<allocator_traits<Outer>::propagate_on_container_move_assignment::value
      || inner_allocator_type::propagate_on_container_move_assignment::value>;
  using propagate_on_container_swap = bool_constant<allocator_traits<Outer>::propagate_on_container_swap::value
      || inner_allocator_type::propagate_on_container_swap::value>;
  using is_always_equal = bool_constant<allocator_traits<Outer>::is_always_equal::value && inner_allocator_type::is_always_equal::value>;
  using __ftl_may_throw = void;
  template <class U> struct rebind {
    using other = scoped_allocator_adaptor<__ftl_rebind<Outer, U>, I0, Inner...>;
  };
  inner_allocator_type __in;
  scoped_allocator_adaptor() {}
  template <class O2> requires is_constructible_v<Outer, O2>
  scoped_allocator_adaptor(O2&& o, const I0& i0, const Inner&... in) : Outer(static_cast<O2&&>(o)), __in(i0, in...) {}
  template <class O2> requires is_constructible_v<Outer, const O2&>
  scoped_allocator_adaptor(const scoped_allocator_adaptor<O2, I0, Inner...>& o)
      : Outer(o.outer_allocator()), __in(o.inner_allocator()) {}
  template <class O2> requires is_constructible_v<Outer, O2>
  scoped_allocator_adaptor(scoped_allocator_adaptor<O2, I0, Inner...>&& o)
      : Outer(static_cast<O2&&>(o.outer_allocator())), __in(static_cast<inner_allocator_type&&>(o.inner_allocator())) {}
  Outer& outer_allocator() noexcept { return *this; }
  const Outer& outer_allocator() const noexcept { return *this; }
  inner_allocator_type& inner_allocator() noexcept { return __in; }
  const inner_allocator_type& inner_allocator() const noexcept { return __in; }
  typename allocator_traits<Outer>::pointer allocate(typename allocator_traits<Outer>::size_type n) {
    return allocator_traits<Outer>::allocate(outer_allocator(), n);
  }
  typename allocator_traits<Outer>::pointer allocate(typename allocator_traits<Outer>::size_type n,
                                                     typename allocator_traits<Outer>::const_void_pointer h) {
    return allocator_traits<Outer>::allocate(outer_allocator(), n, h);
  }
  template <class T, class... Args> void construct(T* p, Args&&... args) {
    __ftl_saa_construct(outer_allocator(), __in, p, static_cast<Args&&>(args)...);
  }
  template <class T> void destroy(T* p) { allocator_traits<Outer>::destroy(*this, p); }
  scoped_allocator_adaptor select_on_container_copy_construction() const {
    return scoped_allocator_adaptor(in_place, allocator_traits<Outer>::select_on_container_copy_construction(*this),
                                    allocator_traits<inner_allocator_type>::select_on_container_copy_construction(__in));
  }
  scoped_allocator_adaptor(in_place_t, Outer&& o, inner_allocator_type&& in)
      : Outer(static_cast<Outer&&>(o)), __in(static_cast<inner_allocator_type&&>(in)) {}
};
template <class A, class B, class... I, class... J>
bool operator==(const scoped_allocator_adaptor<A, I...>& a, const scoped_allocator_adaptor<B, J...>& b) {
  if constexpr (sizeof...(I) != 0)
    if (!(a.inner_allocator() == b.inner_allocator())) return false;
  return a.outer_allocator() == b.outer_allocator();
}
template <class A, class T> constexpr bool __ftl_nothrow_relocate() {
  if constexpr (requires { typename A::__ftl_may_throw; }) {
    return false;
  } else {
    bool c = is_nothrow_move_constructible_v<T>, d = is_nothrow_destructible_v<T>;
    if constexpr (requires(A& a, T* p) { a.construct(p, static_cast<T&&>(*p)); })
      c = noexcept(declval<A&>().construct(declval<T*>(), declval<T&&>()));
    if constexpr (requires(A& a, T* p) { a.destroy(p); }) d = noexcept(declval<A&>().destroy(declval<T*>()));
    return c && d;
  }
}
template <class T, class A> class vector : public __ftl_seq_ops<vector<T, A>> {
  using __AT = allocator_traits<A>;
  T* __b = nullptr;
  T* __e = nullptr;
  T* __c = nullptr;
  __ftl_no_unique_address A __a;
  static constexpr bool __reloc = __ftl_nothrow_relocate<A, T>();
  static constexpr bool __mvok = is_nothrow_move_constructible_v<T> || !is_copy_constructible_v<T>;
  static constexpr bool __flat = is_trivially_copyable_v<T> && (is_same_v<A, pmr::polymorphic_allocator<T>>
      ? !uses_allocator_v<T, A> && !__ftl_is_pair<T> : !__ftl_al_hooks<A, T>);
  template <class It> static constexpr bool __segmented_copy =
      __flat && __ftl_seg_v<It> && is_scalar_v<T> && is_same_v<T, remove_cvref_t<decltype(*declval<It&>())>>;
  template <int K, class It> static constexpr bool __bsrc = !is_class_v<T> || !(K == 0 || (K == 2 && !__mvok)) ||
      is_const_v<remove_reference_t<decltype(*declval<It&>())>>;
  template <int K, bool Up = false, class It> static T* __assign(It f, It l, T* d) {
    if constexpr (__ftl_flat_v<It, T*> && __bsrc<Up ? 1 : K, It>)
      return __ftl_flat_copy(f, l, Up ? d - (l - f) : d);
    if constexpr (Up) while (l != f) *--d = static_cast<T&&>(*--l);
    else for (; f != l; ++f, (void)++d)
      if constexpr (K == 0) *d = *f;
      else *d = static_cast<T&&>(*f);
    return d;
  }
  struct __temp {
    A& a;
    alignas(T) unsigned char s[sizeof(T)];
    T& v() { return *reinterpret_cast<T*>(s); }
    template <class... X> __temp(A& al, X&&... x) : a(al) { __AT::construct(a, &v(), static_cast<X&&>(x)...); }
    ~__temp() { __AT::destroy(a, &v()); }
  };
  void __destroy(T* f, T* l) {
    if constexpr (!is_trivially_destructible_v<T> || (!is_same_v<A, pmr::polymorphic_allocator<T>> && requires { __a.destroy(f); }))
      for (; f != l; ++f) __AT::destroy(__a, f);
  }
  void __erase_end(T* p) noexcept {
    if constexpr (is_nothrow_destructible_v<T>) __destroy(p, __e);
    else try { __destroy(p, __e); } catch (...) { terminate(); }
    __e = p;
  }
  void __dealloc(T* b, T* c) {
    if (b) __AT::__dealloc(__a, b, static_cast<unsigned long>(c - b));
  }
  void __release() {
    __destroy(__b, __e);
    __dealloc(__b, __c);
    __b = __e = __c = nullptr;
  }
  void __set(T* b, T* e, T* c) {
    __b = b;
    __e = e;
    __c = c;
  }
  template <int K, class It> T* __ucopy(It f, It l, T* d) {
    if constexpr (__flat && __ftl_flat_v<It, T*> && __bsrc<K, It>) return __ftl_flat_copy(f, l, d);
    if constexpr (__segmented_copy<It>) return std::copy(f, l, d);
    if constexpr (is_pointer_v<It>) {
      unsigned long i = 0, n = static_cast<unsigned long>(l - f);
      try {
        for (; i < n; ++i)
          if constexpr (K == 0 || (K == 2 && !__mvok)) __AT::construct(__a, d + i, f[i]);
          else __AT::construct(__a, d + i, static_cast<T&&>(f[i]));
      } catch (...) {
        __destroy(d, d + i);
        throw;
      }
      return d + n;
    }
    T* s = d;
    try {
      for (; f != l; ++f, (void)++d)
        if constexpr (K == 0 || (K == 2 && !__mvok)) __AT::construct(__a, d, *f);
        else __AT::construct(__a, d, static_cast<T&&>(*f));
    } catch (...) {
      __destroy(s, d);
      throw;
    }
    return d;
  }
  template <bool Fill> T* __ufill(T* d, unsigned long n, const T* x) {
    if constexpr (__flat && is_trivially_constructible_v<T, const T&> && is_trivially_assignable_v<T&, const T&> &&
                  (Fill || is_trivially_default_constructible_v<T>)) {
      if constexpr (Fill) std::fill_n(d, n, T(*x));
      else if constexpr (is_arithmetic_v<T> || is_pointer_v<T> || is_enum_v<T>) memset(d, 0, n * sizeof(T));
      else std::fill_n(d, n, T());
      return d + n;
    }
    unsigned long i = 0;
    try {
      for (; i < n; ++i)
        if constexpr (Fill) __AT::construct(__a, d + i, *x);
        else __AT::construct(__a, d + i);
    } catch (...) {
      __destroy(d, d + i);
      throw;
    }
    return d + n;
  }
  T* __relocate(T* f, T* l, T* d) {
    if constexpr (__flat && is_trivially_constructible_v<T, T&&>) return __ftl_flat_copy(f, l, d);
    for (; f != l; ++f, (void)++d) {
      __AT::construct(__a, d, static_cast<T&&>(*f));
      __AT::destroy(__a, f);
    }
    return d;
  }
  template <bool Rel> void __adopt(T* nb, unsigned long len, unsigned long at, unsigned long n) {
    T* p = __b + at;
    T* ne;
    if constexpr (Rel && __reloc) {
      ne = __relocate(p, __e, __relocate(__b, p, nb) + n);
    } else {
      T* nf = nullptr;
      try {
        nf = __ucopy<2>(__b, p, nb);
        ne = __ucopy<2>(p, __e, nf + n);
      } catch (...) {
        if (nf) __destroy(nb, nf + n);
        else __destroy(nb + at, nb + at + n);
        __AT::__dealloc(__a, nb, len);
        throw;
      }
      __destroy(__b, __e);
    }
    __dealloc(__b, __c);
    __set(nb, ne, nb + len);
  }
  template <bool Fill> void __grow_fill(unsigned long len, unsigned long at, unsigned long n, const T* x) {
    T* nb = __AT::__alloc(__a, len);
    try {
      __ufill<Fill>(nb + at, n, x);
    } catch (...) {
      __AT::__dealloc(__a, nb, len);
      throw;
    }
    __adopt<!Fill>(nb, len, at, n);
  }
  unsigned long __len(unsigned long n, const char* what) const {
    unsigned long sz = size();
    if (max_size() - sz < n) throw length_error(what);
    unsigned long len = sz + (sz > n ? sz : n);
    return len < sz || len > max_size() ? max_size() : len;
  }
  template <class... Args> void __realloc_insert(unsigned long at, const char* what, Args&&... args) {
    unsigned long len = __len(1, what);
    T* nb = __AT::__alloc(__a, len);
    try {
      __AT::construct(__a, nb + at, static_cast<Args&&>(args)...);
    } catch (...) {
      __AT::__dealloc(__a, nb, len);
      throw;
    }
    __adopt<true>(nb, len, at, 1);
  }
  void __insert_aux(T* p, T&& v) {
    __AT::construct(__a, __e, static_cast<T&&>(__e[-1]));
    ++__e;
    __assign<1, true>(p, __e - 2, __e - 1);
    *p = static_cast<T&&>(v);
  }
  void __shift(T* p, unsigned long n) {
    T* oe = __e;
    __ucopy<1>(oe - n, oe, oe);
    __e += n;
    __assign<1, true>(p, oe - n, oe);
  }
  void __fill_insert(unsigned long at, unsigned long n, const T& x) {
    if (!n) return;
    if (__b + at == __e) {
      if (static_cast<unsigned long>(__c - __e) >= n) __e = __ufill<true>(__e, n, &x);
      else __grow_fill<true>(__len(n, "vector::_M_fill_append"), at, n, &x);
      return;
    }
    if (static_cast<unsigned long>(__c - __e) >= n) {
      __temp t(__a, x);
      T& xc = t.v();
      T* p = __b + at;
      T* oe = __e;
      unsigned long after = static_cast<unsigned long>(oe - p);
      if (after > n) {
        __shift(p, n);
        std::fill(p, p + n, xc);
      } else {
        __e = __ufill<true>(oe, n - after, &xc);
        __e = __ucopy<1>(p, oe, __e);
        std::fill(p, oe, xc);
      }
    } else {
      __grow_fill<true>(__len(n, "vector::_M_fill_insert"), at, n, &x);
    }
  }
  template <int K, bool End = false, class It> void __range_insert(unsigned long at, It f, It l, unsigned long n) {
    if (!n) return;
    T* p = __b + at;
    if (static_cast<unsigned long>(__c - __e) >= n) {
      T* oe = __e;
      if (p == oe) {
        __e = __ucopy<K>(f, l, oe);
        return;
      }
      unsigned long after = static_cast<unsigned long>(oe - p);
      It m = f;
      if (after > n) {
        if constexpr (!End) __shift(p, n);
        m = l;
      } else {
        for (unsigned long i = 0; i < after; ++i) ++m;
        __e = __ucopy<K>(m, l, oe);
        __e = __ucopy<1>(p, oe, __e);
      }
      if constexpr (!End) __assign<K>(f, m, p);
    } else {
      unsigned long len = __len(n, "vector::_M_range_insert");
      T* nb = __AT::__alloc(__a, len);
      T* nf = nb;
      try {
        nf = __ucopy<2>(__b, p, nb);
        nf = __ucopy<K>(f, l, nf);
        nf = __ucopy<2>(p, __e, nf);
      } catch (...) {
        __destroy(nb, nf);
        __AT::__dealloc(__a, nb, len);
        throw;
      }
      __destroy(__b, __e);
      __dealloc(__b, __c);
      __set(nb, nf, nb + len);
    }
  }
  template <int K, class It> void __assign_fwd(It f, It l, unsigned long n, bool nx = true) {
    if (n > capacity()) {
      if (n > max_size()) throw length_error("cannot create std::vector larger than max_size()");
      T* nb = __AT::__alloc(__a, n);
      try {
        __ucopy<K>(f, l, nb);
      } catch (...) {
        __AT::__dealloc(__a, nb, n);
        throw;
      }
      __release();
      __set(nb, nb + n, nb + n);
      return;
    }
    if constexpr (__flat && __ftl_flat_v<It, T*> && __bsrc<K, It>) {
      __e = __ftl_flat_copy(f, l, __b);
      return;
    }
    if constexpr (__segmented_copy<It>) {
      __e = std::copy(f, l, __b);
      return;
    }
    It m = f;
    for (unsigned long i = n < size() ? n : size(); i; --i) ++m;
    T* p = __assign<K>(f, m, __b);
    if (p != __e && nx) {
      __erase_end(p);
    } else if (p != __e) {
      __destroy(p, __e);
      __e = p;
    } else {
      __e = __ucopy<K>(m, l, __e);
    }
  }
  template <class It> static constexpr bool __fwd = __ftl_fwd17<It>();
  template <class It> static unsigned long __count(It f, It l) {
    if constexpr (requires { l - f; }) return static_cast<unsigned long>(l - f);
    unsigned long n = 0;
    for (; f != l; ++f) ++n;
    return n;
  }
  void __init_n(unsigned long n) {
    if (n > max_size()) throw length_error("cannot create std::vector larger than max_size()");
    if (n) {
      __b = __e = __AT::__alloc(__a, n);
      __c = __b + n;
    }
  }
  template <bool Fill> void __init_fill(unsigned long n, const T* x) {
    __init_n(n);
    try {
      __e = __ufill<Fill>(__b, n, x);
    } catch (...) {
      __dealloc(__b, __c);
      throw;
    }
  }
  template <int K, bool R20 = false, class It> void __init_range(It f, It l) {
    if constexpr (R20 ? __ftl_fwd20<It>() : __fwd<It>) {
      __init_n(__count(f, l));
      try {
        __e = __ucopy<K>(f, l, __b);
      } catch (...) {
        __dealloc(__b, __c);
        throw;
      }
    } else {
      try {
        for (; f != l; ++f) emplace_back(*f);
      } catch (...) {
        __release();
        throw;
      }
    }
  }
  void __steal(vector& o) {
    __b = o.__b;
    __e = o.__e;
    __c = o.__c;
    o.__b = o.__e = o.__c = nullptr;
  }
  template <bool P> void __take(vector& o) noexcept {
    vector t(__a);
    t.__steal(*this);
    __steal(o);
    if constexpr (P) __a = static_cast<A&&>(o.__a);
  }
public:
  using value_type = T;
  using allocator_type = A;
  using size_type = unsigned long;
  using difference_type = long;
  using reference = T&;
  using const_reference = const T&;
  using pointer = T*;
  using const_pointer = const T*;
  using iterator = T*;
  using const_iterator = const T*;
  using reverse_iterator = __ftl_rev<T>;
  using const_reverse_iterator = __ftl_rev<const T>;
  vector() noexcept(is_nothrow_default_constructible_v<A>) {}
  explicit vector(const A& a) noexcept : __a(a) {}
  explicit vector(unsigned long n, const A& a = A()) : __a(a) { __init_fill<false>(n, nullptr); }
  vector(unsigned long n, const T& v, const A& a = A()) : __a(a) { __init_fill<true>(n, &v); }
  template <class It> requires __ftl_iter_arg<It>
  vector(It f, It l, const A& a = A()) : __a(a) { __init_range<0>(f, l); }
  vector(initializer_list<T> il, const A& a = A()) : __a(a) { __init_range<0>(il.begin(), il.end()); }
  template <class R> vector(from_range_t, R&& r, const A& a = A()) : __a(a) {
    __ftl_with_range(r, [&](auto f, auto l) { __init_range<0, true>(f, l); });
  }
  vector(const vector& o) : __a(__AT::select_on_container_copy_construction(o.__a)) {
    __init_range<0>(o.begin(), o.end());
  }
  vector(const vector& o, const type_identity_t<A>& a) : __a(a) { __init_range<0>(o.begin(), o.end()); }
  vector(vector&& o) noexcept : __a(static_cast<A&&>(o.__a)) { __steal(o); }
  vector(vector&& o, const type_identity_t<A>& a) : __a(a) {
    if (__a == o.__a) {
      __steal(o);
    } else {
      __init_range<1>(o.__b, o.__e);
      o.clear();
    }
  }
  ~vector() {
    __erase_end(__b);
    __dealloc(__b, __c);
  }
  vector& operator=(const vector& o) {
    if (this == &o) return *this;
    if constexpr (__AT::propagate_on_container_copy_assignment::value) {
      if (!(__a == o.__a)) __release();
      __a = o.__a;
    }
    __assign_fwd<0>(o.begin(), o.end(), o.size(), false);
    return *this;
  }
  vector& operator=(vector&& o) noexcept(__ftl_move_assign_nx<A>) {
    if (this == &o) return *this;
    if constexpr (__AT::propagate_on_container_move_assignment::value) {
      __take<true>(o);
    } else if (__a == o.__a) {
      __take<false>(o);
    } else {
      __assign_fwd<1>(o.__b, o.__e, o.size());
      o.clear();
    }
    return *this;
  }
  vector& operator=(initializer_list<T> il) {
    assign(il.begin(), il.end());
    return *this;
  }
  template <class It> requires __ftl_iter_arg<It> void assign(It f, It l) {
    if constexpr (__fwd<It>) {
      __assign_fwd<0>(f, l, __count(f, l));
    } else {
      T* p = __b;
      for (; f != l && p != __e; ++f, (void)++p) *p = *f;
      if (f == l) {
        __erase_end(p);
      } else {
        for (; f != l; ++f) insert(__e, *f);
      }
    }
  }
  void assign(unsigned long n, const T& v) {
    if (n > capacity()) {
      vector t(n, v, __a);
      T* x = __b; __b = t.__b; t.__b = x;
      x = __e; __e = t.__e; t.__e = x;
      x = __c; __c = t.__c; t.__c = x;
    } else if (n > size()) {
      std::fill(__b, __e, v);
      __e = __ufill<true>(__e, n - size(), &v);
    } else {
      std::fill(__b, __b + n, v);
      __erase_end(__b + n);
    }
  }
  void assign(initializer_list<T> il) { assign(il.begin(), il.end()); }
  A get_allocator() const noexcept { return __a; }
  T* begin() noexcept { return __b; }
  const T* begin() const noexcept { return __b; }
  T* end() noexcept { return __e; }
  const T* end() const noexcept { return __e; }
  const T* cbegin() const noexcept { return __b; }
  const T* cend() const noexcept { return __e; }
  __ftl_rev<T> rbegin() noexcept { return __ftl_make_rev(__e); }
  __ftl_rev<const T> rbegin() const noexcept { return __ftl_make_rev((const T*)__e); }
  __ftl_rev<T> rend() noexcept { return __ftl_make_rev(__b); }
  __ftl_rev<const T> rend() const noexcept { return __ftl_make_rev((const T*)__b); }
  __ftl_rev<const T> crbegin() const noexcept { return __ftl_make_rev((const T*)__e); }
  __ftl_rev<const T> crend() const noexcept { return __ftl_make_rev((const T*)__b); }
  unsigned long size() const noexcept { return static_cast<unsigned long>(__e - __b); }
  unsigned long capacity() const noexcept { return static_cast<unsigned long>(__c - __b); }
  unsigned long max_size() const noexcept {
    unsigned long m = __AT::max_size(__a), d = 0x7fffffffffffffffUL / sizeof(T);
    return m < d ? m : d;
  }
  bool empty() const noexcept { return __b == __e; }
  T* data() noexcept { return __b; }
  const T* data() const noexcept { return __b; }
  T& operator[](unsigned long i) { return __b[i]; }
  const T& operator[](unsigned long i) const { return __b[i]; }
  T& at(unsigned long i) { return __b[__ftl_check_index((long)i, (long)size(), 0)]; }
  const T& at(unsigned long i) const { return __b[__ftl_check_index((long)i, (long)size(), 0)]; }
  T& front() { return *__b; }
  const T& front() const { return *__b; }
  T& back() { return __e[-1]; }
  const T& back() const { return __e[-1]; }
  void reserve(unsigned long n) {
    if (n > max_size()) throw length_error("vector::reserve");
    if (n <= capacity()) return;
    T* nb = __AT::__alloc(__a, n);
    T* ne;
    if constexpr (__reloc) {
      ne = __relocate(__b, __e, nb);
    } else {
      try {
        ne = __ucopy<2>(__b, __e, nb);
      } catch (...) {
        __AT::__dealloc(__a, nb, n);
        throw;
      }
      __destroy(__b, __e);
    }
    __dealloc(__b, __c);
    __set(nb, ne, nb + n);
  }
  void shrink_to_fit() {
    if (__e == __c) return;
    unsigned long n = size();
    T* nb = nullptr;
    try {
      if (n) nb = __AT::__alloc(__a, n);
      try {
        __ucopy<2>(__b, __e, nb);
      } catch (...) {
        __dealloc(nb, nb + n);
        throw;
      }
    } catch (...) {
      return;
    }
    __release();
    __set(nb, nb + n, nb + n);
  }
  void clear() noexcept { __erase_end(__b); }
  void flip() noexcept requires is_same_v<T, bool> {
    for (T* p = __b; p != __e; ++p) *p = !*p;
  }
  template <class... Args> T& emplace_back(Args&&... args) {
    if (__e != __c) {
      __AT::construct(__a, __e, static_cast<Args&&>(args)...);
      ++__e;
    } else {
      __realloc_insert(size(), "vector::_M_realloc_append", static_cast<Args&&>(args)...);
    }
    return __e[-1];
  }
  void push_back(const T& v) { emplace_back(v); }
  void push_back(T&& v) { emplace_back(static_cast<T&&>(v)); }
  void pop_back() noexcept { __erase_end(__e - 1); }
  template <class... Args> T* emplace(const T* pos, Args&&... args) {
    if constexpr (sizeof...(Args) == 1 && (is_same_v<Args, T> && ...)) {
      return insert(pos, static_cast<Args&&>(args)...);
    } else {
      unsigned long at = static_cast<unsigned long>(pos - __b);
      if (__e == __c) {
        __realloc_insert(at, "vector::_M_realloc_insert", static_cast<Args&&>(args)...);
      } else if (pos == __e) {
        __AT::construct(__a, __e, static_cast<Args&&>(args)...);
        ++__e;
      } else {
        __temp t(__a, static_cast<Args&&>(args)...);
        __insert_aux(__b + at, static_cast<T&&>(t.v()));
      }
      return __b + at;
    }
  }
  T* insert(const T* pos, const T& v) { return emplace(pos, v); }
  T* insert(const T* pos, T&& v) {
    unsigned long at = static_cast<unsigned long>(pos - __b);
    if (__e == __c) {
      __realloc_insert(at, "vector::_M_realloc_insert", static_cast<T&&>(v));
    } else if (pos == __e) {
      __AT::construct(__a, __e, static_cast<T&&>(v));
      ++__e;
    } else {
      __insert_aux(__b + at, static_cast<T&&>(v));
    }
    return __b + at;
  }
  T* insert(const T* pos, unsigned long n, const T& v) {
    unsigned long at = static_cast<unsigned long>(pos - __b);
    __fill_insert(at, n, v);
    return __b + at;
  }
  template <class R> T* insert_range(const T* pos, R&& r) {
    return __ftl_with_range(r, [&](auto f, auto l) { return __insert<true>(pos, f, l); });
  }
  template <class R, enable_if_t<is_convertible_v<decltype(*__ftl_rb(declval<R&>())), T>, int> = 0> void append_range(R&& r) {
    __ftl_with_range(r, [&](auto f, auto l) { __insert<true, true>(__e, f, l); });
  }
  template <class R> void assign_range(R&& r) {
    __ftl_with_range(r, [&](auto f, auto l) { assign(f, l); });
  }
  template <class It> requires __ftl_iter_arg<It> T* insert(const T* pos, It f, It l) { return __insert<false>(pos, f, l); }
  template <bool R20, bool End = false, class It> T* __insert(const T* pos, It f, It l) {
    unsigned long at = static_cast<unsigned long>(pos - __b);
    if constexpr (R20 ? __ftl_fwd20<It>() : __fwd<It>) {
      __range_insert<0, End>(at, f, l, __count(f, l));
    } else if (pos == __e) {
      for (; f != l; ++f)
        if constexpr (End) push_back(*f);
        else insert(__e, *f);
    } else if (f != l) {
      vector t(f, l, __a);
      __range_insert<1, End>(at, t.__b, t.__e, t.size());
    }
    return __b + at;
  }
  T* insert(const T* pos, initializer_list<T> il) { return insert(pos, il.begin(), il.end()); }
  T* erase(const T* f, const T* l) {
    T* d = __b + (f - __b);
    if (f == l) return d;
    T* s = __b + (l - __b);
    T* r = d;
    d = __assign<1>(s, __e, d);
    __erase_end(d);
    return r;
  }
  T* erase(const T* pos) {
    if constexpr (is_nothrow_destructible_v<T>) return erase(pos, pos + 1);
    T* d = __b + (pos - __b);
    for (T* s = d + 1; s != __e; ++s) s[-1] = static_cast<T&&>(*s);
    --__e;
    __AT::destroy(__a, __e);
    return d;
  }
  void resize(unsigned long n) {
    unsigned long sz = size();
    if (n < sz) {
      __erase_end(__b + n);
    } else if (n > sz) {
      n -= sz;
      if (static_cast<unsigned long>(__c - __e) >= n) __e = __ufill<false>(__e, n, nullptr);
      else __grow_fill<false>(__len(n, "vector::_M_default_append"), sz, n, nullptr);
    }
  }
  void resize(unsigned long n, const T& v) {
    unsigned long sz = size();
    if (n < sz) {
      __erase_end(__b + n);
    } else if (n > sz) {
      __fill_insert(sz, n - sz, v);
    }
  }
  void swap(vector& o) noexcept {
    T* t = __b; __b = o.__b; o.__b = t;
    t = __e; __e = o.__e; o.__e = t;
    t = __c; __c = o.__c; o.__c = t;
    __ftl_aswap(__a, o.__a);
  }
  friend void swap(vector& a, vector& b) noexcept { a.swap(b); }
};
template <class T, class A, class P> requires(!is_same_v<A, allocator<T>>) unsigned long erase_if(vector<T, A>& v, P pred) {
  T* e = v.begin();
  for (T* p = e; p != v.end(); ++p)
    if (!pred(*p)) {
      if (e != p) *e = static_cast<T&&>(*p);
      ++e;
    }
  unsigned long n = static_cast<unsigned long>(v.end() - e);
  v.erase(e, v.end());
  return n;
}
template <class T, class A, class U> requires(!is_same_v<A, allocator<T>>) unsigned long erase(vector<T, A>& v, const U& x) {
  return erase_if(v, [&](const T& y) { return y == x; });
}
template <class T> using __ftl_pmr_vector = vector<T, pmr::polymorphic_allocator<T>>;
template <class R, class V = void> using __ftl_pmr_generator = generator<R, V, pmr::polymorphic_allocator<>>;
template <class It> using __ftl_pmr_match_results = match_results<It, pmr::polymorphic_allocator<sub_match<It>>>;
using __ftl_pmr_cmatch = __ftl_pmr_match_results<const char*>;
using __ftl_pmr_smatch = __ftl_pmr_match_results<string::const_iterator>;
using __ftl_pmr_wcmatch = __ftl_pmr_match_results<const wchar_t*>;
using __ftl_pmr_wsmatch = __ftl_pmr_match_results<basic_string<wchar_t>::const_iterator>;
[[ftl::hooks(lib_astring = __ftl_astring)]];
template <class C, class Tr = char_traits<C>, class A = allocator<C>> class __ftl_astring {
  using __AT = allocator_traits<A>;
  using __sv = basic_string_view<C, Tr>;
  static constexpr unsigned long __lc = 16 / sizeof(C) - 1;
  C* __p = nullptr;
  unsigned long __n = 0;
  __ftl_no_unique_address A __a;
  union {
    C __local[16 / sizeof(C)];
    unsigned long __cap;
  };
  C* __create(unsigned long& cap, unsigned long old) {
    if (cap > max_size()) throw length_error("basic_string::_M_create");
    if (cap > old && cap < 2 * old) cap = 2 * old;
    return __AT::__alloc(__a, cap + 1);
  }
  void __dispose() {
    if (__p) __AT::__dealloc(__a, __p, __cap + 1);
    __p = nullptr;
  }
  void __set_len(unsigned long n) {
    __n = n;
    data()[n] = C();
  }
  void __init(const C* s, unsigned long n) {
    if (n > __lc) {
      unsigned long cap = n;
      __p = __create(cap, 0);
      __cap = cap;
    }
    if (n) __builtin_memcpy(data(), s, n * sizeof(C));
    __set_len(n);
  }
  void __replace(unsigned long pos, unsigned long n1, const C* s, unsigned long n2, C c = C()) {
    if (n2 > max_size() - (__n - n1)) throw length_error(s ? "basic_string::_M_replace" : "basic_string::_M_replace_aux");
    unsigned long tail = __n - pos - n1, len = __n - n1 + n2;
    C* d = data();
    if (len <= capacity()) {
      C* p = d + pos;
      bool self = s && s >= d && s <= d + __n;
      if (self && n2 && n2 <= n1) __builtin_memmove(p, s, n2 * sizeof(C));
      if (tail && n1 != n2) __builtin_memmove(p + n2, p + n1, tail * sizeof(C));
      if (!self) __fill(p, s, n2, c);
      else if (n2 > n1) {
        unsigned long k = s + n2 <= p + n1 ? n2 : s >= p + n1 ? 0 : (unsigned long)(p + n1 - s);
        __builtin_memmove(p, s, k * sizeof(C));
        __builtin_memcpy(p + k, s >= p + n1 ? s + (n2 - n1) : p + n2, (n2 - k) * sizeof(C));
      }
    } else {
      unsigned long cap = len;
      C* nb = __create(cap, capacity());
      if (pos) __builtin_memcpy(nb, d, pos * sizeof(C));
      __fill(nb + pos, s, n2, c);
      if (tail) __builtin_memcpy(nb + pos + n2, d + pos + n1, tail * sizeof(C));
      __dispose();
      __p = nb;
      __cap = cap;
    }
    __set_len(len);
  }
  static void __fill(C* d, const C* s, unsigned long n, C c) {
    if (s) {
      if (n) __builtin_memcpy(d, s, n * sizeof(C));
    } else {
      for (unsigned long i = 0; i < n; ++i) d[i] = c;
    }
  }
  void __check(unsigned long pos, const char* fmt) const {
    if (pos > __n) __ftl_sv_range(fmt, pos, __n);
  }
  void __take(__ftl_astring& o) {
    if (o.__p) {
      __p = o.__p;
      __cap = o.__cap;
      __n = o.__n;
      o.__p = nullptr;
    } else {
      __builtin_memcpy(__local, o.__local, sizeof __local);
      __n = o.__n;
    }
    o.__set_len(0);
  }
public:
  using traits_type = Tr;
  using value_type = C;
  using allocator_type = A;
  using size_type = unsigned long;
  using difference_type = long;
  using reference = C&;
  using const_reference = const C&;
  using pointer = C*;
  using const_pointer = const C*;
  using iterator = __ftl_contig_iter<C>;
  using const_iterator = __ftl_contig_iter<const C>;
  using reverse_iterator = std::reverse_iterator<iterator>;
  using const_reverse_iterator = std::reverse_iterator<const_iterator>;
  static constexpr unsigned long npos = ~0ul;
  __ftl_astring() noexcept(is_nothrow_default_constructible_v<A>) { __local[0] = C(); }
  explicit __ftl_astring(const A& a) noexcept : __a(a) { __local[0] = C(); }
  __ftl_astring(const C* s, const A& a = A()) : __a(a) { __init(s, Tr::length(s)); }
  __ftl_astring(const C* s, unsigned long n, const A& a = A()) : __a(a) { __init(s, n); }
  __ftl_astring(unsigned long n, C c, const A& a = A()) : __a(a) {
    if (n > __lc) {
      unsigned long cap = n;
      __p = __create(cap, 0);
      __cap = cap;
    }
    __fill(data(), nullptr, n, c);
    __set_len(n);
  }
  explicit __ftl_astring(__sv v, const A& a = A()) : __a(a) { __init(v.data(), v.size()); }
  template <class P> static constexpr bool __itp = is_convertible_v<P, __ftl_contig_iter<const C>>;
  template <class It> static constexpr bool __rawp = __ftl_direct_v<It> && is_same_v<remove_cv_t<__ftl_elem_t<It>>, C>;
  template <class T> static constexpr bool __svl = is_convertible_v<const T&, __sv> && !is_convertible_v<const T&, const C*>;
  template <class T> requires __svl<T> __ftl_astring(const T& t, unsigned long pos, unsigned long n, const A& a = A()) : __a(a) {
    __sv v = __sv(t).substr(pos, n);
    __init(v.data(), v.size());
  }
  template <class It> requires __ftl_iter_arg<It>
  __ftl_astring(It f0, It l0, const A& a = A()) : __a(a) {
    if constexpr (__ftl_direct_v<It> && is_same_v<remove_cv_t<__ftl_elem_t<It>>, C>) {
      __init(__ftl_raw_it(f0), static_cast<unsigned long>(__ftl_raw_it(l0) - __ftl_raw_it(f0)));
    } else {
      __local[0] = C();
      try {
        auto f = __ftl_unwrap(f0), l = __ftl_unwrap(l0);
        if constexpr (__ftl_fwd17<It>()) {
          unsigned long n = 0;
          if constexpr (requires { l - f; }) n = (unsigned long)(l - f);
          else for (auto i = f; i != l; ++i) ++n;
          if (n > __lc) __p = __create(__cap = n, 0);
          for (C* d = data(); f != l; ++f) *d++ = *f;
          __set_len(n);
        } else for (; f != l; ++f) push_back(*f);
      } catch (...) {
        __dispose();
        throw;
      }
    }
  }
  __ftl_astring(initializer_list<C> il, const A& a = A()) : __a(a) { __init(il.begin(), il.size()); }
  __ftl_astring(const __ftl_astring& o) : __a(__AT::select_on_container_copy_construction(o.__a)) { __init(o.data(), o.__n); }
  __ftl_astring(const __ftl_astring& o, const type_identity_t<A>& a) : __a(a) { __init(o.data(), o.__n); }
  __ftl_astring(const __ftl_astring& o, unsigned long pos, const A& a) : __ftl_astring(o, pos, npos, a) {}
  __ftl_astring(const __ftl_astring& o, unsigned long pos, unsigned long n = npos, const A& a = A()) : __a(a) {
    o.__check(pos, "basic_string::basic_string: __pos (which is %lu) > this->size() (which is %lu)");
    __init(o.data() + pos, n < o.__n - pos ? n : o.__n - pos);
  }
  __ftl_astring(__ftl_astring&& o) noexcept : __a(static_cast<A&&>(o.__a)) { __take(o); }
  __ftl_astring(__ftl_astring&& o, const type_identity_t<A>& a) : __a(a) {
    if (__a == o.__a) __take(o);
    else {
      __init(o.data(), o.__n);
      if (!o.__p) o.__set_len(0);
    }
  }
  ~__ftl_astring() { __dispose(); }
  __ftl_astring& operator=(const __ftl_astring& o) {
    if (this == &o) return *this;
    if constexpr (__AT::propagate_on_container_copy_assignment::value) {
      if (!(__a == o.__a)) {
        __dispose();
        __set_len(0);
      }
      __a = o.__a;
    }
    __replace(0, __n, o.data(), o.__n);
    return *this;
  }
  __ftl_astring& operator=(__ftl_astring&& o) noexcept(__ftl_move_assign_nx<A>) {
    if (this == &o) return *this;
    if constexpr (__AT::propagate_on_container_move_assignment::value) {
      __dispose();
      __a = static_cast<A&&>(o.__a);
      __take(o);
    } else if (o.__p && __a == o.__a) {
      __dispose();
      __take(o);
    } else {
      __replace(0, __n, o.data(), o.__n);
      o.__set_len(0);
    }
    return *this;
  }
  __ftl_astring& operator=(const C* s) { return assign(s); }
  __ftl_astring& operator=(C c) {
    __replace(0, __n, nullptr, 1, c);
    return *this;
  }
  __ftl_astring& operator=(__sv v) { return assign(v.data(), v.size()); }
  template <class It> requires __ftl_iter_arg<It> __ftl_astring& assign(It f, It l) {
    if constexpr (__rawp<It>) return assign((const C*)__ftl_raw_it(f), (unsigned long)(__ftl_raw_it(l) - __ftl_raw_it(f)));
    else return *this = __ftl_astring(f, l, __a);
  }
  __ftl_astring& assign(const C* s, unsigned long n) {
    __replace(0, __n, s, n);
    return *this;
  }
  __ftl_astring& assign(const C* s) { return assign(s, Tr::length(s)); }
  __ftl_astring& assign(__sv v) { return assign(v.data(), v.size()); }
  __ftl_astring& assign(const __ftl_astring& o) { return *this = o; }
  __ftl_astring& assign(const __ftl_astring& o, unsigned long pos, unsigned long n = npos) {
    o.__check(pos, "basic_string::assign: __pos (which is %lu) > this->size() (which is %lu)");
    return assign(__sv(o.data() + pos, n < o.__n - pos ? n : o.__n - pos));
  }
  __ftl_astring& assign(__ftl_astring&& o) { return *this = static_cast<__ftl_astring&&>(o); }
  __ftl_astring& assign(unsigned long n, C c) {
    __replace(0, __n, nullptr, n, c);
    return *this;
  }
  A get_allocator() const noexcept { return __a; }
  operator __sv() const noexcept { return __sv(data(), __n); }
  C* data() noexcept { return __p ? __p : __local; }
  const C* data() const noexcept { return __p ? __p : __local; }
  const C* c_str() const noexcept { return data(); }
  unsigned long size() const noexcept { return __n; }
  unsigned long length() const noexcept { return __n; }
  unsigned long capacity() const noexcept { return __p ? __cap : __lc; }
  unsigned long max_size() const noexcept {
    unsigned long m = __AT::max_size(__a), d = 0x7fffffffffffffffUL / sizeof(C);
    return (m < d ? m : d) - 1;
  }
  bool empty() const noexcept { return __n == 0; }
  iterator begin() noexcept { return iterator(data()); }
  const_iterator begin() const noexcept { return const_iterator(data()); }
  iterator end() noexcept { return iterator(data() + __n); }
  const_iterator end() const noexcept { return const_iterator(data() + __n); }
  const_iterator cbegin() const noexcept { return begin(); }
  const_iterator cend() const noexcept { return end(); }
  unsigned long __off(const_iterator i) const noexcept { return (unsigned long)(i.p - data()); }
  reverse_iterator rbegin() noexcept { return reverse_iterator(end()); }
  const_reverse_iterator rbegin() const noexcept { return const_reverse_iterator(end()); }
  reverse_iterator rend() noexcept { return reverse_iterator(begin()); }
  const_reverse_iterator rend() const noexcept { return const_reverse_iterator(begin()); }
  const_reverse_iterator crbegin() const noexcept { return rbegin(); }
  const_reverse_iterator crend() const noexcept { return rend(); }
  C& operator[](unsigned long i) { return data()[i]; }
  const C& operator[](unsigned long i) const { return data()[i]; }
  C& at(unsigned long i) {
    if (i >= __n) __ftl_sv_range("basic_string::at: __n (which is %lu) >= this->size() (which is %lu)", i, __n);
    return data()[i];
  }
  const C& at(unsigned long i) const {
    if (i >= __n) __ftl_sv_range("basic_string::at: __n (which is %lu) >= this->size() (which is %lu)", i, __n);
    return data()[i];
  }
  C& front() { return data()[0]; }
  const C& front() const { return data()[0]; }
  C& back() { return data()[__n - 1]; }
  const C& back() const { return data()[__n - 1]; }
  void reserve(unsigned long n) {
    if (n <= capacity()) return;
    C* nb = __create(n, capacity());
    __builtin_memcpy(nb, data(), (__n + 1) * sizeof(C));
    __dispose();
    __p = nb;
    __cap = n;
  }
  void shrink_to_fit() {
    if (!__p || __n == __cap) return;
    C* old = __p;
    unsigned long cap = __cap;
    if (__n <= __lc) {
      __p = nullptr;
      __builtin_memcpy(__local, old, (__n + 1) * sizeof(C));
    } else {
      __p = __AT::__alloc(__a, __n + 1);
      __builtin_memcpy(__p, old, (__n + 1) * sizeof(C));
      __cap = __n;
    }
    __AT::__dealloc(__a, old, cap + 1);
  }
  void clear() noexcept { __set_len(0); }
  void resize(unsigned long n, C c = C()) {
    if (n < __n) __set_len(n);
    else if (n > __n) __replace(__n, 0, nullptr, n - __n, c);
  }
  template <class Op> void resize_and_overwrite(unsigned long n, Op op) {
    reserve(n);
    __set_len(static_cast<unsigned long>(static_cast<Op&&>(op)(data(), static_cast<unsigned long&&>(n))));
  }
  void push_back(C c) {
    if (__n < capacity()) {
      C* d = data();
      d[__n] = c;
      d[++__n] = C();
    } else {
      __replace(__n, 0, nullptr, 1, c);
    }
  }
  void pop_back() { __set_len(__n - 1); }
  __ftl_astring& append(const C* s, unsigned long n) {
    __replace(__n, 0, s, n);
    return *this;
  }
  __ftl_astring& append(const C* s) { return append(s, Tr::length(s)); }
  __ftl_astring& append(__sv v) { return append(v.data(), v.size()); }
  __ftl_astring& append(const __ftl_astring& o) { return append(o.data(), o.__n); }
  __ftl_astring& append(const __ftl_astring& o, unsigned long pos, unsigned long n = npos) {
    o.__check(pos, "basic_string::append: __pos (which is %lu) > this->size() (which is %lu)");
    return append(o.data() + pos, n < o.__n - pos ? n : o.__n - pos);
  }
  template <class T> requires __svl<T> __ftl_astring& append(const T& t, unsigned long pos, unsigned long n = npos) {
    return append(__sv(t).substr(pos, n));
  }
  template <class T> requires __svl<T> __ftl_astring& assign(const T& t, unsigned long pos, unsigned long n = npos) {
    return assign(__sv(t).substr(pos, n));
  }
  template <class T> requires __svl<T> __ftl_astring& insert(unsigned long pos, const T& t, unsigned long pos2, unsigned long n = npos) {
    return insert(pos, __sv(t).substr(pos2, n));
  }
  template <class T> requires __svl<T>
  __ftl_astring& replace(unsigned long pos, unsigned long n, const T& t, unsigned long pos2, unsigned long n2 = npos) {
    return replace(pos, n, __sv(t).substr(pos2, n2));
  }
  __ftl_astring& replace(unsigned long pos, unsigned long n, const __ftl_astring& o, unsigned long pos2, unsigned long n2 = npos) {
    o.__check(pos2, "basic_string::replace: __pos (which is %lu) > this->size() (which is %lu)");
    return replace(pos, n, o.data() + pos2, n2 < o.__n - pos2 ? n2 : o.__n - pos2);
  }
  __ftl_astring& append(unsigned long n, C c) {
    __replace(__n, 0, nullptr, n, c);
    return *this;
  }
  template <class It> requires __ftl_iter_arg<It> __ftl_astring& append(It f, It l) { return replace(end(), end(), f, l); }
  __ftl_astring& operator+=(const __ftl_astring& o) { return append(o.data(), o.__n); }
  __ftl_astring& operator+=(const C* s) { return append(s); }
  __ftl_astring& operator+=(__sv v) { return append(v.data(), v.size()); }
  __ftl_astring& operator+=(C c) {
    push_back(c);
    return *this;
  }
  __ftl_astring& insert(unsigned long pos, const C* s, unsigned long n) {
    __check(pos, "basic_string::replace: __pos (which is %lu) > this->size() (which is %lu)");
    __replace(pos, 0, s, n);
    return *this;
  }
  __ftl_astring& insert(unsigned long pos, const C* s) { return insert(pos, s, Tr::length(s)); }
  __ftl_astring& insert(unsigned long pos, __sv v) { return insert(pos, v.data(), v.size()); }
  __ftl_astring& insert(unsigned long pos, const __ftl_astring& o) { return insert(pos, o.data(), o.__n); }
  __ftl_astring& insert(unsigned long pos, const __ftl_astring& o, unsigned long pos2, unsigned long n = npos) {
    o.__check(pos2, "basic_string::insert: __pos (which is %lu) > this->size() (which is %lu)");
    return insert(pos, o.data() + pos2, n < o.__n - pos2 ? n : o.__n - pos2);
  }
  __ftl_astring& insert(unsigned long pos, unsigned long n, C c) {
    __check(pos, "basic_string::insert: __pos (which is %lu) > this->size() (which is %lu)");
    __replace(pos, 0, nullptr, n, c);
    return *this;
  }
  iterator insert(const_iterator at, C c) {
    unsigned long pos = __off(at);
    __replace(pos, 0, nullptr, 1, c);
    return iterator(data() + pos);
  }
  template <class P> requires __itp<P> iterator insert(P at, unsigned long n, C c) {
    unsigned long pos = __off(at);
    __replace(pos, 0, nullptr, n, c);
    return iterator(data() + pos);
  }
  template <class It> requires __ftl_iter_arg<It> iterator insert(const_iterator at, It f, It l) {
    unsigned long pos = __off(at);
    replace(at, at, f, l);
    return iterator(data() + pos);
  }
  iterator insert(const_iterator at, initializer_list<C> il) { return insert(at, il.begin(), il.end()); }
  __ftl_astring& erase(unsigned long pos = 0, unsigned long n = npos) {
    __check(pos, "basic_string::erase: __pos (which is %lu) > this->size() (which is %lu)");
    __replace(pos, n < __n - pos ? n : __n - pos, nullptr, 0);
    return *this;
  }
  template <class P> requires __itp<P> iterator erase(P at) {
    unsigned long pos = __off(at);
    __replace(pos, 1, nullptr, 0);
    return iterator(data() + pos);
  }
  template <class P> requires __itp<P> iterator erase(P f, const_iterator l) {
    unsigned long pos = __off(f);
    __replace(pos, __off(l) - pos, nullptr, 0);
    return iterator(data() + pos);
  }
  template <class R, class F> void __chars(R& r, F fn) {
    if constexpr (requires { static_cast<const C*>(r.data()); r.size(); })
      fn(static_cast<const C*>(r.data()), (unsigned long)r.size());
    else {
      vector<C> t;
      for (auto i = __ftl_rb(r); i != __ftl_re(r); ++i) t.push_back(*i);
      fn(t.data(), t.size());
    }
  }
  template <class R> __ftl_astring(from_range_t, R&& r, const A& a = A()) : __a(a) {
    __chars(r, [&](const C* p, unsigned long n) { __init(p, n); });
  }
  template <class R> __ftl_astring& append_range(R&& r) {
    __chars(r, [&](const C* p, unsigned long n) { append(p, n); });
    return *this;
  }
  template <class R> __ftl_astring& assign_range(R&& r) {
    __chars(r, [&](const C* p, unsigned long n) { assign(p, n); });
    return *this;
  }
  template <class R> iterator insert_range(const_iterator at, R&& r) {
    unsigned long pos = __off(at);
    __chars(r, [&](const C* p, unsigned long n) { insert(pos, p, n); });
    return iterator(data() + pos);
  }
  template <class R> __ftl_astring& replace_with_range(const_iterator a, const_iterator b, R&& r) {
    unsigned long pos = __off(a), k = __off(b) - pos;
    __chars(r, [&](const C* p, unsigned long n) { replace(pos, k, p, n); });
    return *this;
  }
  __ftl_astring& replace(unsigned long pos, unsigned long n, const C* s, unsigned long n2) {
    __check(pos, "basic_string::replace: __pos (which is %lu) > this->size() (which is %lu)");
    __replace(pos, n < __n - pos ? n : __n - pos, s, n2);
    return *this;
  }
  __ftl_astring& replace(unsigned long pos, unsigned long n, const C* s) { return replace(pos, n, s, Tr::length(s)); }
  __ftl_astring& replace(unsigned long pos, unsigned long n, __sv v) { return replace(pos, n, v.data(), v.size()); }
  __ftl_astring& replace(unsigned long pos, unsigned long n, const __ftl_astring& o) { return replace(pos, n, o.data(), o.__n); }
  __ftl_astring& replace(unsigned long pos, unsigned long n, unsigned long n2, C c) {
    __check(pos, "basic_string::replace: __pos (which is %lu) > this->size() (which is %lu)");
    __replace(pos, n < __n - pos ? n : __n - pos, nullptr, n2, c);
    return *this;
  }
  template <class P> requires __itp<P> __ftl_astring& replace(P a, const_iterator b, __sv v) { return replace(__off(a), __off(b) - __off(a), v.data(), v.size()); }
  template <class P> requires __itp<P> __ftl_astring& replace(P a, const_iterator b, const C* s, unsigned long n) { return replace(__off(a), __off(b) - __off(a), s, n); }
  template <class P> requires __itp<P> __ftl_astring& replace(P a, const_iterator b, const C* s) { return replace(__off(a), __off(b) - __off(a), s); }
  template <class P> requires __itp<P> __ftl_astring& replace(P a, const_iterator b, unsigned long n, C c) { return replace(__off(a), __off(b) - __off(a), n, c); }
  template <class P> requires __itp<P> __ftl_astring& replace(P a, const_iterator b, initializer_list<C> il) { return replace(__off(a), __off(b) - __off(a), il.begin(), il.size()); }
  template <class P, class It> requires(__itp<P> && __ftl_iter_arg<It>) __ftl_astring& replace(P a, const_iterator b, It f, It l) {
    if constexpr (__rawp<It>) return replace(__off(a), __off(b) - __off(a), (const C*)__ftl_raw_it(f), (unsigned long)(__ftl_raw_it(l) - __ftl_raw_it(f)));
    else return replace(__off(a), __off(b) - __off(a), __ftl_astring(f, l, __a));
  }
  __ftl_astring substr(unsigned long pos = 0, unsigned long n = npos) const {
    __check(pos, "basic_string::substr: __pos (which is %lu) > this->size() (which is %lu)");
    return __ftl_astring(data() + pos, n < __n - pos ? n : __n - pos);
  }
  unsigned long copy(C* d, unsigned long n, unsigned long pos = 0) const {
    __check(pos, "basic_string::copy: __pos (which is %lu) > this->size() (which is %lu)");
    if (n > __n - pos) n = __n - pos;
    if (n) __builtin_memcpy(d, data() + pos, n * sizeof(C));
    return n;
  }
  void swap(__ftl_astring& o) noexcept {
    C* p = __p; __p = o.__p; o.__p = p;
    unsigned long n = __n; __n = o.__n; o.__n = n;
    char t[sizeof __local];
    __builtin_memcpy(t, (void*)__local, sizeof t);
    __builtin_memcpy((void*)__local, (void*)o.__local, sizeof t);
    __builtin_memcpy((void*)o.__local, t, sizeof t);
    __ftl_aswap(__a, o.__a);
  }
  friend void swap(__ftl_astring& a, __ftl_astring& b) noexcept { a.swap(b); }
  unsigned long find(__sv v, unsigned long pos = 0) const noexcept { return __sv(*this).find(v, pos); }
  unsigned long find(const C* s, unsigned long pos = 0) const { return __sv(*this).find(__sv(s), pos); }
  unsigned long find(C c, unsigned long pos = 0) const noexcept { return __sv(*this).find(c, pos); }
  unsigned long rfind(__sv v, unsigned long pos = npos) const noexcept { return __sv(*this).rfind(v, pos); }
  unsigned long rfind(const C* s, unsigned long pos = npos) const { return __sv(*this).rfind(__sv(s), pos); }
  unsigned long rfind(C c, unsigned long pos = npos) const noexcept { return __sv(*this).rfind(c, pos); }
  unsigned long find_first_of(__sv v, unsigned long pos = 0) const noexcept { return __sv(*this).find_first_of(v, pos); }
  unsigned long find_first_of(C c, unsigned long pos = 0) const noexcept { return __sv(*this).find(c, pos); }
  unsigned long find_last_of(__sv v, unsigned long pos = npos) const noexcept { return __sv(*this).find_last_of(v, pos); }
  unsigned long find_last_of(C c, unsigned long pos = npos) const noexcept { return __sv(*this).rfind(c, pos); }
  unsigned long find_first_not_of(__sv v, unsigned long pos = 0) const noexcept { return __sv(*this).find_first_not_of(v, pos); }
  unsigned long find_last_not_of(__sv v, unsigned long pos = npos) const noexcept { return __sv(*this).find_last_not_of(v, pos); }
  unsigned long find_first_not_of(C c, unsigned long pos = 0) const noexcept { return __sv(*this).find_first_not_of(__sv(&c, 1), pos); }
  unsigned long find_last_not_of(C c, unsigned long pos = npos) const noexcept { return __sv(*this).find_last_not_of(__sv(&c, 1), pos); }
  unsigned long find(const C* s, unsigned long pos, unsigned long n) const { return find(__sv(s, n), pos); }
  unsigned long rfind(const C* s, unsigned long pos, unsigned long n) const { return rfind(__sv(s, n), pos); }
  unsigned long find_first_of(const C* s, unsigned long pos, unsigned long n) const { return find_first_of(__sv(s, n), pos); }
  unsigned long find_last_of(const C* s, unsigned long pos, unsigned long n) const { return find_last_of(__sv(s, n), pos); }
  unsigned long find_first_not_of(const C* s, unsigned long pos, unsigned long n) const { return find_first_not_of(__sv(s, n), pos); }
  unsigned long find_last_not_of(const C* s, unsigned long pos, unsigned long n) const { return find_last_not_of(__sv(s, n), pos); }
  int compare(__sv v) const noexcept { return __sv(*this).compare(v); }
  int compare(const C* s) const { return __sv(*this).compare(__sv(s)); }
  int compare(unsigned long pos, unsigned long n, __sv v) const { return __sv(*this).substr(pos, n).compare(v); }
  template <class T> requires __svl<T> int compare(unsigned long pos, unsigned long n, const T& t, unsigned long pos2, unsigned long n2 = npos) const {
    return __sv(*this).substr(pos, n).compare(__sv(t).substr(pos2, n2));
  }
  int compare(unsigned long pos, unsigned long n, const __ftl_astring& o) const { return compare(pos, n, o.data(), o.__n); }
  int compare(unsigned long pos, unsigned long n, const __ftl_astring& o, unsigned long pos2, unsigned long n2 = npos) const {
    o.__check(pos2, "basic_string::compare: __pos (which is %lu) > this->size() (which is %lu)");
    return compare(pos, n, o.data() + pos2, n2 < o.__n - pos2 ? n2 : o.__n - pos2);
  }
  int compare(unsigned long pos, unsigned long n, const C* s) const {
    __sv v(s);
    return compare(pos, n, v.data(), v.size());
  }
  int compare(unsigned long pos, unsigned long n, const C* s, unsigned long n2) const {
    __check(pos, "basic_string::compare: __pos (which is %lu) > this->size() (which is %lu)");
    return __sv(data() + pos, n < __n - pos ? n : __n - pos).compare(__sv(s, n2));
  }
  bool starts_with(__sv v) const noexcept { return __sv(*this).starts_with(v); }
  bool starts_with(C c) const noexcept { return __n && data()[0] == c; }
  bool ends_with(__sv v) const noexcept { return __sv(*this).ends_with(v); }
  bool ends_with(C c) const noexcept { return __n && data()[__n - 1] == c; }
  bool contains(__sv v) const noexcept { return __sv(*this).find(v) != npos; }
  bool contains(C c) const noexcept { return __sv(*this).find(c) != npos; }
  friend bool operator==(const __ftl_astring& a, const __ftl_astring& b) noexcept { return __sv(a) == __sv(b); }
  friend bool operator==(const __ftl_astring& a, const C* b) { return __sv(a) == __sv(b); }
  friend bool operator<(const __ftl_astring& a, const __ftl_astring& b) noexcept { return __sv(a).compare(__sv(b)) < 0; }
  friend bool operator<(const __ftl_astring& a, const C* b) { return __sv(a).compare(__sv(b)) < 0; }
  friend bool operator<(const C* a, const __ftl_astring& b) { return __sv(a).compare(__sv(b)) < 0; }
  friend auto operator<=>(const __ftl_astring& a, const __ftl_astring& b) noexcept {
    return __ftl_str_order<Tr>(__sv(a).compare(__sv(b)));
  }
  friend auto operator<=>(const __ftl_astring& a, const C* b) { return __ftl_str_order<Tr>(__sv(a).compare(__sv(b))); }
  static __ftl_astring __cat(const A& al, const C* a, unsigned long na, const C* b, unsigned long nb) {
    __ftl_astring r(__AT::select_on_container_copy_construction(al));
    r.reserve(na + nb);
    r.append(a, na);
    r.append(b, nb);
    return r;
  }
  friend __ftl_astring operator+(const __ftl_astring& a, const __ftl_astring& b) { return __cat(a.__a, a.data(), a.__n, b.data(), b.__n); }
  friend __ftl_astring operator+(const __ftl_astring& a, const C* b) { return __cat(a.__a, a.data(), a.__n, b, Tr::length(b)); }
  friend __ftl_astring operator+(const C* a, const __ftl_astring& b) { return __cat(b.__a, a, Tr::length(a), b.data(), b.__n); }
  template <class Ch> requires is_same_v<Ch, C> friend __ftl_astring operator+(const __ftl_astring& a, Ch c) { return __cat(a.__a, a.data(), a.__n, &c, 1); }
  template <class Ch> requires is_same_v<Ch, C> friend __ftl_astring operator+(Ch c, const __ftl_astring& b) { return __cat(b.__a, &c, 1, b.data(), b.__n); }
  friend __ftl_astring operator+(__ftl_astring&& a, const __ftl_astring& b) { return static_cast<__ftl_astring&&>(a.append(b)); }
  friend __ftl_astring operator+(__ftl_astring&& a, const C* b) { return static_cast<__ftl_astring&&>(a.append(b)); }
  template <class Ch> requires is_same_v<Ch, C> friend __ftl_astring operator+(__ftl_astring&& a, Ch c) { return static_cast<__ftl_astring&&>(a += c); }
  friend __ftl_astring operator+(__ftl_astring&& a, __ftl_astring&& b) { return static_cast<__ftl_astring&&>(a.append(b)); }
  friend __ftl_astring operator+(const __ftl_astring& a, __ftl_astring&& b) {
    return static_cast<__ftl_astring&&>(b.insert(0, a.data(), a.__n));
  }
  friend __ftl_astring operator+(const C* a, __ftl_astring&& b) { return static_cast<__ftl_astring&&>(b.insert(0, a)); }
  template <class Ch> requires is_same_v<Ch, C> friend __ftl_astring operator+(Ch c, __ftl_astring&& b) { return static_cast<__ftl_astring&&>(b.insert(static_cast<unsigned long>(0), 1, c)); }
  friend ostream& operator<<(ostream& o, const __ftl_astring& s) { return o << __sv(s); }
  friend unsigned long __ftl_hash(const __ftl_astring& s) requires is_same_v<Tr, char_traits<C>> {
#ifndef __FTL_STRICT_STD
    if constexpr (is_same_v<C, char>) return __ftl_hash_str(s.data(), static_cast<long>(s.size()));
#endif
    return __ftl_hash_bytes(reinterpret_cast<const char*>(s.data()), static_cast<long>(s.size() * sizeof(C)));
  }
};
template <class C, class Tr = char_traits<C>> using __ftl_pmr_basic_string = __ftl_astring<C, Tr, pmr::polymorphic_allocator<C>>;
using __ftl_pmr_string = __ftl_astring<char, char_traits<char>, pmr::polymorphic_allocator<char>>;
using __ftl_pmr_wstring = __ftl_astring<wchar_t, char_traits<wchar_t>, pmr::polymorphic_allocator<wchar_t>>;
using __ftl_pmr_u8string = __ftl_astring<char8_t, char_traits<char8_t>, pmr::polymorphic_allocator<char8_t>>;
using __ftl_pmr_u16string = __ftl_astring<char16_t, char_traits<char16_t>, pmr::polymorphic_allocator<char16_t>>;
using __ftl_pmr_u32string = __ftl_astring<char32_t, char_traits<char32_t>, pmr::polymorphic_allocator<char32_t>>;
