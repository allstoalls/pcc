// C++17 [vector.bool]: a vector that holds bits. <vector> includes it.
#ifndef _PCC_CXX_VECTOR_BOOL
#define _PCC_CXX_VECTOR_BOOL

#pragma GCC system_header

#ifndef __PCC_CXX_NO_EXTERNAL_ODR
namespace std {
template<class T> struct hash;

class __pcc_bit_reference {
    unsigned long *__word;
    unsigned long __mask;

public:
    __pcc_bit_reference(unsigned long *__w, unsigned long __m) noexcept : __word(__w), __mask(__m) {}
    __pcc_bit_reference(const __pcc_bit_reference &) = default;
    operator bool() const noexcept { return (*__word & __mask) != 0; }
    __pcc_bit_reference &operator=(bool __x) noexcept {
        if (__x) *__word |= __mask;
        else *__word &= ~__mask;
        return *this;
    }
    __pcc_bit_reference &operator=(const __pcc_bit_reference &__x) noexcept { return *this = static_cast<bool>(__x); }
    void flip() noexcept { *__word ^= __mask; }
};
inline void swap(__pcc_bit_reference __a, __pcc_bit_reference __b) noexcept {
    const bool __x = __a;
    __a = static_cast<bool>(__b);
    __b = __x;
}
inline void swap(__pcc_bit_reference __a, bool &__b) noexcept {
    const bool __x = __a;
    __a = __b;
    __b = __x;
}
inline void swap(bool &__a, __pcc_bit_reference __b) noexcept { swap(__b, __a); }

// The bit __at of the words at __base.
template<bool Const> class __pcc_bit_iterator {
public:
    using iterator_category = random_access_iterator_tag;
    using value_type = bool;
    using difference_type = ptrdiff_t;
    using pointer = void;
    using reference = conditional_t<Const, bool, __pcc_bit_reference>;

    unsigned long *__base;
    ptrdiff_t __at;

    __pcc_bit_iterator() noexcept : __base(nullptr), __at(0) {}
    __pcc_bit_iterator(unsigned long *__b, ptrdiff_t __i) noexcept : __base(__b), __at(__i) {}
    template<bool Other, class = enable_if_t<Const || !Other> >
    __pcc_bit_iterator(const __pcc_bit_iterator<Other> &__i) noexcept : __base(__i.__base), __at(__i.__at) {}

    reference operator*() const { return __pcc_bit_reference(__base + __at / 64, 1ul << (__at % 64)); }
    reference operator[](difference_type __n) const { return *(*this + __n); }
    __pcc_bit_iterator &operator++() { ++__at; return *this; }
    __pcc_bit_iterator operator++(int) { __pcc_bit_iterator __old(*this); ++__at; return __old; }
    __pcc_bit_iterator &operator--() { --__at; return *this; }
    __pcc_bit_iterator operator--(int) { __pcc_bit_iterator __old(*this); --__at; return __old; }
    __pcc_bit_iterator &operator+=(difference_type __n) { __at += __n; return *this; }
    __pcc_bit_iterator &operator-=(difference_type __n) { __at -= __n; return *this; }
    __pcc_bit_iterator operator+(difference_type __n) const { return __pcc_bit_iterator(__base, __at + __n); }
    __pcc_bit_iterator operator-(difference_type __n) const { return __pcc_bit_iterator(__base, __at - __n); }
};
template<bool C> inline __pcc_bit_iterator<C> operator+(ptrdiff_t __n, const __pcc_bit_iterator<C> &__i) { return __i + __n; }
template<bool A, bool B> inline ptrdiff_t operator-(const __pcc_bit_iterator<A> &__a, const __pcc_bit_iterator<B> &__b) { return __a.__at - __b.__at; }
template<bool A, bool B> inline bool operator==(const __pcc_bit_iterator<A> &__a, const __pcc_bit_iterator<B> &__b) { return __a.__at == __b.__at; }
template<bool A, bool B> inline bool operator!=(const __pcc_bit_iterator<A> &__a, const __pcc_bit_iterator<B> &__b) { return __a.__at != __b.__at; }
template<bool A, bool B> inline bool operator<(const __pcc_bit_iterator<A> &__a, const __pcc_bit_iterator<B> &__b) { return __a.__at < __b.__at; }
template<bool A, bool B> inline bool operator>(const __pcc_bit_iterator<A> &__a, const __pcc_bit_iterator<B> &__b) { return __a.__at > __b.__at; }
template<bool A, bool B> inline bool operator<=(const __pcc_bit_iterator<A> &__a, const __pcc_bit_iterator<B> &__b) { return __a.__at <= __b.__at; }
template<bool A, bool B> inline bool operator>=(const __pcc_bit_iterator<A> &__a, const __pcc_bit_iterator<B> &__b) { return __a.__at >= __b.__at; }

// The bits past the last one are zero.
template<class Allocator> class vector<bool, Allocator> {
    static_assert(is_same<Allocator, allocator<bool> >::value, "custom vector allocators are not supported");

    vector<unsigned long> __words;
    size_t __count;

    static size_t __needed(size_t __n) noexcept { return __n / 64 + (__n % 64 != 0); }
    void __cut(size_t __n) {
        __count = __n;
        __words.resize(__needed(__n));
        if (__n % 64) __words.back() &= (1ul << (__n % 64)) - 1;
    }
    // Moves the bits from `__i` on up by `__n`, whose places keep any value.
    void __open(size_t __i, size_t __n) {
        const size_t __old = __count;
        if (max_size() - __old < __n) std::__pcc_throw_length_error("vector: the size is too large");
        if (__needed(__old + __n) > __words.capacity())
            __words.reserve(__needed(__old + __n) > 2 * __words.capacity() ? __needed(__old + __n) : 2 * __words.capacity());
        __words.resize(__needed(__old + __n));
        __count = __old + __n;
        for (size_t __k = __old; __k != __i; --__k) (*this)[__k - 1 + __n] = static_cast<bool>((*this)[__k - 1]);
    }

public:
    using value_type = bool;
    using allocator_type = Allocator;
    using size_type = size_t;
    using difference_type = ptrdiff_t;
    using reference = __pcc_bit_reference;
    using const_reference = bool;
    using iterator = __pcc_bit_iterator<false>;
    using const_iterator = __pcc_bit_iterator<true>;
    using pointer = iterator;
    using const_pointer = const_iterator;
    using reverse_iterator = std::reverse_iterator<iterator>;
    using const_reverse_iterator = std::reverse_iterator<const_iterator>;

    vector() noexcept : __count(0) {}
    explicit vector(const Allocator &) noexcept : __count(0) {}
    explicit vector(size_type __n, const bool &__value = false, const Allocator & = Allocator())
        : __words(__needed(__n), __value ? ~0ul : 0ul), __count(0) { __cut(__n); }
    template<class I, class = typename iterator_traits<I>::iterator_category>
    vector(I __first, I __last, const Allocator & = Allocator()) : __count(0) {
        for (; __first != __last; ++__first) push_back(*__first);
    }
    vector(const vector &__other) : __words(__other.__words), __count(__other.__count) {}
    vector(const vector &__other, const Allocator &) : __words(__other.__words), __count(__other.__count) {}
    vector(vector &&__other) noexcept : __words(std::move(__other.__words)), __count(__other.__count) { __other.__count = 0; }
    vector(vector &&__other, const Allocator &) noexcept
        : __words(std::move(__other.__words)), __count(__other.__count) { __other.__count = 0; }
    vector(initializer_list<bool> __list, const Allocator & = Allocator()) : __count(0) {
        for (const bool *__p = __list.begin(); __p != __list.end(); ++__p) push_back(*__p);
    }
    ~vector() {}
    vector &operator=(const vector &__other) {
        __words = __other.__words;
        __count = __other.__count;
        return *this;
    }
    vector &operator=(vector &&__other) noexcept {
        const size_t __n = __other.__count;
        __other.__count = 0;
        __words = std::move(__other.__words);
        __count = __n;
        return *this;
    }
    vector &operator=(initializer_list<bool> __list) {
        assign(__list);
        return *this;
    }
    template<class I, class = typename iterator_traits<I>::iterator_category> void assign(I __first, I __last) {
        clear();
        for (; __first != __last; ++__first) push_back(*__first);
    }
    void assign(size_type __n, const bool &__value) {
        const unsigned long __word = __value ? ~0ul : 0ul;
        __words.assign(__needed(__n), __word);
        __cut(__n);
    }
    void assign(initializer_list<bool> __list) { assign(__list.begin(), __list.end()); }
    allocator_type get_allocator() const noexcept { return Allocator(); }

    iterator begin() noexcept { return iterator(__words.data(), 0); }
    const_iterator begin() const noexcept { return const_iterator(const_cast<unsigned long *>(__words.data()), 0); }
    const_iterator cbegin() const noexcept { return begin(); }
    iterator end() noexcept { return begin() + static_cast<ptrdiff_t>(__count); }
    const_iterator end() const noexcept { return begin() + static_cast<ptrdiff_t>(__count); }
    const_iterator cend() const noexcept { return end(); }
    reverse_iterator rbegin() noexcept { return reverse_iterator(end()); }
    const_reverse_iterator rbegin() const noexcept { return const_reverse_iterator(end()); }
    const_reverse_iterator crbegin() const noexcept { return const_reverse_iterator(end()); }
    reverse_iterator rend() noexcept { return reverse_iterator(begin()); }
    const_reverse_iterator rend() const noexcept { return const_reverse_iterator(begin()); }
    const_reverse_iterator crend() const noexcept { return const_reverse_iterator(begin()); }

    size_type size() const noexcept { return __count; }
    size_type max_size() const noexcept { return size_t(-1) / 2; }
    size_type capacity() const noexcept { return __words.capacity() * 64; }
    [[nodiscard]] bool empty() const noexcept { return __count == 0; }
    void resize(size_type __n, bool __value = false) {
        if (__n > __count) insert(end(), __n - __count, __value);
        else __cut(__n);
    }
    void reserve(size_type __n) {
        if (__n > max_size()) std::__pcc_throw_length_error("vector::reserve: the capacity is too large");
        __words.reserve(__needed(__n));
    }
    void shrink_to_fit() { __words.shrink_to_fit(); }

    reference operator[](size_type __i) { return reference(__words.data() + __i / 64, 1ul << (__i % 64)); }
    const_reference operator[](size_type __i) const { return (__words[__i / 64] >> (__i % 64)) & 1; }
    reference at(size_type __i) {
        if (__i >= __count) std::__pcc_throw_out_of_range("vector::at: the index is past the end");
        return (*this)[__i];
    }
    const_reference at(size_type __i) const {
        if (__i >= __count) std::__pcc_throw_out_of_range("vector::at: the index is past the end");
        return (*this)[__i];
    }
    reference front() { return (*this)[0]; }
    const_reference front() const { return (*this)[0]; }
    reference back() { return (*this)[__count - 1]; }
    const_reference back() const { return (*this)[__count - 1]; }

    void push_back(const bool &__value) {
        if (__count % 64 == 0) __words.push_back(__value);
        else if (__value) __words.back() |= 1ul << (__count % 64);
        ++__count;
    }
    template<class... Args> reference emplace_back(Args &&...__args) {
        push_back(bool(std::forward<Args>(__args)...));
        return back();
    }
    void pop_back() { __cut(__count - 1); }
    template<class... Args> iterator emplace(const_iterator __at, Args &&...__args) {
        return insert(__at, bool(std::forward<Args>(__args)...));
    }
    iterator insert(const_iterator __at, const bool &__value) { return insert(__at, size_type(1), __value); }
    iterator insert(const_iterator __at, size_type __n, const bool &__value) {
        const size_t __i = static_cast<size_t>(__at.__at);
        const bool __copy = __value;
        __open(__i, __n);
        for (size_t __k = __i; __k != __i + __n; ++__k) (*this)[__k] = __copy;
        return begin() + static_cast<ptrdiff_t>(__i);
    }
    template<class I, class = typename iterator_traits<I>::iterator_category>
    iterator insert(const_iterator __at, I __first, I __last) {
        const size_t __i = static_cast<size_t>(__at.__at);
        vector __added(__first, __last);
        __open(__i, __added.size());
        for (size_t __k = 0; __k != __added.size(); ++__k) (*this)[__i + __k] = static_cast<bool>(__added[__k]);
        return begin() + static_cast<ptrdiff_t>(__i);
    }
    iterator insert(const_iterator __at, initializer_list<bool> __list) { return insert(__at, __list.begin(), __list.end()); }
    iterator erase(const_iterator __at) { return erase(__at, __at + 1); }
    iterator erase(const_iterator __first, const_iterator __last) {
        size_t __to = static_cast<size_t>(__first.__at);
        for (size_t __from = static_cast<size_t>(__last.__at); __from != __count; ++__from, (void)++__to)
            (*this)[__to] = static_cast<bool>((*this)[__from]);
        __cut(__to);
        return begin() + __first.__at;
    }
    void swap(vector &__other) noexcept {
        const size_t __n = __count;
        __count = __other.__count;
        __other.__count = __n;
        __words.swap(__other.__words);
    }
    static void swap(reference __a, reference __b) noexcept {
        const bool __x = __a;
        __a = static_cast<bool>(__b);
        __b = __x;
    }
    void flip() noexcept {
        for (size_t __i = 0; __i != __words.size(); ++__i) __words[__i] = ~__words[__i];
        if (__count % 64) __words.back() &= (1ul << (__count % 64)) - 1;
    }
    void clear() noexcept {
        __words.clear();
        __count = 0;
    }

    friend bool operator==(const vector &__a, const vector &__b) { return __a.__count == __b.__count && __a.__words == __b.__words; }
    friend bool operator<(const vector &__a, const vector &__b) {
        const size_t __n = __a.__count < __b.__count ? __a.__count : __b.__count;
        for (size_t __i = 0; __i != __n; ++__i)
            if (__a[__i] != __b[__i]) return __b[__i];
        return __a.__count < __b.__count;
    }
};

template<class A> struct hash<vector<bool, A> > {
    using argument_type = vector<bool, A>;
    using result_type = size_t;
    size_t operator()(const vector<bool, A> &__v) const noexcept {
        size_t __h = __v.size();
        for (size_t __i = 0; __i != __v.size(); ++__i) __h = (__h ^ __v[__i]) * 1099511628211ul;
        return __h;
    }
};
}
#endif
#endif
