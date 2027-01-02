// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

//@section coroutine generator
template <class R> struct __ftl_coro_traits {};
template <class R> requires requires { typename R::promise_type; }
struct __ftl_coro_traits<R> { using promise_type = typename R::promise_type; };
template <class R, class... A> struct coroutine_traits : __ftl_coro_traits<R> {};
void __ftl_co_rethrow(void* p);
#define __FTL_CORO_HANDLE_OPS                                                                                          \
  bool done() const noexcept { return ((__ftl_co_hdr*)__p)->done != 0; }                                               \
  explicit operator bool() const noexcept { return __p != nullptr; }                                                   \
  void resume() const {                                                                                                \
    __ftl_co_resume(__p, !requires { &coroutine_handle::promise; });                                                   \
    if (__ftl_co_escaped) __ftl_co_rethrow(__p);                                                                       \
  }                                                                                                                    \
  void operator()() const { resume(); }                                                                                \
  void destroy() const { __ftl_co_destroy(__p); }                                                                      \
  bool operator==(const coroutine_handle& o) const { return __p == o.__p; }                                            \
  strong_ordering operator<=>(const coroutine_handle& o) const { return (unsigned long)__p <=> (unsigned long)o.__p; }
template <class P>
inline constexpr unsigned long __ftl_co_poff = (sizeof(__ftl_co_hdr) + alignof(P) - 1) / alignof(P) * alignof(P);
template <class P = void> struct coroutine_handle {
  void* __p = nullptr;
  coroutine_handle() noexcept {}
  coroutine_handle(nullptr_t) noexcept {}
  void* address() const noexcept { return __p; }
  static coroutine_handle from_address(void* a) noexcept { coroutine_handle h; h.__p = a; return h; }
  static coroutine_handle from_promise(P& pr) { coroutine_handle h; h.__p = (char*)&pr - __ftl_co_poff<P>; return h; }
  P& promise() const { return *(P*)((char*)__p + __ftl_co_poff<P>); }
  __FTL_CORO_HANDLE_OPS
};
template <> struct coroutine_handle<void> {
  void* __p = nullptr;
  coroutine_handle() noexcept {}
  coroutine_handle(nullptr_t) noexcept {}
  template <class Q> coroutine_handle(coroutine_handle<Q> o) noexcept : __p(o.address()) {}
  void* address() const noexcept { return __p; }
  static coroutine_handle from_address(void* a) noexcept { coroutine_handle h; h.__p = a; return h; }
  __FTL_CORO_HANDLE_OPS
};
template <class P> unsigned long __ftl_hash(const coroutine_handle<P>& h) { return (unsigned long)h.address(); }
struct noop_coroutine_promise {};
inline thread_local exception_ptr __ftl_co_exc;
inline void __ftl_co_rethrow(void* p) {
  __ftl_co_escaped = 0;
  exception_ptr e = __ftl_co_exc;
  __ftl_co_exc = nullptr;
  rethrow_exception(e);
}
__ftl_co_hdr __ftl_co_noop_frame = {.noop = 1};
inline noop_coroutine_promise __ftl_co_noop_promise;
template <> struct coroutine_handle<noop_coroutine_promise> {
  void* __p = nullptr;
  operator coroutine_handle<>() const noexcept { return coroutine_handle<>::from_address(__p); }
  constexpr explicit operator bool() const noexcept { return true; }
  constexpr bool done() const noexcept { return false; }
  constexpr void operator()() const noexcept {}
  constexpr void resume() const noexcept {}
  constexpr void destroy() const noexcept {}
  noop_coroutine_promise& promise() const noexcept { return __ftl_co_noop_promise; }
  constexpr void* address() const noexcept { return __p; }
  bool operator==(const coroutine_handle& o) const { return __p == o.__p; }
  strong_ordering operator<=>(const coroutine_handle& o) const { return (unsigned long)__p <=> (unsigned long)o.__p; }
};
inline coroutine_handle<noop_coroutine_promise> noop_coroutine() noexcept {
  coroutine_handle<noop_coroutine_promise> h;
  h.__p = &__ftl_co_noop_frame;
  return h;
}
using noop_coroutine_handle = coroutine_handle<noop_coroutine_promise>;
struct suspend_always {
  constexpr bool await_ready() const noexcept { return false; }
  constexpr void await_suspend(coroutine_handle<void>) const noexcept {}
  constexpr void await_resume() const noexcept {}
};
struct suspend_never {
  constexpr bool await_ready() const noexcept { return true; }
  constexpr void await_suspend(coroutine_handle<void>) const noexcept {}
  constexpr void await_resume() const noexcept {}
};
template <class P, class L> struct __ftl_co_frame {
  __ftl_co_hdr __h;
  alignas(P) unsigned char __prs[sizeof(P)];
  L __body;
  template <class M> __ftl_co_frame(M& mk) : __h(), __body(mk()) {}
  ~__ftl_co_frame() { __promise().~P(); }
  P& __promise() { return *(P*)__prs; }
};
template <class P, class... A> void __ftl_co_make_promise(P& pr, A&... a) {
  if constexpr (requires { P(a...); }) ::new (&pr) P(a...);
  else ::new (&pr) P();
}
struct __ftl_co_cancel_t {};
inline void __ftl_co_unwind() { throw __ftl_co_cancel_t{}; }
inline void __ftl_co_keep_unwinding() {
  try { throw; } catch (__ftl_co_cancel_t&) { throw; } catch (...) {}
}
inline thread_local exception_ptr __ftl_co_suspend_exc;
inline void __ftl_co_suspend_rethrow(__ftl_co_hdr* h) {
  h->spare &= 3;
  exception_ptr e = __ftl_co_suspend_exc;
  __ftl_co_suspend_exc = nullptr;
  rethrow_exception(e);
}
template <class P, class A> void* __ftl_co_suspend_call(__ftl_co_hdr* hp) {
  coroutine_handle<P> h = coroutine_handle<P>::from_address(hp);
  A& aw = *(A*)hp->req_aw;
  using S = decltype(aw.await_suspend(h));
  try {
    if constexpr (is_void_v<S>) {
      aw.await_suspend(h);
      return nullptr;
    } else if constexpr (is_same_v<S, bool>) {
      return aw.await_suspend(h) ? nullptr : hp;
    } else {
      void* n = aw.await_suspend(h).address();
      return n && !((__ftl_co_hdr*)n)->noop ? n : nullptr;
    }
  } catch (...) {
    __ftl_co_suspend_exc = current_exception();
    hp->spare |= 4;
    return hp;
  }
}
template <class P, class A> void __ftl_co_request(void* hp, A& aw) {
  ((__ftl_co_hdr*)hp)->req_fn = &__ftl_co_suspend_call<P, A>;
  ((__ftl_co_hdr*)hp)->req_aw = (void*)&aw;
  __ftl_co_pending = 1;
}
template <class P, class A> bool __ftl_co_wait(void* hp, A& aw) {
  if constexpr (!is_same_v<remove_cv_t<A>, suspend_always>) __ftl_co_request<P>(hp, aw);
  __ftl_co_suspend_point(hp);
  if (((__ftl_co_hdr*)hp)->spare & 4) __ftl_co_suspend_rethrow((__ftl_co_hdr*)hp);
  return ((__ftl_co_hdr*)hp)->spare == 2;
}
template <class E> decltype(auto) __ftl_co_op(E&& e) {
  if constexpr (requires { static_cast<E&&>(e).__ftl_op_co_await(); }) return static_cast<E&&>(e).__ftl_op_co_await();
  else if constexpr (requires { __ftl_op_co_await(static_cast<E&&>(e)); }) return __ftl_op_co_await(static_cast<E&&>(e));
  else return static_cast<E&&>(e);
}
template <class P, class A> bool __ftl_co_await_ready(void* hp, A& aw) {
  if (aw.await_ready()) return false;
  __ftl_co_request<P>(hp, aw);
  return true;
}
[[gnu::noinline, noreturn]] inline void __ftl_co_resumed(void* hp) {
  if (((__ftl_co_hdr*)hp)->spare & 4) __ftl_co_suspend_rethrow((__ftl_co_hdr*)hp);
  __ftl_co_unwind();
}
template <class P, class A> void __ftl_co_suspend_on(void* hp, P&, A& aw) {
  if constexpr (is_same_v<remove_cv_t<A>, suspend_always>) {
    __ftl_co_suspend_point(hp);
    if (((__ftl_co_hdr*)hp)->spare) __ftl_co_resumed(hp);
  } else if constexpr (!is_same_v<remove_cv_t<A>, suspend_never>) {
    if (__ftl_co_await_ready<P>(hp, aw)) {
      __ftl_co_suspend_point(hp);
      if (((__ftl_co_hdr*)hp)->spare) __ftl_co_resumed(hp);
    }
  }
}
template <class P> void __ftl_co_retvoid(P& pr) {
  if constexpr (requires { pr.return_void(); }) pr.return_void();
}
template <class P> int __ftl_co_initial_caught(P& pr, bool resumed) {
  if (resumed) {
    try {
      pr.unhandled_exception();
    } catch (...) {
      __ftl_co_escaped = 1;
      __ftl_co_exc = current_exception();
    }
    return 2;
  }
  __ftl_co_escaped = 1;
  __ftl_co_exc = current_exception();
  return 4;
}
template <class P> int __ftl_co_initial_call(P& pr) {
  try {
    (void)pr.initial_suspend();
    return 0;
  } catch (...) {
    return __ftl_co_initial_caught(pr, false);
  }
}
template <class P> int __ftl_co_initial(void* hp, P& pr) {
  using I = remove_cvref_t<decltype(pr.initial_suspend())>;
  if constexpr ((is_same_v<I, suspend_always> || is_same_v<I, suspend_never>)
                && !requires(I i) { __ftl_op_co_await(static_cast<I&&>(i)); }) {
    if (int st = __ftl_co_initial_call(pr)) return st;
    if constexpr (is_same_v<I, suspend_always>) {
      __ftl_co_suspend_point(hp);
      if (((__ftl_co_hdr*)hp)->spare == 2) return 1;
    }
    return 0;
  } else {
    int st = 0;
    try {
      auto&& ini0 = pr.initial_suspend();
      auto&& ini = __ftl_co_op(static_cast<decltype(ini0)&&>(ini0));
      if (!ini.await_ready() && __ftl_co_wait<P>(hp, ini)) return 1;
      st = 3;
      ini.await_resume();
      return 0;
    } catch (...) {
      return __ftl_co_initial_caught(pr, st == 3);
    }
  }
}
template <class P, class L> void __ftl_co_entry(void* hp) {
  __ftl_co_frame<P, L>* f = (__ftl_co_frame<P, L>*)hp;
  P& pr = *(P*)f->__prs;
  int st = ((__ftl_co_hdr*)hp)->spare == 1 ? 0 : __ftl_co_initial<P>(hp, pr);
  if (st == 1) return;
  if (st == 0) f->__body(pr, (__ftl_co_hdr*)hp);
  if (((__ftl_co_hdr*)hp)->spare == 1 || ((__ftl_co_hdr*)hp)->spare == 2) return;
  if (__ftl_co_escaped) {
    ((__ftl_co_hdr*)hp)->done = 1;
    if (st == 4 && __ftl_co_ramp == hp) __ftl_co_escaped = 2;
    return;
  }
  {
    auto&& fin0 = pr.final_suspend();
    auto&& fin = __ftl_co_op(static_cast<decltype(fin0)&&>(fin0));
    ((__ftl_co_hdr*)hp)->done = 1;
    ((__ftl_co_hdr*)hp)->spare = 3;
    if (fin.await_ready() || !__ftl_co_wait<P>(hp, fin)) fin.await_resume();
  }
  if (((__ftl_co_hdr*)hp)->spare == 2) return;
  __ftl_co_exit(hp);
}
template <class P, class L> unsigned long __ftl_co_fsize() { return __ftl_co_frame_size(sizeof(__ftl_co_frame<P, L>)); }
template <class P> void __ftl_co_pdelete(void* p, unsigned long n) {
  if constexpr (requires { P::operator delete(p, n); }) return P::operator delete(p, n);
  else if constexpr (requires { P::operator delete(p); }) return P::operator delete(p);
  else return ::operator delete(p, n);
}
template <class P, class L> void __ftl_co_free(void* hp) { __ftl_co_pdelete<P>(hp, __ftl_co_fsize<P, L>()); }
template <class P, class L> void __ftl_co_dtor(void* hp) {
  using F = __ftl_co_frame<P, L>;
  ((F*)hp)->~F();
}
template <class P, class L> void __ftl_co_release_unstarted(__ftl_co_frame<P, L>* f, bool heap) {
  if (heap) __ftl_co_pdelete<P>(f, __ftl_co_fsize<P, L>());
  else __ftl_co_discard(f);
}
template <class P, class F> decltype(auto) __ftl_co_gro(F* f, bool heap, void** started = nullptr) {
  try {
    return f->__promise().get_return_object();
  } catch (...) {
    if (started) *started = nullptr;
    f->~F();
    __ftl_co_release_unstarted<P>(f, heap);
    throw;
  }
}
struct __ftl_co_ramp_guard {
  void* f = nullptr;
  ~__ftl_co_ramp_guard() {
    if (f) __ftl_co_destroy(f);
  }
};
inline void __ftl_co_start_ramp(void* f, __ftl_co_ramp_guard& g) {
  __ftl_co_begin(f);
  if (__ftl_co_escaped == 2) g.f = f;
  if (__ftl_co_escaped) __ftl_co_rethrow(f);
}
struct __ftl_co_starter {
  void* f;
  __ftl_co_ramp_guard& g;
  ~__ftl_co_starter() noexcept(false) {
    if (f) __ftl_co_start_ramp(f, g);
  }
};
template <class P, class... A> void* __ftl_co_frame_mem(unsigned long n, A&... __a) {
  if constexpr (requires { P::operator new(n, __a...); }) return P::operator new(n, __a...);
  else if constexpr (requires { P::operator new(n); }) return P::operator new(n);
  else return __ftl_co_alloc(n);
}
template <class A, class... R> void* __ftl_co_first(A& a, R&...) { return (void*)std::addressof(a); }
template <class R, class P, class M, class... A> R __ftl_co_run(M&& mk, A&... __a) {
  using B = decltype(mk());
  using F = __ftl_co_frame<P, B>;
  constexpr bool heap = requires { P::operator new(sizeof(F), __a...); } || requires { P::operator new(sizeof(F)); };
  void* m = __ftl_co_frame_mem<P>(__ftl_co_fsize<P, B>(), __a...);
  if constexpr (heap && requires { P::get_return_object_on_allocation_failure(); })
    if (!m) return P::get_return_object_on_allocation_failure();
  F* f = (F*)m;
  try {
    new (m) F(mk);
  } catch (...) {
    __ftl_co_release_unstarted<P>(f, heap);
    throw;
  }
  f->__h.heap = heap;
  f->__h.resume = &__ftl_co_entry<P, B>;
  f->__h.release = &__ftl_co_free<P, B>;
  f->__h.dtor = &__ftl_co_dtor<P, B>;
  try {
    if constexpr (sizeof...(A) && requires { P(__a...); }) {
      f->__h.spare = 1;
      f->__h.req_aw = __ftl_co_first(__a...);
      __ftl_co_entry<P, B>(f);
    } else {
      ::new (&f->__promise()) P();
    }
  } catch (...) {
    f->__body.~B();
    __ftl_co_release_unstarted<P>(f, heap);
    throw;
  }
  f->__h.spare = 0;
  __ftl_co_ramp_guard g;
  if constexpr (is_void_v<decltype(f->__promise().get_return_object())>) {
    __ftl_co_gro<P>(f, heap);
    __ftl_co_start_ramp(f, g);
    if constexpr (!is_void_v<R>) return R();
  } else if constexpr (is_same_v<decltype(f->__promise().get_return_object()), R>
                       && (!is_move_constructible_v<R> || requires { P::get_return_object_on_allocation_failure(); })) {
    __ftl_co_starter s{f, g};
    return __ftl_co_gro<P>(f, heap, &s.f);
  } else {
    auto ret = __ftl_co_gro<P>(f, heap);
    __ftl_co_start_ramp(f, g);
    return ret;
  }
}
//@section generator
template <class R, class A = allocator<byte>> struct __ranges_elements_of {
  R range;
  [[no_unique_address]] A allocator;
};
template <class R, class A = allocator<byte>> __ranges_elements_of(R&&, A = A()) -> __ranges_elements_of<R&&, A>;
template <class Y> struct __ftl_gen_base {
  remove_reference_t<Y>* __cur = nullptr;
  __ftl_gen_base *__root = this, *__leaf = this, *__parent = nullptr;
  exception_ptr __exc;
  void __advance() {
    for (;;) {
      __ftl_gen_base* l = __leaf;
      coroutine_handle<> h = coroutine_handle<>::from_address((char*)l - __ftl_co_poff<__ftl_gen_base>);
      try {
        h.resume();
      } catch (...) {
        if (l == this) throw;
        l->__parent->__exc = current_exception();
        __leaf = l->__parent;
        continue;
      }
      if (__leaf != l) continue;
      if (l == this || !h.done()) return;
      __leaf = l->__parent;
    }
  }
};
template <class T, class V = void, class Al = void> class generator {
  template <class, class, class> friend class generator;
 public:
  using value_type = conditional_t<is_void_v<V>, remove_cvref_t<T>, V>;
  using reference = conditional_t<is_void_v<V>, T&&, T>;
  using yielded = conditional_t<is_reference_v<reference>, reference, const reference&>;
  using __ftl_single_pass = void;
  struct promise_type : __ftl_gen_base<yielded> {
    generator get_return_object() { return generator(coroutine_handle<promise_type>::from_promise(*this)); }
    suspend_always initial_suspend() const noexcept { return {}; }
    suspend_always final_suspend() const noexcept { return {}; }
    suspend_always yield_value(yielded v) noexcept {
      this->__root->__cur = (remove_reference_t<yielded>*)&v;
      return {};
    }
    struct __copy_awaiter {
      remove_cvref_t<yielded> __v;
      promise_type* __p;
      bool await_ready() const noexcept { return false; }
      void await_suspend(coroutine_handle<>) noexcept { __p->__root->__cur = (remove_reference_t<yielded>*)&__v; }
      void await_resume() const noexcept {}
    };
    __copy_awaiter yield_value(const remove_reference_t<yielded>& v)
      requires(is_rvalue_reference_v<yielded> && constructible_from<remove_cvref_t<yielded>, const remove_reference_t<yielded>&>) {
      return __copy_awaiter{v, this};
    }
    template <class G> struct __nest_awaiter {
      G __g;
      __ftl_gen_base<yielded>* __p;
      bool await_ready() const noexcept { return !__g.__h; }
      void await_suspend(coroutine_handle<>) noexcept {
        __ftl_gen_base<yielded>& c = __g.__h.promise();
        c.__parent = __p;
        c.__root = __p->__root;
        __p->__root->__leaf = &c;
      }
      void await_resume() {
        exception_ptr e = __p->__exc;
        __p->__exc = nullptr;
        if (e) rethrow_exception(e);
      }
    };
    template <class T2, class V2, class A2, class Al> requires is_same_v<typename generator<T2, V2, A2>::yielded, yielded>
    __nest_awaiter<generator<T2, V2, A2>> yield_value(__ranges_elements_of<generator<T2, V2, A2>&&, Al> e) noexcept {
      return {static_cast<generator<T2, V2, A2>&&>(e.range), this};
    }
    template <class T2, class V2, class A2, class Al> requires is_same_v<typename generator<T2, V2, A2>::yielded, yielded>
    __nest_awaiter<generator<T2, V2, A2>> yield_value(__ranges_elements_of<generator<T2, V2, A2>&, Al> e) noexcept {
      return {static_cast<generator<T2, V2, A2>&&>(e.range), this};
    }
    template <class R, class Al> suspend_never yield_value(__ranges_elements_of<R, Al> e) {
      void* hp = (char*)this - __ftl_co_poff<promise_type>;
      for (auto&& x : e.range) {
        auto&& y = [&]() -> decltype(auto) {
          if constexpr (is_same_v<remove_cvref_t<decltype(x)>, remove_cvref_t<yielded>>) return static_cast<decltype(x)&&>(x);
          else return remove_cvref_t<yielded>(static_cast<decltype(x)&&>(x));
        }();
        this->__root->__cur = (remove_reference_t<yielded>*)&y;
        __ftl_co_suspend_point(hp);
        if (((__ftl_co_hdr*)hp)->spare == 2) __ftl_co_unwind();
      }
      return {};
    }
    void return_void() const noexcept {}
    void unhandled_exception() { throw; }
    template <class B> struct __tail {
      void (*del)(void*, size_t);
      B b;
    };
    static size_t __at(size_t n) { return (n + 15) / 16 * 16; }
    template <class B> static size_t __blocks(size_t n) { return (__at(n) + sizeof(__tail<B>) + sizeof(max_align_t) - 1) / sizeof(max_align_t); }
    template <class B> static void __free(void* p, size_t n) {
      __tail<B>* t = (__tail<B>*)((char*)p + __at(n));
      B b(static_cast<B&&>(t->b));
      t->~__tail<B>();
      allocator_traits<B>::deallocate(b, (max_align_t*)p, __blocks<B>(n));
    }
    template <class A> static void* __alloc(size_t n, const A& a) {
      using B = typename allocator_traits<conditional_t<is_void_v<Al>, A, Al>>::template rebind_alloc<max_align_t>;
      B b(a);
      char* p = (char*)allocator_traits<B>::allocate(b, __blocks<B>(n));
      new (p + __at(n)) __tail<B>{&__free<B>, static_cast<B&&>(b)};
      return p;
    }
    static void* operator new(size_t n) requires(!is_void_v<Al> && is_default_constructible_v<Al>) {
      return __alloc(n, conditional_t<is_void_v<Al>, allocator<void>, Al>());
    }
    template <class A, class... R> static void* operator new(size_t n, allocator_arg_t, const A& a, const R&...) {
      return __alloc(n, a);
    }
    template <class O, class A, class... R>
    static void* operator new(size_t n, const O&, allocator_arg_t, const A& a, const R&...) {
      return __alloc(n, a);
    }
    static void operator delete(void* p, size_t n) { (*(void (**)(void*, size_t))((char*)p + __at(n)))(p, n); }
  };
  struct iterator {
    coroutine_handle<promise_type> __h;
    using iterator_concept = input_iterator_tag;
    using value_type = generator::value_type;
    using difference_type = ptrdiff_t;
    reference operator*() const { return static_cast<reference>(*__h.promise().__cur); }
    iterator& operator++() {
      __h.promise().__advance();
      return *this;
    }
    void operator++(int) { __h.promise().__advance(); }
    bool operator==(default_sentinel_t) const { return !__h || __h.done(); }
  };
  explicit generator(coroutine_handle<promise_type> h) : __h(h) {}
  generator(const generator&) = delete;
  generator(generator&& o) noexcept : __h(o.__h) { o.__h = nullptr; }
  generator& operator=(generator o) noexcept {
    std::swap(__h, o.__h);
    return *this;
  }
  ~generator() {
    if (__h) __h.destroy();
  }
  iterator begin() {
    __h.promise().__advance();
    return iterator{__h};
  }
  default_sentinel_t end() const noexcept { return {}; }
 private:
  coroutine_handle<promise_type> __h;
};
