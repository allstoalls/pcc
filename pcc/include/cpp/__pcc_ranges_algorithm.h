// C++20 [algorithms]: the function objects of std::ranges.
//
// An algorithm takes an iterator and a sentinel, or a range, and projections.
// Those that need forward iterators or more find the end first and use the
// algorithm of namespace std. Shuffling and sampling, and the conversions
// between the result types, are not provided.
#ifndef _PCC_CXX_RANGES_ALGORITHM
#define _PCC_CXX_RANGES_ALGORITHM

#pragma GCC system_header

#include <__pcc_ranges.h>
#include <algorithm>

namespace std {
namespace ranges {

// [algorithms.results]
template<class I, class F> struct in_fun_result { I in; F fun; };
template<class I1, class I2> struct in_in_result { I1 in1; I2 in2; };
template<class I, class O> struct in_out_result { I in; O out; };
template<class I1, class I2, class O> struct in_in_out_result { I1 in1; I2 in2; O out; };
template<class I, class O1, class O2> struct in_out_out_result { I in; O1 out1; O2 out2; };
template<class T> struct min_max_result { T min; T max; };
template<class I> struct in_found_result { I in; bool found; };

template<class I, class F> using for_each_result = in_fun_result<I, F>;
template<class I, class F> using for_each_n_result = in_fun_result<I, F>;
template<class A, class B> using mismatch_result = in_in_result<A, B>;
template<class A, class B> using swap_ranges_result = in_in_result<A, B>;
template<class I, class O> using copy_result = in_out_result<I, O>;
template<class I, class O> using copy_n_result = in_out_result<I, O>;
template<class I, class O> using copy_if_result = in_out_result<I, O>;
template<class I, class O> using copy_backward_result = in_out_result<I, O>;
template<class I, class O> using move_result = in_out_result<I, O>;
template<class I, class O> using move_backward_result = in_out_result<I, O>;
template<class I, class O> using unary_transform_result = in_out_result<I, O>;
template<class A, class B, class O> using binary_transform_result = in_in_out_result<A, B, O>;
template<class I, class O> using replace_copy_result = in_out_result<I, O>;
template<class I, class O> using replace_copy_if_result = in_out_result<I, O>;
template<class I, class O> using remove_copy_result = in_out_result<I, O>;
template<class I, class O> using remove_copy_if_result = in_out_result<I, O>;
template<class I, class O> using unique_copy_result = in_out_result<I, O>;
template<class I, class O> using reverse_copy_result = in_out_result<I, O>;
template<class I, class O> using rotate_copy_result = in_out_result<I, O>;
template<class I, class O> using partial_sort_copy_result = in_out_result<I, O>;
template<class I, class O1, class O2> using partition_copy_result = in_out_out_result<I, O1, O2>;
template<class A, class B, class O> using merge_result = in_in_out_result<A, B, O>;
template<class A, class B, class O> using set_union_result = in_in_out_result<A, B, O>;
template<class A, class B, class O> using set_intersection_result = in_in_out_result<A, B, O>;
template<class I, class O> using set_difference_result = in_out_result<I, O>;
template<class A, class B, class O> using set_symmetric_difference_result = in_in_out_result<A, B, O>;
template<class T> using minmax_result = min_max_result<T>;
template<class I> using minmax_element_result = min_max_result<I>;
template<class I> using next_permutation_result = in_found_result<I>;
template<class I> using prev_permutation_result = in_found_result<I>;

// A comparison or a predicate after its projections, for the algorithms of namespace std.
template<class Compare, class P1, class P2> struct __pcc_projected {
    Compare &__compare;
    P1 &__first;
    P2 &__second;
    constexpr __pcc_projected(Compare &__c, P1 &__p1, P2 &__p2) : __compare(__c), __first(__p1), __second(__p2) {}
    template<class A, class B> constexpr bool operator()(A &&__a, B &&__b) const {
        return bool(std::__pcc_invoke(__compare, std::__pcc_invoke(__first, std::forward<A>(__a)),
                                      std::__pcc_invoke(__second, std::forward<B>(__b))));
    }
};
template<class Predicate, class P> struct __pcc_projected_one {
    Predicate &__predicate;
    P &__projection;
    constexpr __pcc_projected_one(Predicate &__f, P &__p) : __predicate(__f), __projection(__p) {}
    template<class A> constexpr bool operator()(A &&__a) const {
        return bool(std::__pcc_invoke(__predicate, std::__pcc_invoke(__projection, std::forward<A>(__a))));
    }
};
template<class C, class P> constexpr __pcc_projected<C, P, P> __pcc_ordered(C &__c, P &__p) {
    return __pcc_projected<C, P, P>(__c, __p, __p);
}
template<class T> struct __pcc_equals {
    const T &__value;
    constexpr explicit __pcc_equals(const T &__v) : __value(__v) {}
    template<class U> constexpr bool operator()(U &&__u) const { return bool(std::forward<U>(__u) == __value); }
};

// What a projection gives for an element, and whether a function takes such values.
template<class I, class P>
using __pcc_seen_t = decltype(std::__pcc_invoke(std::declval<P &>(), *std::declval<I &>()));
template<class R, class P> using __pcc_range_seen_t = __pcc_seen_t<iterator_t<remove_reference_t<R>>, P>;
template<class, class F, class... Args> inline constexpr bool __pcc_accepts = false;
template<class F, class... Args>
inline constexpr bool __pcc_accepts<void_t<decltype(std::__pcc_invoke(std::declval<F &>(), std::declval<Args>()...))>, F, Args...>
    = true;

// The template parameters that select an overload. An array is a range, and it
// becomes a pointer for an overload with iterators, so only the functions and
// output iterators that follow tell the two apart.
#define _PCC_FROM(I, S) enable_if_t<__pcc_sentinel<S, I>, int> = 0
#define _PCC_FROM_TO(I, S, O) enable_if_t<__pcc_sentinel<S, I> && __pcc_iterator<O>, int> = 0
#define _PCC_RANGE(R) enable_if_t<__pcc_range<R>, int> = 0
#define _PCC_RANGE_SEEN(R, P) class = __pcc_range_seen_t<R, P>, _PCC_RANGE(R)
#define _PCC_RANGE_EACH(R, F, P) \
    enable_if_t<__pcc_range<R> && __pcc_accepts<void, F, __pcc_range_seen_t<R, P>>, int> = 0
#define _PCC_RANGE_PAIR(R, F, P) \
    enable_if_t<__pcc_range<R> && __pcc_accepts<void, F, __pcc_range_seen_t<R, P>, __pcc_range_seen_t<R, P>>, int> = 0
#define _PCC_RANGE_VALUE(R, F, P, T) \
    enable_if_t<__pcc_range<R> && __pcc_accepts<void, F, __pcc_range_seen_t<R, P>, const T &>, int> = 0
#define _PCC_END(R) borrowed_iterator_t<R>
#define _PCC_ALGORITHM(name) inline constexpr __pcc_algorithm_##name name{}

// [alg.all.of], [alg.any.of], [alg.none.of], [alg.foreach]
#define _PCC_QUANTIFIER(name, stop, result) \
    struct __pcc_algorithm_##name { \
        template<class I, class S, class F, class P = identity, _PCC_FROM(I, S)> \
        constexpr bool operator()(I __first, S __last, F __f, P __p = P()) const { \
            for (; __first != __last; ++__first) \
                if (bool(std::__pcc_invoke(__f, std::__pcc_invoke(__p, *__first))) == stop) return result; \
            return !result; \
        } \
        template<class R, class F, class P = identity, _PCC_RANGE_EACH(R, F, P)> \
        constexpr bool operator()(R &&__r, F __f, P __p = P()) const { \
            return (*this)(ranges::begin(__r), ranges::end(__r), std::move(__f), std::move(__p)); \
        } \
    }; \
    _PCC_ALGORITHM(name);
_PCC_QUANTIFIER(all_of, false, false)
_PCC_QUANTIFIER(any_of, true, true)
_PCC_QUANTIFIER(none_of, true, false)
#undef _PCC_QUANTIFIER

struct __pcc_algorithm_for_each {
    template<class I, class S, class F, class P = identity, _PCC_FROM(I, S)>
    constexpr for_each_result<I, F> operator()(I __first, S __last, F __f, P __p = P()) const {
        for (; __first != __last; ++__first) std::__pcc_invoke(__f, std::__pcc_invoke(__p, *__first));
        return {std::move(__first), std::move(__f)};
    }
    template<class R, class F, class P = identity, _PCC_RANGE_EACH(R, F, P)>
    constexpr for_each_result<_PCC_END(R), F> operator()(R &&__r, F __f, P __p = P()) const {
        auto __result = (*this)(ranges::begin(__r), ranges::end(__r), std::move(__f), std::move(__p));
        return {std::move(__result.in), std::move(__result.fun)};
    }
};
_PCC_ALGORITHM(for_each);
struct __pcc_algorithm_for_each_n {
    template<class I, class F, class P = identity>
    constexpr for_each_n_result<I, F> operator()(I __first, iter_difference_t<I> __n, F __f, P __p = P()) const {
        for (; __n > 0; --__n, (void)++__first) std::__pcc_invoke(__f, std::__pcc_invoke(__p, *__first));
        return {std::move(__first), std::move(__f)};
    }
};
_PCC_ALGORITHM(for_each_n);

// [alg.find]
#define _PCC_FIND(name, stop) \
    struct __pcc_algorithm_##name { \
        template<class I, class S, class F, class P = identity, _PCC_FROM(I, S)> \
        constexpr I operator()(I __first, S __last, F __f, P __p = P()) const { \
            for (; __first != __last; ++__first) \
                if (bool(std::__pcc_invoke(__f, std::__pcc_invoke(__p, *__first))) == stop) break; \
            return __first; \
        } \
        template<class R, class F, class P = identity, _PCC_RANGE_EACH(R, F, P)> \
        constexpr _PCC_END(R) operator()(R &&__r, F __f, P __p = P()) const { \
            return (*this)(ranges::begin(__r), ranges::end(__r), std::move(__f), std::move(__p)); \
        } \
    }; \
    _PCC_ALGORITHM(name);
