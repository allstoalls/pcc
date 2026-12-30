// C++20 [range.access], [range.range], [range.subrange] and [range.iter.ops],
// without concepts.
//
// Where the standard names a concept, a template here takes part in overload
// resolution only if the operations of that concept that need no more than an
// expression are there. Views and range adaptors are not provided.
#ifndef _PCC_CXX_RANGES_ACCESS
#define _PCC_CXX_RANGES_ACCESS

#pragma GCC system_header

#include <__pcc_addressof.h>
#include <cstddef>
#include <initializer_list>
#include <__pcc_iterator.h>
#include <__pcc_projection.h>
#include <type_traits>
#include <utility>

namespace std {

// [incrementable.traits], [readable.traits]: the types of iterator_traits, or the member types of
// a class that has too few of them for iterator_traits. Other types have none.
template<class I, class = void> struct __own_value {};
template<class I> struct __own_value<I, void_t<typename I::value_type>> { typedef typename I::value_type type; };
template<class I, class = void> struct __iterator_value : __own_value<I> {};
template<class I> struct __iterator_value<I, void_t<typename iterator_traits<I>::value_type>> {
    typedef typename iterator_traits<I>::value_type type;
};
template<class I, class = void> struct __own_difference {};
template<class I> struct __own_difference<I, void_t<typename I::difference_type>> {
    typedef typename I::difference_type type;
};
template<class I, class = void> struct __iterator_difference : __own_difference<I> {};
template<class I> struct __iterator_difference<I, void_t<typename iterator_traits<I>::difference_type>> {
    typedef typename iterator_traits<I>::difference_type type;
};
template<class T> using iter_value_t = typename __iterator_value<remove_cv_t<remove_reference_t<T>>>::type;
template<class T> using iter_difference_t = typename __iterator_difference<remove_cv_t<remove_reference_t<T>>>::type;
template<class T> using iter_reference_t = decltype(*std::declval<T &>());

namespace ranges {

struct view_base {};
template<class T> inline constexpr bool enable_view = is_base_of<view_base, T>::value;
template<class T> inline constexpr bool enable_borrowed_range = false;
template<class T> inline constexpr bool disable_sized_range = false;

// An iterator has `*i` and `++i`; a sentinel compares with it.
template<class I, class = void> inline constexpr bool __pcc_iterator = false;
template<class I>
inline constexpr bool __pcc_iterator<I, void_t<decltype(*std::declval<I &>()), decltype(++std::declval<I &>())>> = true;
template<class S, class I, class = void> inline constexpr bool __pcc_sentinel = false;
template<class S, class I>
inline constexpr bool __pcc_sentinel<S, I, void_t<decltype(*std::declval<I &>()), decltype(++std::declval<I &>()),
                                                  decltype(std::declval<const I &>() != std::declval<const S &>())>> = true;
template<class S, class I, class = void> inline constexpr bool __pcc_sized_sentinel = false;
template<class S, class I>
inline constexpr bool __pcc_sized_sentinel<S, I, void_t<decltype(std::declval<const S &>() - std::declval<const I &>())>> = true;
template<class I, class Tag, class = void> inline constexpr bool __pcc_category = false;
template<class I, class Tag>
inline constexpr bool __pcc_category<I, Tag, void_t<typename iterator_traits<I>::iterator_category>>
    = is_base_of<Tag, typename iterator_traits<I>::iterator_category>::value;

// The candidates of a customization point, best first.
template<int N> struct __pcc_rank : __pcc_rank<N - 1> {};
template<> struct __pcc_rank<0> {};

// [range.access], [range.prim]. Each object is in a namespace of its own, so
// that it does not hide what argument-dependent lookup finds.
namespace __pcc_begin {
    void begin() = delete;
    template<class T, size_t N> constexpr T *__of(T (&__t)[N], __pcc_rank<2>) noexcept { return __t; }
    template<class T, enable_if_t<__pcc_iterator<decay_t<decltype(std::declval<T &>().begin())>>, int> = 0>
    constexpr auto __of(T &__t, __pcc_rank<1>) noexcept(noexcept(__t.begin())) -> decay_t<decltype(__t.begin())> {
        return __t.begin();
    }
    template<class T, enable_if_t<__pcc_iterator<decay_t<decltype(begin(std::declval<T &>()))>>, int> = 0>
    constexpr auto __of(T &__t, __pcc_rank<0>) noexcept(noexcept(begin(__t))) -> decay_t<decltype(begin(__t))> {
        return begin(__t);
    }
    struct __object {
        template<class T, enable_if_t<is_lvalue_reference<T>::value || enable_borrowed_range<remove_cv_t<T>>, int> = 0>
        constexpr auto operator()(T &&__t) const noexcept(noexcept(__pcc_begin::__of(__t, __pcc_rank<2>())))
            -> decltype(__pcc_begin::__of(__t, __pcc_rank<2>())) {
            return __pcc_begin::__of(__t, __pcc_rank<2>());
        }
    };
}
inline constexpr __pcc_begin::__object begin{};

template<class T> using iterator_t = decltype(ranges::begin(std::declval<T &>()));

namespace __pcc_end {
    void end() = delete;
    template<class T, size_t N> constexpr T *__of(T (&__t)[N], __pcc_rank<2>) noexcept { return __t + N; }
    template<class T, enable_if_t<__pcc_sentinel<decay_t<decltype(std::declval<T &>().end())>, iterator_t<T>>, int> = 0>
    constexpr auto __of(T &__t, __pcc_rank<1>) noexcept(noexcept(__t.end())) -> decay_t<decltype(__t.end())> {
        return __t.end();
    }
    template<class T, enable_if_t<__pcc_sentinel<decay_t<decltype(end(std::declval<T &>()))>, iterator_t<T>>, int> = 0>
    constexpr auto __of(T &__t, __pcc_rank<0>) noexcept(noexcept(end(__t))) -> decay_t<decltype(end(__t))> {
        return end(__t);
    }
    struct __object {
        template<class T, enable_if_t<is_lvalue_reference<T>::value || enable_borrowed_range<remove_cv_t<T>>, int> = 0>
        constexpr auto operator()(T &&__t) const noexcept(noexcept(__pcc_end::__of(__t, __pcc_rank<2>())))
            -> decltype(__pcc_end::__of(__t, __pcc_rank<2>())) {
            return __pcc_end::__of(__t, __pcc_rank<2>());
        }
    };
}
inline constexpr __pcc_end::__object end{};

template<class R> using sentinel_t = decltype(ranges::end(std::declval<R &>()));
template<class R> using range_difference_t = iter_difference_t<iterator_t<R>>;
template<class R> using range_value_t = iter_value_t<iterator_t<R>>;
template<class R> using range_reference_t = iter_reference_t<iterator_t<R>>;

template<class R, class = void> inline constexpr bool __pcc_range = false;
template<class R> inline constexpr bool __pcc_range<R, void_t<sentinel_t<remove_reference_t<R>>>> = true;

struct __pcc_cbegin {
    template<class T> constexpr auto operator()(const T &__t) const noexcept(noexcept(ranges::begin(__t)))
        -> decltype(ranges::begin(__t)) { return ranges::begin(__t); }
};
struct __pcc_cend {
    template<class T> constexpr auto operator()(const T &__t) const noexcept(noexcept(ranges::end(__t)))
        -> decltype(ranges::end(__t)) { return ranges::end(__t); }
};
inline constexpr __pcc_cbegin cbegin{};
inline constexpr __pcc_cend cend{};

namespace __pcc_size {
    void size() = delete;
    template<class T, size_t N> constexpr size_t __of(T (&)[N], __pcc_rank<3>) noexcept { return N; }
    template<class T, enable_if_t<!disable_sized_range<remove_cv_t<T>>
                                  && is_integral<decay_t<decltype(std::declval<T &>().size())>>::value, int> = 0>
    constexpr auto __of(T &__t, __pcc_rank<2>) noexcept(noexcept(__t.size())) -> decay_t<decltype(__t.size())> {
        return __t.size();
    }
    template<class T, enable_if_t<!disable_sized_range<remove_cv_t<T>>
                                  && is_integral<decay_t<decltype(size(std::declval<T &>()))>>::value, int> = 0>
    constexpr auto __of(T &__t, __pcc_rank<1>) noexcept(noexcept(size(__t))) -> decay_t<decltype(size(__t))> {
        return size(__t);
    }
    template<class T, enable_if_t<__pcc_sized_sentinel<sentinel_t<T>, iterator_t<T>>
                                  && __pcc_category<iterator_t<T>, forward_iterator_tag>, int> = 0>
    constexpr auto __of(T &__t, __pcc_rank<0>)
        -> make_unsigned_t<decltype(ranges::end(__t) - ranges::begin(__t))> {
        return static_cast<make_unsigned_t<decltype(ranges::end(__t) - ranges::begin(__t))>>(
            ranges::end(__t) - ranges::begin(__t));
    }
    struct __object {
        template<class T> constexpr auto operator()(T &&__t) const
            noexcept(noexcept(__pcc_size::__of(__t, __pcc_rank<3>()))) -> decltype(__pcc_size::__of(__t, __pcc_rank<3>())) {
            return __pcc_size::__of(__t, __pcc_rank<3>());
        }
    };
}
inline constexpr __pcc_size::__object size{};
template<class R> using range_size_t = decltype(ranges::size(std::declval<R &>()));

struct __pcc_ssize {
    template<class T> constexpr auto operator()(T &&__t) const
        -> common_type_t<ptrdiff_t, make_signed_t<decltype(ranges::size(__t))>> {
        return static_cast<common_type_t<ptrdiff_t, make_signed_t<decltype(ranges::size(__t))>>>(ranges::size(__t));
    }
};
inline constexpr __pcc_ssize ssize{};

namespace __pcc_empty {
    template<class T> constexpr auto __of(T &__t, __pcc_rank<2>) noexcept(noexcept(bool(__t.empty())))
        -> decltype(bool(__t.empty())) { return bool(__t.empty()); }
    template<class T> constexpr auto __of(T &__t, __pcc_rank<1>) noexcept(noexcept(ranges::size(__t)))
        -> decltype(ranges::size(__t) == 0) { return ranges::size(__t) == 0; }
    template<class T> constexpr auto __of(T &__t, __pcc_rank<0>)
        -> decltype(bool(ranges::begin(__t) == ranges::end(__t))) { return bool(ranges::begin(__t) == ranges::end(__t)); }
    struct __object {
        template<class T> constexpr auto operator()(T &&__t) const noexcept(noexcept(__pcc_empty::__of(__t, __pcc_rank<2>())))
            -> decltype(__pcc_empty::__of(__t, __pcc_rank<2>())) { return __pcc_empty::__of(__t, __pcc_rank<2>()); }
    };
}
inline constexpr __pcc_empty::__object empty{};

namespace __pcc_data {
    template<class T, enable_if_t<is_pointer<decay_t<decltype(std::declval<T &>().data())>>::value, int> = 0>
    constexpr auto __of(T &__t, __pcc_rank<1>) noexcept(noexcept(__t.data())) -> decay_t<decltype(__t.data())> {
        return __t.data();
    }
    // A pointer is the only iterator here that is known to be contiguous.
    template<class T, enable_if_t<is_pointer<iterator_t<T>>::value, int> = 0>
    constexpr auto __of(T &__t, __pcc_rank<0>) noexcept(noexcept(ranges::begin(__t))) -> iterator_t<T> {
        return ranges::begin(__t);
    }
    struct __object {
        template<class T, enable_if_t<is_lvalue_reference<T>::value || enable_borrowed_range<remove_cv_t<T>>, int> = 0>
        constexpr auto operator()(T &&__t) const noexcept(noexcept(__pcc_data::__of(__t, __pcc_rank<1>())))
            -> decltype(__pcc_data::__of(__t, __pcc_rank<1>())) { return __pcc_data::__of(__t, __pcc_rank<1>()); }
    };
}
inline constexpr __pcc_data::__object data{};
struct __pcc_cdata {
    template<class T> constexpr auto operator()(const T &__t) const noexcept(noexcept(ranges::data(__t)))
        -> decltype(ranges::data(__t)) { return ranges::data(__t); }
};
inline constexpr __pcc_cdata cdata{};

namespace __pcc_rbegin {
    template<class T> constexpr auto __of(T &__t, __pcc_rank<1>) -> decay_t<decltype(__t.rbegin())> {
        return __t.rbegin();
    }
    template<class T, enable_if_t<is_same<iterator_t<T>, sentinel_t<T>>::value
                                  && __pcc_category<iterator_t<T>, bidirectional_iterator_tag>, int> = 0>
    constexpr auto __of(T &__t, __pcc_rank<0>) -> reverse_iterator<iterator_t<T>> {
        return reverse_iterator<iterator_t<T>>(ranges::end(__t));
    }
    struct __object {
        template<class T, enable_if_t<is_lvalue_reference<T>::value || enable_borrowed_range<remove_cv_t<T>>, int> = 0>
        constexpr auto operator()(T &&__t) const -> decltype(__pcc_rbegin::__of(__t, __pcc_rank<1>())) {
            return __pcc_rbegin::__of(__t, __pcc_rank<1>());
        }
    };
}
namespace __pcc_rend {
    template<class T> constexpr auto __of(T &__t, __pcc_rank<1>) -> decay_t<decltype(__t.rend())> {
        return __t.rend();
    }
    template<class T, enable_if_t<is_same<iterator_t<T>, sentinel_t<T>>::value
                                  && __pcc_category<iterator_t<T>, bidirectional_iterator_tag>, int> = 0>
    constexpr auto __of(T &__t, __pcc_rank<0>) -> reverse_iterator<iterator_t<T>> {
        return reverse_iterator<iterator_t<T>>(ranges::begin(__t));
    }
    struct __object {
        template<class T, enable_if_t<is_lvalue_reference<T>::value || enable_borrowed_range<remove_cv_t<T>>, int> = 0>
        constexpr auto operator()(T &&__t) const -> decltype(__pcc_rend::__of(__t, __pcc_rank<1>())) {
            return __pcc_rend::__of(__t, __pcc_rank<1>());
        }
    };
}
inline constexpr __pcc_rbegin::__object rbegin{};
inline constexpr __pcc_rend::__object rend{};

// [range.dangling]
struct dangling {
    constexpr dangling() noexcept = default;
    template<class... Args> constexpr dangling(Args &&...) noexcept {}
};
template<class R> inline constexpr bool __pcc_borrowed
    = is_lvalue_reference<R>::value || enable_borrowed_range<remove_cv_t<remove_reference_t<R>>>;
template<class R> using borrowed_iterator_t = conditional_t<__pcc_borrowed<R>, iterator_t<remove_reference_t<R>>, dangling>;

// [range.iter.ops]
struct __pcc_advance {
    template<class I> constexpr void operator()(I &__i, iter_difference_t<I> __n) const { std::advance(__i, __n); }
    template<class I, class S, enable_if_t<__pcc_sentinel<S, I>, int> = 0>
    constexpr void operator()(I &__i, S __bound) const {
        if constexpr (is_assignable<I &, S>::value) __i = std::move(__bound);
        else if constexpr (__pcc_sized_sentinel<S, I>) std::advance(__i, __bound - __i);
        else while (__i != __bound) ++__i;
    }
    template<class I, class S, enable_if_t<__pcc_sentinel<S, I>, int> = 0>
    constexpr iter_difference_t<I> operator()(I &__i, iter_difference_t<I> __n, S __bound) const {
        if constexpr (__pcc_sized_sentinel<S, I>) {
            const iter_difference_t<I> __room = __bound - __i;
            if (__n >= 0 ? __n >= __room && __room >= 0 : __n <= __room && __room <= 0) {
                (*this)(__i, __bound);
                return __n - __room;
            }
            std::advance(__i, __n);
            return 0;
        } else {
            for (; __n > 0 && __i != __bound; --__n) ++__i;
            if constexpr (__pcc_category<I, bidirectional_iterator_tag>)
                for (; __n < 0 && __i != __bound; ++__n) --__i;
            return __n;
        }
    }
};
inline constexpr __pcc_advance advance{};
struct __pcc_distance {
    template<class I, class S, enable_if_t<__pcc_sentinel<S, I>, int> = 0>
    constexpr iter_difference_t<I> operator()(I __first, S __last) const {
        if constexpr (__pcc_sized_sentinel<S, I>) {
            return __last - __first;
        } else {
            iter_difference_t<I> __n = 0;
            for (; __first != __last; ++__first) ++__n;
            return __n;
        }
    }
    template<class R, enable_if_t<__pcc_range<R>, int> = 0> constexpr range_difference_t<remove_reference_t<R>> operator()(R &&__r) const {
        return (*this)(ranges::begin(__r), ranges::end(__r));
    }
};
inline constexpr __pcc_distance distance{};
struct __pcc_next {
    template<class I> constexpr I operator()(I __i) const { ++__i; return __i; }
    template<class I> constexpr I operator()(I __i, iter_difference_t<I> __n) const { ranges::advance(__i, __n); return __i; }
    template<class I, class S, enable_if_t<__pcc_sentinel<S, I>, int> = 0> constexpr I operator()(I __i, S __bound) const {
        ranges::advance(__i, __bound);
        return __i;
    }
    template<class I, class S, enable_if_t<__pcc_sentinel<S, I>, int> = 0>
    constexpr I operator()(I __i, iter_difference_t<I> __n, S __bound) const {
        ranges::advance(__i, __n, __bound);
        return __i;
    }
};
inline constexpr __pcc_next next{};
struct __pcc_prev {
    template<class I> constexpr I operator()(I __i) const { --__i; return __i; }
    template<class I> constexpr I operator()(I __i, iter_difference_t<I> __n) const { ranges::advance(__i, -__n); return __i; }
    template<class I> constexpr I operator()(I __i, iter_difference_t<I> __n, I __bound) const {
        ranges::advance(__i, -__n, __bound);
        return __i;
    }
};
inline constexpr __pcc_prev prev{};

// [range.subrange]
enum class subrange_kind : bool { unsized, sized };
template<class I, class S = I, subrange_kind K = __pcc_sized_sentinel<S, I> ? subrange_kind::sized : subrange_kind::unsized>
class subrange {
    I __begin;
    S __end;

public:
    constexpr subrange() : __begin(), __end() {}
    constexpr subrange(I __i, S __s) : __begin(std::move(__i)), __end(std::move(__s)) {}
    template<class R, enable_if_t<!is_same<decay_t<R>, subrange>::value && __pcc_borrowed<R> && __pcc_range<R>, int> = 0>
    constexpr subrange(R &&__r) : __begin(ranges::begin(__r)), __end(ranges::end(__r)) {}

