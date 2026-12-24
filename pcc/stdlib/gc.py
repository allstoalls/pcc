"""This module provides access to the garbage collector for reference cycles.

enable() -- Enable automatic garbage collection.
disable() -- Disable automatic garbage collection.
isenabled() -- Returns true if automatic collection is enabled.
collect() -- Do a full collection right now.
get_count() -- Return the current collection counts.
get_stats() -- Return list of dictionaries containing per-generation stats.
set_debug() -- Set debugging flags.
get_debug() -- Get debugging flags.
set_threshold() -- Set the collection thresholds.
get_threshold() -- Return the current collection thresholds.
get_objects() -- Return a list of all objects tracked by the collector.
is_tracked() -- Returns true if a given object is tracked.
is_finalized() -- Returns true if a given object has been already finalized.
get_referrers() -- Return the list of objects that refer to an object.
get_referents() -- Return the list of objects that an object refers to.
freeze() -- Freeze all tracked objects and ignore them for future collections.
unfreeze() -- Unfreeze all objects in the permanent generation.
get_freeze_count() -- Return the number of objects in the permanent generation.
"""

from __future__ import annotations

import gc as _native_gc
from operator import index as _index

from pcc.extern import c_int32, c_int64, c_obj, c_str, extern

# The compiler sends a call with arguments it cannot check here, so these two
# call the runtime directly.
_collect: "extern" = extern("pcc_gc_collect", (c_int32,), c_int64)
_set_threshold: "extern" = extern("py_gc_set_threshold", (c_int32, c_int32, c_int32), None)
_publish_builtin: "extern" = extern("py_builtin_function_publish_in", (c_obj, c_str, c_str, c_str), c_obj)

DEBUG_STATS = 1
DEBUG_COLLECTABLE = 2
DEBUG_UNCOLLECTABLE = 4
DEBUG_SAVEALL = 32
DEBUG_LEAK = 38

# The runtime calls these around each collection it is asked for.
callbacks = _native_gc.callbacks
# Finalizers do not block a cycle, so nothing is uncollectable.
garbage = []
_debug = 0


def _c_int(value, message="Python int too large to convert to C int"):
    number = _index(value)
    if not -2147483648 <= number <= 2147483647:
        raise OverflowError(message)
    return number


def collect(generation=2):
    """Run the garbage collector.

    With no arguments, run a full collection.  The optional argument
    may be an integer specifying which generation to collect.  A ValueError
    is raised if the generation number is invalid.

    The number of unreachable objects is returned."""
    generation = _c_int(generation)
    if not 0 <= generation <= 2:
        raise ValueError("invalid generation")
    return _collect(generation)


def enable():
    """Enable automatic garbage collection."""
    _native_gc.enable()


def disable():
    """Disable automatic garbage collection."""
    _native_gc.disable()


def isenabled():
    """Returns true if automatic garbage collection is enabled."""
    return _native_gc.isenabled()


def get_count():
    """Return a three-tuple of the current collection counts."""
    return _native_gc.get_count()


def get_stats():
    """Return a list of dictionaries containing per-generation statistics."""
    return _native_gc.get_stats()


def get_threshold():
    """Return the current collection thresholds."""
    return _native_gc.get_threshold()


def set_threshold(*thresholds):
    """set_threshold(threshold0, [threshold1, [threshold2]])
    Set the collection thresholds (the collection frequency).

    Setting 'threshold0' to zero disables collection."""
    if not 1 <= len(thresholds) <= 3:
        raise TypeError("gc.set_threshold requires 1 to 3 arguments")
    numbers = [_threshold(value) for value in thresholds]
    numbers += [-1] * (3 - len(numbers))  # keeps the present value
    _set_threshold(numbers[0], numbers[1], numbers[2])


def _threshold(value):
    number = _index(value)
    if number > 2147483647:
        raise OverflowError("signed integer is greater than maximum")
    if number < -2147483648:
        raise OverflowError("signed integer is less than minimum")
    return number


def get_debug():
    """Get the garbage collection debugging flags."""
    return _debug


