"""The names of ``collections.abc``, under the module that defines them in
CPython; pcc's ``collections.abc`` holds the classes themselves."""

from collections.abc import *
from collections.abc import __all__

__name__ = "collections.abc"


def _check_methods(C, *methods):
    mro = C.__mro__
    for method in methods:
        for B in mro:
            if method in B.__dict__:
                if B.__dict__[method] is None:
                    return NotImplemented
                break
        else:
            return NotImplemented
    return True


def _frame_locals_proxy():
    from types import FrameLocalsProxyType  # a frame's f_locals is a dict here
    return FrameLocalsProxyType


def _coroutine():
    async def empty():
        pass
    made = empty()
    made.close()
    return type(made)


def _async_generator():
    async def empty():
        yield
    return type(empty())


# CPython makes these types when it imports the module; here each is found when
# a program asks for it.
_TYPES = {
    "GenericAlias": lambda: type(list[int]),
    "EllipsisType": lambda: type(...),
    "FunctionType": lambda: type(_check_methods),
    "bytes_iterator": lambda: type(iter(b"")),
    "bytearray_iterator": lambda: type(iter(bytearray())),
    "dict_keyiterator": lambda: type(iter({}.keys())),
    "dict_valueiterator": lambda: type(iter({}.values())),
    "dict_itemiterator": lambda: type(iter({}.items())),
    "list_iterator": lambda: type(iter([])),
    "list_reverseiterator": lambda: type(iter(reversed([]))),
    "range_iterator": lambda: type(iter(range(0))),
    "longrange_iterator": lambda: type(iter(range(1 << 1000))),
    "set_iterator": lambda: type(iter(set())),
    "str_iterator": lambda: type(iter("")),
    "tuple_iterator": lambda: type(iter(())),
    "zip_iterator": lambda: type(iter(zip())),
    "dict_keys": lambda: type({}.keys()),
    "dict_values": lambda: type({}.values()),
    "dict_items": lambda: type({}.items()),
    "mappingproxy": lambda: type(type.__dict__),
    "framelocalsproxy": _frame_locals_proxy,
    "generator": lambda: type((lambda: (yield))()),
    "coroutine": _coroutine,
    "async_generator": _async_generator,
}


def __getattr__(name):
    make = _TYPES.get(name)
    if make is None:
        raise AttributeError(f"module 'collections.abc' has no attribute {name!r}")
    return make()