_PCC_FIND(find_if, true)
_PCC_FIND(find_if_not, false)
#undef _PCC_FIND
struct __pcc_algorithm_find {
    template<class I, class S, class T, class P = identity, _PCC_FROM(I, S)>
    constexpr I operator()(I __first, S __last, const T &__value, P __p = P()) const {
        for (; __first != __last; ++__first)
            if (bool(std::__pcc_invoke(__p, *__first) == __value)) break;
        return __first;
    }
    template<class R, class T, class P = identity, _PCC_RANGE_SEEN(R, P)>
    constexpr _PCC_END(R) operator()(R &&__r, const T &__value, P __p = P()) const {
        return (*this)(ranges::begin(__r), ranges::end(__r), __value, std::move(__p));
    }
};
_PCC_ALGORITHM(find);

// [alg.count]
struct __pcc_algorithm_count_if {
    template<class I, class S, class F, class P = identity, _PCC_FROM(I, S)>
    constexpr iter_difference_t<I> operator()(I __first, S __last, F __f, P __p = P()) const {
        iter_difference_t<I> __n = 0;
        for (; __first != __last; ++__first)
            if (bool(std::__pcc_invoke(__f, std::__pcc_invoke(__p, *__first)))) ++__n;
        return __n;
    }
    template<class R, class F, class P = identity, _PCC_RANGE_EACH(R, F, P)>
    constexpr range_difference_t<remove_reference_t<R>> operator()(R &&__r, F __f, P __p = P()) const {
        return (*this)(ranges::begin(__r), ranges::end(__r), std::move(__f), std::move(__p));
    }
};
_PCC_ALGORITHM(count_if);
struct __pcc_algorithm_count {
    template<class I, class S, class T, class P = identity, _PCC_FROM(I, S)>
    constexpr iter_difference_t<I> operator()(I __first, S __last, const T &__value, P __p = P()) const {
        return ranges::count_if(std::move(__first), std::move(__last), __pcc_equals<T>(__value), std::move(__p));
    }
    template<class R, class T, class P = identity, _PCC_RANGE_SEEN(R, P)>
    constexpr range_difference_t<remove_reference_t<R>> operator()(R &&__r, const T &__value, P __p = P()) const {
        return ranges::count_if(ranges::begin(__r), ranges::end(__r), __pcc_equals<T>(__value), std::move(__p));
    }
};
_PCC_ALGORITHM(count);

// [alg.mismatch], [alg.equal], [alg.lex.comparison]
struct __pcc_algorithm_mismatch {
    template<class I1, class S1, class I2, class S2, class F = equal_to, class P1 = identity, class P2 = identity,
             _PCC_FROM(I1, S1), _PCC_FROM(I2, S2)>
    constexpr mismatch_result<I1, I2> operator()(I1 __first1, S1 __last1, I2 __first2, S2 __last2, F __f = F(),
                                                 P1 __p1 = P1(), P2 __p2 = P2()) const {
        while (__first1 != __last1 && __first2 != __last2
               && bool(std::__pcc_invoke(__f, std::__pcc_invoke(__p1, *__first1), std::__pcc_invoke(__p2, *__first2)))) {
            ++__first1;
            ++__first2;
        }
        return {std::move(__first1), std::move(__first2)};
    }
    template<class R1, class R2, class F = equal_to, class P1 = identity, class P2 = identity, _PCC_RANGE(R1), _PCC_RANGE(R2)>
    constexpr mismatch_result<_PCC_END(R1), _PCC_END(R2)> operator()(R1 &&__r1, R2 &&__r2, F __f = F(), P1 __p1 = P1(),
                                                                     P2 __p2 = P2()) const {
        auto __result = (*this)(ranges::begin(__r1), ranges::end(__r1), ranges::begin(__r2), ranges::end(__r2),
                                std::move(__f), std::move(__p1), std::move(__p2));
        return {std::move(__result.in1), std::move(__result.in2)};
    }
};
_PCC_ALGORITHM(mismatch);
struct __pcc_algorithm_equal {
    template<class I1, class S1, class I2, class S2, class F = equal_to, class P1 = identity, class P2 = identity,
             _PCC_FROM(I1, S1), _PCC_FROM(I2, S2)>
    constexpr bool operator()(I1 __first1, S1 __last1, I2 __first2, S2 __last2, F __f = F(), P1 __p1 = P1(),
                              P2 __p2 = P2()) const {
        if constexpr (__pcc_sized_sentinel<S1, I1> && __pcc_sized_sentinel<S2, I2>)
            if (__last1 - __first1 != __last2 - __first2) return false;
        for (; __first1 != __last1 && __first2 != __last2; ++__first1, (void)++__first2)
            if (!bool(std::__pcc_invoke(__f, std::__pcc_invoke(__p1, *__first1), std::__pcc_invoke(__p2, *__first2))))
                return false;
        return !(__first1 != __last1) && !(__first2 != __last2);
    }
    template<class R1, class R2, class F = equal_to, class P1 = identity, class P2 = identity, _PCC_RANGE(R1), _PCC_RANGE(R2)>
    constexpr bool operator()(R1 &&__r1, R2 &&__r2, F __f = F(), P1 __p1 = P1(), P2 __p2 = P2()) const {
        return (*this)(ranges::begin(__r1), ranges::end(__r1), ranges::begin(__r2), ranges::end(__r2), std::move(__f),
                       std::move(__p1), std::move(__p2));
    }
};
_PCC_ALGORITHM(equal);
struct __pcc_algorithm_lexicographical_compare {
    template<class I1, class S1, class I2, class S2, class P1 = identity, class P2 = identity, class C = less,
             _PCC_FROM(I1, S1), _PCC_FROM(I2, S2)>
    constexpr bool operator()(I1 __first1, S1 __last1, I2 __first2, S2 __last2, C __c = C(), P1 __p1 = P1(),
                              P2 __p2 = P2()) const {
        for (; __first1 != __last1 && __first2 != __last2; ++__first1, (void)++__first2) {
            if (bool(std::__pcc_invoke(__c, std::__pcc_invoke(__p1, *__first1), std::__pcc_invoke(__p2, *__first2)))) return true;
            if (bool(std::__pcc_invoke(__c, std::__pcc_invoke(__p2, *__first2), std::__pcc_invoke(__p1, *__first1)))) return false;
        }
        return !(__first1 != __last1) && __first2 != __last2;
    }
    template<class R1, class R2, class P1 = identity, class P2 = identity, class C = less, _PCC_RANGE(R1), _PCC_RANGE(R2)>
    constexpr bool operator()(R1 &&__r1, R2 &&__r2, C __c = C(), P1 __p1 = P1(), P2 __p2 = P2()) const {
        return (*this)(ranges::begin(__r1), ranges::end(__r1), ranges::begin(__r2), ranges::end(__r2), std::move(__c),
                       std::move(__p1), std::move(__p2));
    }
};
_PCC_ALGORITHM(lexicographical_compare);

