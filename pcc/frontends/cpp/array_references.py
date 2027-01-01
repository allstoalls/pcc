"""Array and function arguments of reference parameters, N4659 [dcl.ref], [temp.deduct.call], [over.ics.ref].

A by-value parameter takes the pointer that an array or a function decays to.
A reference parameter refers to the array or function itself: a template
deduces its type, and the call binds it. The decayed argument therefore keeps
the lvalue or xvalue it came from, and overload resolution sees both types.
"""
from pcc.frontends.cpp.types import PointerType, array_type, function_type


class ArrayArgument(PointerType):
    """The type of a decayed argument, for overload resolution only."""

    def __init__(self, array, lvalue=True):
        super().__init__(array if function_type(array) else array.element)
        self.array, self.lvalue = array, lvalue


def _decays(dtype):
    return array_type(dtype) or function_type(dtype)


def argument_type(argument):
    """The type that overload resolution sees for this argument expression."""
    # A braced initializer retains its original clauses for list and array
    # initialization. A by-value deduction guide still sees the decayed
    # type, while a reference candidate can bind the very same clause.
    if _decays(argument.dtype):
        return ArrayArgument(argument.dtype, argument.lvalue)
    return argument.dtype if argument.array_object is None else ArrayArgument(
        argument.array_object.dtype, argument.array_object.xvalue_object is None)


def argument_types(arguments):
    return [argument_type(argument) for argument in arguments]


def lvalue_arrays(arguments):
    """Which arguments are lvalues of an array or function type."""
    return [isinstance(argument, ArrayArgument) and argument.lvalue for argument in arguments]


def separate(arguments):
    """(types, arrays): the decayed types, and the array type of each array argument or None."""
    arrays = [getattr(argument, "array", None) if isinstance(argument, ArrayArgument) else None
              for argument in arguments]
    return [argument if array is None else PointerType(argument.pointee)
            for argument, array in zip(arguments, arrays)], arrays


def source_type(decayed, array, destination):
    """The type that initializes `destination`, a reference."""
    return array if array is not None and _decays(destination.referent) else decayed


def compare(decayed, array, first, second, types):
    """[over.ics.rank]/3.2: rank two parameters for an array or function argument.

    An array-to-pointer conversion takes no part in the comparison, so binding
    the array is as good as passing its pointer, and better than a pointer
    that also gains a qualifier or another type. Returns None where neither
    parameter refers to an array.
    """
    from pcc.frontends.cpp import references
    from pcc.frontends.cpp.types import ReferenceType
    refers = [isinstance(dtype, ReferenceType) and _decays(dtype.referent) for dtype in (first, second)]
    if not any(refers):
        return None
    if all(refers):
        return references.compare(array, first, second, types)
    exact = [decayed if refer else dtype for refer, dtype in zip(refers, (first, second))]
    return references.compare(decayed, exact[0], exact[1], types)


def referenced(expression, destination):
    """The array or function that this decayed argument came from, if the reference refers to an array or function."""
    return expression.array_object if expression.array_object is not None and _decays(
        destination.referent) else expression
