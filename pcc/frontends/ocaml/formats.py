"""Format strings such as `"%5d: %s\\n"`, whose type depends on their text.

A format becomes a function that takes a continuation, then the arguments,
and gives the continuation the finished text.
"""
import re

from pcc.frontends.inference import Constructed
from pcc.ir.functional import Call, Global, Int, Lambda, Text, Var

from .types import BOOL, CHAR, INT, STRING, arrow, unsupported

CONVERSION = re.compile(rb"%([-0+ #]*)(\d+|\*)?(?:\.(\d+|\*))?([a-zA-Z%!,@])?")
TYPES = {b"d": INT, b"i": INT, b"u": INT, b"x": INT, b"X": INT, b"o": INT, b"c": CHAR, b"C": CHAR, b"s": STRING,
         b"S": STRING, b"b": BOOL, b"B": BOOL}


def library(name, *arguments):
    return Call(Global(name), arguments)


def convert(kind, value):
    if kind in b"di":
        return library("string_of_int", value)
    if kind in b"uxXo":
        if kind == b"u":
            raise KeyError(kind)
        return library("digits", Int(3 if kind == b"o" else 4), Int(int(kind == b"X")), value)
    return {b"c": lambda: library("char_text", value), b"C": lambda: library("quoted_char", value),
            b"S": lambda: library("quoted_text", value)}.get(
                kind, lambda: value if kind == b"s" else library("string_of_bool", value))()


def format_term(node, result, fresh):
    """(type of the function that takes the arguments, term) of a string node."""
    data, pieces, parameters, at = node.value, [], [], 0

    def literal(text):
        if text:
            pieces.append(Text(text))
    for match in CONVERSION.finditer(data):
        if match.start() < at:
            continue
        literal(data[at:match.start()])
        at = match.end()
        flags, width, precision, kind = match.groups()
        if kind in (b"%", b"!", b",") and not (flags or width or precision):
            literal(b"%" if kind == b"%" else b"")
            continue
        if (kind not in TYPES or kind == b"u" or precision is not None or width == b"*"
                or set(flags) - set(b"-0")):
            raise unsupported(node, "the conversion " + match.group().decode("latin-1"), "format")
        name = fresh("argument")
        parameters.append((name, TYPES[kind]))
        term = convert(kind, Var(name))
        if width is not None:
            term = library("pad", Int(int(width)), Int(int(b"-" in flags)), Int(int(b"0" in flags)), term)
        pieces.append(term)
    literal(data[at:])
    text = pieces.pop() if pieces else Text(b"")
    while pieces:
        text = library("^", pieces.pop(), text)
    type_ = result
    for _, parameter in reversed(parameters):
        type_ = arrow(parameter, type_)
    continuation = fresh("continuation")
    body = Call(Var(continuation), (text,))
    if parameters:
        body = Lambda(tuple(name for name, _ in parameters), body, "format")
    return type_, Lambda((continuation,), body, "format")


def format_of(type_, result):
    return Constructed("format", (type_, result))