// [alg.search], [alg.find.end], [alg.find.first.of], [alg.adjacent.find]
#define _PCC_SEARCH(name) \
    struct __pcc_algorithm_##name { \
        template<class I1, class S1, class I2, class S2, class F = equal_to, class P1 = identity, class P2 = identity, \
                 _PCC_FROM(I1, S1), _PCC_FROM(I2, S2)> \
        constexpr subrange<I1> operator()(I1 __first1, S1 __last1, I2 __first2, S2 __last2, F __f = F(), P1 __p1 = P1(), \
                                          P2 __p2 = P2()) const { \
            I1 __end = ranges::next(__first1, __last1); \
            I2 __stop = ranges::next(__first2, __last2); \
            I1 __found = std::name(__first1, __end, __first2, __stop, __pcc_projected<F, P1, P2>(__f, __p1, __p2)); \
            if (__found == __end) return subrange<I1>(__end, __end); \
            return subrange<I1>(__found, ranges::next(__found, ranges::distance(__first2, __stop))); \
        } \
        template<class R1, class R2, class F = equal_to, class P1 = identity, class P2 = identity, _PCC_RANGE(R1), \
                 _PCC_RANGE(R2)> \
        constexpr borrowed_subrange_t<R1> operator()(R1 &&__r1, R2 &&__r2, F __f = F(), P1 __p1 = P1(), \
                                                     P2 __p2 = P2()) const { \
            return (*this)(ranges::begin(__r1), ranges::end(__r1), ranges::begin(__r2), ranges::end(__r2), \
                           std::move(__f), std::move(__p1), std::move(__p2)); \
        } \
    }; \
    _PCC_ALGORITHM(name);
_PCC_SEARCH(search)
_PCC_SEARCH(find_end)
#undef _PCC_SEARCH
struct __pcc_algorithm_search_n {
    template<class I, class S, class T, class F = equal_to, class P = identity, _PCC_FROM(I, S)>
    constexpr subrange<I> operator()(I __first, S __last, iter_difference_t<I> __n, const T &__value, F __f = F(),
                                     P __p = P()) const {
        identity __same;
        I __end = ranges::next(__first, __last);
        I __found = std::search_n(__first, __end, __n, __value, __pcc_projected<F, P, identity>(__f, __p, __same));
        if (__n <= 0) return subrange<I>(__first, __first);
        if (__found == __end) return subrange<I>(__end, __end);
        return subrange<I>(__found, ranges::next(__found, __n));
    }
    template<class R, class T, class F = equal_to, class P = identity, _PCC_RANGE(R)>
    constexpr borrowed_subrange_t<R> operator()(R &&__r, range_difference_t<remove_reference_t<R>> __n, const T &__value,
                                                F __f = F(), P __p = P()) const {
        return (*this)(ranges::begin(__r), ranges::end(__r), __n, __value, std::move(__f), std::move(__p));
    }
};
_PCC_ALGORITHM(search_n);
struct __pcc_algorithm_find_first_of {
    template<class I1, class S1, class I2, class S2, class F = equal_to, class P1 = identity, class P2 = identity,
             _PCC_FROM(I1, S1), _PCC_FROM(I2, S2)>
    constexpr I1 operator()(I1 __first1, S1 __last1, I2 __first2, S2 __last2, F __f = F(), P1 __p1 = P1(),
                            P2 __p2 = P2()) const {
        for (; __first1 != __last1; ++__first1)
            for (I2 __i = __first2; __i != __last2; ++__i)
                if (bool(std::__pcc_invoke(__f, std::__pcc_invoke(__p1, *__first1), std::__pcc_invoke(__p2, *__i))))
                    return __first1;
        return __first1;
    }
    template<class R1, class R2, class F = equal_to, class P1 = identity, class P2 = identity, _PCC_RANGE(R1), _PCC_RANGE(R2)>
    constexpr _PCC_END(R1) operator()(R1 &&__r1, R2 &&__r2, F __f = F(), P1 __p1 = P1(), P2 __p2 = P2()) const {
        return (*this)(ranges::begin(__r1), ranges::end(__r1), ranges::begin(__r2), ranges::end(__r2), std::move(__f),
                       std::move(__p1), std::move(__p2));
    }
};
_PCC_ALGORITHM(find_first_of);

// The algorithms with one range, whose comparison C the standard names F or
// Comp: the end of the range is found first. The body uses __first, __end and
// the projected comparison __o.
#define _PCC_ORDERED(name, returned, borrowed, default_comparison, wrap, ...) \
    struct __pcc_algorithm_##name { \
        template<class I, class S, class C = default_comparison, class P = identity, _PCC_FROM(I, S)> \
        constexpr returned operator()(I __first, S __last, C __c = C(), P __p = P()) const { \
            I __end = ranges::next(__first, __last); \
            __pcc_projected<C, P, P> __o(__c, __p, __p); \
            __VA_ARGS__ \
        } \
        template<class R, class C = default_comparison, class P = identity, _PCC_RANGE_PAIR(R, C, P)> \
        constexpr borrowed operator()(R &&__r, C __c = C(), P __p = P()) const { \
            wrap((*this)(ranges::begin(__r), ranges::end(__r), std::move(__c), std::move(__p))) \
        } \
    }; \
    _PCC_ALGORITHM(name);
#define _PCC_AS_IT_IS(value) return value;
#define _PCC_BOTH_ENDS(value) auto __result = value; return {std::move(__result.min), std::move(__result.max)};
#define _PCC_FOUND(value) auto __result = value; return {std::move(__result.in), __result.found};
_PCC_ORDERED(adjacent_find, I, _PCC_END(R), equal_to, _PCC_AS_IT_IS, return std::adjacent_find(__first, __end, __o);)
_PCC_ORDERED(sort, I, _PCC_END(R), less, _PCC_AS_IT_IS, std::sort(__first, __end, __o); return __end;)
_PCC_ORDERED(stable_sort, I, _PCC_END(R), less, _PCC_AS_IT_IS, std::stable_sort(__first, __end, __o); return __end;)
_PCC_ORDERED(is_sorted, bool, bool, less, _PCC_AS_IT_IS, return std::is_sorted(__first, __end, __o);)
_PCC_ORDERED(is_sorted_until, I, _PCC_END(R), less, _PCC_AS_IT_IS, return std::is_sorted_until(__first, __end, __o);)
_PCC_ORDERED(push_heap, I, _PCC_END(R), less, _PCC_AS_IT_IS, std::push_heap(__first, __end, __o); return __end;)
_PCC_ORDERED(pop_heap, I, _PCC_END(R), less, _PCC_AS_IT_IS, std::pop_heap(__first, __end, __o); return __end;)
_PCC_ORDERED(make_heap, I, _PCC_END(R), less, _PCC_AS_IT_IS, std::make_heap(__first, __end, __o); return __end;)
_PCC_ORDERED(sort_heap, I, _PCC_END(R), less, _PCC_AS_IT_IS, std::sort_heap(__first, __end, __o); return __end;)
_PCC_ORDERED(is_heap, bool, bool, less, _PCC_AS_IT_IS, return std::is_heap(__first, __end, __o);)
_PCC_ORDERED(is_heap_until, I, _PCC_END(R), less, _PCC_AS_IT_IS, return std::is_heap_until(__first, __end, __o);)
_PCC_ORDERED(min_element, I, _PCC_END(R), less, _PCC_AS_IT_IS, return std::min_element(__first, __end, __o);)
_PCC_ORDERED(max_element, I, _PCC_END(R), less, _PCC_AS_IT_IS, return std::max_element(__first, __end, __o);)
_PCC_ORDERED(minmax_element, minmax_element_result<I>, minmax_element_result<_PCC_END(R)>, less, _PCC_BOTH_ENDS,
             pair<I, I> __ends = std::minmax_element(__first, __end, __o); return {__ends.first, __ends.second};)
