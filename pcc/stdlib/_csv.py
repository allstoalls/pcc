"""CSV parsing and writing.

The engine under ``csv``. CPython implements it in C; this is the same
parser and writer in Python: the parser's states, the writer's quoting
rules, the dialect checks and the error messages follow CPython 3.15.
"""

# CPython has these functions in C.
__pcc_builtin_functions__ = True

__all__ = [
    "Dialect", "Error", "QUOTE_ALL", "QUOTE_MINIMAL", "QUOTE_NONE",
    "QUOTE_NONNUMERIC", "QUOTE_NOTNULL", "QUOTE_STRINGS", "Reader", "Writer",
    "field_size_limit", "get_dialect", "list_dialects", "reader",
    "register_dialect", "unregister_dialect", "writer",
]

QUOTE_MINIMAL = 0
QUOTE_ALL = 1
QUOTE_NONNUMERIC = 2
QUOTE_NONE = 3
QUOTE_STRINGS = 4
QUOTE_NOTNULL = 5

_dialects = {}
_field_limit = [131072]

# Marks a dialect option that was not passed.
_UNSET = object()

# Parser states. A line's end is the character "".
_START_RECORD = 0
_START_FIELD = 1
_ESCAPED_CHAR = 2
_IN_FIELD = 3
_IN_QUOTED_FIELD = 4
_ESCAPE_IN_QUOTED_FIELD = 5
_QUOTE_IN_QUOTED_FIELD = 6
_EAT_CRNL = 7
_AFTER_ESCAPED_CRNL = 8


class Error(Exception):
    pass


def _type_name(value):
    cls = type(value)
    module = cls.__module__
    if module == "builtins" or module == "__main__":
        return cls.__qualname__
    return module + "." + cls.__qualname__


def _option(dialect, value, name, default):
    """An option's value: passed, else the base dialect's, else the default."""
    if value is not _UNSET:
        return value
    if dialect is None:
        return default
    return getattr(dialect, name, default)


def _character(name, value, optional):
    if optional and value is None:
        return None
    wanted = '"' + name + '" must be a unicode character'
    if optional:
        wanted += " or None"
    if not isinstance(value, str):
        raise TypeError(wanted + ", not " + _type_name(value))
    if len(value) != 1:
        raise TypeError(wanted + ", not a string of length " + str(len(value)))
    return value


def _check_character(name, value, lineterminator, allow_space):
    if value is None:
        return
    if value == "\r" or value == "\n" or (value == " " and not allow_space):
        raise ValueError("bad " + name + " value")
    if value in lineterminator:
        raise ValueError("bad " + name + " or lineterminator value")


def _check_distinct(name, value, other_name, other):
    if value is not None and value == other:
        raise ValueError("bad " + name + " or " + other_name + " value")


class Dialect:
    """CSV dialect

    The Dialect type records CSV parsing and generation options.
    """

    __slots__ = ("_delimiter", "_doublequote", "_escapechar", "_lineterminator",
                 "_quotechar", "_quoting", "_skipinitialspace", "_strict")

    def __new__(cls, dialect=None, delimiter=_UNSET, doublequote=_UNSET,
                escapechar=_UNSET, lineterminator=_UNSET, quotechar=_UNSET,
                quoting=_UNSET, skipinitialspace=_UNSET, strict=_UNSET):
        if isinstance(dialect, str):
            dialect = get_dialect(dialect)
        if (type(dialect) is Dialect and delimiter is _UNSET
                and doublequote is _UNSET and escapechar is _UNSET
                and lineterminator is _UNSET and quotechar is _UNSET
                and quoting is _UNSET and skipinitialspace is _UNSET
                and strict is _UNSET):
            return dialect
        delimiter = _option(dialect, delimiter, "delimiter", ",")
        doublequote = _option(dialect, doublequote, "doublequote", True)
        escapechar = _option(dialect, escapechar, "escapechar", None)
        lineterminator = _option(dialect, lineterminator, "lineterminator", "\r\n")
        quotechar = _option(dialect, quotechar, "quotechar", '"')
        quoting = _option(dialect, quoting, "quoting", _UNSET)
        skipinitialspace = _option(dialect, skipinitialspace, "skipinitialspace", False)
        strict = _option(dialect, strict, "strict", False)

        delimiter = _character("delimiter", delimiter, False)
        doublequote = bool(doublequote)
        escapechar = _character("escapechar", escapechar, True)
        if not isinstance(lineterminator, str):
            raise TypeError('"lineterminator" must be a string, not ' + _type_name(lineterminator))
        quotechar = _character("quotechar", quotechar, True)
        if quoting is _UNSET:
            quoting = QUOTE_MINIMAL if quotechar is not None else QUOTE_NONE
        elif type(quoting) is not int:
            raise TypeError('"quoting" must be an integer, not ' + _type_name(quoting))
        skipinitialspace = bool(skipinitialspace)
        strict = bool(strict)

        if quoting < QUOTE_MINIMAL or quoting > QUOTE_NOTNULL:
            raise TypeError('bad "quoting" value')
        if quoting != QUOTE_NONE and quotechar is None:
            raise TypeError("quotechar must be set if quoting enabled")
        _check_character("delimiter", delimiter, lineterminator, True)
        _check_character("escapechar", escapechar, lineterminator, not skipinitialspace)
        _check_character("quotechar", quotechar, lineterminator, not skipinitialspace)
        _check_distinct("delimiter", delimiter, "escapechar", escapechar)
        _check_distinct("delimiter", delimiter, "quotechar", quotechar)
        _check_distinct("escapechar", escapechar, "quotechar", quotechar)

        self = object.__new__(cls)
        self._delimiter = delimiter
        self._doublequote = doublequote
        self._escapechar = escapechar
        self._lineterminator = lineterminator
        self._quotechar = quotechar
        self._quoting = quoting
        self._skipinitialspace = skipinitialspace
        self._strict = strict
        return self

    @property
    def delimiter(self):
        return self._delimiter

    @property
    def doublequote(self):
        return self._doublequote

    @property
    def escapechar(self):
        return self._escapechar

    @property
    def lineterminator(self):
        return self._lineterminator

    @property
    def quotechar(self):
        return self._quotechar

    @property
    def quoting(self):
        return self._quoting

    @property
    def skipinitialspace(self):
        return self._skipinitialspace

    @property
    def strict(self):
        return self._strict

    def __reduce_ex__(self, protocol):
        raise TypeError("cannot pickle 'Dialect' instances")

    def __reduce__(self):
        raise TypeError("cannot pickle 'Dialect' instances")


