// C++20 [iterator.concepts], [range.range], [range.refinements].
//
// The frontend has no concepts, so these are constants with the same names and
// arguments. They hold for the types that have the valid expressions with the
// required results; a program cannot use them as a constraint.
#ifndef _PCC_CXX_ITERATOR_CONCEPTS
#define _PCC_CXX_ITERATOR_CONCEPTS

#pragma GCC system_header

#include <__pcc_iterator.h>
#include <__pcc_projection.h>
#include <__pcc_ranges.h>
#include <type_traits>
#include <utility>

namespace std {

// [iterator.concepts.general]: iterator_concept, else iterator_category.
template<class I, class = void> struct __pcc_iterator_category { typedef typename I::iterator_category type; };
template<class I> struct __pcc_iterator_category<I, void_t<typename iterator_traits<I>::iterator_category>> {
    typedef typename iterator_traits<I>::iterator_category type;
};
template<class I, class = void> struct __pcc_iterator_tag : __pcc_iterator_category<I> {};
template<class I> struct __pcc_iterator_tag<I, void_t<typename I::iterator_concept>> { typedef typename I::iterator_concept type; };
template<class I, class Tag, class = void> inline constexpr bool __pcc_tagged = false;
template<class I, class Tag>
inline constexpr bool __pcc_tagged<I, Tag, void_t<typename __pcc_iterator_tag<I>::type>>
    = is_base_of<Tag, typename __pcc_iterator_tag<I>::type>::value;

template<class T> inline constexpr bool __pcc_movable
    = is_object<T>::value && is_move_constructible<T>::value && is_assignable<T &, T>::value;
template<class T> inline constexpr bool __pcc_regular
    = __pcc_movable<T> && is_copy_constructible<T>::value && is_assignable<T &, const T &>::value
      && is_default_constructible<T>::value;
template<class A, class B, class = void> inline constexpr bool __pcc_equal_with = false;
template<class A, class B>
inline constexpr bool __pcc_equal_with<A, B, void_t<decltype(bool(std::declval<const A &>() == std::declval<const B &>())),
                                                    decltype(bool(std::declval<const A &>() != std::declval<const B &>()))>> = true;

template<class I, class = void> inline constexpr bool weakly_incrementable = false;
template<class I>
inline constexpr bool weakly_incrementable<I, void_t<iter_difference_t<I>, decltype(++std::declval<I &>()),
                                                     decltype(std::declval<I &>()++)>>
    = __pcc_movable<I> && is_signed<iter_difference_t<I>>::value && is_same<decltype(++std::declval<I &>()), I &>::value;
template<class I, class = void> inline constexpr bool incrementable = false;
template<class I>
inline constexpr bool incrementable<I, enable_if_t<weakly_incrementable<I>>>
    = __pcc_regular<I> && __pcc_equal_with<I, I> && is_same<decltype(std::declval<I &>()++), I>::value;
template<class I, class = void> inline constexpr bool input_or_output_iterator = false;
template<class I>
inline constexpr bool input_or_output_iterator<I, void_t<decltype(*std::declval<I &>())>> = weakly_incrementable<I>;
template<class S, class I> inline constexpr bool sentinel_for
    = input_or_output_iterator<I> && __pcc_regular<S> && __pcc_equal_with<S, I>;
template<class S, class I, class = void> inline constexpr bool sized_sentinel_for = false;
template<class S, class I>
inline constexpr bool sized_sentinel_for<S, I, void_t<decltype(std::declval<const S &>() - std::declval<const I &>()),
                                                      decltype(std::declval<const I &>() - std::declval<const S &>())>>
    = sentinel_for<S, I>
      && is_same<decltype(std::declval<const S &>() - std::declval<const I &>()), iter_difference_t<I>>::value
      && is_same<decltype(std::declval<const I &>() - std::declval<const S &>()), iter_difference_t<I>>::value;

template<class I, class = void> inline constexpr bool input_iterator = false;
template<class I>
inline constexpr bool input_iterator<I, void_t<iter_value_t<I>, decltype(*std::declval<const I &>())>>
    = input_or_output_iterator<I> && __pcc_tagged<I, input_iterator_tag>
      && is_same<decltype(*std::declval<const I &>()), iter_reference_t<I>>::value;
template<class I> inline constexpr bool forward_iterator
    = input_iterator<I> && incrementable<I> && __pcc_tagged<I, forward_iterator_tag>;
template<class I, class = void> inline constexpr bool bidirectional_iterator = false;
template<class I>
inline constexpr bool bidirectional_iterator<I, void_t<decltype(--std::declval<I &>()), decltype(std::declval<I &>()--)>>
    = forward_iterator<I> && __pcc_tagged<I, bidirectional_iterator_tag>
      && is_same<decltype(--std::declval<I &>()), I &>::value && is_same<decltype(std::declval<I &>()--), I>::value;
template<class I, class = void> inline constexpr bool random_access_iterator = false;
template<class I>
inline constexpr bool random_access_iterator<I, void_t<
        decltype(bool(std::declval<const I &>() < std::declval<const I &>())),
        decltype(bool(std::declval<const I &>() > std::declval<const I &>())),
        decltype(bool(std::declval<const I &>() <= std::declval<const I &>())),
        decltype(bool(std::declval<const I &>() >= std::declval<const I &>())),
        decltype(std::declval<I &>() += std::declval<iter_difference_t<I>>()),
        decltype(std::declval<I &>() -= std::declval<iter_difference_t<I>>()),
        decltype(std::declval<const I &>() + std::declval<iter_difference_t<I>>()),
        decltype(std::declval<iter_difference_t<I>>() + std::declval<const I &>()),
        decltype(std::declval<const I &>() - std::declval<iter_difference_t<I>>()),
        decltype(std::declval<const I &>()[std::declval<iter_difference_t<I>>()])>>
    = bidirectional_iterator<I> && __pcc_tagged<I, random_access_iterator_tag> && sized_sentinel_for<I, I>
      && is_same<decltype(std::declval<I &>() += std::declval<iter_difference_t<I>>()), I &>::value
      && is_same<decltype(std::declval<I &>() -= std::declval<iter_difference_t<I>>()), I &>::value
      && is_same<decltype(std::declval<const I &>() + std::declval<iter_difference_t<I>>()), I>::value
      && is_same<decltype(std::declval<iter_difference_t<I>>() + std::declval<const I &>()), I>::value
      && is_same<decltype(std::declval<const I &>() - std::declval<iter_difference_t<I>>()), I>::value
      && is_same<decltype(std::declval<const I &>()[std::declval<iter_difference_t<I>>()]), iter_reference_t<I>>::value;
// A pointer is the only iterator here that is known to be contiguous.
template<class I> inline constexpr bool contiguous_iterator = is_pointer<I>::value && random_access_iterator<I>;

namespace ranges {
template<class R> inline constexpr bool range = __pcc_range<R>;
template<class R, class = void> inline constexpr bool sized_range = false;
template<class R> inline constexpr bool sized_range<R, void_t<range_size_t<R>>> = __pcc_range<R>;
template<class R, class = void> inline constexpr bool input_range = false;
template<class R> inline constexpr bool input_range<R, enable_if_t<__pcc_range<R>>> = input_iterator<iterator_t<R>>;
template<class R, class = void> inline constexpr bool forward_range = false;
template<class R> inline constexpr bool forward_range<R, enable_if_t<__pcc_range<R>>> = forward_iterator<iterator_t<R>>;
template<class R, class = void> inline constexpr bool bidirectional_range = false;
template<class R>
inline constexpr bool bidirectional_range<R, enable_if_t<__pcc_range<R>>> = bidirectional_iterator<iterator_t<R>>;
template<class R, class = void> inline constexpr bool random_access_range = false;
template<class R>
inline constexpr bool random_access_range<R, enable_if_t<__pcc_range<R>>> = random_access_iterator<iterator_t<R>>;
template<class R, class = void> inline constexpr bool contiguous_range = false;
template<class R>
inline constexpr bool contiguous_range<R, enable_if_t<__pcc_range<R>>> = contiguous_iterator<iterator_t<R>>;
template<class R, class = void> inline constexpr bool common_range = false;
template<class R>
inline constexpr bool common_range<R, enable_if_t<__pcc_range<R>>> = is_same<iterator_t<R>, sentinel_t<R>>::value;
}

}
#endif
