"""A star import below ``if sys.platform`` exports its names again, also to a
module that takes them with another star import and binds some of them itself."""
try:
    from platform_star_provider import *
except ImportError:
    LEVEL = 0
    NAME = ""

    def base():
        return 0

import platform_star_provider

if "own" not in globals():
    own = None


def show(argument=LEVEL):
    print(argument, LEVEL, NAME, base(), own(), level())


show()
_first = base


def base():
    return _first() + 10


show()
print(platform_star_provider.base(), platform_star_provider.LEVEL, hasattr(platform_star_provider, "_base"))
print("_base" in globals(), platform_star_provider.level())
print("gone" in globals(), hasattr(platform_star_provider, "gone"))
