// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

//@section vector deque queue stack list forward_list map set memory_resource scoped_allocator @alloc
template <class C> struct __ftl_seq_ops {
  friend bool operator==(const C& a, const C& b) { return __ftl_seq_eq(a, b); }
  friend bool operator!=(const C& a, const C& b) { return !__ftl_seq_eq(a, b); }
  template <class D = C> requires __ftl_lt_el<typename D::value_type>
  friend bool operator<(const C& a, const C& b) { return __ftl_seq_relop<0>(a, b); }
  template <class D = C> requires __ftl_lt_el<typename D::value_type>
  friend bool operator>(const C& a, const C& b) { return __ftl_seq_relop<1>(a, b); }
  template <class D = C> requires __ftl_lt_el<typename D::value_type>
  friend bool operator<=(const C& a, const C& b) { return __ftl_seq_relop<2>(a, b); }
  template <class D = C> requires __ftl_lt_el<typename D::value_type>
  friend bool operator>=(const C& a, const C& b) { return __ftl_seq_relop<3>(a, b); }
};
template <class A, class T> concept __ftl_al_hooks = requires(A& a, T* p, const T& c) { a.construct(p, c); } ||
    requires(A& a, T* p) { a.construct(p, *p); } || requires(A& a, T* p) { a.construct(p, static_cast<T&&>(*p)); } ||
    requires(A& a, T* p) { a.construct(p); } || requires(A& a, T* p) { a.destroy(p); };
