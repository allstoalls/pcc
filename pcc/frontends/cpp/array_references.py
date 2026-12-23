"""Array arguments of reference parameters, N4659 [dcl.ref], [temp.deduct.call], [over.ics.ref].

A by-value parameter takes the pointer that an array decays to. A reference
parameter refers to the array itself: a template deduces the array type from
it, and the call binds the array object. The decayed argument therefore keeps
the lvalue it came from, and overload resolution sees both types.
"""
from pcc.frontends.cpp.types import PointerType, array_type


class ArrayArgument(PointerType):
    """The type of a decayed array argument, for overload resolution only."""

    def __init__(self, array):
        super().__init__(array.element)
        self.array = array


def argument_types(arguments):
    """The types that overload resolution sees for these argument expressions."""
    return [argument.dtype if argument.array_object is None else ArrayArgument(argument.array_object.dtype)
            for argument in arguments]


def separate(arguments):
    """(types, arrays): the decayed types, and the array type of each array argument or None."""
    arrays = [getattr(argument, "array", None) if isinstance(argument, ArrayArgument) else None
              for argument in arguments]
    return [argument if array is None else PointerType(array.element)
            for argument, array in zip(arguments, arrays)], arrays


def source_type(decayed, array, destination):
    """The type that initializes `destination`, a reference."""
    return array if array is not None and array_type(destination.referent) else decayed


def compare(decayed, array, first, second, types):
    """[over.ics.rank]/3.2: rank two parameters for an array argument.

    An array-to-pointer conversion takes no part in the comparison, so binding
    the array is as good as passing its pointer, and better than a pointer
    that also gains a qualifier or another type. Returns None where neither
    parameter refers to an array.
    """
    from pcc.frontends.cpp import references
    from pcc.frontends.cpp.types import ReferenceType
    refers = [isinstance(dtype, ReferenceType) and array_type(dtype.referent) for dtype in (first, second)]
    if not any(refers):
        return None
    if all(refers):
        return references.compare(array, first, second, types)
    exact = [decayed if refer else dtype for refer, dtype in zip(refers, (first, second))]
    return references.compare(decayed, exact[0], exact[1], types)


def referenced(expression, destination):
    """The array lvalue that this decayed argument came from, if the reference refers to an array."""
    return expression.array_object if expression.array_object is not None and array_type(
        destination.referent) else expression