class Reader:
    """CSV reader

    Reader objects are responsible for reading and parsing tabular data
    in CSV format.
    """

    def __new__(cls, *args, **kwargs):
        raise TypeError("cannot create '_csv.reader' instances")

    def _open(self, iterable, dialect):
        self._lines = iter(iterable)
        self._dialect = dialect
        self._line_num = 0
        # Whether a record is being read; the iterator may re-enter us.
        self._reading = False

    @property
    def dialect(self):
        return self._dialect

    @property
    def line_num(self):
        return self._line_num

    def __iter__(self):
        return self

    def __next__(self):
        dialect = self._dialect
        delimiter = dialect._delimiter
        escapechar = dialect._escapechar
        quoting = dialect._quoting
        quotechar = dialect._quotechar if quoting != QUOTE_NONE else None
        doublequote = dialect._doublequote
        skipinitialspace = dialect._skipinitialspace
        limit = _field_limit[0]
        fields = []
        # The field being read: finished pieces, their length and whether a
        # quote opened it.
        pieces = []
        size = 0
        unquoted = True
        state = _START_RECORD
        self._reading = True
        while True:
            try:
                line = next(self._lines)
            except StopIteration:
                if size == 0 and state != _IN_QUOTED_FIELD:
                    raise
                if dialect._strict:
                    raise Error("unexpected end of data") from None
                fields.append(_field(pieces, unquoted, quoting))
                self._reading = False
                return fields
            if not self._reading:
                raise Error("iterator has already advanced the reader")
            if not isinstance(line, str):
                raise Error("iterator should return strings, not "
                            + _type_name(line)
                            + " (the file should be opened in text mode)")
            self._line_num += 1
            end = len(line)
            pos = 0
            while True:
                c = line[pos] if pos < end else ""
                if state == _IN_FIELD or state == _AFTER_ESCAPED_CRNL:
                    start = pos
                    while (c != "" and c != delimiter and c != "\n" and c != "\r"
                           and c != escapechar):
                        pos += 1
                        c = line[pos] if pos < end else ""
                    if pos > start:
                        size += pos - start
                        if size > limit:
                            raise Error("field larger than field limit (" + str(limit) + ")")
                        pieces.append(line[start:pos])
                    if c == "" and state == _AFTER_ESCAPED_CRNL:
                        # The record goes on after an escaped line end.
                        break
                    if c == escapechar:
                        state = _ESCAPED_CHAR
                    else:
                        fields.append(_field(pieces, unquoted, quoting))
                        pieces = []
                        size = 0
                        unquoted = True
                        if c == delimiter:
                            state = _START_FIELD
                        elif c == "":
                            state = _START_RECORD
                        else:
                            state = _EAT_CRNL
                elif state == _IN_QUOTED_FIELD:
                    start = pos
                    while c != "" and c != quotechar and c != escapechar:
                        pos += 1
                        c = line[pos] if pos < end else ""
                    if pos > start:
                        size += pos - start
                        if size > limit:
                            raise Error("field larger than field limit (" + str(limit) + ")")
                        pieces.append(line[start:pos])
                    if c == "":
                        break
                    if c == escapechar:
                        state = _ESCAPE_IN_QUOTED_FIELD
                    elif doublequote:
                        state = _QUOTE_IN_QUOTED_FIELD
                    else:
                        state = _IN_FIELD
                elif state == _START_RECORD and c == "":
                    # An empty line is an empty record.
                    break
                elif state == _START_RECORD and (c == "\n" or c == "\r"):
                    state = _EAT_CRNL
                elif state == _START_RECORD or state == _START_FIELD:
                    state = _START_FIELD
                    if c == "" or c == "\n" or c == "\r" or c == delimiter:
                        if c == delimiter and c == " " and skipinitialspace:
                            pass
                        else:
                            fields.append(_field(pieces, unquoted, quoting))
                            unquoted = True
                            if c == "":
                                state = _START_RECORD
                            elif c != delimiter:
                                state = _EAT_CRNL
                    elif c == quotechar:
                        unquoted = False
                        state = _IN_QUOTED_FIELD
                    elif c == escapechar:
                        state = _ESCAPED_CHAR
                    elif c == " " and skipinitialspace:
                        pass
                    else:
                        state = _IN_FIELD
                        continue
                elif state == _EAT_CRNL:
                    if c == "":
                        state = _START_RECORD
                    elif c != "\n" and c != "\r":
                        raise Error("new-line character seen in unquoted field - "
                                    "do you need to open the file with newline=''?")
                elif state == _QUOTE_IN_QUOTED_FIELD and c != quotechar and (
                        c == "" or c == delimiter or c == "\n" or c == "\r"):
                    fields.append(_field(pieces, unquoted, quoting))
                    pieces = []
                    size = 0
                    unquoted = True
                    if c == delimiter:
                        state = _START_FIELD
                    elif c == "":
                        state = _START_RECORD
                    else:
                        state = _EAT_CRNL
                else:
                    # An escaped character, or the one after a quote.
                    if state == _ESCAPED_CHAR:
                        state = _IN_FIELD
                        if c == "\n" or c == "\r":
                            state = _AFTER_ESCAPED_CRNL
                    elif state == _ESCAPE_IN_QUOTED_FIELD or c == quotechar:
                        state = _IN_QUOTED_FIELD
                    elif dialect._strict:
                        raise Error("'" + delimiter + "' expected after '" + quotechar + "'")
                    else:
                        state = _IN_FIELD
                    size += 1
                    if size > limit:
                        raise Error("field larger than field limit (" + str(limit) + ")")
                    pieces.append(c if c != "" else "\n")
                if pos >= end:
                    break
                pos += 1
            if state == _START_RECORD:
                self._reading = False
                return fields


