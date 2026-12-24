"""``import *`` gives the value that each name of the module has now, also
for a name that the module itself imports, or binds a second time."""
import functools
import textwrap
import types
import warnings
from functools import *
from textwrap import *
from types import *
from warnings import *

print(SimpleNamespace(a=1), SimpleNamespace is types.SimpleNamespace)


async def numbers():
    yield 1


print(type(numbers()) is AsyncGeneratorType, AsyncGeneratorType is types.AsyncGeneratorType, FunctionType is type(numbers))
print(warn is warnings.warn, warn_explicit is warnings.warn_explicit, catch_warnings is warnings.catch_warnings)
with catch_warnings(record=True) as shown:
    simplefilter("always")
    warn("one")
    warn_explicit("two", DeprecationWarning, "elsewhere.py", 7)
print([(str(item.message), item.category.__name__, item.lineno) for item in shown])
print(wraps is functools.wraps, reduce is functools.reduce, dedent is textwrap.dedent, dedent is dedent)
print(formatwarning is warnings.formatwarning, showwarning is warnings.showwarning)
