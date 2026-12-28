#
# Secret Labs' Regular Expression Engine
#
# Pattern, Match and Scanner objects
#
# Ported from CPython's Modules/_sre/sre.c:
# Copyright (c) 1997-2001 by Secret Labs AB.  All rights reserved.
#
# This version of the SRE library can be redistributed under CNRI's
# Python 1.6 license.  For any other use, please contact Secret Labs
# AB (info@pythonware.com).
#
# Portions of this engine have been developed in cooperation with
# CNRI.  Hewlett-Packard provided funding for 1.6 integration and
# other compatibility work.
#

"""The compiled half of ``re``: Pattern, Match, Scanner and replacement templates.

CPython writes these types in C (``Modules/_sre/sre.c``). Here they are Python
classes over the engine in ``pcc/runtime/py/freestanding_sre_engine.py``, which runs the
code that ``re._compiler`` hands to :func:`compile`.
"""
from __future__ import annotations

import sys
from _pcc_type_alias import GenericAlias
from operator import index as _index

from pcc.extern import c_int64, c_obj, extern

# CPython has these functions in C.
__pcc_builtin_functions__ = True

_mappingproxy = type(type.__dict__)

MAGIC = 20230612
CODESIZE = 4
MAXREPEAT = 4294967295
MAXGROUPS = 1073741823

_run: "extern" = extern(
    "pcc_sre_run",
    (c_obj, c_obj, c_int64, c_int64, c_int64, c_int64, c_int64, c_int64),
    c_obj,
)
_run_str: "extern" = extern("pcc_sre_run_str", (c_obj, c_obj, c_int64, c_int64), c_obj)
_run_all: "extern" = extern(
    "pcc_sre_run_all",
    (c_obj, c_obj, c_int64, c_int64, c_int64, c_int64, c_int64),
    c_obj,
)
_text: "extern" = extern("pcc_sre_text", (c_obj,), c_obj)
_pack: "extern" = extern("pcc_sre_code", (c_obj,), c_obj)
_lower: "extern" = extern("pcc_sre_lower", (c_int64,), c_int64)
_cased: "extern" = extern("pcc_sre_cased", (c_int64,), c_int64)

# How a pattern has to fit: at a position, up to the end, or anywhere.
_AT = 0
_FULL = 1
_ANYWHERE = 2

# The positions of a call that names none.
_START = 0
_END = sys.maxsize

_FLAG_LOCALE = 4
_FLAG_UNICODE = 32
_FLAG_ASCII = 256
_FLAG_NAMES = (
    ("re.IGNORECASE", 2),
    ("re.LOCALE", 4),
    ("re.MULTILINE", 8),
    ("re.DOTALL", 16),
    ("re.UNICODE", 32),
    ("re.VERBOSE", 64),
    ("re.DEBUG", 128),
    ("re.ASCII", 256),
)


def getcodesize():
    return CODESIZE


def unicode_iscased(character, /):
    return _cased(character) != 0


def unicode_tolower(character, /):
    return _lower(character)


def ascii_iscased(character, /):
    return 65 <= character <= 90 or 97 <= character <= 122


def ascii_tolower(character, /):
    return character + 32 if 65 <= character <= 90 else character


def _ssize(value):
    """``value`` as a C ``Py_ssize_t``, as _sre's argument parsing converts it."""
    value = _index(value)
    if value > sys.maxsize or value < -sys.maxsize - 1:
        raise OverflowError("Python int too large to convert to C ssize_t")
    return value


class _Subject:
    """A string that is being searched, and its characters for the engine."""

    __slots__ = ("string", "exact", "text", "width", "length", "pos", "endpos")

    def __init__(self, pattern, string, pos, endpos):
        # The positions are converted first, as arguments, before the string
        # is looked at.
        pos = _ssize(pos)
        endpos = _ssize(endpos)
        if isinstance(string, str):
            if pattern._isbytes:
                raise TypeError("cannot use a bytes pattern on a string-like object")
            exact = string if type(string) is str else str.__str__(string)
            text = _text(exact)
            width = 1 if text is exact else 4
        else:
            if type(string) is bytes:
                exact = string
            else:
                try:
                    exact = bytes(memoryview(string))
                except TypeError:
                    raise TypeError(
                        "expected string or bytes-like object, got "
                        f"'{type(string).__name__}'"
                    ) from None
            if pattern._isbytes is False:
                raise TypeError("cannot use a string pattern on a bytes-like object")
            text = exact
            width = 1
        length = len(exact)
        self.string = string
        self.exact = exact
        self.text = text
        self.width = width
        self.length = length
        self.pos = 0 if pos < 0 else length if pos > length else pos
        self.endpos = 0 if endpos < 0 else length if endpos > length else endpos


