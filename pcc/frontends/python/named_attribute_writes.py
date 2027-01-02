"""Attributes that a call replaces by name.

A program replaces a method, a constructor or a function of a module without
an assignment when it hands the owner and the name to code that stores it::

    with mock.patch.object(Store, "load", fake): ...
    with mock.patch("shop.cart.total", fake): ...
    swap(Store, "__init__", checked)       # setattr(target, name, value) there

Where the store happens the name is a variable, so the store tells nothing.
The call tells it: the first argument names a class or a module of the program
and the second is a literal, or one literal has the whole path. Each such call
counts as the assignment ``Store.load = ...``, whatever it calls, for the code
that stores can be anywhere. Only calls that are known to read do not. That a
counted call stores nothing makes calls of the method look it up and changes
no result.

The store goes to the module's namespace, so a variable that is named so has
its value there alone (LIVE_GLOBAL), and all code of the program looks it up.

The texts of the program are searched, not pcc's library. A name that no
literal beside its owner has (``setattr(cls, prefix + name, value)``) is not
found.
"""

from __future__ import annotations

import re

# The kind of the export of a variable whose value only the namespace has.
LIVE_GLOBAL = "live_global"
# Before the path of a second entry for each write, which publish_live_globals reads.
BY_NAME = "*"

# The parenthesis of a call, but not of one that is known to read.
_CALL = r"\((?<!\bgetattr\()(?<!\bhasattr\()(?<!\bisinstance\()(?<!\bissubclass\()\s*"
_PATH = r"[A-Za-z_]\w*(?:\s*\.\s*[A-Za-z_]\w*)*"
# ``f(Store, "load"``, ``f(shop.cart, 'total'`` and ``f(sys.modules[__name__], "main"``.
_OWNER_AND_NAME = re.compile(
    _CALL + r"(" + _PATH + r"(?:\s*\[\s*__name__\s*\])?)\s*,\s*[\"']([A-Za-z_]\w*)[\"']")
# ``f("shop.cart.total"`` and ``f(__name__ + ".total"``.
_WHOLE_PATH = re.compile(r"\(\s*(?:[\"']((?:[A-Za-z_]\w*\.)+)|__name__\s*\+\s*[\"']\.)([A-Za-z_]\w*)[\"']")
# ``patch.multiple(Store, load=fake, save=fake)``
_MULTIPLE = re.compile(r"\.\s*multiple\(\s*([\"']?)(" + _PATH + r")\1\s*,([^()]*(?:\([^()]*\)[^()]*)*)\)")
_KEYWORD = re.compile(r"(?:^|,)\s*([A-Za-z_]\w*)\s*=(?!=)")


def named_attribute_writes(source: str, module_name: str, names: dict) -> list:
    """The attributes that calls in ``source`` name beside their owner, as
    ``(path of the owner, name)``; ``names`` has the paths of the modules and
    classes that the names of this module mean."""
    writes: dict = {}
    for owner, name in _OWNER_AND_NAME.findall(source):
        path = _path(owner, module_name, names)
        if path:
            writes[(path, name)] = True
    for owner, name in _WHOLE_PATH.findall(source):
        owner = owner[:-1] if owner else "__main__"
        writes[(_in_module(owner, module_name), name)] = True
    for quote, owner, arguments in _MULTIPLE.findall(source):
        path = _in_module(owner, module_name) if quote else _path(owner, module_name, names)
        if path:
            for name in _KEYWORD.findall(arguments):
                writes[(path, name)] = True
    out = list(writes)
    out.extend((BY_NAME + path, name) for path, name in writes)
    return out


def publish_live_globals(native_exports, attribute_writes, library_modules) -> None:
    """Give each variable of the program's modules that a call replaces by
    name an export that tells no more than that."""
    for path, name in attribute_writes:
        module_name = path[1:]
        if not path.startswith(BY_NAME) or module_name in library_modules or name.startswith("__"):
            continue
        exports = native_exports.get(module_name)
        if isinstance(exports, dict) and name in exports:
            exports[name] = {"kind": LIVE_GLOBAL, "owning_module": module_name, "export_name": name}


def _in_module(path: str, module_name: str) -> str:
    """``path`` with the name of this module for ``__main__``."""
    if path == "__main__" or path.startswith("__main__."):
        return module_name + path[len("__main__"):]
    return path


def _path(owner: str, module_name: str, names: dict) -> str:
    """What the dotted ``owner`` names, or ""."""
    owner = "".join(owner.split())
    if owner.endswith("[__name__]"):
        return module_name if owner.endswith("modules[__name__]") else ""
    first, dot, rest = owner.partition(".")
    path = names.get(first, "")
    return path + dot + rest if path else ""
