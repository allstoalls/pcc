// The algorithms that <string>, <vector> and <memory> show too. Many programs
// name them after one of those headers alone.
#ifndef _PCC_CXX_ALGORITHM_BASE
#define _PCC_CXX_ALGORITHM_BASE

#pragma GCC system_header

#include <__pcc_constexpr20.h>
#include <__pcc_iterator.h>
#include <type_traits>
#include <utility>

namespace std {

// The operators that the overloads without a function object use.
struct __pcc_less {
    template<class A, class B> constexpr bool operator()(A &&__a, B &&__b) const {
        return static_cast<bool>(std::forward<A>(__a) < std::forward<B>(__b));
    }
};
struct __pcc_equal {
    template<class A, class B> constexpr bool operator()(A &&__a, B &&__b) const {
        return static_cast<bool>(std::forward<A>(__a) == std::forward<B>(__b));
    }
};

template<class It> using __pcc_value_t = typename iterator_traits<It>::value_type;
template<class It> using __pcc_difference_t = typename iterator_traits<It>::difference_type;
template<class It, class Tag>
inline constexpr bool __pcc_has_category = is_base_of<Tag, typename iterator_traits<It>::iterator_category>::value;

// [alg.min.max]
template<class T> constexpr const T &min(const T &__a, const T &__b) {
    if (__b < __a) return __b;
    return __a;
}
template<class T, class Compare> constexpr const T &min(const T &__a, const T &__b, Compare __comp) {
    if (__comp(__b, __a)) return __b;
    return __a;
}
template<class T> constexpr const T &max(const T &__a, const T &__b) {
    if (__a < __b) return __b;
    return __a;
}
template<class T, class Compare> constexpr const T &max(const T &__a, const T &__b, Compare __comp) {
    if (__comp(__a, __b)) return __b;
    return __a;
}

// [alg.equal]
template<class A, class B, class Predicate>
_PCC_CONSTEXPR20 bool equal(A __first1, A __last1, B __first2, Predicate __pred) {
    for (; __first1 != __last1; ++__first1, (void)++__first2)
        if (!__pred(*__first1, *__first2)) return false;
    return true;
}
template<class A, class B> _PCC_CONSTEXPR20 bool equal(A __first1, A __last1, B __first2) {
    return std::equal(__first1, __last1, __first2, __pcc_equal());
}
template<class A, class B, class Predicate>
_PCC_CONSTEXPR20 bool equal(A __first1, A __last1, B __first2, B __last2, Predicate __pred) {
    if constexpr (__pcc_has_category<A, random_access_iterator_tag> && __pcc_has_category<B, random_access_iterator_tag>)
        if (__last1 - __first1 != __last2 - __first2) return false;
    for (; __first1 != __last1 && __first2 != __last2; ++__first1, (void)++__first2)
        if (!__pred(*__first1, *__first2)) return false;
    return __first1 == __last1 && __first2 == __last2;
}
template<class A, class B> _PCC_CONSTEXPR20 bool equal(A __first1, A __last1, B __first2, B __last2) {
    return std::equal(__first1, __last1, __first2, __last2, __pcc_equal());
}

// [alg.copy], [alg.move]
template<class In, class Out> _PCC_CONSTEXPR20 Out copy(In __first, In __last, Out __result) {
    for (; __first != __last; ++__first, (void)++__result) *__result = *__first;
    return __result;
}
template<class In, class Size, class Out> _PCC_CONSTEXPR20 Out copy_n(In __first, Size __n, Out __result) {
    // An input iterator is not moved past the last element that is read.
    if (__n > 0) {
        *__result = *__first;
        ++__result;
        for (--__n; __n > 0; --__n) {
            ++__first;
            *__result = *__first;
            ++__result;
        }
    }
    return __result;
}
template<class In, class Out> _PCC_CONSTEXPR20 Out copy_backward(In __first, In __last, Out __result) {
    while (__first != __last) *--__result = *--__last;
    return __result;
}
template<class In, class Out> _PCC_CONSTEXPR20 Out move(In __first, In __last, Out __result) {
    for (; __first != __last; ++__first, (void)++__result) *__result = std::move(*__first);
    return __result;
}
template<class In, class Out> _PCC_CONSTEXPR20 Out move_backward(In __first, In __last, Out __result) {
    while (__first != __last) *--__result = std::move(*--__last);
    return __result;
}

// [alg.swap]
template<class A, class B> _PCC_CONSTEXPR20 void iter_swap(A __a, B __b) {
    using std::swap;
    swap(*__a, *__b);
}
template<class A, class B> _PCC_CONSTEXPR20 B swap_ranges(A __first1, A __last1, B __first2) {
    for (; __first1 != __last1; ++__first1, (void)++__first2) std::iter_swap(__first1, __first2);
    return __first2;
}

// [alg.fill]
template<class It, class T> _PCC_CONSTEXPR20 void fill(It __first, It __last, const T &__value) {
    for (; __first != __last; ++__first) *__first = __value;
}
template<class Out, class Size, class T> _PCC_CONSTEXPR20 Out fill_n(Out __first, Size __n, const T &__value) {
    for (; __n > 0; --__n, (void)++__first) *__first = __value;
    return __first;
}

// [alg.lex.comparison]
template<class A, class B, class Compare>
_PCC_CONSTEXPR20 bool lexicographical_compare(A __first1, A __last1, B __first2, B __last2, Compare __comp) {
    for (; __first1 != __last1 && __first2 != __last2; ++__first1, (void)++__first2) {
        if (__comp(*__first1, *__first2)) return true;
        if (__comp(*__first2, *__first1)) return false;
    }
    return __first1 == __last1 && __first2 != __last2;
}
template<class A, class B>
_PCC_CONSTEXPR20 bool lexicographical_compare(A __first1, A __last1, B __first2, B __last2) {
    return std::lexicographical_compare(__first1, __last1, __first2, __last2, __pcc_less());
}

}
#endif
