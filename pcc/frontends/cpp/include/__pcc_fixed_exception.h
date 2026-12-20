// Included next to each group of declarations and undefined by its caller.
// The message has static lifetime, even on the allocation failure path.
#define _PCC_FIXED_EXCEPTION(_Type, _Base, _Text)                         \
class _Type : public _Base {                                             \
 public:                                                                 \
    _Type() noexcept : _Base() {}                                        \
    _Type(const _Type &__other) noexcept : _Base(__other) {}             \
    _Type &operator=(const _Type &__other) {                             \
        _Base *__base = this;                                            \
        __base->operator=(__other);                                      \
        return *this;                                                    \
    }                                                                    \
    ~_Type() override {}                                                 \
    const char *what() const override { return _Text; }                  \
};
