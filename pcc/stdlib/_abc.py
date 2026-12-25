"""Module contains faster C implementation of abc.ABCMeta"""
# The functions are the runtime's (pcc/runtime/py/py_abc_runtime.py), and abc
# has the same ones.

from abc import (
    _abc_init,
    _abc_instancecheck,
    _abc_register,
    _abc_subclasscheck,
    _get_dump,
    _reset_caches,
    _reset_registry,
    get_cache_token,
)