template <class N> N* __ftl_nnew() {
  if constexpr (alignof(N) <= 16) return (N*)__ftl_node_take(sizeof(N));
  else return (N*)aligned_alloc(alignof(N), sizeof(N));
}
template <class N> void __ftl_ndel(N* p) {
  if constexpr (alignof(N) <= 16) __ftl_node_free((char*)p, sizeof(N));
  else ::free(p);
}
template <class N> struct __ftl_nguard {
  N* n;
  ~__ftl_nguard() {
    if (n) __ftl_ndel<N>(n);
  }
};
template <class N, class C> struct __ftl_ncmp {
  C c;
  bool operator()(N* a, N* b) const { return c(a->v, b->v); }
};
//@section deque queue stack
template <class T, unsigned long B, bool C>
struct __ftl_deque_iter {
  T* cur;
  T* last;
  T** node;
  using __ftl_seg = void;
  typedef T value_type;
  typedef long difference_type;
  typedef conditional_t<C, const T*, T*> pointer;
  typedef conditional_t<C, const T&, T&> reference;
  __ftl_deque_iter() : cur(), last(), node() {}
  template <bool C2> requires(C && !C2) __ftl_deque_iter(const __ftl_deque_iter<T, B, C2>& o) : cur(o.cur), last(o.last), node(o.node) {}
  typedef random_access_iterator_tag iterator_category;
  reference operator*() const { return *cur; }
  pointer operator->() const { return cur; }
  reference operator[](long k) const {
    long o = (cur - (last - B)) + k;
    return node[o >> __builtin_ctzl(B)][o & (long)(B - 1)];
  }
  __ftl_deque_iter& operator++() {
    if (++cur == last) {
      cur = *++node;
      last = cur + B;
    }
    return *this;
  }
  __ftl_deque_iter operator++(int) { __ftl_deque_iter o = *this; ++*this; return o; }
  __ftl_deque_iter& operator--() {
    if (cur == last - B) {
      last = *--node + B;
      cur = last;
    }
    --cur;
    return *this;
  }
  __ftl_deque_iter operator--(int) { __ftl_deque_iter o = *this; --*this; return o; }
  __ftl_deque_iter& operator+=(long k) {
    if (!k) return *this;
    long o = (cur - (last - B)) + k;
    if (o >= 0 && o < (long)B) {
      cur += k;
    } else {
      long d = o >= 0 ? o / (long)B : -((-o - 1) / (long)B) - 1;
      node += d;
      last = *node + B;
      cur = last - B + (o - d * (long)B);
    }
    return *this;
  }
  __ftl_deque_iter& operator-=(long k) { return *this += -k; }
  __ftl_deque_iter operator+(long k) const { __ftl_deque_iter r = *this; r += k; return r; }
  friend __ftl_deque_iter operator+(long k, const __ftl_deque_iter& __i) { return __i + k; }
  __ftl_deque_iter operator-(long k) const { __ftl_deque_iter r = *this; r += -k; return r; }
  template <bool C2> long operator-(const __ftl_deque_iter<T, B, C2>& o) const {
    if (node == o.node) return cur - o.cur;
    return (node - o.node) * (long)B + (cur - last) - (o.cur - o.last);
  }
  template <bool C2> bool operator==(const __ftl_deque_iter<T, B, C2>& o) const { return cur == o.cur; }
  template <bool C2> bool operator!=(const __ftl_deque_iter<T, B, C2>& o) const { return cur != o.cur; }
  template <bool C2> bool operator<(const __ftl_deque_iter<T, B, C2>& o) const { return node < o.node || (node == o.node && cur < o.cur); }
  template <bool C2> bool operator>(const __ftl_deque_iter<T, B, C2>& o) const { return o < *this; }
  template <bool C2> bool operator<=(const __ftl_deque_iter<T, B, C2>& o) const { return !(o < *this); }
  template <bool C2> bool operator>=(const __ftl_deque_iter<T, B, C2>& o) const { return !(*this < o); }
  template <bool C2> strong_ordering operator<=>(const __ftl_deque_iter<T, B, C2>& o) const { return node != o.node ? node <=> o.node : cur <=> o.cur; }
};
template <class T, unsigned long B, bool C> void __ftl_seg_next(__ftl_deque_iter<T, B, C>& i) {
  i.cur = *++i.node;
  i.last = i.cur + B;
}
template <class T, unsigned long B, bool C> void __ftl_seg_prev(__ftl_deque_iter<T, B, C>& i) {
  i.cur = i.last = *--i.node + B;
}
template <class T, unsigned long B, bool C> T* __ftl_seg_first(const __ftl_deque_iter<T, B, C>& i) { return i.last - B; }
template <class It> constexpr bool __ftl_seg_flat_v = false;
template <class T, unsigned long B, bool C> constexpr bool __ftl_seg_flat_v<__ftl_deque_iter<T, B, C>> = is_trivially_copyable_v<T>;
template <class It, class T> void __ftl_seg_fill(It first, It last, const T& v) {
  for (; first.node != last.node; __ftl_seg_next(first)) std::fill(first.cur, first.last, v);
  std::fill(first.cur, last.cur, v);
}
template <class It, class T> It __ftl_seg_find(It first, It last, const T& v) {
  using P = typename It::pointer;
  for (;; __ftl_seg_next(first)) {
    bool end = first.node == last.node;
    P e = end ? last.cur : first.last, p = std::find(P(first.cur), e, v);
    if (p != e || end) return first.cur += p - P(first.cur), first;
  }
}
template <class It, class T> long __ftl_seg_count(It first, It last, const T& v) {
  using P = typename It::pointer;
  long n = 0;
  for (; first.node != last.node; __ftl_seg_next(first)) n += std::count(P(first.cur), P(first.last), v);
  return n + std::count(P(first.cur), P(last.cur), v);
}
template <class It, class T> T __ftl_seg_accumulate(It first, It last, T init) {
  using P = typename It::pointer;
  for (; first.node != last.node; __ftl_seg_next(first))
    init = std::accumulate(P(first.cur), P(first.last), static_cast<T&&>(init));
  return std::accumulate(P(first.cur), P(last.cur), static_cast<T&&>(init));
}
template <bool Move, class T, class O> O __ftl_seg_put(T* f, T* l, O out) {
  while (f != l) {
    long n = l - f, r = out.last - out.cur;
    T* e = f + (n < r ? n : r);
    if constexpr (Move) std::move(f, e, out.cur);
    else std::copy(f, e, out.cur);
    if (n < r) return out.cur += n, out;
    f = e;
    __ftl_seg_next(out);
  }
  return out;
}
template <bool Move, class T, class O> O __ftl_seg_put_back(T* f, T* l, O out) {
  while (f != l) {
    if (out.cur == __ftl_seg_first(out)) __ftl_seg_prev(out);
    long n = l - f, r = out.cur - __ftl_seg_first(out);
    T* b = l - (n < r ? n : r);
    if constexpr (Move) std::move_backward(b, l, out.cur);
    else std::copy_backward(b, l, out.cur);
    out.cur -= l - b;
    l = b;
  }
  return out;
}
template <bool Move, class It, class O> O __ftl_seg_copy_fw(It f, It l, O out) {
  if constexpr (__ftl_seg_flat_v<It>) {
    using P = typename It::pointer;
    for (; f.node != l.node; __ftl_seg_next(f)) out = Move ? std::move(P(f.cur), P(f.last), out) : std::copy(P(f.cur), P(f.last), out);
    return Move ? std::move(P(f.cur), P(l.cur), out) : std::copy(P(f.cur), P(l.cur), out);
  } else if constexpr (__ftl_direct_v<It> && __ftl_seg_flat_v<O>) {
    return __ftl_seg_put<Move>(__ftl_raw_it(f), __ftl_raw_it(l), out);
  } else {
    for (; f != l; ++f, (void)++out)
      if constexpr (Move) *out = std::move(*f);
      else *out = *f;
    return out;
  }
}
template <bool Move, class It, class O> O __ftl_seg_copy_bw(It f, It l, O out) {
  if constexpr (__ftl_seg_flat_v<It>) {
    using P = typename It::pointer;
    for (; f.node != l.node; __ftl_seg_prev(l))
      out = Move ? std::move_backward(P(__ftl_seg_first(l)), P(l.cur), out) : std::copy_backward(P(__ftl_seg_first(l)), P(l.cur), out);
    return Move ? std::move_backward(P(f.cur), P(l.cur), out) : std::copy_backward(P(f.cur), P(l.cur), out);
  } else if constexpr (__ftl_direct_v<It> && __ftl_seg_flat_v<O>) {
    return __ftl_seg_put_back<Move>(__ftl_raw_it(f), __ftl_raw_it(l), out);
  } else {
    while (f != l)
      if constexpr (Move) *--out = std::move(*--l);
      else *--out = *--l;
    return out;
  }
}
template <class It, class O> O __ftl_seg_copy(It f, It l, O out) { return __ftl_seg_copy_fw<false>(f, l, out); }
template <class It, class O> O __ftl_seg_move(It f, It l, O out) { return __ftl_seg_copy_fw<true>(f, l, out); }
template <class It, class O> O __ftl_seg_copy_backward(It f, It l, O out) { return __ftl_seg_copy_bw<false>(f, l, out); }
template <class It, class O> O __ftl_seg_move_backward(It f, It l, O out) { return __ftl_seg_copy_bw<true>(f, l, out); }
template <class T, class B> bool __ftl_seg_eq(T* f, T* l, B& o) {
  if constexpr (__ftl_direct_v<B>) {
    B p = o;
    o += l - f;
    return std::equal(f, l, p);
  } else {
    using P = typename B::pointer;
    while (f != l) {
      long n = l - f, r = o.last - o.cur;
      T* e = f + (n < r ? n : r);
      if (!std::equal(f, e, P(o.cur))) return false;
      if (n < r) return o.cur += n, true;
      f = e;
      __ftl_seg_next(o);
    }
    return true;
  }
}
template <class A, class B> bool __ftl_seg_equal(A f1, A l1, B f2) {
  if constexpr (__ftl_direct_v<A>) return __ftl_seg_eq(__ftl_raw_it(f1), __ftl_raw_it(l1), f2);
  else {
    using P = typename A::pointer;
    for (; f1.node != l1.node; __ftl_seg_next(f1))
      if (!__ftl_seg_eq(P(f1.cur), P(f1.last), f2)) return false;
    return __ftl_seg_eq(P(f1.cur), P(l1.cur), f2);
  }
}
template <bool S, class A> constexpr bool __ftl_always_equal = true;
template <class A> constexpr bool __ftl_always_equal<false, A> = allocator_traits<A>::is_always_equal::value;
struct __ftl_std_alloc {
  __ftl_std_alloc() = default;
  template <class X> __ftl_std_alloc(const X&) {}
};
template <class T, class A = allocator<T>>
class deque : public __ftl_seq_ops<deque<T, A>> {
  using __ftl_lazy_members = void;
  static constexpr bool __std = is_same_v<A, allocator<T>>;
  using __ftl_relocatable = conditional_t<__std, void, int>;
  using __ftl_member_swap = conditional_t<__std, int, void>;
  static constexpr unsigned long B = sizeof(T) <= 1 ? 512 : sizeof(T) <= 2 ? 256 : sizeof(T) <= 4 ? 128
                                     : sizeof(T) <= 8 ? 64 : sizeof(T) <= 16 ? 32 : sizeof(T) <= 32 ? 16
                                     : sizeof(T) <= 64 ? 8 : sizeof(T) <= 128 ? 4 : 2;
  T** m = nullptr;
  long mcap = 0;
  T *__first_cur = nullptr, *__first_blk = nullptr, *__end_cur = nullptr, *__end_last = nullptr;
  T **__first_node = nullptr, **__end_node = nullptr;
  __ftl_no_unique_address conditional_t<__std, __ftl_std_alloc, A> __a;
  static T* __block() {
    T* p = (T*)(alignof(T) > 16 ? aligned_alloc(alignof(T), B * sizeof(T)) : malloc(B * sizeof(T)));
    return p ? p : (T*)__ftl_alloc((long)(B * sizeof(T)));
  }
  T* __new_block() { return allocator_traits<A>::__alloc(__a, B); }
  void __free_block(T* p) { allocator_traits<A>::__dealloc(__a, p, B); }
  T** __new_map(long n) {
    __ftl_rebind<A, T*> ma(__a);
    return allocator_traits<__ftl_rebind<A, T*>>::__alloc(ma, (unsigned long)n);
  }
  void __free_map() {
    if (!m) return;
    __ftl_rebind<A, T*> ma(__a);
    allocator_traits<__ftl_rebind<A, T*>>::__dealloc(ma, m, (unsigned long)mcap);
  }
  void __swap_state(deque& o) {
    T** a = m; m = o.m; o.m = a;
    long t = mcap; mcap = o.mcap; o.mcap = t;
    T* p = __first_cur; __first_cur = o.__first_cur; o.__first_cur = p;
    p = __first_blk; __first_blk = o.__first_blk; o.__first_blk = p;
    p = __end_cur; __end_cur = o.__end_cur; o.__end_cur = p;
    p = __end_last; __end_last = o.__end_last; o.__end_last = p;
    a = __first_node; __first_node = o.__first_node; o.__first_node = a;
    a = __end_node; __end_node = o.__end_node; o.__end_node = a;
  }
  void __remap() {
    if (!m) {
      mcap = 8;
      if constexpr (__std) m = (T**)__ftl_alloc(mcap * (long)sizeof(T*));
      else m = this->__new_map(mcap);
      __first_node = __end_node = m + 4;
      if constexpr (__std) *__first_node = __block();
      else
        try {
          *__first_node = this->__new_block();
        } catch (...) {
          this->__free_map();
          m = nullptr;
          throw;
        }
      __first_cur = __first_blk = __end_cur = *__first_node;
      __end_last = __first_blk + B - 1;
      return;
    }
    long used = __end_node - __first_node + 1, nc = mcap;
    while (nc < used * 2 + 4) nc *= 2;
    long nb = (nc - used) / 2;
    if (nc == mcap) {
      memmove((void*)(m + nb), (void*)__first_node, used * sizeof(T*));
    } else {
      T** nm;
      if constexpr (__std) nm = (T**)__ftl_alloc(nc * (long)sizeof(T*));
      else nm = this->__new_map(nc);
      memcpy((void*)(nm + nb), (void*)__first_node, used * sizeof(T*));
      if constexpr (__std) ::free(m);
      else this->__free_map();
      m = nm;
      mcap = nc;
    }
    __first_node = m + nb;
    __end_node = __first_node + used - 1;
  }
  void __back_block() {
    if (!m || __end_node + 1 == m + mcap) __remap();
    if constexpr (__std) *++__end_node = __block();
    else *++__end_node = this->__new_block();
    __end_cur = *__end_node;
    __end_last = __end_cur + B - 1;
  }
  T* __front_slot() {
    if (!m) __remap();
    if (__first_cur != __first_blk) return __first_cur - 1;
    if (__first_node == m) __remap();
    if constexpr (__std) *--__first_node = __block();
    else *--__first_node = this->__new_block();
    __first_blk = *__first_node;
    __first_cur = __first_blk + B;
    return __first_cur - 1;
  }
  T* __slot_at(unsigned long i) const {
    unsigned long o = (unsigned long)(__first_cur - __first_blk) + i;
    return __first_node[o / B] + o % B;
  }
  static constexpr bool __flat = is_trivially_copyable_v<T> && (__std || !__ftl_al_hooks<A, T>);
  void __shift(long f, long t, long k) {
    long o = __first_cur - __first_blk;
    for (long d = 0; d < k;) {
      long a = t < f ? f + d : f + k - d - 1, b = a + t - f, c = k - d;
      long ra = t < f ? (long)B - (o + a) % (long)B : (o + a) % (long)B + 1;
      long rb = t < f ? (long)B - (o + b) % (long)B : (o + b) % (long)B + 1;
      c = c < ra ? c : ra;
      c = c < rb ? c : rb;
      if (c == 1) __builtin_memcpy((void*)__slot_at(b), (const void*)__slot_at(a), sizeof(T));
      else if (t < f) memmove((void*)__slot_at(b), (const void*)__slot_at(a), c * sizeof(T));
      else memmove((void*)__slot_at(b - c + 1), (const void*)__slot_at(a - c + 1), c * sizeof(T));
      d += c;
    }
  }
  void __cap(unsigned long k) const {
    if (k > max_size()) __ftl_str_length_fail("cannot create std::deque larger than max_size()");
  }
  template <class It> static constexpr bool __bulk =
      __flat && ((__ftl_direct_v<It> && is_same_v<remove_const_t<__ftl_elem_t<It>>, T>)
                 || is_same_v<It, __ftl_deque_iter<T, B, false>> || is_same_v<It, __ftl_deque_iter<T, B, true>>);
  static constexpr bool __flat_fill = __flat && is_trivially_constructible_v<T, const T&> && is_trivially_copy_assignable_v<T>;
  template <class It> void __put_all(It f, It l) {
    if constexpr (__bulk<It> && __ftl_direct_v<It>) __append(__ftl_raw_it(f), l - f);
    else if constexpr (__bulk<It>) __append_dq(f, l);
    else for (; f != l; ++f) emplace_back(*f);
  }
  void __append_dq(__ftl_deque_iter<T, B, true> i, __ftl_deque_iter<T, B, true> e) {
    while (i != e) {
      long t = (i.node == e.node ? e.cur : i.last) - i.cur;
      __append(i.cur, t);
      i += t;
    }
  }
  void __fill(long c, const T& v) {
    if constexpr (__flat_fill) {
      if (c <= 4) {
        for (; c > 0; --c) push_back(v);
        return;
      }
      T x(v);
      if (!m) __remap();
      while (c > 0) {
        long r = __end_last - __end_cur + 1, t = c < r ? c : r;
        std::fill_n(__end_cur, t, x);
        c -= t;
        if (t < r) __end_cur += t;
        else __end_cur = __end_last, __back_block();
      }
    } else if constexpr (__safe<const T&>) {
      for (; c > 0; --c) push_back(v);
    } else {
      long k = 0;
      this->__pushes(false, k, [&] { for (; k < c; ++k) push_back(v); });
    }
  }
  void __fill_new(long c) {
    if constexpr (__flat_fill && is_trivially_default_constructible_v<T>) __fill(c, T());
    else if constexpr (__std && is_nothrow_default_constructible_v<T>) for (; c > 0; --c) emplace_back();
    else {
      long k = 0;
      this->__pushes(false, k, [&] { for (; k < c; ++k) emplace_back(); });
    }
  }
  void __drop_back(long c) {
    if constexpr (__flat || (__std && is_trivially_destructible_v<T>)) {
      for (long r; c > (r = __end_cur - (__end_last + 1 - B)); c -= r + 1) __back_block_done();
      __end_cur -= c;
    } else {
      for (; c > 0; --c) pop_back();
    }
  }
  void __drop_front(long c) {
    if constexpr (__flat || (__std && is_trivially_destructible_v<T>)) {
      for (long r; c >= (r = __first_blk + B - __first_cur); c -= r) __front_block_done();
      __first_cur += c;
    } else {
      for (; c > 0; --c) pop_front();
    }
  }
  void __grow_front(long count) {
    while (count > 0) {
      if (__first_cur == __first_blk) __front_slot();
      const long space = __first_cur - __first_blk;
      const long chunk = count < space ? count : space;
      __first_cur -= chunk;
      count -= chunk;
    }
  }
  void __append(const T* p, long c) {
    if (!m) __remap();
    while (c > 0) {
      long r = __end_last - __end_cur + 1, t = c < r ? c : r;
      memcpy((void*)__end_cur, (const void*)p, t * sizeof(T));
      p += t, c -= t;
      if (t < r) __end_cur += t;
      else __end_cur = __end_last, __back_block();
    }
  }
 public:
  typedef T value_type;
  typedef unsigned long size_type;
  typedef T& reference;
  typedef const T& const_reference;
  typedef T* pointer;
  typedef const T* const_pointer;
  typedef long difference_type;
  typedef __ftl_deque_iter<T, B, false> iterator;
  typedef __ftl_deque_iter<T, B, true> const_iterator;
  typedef __ftl_rev_it<iterator> reverse_iterator;
  typedef __ftl_rev_it<const_iterator> const_reverse_iterator;
  typedef A allocator_type;
  deque() {}
  explicit deque(const A& a) noexcept : __a(a) {}
  deque(const deque& o) requires(__std) : deque() { __copy(o); }
  deque(const deque& o) requires(!__std) : deque(o, o.__copy_alloc()) {}
  A __copy_alloc() const { return allocator_traits<A>::select_on_container_copy_construction(__a); }
  deque(const deque& o, const type_identity_t<A>& a) : deque(a) { __copy(o); }
  void __copy(const deque& o) {
    if constexpr (__flat && is_trivially_constructible_v<T, const T&>) {
      __append_dq(o.begin(), o.end());
    } else {
      for (const_iterator i = o.begin(), e = o.end(); i != e; ++i) push_back(*i);
    }
  }
  deque(deque&& o) : __a(static_cast<decltype(o.__a)&&>(o.__a)) { __swap_state(o); }
  deque(deque&& o, const type_identity_t<A>& a) : deque(a) {
    if constexpr (__std) __swap_state(o);
    else if (__a == o.__a) __swap_state(o);
    else {
      for (T& x : o) push_back(static_cast<T&&>(x));
      o.clear();
    }
  }
  deque& operator=(const deque& o) {
    if (this != &o) {
      if constexpr (!__std && allocator_traits<A>::propagate_on_container_copy_assignment::value) {
        if (!(__a == o.__a)) {
          deque e(__a);
          __swap_state(e);
        }
        __a = o.__a;
      }
      if constexpr (__std && __flat && is_trivially_constructible_v<T, const T&>) clear(), __copy(o);
      else __assign(o.begin(), o.end());
    }
    return *this;
  }
  deque& operator=(deque&& o) noexcept(__ftl_always_equal<__std, A>) {
    if (this != &o) {
      if constexpr (__std) {
        clear();
        __swap_state(o);
      } else if (allocator_traits<A>::propagate_on_container_move_assignment::value || __a == o.__a) {
        {
          deque e(__a);
          __swap_state(e);
        }
        if constexpr (allocator_traits<A>::propagate_on_container_move_assignment::value) __a = static_cast<A&&>(o.__a);
        __swap_state(o);
      } else {
        __assign(make_move_iterator(o.begin()), make_move_iterator(o.end()));
        o.clear();
      }
    }
    return *this;
  }
  ~deque() {
    clear();
    if constexpr (__std) {
      if (m) ::free(*__first_node);
      ::free(m);
    } else {
      if (m) this->__free_block(*__first_node);
      this->__free_map();
    }
  }
  explicit deque(unsigned long cnt) : deque() {
    if (cnt > max_size()) __ftl_str_length_fail("cannot create std::deque larger than max_size()");
    __fill_new((long)cnt);
  }
  deque(unsigned long cnt, const T& v) : deque() {
    if (cnt > max_size()) __ftl_str_length_fail("cannot create std::deque larger than max_size()");
    __fill((long)cnt, v);
  }
  deque(initializer_list<T> il) : deque() {
    __put_all(il.begin(), il.end());
  }
  template <class It> requires __ftl_iter_arg<It> deque(It f, It l) : deque() {
    __put_all(f, l);
  }
  template <class R> deque(from_range_t, R&& r) : deque() { append_range(r); }
  A get_allocator() const noexcept {
    if constexpr (__std) return A();
    else return __a;
  }
  explicit deque(unsigned long k, const A& a) : deque(a) {
    if (k > max_size()) __ftl_str_length_fail("cannot create std::deque larger than max_size()");
    __fill_new((long)k);
  }
  deque(unsigned long k, const T& v, const A& a) : deque(a) {
    if (k > max_size()) __ftl_str_length_fail("cannot create std::deque larger than max_size()");
    __fill((long)k, v);
  }
  template <class It> requires __ftl_iter_arg<It> deque(It f, It l, const A& a) : deque(a) {
    __put_all(f, l);
  }
  template <class R> deque(from_range_t, R&& r, const A& a) : deque(a) { append_range(r); }
  deque(initializer_list<T> il, const A& a) : deque(a) {
    __put_all(il.begin(), il.end());
  }
  deque& operator=(initializer_list<T> il) requires(!__std) {
    __assign(il.begin(), il.end());
    return *this;
  }
  void swap(deque& o) noexcept {
    __swap_state(o);
    if constexpr (!__std) __ftl_aswap(__a, o.__a);
  }
  void push_back(const T& x) { emplace_back(x); }
  void push_back(T&& x) { emplace_back(static_cast<T&&>(x)); }
  void push_front(const T& x) { emplace_front(x); }
  void push_front(T&& x) { emplace_front(static_cast<T&&>(x)); }
  template <class... X> T& emplace_back(X&&... a) {
    T* p = __end_cur;
    if (p != __end_last) {
      if constexpr (__std) new (p) T(static_cast<X&&>(a)...);
      else allocator_traits<A>::construct(__a, p, static_cast<X&&>(a)...);
      __end_cur = p + 1;
      return *p;
    }
    return __emplace_back_block(static_cast<X&&>(a)...);
  }
  template <class... X> T& __emplace_back_block(X&&... a) {
    T* p = __end_cur;
    if (!m) {
      __remap();
      p = __end_cur;
      if (p != __end_last) {
        if constexpr (__std) new (p) T(static_cast<X&&>(a)...);
        else allocator_traits<A>::construct(__a, p, static_cast<X&&>(a)...);
        __end_cur = p + 1;
        return *p;
      }
    }
    if constexpr (__std) {
      new (p) T(static_cast<X&&>(a)...);
      __back_block();
    } else {
      allocator_traits<A>::construct(__a, p, static_cast<X&&>(a)...);
      try {
        __back_block();
      } catch (...) {
        allocator_traits<A>::destroy(__a, p);
        throw;
      }
    }
    return *p;
  }
  template <class... X> T& emplace_front(X&&... a) {
    T* p = __first_cur;
    if (p != __first_blk) {
      if constexpr (__std) new (p - 1) T(static_cast<X&&>(a)...);
      else allocator_traits<A>::construct(__a, p - 1, static_cast<X&&>(a)...);
      __first_cur = p - 1;
      return *__first_cur;
    }
    return __emplace_front_block(static_cast<X&&>(a)...);
  }
  template <class... X> T& __emplace_front_block(X&&... a) {
    T* p = __front_slot();
    try {
      if constexpr (__std) new (p) T(static_cast<X&&>(a)...);
      else allocator_traits<A>::construct(__a, p, static_cast<X&&>(a)...);
    } catch (...) {
      if constexpr (__std) ::free(*__first_node++);
      else this->__free_block(*__first_node++);
      __first_cur = __first_blk = *__first_node;
      throw;
    }
    __first_cur = p;
    return *p;
  }
  void __back_block_done() {
    if constexpr (__std) ::free(*__end_node--);
    else this->__free_block(*__end_node--);
    __end_last = *__end_node + B - 1;
    __end_cur = __end_last;
  }
  void __front_block_done() {
    if constexpr (__std) ::free(*__first_node++);
    else this->__free_block(*__first_node++);
    __first_cur = __first_blk = *__first_node;
  }
  void pop_back() {
    if (__end_cur == __end_last + 1 - B)
      __back_block_done();
    else --__end_cur;
    if constexpr (__std) __end_cur->~T();
    else allocator_traits<A>::destroy(__a, __end_cur);
  }
  void pop_front() {
    if constexpr (__std) __first_cur->~T();
    else allocator_traits<A>::destroy(__a, __first_cur);
    if (++__first_cur == __first_blk + B)
      __front_block_done();
  }
  T& front() { return *__first_cur; }
  T& back() { return __end_cur == __end_last + 1 - B ? __end_node[-1][B - 1] : __end_cur[-1]; }
  T& operator[](long i) { return *__slot_at((unsigned long)i); }
  const T& front() const { return *__first_cur; }
  const T& back() const { return __end_cur == __end_last + 1 - B ? __end_node[-1][B - 1] : __end_cur[-1]; }
  const T& operator[](long i) const { return *__slot_at((unsigned long)i); }
  const T& at(long i) const { return const_cast<deque*>(this)->at(i); }
  T& at(long i) {
    if ((unsigned long)i >= (unsigned long)size()) __ftl_oor_fail("deque::_M_range_check: __n", "", " (which is ", (unsigned long)i, ")>= this->size() (which is ", size());
    return *__slot_at((unsigned long)i);
  }
  unsigned long size() const {
    return __first_cur == __end_cur ? 0
                                    : (unsigned long)((__end_node - __first_node) * (long)B + (__end_cur - (__end_last + 1 - B))
                                                      - (__first_cur - __first_blk));
  }
  unsigned long max_size() const {
    unsigned long s = sizeof(T) == 1 ? 0x7fffffffffffffffUL : ~0UL / sizeof(T);
    if constexpr (!__std) return allocator_traits<A>::max_size(__a) < s ? allocator_traits<A>::max_size(__a) : s;
    return s;
  }
  bool empty() const { return __first_cur == __end_cur; }
  void resize(unsigned long k) {
    __cap(k);
    long d = (long)(k - size());
    if (d < 0) __drop_back(-d);
    else if (d > 0) __fill_new(d);
  }
  void resize(unsigned long k, const T& v) {
    __cap(k);
    long d = (long)(k - size());
    if (d < 0) __drop_back(-d);
    else if (d > 0) __fill(d, v);
  }
  void shrink_to_fit() {}
  void clear() {
    if (!m) return;
    if constexpr (!__std || !is_trivially_destructible_v<T>)
      for (iterator i = begin(), e = end(); i != e; ++i) {
        if constexpr (__std) i.cur->~T();
        else allocator_traits<A>::destroy(__a, i.cur);
      }
    for (T** b = __first_node + 1; b <= __end_node; b++) {
      if constexpr (__std) ::free(*b);
      else this->__free_block(*b);
    }
    __end_node = __first_node;
    __end_cur = __first_cur;
    __end_last = __first_blk + B - 1;
  }
  template <class It> void __assign(It f, It l) {
    if constexpr (__bulk<It> && is_trivially_copy_assignable_v<T>) {
      long n = (long)size(), c = l - f;
      if (c <= n) {
        std::copy(f, l, begin());
        __drop_back(n - c);
      } else {
        std::copy(f, f + n, begin());
        __put_all(f + n, l);
      }
      return;
    }
    long k = 0;
    for (iterator i = begin(), e = end(); i != e && f != l; ++i, (void)++f, ++k) *i = *f;
    if (f == l) {
      for (long n = (long)size(); n > k; --n) pop_back();
    } else {
      __put_all(f, l);
    }
  }
  void assign(long cnt, const T& v) {
    long k = size();
    std::fill_n(begin(), (unsigned long)k < (unsigned long)cnt ? k : cnt, v);
    __cap(cnt);
    if (k > cnt) __drop_back(k - cnt);
    else __fill(cnt - k, v);
  }
  template <class It> requires __ftl_iter_arg<It> void assign(It f, It l) { __assign(f, l); }
  void assign(initializer_list<T> il) { __assign(il.begin(), il.end()); }
  template <class R> void append_range(R&& r) {
    long k = 0;
    auto e = __ftl_re(r);
    if constexpr (__std && __bulk<decltype(__ftl_rb(r))> && is_same_v<decltype(__ftl_rb(r)), decltype(e)>) __put_all(__ftl_rb(r), e);
    else if constexpr (__safe<decltype(*__ftl_rb(r))>) for (auto i = __ftl_rb(r); i != e; ++i) emplace_back(*i);
    else this->__pushes(false, k, [&] { for (auto i = __ftl_rb(r); i != e; ++i) emplace_back(*i), ++k; });
  }
  template <class R> void prepend_range(R&& r) {
    long k = 0;
    auto e = __ftl_re(r);
    using It = decltype(__ftl_rb(r));
    if constexpr (__std && __flat_fill && __bulk<It> && is_same_v<It, decltype(e)>) {
      insert(begin(), __ftl_rb(r), e);
      return;
    }
    if constexpr (__safe<decltype(*__ftl_rb(r))>) for (auto i = __ftl_rb(r); i != e; ++i) emplace_front(*i), ++k;
    else this->__pushes(true, k, [&] { for (auto i = __ftl_rb(r); i != e; ++i) emplace_front(*i), ++k; });
    __rev(0, k);
  }
  template <class R> void assign_range(R&& r) {
    clear();
    append_range(r);
  }
  template <class I> I __at(T* cur, T* last, T** node) const {
    I it;
    it.cur = cur;
    it.last = last;
    it.node = node;
    return it;
  }
  iterator begin() { return __at<iterator>(__first_cur, __first_blk + B, __first_node); }
  iterator end() { return __at<iterator>(__end_cur, __end_last + 1, __end_node); }
  const_iterator begin() const { return __at<const_iterator>(__first_cur, __first_blk + B, __first_node); }
  const_iterator end() const { return __at<const_iterator>(__end_cur, __end_last + 1, __end_node); }
  const_iterator cbegin() const { return begin(); }
  const_iterator cend() const { return end(); }
  __ftl_rev_it<iterator> rbegin() { return __ftl_rev_it<iterator>(end()); }
  __ftl_rev_it<iterator> rend() { return __ftl_rev_it<iterator>(begin()); }
  __ftl_rev_it<const_iterator> rbegin() const { return __ftl_rev_it<const_iterator>(end()); }
  __ftl_rev_it<const_iterator> rend() const { return __ftl_rev_it<const_iterator>(begin()); }
  __ftl_rev_it<const_iterator> crbegin() const { return rbegin(); }
  __ftl_rev_it<const_iterator> crend() const { return rend(); }
  template <class... X> iterator emplace(const_iterator pos, X&&... a) {
    long i = pos - begin(), n = size();
    if (i == 0) {
      emplace_front(static_cast<X&&>(a)...);
      return begin();
    }
    if (i == n) {
      emplace_back(static_cast<X&&>(a)...);
      return begin() + i;
    }
    T tmp(static_cast<X&&>(a)...);
    if (i < n / 2) {
      push_front(static_cast<T&&>(front()));
      if constexpr (__flat) __shift(2, 1, i - 1);
      else for (long j = 1; j < i; j++) (*this)[j] = static_cast<T&&>((*this)[j + 1]);
    } else {
      push_back(static_cast<T&&>(back()));
      if constexpr (__flat) __shift(i, i + 1, n - 1 - i);
      else for (long j = n - 1; j > i; j--) (*this)[j] = static_cast<T&&>((*this)[j - 1]);
    }
    (*this)[i] = static_cast<T&&>(tmp);
    return begin() + i;
  }
  iterator insert(const_iterator pos, const T& x) { return emplace(pos, x); }
  iterator insert(const_iterator pos, T&& x) { return emplace(pos, static_cast<T&&>(x)); }
  template <class X> static constexpr bool __safe = __std && is_nothrow_constructible_v<T, X>;
  template <class P> void __pushes(bool front, long& c, P push) {
    try {
      push();
    } catch (...) {
      for (; c > 0; --c) front ? pop_front() : pop_back();
      throw;
    }
  }
  void __rev(long a, long b) {
    for (--b; a < b; a++, (void)b--) {
      T t(static_cast<T&&>((*this)[a]));
      (*this)[a] = static_cast<T&&>((*this)[b]);
      (*this)[b] = static_cast<T&&>(t);
    }
  }
  iterator insert(const_iterator pos, long cnt, const T& x) {
    __cap(cnt);
    long i = pos - begin(), n = size();
    if (cnt > 0) {
      T v(x);
      if (i < n / 2) {
        long c = 0;
        if constexpr (__std && __flat_fill) __grow_front(cnt);
        else if constexpr (__safe<const T&>) for (; c < cnt; c++) push_front(v);
        else this->__pushes(true, c, [&] { for (; c < cnt; c++) push_front(v); });
        if constexpr (__flat) {
          if (i == 0 && !(__std && __flat_fill)) return begin();
          __shift(cnt, 0, i);
          std::fill_n(begin() + i, cnt, v);
        } else {
          __rev(cnt, cnt + i);
          __rev(0, cnt + i);
        }
      } else {
        long c = 0;
        if constexpr (__safe<const T&>) __fill(cnt, v);
        else this->__pushes(false, c, [&] { for (; c < cnt; c++) push_back(v); });
        if constexpr (__flat) {
          if (i == n) return begin() + i;
          __shift(i, i + cnt, n - i);
          std::fill_n(begin() + i, cnt, v);
        } else {
          __rev(i, n);
          __rev(i, n + cnt);
        }
      }
    }
    return begin() + i;
  }
  template <class It> requires __ftl_iter_arg<It> iterator insert(const_iterator pos, It f, It l) {
    long i = pos - begin(), n = size(), k = 0;
    if constexpr (__flat && requires { l - f; } && __ftl_fwd17<It>()) {
      long c = l - f;
      if (c <= 0) return begin() + i;
      if (i < n / 2) {
        long p = 0;
        if constexpr (__std && __flat_fill && __bulk<It>) __grow_front(c);
        else if constexpr (__safe<decltype(*f)>) for (It g = f; g != l; ++g, (void)++p) push_front(*g);
        else this->__pushes(true, p, [&] { for (It g = f; g != l; ++g, (void)++p) push_front(*g); });
        __shift(c, 0, i);
      } else {
        long p = 0;
        if constexpr (__std && __bulk<It>) __put_all(f, l);
        else if constexpr (__safe<decltype(*f)>) for (It g = f; g != l; ++g, (void)++p) push_back(*g);
        else this->__pushes(false, p, [&] { for (It g = f; g != l; ++g, (void)++p) push_back(*g); });
        if (i == n) return begin() + i;
        __shift(i, i + c, n - i);
      }
      std::copy(f, l, begin() + i);
      return begin() + i;
    }
    if (i < n / 2) {
      if constexpr (__safe<decltype(*f)>) for (; f != l; ++f, (void)++k) push_front(*f);
      else this->__pushes(true, k, [&] { for (; f != l; ++f, (void)++k) push_front(*f); });
      __rev(k, k + i);
      __rev(0, k + i);
    } else {
      if constexpr (__safe<decltype(*f)>) for (; f != l; ++f, (void)++k) push_back(*f);
      else this->__pushes(false, k, [&] { for (; f != l; ++f, (void)++k) push_back(*f); });
      if (i < n) {
        __rev(i, n);
        __rev(n, n + k);
        __rev(i, n + k);
      }
    }
    return begin() + i;
  }
  iterator insert(const_iterator pos, initializer_list<T> il) { return insert(pos, il.begin(), il.end()); }
  template <class R> iterator insert_range(const_iterator pos, R&& r) {
    auto e = __ftl_re(r);
    using It = decltype(__ftl_rb(r));
    if constexpr (__std && __flat_fill && __bulk<It> && is_same_v<It, decltype(e)>) return insert(pos, __ftl_rb(r), e);
    long i = pos - begin(), n = size(), k = 0;
    if (i < n / 2) {
      if constexpr (__safe<decltype(*__ftl_rb(r))>) for (auto i = __ftl_rb(r); i != e; ++i) emplace_front(*i), ++k;
      else this->__pushes(true, k, [&] { for (auto i = __ftl_rb(r); i != e; ++i) emplace_front(*i), ++k; });
      __rev(k, k + i);
      __rev(0, k + i);
    } else {
      if constexpr (__safe<decltype(*__ftl_rb(r))>) for (auto i = __ftl_rb(r); i != e; ++i) emplace_back(*i), ++k;
      else this->__pushes(false, k, [&] { for (auto i = __ftl_rb(r); i != e; ++i) emplace_back(*i), ++k; });
      if (i < n) {
        __rev(i, n);
        __rev(n, n + k);
        __rev(i, n + k);
      }
    }
    return begin() + i;
  }
  iterator erase(const_iterator pos) {
    long i = pos - begin(), n = size();
    if (i < n / 2) {
      if constexpr (__flat) __shift(0, 1, i);
      else for (long j = i; j > 0; j--) (*this)[j] = static_cast<T&&>((*this)[j - 1]);
      pop_front();
    } else {
      if constexpr (__flat) __shift(i + 1, i, n - 1 - i);
      else for (long j = i; j + 1 < n; j++) (*this)[j] = static_cast<T&&>((*this)[j + 1]);
      pop_back();
    }
    return begin() + i;
  }
  iterator erase(const_iterator f, const_iterator l) {
    long i = f - begin(), k = l - f, n = size();
    if (k <= 0) return begin() + i;
    if (i < n - i - k) {
      if constexpr (__flat) __shift(0, k, i);
      else for (long j = i - 1; j >= 0; j--) (*this)[j + k] = static_cast<T&&>((*this)[j]);
      __drop_front(k);
    } else {
      if constexpr (__flat) __shift(i + k, i, n - i - k);
      else for (long j = i; j + k < n; j++) (*this)[j] = static_cast<T&&>((*this)[j + k]);
      __drop_back(k);
    }
    return begin() + i;
  }
};
//@expand
#define __FTL_SEQ_GUIDES(C)                                                                                          \
template <class It> requires __ftl_iter_arg<It> C(It, It) -> C<remove_cvref_t<decltype(*declval<It>())>>;            \
template <class T> C(initializer_list<T>) -> C<T>;                                                                   \
template <class T, class A> requires __ftl_alloc_like<A> C(initializer_list<T>, A) -> C<T, A>;                        \
template <class T> C(long, T) -> C<T>;                                                                               \
template <class It, class A> requires(__ftl_iter_arg<It> && __ftl_alloc_like<A>) C(It, It, A) -> C<remove_cvref_t<decltype(*declval<It>())>, A>; \
template <class T, class A> requires __ftl_alloc_like<A> C(long, T, A) -> C<T, A>;                                    \
template <class R> C(from_range_t, R&&) -> C<__ftl_rv_t<R>>;                                                         \
template <class R, class A> requires __ftl_alloc_like<A> C(from_range_t, R&&, A) -> C<__ftl_rv_t<R>, A>;
__FTL_SEQ_GUIDES(deque)

