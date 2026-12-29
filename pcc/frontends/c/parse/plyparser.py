#-----------------------------------------------------------------
# plyparser.py
#
# PLYParser class and other utilites for simplifying programming
# parsers with PLY
#
# Copyright (C) 2008-2015, Eli Bendersky
# License: BSD
#-----------------------------------------------------------------


class Coord(object):
    """ Coordinates of a syntactic element. Consists of:
            - File name
            - Line number
            - (optional) column number, for the Lexer
    """
    __slots__ = ('file', 'line', 'column', '__weakref__')
    def __init__(self, file, line, column=None):
        self.file = file
        self.line = line
        self.column = column

    def __str__(self):
        str = "%s:%s" % (self.file, self.line)
        if self.column: str += ":%s" % self.column
        return str


class ParseError(Exception): pass


def join_string_literals(left, right):
    """Join two adjacent C string literals; ``right`` may have an ``L`` prefix.

    Escape sequences are read before adjacent literals are joined (C11
    5.1.1.2), so one that ends ``left`` takes no digit from ``right``: a
    three-digit octal escape says the same and cannot grow.
    """
    body = left[:-1]
    tail = right[2:] if right[0] == 'L' else right[1:]
    start = _last_escape(body)
    if start >= 0:
        digits = body[start + 1:]
        if digits[0] == 'x':
            if tail[0] in '0123456789abcdefABCDEF':
                value = int(digits[1:], 16)
                if value < 512:
                    body = body[:start] + '\\' + ('00' + oct(value)[2:])[-3:]
                else:
                    # Only a wide character has room for it. Escape the digit instead.
                    tail = '\\' + ('00' + oct(ord(tail[0]))[2:])[-3:] + tail[1:]
        elif len(digits) < 3 and tail[0] in '01234567':
            body = body[:start] + '\\' + ('00' + digits)[-3:]
    return body + tail


def _last_escape(body):
    """Where an octal or hexadecimal escape that ends ``body`` starts, or -1."""
    index = body.find('\\')
    while index >= 0:
        end = index + 2
        first = body[index + 1:end]
        if first == 'x':
            while end < len(body) and body[end] in '0123456789abcdefABCDEF':
                end += 1
            if end == index + 2:
                return -1
        elif first != '' and first in '01234567':
            while end < len(body) and end < index + 4 and body[end] in '01234567':
                end += 1
        else:
            first = ''
        if end >= len(body):
            return index if first != '' else -1
        index = body.find('\\', end)
    return -1


class PLYParser(object):
    def _create_opt_rule(self, rulename):
        """ Given a rule name, creates an optional ply.yacc rule
            for it. The name of the optional rule is
            <rulename>_opt
        """
        optname = rulename + '_opt'

        def optrule(self, p):
            p[0] = p[1]

        optrule.__doc__ = '%s : empty\n| %s' % (optname, rulename)
        optrule.__name__ = 'p_%s' % optname
        setattr(self.__class__, optrule.__name__, optrule)

    def _coord(self, lineno, column=None):
        return Coord(
                file=self.clex.filename,
                line=lineno,
                column=column)

    def _parse_error(self, msg, coord):
        raise ParseError("%s: %s" % (coord, msg))

