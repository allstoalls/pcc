"""typing's aliases of the classes of contextlib, as run-time values."""

import contextlib

from _typing_forms import _SpecialGenericAlias

ContextManager = _SpecialGenericAlias(
    contextlib.AbstractContextManager, 2, name="ContextManager", defaults=(bool | None,))
AsyncContextManager = _SpecialGenericAlias(
    contextlib.AbstractAsyncContextManager, 2, name="AsyncContextManager", defaults=(bool | None,))