def _find(pattern, string, pos, endpos, how):
    if type(string) is str and pos is _START and endpos is _END and not pattern._isbytes:
        spans = _run_str(pattern._code, string, pattern._groups, how)
        return None if spans is None else _new_match(pattern, string, spans)
    subject = _Subject(pattern, string, pos, endpos)
    if subject.pos > subject.endpos:
        return None
    spans = _run(
        pattern._code, subject.text, subject.width, subject.pos, subject.endpos,
        pattern._groups, how, 0,
    )
    if spans is None:
        return None
    return _new_match(pattern, subject, spans)


def _find_all(pattern, subject, most):
    return _run_all(
        pattern._code, subject.text, subject.width, subject.pos, subject.endpos,
        pattern._groups, most,
    )


class Pattern:
    """Compiled regular expression object."""

    __module__ = "re"
    __slots__ = (
        "_pattern", "_flags", "_groups", "_groupindex", "_indexgroup", "_code",
        "_isbytes", "__weakref__",
    )

    def __new__(cls, *args, **kwargs):
        raise TypeError("cannot create 're.Pattern' instances")

    @property
    def pattern(self):
        """The pattern string from which the RE object was compiled."""
        return self._pattern

    @property
    def flags(self):
        """The regex matching flags."""
        return self._flags

    @property
    def groups(self):
        """The number of capturing groups in the pattern."""
        return self._groups

    @property
    def groupindex(self):
        """A dictionary mapping group names to group numbers."""
        return _mappingproxy(self._groupindex)

    def prefixmatch(self, string, pos=_START, endpos=_END):
        """Matches zero or more characters at the beginning of the string."""
        return _find(self, string, pos, endpos, _AT)

    def match(self, string, pos=_START, endpos=_END):
        """Matches zero or more characters at the beginning of the string."""
        return _find(self, string, pos, endpos, _AT)

    def fullmatch(self, string, pos=_START, endpos=_END):
        """Matches against all of the string."""
        return _find(self, string, pos, endpos, _FULL)

    def search(self, string, pos=_START, endpos=_END):
        """Scan through string looking for a match, and return a corresponding match object instance.

        Return None if no position in the string matches."""
        return _find(self, string, pos, endpos, _ANYWHERE)

    def findall(self, string, pos=0, endpos=sys.maxsize):
        """Return a list of all non-overlapping matches of pattern in string."""
        subject = _Subject(self, string, pos, endpos)
        spans = _find_all(self, subject, 0)
        exact = subject.exact
        groups = self._groups
        step = groups * 2 + 3
        result = []
        if groups == 0:
            for at in range(0, len(spans), step):
                result.append(exact[spans[at + 1]:spans[at + 2]])
            return result
        empty = exact[:0]
        for at in range(0, len(spans), step):
            items = []
            for place in range(at + 3, at + step, 2):
                low = spans[place]
                items.append(empty if low < 0 else exact[low:spans[place + 1]])
            result.append(items[0] if groups == 1 else tuple(items))
        return result

    def finditer(self, string, pos=0, endpos=sys.maxsize):
        """Return an iterator over all non-overlapping matches for the RE pattern in string.

        For each match, the iterator returns a match object."""
        return iter(self.scanner(string, pos, endpos).search, None)

    def split(self, string, maxsplit=0):
        """Split string by the occurrences of pattern."""
        maxsplit = _ssize(maxsplit)
        subject = _Subject(self, string, 0, sys.maxsize)
        exact = subject.exact
        result = []
        last = 0
        if maxsplit >= 0:
            spans = _find_all(self, subject, maxsplit)
            step = self._groups * 2 + 3
            for at in range(0, len(spans), step):
                result.append(exact[last:spans[at + 1]])
                for place in range(at + 3, at + step, 2):
                    low = spans[place]
                    result.append(None if low < 0 else exact[low:spans[place + 1]])
                last = spans[at + 2]
        result.append(exact[last:])
        return result

    def sub(self, repl, string, count=0):
        """Return the string obtained by replacing the leftmost non-overlapping occurrences of pattern in string by the replacement repl."""
        return _substitute(self, repl, string, count)[0]

    def subn(self, repl, string, count=0):
        """Return the tuple (new_string, number_of_subs_made) found by replacing the leftmost non-overlapping occurrences of pattern with the replacement repl."""
        return _substitute(self, repl, string, count)

    def scanner(self, string, pos=0, endpos=sys.maxsize):
        subject = _Subject(self, string, pos, endpos)
        scanner = object.__new__(SRE_Scanner)
        scanner._pattern = self
        scanner._subject = subject
        scanner._start = subject.pos
        scanner._advance = 0
        return scanner

    def __copy__(self):
        return self

    def __deepcopy__(self, memo, /):
        return self

    def __reduce__(self):
        from re import _compile

        return _compile, (self._pattern, self._flags)

    def __eq__(self, other):
        if type(other) is not Pattern:
            return NotImplemented
        if self is other:
            return True
        return (
            self._flags == other._flags
            and self._isbytes is other._isbytes
            and self._code == other._code
            and self._pattern == other._pattern
        )

    def __hash__(self):
        return hash((self._code, self._pattern, self._flags, self._isbytes))

    def __repr__(self):
        flags = self._flags
        if (
            self._isbytes is False
            and flags & (_FLAG_LOCALE | _FLAG_ASCII | _FLAG_UNICODE) == _FLAG_UNICODE
        ):
            # This is what a str pattern has anyway.
            flags &= ~_FLAG_UNICODE
        names = []
        for name, value in _FLAG_NAMES:
            if flags & value:
                names.append(name)
                flags &= ~value
        if flags:
            names.append(hex(flags))
        text = repr(self._pattern)[:200]
        if names:
            return f"re.compile({text}, {'|'.join(names)})"
        return f"re.compile({text})"

    def __class_getitem__(cls, item, /):
        return GenericAlias(cls, item)


