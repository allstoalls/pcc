// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

//@section stack queue
template <class It> concept __ftl_iter_like = requires(It i) { *i; ++i; };
template <class T, class A = allocator<T>> class deque;
template <class Container, class Range> void __ftl_append_range(Container& target, Range& source) {
  auto current = __ftl_rb(source);
  const auto last = __ftl_re(source);
  for (; current != last; ++current) target.push_back(*current);
}
//@section stack
template <class T, class Container = deque<T>>
class stack {
 protected:
  Container c;
 public:
  typedef T value_type;
  typedef Container container_type;
  typedef unsigned long size_type;
  typedef T& reference;
  typedef const T& const_reference;
  stack() {}
  explicit stack(const Container& x) : c(x) {}
  explicit stack(Container&& x) : c(static_cast<Container&&>(x)) {}
  template <class C2> requires requires(const C2& x) { x.begin(); x.end(); }
  explicit stack(const C2& x) : c(x.begin(), x.end()) {}
  template <class It> requires __ftl_iter_like<It> stack(It f, It l) : c(f, l) {}
  template <class Al> requires(__ftl_uses_alloc<Container, Al>) explicit stack(const Al& a) : c(a) {}
  template <class Al> requires(__ftl_uses_alloc<Container, Al>) stack(const Container& x, const Al& a) : c(x, a) {}
  template <class Al> requires(__ftl_uses_alloc<Container, Al>) stack(Container&& x, const Al& a) : c(static_cast<Container&&>(x), a) {}
  template <class Al> requires(__ftl_uses_alloc<Container, Al>) stack(const stack& o, const Al& a) : c(o.c, a) {}
  template <class Al> requires(__ftl_uses_alloc<Container, Al>) stack(stack&& o, const Al& a) : c(static_cast<Container&&>(o.c), a) {}
  template <class It, class Al> requires(__ftl_iter_like<It> && __ftl_uses_alloc<Container, Al>) stack(It f, It l, const Al& a) : c(f, l, a) {}
  template <class R, class Al> requires(__ftl_uses_alloc<Container, Al>) stack(from_range_t, R&& r, const Al& a) : c(a) { push_range(r); }
  template <class R> stack(from_range_t, R&& r) { push_range(r); }
  template <class R> void push_range(R&& r) {
    __ftl_append_range(c, r);
  }
  void push(const T& x) { c.push_back(x); }
  void push(T&& x) { c.push_back(static_cast<T&&>(x)); }
  template <class... A> decltype(auto) emplace(A&&... a) { return c.emplace_back(static_cast<A&&>(a)...); }
  void pop() { c.pop_back(); }
  T& top() { return c.back(); }
  const T& top() const { return c.back(); }
  bool empty() const { return c.empty(); }
  size_type size() const { return c.size(); }
  void swap(stack& o) noexcept(is_nothrow_swappable_v<Container>) { __ftl_adl_swap(c, o.c); }
  friend bool operator==(const stack& a, const stack& b) { return a.c == b.c; }
  friend bool operator!=(const stack& a, const stack& b) { return !(a.c == b.c); }
  friend bool operator<(const stack& a, const stack& b) { return a.c < b.c; }
  friend bool operator>(const stack& a, const stack& b) { return a.c > b.c; }
  friend bool operator<=(const stack& a, const stack& b) { return a.c <= b.c; }
  friend bool operator>=(const stack& a, const stack& b) { return a.c >= b.c; }
};
template <class R> stack(from_range_t, R&&) -> stack<__ftl_rv_t<R>>;
template <class C> requires requires { typename C::value_type; } stack(C) -> stack<typename C::value_type, C>;
template <class C, class A> requires __ftl_uses_alloc<C, A> stack(C, A) -> stack<typename C::value_type, C>;
template <class It> requires __ftl_iter_like<It> stack(It, It) -> stack<iter_value_t<It>>;
template <class It, class A> requires(__ftl_iter_like<It> && __ftl_alloc_like<A>) stack(It, It, A) -> stack<iter_value_t<It>, deque<iter_value_t<It>, A>>;
template <class R, class A> requires __ftl_alloc_like<A> stack(from_range_t, R&&, A) -> stack<__ftl_rv_t<R>, deque<__ftl_rv_t<R>, A>>;