//@section list
template <class T>
struct __ftl_lnode {
  T v;
  __ftl_lnode* prev;
  __ftl_lnode* next;
};
template <class T, bool C = false>
struct __ftl_list_iter {
  __ftl_lnode<T>* p = nullptr;
  using iterator_category = bidirectional_iterator_tag;
  using value_type = T;
  using difference_type = long;
  using pointer = conditional_t<C, const T*, T*>;
  using reference = conditional_t<C, const T&, T&>;
  __ftl_list_iter() noexcept {}
  explicit __ftl_list_iter(__ftl_lnode<T>* q) noexcept : p(q) {}
  template <bool C2> requires(C && !C2) __ftl_list_iter(const __ftl_list_iter<T, C2>& o) noexcept : p(o.p) {}
  reference operator*() const { return p->v; }
  pointer operator->() const { return std::addressof(p->v); }
  __ftl_list_iter& operator++() { p = p->next; return *this; }
  __ftl_list_iter operator++(int) { __ftl_list_iter o = *this; p = p->next; return o; }
  __ftl_list_iter& operator--() { p = p->prev; return *this; }
  __ftl_list_iter operator--(int) { __ftl_list_iter o = *this; p = p->prev; return o; }
  template <bool C2> bool operator==(const __ftl_list_iter<T, C2>& o) const { return p == o.p; }
  template <bool C2> bool operator!=(const __ftl_list_iter<T, C2>& o) const { return p != o.p; }
};
template <class L> struct __ftl_list_gone {
  L* l;
  decltype(L::s) p = nullptr;
  typename L::iterator take(typename L::iterator it) {
    auto *x = it.p, *nx = x->next;
    x->prev->next = nx;
    nx->prev = x->prev;
    l->n--;
    x->next = p;
    p = x;
    return typename L::iterator(nx);
  }
  ~__ftl_list_gone() {
    for (decltype(p) x; p; p = x) x = p->next, l->__drop(p);
  }
};
template <class T, class A = allocator<T>>
class list : public __ftl_seq_ops<list<T, A>> {
  using __ftl_lazy_members = void;
  static constexpr bool __std = is_same_v<A, allocator<T>>;
  using __ftl_relocatable = conditional_t<__std, void, int>;
  using __ftl_member_swap = conditional_t<__std, int, void>;
  using __NA = __ftl_rebind<A, __ftl_lnode<T>>;
  using __NT = allocator_traits<__NA>;
  __ftl_lnode<T>* s = nullptr;
  long n = 0;
  __ftl_no_unique_address conditional_t<__std, __ftl_no_tag, void*> __spare{};
  __ftl_no_unique_address __NA __a;
  void init() {
    if (!s) {
      s = __ftl_nnew<__ftl_lnode<T>>();
      s->prev = s;
      s->next = s;
    }
  }
  void __drop(__ftl_lnode<T>* p) {
    if constexpr (__std) {
      p->v.~T();
      __ftl_ndel<__ftl_lnode<T>>(p);
    } else {
      __NT::destroy(__a, &p->v);
      __NT::__dealloc(__a, p, 1);
    }
  }
 public:
  typedef T value_type;
  typedef A allocator_type;
  typedef unsigned long size_type;
  typedef __ftl_list_iter<T> iterator;
  typedef __ftl_list_iter<T, true> const_iterator;
  typedef __ftl_rev_it<iterator> reverse_iterator;
  typedef __ftl_rev_it<const_iterator> const_reverse_iterator;
  typedef T& reference;
  typedef const T& const_reference;
  typedef long difference_type;
  typedef typename allocator_traits<A>::pointer pointer;
  typedef typename allocator_traits<A>::const_pointer const_pointer;
  list() noexcept(is_nothrow_default_constructible_v<A>) {}
  explicit list(const A& a) noexcept : __a(a) {}
  list(initializer_list<T> il, const A& a = A()) : list(a) {
    for (const T& x : il) push_back(x);
  }
  template <class It> requires __ftl_iter_arg<It> list(It f, It l, const A& a = A()) : list(a) {
    for (; f != l; ++f) emplace_back(*f);
  }
  template <class R> list(from_range_t, R&& r, const A& a = A()) : list(a) {
    auto e = __ftl_re(r);
    for (auto i = __ftl_rb(r); i != e; ++i) emplace_back(*i);
  }
  explicit list(unsigned long k, const A& a = A()) : list(a) {
    if (k > max_size()) __ftl_str_length_fail("list::list");
    for (unsigned long i = 0; i < k; i++) emplace_back();
  }
  list(unsigned long k, const T& v, const A& a = A()) : list(a) {
    if (k > max_size()) __ftl_str_length_fail("list::list");
    for (unsigned long i = 0; i < k; i++) push_back(v);
  }
  list(const list& o) : list(__NT::select_on_container_copy_construction(o.__a)) {
    for (auto p = o.s ? o.s->next : nullptr; p && p != o.s; p = p->next) push_back(p->v);
  }
  list(const list& o, const type_identity_t<A>& a) : list(a) {
    for (auto p = o.s ? o.s->next : nullptr; p && p != o.s; p = p->next) push_back(p->v);
  }
  list& operator=(const list& o) {
    if (this == &o) return *this;
    if constexpr (__NT::propagate_on_container_copy_assignment::value) {
      if (!(__a == o.__a)) clear();
      __a = o.__a;
    }
    assign(o.begin(), o.end());
    return *this;
  }
  list(list&& o) noexcept(is_nothrow_move_constructible_v<A>) : s(o.s), n(o.n), __a(static_cast<__NA&&>(o.__a)) {
    o.s = nullptr;
    o.n = 0;
  }
  list(list&& o, const type_identity_t<A>& a) : list(a) {
    if (__a == o.__a) {
      std::swap(s, o.s);
      std::swap(n, o.n);
    } else {
      for (T& x : o) push_back(static_cast<T&&>(x));
    }
  }
  A get_allocator() const noexcept { return A(__a); }
  list& operator=(list&& o) noexcept(__ftl_move_assign_nx<A>) {
    if (this == &o) return *this;
    if (__NT::propagate_on_container_move_assignment::value || __a == o.__a) {
      clear();
      std::swap(s, o.s);
      std::swap(n, o.n);
      if constexpr (__NT::propagate_on_container_move_assignment::value) __a = static_cast<__NA&&>(o.__a);
    } else {
      assign(make_move_iterator(o.begin()), make_move_iterator(o.end()));
    }
    return *this;
  }
  list& operator=(initializer_list<T> il) {
    assign(il);
    return *this;
  }
  void swap(list& o) noexcept {
    std::swap(s, o.s);
    std::swap(n, o.n);
    if constexpr (!__std) __ftl_aswap(__a, o.__a);
  }
  unsigned long max_size() const { return __NT::max_size(__a); }
  template <class... X> T* __make(X&&... a) {
    if constexpr (!__std) {
      __ftl_anode_guard<__NT, __NA, __ftl_lnode<T>> g{__a, __NT::__alloc(__a, 1)};
      __NT::construct(__a, &g.n->v, static_cast<X&&>(a)...);
      T* e = &g.n->v;
      g.n = nullptr;
      return e;
    } else {
      void* nd = __ftl_nnew<__ftl_lnode<T>>();
      if constexpr (is_nothrow_constructible_v<T, X&&...>) {
        return new (nd) T(static_cast<X&&>(a)...);
      } else {
        __ftl_nguard<__ftl_lnode<T>> g{(__ftl_lnode<T>*)nd};
        T* e = new (nd) T(static_cast<X&&>(a)...);
        g.n = nullptr;
        return e;
      }
    }
  }
  template <class... X> iterator emplace(const_iterator pos, X&&... a) { return __link(pos, __make(static_cast<X&&>(a)...)); }
  iterator insert(const_iterator pos, initializer_list<T> il) { return insert(pos, il.begin(), il.end()); }
  template <class It> requires __ftl_iter_arg<It> iterator insert(const_iterator pos, It f, It l) {
    list t(f, l, __a);
    return __link_all(pos, t);
  }
  template <class R> iterator insert_range(const_iterator pos, R&& r) {
    list t(from_range, static_cast<R&&>(r), __a);
    return __link_all(pos, t);
  }
  template <class R> void append_range(R&& r) { insert_range(end(), static_cast<R&&>(r)); }
  template <class R> void prepend_range(R&& r) { insert_range(begin(), static_cast<R&&>(r)); }
  template <class R> void assign_range(R&& r) {
    clear();
    insert_range(end(), static_cast<R&&>(r));
  }
  iterator __link_all(const_iterator pos, list& t) {
    if (!t.n) return iterator(pos.p);
    __ftl_lnode<T>*a = t.s->next, *b = t.s->prev;
    t.s->next = t.s->prev = t.s;
    a->prev = pos.p->prev;
    b->next = pos.p;
    pos.p->prev->next = a;
    pos.p->prev = b;
    n += t.n;
    t.n = 0;
    return iterator(a);
  }
  void assign(initializer_list<T> il) { assign(il.begin(), il.end()); }
  template <class It> requires __ftl_iter_arg<It> void assign(It f, It l) {
    iterator i = begin(), e = end();
    for (; i != e && f != l; ++i, (void)++f) *i = *f;
    if (f == l) erase(i, e);
    else insert(end(), f, l);
  }
  iterator begin() { init(); return iterator(s->next); }
  iterator end() { init(); return iterator(s); }
  __ftl_rev_it<iterator> rbegin() { return __ftl_rev_it<iterator>(end()); }
  __ftl_rev_it<iterator> rend() { return __ftl_rev_it<iterator>(begin()); }
  __ftl_lnode<T>* __cs() const {
    if (__ftl_lnode<T>* p = s) return p;
    __ftl_lnode<T>* nd = __ftl_nnew<__ftl_lnode<T>>();
    nd->prev = nd->next = nd;
    if (void* o = __ftl_cas_null((void**)&s, nd)) {
      __ftl_ndel<__ftl_lnode<T>>(nd);
      return (__ftl_lnode<T>*)o;
    }
    return nd;
  }
  const_iterator begin() const { return const_iterator(__cs()->next); }
  const_iterator end() const { return const_iterator(__cs()); }
  const_iterator cbegin() const { return begin(); }
  const_iterator cend() const { return end(); }
  const_reverse_iterator rbegin() const { return const_reverse_iterator(end()); }
  const_reverse_iterator rend() const { return const_reverse_iterator(begin()); }
  const_reverse_iterator crbegin() const { return const_reverse_iterator(end()); }
  const_reverse_iterator crend() const { return const_reverse_iterator(begin()); }
  unsigned long unique() {
    return unique([](T& a, T& b) { return a == b; });
  }
  iterator insert(const_iterator pos, T&& v) { return __link(pos, __make(static_cast<T&&>(v))); }
  iterator insert(const_iterator pos, const T& v) { return __link(pos, __make(v)); }
  iterator __link(const_iterator pos, T* ev) {
    init();
    __ftl_lnode<T>* nd = (__ftl_lnode<T>*)ev;
    nd->next = pos.p;
    nd->prev = pos.p->prev;
    pos.p->prev->next = nd;
    pos.p->prev = nd;
    n++;
    return iterator(nd);
  }
  iterator erase(const_iterator pos) {
    __ftl_lnode<T>* nx = pos.p->next;
    pos.p->prev->next = nx;
    nx->prev = pos.p->prev;
    n--;
    __drop(pos.p);
    return iterator(nx);
  }
  ~list() {
    clear();
    if (s) __ftl_ndel<__ftl_lnode<T>>(s);
    s = nullptr;
  }
  void push_back(const T& v) { insert(end(), v); }
  void push_front(const T& v) { insert(begin(), v); }
  void push_back(T&& v) { insert(end(), static_cast<T&&>(v)); }
  void push_front(T&& v) { insert(begin(), static_cast<T&&>(v)); }
  template <class... X> T& emplace_back(X&&... a) { return *emplace(end(), static_cast<X&&>(a)...); }
  template <class... X> T& emplace_front(X&&... a) { return *emplace(begin(), static_cast<X&&>(a)...); }

