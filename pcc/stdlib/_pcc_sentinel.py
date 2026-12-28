"""The builtin ``sentinel`` of CPython 3.15 (PEP 661).

A module that names ``sentinel`` without binding it imports the class from
here (pcc.frontends.python.builtin_function_values).
"""

from pcc.extern import c_int64, c_obj, extern

_finish_type = extern("py_builtin_type_init", (c_obj,), c_int64)
_frame_globals_at = extern("py_frame_globals_at", (c_int64,), c_obj)


class sentinel:
    """Create a unique sentinel object with the given name."""

    __slots__ = ("__name", "__defined_in", "__shown", "__weakref__")

    def __new__(cls, /, *args, repr=None, **kwargs):
        if len(args) > 1 or not args and not kwargs:
            count = len(args) + (repr is not None)
            if count > 2:
                raise TypeError("sentinel() takes at most 2 arguments (" + str(count) + " given)")
            raise TypeError("sentinel() takes exactly 1 positional argument (" + str(len(args)) + " given)")
        for keyword in kwargs:
            raise TypeError("sentinel() got an unexpected keyword argument '" + keyword + "'")
        name = args[0]
        if type(name) is not str and not isinstance(name, str):
            raise TypeError("sentinel() argument 1 must be str, not " + type(name).__name__)
        if repr is not None and not isinstance(repr, str):
            raise TypeError("sentinel() argument 'repr' must be str or None, not " + type(repr).__name__)
        self = object.__new__(cls)
        self.__name = name
        self.__shown = name if repr is None else repr
        namespace = _frame_globals_at(1)
        self.__defined_in = None if namespace is None else dict.get(namespace, "__name__")
        return self

    def __init_subclass__(cls, **kwargs):
        raise TypeError("type 'sentinel' is not an acceptable base type")

    @property
    def __name__(self):
        return self.__name

    def __getattribute__(self, name):
        # The class has a __module__ of its own, which hides a property.
        if name == "__module__":
            return self.__defined_in
        return object.__getattribute__(self, name)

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


sentinel.__module__ = "builtins"
if _finish_type(sentinel) != 0:
    raise SystemError("sentinel type was not initialized")