# CPython's types carry the names of the functions that make them.
Reader.__name__ = Reader.__qualname__ = "reader"


def _field(pieces, unquoted, quoting):
    text = "".join(pieces)
    if unquoted:
        if text == "":
            if quoting == QUOTE_STRINGS or quoting == QUOTE_NOTNULL:
                return None
        elif quoting == QUOTE_NONNUMERIC or quoting == QUOTE_STRINGS:
            return float(text)
    return text


def _is_number(value):
    """Whether float(), int() or complex() takes the value as a number."""
    if isinstance(value, (int, float, complex)):
        return True
    cls = type(value)
    return (hasattr(cls, "__index__") or hasattr(cls, "__int__")
            or hasattr(cls, "__float__"))


class Writer:
    """CSV writer

    Writer objects are responsible for generating tabular data
    in CSV format from sequence input.
    """

    def __new__(cls, *args, **kwargs):
        raise TypeError("cannot create '_csv.writer' instances")

    def _open(self, fileobj, dialect):
        write = getattr(fileobj, "write", None)
        if not callable(write):
            raise TypeError('argument 1 must have a "write" method')
        self._write = write
        self._dialect = dialect

    @property
    def dialect(self):
        return self._dialect

    def writerow(self, row, /):
        """Construct and write a CSV record from an iterable of fields.

        Non-string elements will be converted to string.
        """
        dialect = self._dialect
        quoting = dialect._quoting
        quotechar = dialect._quotechar
        try:
            values = iter(row)
        except TypeError:
            raise Error("iterable expected, not " + _type_name(row)) from None
        needs_text = (dialect._delimiter == " " and dialect._skipinitialspace)
        parts = []
        null = False
        for value in values:
            null = value is None
            if quoting == QUOTE_ALL:
                quoted = True
            elif quoting == QUOTE_NONNUMERIC:
                quoted = not _is_number(value)
            elif quoting == QUOTE_STRINGS:
                quoted = isinstance(value, str)
            elif quoting == QUOTE_NOTNULL:
                quoted = not null
            else:
                quoted = False
            if null:
                text = ""
            elif isinstance(value, str):
                text = value
            else:
                text = str(value)
            if text == "":
                if needs_text:
                    if quoting == QUOTE_NONE or (null and quoting >= QUOTE_STRINGS):
                        raise Error("empty field must be quoted if delimiter is a "
                                    "space and skipinitialspace is true")
                    quoted = True
            else:
                text, special = _escaped(text, dialect)
                quoted = quoted or special
            if quoted:
                text = quotechar + text + quotechar
            parts.append(text)
        if len(parts) == 1 and parts[0] == "":
            if quoting == QUOTE_NONE or (null and quoting >= QUOTE_STRINGS):
                raise Error("single empty field record must be quoted")
            parts[0] = quotechar + quotechar
        return self._write(dialect._delimiter.join(parts) + dialect._lineterminator)

    def writerows(self, rows, /):
        """Construct and write a series of iterables to a csv file.

        Non-string elements will be converted to string.
        """
        for row in rows:
            self.writerow(row)


