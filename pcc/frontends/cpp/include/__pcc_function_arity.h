/* std::function for one number of parameters. __pcc_function.h defines the
 * macros that name them, and includes this file once for each number. */

template<class _Fp, class _Rp _PCC_TYPES> struct __function_target<_Fp, _Rp(_PCC_SIGNATURE)> {
    static _Rp __invoke(void *__state _PCC_COMMA _PCC_PARAMETERS) {
        return (*static_cast<_Fp *>(__state))(_PCC_PASSED);
    }
    static void *__copy(const void *__state) { return new _Fp(*static_cast<const _Fp *>(__state)); }
    static void __destroy(void *__state) { delete static_cast<_Fp *>(__state); }
};

template<class _Rp _PCC_TYPES> class function<_Rp(_PCC_SIGNATURE)> {
public:
    typedef _Rp result_type;

    function() noexcept : __state(nullptr), __call(nullptr), __copy(nullptr), __destroy(nullptr) {}
    function(nullptr_t) noexcept : __state(nullptr), __call(nullptr), __copy(nullptr), __destroy(nullptr) {}
    template<class _Fp> function(const _Fp &__f) : __state(nullptr), __call(nullptr), __copy(nullptr), __destroy(nullptr) {
        if (__function_null<_Fp>::__test(__f))
            return;
        __state = new _Fp(__f);
        __call = &__function_target<_Fp, _Rp(_PCC_SIGNATURE)>::__invoke;
        __copy = &__function_target<_Fp, _Rp(_PCC_SIGNATURE)>::__copy;
        __destroy = &__function_target<_Fp, _Rp(_PCC_SIGNATURE)>::__destroy;
    }
    function(const function &__other)
        : __state(nullptr), __call(__other.__call), __copy(__other.__copy), __destroy(__other.__destroy) {
        if (__other.__state)
            __state = __copy(__other.__state);
    }
    function(function &&__other) noexcept
        : __state(__other.__state), __call(__other.__call), __copy(__other.__copy), __destroy(__other.__destroy) {
        __other.__state = nullptr;
        __other.__call = nullptr;
    }
    ~function() {
        if (__state)
            __destroy(__state);
    }

    function &operator=(const function &__other) {
        function __next(__other);
        swap(__next);
        return *this;
    }
    function &operator=(function &&__other) noexcept {
        function __next(static_cast<function &&>(__other));
        swap(__next);
        return *this;
    }
    function &operator=(nullptr_t) noexcept {
        function __next;
        swap(__next);
        return *this;
    }

    explicit operator bool() const noexcept { return __call != nullptr; }
    _Rp operator()(_PCC_PARAMETERS) const {
        if (!__call)
            throw bad_function_call();
        return __call(__state _PCC_COMMA _PCC_PASSED);
    }
    void swap(function &__other) noexcept {
        void *__s = __state;
        _Rp (*__i)(void * _PCC_COMMA _PCC_SIGNATURE) = __call;
        void *(*__c)(const void *) = __copy;
        void (*__d)(void *) = __destroy;
        __state = __other.__state;
        __call = __other.__call;
        __copy = __other.__copy;
        __destroy = __other.__destroy;
        __other.__state = __s;
        __other.__call = __i;
        __other.__copy = __c;
        __other.__destroy = __d;
    }

private:
    void *__state;
    _Rp (*__call)(void * _PCC_COMMA _PCC_SIGNATURE);
    void *(*__copy)(const void *);
    void (*__destroy)(void *);
};

#undef _PCC_COMMA
#undef _PCC_TYPES
#undef _PCC_SIGNATURE
#undef _PCC_PARAMETERS
#undef _PCC_PASSED
