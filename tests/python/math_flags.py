"""The floating-point exceptions a math function's result fixes."""

_INVALID_DIVIDE_OVERFLOW = 0x0d
_UNDERFLOW = 0x10


def fixed_flags(flags, *results):
    """The flags of x86 ``flags`` that C fixes for the binary64 ``results``.

    C Annex F leaves unspecified whether a function raises an undeserved
    underflow, so the flag counts only next to a subnormal or zero result.
    """
    mask = _INVALID_DIVIDE_OVERFLOW
    if any(bits & 0x7ff0000000000000 == 0 for bits in results):
        mask |= _UNDERFLOW
    return flags & mask