Writer.__name__ = Writer.__qualname__ = "writer"


def _escaped(text, dialect):
    """The field with its special characters escaped, and whether one of them
    has to be inside quotes."""
    delimiter = dialect._delimiter
    escapechar = dialect._escapechar
    quotechar = dialect._quotechar
    lineterminator = dialect._lineterminator
    unquotable = dialect._quoting == QUOTE_NONE
    pieces = []
    start = 0
    special = False
    for index in range(len(text)):
        c = text[index]
        if not (c == delimiter or c == escapechar or c == quotechar
                or c == "\n" or c == "\r" or c in lineterminator):
            continue
        prefix = None
        if unquotable or c == escapechar:
            prefix = escapechar
        elif c == quotechar:
            prefix = quotechar if dialect._doublequote else escapechar
            special = special or dialect._doublequote
        else:
            special = True
            continue
        if prefix is None:
            raise Error("need to escape, but no escapechar set")
        pieces.append(text[start:index])
        pieces.append(prefix)
        start = index
    if not pieces:
        return text, special
    pieces.append(text[start:])
    return "".join(pieces), special


def reader(iterable, /, dialect=None, **fmtparams):
    """Return a reader object that will process lines from the given iterable.

    The "iterable" argument can be any object that returns a line
    of input for each iteration, such as a file object or a list.  The
    optional "dialect" argument defines a CSV dialect.  The function
    also accepts optional keyword arguments which override settings
    provided by the dialect.

    The returned object is an iterator.  Each iteration returns a row
    of the CSV file (which can span multiple input lines).
    """
    result = object.__new__(Reader)
    result._open(iterable, Dialect(dialect, **fmtparams))
    return result


def writer(fileobj, /, dialect=None, **fmtparams):
    """Return a writer object that will write user data on the given file object.

    The "fileobj" argument can be any object that supports the file API.
    The optional "dialect" argument defines a CSV dialect.  The function
    also accepts optional keyword arguments which override settings
    provided by the dialect.
    """
    result = object.__new__(Writer)
    result._open(fileobj, Dialect(dialect, **fmtparams))
    return result


def register_dialect(name, /, dialect=None, **fmtparams):
    """Create a mapping from a string name to a CVS dialect.

    The optional "dialect" argument specifies the base dialect instance
    or the name of the registered dialect.  The function also accepts
    optional keyword arguments which override settings provided by the
    dialect.
    """
    if not isinstance(name, str):
        raise TypeError("dialect name must be a string")
    _dialects[name] = Dialect(dialect, **fmtparams)


def unregister_dialect(name):
    """Delete the name/dialect mapping associated with a string name."""
    if not isinstance(name, str) or name not in _dialects:
        raise Error("unknown dialect")
    del _dialects[name]


def get_dialect(name):
    """Return the dialect instance associated with name."""
    if name not in _dialects:
        raise Error("unknown dialect")
    return _dialects[name]


def list_dialects():
    """Return a list of all known dialect names."""
    return list(_dialects)


def field_size_limit(new_limit=_UNSET):
    """Sets an upper limit on parsed fields.

    Returns old limit. If limit is not given, no new limit is set and
    the old limit is returned
    """
    old_limit = _field_limit[0]
    if new_limit is not _UNSET:
        if type(new_limit) is not int:
            raise TypeError("limit must be an integer")
        if new_limit > 9223372036854775807 or new_limit < -9223372036854775808:
            raise OverflowError("Python int too large to convert to C ssize_t")
        _field_limit[0] = new_limit
    return old_limit
