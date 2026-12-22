// Included next to each group of declarations and undefined by its caller.
// The message has static lifetime, even on the allocation failure path.
// The includer has already included <exception>, which provides the body macro.
#define _PCC_FIXED_EXCEPTION(_Type, _Base, _Text)                         \
class _Type : public _Base {                                             \
 public:                                                                 \
    _Type() noexcept _PCC_LIBRARY_BODY(: _Base() {})                     \
    _Type(const _Type &__other) noexcept                                 \
        _PCC_LIBRARY_BODY(: _Base(__other) {})                           \
    _Type &operator=(const _Type &__other) _PCC_LIBRARY_BODY({           \
        _Base *__base = this;                                            \
        __base->operator=(__other);                                      \
        return *this;                                                    \
    })                                                                   \
    ~_Type() override _PCC_LIBRARY_BODY({})                              \
    const char *what() const override _PCC_LIBRARY_BODY({ return _Text; }) \
};
