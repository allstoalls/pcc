"""The builtin ``sentinel`` of CPython 3.15 (PEP 661).

A module that names ``sentinel`` without binding it imports the class from
here (pcc.frontends.python.builtin_function_values).
"""

from pcc.extern import c_int64, c_obj, extern

_finish_type = extern("py_sentinel_type_init", (c_obj,), c_int64)
_frame_module_name_at = extern("py_frame_module_name_at", (c_int64,), c_obj)


class sentinel:
    """Create a unique sentinel object with the given name."""

    __slots__ = ("__name", "__defined_in", "__shown")

    def __new__(cls, /, *args, **kwargs):
        count = len(args) + len(kwargs)
        if count > 2:
            kind = "arguments" if args else "keyword arguments"
            raise TypeError("sentinel() takes at most 2 " + kind + " (" + str(count) + " given)")
        if len(args) != 1:
            raise TypeError("sentinel() takes exactly 1 positional argument (" + str(len(args)) + " given)")
        repr = None
        if kwargs:
            for keyword in kwargs:
                if keyword != "repr":
                    raise TypeError("sentinel() got an unexpected keyword argument '" + keyword + "'")
            repr = kwargs["repr"]
        name = args[0]
        if type(name) is not str and not isinstance(name, str):
            actual = "None" if name is None else type(name).__name__
            raise TypeError("sentinel() argument 1 must be str, not " + actual)
        if repr is not None and not isinstance(repr, str):
            raise TypeError("sentinel() argument 'repr' must be str or None, not " + type(repr).__name__)
        self = object.__new__(cls)
        self.__name = name
        self.__shown = name if repr is None else repr
        self.__defined_in = _frame_module_name_at(1)
        return self

    def __init_subclass__(cls, **kwargs):
        raise TypeError("type 'sentinel' is not an acceptable base type")

    @property
    def __name__(self):
        return self.__name

    @__name__.setter
    def __name__(self, value):
        raise AttributeError("readonly attribute")

    @__name__.deleter
    def __name__(self):
        raise AttributeError("readonly attribute")

    @property
    def __module__(self):
        return self.__defined_in

    @__module__.setter
    def __module__(self, value):
        self.__defined_in = value

    @__module__.deleter
    def __module__(self):
        del self.__defined_in

    def __repr__(self):
        return self.__shown

    def __or__(self, other):
        from _typing_forms import Union

        return Union[self, other]

    def __ror__(self, other):
        from _typing_forms import Union

        return Union[other, self]

    def __copy__(self):
        return self

    def __deepcopy__(self, memo):
        return self

    def __reduce__(self):
        # Pickled by reference, as the global of its module.
        return self.__name


if _finish_type(sentinel) != 0:
    raise SystemError("sentinel type was not initialized")