//@section queue
template <class C, class T> struct __ftl_is_vec { static constexpr bool v = false; };
template <class T> struct __ftl_is_vec<vector<T>, T> { static constexpr bool v = true; };
struct __ftl_q0 {
  constexpr __ftl_q0() {}
  constexpr __ftl_q0(long) {}
  constexpr operator long() const { return 0; }
};
template <class T, class Container = deque<T>>
class queue {
  static constexpr bool __vec = __ftl_is_vec<Container, T>::v;
 protected:
  Container c;
  __ftl_no_unique_address conditional_t<__vec, long, __ftl_q0> head = 0;
 public:
  typedef T value_type;
  typedef Container container_type;
  typedef unsigned long size_type;
  typedef T& reference;
  typedef const T& const_reference;
  queue() {}
  queue(const queue&) = default;
  queue(queue&& o) noexcept(is_nothrow_move_constructible_v<Container>) : c(static_cast<Container&&>(o.c)), head(o.head) { o.head = 0; }
  queue& operator=(const queue&) = default;
  queue& operator=(queue&& o) noexcept(is_nothrow_move_assignable_v<Container>) {
    c = static_cast<Container&&>(o.c), head = o.head, o.head = 0;
    return *this;
  }
  explicit queue(const Container& x) : c(x) {}
  explicit queue(Container&& x) : c(static_cast<Container&&>(x)) {}
  template <class C2> requires requires(const C2& x) { x.begin(); x.end(); }
  explicit queue(const C2& x) : c(x.begin(), x.end()) {}
  template <class It> requires __ftl_iter_like<It> queue(It f, It l) : c(f, l) {}
  template <class Al> requires(__ftl_uses_alloc<Container, Al>) explicit queue(const Al& a) : c(a) {}
  template <class Al> requires(__ftl_uses_alloc<Container, Al>) queue(const Container& x, const Al& a) : c(x, a) {}
  template <class Al> requires(__ftl_uses_alloc<Container, Al>) queue(Container&& x, const Al& a) : c(static_cast<Container&&>(x), a) {}
  template <class Al> requires(__ftl_uses_alloc<Container, Al>) queue(const queue& o, const Al& a) : c(o.c, a), head(o.head) {}
  template <class Al> requires(__ftl_uses_alloc<Container, Al>) queue(queue&& o, const Al& a) : c(static_cast<Container&&>(o.c), a), head(o.head) { o.head = 0; }
  template <class It, class Al> requires(__ftl_iter_like<It> && __ftl_uses_alloc<Container, Al>) queue(It f, It l, const Al& a) : c(f, l, a) {}
  template <class R, class Al> requires(__ftl_uses_alloc<Container, Al>) queue(from_range_t, R&& r, const Al& a) : c(a) { push_range(r); }
  template <class R> queue(from_range_t, R&& r) { push_range(r); }
  template <class R> void push_range(R&& r) {
    __ftl_append_range(c, r);
  }
  void push(const T& x) { c.push_back(x); }
  void push(T&& x) { c.push_back(static_cast<T&&>(x)); }
  template <class... A> decltype(auto) emplace(A&&... a) { return c.emplace_back(static_cast<A&&>(a)...); }
  void pop() {
    if constexpr (__vec) {
      head++;
      if (head * 2 > (long)c.size() && head > 32) {
        c.erase(c.begin(), c.begin() + head);
        head = 0;
      }
    } else {
      c.pop_front();
    }
  }
  T& front() {
    if constexpr (__vec) return c[head];
    else return c.front();
  }
  const T& front() const { return const_cast<queue*>(this)->front(); }
  T& back() { return c.back(); }
  const T& back() const { return c.back(); }
  bool empty() const {
    if constexpr (__vec) return (long)c.size() == head;
    else return c.empty();
  }
  size_type size() const { return c.size() - head; }
  void swap(queue& o) noexcept(is_nothrow_swappable_v<Container>) {
    __ftl_adl_swap(c, o.c);
    long h = head;
    head = o.head;
    o.head = h;
  }
  auto __first() const {
    auto it = c.begin();
    if constexpr (__vec) it += head;
    return it;
  }
  friend bool operator==(const queue& a, const queue& b) {
    if (a.size() != b.size()) return false;
    auto i = a.__first(), j = b.__first();
    for (; i != a.c.end(); ++i, (void)++j)
      if (!(*i == *j)) return false;
    return true;
  }
  friend bool operator<(const queue& a, const queue& b) {
    if constexpr (!__vec) return a.c < b.c;
    else {
      auto i = a.__first(), j = b.__first();
      for (; i != a.c.end() && j != b.c.end(); ++i, (void)++j) {
        if (*i < *j) return true;
        if (*j < *i) return false;
      }
      return i == a.c.end() && j != b.c.end();
    }
  }
  friend bool operator!=(const queue& a, const queue& b) { return !(a == b); }
  friend bool operator>(const queue& a, const queue& b) {
    if constexpr (!__vec) return a.c > b.c;
    else return b < a;
  }
  friend bool operator<=(const queue& a, const queue& b) {
    if constexpr (!__vec) return a.c <= b.c;
    else return !(b < a);
  }
  friend bool operator>=(const queue& a, const queue& b) {
    if constexpr (!__vec) return a.c >= b.c;
    else return !(a < b);
  }
};
template <class R> queue(from_range_t, R&&) -> queue<__ftl_rv_t<R>>;
template <class C> requires requires { typename C::value_type; } queue(C) -> queue<typename C::value_type, C>;
template <class C, class A> requires __ftl_uses_alloc<C, A> queue(C, A) -> queue<typename C::value_type, C>;
template <class It> requires __ftl_iter_like<It> queue(It, It) -> queue<iter_value_t<It>>;
template <class It, class A> requires(__ftl_iter_like<It> && __ftl_alloc_like<A>) queue(It, It, A) -> queue<iter_value_t<It>, deque<iter_value_t<It>, A>>;
template <class R, class A> requires __ftl_alloc_like<A> queue(from_range_t, R&&, A) -> queue<__ftl_rv_t<R>, deque<__ftl_rv_t<R>, A>>;