_PCC_ORDERED(next_permutation, next_permutation_result<I>, next_permutation_result<_PCC_END(R)>, less, _PCC_FOUND,
             bool __found = std::next_permutation(__first, __end, __o); return {__end, __found};)
_PCC_ORDERED(prev_permutation, prev_permutation_result<I>, prev_permutation_result<_PCC_END(R)>, less, _PCC_FOUND,
             bool __found = std::prev_permutation(__first, __end, __o); return {__end, __found};)
_PCC_ORDERED(unique, subrange<I>, borrowed_subrange_t<R>, equal_to, _PCC_AS_IT_IS,
             return subrange<I>(std::unique(__first, __end, __o), __end);)
#undef _PCC_ORDERED
#undef _PCC_BOTH_ENDS
#undef _PCC_FOUND

// The same with an iterator into the range.
#define _PCC_MIDDLE(name) \
    struct __pcc_algorithm_##name { \
        template<class I, class S, class C = less, class P = identity, _PCC_FROM(I, S)> \
        constexpr I operator()(I __first, I __middle, S __last, C __c = C(), P __p = P()) const { \
            I __end = ranges::next(__middle, __last); \
            std::name(__first, __middle, __end, __pcc_projected<C, P, P>(__c, __p, __p)); \
            return __end; \
        } \
        template<class R, class C = less, class P = identity, _PCC_RANGE_PAIR(R, C, P)> \
        constexpr _PCC_END(R) operator()(R &&__r, iterator_t<remove_reference_t<R>> __middle, C __c = C(), P __p = P()) const { \
            return (*this)(ranges::begin(__r), std::move(__middle), ranges::end(__r), std::move(__c), std::move(__p)); \
        } \
    }; \
    _PCC_ALGORITHM(name);
_PCC_MIDDLE(partial_sort)
_PCC_MIDDLE(nth_element)
_PCC_MIDDLE(inplace_merge)
#undef _PCC_MIDDLE

// [alg.is.permutation]
struct __pcc_algorithm_is_permutation {
    template<class I1, class S1, class I2, class S2, class F = equal_to, class P1 = identity, class P2 = identity,
             _PCC_FROM(I1, S1), _PCC_FROM(I2, S2)>
    constexpr bool operator()(I1 __first1, S1 __last1, I2 __first2, S2 __last2, F __f = F(), P1 __p1 = P1(),
                              P2 __p2 = P2()) const {
        I1 __end1 = ranges::next(__first1, __last1);
        I2 __end2 = ranges::next(__first2, __last2);
        if (ranges::distance(__first1, __end1) != ranges::distance(__first2, __end2)) return false;
        for (I1 __i = __first1; __i != __end1; ++__i) {
            // Count each value once, at its first element.
            I1 __before = __first1;
            while (__before != __i && !__same(__f, __p1, *__before, __p1, *__i)) ++__before;
            if (__before != __i) continue;
            iter_difference_t<I1> __n = 0;
            for (I1 __j = __i; __j != __end1; ++__j) __n += __same(__f, __p1, *__i, __p1, *__j);
            for (I2 __j = __first2; __j != __end2; ++__j) __n -= __same(__f, __p1, *__i, __p2, *__j);
            if (__n != 0) return false;
        }
        return true;
    }
    template<class R1, class R2, class F = equal_to, class P1 = identity, class P2 = identity, _PCC_RANGE(R1), _PCC_RANGE(R2)>
    constexpr bool operator()(R1 &&__r1, R2 &&__r2, F __f = F(), P1 __p1 = P1(), P2 __p2 = P2()) const {
        return (*this)(ranges::begin(__r1), ranges::end(__r1), ranges::begin(__r2), ranges::end(__r2), std::move(__f),
                       std::move(__p1), std::move(__p2));
    }

private:
    template<class F, class P1, class T1, class P2, class T2>
    static constexpr bool __same(F &__f, P1 &__p1, T1 &&__a, P2 &__p2, T2 &&__b) {
        return bool(std::__pcc_invoke(__f, std::__pcc_invoke(__p1, std::forward<T1>(__a)),
                                      std::__pcc_invoke(__p2, std::forward<T2>(__b))));
    }
};
_PCC_ALGORITHM(is_permutation);

// [alg.copy], [alg.move]
#define _PCC_COPY(name, value) \
    struct __pcc_algorithm_##name { \
        template<class I, class S, class O, _PCC_FROM_TO(I, S, O)> \
        constexpr name##_result<I, O> operator()(I __first, S __last, O __out) const { \
            for (; __first != __last; ++__first, (void)++__out) *__out = value; \
            return {std::move(__first), std::move(__out)}; \
        } \
        template<class R, class O, _PCC_RANGE(R)> \
        constexpr name##_result<_PCC_END(R), O> operator()(R &&__r, O __out) const { \
            auto __result = (*this)(ranges::begin(__r), ranges::end(__r), std::move(__out)); \
            return {std::move(__result.in), std::move(__result.out)}; \
        } \
    }; \
    _PCC_ALGORITHM(name);
_PCC_COPY(copy, *__first)
_PCC_COPY(move, std::move(*__first))
#undef _PCC_COPY
#define _PCC_COPY_BACKWARD(name, value) \
    struct __pcc_algorithm_##name { \
        template<class I, class S, class O, _PCC_FROM_TO(I, S, O)> \
        constexpr name##_result<I, O> operator()(I __first, S __last, O __out) const { \
            I __end = ranges::next(__first, __last); \
            for (I __i = __end; __i != __first;) { \
                --__i; \
                *--__out = value; \
            } \
            return {std::move(__end), std::move(__out)}; \
        } \
        template<class R, class O, _PCC_RANGE(R)> \
        constexpr name##_result<_PCC_END(R), O> operator()(R &&__r, O __out) const { \
            auto __result = (*this)(ranges::begin(__r), ranges::end(__r), std::move(__out)); \
            return {std::move(__result.in), std::move(__result.out)}; \
        } \
    }; \
    _PCC_ALGORITHM(name);
_PCC_COPY_BACKWARD(copy_backward, *__i)
_PCC_COPY_BACKWARD(move_backward, std::move(*__i))
#undef _PCC_COPY_BACKWARD
struct __pcc_algorithm_copy_n {
    template<class I, class O>
    constexpr copy_n_result<I, O> operator()(I __first, iter_difference_t<I> __n, O __out) const {
        for (; __n > 0; --__n, (void)++__first, (void)++__out) *__out = *__first;
        return {std::move(__first), std::move(__out)};
    }
};
_PCC_ALGORITHM(copy_n);

// [alg.copy], [alg.remove], [alg.replace]: copies that look at each projected element.
#define _PCC_COPY_WHERE(name, constraint, argument, parameter, test, taken, otherwise) \
    struct __pcc_algorithm_##name { \
        template<class I, class S, class O, class F, class P = identity, _PCC_FROM_TO(I, S, O)> \
        constexpr name##_result<I, O> operator()(I __first, S __last, O __out, parameter, P __p = P()) const { \
            for (; __first != __last; ++__first) \
                if (bool(test)) { taken } else { otherwise } \
            return {std::move(__first), std::move(__out)}; \
        } \
        template<class R, class O, class F, class P = identity, constraint> \
        constexpr name##_result<_PCC_END(R), O> operator()(R &&__r, O __out, parameter, P __p = P()) const { \
            auto __result = (*this)(ranges::begin(__r), ranges::end(__r), std::move(__out), argument, std::move(__p)); \
            return {std::move(__result.in), std::move(__result.out)}; \
        } \
    }; \
    _PCC_ALGORITHM(name);
