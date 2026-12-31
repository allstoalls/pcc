// The iterators and range access functions of namespace std, which <iterator>
// and the containers provide; N4659 [iterator.synopsis], [iterator.range].
#ifndef _PCC_CXX_ITERATORS
#define _PCC_CXX_ITERATORS

#pragma GCC system_header

#include <__pcc_addressof.h>
#include <cstddef>
#include <initializer_list>
#include <type_traits>
#include <utility>

namespace std {

// [std.iterator.tags]
struct input_iterator_tag {};
struct output_iterator_tag {};
struct forward_iterator_tag : public input_iterator_tag {};
struct bidirectional_iterator_tag : public forward_iterator_tag {};
struct random_access_iterator_tag : public bidirectional_iterator_tag {};

// [iterator.traits]: empty for a type without the five member types.
template<class Iterator, class = void> struct __iterator_traits {};
template<class Iterator>
struct __iterator_traits<Iterator, void_t<typename Iterator::difference_type, typename Iterator::value_type,
                                          typename Iterator::pointer, typename Iterator::reference,
                                          typename Iterator::iterator_category> > {
    typedef typename Iterator::difference_type difference_type;
    typedef typename Iterator::value_type value_type;
    typedef typename Iterator::pointer pointer;
    typedef typename Iterator::reference reference;
    typedef typename Iterator::iterator_category iterator_category;
};
template<class Iterator> struct iterator_traits : public __iterator_traits<Iterator> {};
template<class T> struct iterator_traits<T *> {
    typedef ptrdiff_t difference_type;
    typedef T value_type;
    typedef T *pointer;
    typedef T &reference;
    typedef random_access_iterator_tag iterator_category;
};

// [associative.general]/16: the key and the mapped type of the pairs that an iterator gives.
template<class _Iter> using __pcc_iter_key = remove_const_t<typename iterator_traits<_Iter>::value_type::first_type>;
template<class _Iter> using __pcc_iter_mapped = typename iterator_traits<_Iter>::value_type::second_type;
template<class T> struct iterator_traits<const T *> {
    typedef ptrdiff_t difference_type;
    typedef T value_type;
    typedef const T *pointer;
    typedef const T &reference;
    typedef random_access_iterator_tag iterator_category;
};

// [depr.iterator.basic]
template<class Category, class T, class Distance = ptrdiff_t, class Pointer = T *, class Reference = T &>
struct iterator {
    typedef Category iterator_category;
    typedef T value_type;
    typedef Distance difference_type;
    typedef Pointer pointer;
    typedef Reference reference;
};

// [iterator.operations]
template<class Iterator, class Distance>
constexpr void advance(Iterator &__i, Distance __n) {
    typename iterator_traits<Iterator>::difference_type __steps = __n;
    if constexpr (is_base_of<random_access_iterator_tag, typename iterator_traits<Iterator>::iterator_category>::value) {
        __i += __steps;
    } else {
        for (; __steps > 0; --__steps) ++__i;
        if constexpr (is_base_of<bidirectional_iterator_tag, typename iterator_traits<Iterator>::iterator_category>::value)
            for (; __steps < 0; ++__steps) --__i;
    }
}
template<class Iterator>
constexpr typename iterator_traits<Iterator>::difference_type distance(Iterator __first, Iterator __last) {
    if constexpr (is_base_of<random_access_iterator_tag, typename iterator_traits<Iterator>::iterator_category>::value) {
        return __last - __first;
    } else {
        typename iterator_traits<Iterator>::difference_type __n = 0;
        for (; __first != __last; ++__first) ++__n;
        return __n;
    }
}

template<class Iterator>
constexpr Iterator next(Iterator __i, typename iterator_traits<Iterator>::difference_type __n = 1) {
    std::advance(__i, __n);
    return __i;
}
template<class Iterator>
constexpr Iterator prev(Iterator __i, typename iterator_traits<Iterator>::difference_type __n = 1) {
    std::advance(__i, -__n);
    return __i;
}

// [reverse.iterators]
template<class Iterator> class reverse_iterator {
public:
    typedef Iterator iterator_type;
    typedef typename iterator_traits<Iterator>::iterator_category iterator_category;
    typedef typename iterator_traits<Iterator>::value_type value_type;
    typedef typename iterator_traits<Iterator>::difference_type difference_type;
    typedef typename iterator_traits<Iterator>::pointer pointer;
    typedef typename iterator_traits<Iterator>::reference reference;

    constexpr reverse_iterator() : current() {}
    constexpr explicit reverse_iterator(Iterator __i) : current(__i) {}
    template<class Other> constexpr reverse_iterator(const reverse_iterator<Other> &__other) : current(__other.base()) {}

    constexpr Iterator base() const { return current; }
    constexpr reference operator*() const {
        Iterator __i = current;
        return *--__i;
    }
    constexpr pointer operator->() const { return std::addressof(operator*()); }
    constexpr reverse_iterator &operator++() { --current; return *this; }
    constexpr reverse_iterator operator++(int) { reverse_iterator __old = *this; --current; return __old; }
    constexpr reverse_iterator &operator--() { ++current; return *this; }
    constexpr reverse_iterator operator--(int) { reverse_iterator __old = *this; ++current; return __old; }
    constexpr reverse_iterator operator+(difference_type __n) const { return reverse_iterator(current - __n); }
    constexpr reverse_iterator operator-(difference_type __n) const { return reverse_iterator(current + __n); }
    constexpr reverse_iterator &operator+=(difference_type __n) { current -= __n; return *this; }
    constexpr reverse_iterator &operator-=(difference_type __n) { current += __n; return *this; }
    constexpr reference operator[](difference_type __n) const { return current[-__n - 1]; }

protected:
    Iterator current;
};
template<class A, class B>
constexpr bool operator==(const reverse_iterator<A> &__a, const reverse_iterator<B> &__b) { return __a.base() == __b.base(); }
template<class A, class B>
constexpr bool operator!=(const reverse_iterator<A> &__a, const reverse_iterator<B> &__b) { return __a.base() != __b.base(); }
template<class A, class B>
constexpr bool operator<(const reverse_iterator<A> &__a, const reverse_iterator<B> &__b) { return __a.base() > __b.base(); }
template<class A, class B>
constexpr bool operator<=(const reverse_iterator<A> &__a, const reverse_iterator<B> &__b) { return __a.base() >= __b.base(); }
template<class A, class B>
constexpr bool operator>(const reverse_iterator<A> &__a, const reverse_iterator<B> &__b) { return __a.base() < __b.base(); }
template<class A, class B>
constexpr bool operator>=(const reverse_iterator<A> &__a, const reverse_iterator<B> &__b) { return __a.base() <= __b.base(); }
template<class A, class B>
constexpr auto operator-(const reverse_iterator<A> &__a, const reverse_iterator<B> &__b) -> decltype(__b.base() - __a.base()) {
    return __b.base() - __a.base();
}
template<class Iterator>
constexpr reverse_iterator<Iterator> operator+(typename reverse_iterator<Iterator>::difference_type __n,
                                               const reverse_iterator<Iterator> &__i) {
    return reverse_iterator<Iterator>(__i.base() - __n);
}
template<class Iterator>
constexpr reverse_iterator<Iterator> make_reverse_iterator(Iterator __i) { return reverse_iterator<Iterator>(__i); }

// [insert.iterators]
template<class Container> class back_insert_iterator {
public:
    typedef output_iterator_tag iterator_category;
    typedef void value_type;
    typedef void difference_type;
    typedef void pointer;
    typedef void reference;
    typedef Container container_type;
    explicit back_insert_iterator(Container &__c) : container(std::addressof(__c)) {}
    back_insert_iterator &operator=(const typename Container::value_type &__v) { container->push_back(__v); return *this; }
    back_insert_iterator &operator=(typename Container::value_type &&__v) {
        container->push_back(std::move(__v));
        return *this;
    }
    back_insert_iterator &operator*() { return *this; }
    back_insert_iterator &operator++() { return *this; }
    back_insert_iterator operator++(int) { return *this; }

protected:
    Container *container;
};
template<class Container>
back_insert_iterator<Container> back_inserter(Container &__c) { return back_insert_iterator<Container>(__c); }

template<class Container> class front_insert_iterator {
public:
    typedef output_iterator_tag iterator_category;
    typedef void value_type;
    typedef void difference_type;
    typedef void pointer;
    typedef void reference;
    typedef Container container_type;
    explicit front_insert_iterator(Container &__c) : container(std::addressof(__c)) {}
    front_insert_iterator &operator=(const typename Container::value_type &__v) { container->push_front(__v); return *this; }
    front_insert_iterator &operator=(typename Container::value_type &&__v) {
        container->push_front(std::move(__v));
        return *this;
    }
    front_insert_iterator &operator*() { return *this; }
    front_insert_iterator &operator++() { return *this; }
    front_insert_iterator operator++(int) { return *this; }

protected:
    Container *container;
};
template<class Container>
front_insert_iterator<Container> front_inserter(Container &__c) { return front_insert_iterator<Container>(__c); }

template<class Container> class insert_iterator {
public:
    typedef output_iterator_tag iterator_category;
    typedef void value_type;
    typedef void difference_type;
    typedef void pointer;
    typedef void reference;
    typedef Container container_type;
    insert_iterator(Container &__c, typename Container::iterator __i) : container(std::addressof(__c)), iter(__i) {}
    insert_iterator &operator=(const typename Container::value_type &__v) {
        iter = container->insert(iter, __v);
        ++iter;
        return *this;
    }
    insert_iterator &operator=(typename Container::value_type &&__v) {
        iter = container->insert(iter, std::move(__v));
        ++iter;
        return *this;
    }
    insert_iterator &operator*() { return *this; }
    insert_iterator &operator++() { return *this; }
    insert_iterator &operator++(int) { return *this; }

protected:
    Container *container;
    typename Container::iterator iter;
};
template<class Container>
insert_iterator<Container> inserter(Container &__c, typename Container::iterator __i) {
    return insert_iterator<Container>(__c, __i);
}

// [move.iterators]
template<class Iterator> class move_iterator {
public:
    typedef Iterator iterator_type;
    typedef typename iterator_traits<Iterator>::iterator_category iterator_category;
    typedef typename iterator_traits<Iterator>::value_type value_type;
    typedef typename iterator_traits<Iterator>::difference_type difference_type;
    typedef Iterator pointer;
    typedef typename remove_reference<typename iterator_traits<Iterator>::reference>::type &&reference;

    constexpr move_iterator() : __current() {}
    constexpr explicit move_iterator(Iterator __i) : __current(__i) {}
    constexpr Iterator base() const { return __current; }
    constexpr reference operator*() const { return static_cast<reference>(*__current); }
    constexpr pointer operator->() const { return __current; }
    constexpr move_iterator &operator++() { ++__current; return *this; }
    constexpr move_iterator operator++(int) { move_iterator __old = *this; ++__current; return __old; }
    constexpr move_iterator &operator--() { --__current; return *this; }
    constexpr move_iterator operator--(int) { move_iterator __old = *this; --__current; return __old; }
    constexpr move_iterator operator+(difference_type __n) const { return move_iterator(__current + __n); }
    constexpr move_iterator operator-(difference_type __n) const { return move_iterator(__current - __n); }
    constexpr move_iterator &operator+=(difference_type __n) { __current += __n; return *this; }
    constexpr move_iterator &operator-=(difference_type __n) { __current -= __n; return *this; }
    constexpr reference operator[](difference_type __n) const { return std::move(__current[__n]); }

private:
    Iterator __current;
};
template<class A, class B>
constexpr bool operator==(const move_iterator<A> &__a, const move_iterator<B> &__b) { return __a.base() == __b.base(); }
template<class A, class B>
constexpr bool operator!=(const move_iterator<A> &__a, const move_iterator<B> &__b) { return __a.base() != __b.base(); }
template<class A, class B>
constexpr auto operator-(const move_iterator<A> &__a, const move_iterator<B> &__b) -> decltype(__a.base() - __b.base()) {
    return __a.base() - __b.base();
}
template<class Iterator>
constexpr move_iterator<Iterator> make_move_iterator(Iterator __i) { return move_iterator<Iterator>(__i); }

// [iterator.range]
template<class C> constexpr auto begin(C &__c) -> decltype(__c.begin()) { return __c.begin(); }
template<class C> constexpr auto begin(const C &__c) -> decltype(__c.begin()) { return __c.begin(); }
template<class C> constexpr auto end(C &__c) -> decltype(__c.end()) { return __c.end(); }
template<class C> constexpr auto end(const C &__c) -> decltype(__c.end()) { return __c.end(); }
template<class T, size_t N> constexpr T *begin(T (&__a)[N]) noexcept { return __a; }
template<class T, size_t N> constexpr T *end(T (&__a)[N]) noexcept { return __a + N; }
template<class C> constexpr auto cbegin(const C &__c) -> decltype(std::begin(__c)) { return std::begin(__c); }
template<class C> constexpr auto cend(const C &__c) -> decltype(std::end(__c)) { return std::end(__c); }
template<class C> constexpr auto rbegin(C &__c) -> decltype(__c.rbegin()) { return __c.rbegin(); }
template<class C> constexpr auto rbegin(const C &__c) -> decltype(__c.rbegin()) { return __c.rbegin(); }
template<class C> constexpr auto rend(C &__c) -> decltype(__c.rend()) { return __c.rend(); }
template<class C> constexpr auto rend(const C &__c) -> decltype(__c.rend()) { return __c.rend(); }
template<class T, size_t N> constexpr reverse_iterator<T *> rbegin(T (&__a)[N]) { return reverse_iterator<T *>(__a + N); }
template<class T, size_t N> constexpr reverse_iterator<T *> rend(T (&__a)[N]) { return reverse_iterator<T *>(__a); }
template<class T> constexpr reverse_iterator<const T *> rbegin(initializer_list<T> __l) {
    return reverse_iterator<const T *>(__l.end());
}
template<class T> constexpr reverse_iterator<const T *> rend(initializer_list<T> __l) {
    return reverse_iterator<const T *>(__l.begin());
}
template<class C> constexpr auto crbegin(const C &__c) -> decltype(std::rbegin(__c)) { return std::rbegin(__c); }
template<class C> constexpr auto crend(const C &__c) -> decltype(std::rend(__c)) { return std::rend(__c); }

// [iterator.container]
template<class C> constexpr auto size(const C &__c) -> decltype(__c.size()) { return __c.size(); }
template<class T, size_t N> constexpr size_t size(const T (&)[N]) noexcept { return N; }
template<class C> constexpr auto empty(const C &__c) -> decltype(__c.empty()) { return __c.empty(); }
template<class T, size_t N> constexpr bool empty(const T (&)[N]) noexcept { return false; }
template<class C> constexpr auto data(C &__c) -> decltype(__c.data()) { return __c.data(); }
template<class C> constexpr auto data(const C &__c) -> decltype(__c.data()) { return __c.data(); }
template<class T, size_t N> constexpr T *data(T (&__a)[N]) noexcept { return __a; }
template<class T> constexpr bool empty(initializer_list<T> __l) noexcept { return __l.size() == 0; }
template<class T> constexpr const T *data(initializer_list<T> __l) noexcept { return __l.begin(); }
#if __cplusplus >= 202002L
template<class C> constexpr auto ssize(const C &__c)
    -> common_type_t<ptrdiff_t, make_signed_t<decltype(__c.size())>> {
    return static_cast<common_type_t<ptrdiff_t, make_signed_t<decltype(__c.size())>>>(__c.size());
}
template<class T, ptrdiff_t N> constexpr ptrdiff_t ssize(const T (&)[N]) noexcept { return N; }
#endif
}
#endif
