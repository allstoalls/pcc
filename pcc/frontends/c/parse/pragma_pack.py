"""`#pragma pack`: the largest alignment that members of later records have.

GCC, "Structure-Layout Pragmas", and Clang, "Microsoft Extensions", agree on
`pack(n)`, `pack()`, `pack(push)`, `pack(push, n)` and `pack(pop)`. Clang also
has a name after `push` or `pop`, a new value after `pop`, and macro expansion
of the arguments. The value counts where the definition of a record starts.

The preprocessor writes each pragma, in its place in the text, as the MARKER
that `normalized` makes. Both lexers read it (`PackStack.apply`) and give the
`struct` or `union` keyword the GNU-like attribute ATTRIBUTE, which no source
can spell.
"""
import re

from pcc.frontends.c.ast import c_ast

ATTRIBUTE = "pragma pack"
MARKER = re.compile(r"[ \t]*pragma[ \t]+pack[ \t]*\(([^()\n]*)\)")
_NAME = re.compile(r"[A-Za-z_][A-Za-z_0-9]*")
_LIMITS = (0, 1, 2, 4, 8, 16)


def _operation(text):
    """(`set`, `push` or `pop`, name or "", value or None) of the pragma's arguments."""
    parts = [part.strip() for part in text.split(",")]
    if parts == [""]:
        return ("set", "", 0)
    action = parts[0] if parts[0] in ("push", "pop") else "set"
    rest = parts if action == "set" else parts[1:]
    name = ""
    if action != "set" and rest and _NAME.fullmatch(rest[0]):
        name, rest = rest[0], rest[1:]
    if not rest and action != "set":
        return (action, name, None)
    if len(rest) != 1 or not rest[0].isdigit() or int(rest[0]) not in _LIMITS:
        raise RuntimeError("malformed #pragma pack(" + text + "): expected push, pop or an alignment of 1, 2, 4, 8 or 16")
    return (action, name, int(rest[0]))


def normalized(arguments):
    """The marker for the expanded text behind `pack`, or "" where it changes nothing."""
    arguments = arguments.strip()
    if not arguments.startswith("(") or not arguments.endswith(")"):
        raise RuntimeError("malformed #pragma pack: expected its arguments in parentheses")
    text = arguments[1:-1].strip()
    if text == "show":
        return ""
    _operation(text)
    return "#pragma pack(" + text + ")"


class PackStack:
    """The state of the pragma in one translation unit; `limit` is 0 without one."""

    def __init__(self):
        self.limit = 0
        self.saved = []

    def apply(self, text):
        action, name, value = _operation(text)
        if action == "push":
            self.saved.append((name, self.limit))
        elif action == "pop":
            # Both compilers ignore a `pop` without its `push`.
            index = len(self.saved) - 1
            while index >= 0 and name and self.saved[index][0] != name:
                index -= 1
            if index >= 0:
                self.limit = self.saved[index][1]
                self.saved = self.saved[:index]
        if value is not None:
            self.limit = value

    def keyword(self, spelling, coord=None):
        """The value of a `struct` or `union` token."""
        if not self.limit:
            return spelling
        keyword = c_ast.AttributedKeyword(spelling)
        keyword.attributes = (attribute(self.limit, coord),)
        return keyword


def attribute(limit, coord):
    return c_ast.GnuAttribute(ATTRIBUTE, [c_ast.Constant("int", str(limit), coord)], coord)


def pack_limit(attributes):
    """The value of the pragma for the record with these attributes, or 0."""
    for item in attributes or ():
        if item.name == ATTRIBUTE:
            return int(item.args[0].value)
    return 0
