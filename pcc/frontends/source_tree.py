"""Positions, tokens, syntax nodes and diagnostics of the syntax-only frontends.

Scheme, OCaml, Prolog, Haskell and TypeScript share these four classes and
nothing else: each language owns its scanner, grammar and node kinds. A parser
either represents a construct in the tree or fails at its position. It never
skips a token, and it never hands the text to another language's parser.
"""
from bisect import bisect_right
from dataclasses import dataclass


@dataclass(frozen=True)
class Position:
    filename: str
    line: int  # From 1.
    column: int  # From 1, in code points.

    def __str__(self):
        return f"{self.filename}:{self.line}:{self.column}"


class SourceError(ValueError):
    """Invalid source, or with a `<language>.unsupported.*` code a missing capability."""

    def __init__(self, position, message, *, code=None):
        super().__init__(f"{position}: {message}")
        self.position = position
        self.code = code


class SourceText:
    """The text of one file with constant-time line starts for positions."""

    def __init__(self, text, filename):
        self.text, self.filename = text, filename
        self.line_starts = [0]
        offset = text.find("\n")
        while offset >= 0:
            self.line_starts.append(offset + 1)
            offset = text.find("\n", offset + 1)

    def position(self, offset):
        line = bisect_right(self.line_starts, offset)
        return Position(self.filename, line, offset - self.line_starts[line - 1] + 1)


@dataclass(frozen=True)
class Token:
    kind: str
    text: str
    position: Position
    value: object = None  # The decoded literal, when the spelling is not the value.
    spaced: bool = False  # White space or a comment precedes the token.
    first: bool = False  # The token is the first one on its line.


class Node:
    """One syntax node: a kind, its position, a plain value and child nodes."""

    __slots__ = ("kind", "position", "value", "children")

    def __init__(self, kind, position, value=None, children=()):
        self.kind, self.position, self.value, self.children = kind, position, value, list(children)

    def shape(self):
        """Nested tuples without positions, for tests: (kind, value, *children)."""
        head = (self.kind,) if self.value is None else (self.kind, self.value)
        return head + tuple(child.shape() for child in self.children)

    def __repr__(self):
        return f"Node({self.kind!r}, {self.value!r}, {len(self.children)} children, {self.position})"