  void pop_back() { erase(--end()); }
  void pop_front() { erase(begin()); }
  T& front() { return s->next->v; }
  T& back() { return s->prev->v; }
  const T& front() const { return s->next->v; }
  const T& back() const { return s->prev->v; }
  unsigned long size() const { return n; }
  bool empty() const { return n == 0; }
  void clear() {
    if (s) {
      for (__ftl_lnode<T>* p = s->next; p != s;) {
        __ftl_lnode<T>* nx = p->next;
        __drop(p);
        p = nx;
      }
      s->next = s;
      s->prev = s;
    }
    n = 0;
  }
  void splice(const_iterator pos, list& o, const_iterator it) {
    if (pos.p == it.p) return;
    it.p->prev->next = it.p->next;
    it.p->next->prev = it.p->prev;
    o.n--;
    it.p->next = pos.p;
    it.p->prev = pos.p->prev;
    pos.p->prev->next = it.p;
    pos.p->prev = it.p;
    n++;
  }
  void splice(const_iterator pos, list& o, const_iterator first, const_iterator last) {
    if (first == last) return;
    if (&o != this) {
      long k = 0;
      if (last.p == o.s && first.p == o.s->next) k = o.n;
      else for (const_iterator i = first; i != last; ++i) ++k;
      o.n -= k;
      n += k;
    }
    auto *f = first.p, *l = last.p->prev;
    f->prev->next = last.p;
    last.p->prev = f->prev;
    l->next = pos.p;
    f->prev = pos.p->prev;
    pos.p->prev->next = f;
    pos.p->prev = l;
  }
  void splice(const_iterator pos, list& o) {
    if (&o != this) __link_all(pos, o);
  }
  friend struct __ftl_list_gone<list>;
  unsigned long remove(const T& v) {
    long n0 = n;
    if constexpr (__std && is_trivially_destructible_v<T>) {
      iterator self = end();
      for (iterator it = begin(); it != end();) {
        if (!(*it == v)) ++it;
        else if (&*it == &v) self = it++;
        else it = erase(it);
      }
      if (self != end()) erase(self);
    } else {
      __ftl_list_gone<list> g{this};
      for (iterator it = begin(); it != end();) it = *it == v ? g.take(it) : ++it;
    }
    return n0 - n;
  }
  template <class P> unsigned long remove_if(P p) {
    long n0 = n;
    __ftl_list_gone<list> g{this};
    for (iterator it = begin(); it != end();) it = p(*it) ? g.take(it) : ++it;
    return n0 - n;
  }
  template <class P> unsigned long unique(P p) {
    long n0 = n;
    if (n < 2) return 0;
    iterator a = begin();
    iterator b = a;
    ++b;
    if constexpr (__std && is_trivially_destructible_v<T>) {
      while (b != end()) {
        if (p(*a, *b)) b = erase(b);
        else { a = b; ++b; }
      }
    } else {
      __ftl_list_gone<list> g{this};
      while (b != end()) {
        if (p(*a, *b)) b = g.take(b);
        else { a = b; ++b; }
      }
    }
    return n0 - n;
  }
  void reverse() noexcept {
    if (!s) return;
    __ftl_lnode<T>* p = s;
    do {
      __ftl_lnode<T>* t = p->next;
      p->next = p->prev;
      p->prev = t;
      p = t;
    } while (p != s);
  }
  template <class C> void sort(C c) {
    if (!s) return;
    vector<__ftl_lnode<T>*> nodes;
    nodes.reserve((unsigned long)n);
    for (__ftl_lnode<T>* p = s->next; p != s; p = p->next) nodes.push_back(p);
    __ftl_ncmp<__ftl_lnode<T>, C> nc{c};
    __ftl_stable_sort_cmp(nodes.data(), nodes.data() + nodes.size(), nc);
    __ftl_lnode<T>* prev = s;
    for (long k = 0; k < (long)nodes.size(); k++) {
      prev->next = nodes[k];
      nodes[k]->prev = prev;
      prev = nodes[k];
    }
    prev->next = s;
    s->prev = prev;
  }
  void sort() { sort(less<T>()); }
  template <class C> void merge(list& o, C c) {
    if (&o == this) return;
    init();
    o.init();
    iterator a = begin();
    while (!o.empty()) {
      iterator b = o.begin();
      while (a != end() && !c(*b, *a)) ++a;
      if (a == end()) return (void)__link_all(a, o);
      splice(a, o, b);
    }
  }
  void merge(list& o) { merge(o, less<T>()); }
  void merge(list&& o) { merge(o, less<T>()); }
  template <class C> void merge(list&& o, C c) { merge(o, c); }
  void splice(const_iterator pos, list&& o) { splice(pos, o); }
  void splice(const_iterator pos, list&& o, const_iterator it) { splice(pos, o, it); }
  void splice(const_iterator pos, list&& o, const_iterator first, const_iterator last) { splice(pos, o, first, last); }
  void resize(long k) {
    if (n >= k) return __erase_from(k);
    long added = 0;
    try {
      for (; n < k; ++added) emplace_back();
    } catch (...) {
      for (; added; --added) pop_back();
      throw;
    }
  }
  void resize(long k, const T& v) {
    if (n >= k) return __erase_from(k);
    insert(end(), k - n, v);
  }
  void __erase_from(long k) {
    if (k < 0) __ftl_str_length_fail("list::resize");
    iterator i = end();
    if (k <= n / 2)
      for (i = begin(); k; --k) ++i;
    else
      for (long j = n; j > k; --j) --i;
    erase(i, end());
  }
  void assign(long k, const T& v) {
    iterator i = begin(), e = end();
    for (; i != e && k > 0; ++i, (void)--k) *i = v;
    if (k <= 0) erase(i, e);
    else insert(end(), k, v);
  }
  iterator insert(const_iterator pos, long k, const T& v) {
    list t(k, v, __a);
    return __link_all(pos, t);
  }
  iterator erase(const_iterator first, const_iterator last) {
    while (first != last) first = erase(first);
    return iterator(last.p);
  }
};
template <class T, class A, class P> unsigned long erase_if(list<T, A>& l, P p) { return (unsigned long)l.remove_if(p); }
__FTL_SEQ_GUIDES(list)
template <class T, class A, class U> unsigned long erase(list<T, A>& l, const U& v) { return (unsigned long)l.remove_if([&](const T& x) { return x == v; }); }

