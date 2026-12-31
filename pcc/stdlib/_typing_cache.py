"""typing._tp_cache, which packages with special forms of their own use."""

import functools


def _tp_cache(func=None, /, *, typed=False):
    """A decorator that caches the results for hashable arguments."""
    def decorator(func):
        cached = functools.lru_cache(typed=typed)(func)

        @functools.wraps(func)
        def inner(*args, **kwds):
            try:
                return cached(*args, **kwds)
            except TypeError:
                pass  # An argument that cannot be hashed; a real error comes again below.
            return func(*args, **kwds)
        return inner

    if func is not None:
        return decorator(func)
    return decorator