    constexpr I begin() const { return __begin; }
    constexpr S end() const { return __end; }
    constexpr bool empty() const { return __begin == __end; }
    constexpr explicit operator bool() const { return !empty(); }
    constexpr make_unsigned_t<iter_difference_t<I>> size() const {
        static_assert(K == subrange_kind::sized, "the size of this subrange is not known");
        return static_cast<make_unsigned_t<iter_difference_t<I>>>(__end - __begin);
    }
    constexpr iter_reference_t<I> front() const { I __i = __begin; return *__i; }
    constexpr iter_reference_t<I> back() const { return *ranges::prev(ranges::next(__begin, __end)); }
    constexpr iter_reference_t<I> operator[](iter_difference_t<I> __n) const { return __begin[__n]; }
    constexpr subrange next(iter_difference_t<I> __n = 1) const {
        subrange __copy = *this;
        __copy.advance(__n);
        return __copy;
    }
    constexpr subrange prev(iter_difference_t<I> __n = 1) const {
        subrange __copy = *this;
        __copy.advance(-__n);
        return __copy;
    }
    constexpr subrange &advance(iter_difference_t<I> __n) {
        if (__n < 0) std::advance(__begin, __n);
        else ranges::advance(__begin, __n, __end);
        return *this;
    }
};
template<class I, class S, subrange_kind K> inline constexpr bool enable_borrowed_range<subrange<I, S, K>> = true;
template<class I, class S, subrange_kind K> inline constexpr bool enable_view<subrange<I, S, K>> = true;
template<class R> using borrowed_subrange_t
    = conditional_t<__pcc_borrowed<R>, subrange<iterator_t<remove_reference_t<R>>>, dangling>;

}
}
#endif
