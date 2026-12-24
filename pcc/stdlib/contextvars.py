"""Context variables: CPython's Lib/contextvars.py over ``_contextvars``.

CPython's file also registers Context as a collections.abc.Mapping, which
would link that package into every program with a context variable.
"""
from _contextvars import Context, ContextVar, Token, copy_context


__all__ = ('Context', 'ContextVar', 'Token', 'copy_context')
