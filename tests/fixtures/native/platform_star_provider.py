"""A module whose names come from the star import of the running platform."""
import sys as _sys

if _sys.platform == "win32":
    from platform_star_windows import *
else:
    from platform_star_parts import *
    from platform_star_parts import base as _base


def level():
    return LEVEL