_PCC_COPY_WHERE(copy_if, _PCC_RANGE_EACH(R, F, P), std::move(__f), F __f, std::__pcc_invoke(__f, std::__pcc_invoke(__p, *__first)),
                *__out = *__first; ++__out;, )
_PCC_COPY_WHERE(remove_copy_if, _PCC_RANGE_EACH(R, F, P), std::move(__f), F __f, std::__pcc_invoke(__f, std::__pcc_invoke(__p, *__first)),
                , *__out = *__first; ++__out;)
_PCC_COPY_WHERE(remove_copy, _PCC_RANGE_SEEN(R, P), __f, const F &__f, std::__pcc_invoke(__p, *__first) == __f, , *__out = *__first; ++__out;)
#undef _PCC_COPY_WHERE
struct __pcc_algorithm_replace_copy_if {
    template<class I, class S, class O, class F, class T, class P = identity, _PCC_FROM_TO(I, S, O)>
    constexpr replace_copy_if_result<I, O> operator()(I __first, S __last, O __out, F __f, const T &__new, P __p = P()) const {
        for (; __first != __last; ++__first, (void)++__out)
            if (bool(std::__pcc_invoke(__f, std::__pcc_invoke(__p, *__first)))) *__out = __new;
            else *__out = *__first;
        return {std::move(__first), std::move(__out)};
    }
    template<class R, class O, class F, class T, class P = identity, _PCC_RANGE_EACH(R, F, P)>
    constexpr replace_copy_if_result<_PCC_END(R), O> operator()(R &&__r, O __out, F __f, const T &__new, P __p = P()) const {
        auto __result = (*this)(ranges::begin(__r), ranges::end(__r), std::move(__out), std::move(__f), __new, std::move(__p));
        return {std::move(__result.in), std::move(__result.out)};
    }
};
_PCC_ALGORITHM(replace_copy_if);
struct __pcc_algorithm_replace_copy {
    template<class I, class S, class O, class T1, class T2, class P = identity, _PCC_FROM_TO(I, S, O)>
    constexpr replace_copy_result<I, O> operator()(I __first, S __last, O __out, const T1 &__old, const T2 &__new,
                                                   P __p = P()) const {
        return ranges::replace_copy_if(std::move(__first), std::move(__last), std::move(__out), __pcc_equals<T1>(__old),
                                       __new, std::move(__p));
    }
    template<class R, class O, class T1, class T2, class P = identity, _PCC_RANGE_SEEN(R, P)>
    constexpr replace_copy_result<_PCC_END(R), O> operator()(R &&__r, O __out, const T1 &__old, const T2 &__new, P __p = P()) const {
        auto __result = (*this)(ranges::begin(__r), ranges::end(__r), std::move(__out), __old, __new, std::move(__p));
        return {std::move(__result.in), std::move(__result.out)};
    }
};
_PCC_ALGORITHM(replace_copy);

// [alg.swap]
struct __pcc_algorithm_swap_ranges {
    template<class I1, class S1, class I2, class S2, _PCC_FROM(I1, S1), _PCC_FROM(I2, S2)>
    constexpr swap_ranges_result<I1, I2> operator()(I1 __first1, S1 __last1, I2 __first2, S2 __last2) const {
        for (; __first1 != __last1 && __first2 != __last2; ++__first1, (void)++__first2) std::iter_swap(__first1, __first2);
        return {std::move(__first1), std::move(__first2)};
    }
    template<class R1, class R2, _PCC_RANGE(R1), _PCC_RANGE(R2)>
    constexpr swap_ranges_result<_PCC_END(R1), _PCC_END(R2)> operator()(R1 &&__r1, R2 &&__r2) const {
        auto __result = (*this)(ranges::begin(__r1), ranges::end(__r1), ranges::begin(__r2), ranges::end(__r2));
        return {std::move(__result.in1), std::move(__result.in2)};
    }
};
_PCC_ALGORITHM(swap_ranges);

// [alg.transform]
struct __pcc_algorithm_transform {
    template<class I, class S, class O, class F, class P = identity, _PCC_FROM_TO(I, S, O)>
    constexpr unary_transform_result<I, O> operator()(I __first, S __last, O __out, F __f, P __p = P()) const {
        for (; __first != __last; ++__first, (void)++__out)
            *__out = std::__pcc_invoke(__f, std::__pcc_invoke(__p, *__first));
        return {std::move(__first), std::move(__out)};
    }
    template<class R, class O, class F, class P = identity, _PCC_RANGE_EACH(R, F, P)>
    constexpr unary_transform_result<_PCC_END(R), O> operator()(R &&__r, O __out, F __f, P __p = P()) const {
        auto __result = (*this)(ranges::begin(__r), ranges::end(__r), std::move(__out), std::move(__f), std::move(__p));
        return {std::move(__result.in), std::move(__result.out)};
    }
    template<class I1, class S1, class I2, class S2, class O, class F, class P1 = identity, class P2 = identity,
             _PCC_FROM(I1, S1), _PCC_FROM(I2, S2)>
    constexpr binary_transform_result<I1, I2, O> operator()(I1 __first1, S1 __last1, I2 __first2, S2 __last2, O __out, F __f,
                                                            P1 __p1 = P1(), P2 __p2 = P2()) const {
        for (; __first1 != __last1 && __first2 != __last2; ++__first1, (void)++__first2, (void)++__out)
            *__out = std::__pcc_invoke(__f, std::__pcc_invoke(__p1, *__first1), std::__pcc_invoke(__p2, *__first2));
        return {std::move(__first1), std::move(__first2), std::move(__out)};
    }
    template<class R1, class R2, class O, class F, class P1 = identity, class P2 = identity, _PCC_RANGE(R1), _PCC_RANGE(R2)>
    constexpr binary_transform_result<_PCC_END(R1), _PCC_END(R2), O> operator()(R1 &&__r1, R2 &&__r2, O __out, F __f,
                                                                               P1 __p1 = P1(), P2 __p2 = P2()) const {
        auto __result = (*this)(ranges::begin(__r1), ranges::end(__r1), ranges::begin(__r2), ranges::end(__r2),
                                std::move(__out), std::move(__f), std::move(__p1), std::move(__p2));
        return {std::move(__result.in1), std::move(__result.in2), std::move(__result.out)};
    }
};
_PCC_ALGORITHM(transform);

// [alg.replace], [alg.fill], [alg.generate]
struct __pcc_algorithm_replace_if {
    template<class I, class S, class F, class T, class P = identity, _PCC_FROM(I, S)>
    constexpr I operator()(I __first, S __last, F __f, const T &__new, P __p = P()) const {
        for (; __first != __last; ++__first)
            if (bool(std::__pcc_invoke(__f, std::__pcc_invoke(__p, *__first)))) *__first = __new;
        return __first;
    }
    template<class R, class F, class T, class P = identity, _PCC_RANGE_EACH(R, F, P)>
    constexpr _PCC_END(R) operator()(R &&__r, F __f, const T &__new, P __p = P()) const {
        return (*this)(ranges::begin(__r), ranges::end(__r), std::move(__f), __new, std::move(__p));
    }
};
_PCC_ALGORITHM(replace_if);
struct __pcc_algorithm_replace {
    template<class I, class S, class T1, class T2, class P = identity, _PCC_FROM(I, S)>
    constexpr I operator()(I __first, S __last, const T1 &__old, const T2 &__new, P __p = P()) const {
        for (; __first != __last; ++__first)
            if (bool(std::__pcc_invoke(__p, *__first) == __old)) *__first = __new;
        return __first;
    }
    template<class R, class T1, class T2, class P = identity, _PCC_RANGE_SEEN(R, P)>
    constexpr _PCC_END(R) operator()(R &&__r, const T1 &__old, const T2 &__new, P __p = P()) const {
        return (*this)(ranges::begin(__r), ranges::end(__r), __old, __new, std::move(__p));
    }
};
_PCC_ALGORITHM(replace);
struct __pcc_algorithm_fill {
    template<class T, class O, class S, _PCC_FROM(O, S)> constexpr O operator()(O __first, S __last, const T &__value) const {
        for (; __first != __last; ++__first) *__first = __value;
        return __first;
    }
    template<class T, class R, _PCC_RANGE(R)> constexpr _PCC_END(R) operator()(R &&__r, const T &__value) const {
        return (*this)(ranges::begin(__r), ranges::end(__r), __value);
    }
};
_PCC_ALGORITHM(fill);
struct __pcc_algorithm_fill_n {
    template<class T, class O> constexpr O operator()(O __first, iter_difference_t<O> __n, const T &__value) const {
        for (; __n > 0; --__n, (void)++__first) *__first = __value;
        return __first;
    }
};
_PCC_ALGORITHM(fill_n);
struct __pcc_algorithm_generate {
    template<class O, class S, class F, _PCC_FROM(O, S)> constexpr O operator()(O __first, S __last, F __f) const {
        for (; __first != __last; ++__first) *__first = std::__pcc_invoke(__f);
        return __first;
    }
    template<class R, class F, _PCC_RANGE(R)> constexpr _PCC_END(R) operator()(R &&__r, F __f) const {
        return (*this)(ranges::begin(__r), ranges::end(__r), std::move(__f));
    }
};
_PCC_ALGORITHM(generate);
struct __pcc_algorithm_generate_n {
    template<class O, class F> constexpr O operator()(O __first, iter_difference_t<O> __n, F __f) const {
        for (; __n > 0; --__n, (void)++__first) *__first = std::__pcc_invoke(__f);
        return __first;
    }
};
_PCC_ALGORITHM(generate_n);