//@section forward_list
template <class T> struct __ftl_fnode {
  __ftl_fnode* next;
  T v;
};
template <class T, bool C = false> struct __ftl_flist_iter { using __ftl_unsz_it = void;
  __ftl_fnode<T>* p = nullptr;
  using iterator_category = forward_iterator_tag;
  using value_type = T;
  using difference_type = long;
  using pointer = conditional_t<C, const T*, T*>;
  using reference = conditional_t<C, const T&, T&>;
  __ftl_flist_iter() {}
  explicit __ftl_flist_iter(__ftl_fnode<T>* q) : p(q) {}
  template <bool C2> requires(C && !C2) __ftl_flist_iter(const __ftl_flist_iter<T, C2>& o) : p(o.p) {}
  reference operator*() const { return p->v; }
  pointer operator->() const { return std::addressof(p->v); }
  __ftl_flist_iter& operator++() { p = p->next; return *this; }
  __ftl_flist_iter operator++(int) { __ftl_flist_iter o = *this; p = p->next; return o; }
  template <bool C2> bool operator==(const __ftl_flist_iter<T, C2>& o) const { return p == o.p; }
  template <bool C2> bool operator!=(const __ftl_flist_iter<T, C2>& o) const { return p != o.p; }
};
template <class T, class A = allocator<T>>
class forward_list : public __ftl_seq_ops<forward_list<T, A>> {
  using __ftl_lazy_members = void;
  static constexpr bool __std = is_same_v<A, allocator<T>>;
  using __ftl_relocatable = conditional_t<__std, void, int>;
  using __ftl_member_swap = conditional_t<__std, int, void>;
  typedef __ftl_fnode<T> N;
  using __NA = __ftl_rebind<A, N>;
  using __NT = allocator_traits<__NA>;
 public:
  typedef __ftl_flist_iter<T> iterator;
  typedef __ftl_flist_iter<T, true> const_iterator;

