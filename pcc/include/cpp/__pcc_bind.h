// N4659 [func.bind], [func.bind.bind]. Non-volatile bind expressions.
#ifndef _PCC_CXX_BIND
#define _PCC_CXX_BIND
#pragma GCC system_header

#include <__pcc_invoke.h>
#include <__pcc_reference_wrapper.h>
#include <tuple>

namespace std {
template<int I> struct __pcc_placeholder {};
namespace placeholders {
inline constexpr __pcc_placeholder<1> _1{};
inline constexpr __pcc_placeholder<2> _2{};
inline constexpr __pcc_placeholder<3> _3{};
inline constexpr __pcc_placeholder<4> _4{};
inline constexpr __pcc_placeholder<5> _5{};
inline constexpr __pcc_placeholder<6> _6{};
inline constexpr __pcc_placeholder<7> _7{};
inline constexpr __pcc_placeholder<8> _8{};
inline constexpr __pcc_placeholder<9> _9{};
inline constexpr __pcc_placeholder<10> _10{};
}

template<class T> struct is_placeholder : integral_constant<int, 0> {};
template<int I> struct is_placeholder<__pcc_placeholder<I>> : integral_constant<int, I> {};
template<class T> struct is_placeholder<const T> : is_placeholder<T> {};
template<class T> struct is_placeholder<volatile T> : is_placeholder<T> {};
template<class T> struct is_placeholder<const volatile T> : is_placeholder<T> {};
template<class T> inline constexpr int is_placeholder_v = is_placeholder<T>::value;

template<class F, class Bound> class __pcc_binder;
template<class T> struct is_bind_expression : false_type {};
template<class F, class B> struct is_bind_expression<__pcc_binder<F, B>> : true_type {};
template<class T> struct is_bind_expression<const T> : is_bind_expression<T> {};
template<class T> struct is_bind_expression<volatile T> : is_bind_expression<T> {};
template<class T> struct is_bind_expression<const volatile T> : is_bind_expression<T> {};
template<class T> inline constexpr bool is_bind_expression_v = is_bind_expression<T>::value;

// The four cases of [func.bind.bind]/10. Keep the call arguments in a
// tuple of references so repeated placeholders address the same object.
template<class T, int I = is_placeholder<T>::value, bool Nested = is_bind_expression<T>::value>
struct __pcc_bind_arg {
    template<class V, class A>
    static auto get(V &, A &a) -> decltype(std::get<I - 1>(std::move(a))) {
        return std::get<I - 1>(std::move(a));
    }
};
template<class T> struct __pcc_bind_arg<T, 0, false> {
    template<class V, class A> static V &get(V &v, A &) { return v; }
};
template<class T> struct __pcc_bind_arg<reference_wrapper<T>, 0, false> {
    template<class V, class A> static T &get(V &v, A &) { return v.get(); }
};
template<class T> struct __pcc_bind_arg<T, 0, true> {
    template<class V, class A>
    static auto get(V &v, A &a) -> decltype(std::apply(v, std::move(a))) {
        return std::apply(v, std::move(a));
    }
};
template<size_t I, class B, class A>
auto __pcc_bound(B &b, A &a) -> decltype(__pcc_bind_arg<tuple_element_t<I, remove_cv_t<B>>>::get(std::get<I>(b), a)) {
    return __pcc_bind_arg<tuple_element_t<I, remove_cv_t<B>>>::get(std::get<I>(b), a);
}
template<class F, class B, class A, size_t... I>
auto __pcc_bind_call(F &f, B &b, A &&a, index_sequence<I...>)
    -> decltype(std::__pcc_invoke(f, std::__pcc_bound<I>(b, a)...)) {
    return std::__pcc_invoke(f, std::__pcc_bound<I>(b, a)...);
}
template<class F, class Bound> class __pcc_binder {
    F fn;
    Bound bound;
    using indices = make_index_sequence<tuple_size<Bound>::value>;
public:
    template<class G, class... B>
    __pcc_binder(int, G &&g, B &&...b) : fn(std::forward<G>(g)), bound(std::forward<B>(b)...) {}
    template<class... A> auto operator()(A &&...a)
        -> decltype(std::__pcc_bind_call(fn, bound, std::forward_as_tuple(std::forward<A>(a)...), indices{})) {
        return std::__pcc_bind_call(fn, bound, std::forward_as_tuple(std::forward<A>(a)...), indices{});
    }
    template<class... A> auto operator()(A &&...a) const
        -> decltype(std::__pcc_bind_call(fn, bound, std::forward_as_tuple(std::forward<A>(a)...), indices{})) {
        return std::__pcc_bind_call(fn, bound, std::forward_as_tuple(std::forward<A>(a)...), indices{});
    }
};
template<class F, class... B>
__pcc_binder<decay_t<F>, tuple<decay_t<B>...>> bind(F &&fn, B &&...bound) {
    using result = __pcc_binder<decay_t<F>, tuple<decay_t<B>...>>;
    return result(0, std::forward<F>(fn), std::forward<B>(bound)...);
}
} // namespace std
#endif