class Match:
    """The result of re.match() and re.search().

    Match objects always have a boolean value of True."""

    __module__ = "re"
    __slots__ = ("_re", "_subject", "_spans", "_regs")

    def __new__(cls, *args, **kwargs):
        raise TypeError("cannot create 're.Match' instances")

    @property
    def re(self):
        """The regular expression object."""
        return self._re

    @property
    def string(self):
        """The string passed to match() or search()."""
        subject = self._subject
        return subject if type(subject) is str else subject.string

    @property
    def pos(self):
        """The index into the string at which the RE engine started looking for a match."""
        subject = self._subject
        return 0 if type(subject) is str else subject.pos

    @property
    def endpos(self):
        """The index into the string beyond which the RE engine will not go."""
        subject = self._subject
        return len(subject) if type(subject) is str else subject.endpos

    @property
    def lastindex(self):
        """The integer index of the last matched capturing group."""
        last = self._spans[0]
        return None if last < 0 else last

    @property
    def lastgroup(self):
        """The name of the last matched capturing group."""
        last = self._spans[0]
        return None if last < 0 else self._re._indexgroup[last]

    @property
    def regs(self):
        regs = self._regs
        if regs is None:
            spans = self._spans
            regs = tuple([
                (spans[at], spans[at + 1]) for at in range(1, len(spans), 2)
            ])
            self._regs = regs
        return regs

    def _place(self, group):
        """Where the start of a group stands in the spans."""
        if type(group) is int:
            number = group
        elif isinstance(group, int):
            number = int(group)
        # An exact str always names a group. A str subclass can supply
        # __index__, in which case its numeric group takes precedence.
        elif type(group) is not str and hasattr(group, "__index__"):
            number = _index(group)
        else:
            number = self._re._groupindex.get(group, -1)
        if number < 0 or number > self._re._groups:
            raise IndexError("no such group")
        return number * 2 + 1

    def _slice(self, place, default):
        spans = self._spans
        low = spans[place]
        if low < 0:
            return default
        subject = self._subject
        if type(subject) is str:
            return subject[low:spans[place + 1]]
        if isinstance(subject.string, (str, bytes)):
            return subject.exact[low:spans[place + 1]]
        # A buffer is read again: it may have changed since the search.
        return bytes(memoryview(subject.string)[low:spans[place + 1]])

    def group(self, *args):
        """group([group1, ...]) -> str or tuple.

        Return subgroup(s) of the match by indices or names. For 0 returns the entire match."""
        if not args:
            return self._slice(1, None)
        if len(args) == 1:
            return self._slice(self._place(args[0]), None)
        return tuple([self._slice(self._place(group), None) for group in args])

    def __getitem__(self, group, /):
        return self._slice(self._place(group), None)

    def start(self, group=0, /):
        """Return index of the start of the substring matched by group."""
        return self._spans[self._place(group)]

    def end(self, group=0, /):
        """Return index of the end of the substring matched by group."""
        return self._spans[self._place(group) + 1]

    def span(self, group=0, /):
        """For match object m, return the 2-tuple (m.start(group), m.end(group))."""
        place = self._place(group)
        return self._spans[place], self._spans[place + 1]

    def groups(self, default=None):
        """Return a tuple containing all the subgroups of the match, from 1."""
        return tuple([
            self._slice(place, default) for place in range(3, len(self._spans), 2)
        ])

    def groupdict(self, default=None):
        """Return a dictionary containing all the named subgroups of the match, keyed by the subgroup name."""
        return {
            name: self._slice(number * 2 + 1, default)
            for name, number in self._re._groupindex.items()
        }

    def expand(self, template):
        """Return the string obtained by doing backslash substitution on the string template, as done by the sub() method."""
        template = _template_of(self._re, template)
        return template if type(template) is not SRE_Template else template._fill(self)

    def __copy__(self):
        return self

    def __deepcopy__(self, memo, /):
        return self

    def __repr__(self):
        low, high = self.span()
        return f"<re.Match object; span=({low}, {high}), match={self.group()!r}>"

    def __class_getitem__(cls, item, /):
        return GenericAlias(cls, item)