def set_debug(flags, /):
    """Set the garbage collection debugging flags.

      flags
        An integer that can have the following bits turned on:
          DEBUG_STATS - Print statistics during collection.
          DEBUG_COLLECTABLE - Print collectable objects found.
          DEBUG_UNCOLLECTABLE - Print unreachable but uncollectable objects
            found.
          DEBUG_SAVEALL - Save objects to gc.garbage rather than freeing them.
          DEBUG_LEAK - Debug leaking programs (everything but STATS).

    Debugging information is written to sys.stderr."""
    global _debug
    flags = _c_int(flags)
    if flags & (DEBUG_STATS | DEBUG_COLLECTABLE | DEBUG_SAVEALL):
        raise NotImplementedError("gc.set_debug: pcc's collectors have no debugging output and save no objects")
    _debug = flags


def get_objects(generation=None):
    """Return a list of objects tracked by the collector (excluding the list returned).

      generation
        Generation to extract the objects from.

    If generation is not None, return only the objects tracked by the
    collector that are in that generation."""
    if generation is None:
        return _native_gc.get_objects()
    if not hasattr(type(generation), "__index__"):
        raise TypeError("argument should be integer or None, not '" + type(generation).__name__ + "'")
    generation = _index(generation)
    if not -9223372036854775808 <= generation <= 9223372036854775807:
        raise OverflowError("cannot fit 'int' into an index-sized integer")
    if generation >= 3:
        raise ValueError("generation parameter must be less than the number of available generations (3)")
    # pcc keeps an object's age only while a collection runs: all are in the
    # oldest generation.
    return _native_gc.get_objects() if generation in (-1, 2) else []


def get_referents(*objs):
    """Return the list of objects that are directly referred to by 'objs'."""
    found = []
    for one in objs:
        found.extend(_native_gc.get_referents(one))
    return found


def get_referrers(*objs):
    """Return the list of objects that directly refer to any of 'objs'."""
    found = []
    for one in objs:
        for owner in _native_gc.get_referrers(one):
            if owner is not objs and not any(owner is seen for seen in found):
                found.append(owner)
    return found


def is_tracked(obj, /):
    """Returns true if the object is tracked by the garbage collector.

    Simple atomic objects will return false."""
    return _native_gc.is_tracked(obj)


def is_finalized(obj, /):
    """Returns true if the object has been already finalized by the GC."""
    return _native_gc.is_finalized(obj)


def freeze():
    """Freeze all current tracked objects and ignore them for future collections.

    This can be used before a POSIX fork() call to make the gc copy-on-write
    friendly.
    Note: collection before a POSIX fork() call may free pages for future
    allocation which can cause copy-on-write."""
    _native_gc.freeze()


def unfreeze():
    """Unfreeze all objects in the permanent generation.

    Put all objects in the permanent generation back into oldest generation."""
    _native_gc.unfreeze()


def get_freeze_count():
    """Return the number of objects in the permanent generation."""
    return _native_gc.get_freeze_count()


_publish_builtin(collect, "gc", "collect", "gc.collect")
_publish_builtin(enable, "gc", "enable", "gc.enable")
_publish_builtin(disable, "gc", "disable", "gc.disable")
_publish_builtin(isenabled, "gc", "isenabled", "gc.isenabled")
_publish_builtin(get_count, "gc", "get_count", "gc.get_count")
_publish_builtin(get_stats, "gc", "get_stats", "gc.get_stats")
_publish_builtin(get_threshold, "gc", "get_threshold", "gc.get_threshold")
_publish_builtin(set_threshold, "gc", "set_threshold", "gc.set_threshold")
_publish_builtin(get_debug, "gc", "get_debug", "gc.get_debug")
_publish_builtin(set_debug, "gc", "set_debug", "gc.set_debug")
_publish_builtin(get_objects, "gc", "get_objects", "gc.get_objects")
_publish_builtin(get_referents, "gc", "get_referents", "gc.get_referents")
_publish_builtin(get_referrers, "gc", "get_referrers", "gc.get_referrers")
_publish_builtin(is_tracked, "gc", "is_tracked", "gc.is_tracked")
_publish_builtin(is_finalized, "gc", "is_finalized", "gc.is_finalized")
_publish_builtin(freeze, "gc", "freeze", "gc.freeze")
_publish_builtin(unfreeze, "gc", "unfreeze", "gc.unfreeze")
_publish_builtin(get_freeze_count, "gc", "get_freeze_count", "gc.get_freeze_count")
