"""More Python frames for work whose depth the compiled program chooses.

A C++ class can have a thousand base classes one inside of the other. Its
questions, its C record and its LLVM type each take some frames for a level,
and CPython stops at 1000 in all.
"""
import sys
from contextlib import contextmanager

# [implimits] recommends 1024 nested instantiations of templates.
MAX_LEVELS = 1024


@contextmanager
def nested_frames(frames):
    """Room for MAX_LEVELS levels that take this number of frames each."""
    limit = sys.getrecursionlimit()
    sys.setrecursionlimit(limit + MAX_LEVELS * frames)
    try:
        yield
    finally:
        sys.setrecursionlimit(limit)
