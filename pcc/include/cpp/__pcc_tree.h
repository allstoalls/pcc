/* The red-black tree that map, multimap, set and multiset share ([associative.reqmts]).
 *
 * Each element has a node of its own, so an iterator stays valid until its
 * element is erased. The tree object holds one more node, the end: its left
 * child is the root. The end is thus the parent of the root and follows the
 * greatest element, and the functions below need no case of their own for it.
 */
#ifndef _PCC_CXX_TREE
#define _PCC_CXX_TREE

#pragma GCC system_header

#include <__pcc_allocator.h>
#include <__pcc_iterator.h>
#include <cstddef>
#include <functional>
#include <initializer_list>
#include <type_traits>
#include <utility>

namespace std {
/* The layout is not that of another standard library. */
inline namespace __pcc {

struct __tree_links {
    __tree_links *__parent;
    __tree_links *__left;
    __tree_links *__right;
    bool __red;
};

template<class _Vp>
struct __tree_node : __tree_links {
    _Vp __value;

    template<class... _Args>
    explicit __tree_node(_Args &&...__args) : __value(std::forward<_Args>(__args)...) {}
};

/* The functions that depend on no element type. A template, so that each unit can define them. */
template<class _Links>
struct __tree_shape {
    static _Links *__least(_Links *__n) {
        while (__n->__left)
            __n = __n->__left;
        return __n;
    }
    static _Links *__next(_Links *__n) {
        if (__n->__right)
            return __least(__n->__right);
        while (__n != __n->__parent->__left)
            __n = __n->__parent;
        return __n->__parent;
    }
    static _Links *__previous(_Links *__n) {
        if (__n->__left) {
            __n = __n->__left;
            while (__n->__right)
                __n = __n->__right;
            return __n;
        }
        while (__n == __n->__parent->__left)
            __n = __n->__parent;
        return __n->__parent;
    }
    /* Put __n, which can be null, in the place of __old. */
    static void __replace(_Links *__old, _Links *__n) {
        if (__old == __old->__parent->__left)
            __old->__parent->__left = __n;
        else
            __old->__parent->__right = __n;
        if (__n)
            __n->__parent = __old->__parent;
    }
    /* The right child of __n becomes its parent. */
    static void __rotate_left(_Links *__n) {
        _Links *__up = __n->__right;
        __n->__right = __up->__left;
        if (__up->__left)
            __up->__left->__parent = __n;
        __replace(__n, __up);
        __up->__left = __n;
        __n->__parent = __up;
    }
    static void __rotate_right(_Links *__n) {
        _Links *__up = __n->__left;
        __n->__left = __up->__right;
        if (__up->__right)
            __up->__right->__parent = __n;
        __replace(__n, __up);
        __up->__right = __n;
        __n->__parent = __up;
    }
    /* Restore the colors after the red leaf __n was added. The end is black. */
    static void __inserted(_Links *__n, _Links *__end) {
        while (__n->__parent->__red) {
            _Links *__up = __n->__parent;
            _Links *__top = __up->__parent;
            bool __left = __up == __top->__left;
            _Links *__other = __left ? __top->__right : __top->__left;
            if (__other && __other->__red) {
                __up->__red = __other->__red = false;
                __top->__red = true;
                __n = __top;
                continue;
            }
            if (__left) {
                if (__n == __up->__right) {
                    __rotate_left(__up);
                    __up = __n;
                }
                __rotate_right(__top);
            } else {
                if (__n == __up->__left) {
                    __rotate_right(__up);
                    __up = __n;
                }
                __rotate_left(__top);
            }
            __up->__red = false;
            __top->__red = true;
            break;
        }
        __end->__left->__red = false;
    }
    /* Take __n out of the tree. */
    static void __remove(_Links *__n, _Links *__end) {
        _Links *__child, *__up;
        bool __red = __n->__red;
        if (!__n->__left || !__n->__right) {
            __child = __n->__left ? __n->__left : __n->__right;
            __up = __n->__parent;
            __replace(__n, __child);
        } else {
            _Links *__after = __least(__n->__right);
            __red = __after->__red;
            __child = __after->__right;
            __up = __after->__parent;
            if (__up == __n) {
                __up = __after;
            } else {
                __replace(__after, __child);
                __after->__right = __n->__right;
                __after->__right->__parent = __after;
            }
            __replace(__n, __after);
            __after->__left = __n->__left;
            __after->__left->__parent = __after;
            __after->__red = __n->__red;
        }
        if (!__red)
            __removed(__child, __up, __end);
    }

private:
    /* The paths through __n, a child of __up that can be null, have one black node too few. */
    static void __removed(_Links *__n, _Links *__up, _Links *__end) {
        while (__up != __end && (!__n || !__n->__red)) {
            bool __left = __n == __up->__left;
            _Links *__other = __left ? __up->__right : __up->__left;
            if (__other->__red) {
                __other->__red = false;
                __up->__red = true;
                if (__left)
                    __rotate_left(__up);
                else
                    __rotate_right(__up);
                __other = __left ? __up->__right : __up->__left;
            }
            _Links *__near = __left ? __other->__left : __other->__right;
            _Links *__far = __left ? __other->__right : __other->__left;
            if ((!__near || !__near->__red) && (!__far || !__far->__red)) {
                __other->__red = true;
                __n = __up;
                __up = __n->__parent;
                continue;
            }
            if (!__far || !__far->__red) {
                __near->__red = false;
                __other->__red = true;
                if (__left)
                    __rotate_right(__other);
                else
                    __rotate_left(__other);
                __far = __other;
                __other = __near;
            }
            __other->__red = __up->__red;
            __up->__red = false;
            __far->__red = false;
            if (__left)
                __rotate_left(__up);
            else
                __rotate_right(__up);
            return;
        }
        if (__n)
            __n->__red = false;
    }
};

template<class _Vp>
class __tree_iterator {
    __tree_links *__at;
public:
    typedef _Vp value_type;
    typedef _Vp &reference;
    typedef _Vp *pointer;
    typedef ptrdiff_t difference_type;
    typedef bidirectional_iterator_tag iterator_category;

    __tree_iterator() : __at(nullptr) {}
    explicit __tree_iterator(__tree_links *__n) : __at(__n) {}

    _Vp &operator*() const { return static_cast<__tree_node<_Vp> *>(__at)->__value; }
    _Vp *operator->() const { return &static_cast<__tree_node<_Vp> *>(__at)->__value; }
    __tree_iterator &operator++() {
        __at = __tree_shape<__tree_links>::__next(__at);
        return *this;
    }
    __tree_iterator operator++(int) {
        __tree_iterator __old(*this);
        __at = __tree_shape<__tree_links>::__next(__at);
        return __old;
    }
    __tree_iterator &operator--() {
        __at = __tree_shape<__tree_links>::__previous(__at);
        return *this;
    }
    __tree_iterator operator--(int) {
        __tree_iterator __old(*this);
        __at = __tree_shape<__tree_links>::__previous(__at);
        return __old;
    }
    __tree_links *__get() const { return __at; }
};

template<class _Vp>
class __tree_const_iterator {
    __tree_links *__at;
public:
    typedef _Vp value_type;
    typedef const _Vp &reference;
    typedef const _Vp *pointer;
    typedef ptrdiff_t difference_type;
    typedef bidirectional_iterator_tag iterator_category;

    __tree_const_iterator() : __at(nullptr) {}
    explicit __tree_const_iterator(__tree_links *__n) : __at(__n) {}
    __tree_const_iterator(const __tree_iterator<_Vp> &__other) : __at(__other.__get()) {}

    const _Vp &operator*() const { return static_cast<const __tree_node<_Vp> *>(__at)->__value; }
    const _Vp *operator->() const { return &static_cast<const __tree_node<_Vp> *>(__at)->__value; }
    __tree_const_iterator &operator++() {
        __at = __tree_shape<__tree_links>::__next(__at);
        return *this;
    }
    __tree_const_iterator operator++(int) {
        __tree_const_iterator __old(*this);
        __at = __tree_shape<__tree_links>::__next(__at);
        return __old;
    }
    __tree_const_iterator &operator--() {
        __at = __tree_shape<__tree_links>::__previous(__at);
        return *this;
    }
    __tree_const_iterator operator--(int) {
        __tree_const_iterator __old(*this);
        __at = __tree_shape<__tree_links>::__previous(__at);
        return __old;
    }
    __tree_links *__get() const { return __at; }
};

template<class _Vp>
bool operator==(const __tree_iterator<_Vp> &__x, const __tree_iterator<_Vp> &__y) { return __x.__get() == __y.__get(); }
template<class _Vp>
bool operator==(const __tree_const_iterator<_Vp> &__x, const __tree_const_iterator<_Vp> &__y) { return __x.__get() == __y.__get(); }
template<class _Vp>
bool operator==(const __tree_iterator<_Vp> &__x, const __tree_const_iterator<_Vp> &__y) { return __x.__get() == __y.__get(); }
template<class _Vp>
bool operator==(const __tree_const_iterator<_Vp> &__x, const __tree_iterator<_Vp> &__y) { return __x.__get() == __y.__get(); }
template<class _Vp>
bool operator!=(const __tree_iterator<_Vp> &__x, const __tree_iterator<_Vp> &__y) { return __x.__get() != __y.__get(); }
template<class _Vp>
bool operator!=(const __tree_const_iterator<_Vp> &__x, const __tree_const_iterator<_Vp> &__y) { return __x.__get() != __y.__get(); }
template<class _Vp>
bool operator!=(const __tree_iterator<_Vp> &__x, const __tree_const_iterator<_Vp> &__y) { return __x.__get() != __y.__get(); }
template<class _Vp>
bool operator!=(const __tree_const_iterator<_Vp> &__x, const __tree_iterator<_Vp> &__y) { return __x.__get() != __y.__get(); }

template<class _Ip>
bool __same_elements(_Ip __x, _Ip __end, _Ip __y) {
    for (; __x != __end; ++__x, ++__y)
        if (!(*__x == *__y))
            return false;
    return true;
}
template<class _Ip>
bool __elements_before(_Ip __x, _Ip __x_end, _Ip __y, _Ip __y_end) {
    for (; __x != __x_end && __y != __y_end; ++__x, ++__y) {
        if (*__x < *__y)
            return true;
        if (*__y < *__x)
            return false;
    }
    return __x == __x_end && __y != __y_end;
}

/* _Of::__key(const _Vp &) is the key of an element. */
template<class _Vp, class _Kp, class _Of, class _Compare>
class __search_tree {
    typedef __tree_shape<__tree_links> __shape;
    typedef __tree_node<_Vp> __node;

public:
    /* Where a new element goes, or the element with an equivalent key. */
    struct __place {
        __tree_links *__at;
        bool __left;
        bool __free;
    };

    explicit __search_tree(const _Compare &__c) : __compare(__c), __size(0) { __reset(); }
    __search_tree(const __search_tree &__other) : __search_tree(__other.__compare) { __copy(__other); }
    __search_tree(__search_tree &&__other) : __compare(__other.__compare), __size(0) {
        __reset();
        __take(__other);
    }
    ~__search_tree() { __destroy(__end.__left); }

    void __assign(const __search_tree &__other) {
        if (this == &__other)
            return;
        __clear();
        __compare = __other.__compare;
        __copy(__other);
    }
    void __move(__search_tree &__other) {
        if (this == &__other)
            return;
        __clear();
        __compare = __other.__compare;
        __take(__other);
    }
    void __swap(__search_tree &__other) {
        __search_tree __old(static_cast<__search_tree &&>(__other));
        __other.__move(*this);
        __move(__old);
    }
    void __clear() {
        __destroy(__end.__left);
        __reset();
    }

    __tree_links *__past() const { return const_cast<__tree_links *>(&__end); }

    template<class _Key> __tree_links *__lower(const _Key &__key) const {
        __tree_links *__found = __past();
        for (__tree_links *__n = __found->__left; __n;)
            if (__compare(__key_of(__n), __key)) {
                __n = __n->__right;
            } else {
                __found = __n;
                __n = __n->__left;
            }
        return __found;
    }
    template<class _Key> __tree_links *__upper(const _Key &__key) const {
        __tree_links *__found = __past();
        for (__tree_links *__n = __found->__left; __n;)
            if (__compare(__key, __key_of(__n))) {
                __found = __n;
                __n = __n->__left;
            } else {
                __n = __n->__right;
            }
        return __found;
    }
    template<class _Key> __tree_links *__find(const _Key &__key) const {
        __tree_links *__n = __lower(__key);
        return __n == __past() || __compare(__key, __key_of(__n)) ? __past() : __n;
    }
    template<class _Key> size_t __count(const _Key &__key) const {
        size_t __n = 0;
        for (__tree_links *__at = __lower(__key), *__to = __upper(__key); __at != __to; __at = __shape::__next(__at))
            ++__n;
        return __n;
    }

    /* The place in front of the element __n. */
    __place __before(__tree_links *__n) const {
        if (!__n->__left)
            return __place{__n, true, true};
        return __place{__shape::__previous(__n), false, true};
    }
    __place __unique(const _Kp &__key) const {
        __tree_links *__n = __lower(__key);
        if (__n != __past() && !__compare(__key, __key_of(__n)))
            return __place{__n, false, false};
        return __before(__n);
    }
    /* __hint can save the search. */
    __place __unique_near(__tree_links *__hint, const _Kp &__key) const {
        if ((__hint == __past() || __compare(__key, __key_of(__hint)))
            && (__hint == __first || __compare(__key_of(__shape::__previous(__hint)), __key)))
            return __before(__hint);
        return __unique(__key);
    }
    /* After the elements with an equivalent key. */
    __place __last(const _Kp &__key) const { return __before(__upper(__key)); }
    /* As close as possible to the front of __hint. */
    __place __near(__tree_links *__hint, const _Kp &__key) const {
        if (__hint != __past() && __compare(__key_of(__hint), __key))
            return __before(__lower(__key));
        if (__hint != __first && __compare(__key, __key_of(__shape::__previous(__hint))))
            return __last(__key);
        return __before(__hint);
    }

    __tree_links *__attach(const __place &__where, __node *__n) {
        __n->__parent = __where.__at;
        __n->__left = __n->__right = nullptr;
        __n->__red = true;
        if (__where.__left) {
            __where.__at->__left = __n;
            if (__where.__at == __first)
                __first = __n;
        } else {
            __where.__at->__right = __n;
        }
        ++__size;
        __shape::__inserted(__n, &__end);
        return __n;
    }
    template<class... _Args> __tree_links *__insert(const __place &__where, _Args &&...__args) {
        return __where.__free ? __attach(__where, new __node(std::forward<_Args>(__args)...)) : __where.__at;
    }
    /* The key is known only when the element exists. */
    template<class... _Args> pair<__tree_links *, bool> __emplace_unique(__tree_links *__hint, _Args &&...__args) {
        __holder __held(new __node(std::forward<_Args>(__args)...));
        __place __where = __unique_near(__hint, _Of::__key(__held.__n->__value));
        if (!__where.__free)
            return pair<__tree_links *, bool>(__where.__at, false);
        return pair<__tree_links *, bool>(__attach(__where, __held.__release()), true);
    }
    template<class... _Args> __tree_links *__emplace_last(_Args &&...__args) {
        __holder __held(new __node(std::forward<_Args>(__args)...));
        __place __where = __last(_Of::__key(__held.__n->__value));
        return __attach(__where, __held.__release());
    }
    template<class... _Args> __tree_links *__emplace_near(__tree_links *__hint, _Args &&...__args) {
        __holder __held(new __node(std::forward<_Args>(__args)...));
        __place __where = __near(__hint, _Of::__key(__held.__n->__value));
        return __attach(__where, __held.__release());
    }

    /* Returns the node after the erased one. */
    __tree_links *__erase(__tree_links *__n) {
        __tree_links *__after = __shape::__next(__n);
        if (__n == __first)
            __first = __after;
        __shape::__remove(__n, &__end);
        delete static_cast<__node *>(__n);
        --__size;
        return __after;
    }
    __tree_links *__erase(__tree_links *__from, __tree_links *__to) {
        while (__from != __to)
            __from = __erase(__from);
        return __to;
    }
    size_t __erase_key(const _Kp &__key) {
        size_t __old = __size;
        __tree_links *__from = __lower(__key);
        __erase(__from, __upper(__key));
        return __old - __size;
    }

    _Compare __compare;
    size_t __size;
    __tree_links *__first;

private:
    struct __holder {
        __node *__n;
        explicit __holder(__node *__m) : __n(__m) {}
        ~__holder() { delete __n; }
        __node *__release() {
            __node *__m = __n;
            __n = nullptr;
            return __m;
        }
    };

    static const _Kp &__key_of(const __tree_links *__n) {
        return _Of::__key(static_cast<const __node *>(__n)->__value);
    }
    void __reset() {
        __end.__parent = __end.__left = __end.__right = nullptr;
        __end.__red = false;
        __first = &__end;
        __size = 0;
    }
    static void __destroy(__tree_links *__n) {
        while (__n) {
            __destroy(__n->__right);
            __tree_links *__left = __n->__left;
            delete static_cast<__node *>(__n);
            __n = __left;
        }
    }
    void __copy(const __search_tree &__other) {
        for (__tree_links *__n = __other.__first; __n != __other.__past(); __n = __shape::__next(__n))
            __attach(__before(&__end), new __node(static_cast<const __node *>(__n)->__value));
    }
    void __take(__search_tree &__other) {
        if (!__other.__size)
            return;
        __end.__left = __other.__end.__left;
        __end.__left->__parent = &__end;
        __first = __other.__first;
        __size = __other.__size;
        __other.__reset();
    }

    __tree_links __end;
};

}
}

#endif