// [alg.remove]
struct __pcc_algorithm_remove_if {
    template<class I, class S, class F, class P = identity, _PCC_FROM(I, S)>
    constexpr subrange<I> operator()(I __first, S __last, F __f, P __p = P()) const {
        I __end = ranges::next(__first, __last);
        return subrange<I>(std::remove_if(__first, __end, __pcc_projected_one<F, P>(__f, __p)), __end);
    }
    template<class R, class F, class P = identity, _PCC_RANGE_EACH(R, F, P)>
    constexpr borrowed_subrange_t<R> operator()(R &&__r, F __f, P __p = P()) const {
        return (*this)(ranges::begin(__r), ranges::end(__r), std::move(__f), std::move(__p));
    }
};
_PCC_ALGORITHM(remove_if);
struct __pcc_algorithm_remove {
    template<class I, class S, class T, class P = identity, _PCC_FROM(I, S)>
    constexpr subrange<I> operator()(I __first, S __last, const T &__value, P __p = P()) const {
        return ranges::remove_if(std::move(__first), std::move(__last), __pcc_equals<T>(__value), std::move(__p));
    }
    template<class R, class T, class P = identity, _PCC_RANGE_SEEN(R, P)>
    constexpr borrowed_subrange_t<R> operator()(R &&__r, const T &__value, P __p = P()) const {
        return (*this)(ranges::begin(__r), ranges::end(__r), __value, std::move(__p));
    }
};
_PCC_ALGORITHM(remove);

// [alg.unique], [alg.reverse], [alg.rotate]
struct __pcc_algorithm_unique_copy {
    template<class I, class S, class O, class C = equal_to, class P = identity, _PCC_FROM_TO(I, S, O)>
    constexpr unique_copy_result<I, O> operator()(I __first, S __last, O __out, C __c = C(), P __p = P()) const {
        if (__first != __last) {
            iter_value_t<I> __kept = *__first;
            *__out = __kept;
            ++__out;
            while (++__first != __last) {
                if (bool(std::__pcc_invoke(__c, std::__pcc_invoke(__p, __kept), std::__pcc_invoke(__p, *__first)))) continue;
                __kept = *__first;
                *__out = __kept;
                ++__out;
            }
        }
        return {std::move(__first), std::move(__out)};
    }
    template<class R, class O, class C = equal_to, class P = identity, _PCC_RANGE_PAIR(R, C, P)>
    constexpr unique_copy_result<_PCC_END(R), O> operator()(R &&__r, O __out, C __c = C(), P __p = P()) const {
        auto __result = (*this)(ranges::begin(__r), ranges::end(__r), std::move(__out), std::move(__c), std::move(__p));
        return {std::move(__result.in), std::move(__result.out)};
    }
};
_PCC_ALGORITHM(unique_copy);
struct __pcc_algorithm_reverse {
    template<class I, class S, _PCC_FROM(I, S)> constexpr I operator()(I __first, S __last) const {
        I __end = ranges::next(__first, __last);
        std::reverse(__first, __end);
        return __end;
    }
    template<class R, _PCC_RANGE(R)> constexpr _PCC_END(R) operator()(R &&__r) const {
        return (*this)(ranges::begin(__r), ranges::end(__r));
    }
};
_PCC_ALGORITHM(reverse);
struct __pcc_algorithm_reverse_copy {
    template<class I, class S, class O, _PCC_FROM_TO(I, S, O)>
    constexpr reverse_copy_result<I, O> operator()(I __first, S __last, O __out) const {
        I __end = ranges::next(__first, __last);
        O __stop = std::reverse_copy(__first, __end, std::move(__out));
        return {std::move(__end), std::move(__stop)};
    }
    template<class R, class O, _PCC_RANGE(R)>
    constexpr reverse_copy_result<_PCC_END(R), O> operator()(R &&__r, O __out) const {
        auto __result = (*this)(ranges::begin(__r), ranges::end(__r), std::move(__out));
        return {std::move(__result.in), std::move(__result.out)};
    }
};
_PCC_ALGORITHM(reverse_copy);
struct __pcc_algorithm_rotate {
    template<class I, class S, _PCC_FROM(I, S)> constexpr subrange<I> operator()(I __first, I __middle, S __last) const {
        I __end = ranges::next(__middle, __last);
        return subrange<I>(std::rotate(__first, __middle, __end), __end);
    }
    template<class R, _PCC_RANGE(R)>
    constexpr borrowed_subrange_t<R> operator()(R &&__r, iterator_t<remove_reference_t<R>> __middle) const {
        return (*this)(ranges::begin(__r), std::move(__middle), ranges::end(__r));
    }
};
_PCC_ALGORITHM(rotate);
struct __pcc_algorithm_rotate_copy {
    template<class I, class S, class O, _PCC_FROM_TO(I, S, O)>
    constexpr rotate_copy_result<I, O> operator()(I __first, I __middle, S __last, O __out) const {
        I __end = ranges::next(__middle, __last);
        O __stop = std::rotate_copy(__first, __middle, __end, std::move(__out));
        return {std::move(__end), std::move(__stop)};
    }
    template<class R, class O, _PCC_RANGE(R)>
    constexpr rotate_copy_result<_PCC_END(R), O> operator()(R &&__r, iterator_t<remove_reference_t<R>> __middle, O __out) const {
        auto __result = (*this)(ranges::begin(__r), std::move(__middle), ranges::end(__r), std::move(__out));
        return {std::move(__result.in), std::move(__result.out)};
    }
};
_PCC_ALGORITHM(rotate_copy);

// [partial.sort.copy]
struct __pcc_algorithm_partial_sort_copy {
    template<class I1, class S1, class I2, class S2, class C = less, class P1 = identity, class P2 = identity,
             _PCC_FROM(I1, S1), _PCC_FROM(I2, S2)>
    constexpr partial_sort_copy_result<I1, I2> operator()(I1 __first, S1 __last, I2 __out, S2 __out_last, C __c = C(),
                                                          P1 __p1 = P1(), P2 __p2 = P2()) const {
        __pcc_projected<C, P2, P2> __o(__c, __p2, __p2);
        I2 __end = __out;
        for (; __first != __last && __end != __out_last; ++__first, (void)++__end) *__end = *__first;
        if (__end != __out) {
            std::make_heap(__out, __end, __o);
            for (; __first != __last; ++__first) {
                if (!bool(std::__pcc_invoke(__c, std::__pcc_invoke(__p1, *__first), std::__pcc_invoke(__p2, *__out)))) continue;
                std::pop_heap(__out, __end, __o);
                *ranges::prev(__end) = *__first;
                std::push_heap(__out, __end, __o);
            }
            std::sort_heap(__out, __end, __o);
        } else {
            __first = ranges::next(std::move(__first), __last);
        }
        return {std::move(__first), std::move(__end)};
    }
    template<class R1, class R2, class C = less, class P1 = identity, class P2 = identity, _PCC_RANGE(R1), _PCC_RANGE(R2)>
    constexpr partial_sort_copy_result<_PCC_END(R1), _PCC_END(R2)> operator()(R1 &&__r, R2 &&__out, C __c = C(),
                                                                             P1 __p1 = P1(), P2 __p2 = P2()) const {
        auto __result = (*this)(ranges::begin(__r), ranges::end(__r), ranges::begin(__out), ranges::end(__out),
                                std::move(__c), std::move(__p1), std::move(__p2));
        return {std::move(__result.in), std::move(__result.out)};
    }
};
_PCC_ALGORITHM(partial_sort_copy);

