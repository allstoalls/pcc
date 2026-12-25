"""A program whose modules import each other through packages.

The gate of import.packages-relative writes these files, compiles main.py and
compares its output with CPython's.
"""

FILES = {
    "main.py": '''\
"""Imports between the modules of packages, as a pure-Python service writes them."""
import sys

import shop
import shop.cart as cart_module
from shop import Cart, checkout, prices
from shop.tools import *
from shop.tools.text import (
    pad as padded,
)
import shop.tools.numbers

print(shop.VERSION, shop.__name__, shop.__package__, shop.__file__.rpartition("/")[2], len(shop.__path__))
print(cart_module is shop.cart is sys.modules["shop.cart"], cart_module.__name__, cart_module.__package__)
print(Cart is cart_module.Cart, checkout.total(Cart(2, 3)), prices.LIST["tea"])
print(padded("x"), title("a b"), "hidden" in globals(), shop.tools.numbers.double(4))


def lazy():
    from shop.late import VALUE
    from shop import late
    return VALUE, late.__spec__.name, late.__spec__.parent


print("shop.late" in sys.modules, lazy(), "shop.late" in sys.modules, shop.late.VALUE)
for statement in (
    lambda: __import__("shop.none"),
    lambda: __import__("nowhere.inside"),
    lambda: __import__("shop.prices.deeper"),
):
    try:
        statement()
    except ImportError as error:
        print(type(error).__name__, error, error.name)
try:
    from shop import absent
except ImportError as error:
    print(type(error).__name__, str(error).partition(" (")[0], error.name)
try:
    import shop.broken
except ValueError as error:
    print(error, "shop.broken" in sys.modules, hasattr(shop, "broken"))
try:
    from shop.uses_cycle import first
except ImportError as error:
    print(type(error).__name__, error.name)
print(shop.cycle_a.answer(), shop.cycle_b.answer())
from shop import settings

settings.LEVEL = 3
print(checkout.level(), settings.LEVEL)
print(sorted(name for name in dir(shop) if not name.startswith("_")))
print(sorted(name for name in sys.modules if name.partition(".")[0] == "shop"))
print(shop.lazy_name, end=" ")
try:
    shop.missing_name
except AttributeError as error:
    print(error)
''',
    "shop/__init__.py": '''\
from .cart import Cart
from . import checkout, prices as prices
from . import cycle_a
from .tools import text as _text

VERSION = _text.pad("1.0")


def __getattr__(name):
    if name == "lazy_name":
        return "made by __getattr__"
    raise AttributeError("module " + repr(__name__) + " has no attribute " + repr(name))
''',
    "shop/cart.py": '''\
from .prices import LIST
from .tools.numbers import double


class Cart:
    def __init__(self, *items):
        self.items = items

    def sum(self):
        return sum(map(double, self.items)) + LIST["tea"]
''',
    "shop/checkout.py": '''\
from . import settings
from .cart import Cart


def total(cart: Cart):
    return cart.sum() * settings.LEVEL


def level():
    return settings.LEVEL
''',
    "shop/settings.py": '''\
LEVEL = 1
''',
    "shop/prices.py": '''\
LIST = {"tea": 5}
''',
    "shop/late.py": '''\
print("late runs", __name__)
VALUE = 7
''',
    "shop/broken.py": '''\
raise ValueError("broken " + __name__)
''',
    "shop/cycle_a.py": '''\
from . import cycle_b


def answer():
    return "a", cycle_b.NAME


NAME = "cycle_a"
''',
    "shop/cycle_b.py": '''\
from . import cycle_a

SEEN = hasattr(cycle_a, "NAME")
NAME = "cycle_b"


def answer():
    return "b", cycle_a.NAME, SEEN
''',
    "shop/uses_cycle.py": '''\
from .cycle_c import first
''',
    "shop/cycle_c.py": '''\
from .uses_cycle import first
''',
    "shop/tools/__init__.py": '''\
from .text import title, hidden

__all__ = ["title", "numbers"]
''',
    "shop/tools/text.py": '''\
from .. import __name__ as _top


def pad(text):
    return _top + ":" + text


def title(text):
    return text.title()


def hidden():
    return None
''',
    "shop/tools/numbers.py": '''\
def double(value):
    return value * 2
''',
}
