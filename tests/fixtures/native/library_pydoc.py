"""pydoc's text and HTML for objects of a program. Compared with CPython."""

import enum
import io
import pydoc
import re
import sys


def add(first, second=2, *rest, flag: bool = False, **more) -> int:
    """Add numbers.

    With more text."""
    return first + second


async def waits(url: str):
    "Wait for it."


class Base:
    """A base class."""

    size = 3

    def __init__(self, name: str = "x"):
        """Make one."""
        self.name = name

    def shown(self):
        """The name."""
        return self.name

    @property
    def upper(self):
        """The name in capitals."""
        return self.name.upper()

    @classmethod
    def make(cls, count: int = 1):
        """Make several."""

    @staticmethod
    def helper(value):
        """Help."""

    def __len__(self):
        return self.size


class Derived(Base):
    """A derived class."""

    __slots__ = ("extra",)

    def shown(self):
        return "derived"

    def _private(self):
        """Not shown."""

    alias = shown


class Colour(enum.Enum):
    """Some colours."""

    RED = 1


def text(value, title="Help on %s"):
    return re.sub(r"0x[0-9a-f]+", "0x", pydoc.plain(pydoc.render_doc(value, title)))


for value in (add, waits, Base, Derived, Base("y"), Base.shown, Base.upper, Base("z").shown, Base.make, 5, len, "re.escape"):
    print(text(value))
    print("--")
print(text(Colour).split("Data and other attributes")[0])
print(repr(pydoc.render_doc(add)))

page = pydoc.html.document(Derived, "Derived")
print(re.sub(r"0x[0-9a-f]+", "0x", page))
print(pydoc.html.document(add, "add"))
print(pydoc.html.markup("see RFC 2822, PEP 8 and http://example.org/ self.name add()", None, {"add": "#add"}))

print(pydoc.splitdoc("One line.\n\nMore\nlines."), pydoc.splitdoc("No\nsummary."))
print(pydoc.getdoc(add), "|", pydoc.getdoc(Derived.shown), "|", pydoc.getdoc(3).split("\n")[0])
print(pydoc.pathdirs()[:0], pydoc.isdata(3), pydoc.isdata(add), pydoc.describe(add), pydoc.describe(Base), pydoc.describe(re))
print(pydoc.visiblename("__init__"), pydoc.visiblename("__doc__"), pydoc.visiblename("_x"), pydoc.visiblename("x"))
print(pydoc.cram("a long piece of text", 10), pydoc.stripid("<x at 0x1234567>"), pydoc.replace("a b", "a", "c"))
print(pydoc.locate("no.such.module"), pydoc.locate("re.compile") is re.compile, pydoc.locate("len") is len)
for name in ("no_such_thing", ):
    try:
        pydoc.resolve(name)
    except ImportError as error:
        print(type(error).__name__, error)

out = io.StringIO()
helper = pydoc.Helper(output=out)
helper("keywords")
helper(add)
helper("no_such_thing")
helper("if")
print(out.getvalue())
stdout, sys.stdout = sys.stdout, io.StringIO()
help(Base.shown)
found, sys.stdout = sys.stdout.getvalue(), stdout
print(found)