// [alg.binary.search]: the comparison takes the value without a projection.
#define _PCC_BOUND(name, returned, borrowed, body) \
    struct __pcc_algorithm_##name { \
        template<class I, class S, class T, class P = identity, class C = less, _PCC_FROM(I, S)> \
        constexpr returned operator()(I __first, S __last, const T &__value, C __c = C(), P __p = P()) const { \
            I __end = ranges::next(__first, __last); \
            identity __same; \
            __pcc_projected<C, P, identity> __below(__c, __p, __same); \
            __pcc_projected<C, identity, P> __above(__c, __same, __p); \
            body \
        } \
        template<class R, class T, class P = identity, class C = less, _PCC_RANGE_VALUE(R, C, P, T)> \
        constexpr borrowed operator()(R &&__r, const T &__value, C __c = C(), P __p = P()) const { \
            return (*this)(ranges::begin(__r), ranges::end(__r), __value, std::move(__c), std::move(__p)); \
        } \
    }; \
    _PCC_ALGORITHM(name);
_PCC_BOUND(lower_bound, I, _PCC_END(R), return std::lower_bound(__first, __end, __value, __below);)
_PCC_BOUND(upper_bound, I, _PCC_END(R), return std::upper_bound(__first, __end, __value, __above);)
_PCC_BOUND(equal_range, subrange<I>, borrowed_subrange_t<R>, I __low = std::lower_bound(__first, __end, __value, __below);
           return subrange<I>(__low, std::upper_bound(__low, __end, __value, __above));)
_PCC_BOUND(binary_search, bool, bool, I __low = std::lower_bound(__first, __end, __value, __below);
           return __low != __end && !__above(__value, *__low);)
#undef _PCC_BOUND

// [alg.partitions]
#define _PCC_PARTITION(name, returned, borrowed, body) \
    struct __pcc_algorithm_##name { \
        template<class I, class S, class F, class P = identity, _PCC_FROM(I, S)> \
        constexpr returned operator()(I __first, S __last, F __f, P __p = P()) const { \
            I __end = ranges::next(__first, __last); \
            __pcc_projected_one<F, P> __o(__f, __p); \
            body \
        } \
        template<class R, class F, class P = identity, _PCC_RANGE_EACH(R, F, P)> \
        constexpr borrowed operator()(R &&__r, F __f, P __p = P()) const { \
            return (*this)(ranges::begin(__r), ranges::end(__r), std::move(__f), std::move(__p)); \
        } \
    }; \
    _PCC_ALGORITHM(name);
_PCC_PARTITION(is_partitioned, bool, bool, return std::is_partitioned(__first, __end, __o);)
_PCC_PARTITION(partition_point, I, _PCC_END(R), return std::partition_point(__first, __end, __o);)
_PCC_PARTITION(partition, subrange<I>, borrowed_subrange_t<R>, return subrange<I>(std::partition(__first, __end, __o), __end);)
_PCC_PARTITION(stable_partition, subrange<I>, borrowed_subrange_t<R>,
               return subrange<I>(std::stable_partition(__first, __end, __o), __end);)
#undef _PCC_PARTITION
struct __pcc_algorithm_partition_copy {
    template<class I, class S, class O1, class O2, class F, class P = identity, _PCC_FROM(I, S)>
    constexpr partition_copy_result<I, O1, O2> operator()(I __first, S __last, O1 __yes, O2 __no, F __f, P __p = P()) const {
        for (; __first != __last; ++__first) {
            if (bool(std::__pcc_invoke(__f, std::__pcc_invoke(__p, *__first)))) {
                *__yes = *__first;
                ++__yes;
            } else {
                *__no = *__first;
                ++__no;
            }
        }
        return {std::move(__first), std::move(__yes), std::move(__no)};
    }
    template<class R, class O1, class O2, class F, class P = identity, _PCC_RANGE_EACH(R, F, P)>
    constexpr partition_copy_result<_PCC_END(R), O1, O2> operator()(R &&__r, O1 __yes, O2 __no, F __f, P __p = P()) const {
        auto __result = (*this)(ranges::begin(__r), ranges::end(__r), std::move(__yes), std::move(__no), std::move(__f),
                                std::move(__p));
        return {std::move(__result.in), std::move(__result.out1), std::move(__result.out2)};
    }
};
_PCC_ALGORITHM(partition_copy);

// [alg.merge], [alg.set.operations]. Each element of either range is written,
// or passed over, as its place in the order says.
#define _PCC_MERGE(name, first_only, second_only, both, first_rest, second_rest) \
    struct __pcc_algorithm_##name { \
        template<class I1, class S1, class I2, class S2, class O, class C = less, class P1 = identity, class P2 = identity, \
                 _PCC_FROM(I1, S1), _PCC_FROM(I2, S2)> \
        constexpr name##_result<I1, I2, O> operator()(I1 __first1, S1 __last1, I2 __first2, S2 __last2, O __out, \
                                                      C __c = C(), P1 __p1 = P1(), P2 __p2 = P2()) const { \
            while (__first1 != __last1 && __first2 != __last2) { \
                if (bool(std::__pcc_invoke(__c, std::__pcc_invoke(__p2, *__first2), std::__pcc_invoke(__p1, *__first1)))) { \
                    second_only \
                    ++__first2; \
                } else if (both || bool(std::__pcc_invoke(__c, std::__pcc_invoke(__p1, *__first1), \
                                                          std::__pcc_invoke(__p2, *__first2)))) { \
                    first_only \
                    ++__first1; \
                } else { \
                    _PCC_MERGE_EQUAL_##name \
                    ++__first1; \
                    ++__first2; \
                } \
            } \
            for (; __first1 != __last1; ++__first1) { first_rest } \
            for (; __first2 != __last2; ++__first2) { second_rest } \
            return {std::move(__first1), std::move(__first2), std::move(__out)}; \
        } \
        template<class R1, class R2, class O, class C = less, class P1 = identity, class P2 = identity, _PCC_RANGE(R1), \
                 _PCC_RANGE(R2)> \
        constexpr name##_result<_PCC_END(R1), _PCC_END(R2), O> operator()(R1 &&__r1, R2 &&__r2, O __out, C __c = C(), \
                                                                         P1 __p1 = P1(), P2 __p2 = P2()) const { \
            auto __result = (*this)(ranges::begin(__r1), ranges::end(__r1), ranges::begin(__r2), ranges::end(__r2), \
                                    std::move(__out), std::move(__c), std::move(__p1), std::move(__p2)); \
            return {std::move(__result.in1), std::move(__result.in2), std::move(__result.out)}; \
        } \
    }; \
    _PCC_ALGORITHM(name);
#define _PCC_WRITE(from) *__out = *from; ++__out;
#define _PCC_MERGE_EQUAL_merge
#define _PCC_MERGE_EQUAL_set_union _PCC_WRITE(__first1)
#define _PCC_MERGE_EQUAL_set_intersection _PCC_WRITE(__first1)
#define _PCC_MERGE_EQUAL_set_symmetric_difference
_PCC_MERGE(merge, _PCC_WRITE(__first1), _PCC_WRITE(__first2), true, _PCC_WRITE(__first1), _PCC_WRITE(__first2))
_PCC_MERGE(set_union, _PCC_WRITE(__first1), _PCC_WRITE(__first2), false, _PCC_WRITE(__first1), _PCC_WRITE(__first2))
_PCC_MERGE(set_intersection, , , false, , )
_PCC_MERGE(set_symmetric_difference, _PCC_WRITE(__first1), _PCC_WRITE(__first2), false, _PCC_WRITE(__first1),
           _PCC_WRITE(__first2))