 private:
  N* h = nullptr;
  __ftl_no_unique_address __NA __a;
  N* __bb() const { return reinterpret_cast<N*>(const_cast<N**>(&h)); }
  template <class... X> N* __make(X&&... a) {
    if constexpr (!__std) {
      __ftl_anode_guard<__NT, __NA, N> g{__a, __NT::__alloc(__a, 1)};
      __NT::construct(__a, &g.n->v, static_cast<X&&>(a)...);
      g.n->next = nullptr;
      N* n = g.n;
      g.n = nullptr;
      return n;
    } else {
      N* n = __ftl_nnew<N>();
      n->next = nullptr;
      if constexpr (is_nothrow_constructible_v<T, X&&...>) new (&n->v) T(static_cast<X&&>(a)...);
      else {
        __ftl_nguard<N> g{n};
        new (&n->v) T(static_cast<X&&>(a)...);
        g.n = nullptr;
      }
      return n;
    }
  }
  void __drop(N* n) {
    if constexpr (!__std) {
      __NT::destroy(__a, &n->v);
      __NT::__dealloc(__a, n, 1);
    } else {
      n->v.~T();
      __ftl_ndel<N>(n);
    }
  }
  void __drop_all(N* n) {
    while (n) {
      N* nx = n->next;
      __drop(n);
      n = nx;
    }
  }
  template <class It> void __append(It f, It l) {
    N* at = __bb();
    for (; f != l; ++f) at = at->next = __make(*f);
  }
  iterator __splice_all(const_iterator pos, forward_list& t) {
    if (!t.h) return iterator(pos.p);
    N* e = t.h;
    while (e->next) e = e->next;
    e->next = pos.p->next;
    pos.p->next = t.h;
    t.h = nullptr;
    return iterator(e);
  }