template <class T, class Container = vector<T>, class Compare = less<T>>
class priority_queue {
 protected:
  Container c;
  Compare comp{};
 private:
  void make() { __ftl_heap_build<T>(c.begin(), (long)c.size(), comp); }
 public:
  typedef T value_type;
  typedef Container container_type;
  typedef unsigned long size_type;
  typedef typename Container::reference reference;
  typedef typename Container::const_reference const_reference;
  typedef Compare value_compare;
  priority_queue() requires requires { Compare(); } {}
  explicit priority_queue(const Compare& cm) : comp(cm) {}
  template <class It> priority_queue(It f, It l, const Compare& cm = Compare()) : c(f, l), comp(cm) { make(); }
  priority_queue(const Compare& cm, const Container& init) : c(init), comp(cm) { make(); }
  template <class R> priority_queue(from_range_t, R&& r, const Compare& cm = Compare()) : comp(cm) { push_range(r); }
  template <class R> void push_range(R&& r) {
    __ftl_append_range(c, r);
    make();
  }
  priority_queue(const Compare& cm, Container&& init) : c(static_cast<Container&&>(init)), comp(cm) { make(); }
  template <class It> priority_queue(It f, It l, const Compare& cm, const Container& x) : c(x), comp(cm) {
    c.insert(c.end(), f, l);
    make();
  }
  template <class It> priority_queue(It f, It l, const Compare& cm, Container&& x) : c(static_cast<Container&&>(x)), comp(cm) {
    c.insert(c.end(), f, l);
    make();
  }
  template <class Al> requires(__ftl_uses_alloc<Container, Al>) explicit priority_queue(const Al& a) : c(a) {}
  template <class Al> requires(__ftl_uses_alloc<Container, Al>) priority_queue(const Compare& cm, const Al& a) : c(a), comp(cm) {}
  template <class Al> requires(__ftl_uses_alloc<Container, Al>) priority_queue(const Compare& cm, const Container& x, const Al& a) : c(x, a), comp(cm) { make(); }
  template <class Al> requires(__ftl_uses_alloc<Container, Al>) priority_queue(const Compare& cm, Container&& x, const Al& a)
      : c(static_cast<Container&&>(x), a), comp(cm) { make(); }
  template <class Al> requires(__ftl_uses_alloc<Container, Al>) priority_queue(const priority_queue& o, const Al& a) : c(o.c, a), comp(o.comp) {}
  template <class Al> requires(__ftl_uses_alloc<Container, Al>) priority_queue(priority_queue&& o, const Al& a)
      : c(static_cast<Container&&>(o.c), a), comp(static_cast<Compare&&>(o.comp)) {}
  template <class It, class Al> requires(__ftl_uses_alloc<Container, Al>) priority_queue(It f, It l, const Al& a) : c(f, l, a) { make(); }
  template <class It, class Al> requires(__ftl_uses_alloc<Container, Al>) priority_queue(It f, It l, const Compare& cm, const Al& a) : c(f, l, a), comp(cm) {
    make();
  }
  template <class It, class Al> requires(__ftl_uses_alloc<Container, Al>)
  priority_queue(It f, It l, const Compare& cm, const Container& x, const Al& a) : c(x, a), comp(cm) {
    c.insert(c.end(), f, l);
    make();
  }
  template <class It, class Al> requires(__ftl_uses_alloc<Container, Al>)
  priority_queue(It f, It l, const Compare& cm, Container&& x, const Al& a) : c(static_cast<Container&&>(x), a), comp(cm) {
    c.insert(c.end(), f, l);
    make();
  }
  template <class R, class Al> requires(__ftl_uses_alloc<Container, Al>) priority_queue(from_range_t, R&& r, const Al& a) : c(a) { push_range(r); }
  template <class R, class Al> requires(__ftl_uses_alloc<Container, Al>) priority_queue(from_range_t, R&& r, const Compare& cm, const Al& a)
      : c(a), comp(cm) { push_range(r); }
  template <class C2> requires requires(const C2& x) { x.begin(); x.end(); }
  priority_queue(const Compare& cm, const C2& init) : comp(cm) {
    for (const auto& x : init) c.push_back(x);
    make();
  }
  void push(const T& x) {
    c.push_back(x);
    __ftl_heap_grow<T>(c.begin(), (long)c.size(), comp);
  }
  void push(T&& x) {
    c.push_back(static_cast<T&&>(x));
    __ftl_heap_grow<T>(c.begin(), (long)c.size(), comp);
  }
  template <class... A> void emplace(A&&... a) {
    if constexpr (is_trivially_copyable_v<T> && is_same_v<Container, vector<T>>) push(T(static_cast<A&&>(a)...));
    else {
      c.emplace_back(static_cast<A&&>(a)...);
      __ftl_heap_grow<T>(c.begin(), (long)c.size(), comp);
    }
  }
  void pop() {
    long n = (long)c.size() - 1;
    if (n > 0) __ftl_heap_take_top<T>(c.begin(), n, c.begin() + n, comp);
    c.pop_back();
  }
  const T& top() const { return c.front(); }
  bool empty() const { return c.empty(); }
  unsigned long size() const { return c.size(); }
  void swap(priority_queue& o) noexcept(is_nothrow_swappable_v<Container> && is_nothrow_swappable_v<Compare>) {
    __ftl_adl_swap(c, o.c);
    __ftl_adl_swap(comp, o.comp);
  }
};
template <class R> priority_queue(from_range_t, R&&) -> priority_queue<__ftl_rv_t<R>>;
template <class Cm, class C> priority_queue(Cm, C) -> priority_queue<typename C::value_type, C, Cm>;
template <class Cm, class C, class A> requires __ftl_uses_alloc<C, A> priority_queue(Cm, C, A) -> priority_queue<typename C::value_type, C, Cm>;
template <class It> requires __ftl_iter_like<It> priority_queue(It, It) -> priority_queue<iter_value_t<It>>;
template <class It, class Cm> requires __ftl_iter_like<It> priority_queue(It, It, Cm)
    -> priority_queue<iter_value_t<It>, vector<iter_value_t<It>>, Cm>;
template <class It, class Cm, class C> requires __ftl_iter_like<It> priority_queue(It, It, Cm, C)
    -> priority_queue<iter_value_t<It>, C, Cm>;