#undef _PCC_MERGE
#undef _PCC_MERGE_EQUAL_merge
#undef _PCC_MERGE_EQUAL_set_union
#undef _PCC_MERGE_EQUAL_set_intersection
#undef _PCC_MERGE_EQUAL_set_symmetric_difference
struct __pcc_algorithm_set_difference {
    template<class I1, class S1, class I2, class S2, class O, class C = less, class P1 = identity, class P2 = identity,
             _PCC_FROM(I1, S1), _PCC_FROM(I2, S2)>
    constexpr set_difference_result<I1, O> operator()(I1 __first1, S1 __last1, I2 __first2, S2 __last2, O __out, C __c = C(),
                                                      P1 __p1 = P1(), P2 __p2 = P2()) const {
        while (__first1 != __last1 && __first2 != __last2) {
            if (bool(std::__pcc_invoke(__c, std::__pcc_invoke(__p1, *__first1), std::__pcc_invoke(__p2, *__first2)))) {
                _PCC_WRITE(__first1)
                ++__first1;
            } else {
                if (!bool(std::__pcc_invoke(__c, std::__pcc_invoke(__p2, *__first2), std::__pcc_invoke(__p1, *__first1))))
                    ++__first1;
                ++__first2;
            }
        }
        for (; __first1 != __last1; ++__first1) { _PCC_WRITE(__first1) }
        return {std::move(__first1), std::move(__out)};
    }
    template<class R1, class R2, class O, class C = less, class P1 = identity, class P2 = identity, _PCC_RANGE(R1), _PCC_RANGE(R2)>
    constexpr set_difference_result<_PCC_END(R1), O> operator()(R1 &&__r1, R2 &&__r2, O __out, C __c = C(), P1 __p1 = P1(),
                                                                P2 __p2 = P2()) const {
        auto __result = (*this)(ranges::begin(__r1), ranges::end(__r1), ranges::begin(__r2), ranges::end(__r2),
                                std::move(__out), std::move(__c), std::move(__p1), std::move(__p2));
        return {std::move(__result.in), std::move(__result.out)};
    }
};
_PCC_ALGORITHM(set_difference);
#undef _PCC_WRITE
struct __pcc_algorithm_includes {
    template<class I1, class S1, class I2, class S2, class P1 = identity, class P2 = identity, class C = less,
             _PCC_FROM(I1, S1), _PCC_FROM(I2, S2)>
    constexpr bool operator()(I1 __first1, S1 __last1, I2 __first2, S2 __last2, C __c = C(), P1 __p1 = P1(),
                              P2 __p2 = P2()) const {
        for (; __first2 != __last2; ++__first1) {
            if (!(__first1 != __last1)
                || bool(std::__pcc_invoke(__c, std::__pcc_invoke(__p2, *__first2), std::__pcc_invoke(__p1, *__first1))))
                return false;
            if (!bool(std::__pcc_invoke(__c, std::__pcc_invoke(__p1, *__first1), std::__pcc_invoke(__p2, *__first2)))) ++__first2;
        }
        return true;
    }
    template<class R1, class R2, class P1 = identity, class P2 = identity, class C = less, _PCC_RANGE(R1), _PCC_RANGE(R2)>
    constexpr bool operator()(R1 &&__r1, R2 &&__r2, C __c = C(), P1 __p1 = P1(), P2 __p2 = P2()) const {
        return (*this)(ranges::begin(__r1), ranges::end(__r1), ranges::begin(__r2), ranges::end(__r2), std::move(__c),
                       std::move(__p1), std::move(__p2));
    }
};
_PCC_ALGORITHM(includes);

// [alg.min.max], [alg.clamp]
#define _PCC_EXTREME(name, second_better) \
    struct __pcc_algorithm_##name { \
        template<class T, class C = less, class P = identity> \
        constexpr const T &operator()(const T &__a, const T &__b, C __c = C(), P __p = P()) const { \
            return second_better ? __b : __a; \
        } \
        template<class T, class C = less, class P = identity> \
        constexpr T operator()(initializer_list<T> __list, C __c = C(), P __p = P()) const { \
            return *std::name##_element(__list.begin(), __list.end(), __pcc_projected<C, P, P>(__c, __p, __p)); \
        } \
        template<class R, class C = less, class P = identity, _PCC_RANGE_PAIR(R, C, P)> \
        constexpr range_value_t<remove_reference_t<R>> operator()(R &&__r, C __c = C(), P __p = P()) const { \
            auto __first = ranges::begin(__r); \
            auto __last = ranges::end(__r); \
            range_value_t<remove_reference_t<R>> __found = *__first; \
            while (++__first != __last) \
                if (__pcc_projected<C, P, P>(__c, __p, __p)(_PCC_EXTREME_##name)) __found = *__first; \
            return __found; \
        } \
    }; \
    _PCC_ALGORITHM(name);
#define _PCC_EXTREME_min *__first, __found
#define _PCC_EXTREME_max __found, *__first
_PCC_EXTREME(min, bool(std::__pcc_invoke(__c, std::__pcc_invoke(__p, __b), std::__pcc_invoke(__p, __a))))
_PCC_EXTREME(max, bool(std::__pcc_invoke(__c, std::__pcc_invoke(__p, __a), std::__pcc_invoke(__p, __b))))
#undef _PCC_EXTREME
#undef _PCC_EXTREME_min
#undef _PCC_EXTREME_max
struct __pcc_algorithm_minmax {
    template<class T, class C = less, class P = identity>
    constexpr minmax_result<const T &> operator()(const T &__a, const T &__b, C __c = C(), P __p = P()) const {
        if (bool(std::__pcc_invoke(__c, std::__pcc_invoke(__p, __b), std::__pcc_invoke(__p, __a))))
            return minmax_result<const T &>{__b, __a};
        return minmax_result<const T &>{__a, __b};
    }
    template<class T, class C = less, class P = identity>
    constexpr minmax_result<T> operator()(initializer_list<T> __list, C __c = C(), P __p = P()) const {
        pair<const T *, const T *> __ends
            = std::minmax_element(__list.begin(), __list.end(), __pcc_projected<C, P, P>(__c, __p, __p));
        return {*__ends.first, *__ends.second};
    }
    template<class R, class C = less, class P = identity, _PCC_RANGE_PAIR(R, C, P)>
    constexpr minmax_result<range_value_t<remove_reference_t<R>>> operator()(R &&__r, C __c = C(), P __p = P()) const {
        auto __first = ranges::begin(__r);
        auto __last = ranges::end(__r);
        __pcc_projected<C, P, P> __o(__c, __p, __p);
        minmax_result<range_value_t<remove_reference_t<R>>> __found = {*__first, *__first};
        while (++__first != __last) {
            if (__o(*__first, __found.min)) __found.min = *__first;
            if (!__o(*__first, __found.max)) __found.max = *__first;
        }
        return __found;
    }
};
_PCC_ALGORITHM(minmax);
struct __pcc_algorithm_clamp {
    template<class T, class P = identity, class C = less>
    constexpr const T &operator()(const T &__v, const T &__low, const T &__high, C __c = C(), P __p = P()) const {
        return bool(std::__pcc_invoke(__c, std::__pcc_invoke(__p, __v), std::__pcc_invoke(__p, __low))) ? __low
             : bool(std::__pcc_invoke(__c, std::__pcc_invoke(__p, __high), std::__pcc_invoke(__p, __v))) ? __high : __v;
    }
};
_PCC_ALGORITHM(clamp);

#undef _PCC_AS_IT_IS
#undef _PCC_FROM
#undef _PCC_FROM_TO
#undef _PCC_RANGE
#undef _PCC_RANGE_SEEN
#undef _PCC_RANGE_EACH
#undef _PCC_RANGE_PAIR
#undef _PCC_RANGE_VALUE
#undef _PCC_END
#undef _PCC_ALGORITHM
}
}
#endif