def _new_match(pattern, subject, spans):
    """``subject`` is the string itself after a match in all of an exact str."""
    match = object.__new__(Match)
    match._re = pattern
    match._subject = subject
    match._spans = spans
    match._regs = None
    return match


class SRE_Scanner:
    __module__ = "_sre"
    __slots__ = ("_pattern", "_subject", "_start", "_advance")

    def __new__(cls, *args, **kwargs):
        raise TypeError("cannot create '_sre.SRE_Scanner' instances")

    @property
    def pattern(self):
        return self._pattern

    def _next(self, how):
        start = self._start
        if start is None:
            return None
        pattern = self._pattern
        subject = self._subject
        spans = None
        if start <= subject.endpos:
            spans = _run(
                pattern._code, subject.text, subject.width, start, subject.endpos,
                pattern._groups, how, self._advance,
            )
        if spans is None:
            self._start = None
            return None
        self._advance = 1 if spans[1] == spans[2] else 0
        self._start = spans[2]
        return _new_match(pattern, subject, spans)

    def prefixmatch(self):
        return self._next(_AT)

    def match(self):
        return self._next(_AT)

    def search(self):
        return self._next(_ANYWHERE)


class SRE_Template:
    """A parsed replacement: literals with the numbers of groups between them."""

    __module__ = "_sre"
    __slots__ = ("_literal", "_items")

    def __new__(cls, *args, **kwargs):
        raise TypeError("cannot create '_sre.SRE_Template' instances")

    def _fill(self, match):
        literal = self._literal
        result = [literal]
        items = self._items
        for at in range(0, len(items), 2):
            item = match._slice(items[at] * 2 + 1, None)
            if item is not None:
                result.append(item)
            if items[at + 1]:
                result.append(items[at + 1])
        return literal[:0].join(result)


def _template_of(pattern, repl):
    """The template of a replacement string, or the str or bytes it stands for."""
    from re import _compile_template

    try:
        template = _compile_template(pattern, repl)
    except TypeError:
        # A bytearray has no hash for the cache.
        if type(repl) is str or type(repl) is bytes:
            raise
        if isinstance(repl, str):
            repl = str.__str__(repl)
        else:
            repl = bytes(repl) if isinstance(repl, (bytearray, memoryview)) else repl
        template = _compile_template(pattern, repl)
    return template if template._items else template._literal


def _substitute(pattern, repl, string, count):
    template = None
    function = None
    literal = None
    if callable(repl):
        function = repl
    elif (isinstance(repl, str) and "\\" not in repl) or (
        isinstance(repl, (bytes, bytearray)) and b"\\" not in repl
    ):
        literal = repl
    else:
        template = _template_of(pattern, repl)
        if type(template) is not SRE_Template:
            literal = template
            template = None
    count = _ssize(count)
    subject = _Subject(pattern, string, 0, sys.maxsize)
    exact = subject.exact
    empty = exact[:0]
    if count < 0:
        return exact, 0
    spans = _find_all(pattern, subject, count)
    if not spans:
        return exact, 0
    step = pattern._groups * 2 + 3
    result = []
    last = 0
    number = 0
    for at in range(0, len(spans), step):
        start = spans[at + 1]
        if last < start:
            result.append(exact[last:start])
        if literal is not None:
            result.append(literal)
        else:
            match = _new_match(pattern, subject, spans[at:at + step])
            item = template._fill(match) if function is None else function(match)
            if item is not None:
                result.append(item)
        last = spans[at + 2]
        number += 1
    if last < subject.length:
        result.append(exact[last:])
    return empty.join(result), number


def compile(pattern, flags, code, groups, groupindex, indexgroup):
    """Wrap compiled code in a Pattern. ``re._compiler`` is the only caller."""
    result = object.__new__(Pattern)
    result._pattern = pattern
    result._flags = int(flags)
    result._groups = groups
    result._groupindex = groupindex
    result._indexgroup = indexgroup
    result._code = _pack(code)
    # None stands for a pattern that fits either: re.Scanner's has no string.
    result._isbytes = None if pattern is None else not isinstance(pattern, str)
    return result


def template(pattern, parsed, /):
    """Wrap what ``re._parser.parse_template`` found in a replacement string."""
    result = object.__new__(SRE_Template)
    result._literal = parsed[0]
    result._items = parsed[1:]
    return result
