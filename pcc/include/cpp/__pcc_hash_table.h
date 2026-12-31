/* The table that the unordered containers share ([unord.req]).
 *
 * Each element has a node of its own, so a reference to an element stays valid
 * until the element is erased. All nodes are in one doubly linked list, which
 * iteration follows: it gives the elements in the order of their insertion. In
 * a container with equivalent keys, a new element follows one that has its key.
 * The nodes of a bucket form a second, singly linked list. The number of
 * buckets is a power of two; a multiplication spreads the hash over the bits
 * that select the bucket.
 */
#ifndef _PCC_CXX_HASH_TABLE
#define _PCC_CXX_HASH_TABLE

#pragma GCC system_header

#include <__pcc_allocator.h>
#include <__pcc_allocator_traits.h>
#include <__pcc_iterator.h>
#include <cstddef>
#include <initializer_list>
#include <new>
#include <utility>

namespace std {
/* The layout is not that of another standard library. */
inline namespace __pcc {

template<class _Vp>
struct __hash_node {
    __hash_node *__previous;
    __hash_node *__next;
    __hash_node *__chain;
    size_t __hash;
    _Vp __value;

    template<class... _Args> explicit __hash_node(size_t __h, _Args &&...__args)
        : __previous(nullptr), __next(nullptr), __chain(nullptr), __hash(__h), __value(std::forward<_Args>(__args)...) {}
};

template<class _Vp>
class __hash_iterator {
    __hash_node<_Vp> *__node;
public:
    typedef _Vp value_type;
    typedef _Vp &reference;
    typedef _Vp *pointer;
    typedef ptrdiff_t difference_type;
    typedef forward_iterator_tag iterator_category;

    __hash_iterator() : __node(nullptr) {}
    explicit __hash_iterator(__hash_node<_Vp> *__n) : __node(__n) {}

    _Vp &operator*() const { return __node->__value; }
    _Vp *operator->() const { return &__node->__value; }
    __hash_iterator &operator++() {
        __node = __node->__next;
        return *this;
    }
    __hash_iterator operator++(int) {
        __hash_iterator __old(*this);
        __node = __node->__next;
        return __old;
    }
    __hash_node<_Vp> *__get() const { return __node; }
};

template<class _Vp>
class __hash_const_iterator {
    __hash_node<_Vp> *__node;
public:
    typedef _Vp value_type;
    typedef const _Vp &reference;
    typedef const _Vp *pointer;
    typedef ptrdiff_t difference_type;
    typedef forward_iterator_tag iterator_category;

    __hash_const_iterator() : __node(nullptr) {}
    explicit __hash_const_iterator(__hash_node<_Vp> *__n) : __node(__n) {}
    __hash_const_iterator(const __hash_iterator<_Vp> &__other) : __node(__other.__get()) {}

    const _Vp &operator*() const { return __node->__value; }
    const _Vp *operator->() const { return &__node->__value; }
    __hash_const_iterator &operator++() {
        __node = __node->__next;
        return *this;
    }
    __hash_const_iterator operator++(int) {
        __hash_const_iterator __old(*this);
        __node = __node->__next;
        return __old;
    }
    __hash_node<_Vp> *__get() const { return __node; }
};

template<class _Vp>
bool operator==(const __hash_iterator<_Vp> &__x, const __hash_iterator<_Vp> &__y) { return __x.__get() == __y.__get(); }
template<class _Vp>
bool operator==(const __hash_const_iterator<_Vp> &__x, const __hash_const_iterator<_Vp> &__y) { return __x.__get() == __y.__get(); }
template<class _Vp>
bool operator==(const __hash_iterator<_Vp> &__x, const __hash_const_iterator<_Vp> &__y) { return __x.__get() == __y.__get(); }
template<class _Vp>
bool operator==(const __hash_const_iterator<_Vp> &__x, const __hash_iterator<_Vp> &__y) { return __x.__get() == __y.__get(); }
template<class _Vp>
bool operator!=(const __hash_iterator<_Vp> &__x, const __hash_iterator<_Vp> &__y) { return __x.__get() != __y.__get(); }
template<class _Vp>
bool operator!=(const __hash_const_iterator<_Vp> &__x, const __hash_const_iterator<_Vp> &__y) { return __x.__get() != __y.__get(); }
template<class _Vp>
bool operator!=(const __hash_iterator<_Vp> &__x, const __hash_const_iterator<_Vp> &__y) { return __x.__get() != __y.__get(); }
template<class _Vp>
bool operator!=(const __hash_const_iterator<_Vp> &__x, const __hash_iterator<_Vp> &__y) { return __x.__get() != __y.__get(); }

/* The element at __at, or nothing at the end. */
template<class _Ip> pair<_Ip, _Ip> __hash_range(_Ip __at) {
    _Ip __after = __at;
    if (__at != _Ip())
        ++__after;
    return pair<_Ip, _Ip>(__at, __after);
}

/* [unord.req]/12: each element occurs equally often in two containers with equivalent keys. _Of is as below. */
template<class _Of, class _Cp> bool __hash_same_groups(const _Cp &__x, const _Cp &__y) {
    typedef typename _Cp::const_iterator __iterator;
    if (__x.size() != __y.size())
        return false;
    for (__iterator __at = __x.begin(); __at != __x.end();) {
        pair<__iterator, __iterator> __mine = __x.equal_range(_Of::__key(*__at));
        pair<__iterator, __iterator> __other = __y.equal_range(_Of::__key(*__at));
        for (; __at != __mine.second; ++__at) {
            ptrdiff_t __more = 0;
            for (__iterator __i = __mine.first; __i != __mine.second; ++__i)
                __more += *__i == *__at;
            for (__iterator __i = __other.first; __i != __other.second; ++__i)
                __more -= *__i == *__at;
            if (__more)
                return false;
        }
    }
    return true;
}
template<class _Cp, class _Pred> size_t __hash_erase_if(_Cp &__c, _Pred __pred) {
    size_t __before = __c.size();
    for (typename _Cp::iterator __at = __c.begin(); __at != __c.end();)
        if (__pred(*__at))
            __at = __c.erase(__at);
        else
            ++__at;
    return __before - __c.size();
}

/* _Of::__key(const _Vp &) is the key of an element. */
template<class _Vp, class _Kp, class _Of, class _Hash, class _Equal>
class __hash_table {
public:
    typedef __hash_node<_Vp> __node;

    __hash_table(size_t __n, const _Hash &__h, const _Equal &__e)
        : __first(nullptr), __last(nullptr), __buckets(nullptr), __count(0), __size(0), __hash(__h), __equal(__e) {
        if (__n)
            __rehash(__n);
    }
    __hash_table(const __hash_table &__other)
        : __first(nullptr), __last(nullptr), __buckets(nullptr), __count(0), __size(0), __hash(__other.__hash),
          __equal(__other.__equal) {
        __copy(__other);
    }
    __hash_table(__hash_table &&__other)
        : __first(nullptr), __last(nullptr), __buckets(nullptr), __count(0), __size(0), __hash(__other.__hash),
          __equal(__other.__equal) {
        __take(__other);
    }
    ~__hash_table() {
        __clear();
        delete[] __buckets;
    }
    void __assign(const __hash_table &__other) {
        if (this == &__other)
            return;
        __clear();
        __hash = __other.__hash;
        __equal = __other.__equal;
        __copy(__other);
    }
    void __move(__hash_table &__other) {
        if (this == &__other)
            return;
        __clear();
        delete[] __buckets;
        __buckets = nullptr;
        __count = 0;
        __hash = __other.__hash;
        __equal = __other.__equal;
        __take(__other);
    }

    /* A key of another type needs a hash and an equality that are transparent. */
    template<class _Key> __node *__find_as(const _Key &__key) const {
        return __size ? __find_hashed(__key, __hash(__key)) : nullptr;
    }
    __node *__find(const _Kp &__key) const { return __size ? __find_hashed(__key, __hash(__key)) : nullptr; }

    /* The node of the element that has this key, and whether it is new. The arguments make a new element. */
    template<class... _Args> pair<__node *, bool> __place(const _Kp &__key, _Args &&...__args) {
        size_t __h = __hash(__key);
        __node *__found = __find_hashed(__key, __h);
        if (__found)
            return pair<__node *, bool>(__found, false);
        __grow();
        return pair<__node *, bool>(__append(new __node(__h, std::forward<_Args>(__args)...)), true);
    }
    /* The same for the key of the element that the arguments make. */
    template<class... _Args> pair<__node *, bool> __emplace(_Args &&...__args) {
        __holder __held(new __node(0, std::forward<_Args>(__args)...));
        const _Kp &__key = _Of::__key(__held.__n->__value);
        size_t __h = __held.__n->__hash = __hash(__key);
        __node *__found = __find_hashed(__key, __h);
        if (__found)
            return pair<__node *, bool>(__found, false);
        __grow();
        return pair<__node *, bool>(__append(__held.__release()), true);
    }

    /* The same for a table that can have more elements with one key. */
    template<class... _Args> __node *__emplace_equal(_Args &&...__args) {
        __holder __held(new __node(0, std::forward<_Args>(__args)...));
        const _Kp &__key = _Of::__key(__held.__n->__value);
        size_t __h = __held.__n->__hash = __hash(__key);
        __node *__found = __find_hashed(__key, __h);
        __grow();
        return __append(__held.__release(), __found ? __found : __last);
    }
    /* The first element that has the key of this one, and the node after the last. */
    pair<__node *, __node *> __group(__node *__n) const {
        __node *__from = __n;
        __node *__to = __n;
        while (__from && __from->__previous && __same(__from->__previous, __n))
            __from = __from->__previous;
        while (__to && __same(__to, __n))
            __to = __to->__next;
        return pair<__node *, __node *>(__from, __to);
    }
    static size_t __distance(__node *__from, __node *__to) {
        size_t __n = 0;
        for (; __from != __to; __from = __from->__next)
            ++__n;
        return __n;
    }
    __node *__erase(__node *__from, __node *__to) {
        while (__from != __to)
            __from = __erase(__from);
        return __to;
    }
    size_t __erase_group(__node *__n) {
        pair<__node *, __node *> __all = __group(__n);
        size_t __before = __size;
        __erase(__all.first, __all.second);
        return __before - __size;
    }

    /* Returns the node after the erased one. */
    __node *__erase(__node *__n) {
        __node **__link = &__buckets[__bucket(__n->__hash)];
        while (*__link != __n)
            __link = &(*__link)->__chain;
        *__link = __n->__chain;
        __node *__after = __n->__next;
        if (__n->__previous)
            __n->__previous->__next = __after;
        else
            __first = __after;
        if (__after)
            __after->__previous = __n->__previous;
        else
            __last = __n->__previous;
        delete __n;
        --__size;
        return __after;
    }
    void __clear() {
        __node *__n = __first;
        while (__n) {
            __node *__after = __n->__next;
            delete __n;
            __n = __after;
        }
        for (size_t __i = 0; __i < __count; ++__i)
            __buckets[__i] = nullptr;
        __first = __last = nullptr;
        __size = 0;
    }
    /* At least __n buckets, and enough for the elements. */
    void __rehash(size_t __n) {
        size_t __wanted = 8;
        while (__wanted < __n || __wanted < __size) {
            if (__wanted > size_t(-1) / 2 / sizeof(__node *))
                throw bad_alloc();
            __wanted *= 2;
        }
        if (__wanted == __count)
            return;
        __node **__table = new __node *[__wanted];
        delete[] __buckets;
        __buckets = __table;
        __count = __wanted;
        for (size_t __i = 0; __i < __count; ++__i)
            __buckets[__i] = nullptr;
        for (__node *__n = __first; __n; __n = __n->__next)
            __link(__n);
    }

    __node *__first;
    __node *__last;
    __node **__buckets;
    size_t __count;
    size_t __size;
    _Hash __hash;
    _Equal __equal;

private:
    /* A node that is not in the table yet. */
    struct __holder {
        __node *__n;
        explicit __holder(__node *__p) : __n(__p) {}
        __holder(const __holder &) = delete;
        ~__holder() { delete __n; }
        __node *__release() {
            __node *__p = __n;
            __n = nullptr;
            return __p;
        }
    };

    size_t __bucket(size_t __h) const {
        /* 2**64 divided by the golden ratio, or its low half. */
        size_t __spread = __h * static_cast<size_t>(11400714819323198485ull);
        return (__spread ^ (__spread >> (sizeof(size_t) * 4))) & (__count - 1);
    }
    template<class _Key> __node *__find_hashed(const _Key &__key, size_t __h) const {
        if (!__count)
            return nullptr;
        for (__node *__n = __buckets[__bucket(__h)]; __n; __n = __n->__chain)
            if (__n->__hash == __h && __equal(_Of::__key(__n->__value), __key))
                return __n;
        return nullptr;
    }
    bool __same(__node *__x, __node *__y) const {
        return __x == __y || (__x->__hash == __y->__hash && __equal(_Of::__key(__x->__value), _Of::__key(__y->__value)));
    }
    void __link(__node *__n) {
        size_t __at = __bucket(__n->__hash);
        __n->__chain = __buckets[__at];
        __buckets[__at] = __n;
    }
    void __grow() {
        if (__size >= __count)
            __rehash(2 * __size);
    }
    __node *__append(__node *__n) { return __append(__n, __last); }
    __node *__append(__node *__n, __node *__before) {
        __n->__previous = __before;
        __n->__next = __before ? __before->__next : __first;
        if (__before)
            __before->__next = __n;
        else
            __first = __n;
        if (__n->__next)
            __n->__next->__previous = __n;
        else
            __last = __n;
        __link(__n);
        ++__size;
        return __n;
    }
    void __copy(const __hash_table &__other) {
        if (__other.__size > __count)
            __rehash(__other.__size);
        for (__node *__n = __other.__first; __n; __n = __n->__next)
            __append(new __node(__n->__hash, __n->__value));
    }
    void __take(__hash_table &__other) {
        __first = __other.__first;
        __last = __other.__last;
        __buckets = __other.__buckets;
        __count = __other.__count;
        __size = __other.__size;
        __other.__first = __other.__last = nullptr;
        __other.__buckets = nullptr;
        __other.__count = __other.__size = 0;
    }
};

}
}

#endif