 public:
  typedef T value_type;
  typedef A allocator_type;
  typedef unsigned long size_type;
  typedef long difference_type;
  typedef T& reference;
  typedef const T& const_reference;
  typedef typename allocator_traits<A>::pointer pointer;
  typedef typename allocator_traits<A>::const_pointer const_pointer;
  forward_list() noexcept(is_nothrow_default_constructible_v<A>) {}
  explicit forward_list(const A& a) noexcept : __a(a) {}
  explicit forward_list(unsigned long k, const A& a = A()) : forward_list(a) {
    for (N* at = __bb(); k; --k) at = at->next = __make();
  }
  forward_list(unsigned long k, const T& v, const A& a = A()) : forward_list(a) {
    for (N* at = __bb(); k; --k) at = at->next = __make(v);
  }
  template <class It> requires __ftl_iter_arg<It> forward_list(It f, It l, const A& a = A()) : forward_list(a) {
    __append(f, l);
  }
  template <class R> forward_list(from_range_t, R&& r, const A& a = A()) : forward_list(a) {
    N* at = __bb();
    auto e = __ftl_re(r);
    for (auto i = __ftl_rb(r); i != e; ++i) at = at->next = __make(*i);
  }
  forward_list(initializer_list<T> il, const A& a = A()) : forward_list(a) { __append(il.begin(), il.end()); }
  forward_list(const forward_list& o) : forward_list(__NT::select_on_container_copy_construction(o.__a)) {
    __append(o.begin(), o.end());
  }
  forward_list(const forward_list& o, const type_identity_t<A>& a) : forward_list(a) { __append(o.begin(), o.end()); }
  forward_list(forward_list&& o) noexcept(is_nothrow_move_constructible_v<A>)
      : h(o.h), __a(static_cast<__NA&&>(o.__a)) {
    o.h = nullptr;
  }
  forward_list(forward_list&& o, const type_identity_t<A>& a) : forward_list(a) {
    if (__a == o.__a) {
      h = o.h;
      o.h = nullptr;
    } else {
      N* at = __bb();
      for (N* s = o.h; s; s = s->next) at = at->next = __make(static_cast<T&&>(s->v));
    }
  }
  ~forward_list() { __drop_all(h); }
  A get_allocator() const noexcept { return A(__a); }
  forward_list& operator=(const forward_list& o) {
    if (this == &o) return *this;
    if constexpr (__NT::propagate_on_container_copy_assignment::value) {
      if (!(__a == o.__a)) clear();
      __a = o.__a;
    }
    assign(o.begin(), o.end());
    return *this;
  }
  forward_list& operator=(forward_list&& o) noexcept(__ftl_move_assign_nx<A>) {
    if (this == &o) return *this;
    if (__NT::propagate_on_container_move_assignment::value || __a == o.__a) {
      clear();
      if constexpr (__NT::propagate_on_container_move_assignment::value) __a = static_cast<__NA&&>(o.__a);
      h = o.h;
      o.h = nullptr;
    } else {
      assign(make_move_iterator(o.begin()), make_move_iterator(o.end()));
    }
    return *this;
  }
  forward_list& operator=(initializer_list<T> il) {
    assign(il.begin(), il.end());
    return *this;
  }
  template <class It> requires __ftl_iter_arg<It> void assign(It f, It l) {
    N* prev = __bb();
    for (; prev->next && f != l; prev = prev->next, ++f) prev->next->v = *f;
    if (f != l) insert_after(const_iterator(prev), f, l);
    else if (prev->next) erase_after(const_iterator(prev), end());
  }
  void assign(unsigned long k, const T& v) {
    N* prev = __bb();
    for (; prev->next && k; prev = prev->next, --k) prev->next->v = v;
    if (k) insert_after(const_iterator(prev), k, v);
    else if (prev->next) erase_after(const_iterator(prev), end());
  }
  void assign(initializer_list<T> il) { assign(il.begin(), il.end()); }
  iterator before_begin() noexcept { return iterator(__bb()); }
  const_iterator before_begin() const noexcept { return const_iterator(__bb()); }
  const_iterator cbefore_begin() const noexcept { return const_iterator(__bb()); }
  iterator begin() noexcept { return iterator(h); }
  const_iterator begin() const noexcept { return const_iterator(h); }
  const_iterator cbegin() const noexcept { return const_iterator(h); }
  iterator end() noexcept { return iterator(); }
  const_iterator end() const noexcept { return const_iterator(); }
  const_iterator cend() const noexcept { return const_iterator(); }
  bool empty() const noexcept { return !h; }
  unsigned long max_size() const noexcept { return __NT::max_size(__a); }
  T& front() { return h->v; }
  const T& front() const { return h->v; }
  template <class... X> iterator emplace_after(const_iterator pos, X&&... a) {
    N* n = __make(static_cast<X&&>(a)...);
    n->next = pos.p->next;
    pos.p->next = n;
    return iterator(n);
  }
  template <class... X> T& emplace_front(X&&... a) { return *emplace_after(cbefore_begin(), static_cast<X&&>(a)...); }
  void push_front(const T& v) { emplace_after(cbefore_begin(), v); }
  void push_front(T&& v) { emplace_after(cbefore_begin(), static_cast<T&&>(v)); }
  void pop_front() { erase_after(cbefore_begin()); }
  iterator insert_after(const_iterator pos, const T& v) { return emplace_after(pos, v); }
  iterator insert_after(const_iterator pos, T&& v) { return emplace_after(pos, static_cast<T&&>(v)); }
  iterator insert_after(const_iterator pos, unsigned long k, const T& v) {
    forward_list t(k, v, __a);
    return __splice_all(pos, t);
  }
  template <class It> requires __ftl_iter_arg<It> iterator insert_after(const_iterator pos, It f, It l) {
    forward_list t(f, l, __a);
    return __splice_all(pos, t);
  }
  iterator insert_after(const_iterator pos, initializer_list<T> il) { return insert_after(pos, il.begin(), il.end()); }
  template <class R> iterator insert_range_after(const_iterator pos, R&& r) {
    forward_list t(from_range, static_cast<R&&>(r), __a);
    return __splice_all(pos, t);
  }
  template <class R> void prepend_range(R&& r) { insert_range_after(cbefore_begin(), static_cast<R&&>(r)); }
  template <class R> void assign_range(R&& r) {
    clear();
    insert_range_after(cbefore_begin(), static_cast<R&&>(r));
  }
  iterator erase_after(const_iterator pos) {
    N* n = pos.p->next;
    pos.p->next = n->next;
    __drop(n);
    return iterator(pos.p->next);
  }
  iterator erase_after(const_iterator pos, const_iterator last) {
    N* n = pos.p->next;
    pos.p->next = last.p;
    while (n != last.p) {
      N* nx = n->next;
      __drop(n);
      n = nx;
    }
    return iterator(last.p);
  }
  void clear() noexcept {
    N* n = h;
    h = nullptr;
    __drop_all(n);
  }
  void resize(unsigned long k) {
    N* prev = __bb();
    for (; prev->next && k; prev = prev->next) --k;
    if (!k) erase_after(const_iterator(prev), end());
    else {
      N* at = prev;
      struct G {
        forward_list* self;
        N* from;
        N** at;
        ~G() {
          if (from) {
            N* n = from->next;
            from->next = (*at)->next;
            for (N* e = (*at)->next; n != e;) {
              N* nx = n->next;
              self->__drop(n);
              n = nx;
            }
          }
        }
      } g{this, prev, &at};
      for (; k; --k) at = emplace_after(const_iterator(at)).p;
      g.from = nullptr;
    }
  }
  void resize(unsigned long k, const T& v) {
    N* prev = __bb();
    for (; prev->next && k; prev = prev->next) --k;
    if (!k) erase_after(const_iterator(prev), end());
    else insert_after(const_iterator(prev), k, v);
  }
  void swap(forward_list& o) noexcept {
    std::swap(h, o.h);
    if constexpr (!__std) __ftl_aswap(__a, o.__a);
  }
  void splice_after(const_iterator pos, forward_list& o) {
    if (&o != this) __splice_all(pos, o);
  }
  void splice_after(const_iterator pos, forward_list&& o) { splice_after(pos, o); }
  void splice_after(const_iterator pos, forward_list&, const_iterator it) {
    N* n = it.p->next;
    if (pos.p == it.p || pos.p == n) return;
    it.p->next = n->next;
    n->next = pos.p->next;
    pos.p->next = n;
  }
  void splice_after(const_iterator pos, forward_list&& o, const_iterator it) { splice_after(pos, o, it); }
  void splice_after(const_iterator pos, forward_list&, const_iterator first, const_iterator last) {
    if (first.p->next == last.p) return;
    N* b = first.p->next;
    N* e = b;
    while (e->next != last.p) e = e->next;
    first.p->next = last.p;
    e->next = pos.p->next;
    pos.p->next = b;
  }
  void splice_after(const_iterator pos, forward_list&& o, const_iterator first, const_iterator last) {
    splice_after(pos, o, first, last);
  }
  template <class P> unsigned long remove_if(P pred) {
    unsigned long k = 0;
    forward_list gone(get_allocator());
    for (N* prev = __bb(); prev->next;) {
      N* n = prev->next;
      if (pred(n->v)) {
        prev->next = n->next;
        n->next = gone.h;
        gone.h = n;
        ++k;
      } else {
        prev = n;
      }
    }
    return k;
  }
  unsigned long remove(const T& v) {
    return remove_if([&](const T& x) { return x == v; });
  }
  template <class P> unsigned long unique(P eq) {
    unsigned long k = 0;
    forward_list gone(get_allocator());
    for (N* f = h; f && f->next;) {
      N* n = f->next;
      if (eq(f->v, n->v)) {
        f->next = n->next;
        n->next = gone.h;
        gone.h = n;
        ++k;
      } else {
        f = n;
      }
    }
    return k;
  }
  unsigned long unique() {
    return unique([](const T& a, const T& b) { return a == b; });
  }
  void reverse() noexcept {
    N* r = nullptr;
    for (N* n = h; n;) {
      N* nx = n->next;
      n->next = r;
      r = n;
      n = nx;
    }
    h = r;
  }
  template <class C> void merge(forward_list& o, C c) {
    if (&o == this) return;
    N* at = __bb();
    while (at->next && o.h) {
      if (c(o.h->v, at->next->v)) {
        N* n = o.h;
        o.h = n->next;
        n->next = at->next;
        at->next = n;
      }
      at = at->next;
    }
    if (o.h) {
      at->next = o.h;
      o.h = nullptr;
    }
  }
  template <class C> void merge(forward_list&& o, C c) { merge(o, c); }
  void merge(forward_list& o) { merge(o, less<T>()); }
  void merge(forward_list&& o) { merge(o, less<T>()); }
  template <class C> void sort(C c) {
    if (!h || !h->next) return;
    vector<N*> nodes;
    for (N* p = h; p; p = p->next) nodes.push_back(p);
    __ftl_ncmp<N, C> nc{c};
    __ftl_stable_sort_cmp(nodes.data(), nodes.data() + nodes.size(), nc);
    N* at = __bb();
    for (N* p : nodes) at = at->next = p;
    at->next = nullptr;
  }
  void sort() { sort(less<T>()); }
};
template <class T, class A, class P> unsigned long erase_if(forward_list<T, A>& l, P p) { return (unsigned long)l.remove_if(p); }
__FTL_SEQ_GUIDES(forward_list)
template <class T, class A, class U> unsigned long erase(forward_list<T, A>& l, const U& v) {
  return (unsigned long)l.remove_if([&](const T& x) { return x == v; });
}
