// C++17 [func.wrap.func]: std::function.
//
// A function owns its target on the heap, and three functions that call, copy
// and destroy it. target_type is not provided.
#ifndef _PCC_CXX_FUNCTION
#define _PCC_CXX_FUNCTION

#pragma GCC system_header

#include <__pcc_fixed_exception.h>
#include <__pcc_invoke.h>
#include <__pcc_reference_wrapper.h>
#include <cstddef>
#include <exception>
#include <type_traits>
#include <utility>

namespace std {

_PCC_FIXED_EXCEPTION(bad_function_call, exception, "std::bad_function_call")
#undef _PCC_FIXED_EXCEPTION

// The layout is not that of another standard library.
inline namespace __pcc {

template<class> class function;

// What a function does with a target of type F.
template<class F, class R, class... Args> struct __function_target {
    static R __invoke(void *__state, Args &&...__args) {
        if constexpr (is_void<R>::value)
            std::__pcc_invoke(*static_cast<F *>(__state), std::forward<Args>(__args)...);
        else
            return std::__pcc_invoke(*static_cast<F *>(__state), std::forward<Args>(__args)...);
    }
    static void *__copy(const void *__state) { return new F(*static_cast<const F *>(__state)); }
    static void __destroy(void *__state) { delete static_cast<F *>(__state); }
};

// A target that is a null pointer, also to a member function, or an empty function makes an empty function.
template<class F> struct __pcc_no_target {
    static bool __test(const F &) { return false; }
};
template<class F> struct __pcc_no_target<F *> {
    static bool __test(F *__f) { return __f == nullptr; }
};
template<class R, class C, class... A> struct __pcc_no_target<R (C::*)(A...)> {
    static bool __test(R (C::*__f)(A...)) { return __f == nullptr; }
};
template<class R, class C, class... A> struct __pcc_no_target<R (C::*)(A...) const> {
    static bool __test(R (C::*__f)(A...) const) { return __f == nullptr; }
};
template<class S> struct __pcc_no_target<function<S> > {
    static bool __test(const function<S> &__f) { return !__f; }
};

template<class R, class... Args> class function<R(Args...)> {
public:
    using result_type = R;

    function() noexcept : __state(nullptr), __call(nullptr), __copy(nullptr), __destroy(nullptr) {}
    function(nullptr_t) noexcept : __state(nullptr), __call(nullptr), __copy(nullptr), __destroy(nullptr) {}
    template<class F, class = enable_if_t<!is_same<F, function>::value && is_invocable_r<R, F &, Args...>::value> >
    function(F __f) : __state(nullptr), __call(nullptr), __copy(nullptr), __destroy(nullptr) {
        if (__pcc_no_target<F>::__test(__f)) return;
        __state = new F(std::move(__f));
        __call = &__function_target<F, R, Args...>::__invoke;
        __copy = &__function_target<F, R, Args...>::__copy;
        __destroy = &__function_target<F, R, Args...>::__destroy;
    }
    function(const function &__other)
        : __state(nullptr), __call(__other.__call), __copy(__other.__copy), __destroy(__other.__destroy) {
        if (__other.__state) __state = __copy(__other.__state);
    }
    function(function &&__other) noexcept
        : __state(__other.__state), __call(__other.__call), __copy(__other.__copy), __destroy(__other.__destroy) {
        __other.__state = nullptr;
        __other.__call = nullptr;
    }
    ~function() {
        if (__state) __destroy(__state);
    }

    function &operator=(const function &__other) {
        function(__other).swap(*this);
        return *this;
    }
    function &operator=(function &&__other) noexcept {
        function(std::move(__other)).swap(*this);
        return *this;
    }
    function &operator=(nullptr_t) noexcept {
        function().swap(*this);
        return *this;
    }
    template<class F, class = enable_if_t<!is_same<decay_t<F>, function>::value
                                          && is_invocable_r<R, decay_t<F> &, Args...>::value> >
    function &operator=(F &&__f) {
        function(std::forward<F>(__f)).swap(*this);
        return *this;
    }
    template<class F> function &operator=(reference_wrapper<F> __f) noexcept {
        function(__f).swap(*this);
        return *this;
    }

    void swap(function &__other) noexcept {
        std::swap(__state, __other.__state);
        std::swap(__call, __other.__call);
        std::swap(__copy, __other.__copy);
        std::swap(__destroy, __other.__destroy);
    }
    explicit operator bool() const noexcept { return __call != nullptr; }
    R operator()(Args... __args) const {
        if (!__call) throw bad_function_call();
        return __call(__state, std::forward<Args>(__args)...);
    }

    // The function that destroys a target tells its type.
    template<class T> T *target() noexcept {
        return __state && __destroy == &__function_target<T, R, Args...>::__destroy ? static_cast<T *>(__state) : nullptr;
    }
    template<class T> const T *target() const noexcept {
        return __state && __destroy == &__function_target<T, R, Args...>::__destroy ? static_cast<const T *>(__state) : nullptr;
    }

private:
    void *__state;
    R (*__call)(void *, Args &&...);
    void *(*__copy)(const void *);
    void (*__destroy)(void *);
};

// [func.wrap.func.con]/12: the signature of the only operator() of a class, without its qualifiers.
template<class> struct __pcc_call_signature {};
template<class R, class C, class... A> struct __pcc_call_signature<R (C::*)(A...)> { using type = R(A...); };
template<class R, class C, class... A> struct __pcc_call_signature<R (C::*)(A...) const> { using type = R(A...); };
template<class R, class C, class... A> struct __pcc_call_signature<R (C::*)(A...) noexcept> {
    using type = R(A...);
};
template<class R, class C, class... A> struct __pcc_call_signature<R (C::*)(A...) const noexcept> {
    using type = R(A...);
};

template<class R, class... Args> function(R (*)(Args...)) -> function<R(Args...)>;
template<class F, class S = typename __pcc_call_signature<decltype(&F::operator())>::type> function(F) -> function<S>;

template<class R, class... Args> inline bool operator==(const function<R(Args...)> &__f, nullptr_t) noexcept { return !__f; }
#if __cplusplus < 202002L
template<class R, class... Args> inline bool operator==(nullptr_t, const function<R(Args...)> &__f) noexcept { return !__f; }
template<class R, class... Args> inline bool operator!=(const function<R(Args...)> &__f, nullptr_t) noexcept { return bool(__f); }
template<class R, class... Args> inline bool operator!=(nullptr_t, const function<R(Args...)> &__f) noexcept { return bool(__f); }
#endif
template<class R, class... Args> inline void swap(function<R(Args...)> &__f, function<R(Args...)> &__g) noexcept {
    __f.swap(__g);
}

}
}

#endif
