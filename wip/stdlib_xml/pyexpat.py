"""Python wrapper for Expat parser."""

# This is a Python port of CPython's module of the same name and of the parser
# in Expat 2.11.0, which are both written in C. ``pyexpat.LICENSE.txt`` has the
# license of Expat, ``tokenize.LICENSE.txt`` that of CPython.
#
# The names of the parser's fields follow Expat where they have a counterpart
# there, because an exact copy of its behavior includes its positions, its
# state after an error, and when it reads a token that came in pieces.

import sys

import _expat_roles as _roles
import _expat_scan as _scan

EXPAT_VERSION = "expat_2.11.0"
version_info = (2, 11, 0)
native_encoding = "UTF-8"

XML_PARAM_ENTITY_PARSING_NEVER = 0
XML_PARAM_ENTITY_PARSING_UNLESS_STANDALONE = 1
XML_PARAM_ENTITY_PARSING_ALWAYS = 2

features = [
    ("sizeof(XML_Char)", 1), ("sizeof(XML_LChar)", 1), ("XML_DTD", 0),
    ("XML_CONTEXT_BYTES", 1024), ("XML_NS", 0), ("XML_BLAP_MAX_AMP", 100),
    ("XML_BLAP_ACT_THRES", 8388608), ("XML_GE", 0), ("XML_AT_MAX_AMP", 100),
    ("XML_AT_ACT_THRES", 67108864),
]


class ExpatError(Exception):
    __module__ = "xml.parsers.expat"


error = ExpatError

_ERRORS = (
    None,
    ("XML_ERROR_NO_MEMORY", "out of memory"),
    ("XML_ERROR_SYNTAX", "syntax error"),
    ("XML_ERROR_NO_ELEMENTS", "no element found"),
    ("XML_ERROR_INVALID_TOKEN", "not well-formed (invalid token)"),
    ("XML_ERROR_UNCLOSED_TOKEN", "unclosed token"),
    ("XML_ERROR_PARTIAL_CHAR", "partial character"),
    ("XML_ERROR_TAG_MISMATCH", "mismatched tag"),
    ("XML_ERROR_DUPLICATE_ATTRIBUTE", "duplicate attribute"),
    ("XML_ERROR_JUNK_AFTER_DOC_ELEMENT", "junk after document element"),
    ("XML_ERROR_PARAM_ENTITY_REF", "illegal parameter entity reference"),
    ("XML_ERROR_UNDEFINED_ENTITY", "undefined entity"),
    ("XML_ERROR_RECURSIVE_ENTITY_REF", "recursive entity reference"),
    ("XML_ERROR_ASYNC_ENTITY", "asynchronous entity"),
    ("XML_ERROR_BAD_CHAR_REF", "reference to invalid character number"),
    ("XML_ERROR_BINARY_ENTITY_REF", "reference to binary entity"),
    ("XML_ERROR_ATTRIBUTE_EXTERNAL_ENTITY_REF",
     "reference to external entity in attribute"),
    ("XML_ERROR_MISPLACED_XML_PI",
     "XML or text declaration not at start of entity"),
    ("XML_ERROR_UNKNOWN_ENCODING", "unknown encoding"),
    ("XML_ERROR_INCORRECT_ENCODING",
     "encoding specified in XML declaration is incorrect"),
    ("XML_ERROR_UNCLOSED_CDATA_SECTION", "unclosed CDATA section"),
    ("XML_ERROR_EXTERNAL_ENTITY_HANDLING",
     "error in processing external entity reference"),
    ("XML_ERROR_NOT_STANDALONE", "document is not standalone"),
    ("XML_ERROR_UNEXPECTED_STATE",
     "unexpected parser state - please send a bug report"),
    ("XML_ERROR_ENTITY_DECLARED_IN_PE", "entity declared in parameter entity"),
    ("XML_ERROR_FEATURE_REQUIRES_XML_DTD",
     "requested feature requires XML_DTD support in Expat"),
    ("XML_ERROR_CANT_CHANGE_FEATURE_ONCE_PARSING",
     "cannot change setting once parsing has begun"),
    ("XML_ERROR_UNBOUND_PREFIX", "unbound prefix"),
    ("XML_ERROR_UNDECLARING_PREFIX", "must not undeclare prefix"),
    ("XML_ERROR_INCOMPLETE_PE", "incomplete markup in parameter entity"),
    ("XML_ERROR_XML_DECL", "XML declaration not well-formed"),
    ("XML_ERROR_TEXT_DECL", "text declaration not well-formed"),
    ("XML_ERROR_PUBLICID", "illegal character(s) in public id"),
    ("XML_ERROR_SUSPENDED", "parser suspended"),
    ("XML_ERROR_NOT_SUSPENDED", "parser not suspended"),
    ("XML_ERROR_ABORTED", "parsing aborted"),
    ("XML_ERROR_FINISHED", "parsing finished"),
    ("XML_ERROR_SUSPEND_PE", "cannot suspend in external parameter entity"),
    ("XML_ERROR_RESERVED_PREFIX_XML",
     "reserved prefix (xml) must not be undeclared or bound to another "
     "namespace name"),
    ("XML_ERROR_RESERVED_PREFIX_XMLNS",
     "reserved prefix (xmlns) must not be declared or undeclared"),
    ("XML_ERROR_RESERVED_NAMESPACE_URI",
     "prefix must not be bound to one of the reserved namespace names"),
    ("XML_ERROR_INVALID_ARGUMENT", "invalid argument"),
    ("XML_ERROR_NO_BUFFER",
     "a successful prior call to function XML_GetBuffer is required"),
    ("XML_ERROR_AMPLIFICATION_LIMIT_BREACH",
     "limit on input amplification factor (from DTD and entities) breached"),
    ("XML_ERROR_NOT_STARTED", "parser not started"),
)

_NO_MEMORY = 1
_SYNTAX = 2
_NO_ELEMENTS = 3
_INVALID_TOKEN = 4
_UNCLOSED_TOKEN = 5
_PARTIAL_CHAR = 6
_TAG_MISMATCH = 7
_DUPLICATE_ATTRIBUTE = 8
_JUNK_AFTER_DOC_ELEMENT = 9
_PARAM_ENTITY_REF = 10
_UNDEFINED_ENTITY = 11
_RECURSIVE_ENTITY_REF = 12
_ASYNC_ENTITY = 13
_BAD_CHAR_REF = 14
_BINARY_ENTITY_REF = 15
_ATTRIBUTE_EXTERNAL_ENTITY_REF = 16
_MISPLACED_XML_PI = 17
_UNKNOWN_ENCODING = 18
_INCORRECT_ENCODING = 19
_UNCLOSED_CDATA_SECTION = 20
_EXTERNAL_ENTITY_HANDLING = 21
_NOT_STANDALONE = 22
_UNEXPECTED_STATE = 23
_ENTITY_DECLARED_IN_PE = 24
_CANT_CHANGE_FEATURE_ONCE_PARSING = 26
_UNBOUND_PREFIX = 27
_UNDECLARING_PREFIX = 28
_INCOMPLETE_PE = 29
_XML_DECL = 30
_TEXT_DECL = 31
_PUBLICID = 32
_ABORTED = 35
_FINISHED = 36
_RESERVED_PREFIX_XML = 38
_RESERVED_PREFIX_XMLNS = 39
_RESERVED_NAMESPACE_URI = 40
_INVALID_ARGUMENT = 41
_AMPLIFICATION_LIMIT_BREACH = 43
_NOT_STARTED = 44

# The handlers, in the order in which CPython numbers them.
_HANDLERS = (
    "StartElementHandler", "EndElementHandler", "ProcessingInstructionHandler",
    "CharacterDataHandler", "UnparsedEntityDeclHandler", "NotationDeclHandler",
    "StartNamespaceDeclHandler", "EndNamespaceDeclHandler", "CommentHandler",
    "StartCdataSectionHandler", "EndCdataSectionHandler", "DefaultHandler",
    "DefaultHandlerExpand", "NotStandaloneHandler", "ExternalEntityRefHandler",
    "StartDoctypeDeclHandler", "EndDoctypeDeclHandler", "EntityDeclHandler",
    "XmlDeclHandler", "ElementDeclHandler", "AttlistDeclHandler",
    "SkippedEntityHandler",
)
_START_ELEMENT = 0
_END_ELEMENT = 1
_PROCESSING_INSTRUCTION = 2
_CHARACTER_DATA = 3
_UNPARSED_ENTITY_DECL = 4
_NOTATION_DECL = 5
_START_NAMESPACE_DECL = 6
_END_NAMESPACE_DECL = 7
_COMMENT = 8
_START_CDATA_SECTION = 9
_END_CDATA_SECTION = 10
_DEFAULT = 11
_DEFAULT_EXPAND = 12
_NOT_STANDALONE_ = 13
_EXTERNAL_ENTITY_REF = 14
_START_DOCTYPE_DECL = 15
_END_DOCTYPE_DECL = 16
_ENTITY_DECL = 17
_XML_DECL_ = 18
_ELEMENT_DECL = 19
_ATTLIST_DECL = 20
_SKIPPED_ENTITY = 21

# States of a parser.
_INITIALIZED = 0
_PARSING = 1
_DONE = 2

# What runs on the next piece of input.
_P_ERROR = 0
_P_PROLOG_INIT = 1
_P_PROLOG = 2
_P_CONTENT = 3
_P_CDATA = 4
_P_IGNORE = 5
_P_EPILOG = 6
_P_INTERNAL_ENTITY = 7
_P_ENTITY_INIT = 8
_P_ENTITY_INIT2 = 9
_P_ENTITY_INIT3 = 10
_P_ENTITY_CONTENT = 11
_P_PARAM_INIT = 12
_P_PARAM = 13
_P_VALUE_INIT = 14
_P_VALUE = 15

# How the bytes of a token count for the amplification limit.
_DIRECT = 0
_EXPANSION = 1
_UNCOUNTED = 2

_CONTEXT_BYTES = 1024
_INIT_BUFFER_SIZE = 1024
_DATA_BUFFER_SIZE = 1024
_READ_SIZE = 2048
_CHUNK_SIZE = 1 << 20

_XML_NAMESPACE = "http://www.w3.org/XML/1998/namespace"
_XMLNS_NAMESPACE = "http://www.w3.org/2000/xmlns/"

_URI_CHARS = ("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789"
              "%-._~:/?#[]@!$&'()*+,;=")

_PREDEFINED = {b"lt": "<", b"gt": ">", b"amp": "&", b"apos": "'", b"quot": '"'}

_ATTRIBUTE_TYPES = ("CDATA", "ID", "IDREF", "IDREFS", "ENTITY", "ENTITIES",
                    "NMTOKEN", "NMTOKENS")

# What Expat allocates for each of these, without their names and texts.
_PARSER_SIZE = 3072
_ENTITY_SIZE = 104
_ELEMENT_SIZE = 96
_ATTRIBUTE_SIZE = 32
_PREFIX_SIZE = 24
_BINDING_SIZE = 64
_DEFAULT_SIZE = 24
_TAG_SIZE = 144
_NODE_SIZE = 64

_LAZY = object()


class _NoMemory(Exception):
    """The limit on allocated memory is reached."""


class _Input:
    """Bytes to parse, with the views that the scanner needs."""

    __slots__ = ("encoding", "data", "kinds", "codes", "shift", "size", "limit",
                 "next", "external")

    def __init__(self, encoding, data, external):
        self.encoding = encoding
        self.data = data
        self.kinds, self.codes = encoding.units(data)
        self.shift = encoding.shift
        self.size = len(self.kinds)
        # One more than the size if a byte is left over.
        self.limit = self.size + (len(data) & self.shift)
        # Where to go on; the counterpart of Expat's ``nextPtr``.
        self.next = 0
        # Whether positions in here are positions in the parser's input.
        self.external = external

    def offset(self, unit):
        return min(unit << self.shift, len(self.data))

    def raw(self, start, end):
        shift = self.shift
        return self.data[start << shift:end << shift]

    def text(self, start, end):
        shift = self.shift
        return self.encoding.text(self.data[start << shift:end << shift])

    def utf8(self, start, end):
        shift = self.shift
        return self.encoding.utf8(self.data[start << shift:end << shift])

    def ascii(self, unit, end):
        """The ASCII code of a unit; -1 if it is something else or at the end."""
        if unit >= end:
            return -1
        code = self.codes[unit]
        chars = self.encoding.chars
        if chars is not None:
            code = ord(chars[code])
        return code if code < 128 else -1

    def piece(self, start, end):
        """The end of the text from start that fits into Expat's data buffer."""
        if (end - start) * 3 <= _DATA_BUFFER_SIZE:
            return end
        encoding = self.encoding
        data = self.data
        chars = encoding.chars
        room = _DATA_BUFFER_SIZE
        high = 0 if encoding.big else 1
        while start < end:
            step = 1
            if not self.shift:
                code = data[start] if chars is None else ord(chars[data[start]])
            else:
                code = data[start * 2 + high] << 8 | data[start * 2 + 1 - high]
                if 0xD800 <= code <= 0xDBFF:
                    code = 0x10000
                    step = 2
            if code < 0x80:
                room -= 1
            elif code < 0x800:
                room -= 2
            elif code < 0x10000:
                room -= 3
            else:
                room -= 4
            if room < 0:
                break
            start += step
        return start


class _Prefix:
    __slots__ = ("name", "binding")

    def __init__(self, name):
        self.name = name
        self.binding = None


class _Binding:
    __slots__ = ("prefix", "uri", "attribute", "previous")

    def __init__(self, prefix, uri, attribute, previous):
        self.prefix = prefix
        # The namespace name and the separator.
        self.uri = uri
        self.attribute = attribute
        self.previous = previous


class _Attribute:
    __slots__ = ("name", "local", "prefix", "mark", "tokenized", "xmlns")

    def __init__(self, name):
        self.name = name
        self.local = name
        self.prefix = None
        # 1 if the current tag has it, 2 if it has it with a prefix.
        self.mark = 0
        self.tokenized = False
        self.xmlns = False


class _Default:
    __slots__ = ("attribute", "cdata", "value")

    def __init__(self, attribute, cdata, value):
        self.attribute = attribute
        self.cdata = cdata
        self.value = value


class _Element:
    __slots__ = ("name", "local", "prefix", "defaults", "first")

    def __init__(self, name):
        self.name = name
        self.local = name
        self.prefix = None
        self.defaults = []
        # The first declaration of each attribute, by name.
        self.first = {}


class _Entity:
    __slots__ = ("name", "text", "source", "processed", "scanned", "expanded",
                 "analyzed", "system_id", "base", "public_id", "notation",
                 "open", "has_more", "is_param", "is_internal")

    def __init__(self, name):
        self.name = name
        self.text = None
        self.source = None
        self.processed = 0
        self.scanned = 0
        self.expanded = 0
        self.analyzed = False
        self.system_id = None
        self.base = None
        self.public_id = None
        self.notation = None
        self.open = False
        self.has_more = False
        self.is_param = False
        self.is_internal = False


class _OpenEntity:
    __slots__ = ("entity", "level", "between")

    def __init__(self, entity, level, between):
        self.entity = entity
        self.level = level
        self.between = between


class _Tag:
    __slots__ = ("raw", "name", "bindings")

    def __init__(self, raw):
        self.raw = raw
        self.name = None
        self.bindings = None


class _Node:
    """One node of a content model."""

    __slots__ = ("kind", "quant", "name", "children")

    def __init__(self, kind, quant, name):
        self.kind = kind
        self.quant = quant
        self.name = name
        self.children = []


class _Dtd:
    __slots__ = ("general", "param", "elements", "attributes", "prefixes",
                 "default_prefix", "value", "keep_processing",
                 "has_param_refs", "standalone", "param_read", "in_element",
                 "nodes", "groups")

    def __init__(self):
        # The tables have UTF-8 names as keys.
        self.general = {}
        self.param = {}
        self.elements = {}
        self.attributes = {}
        self.prefixes = {}
        self.default_prefix = _Prefix(None)
        # The entity value that is being read.
        self.value = bytearray()
        self.keep_processing = True
        self.has_param_refs = False
        self.standalone = False
        self.param_read = False
        # The content model that is being read: its nodes and the open groups.
        self.in_element = False
        self.nodes = []
        self.groups = []


def _copy_entities(target, source):
    for key, old in source.items():
        new = _Entity(old.name)
        if old.system_id is not None:
            new.system_id = old.system_id
            new.base = old.base
            new.public_id = old.public_id
        else:
            new.text = old.text
        new.notation = old.notation
        new.is_param = old.is_param
        new.is_internal = old.is_internal
        target[key] = new


def _copy_dtd(new, old):
    for key, prefix in old.prefixes.items():
        new.prefixes[key] = _Prefix(prefix.name)
    for key, attribute in old.attributes.items():
        copy = _Attribute(attribute.name)
        copy.local = attribute.local
        copy.tokenized = attribute.tokenized
        prefix = attribute.prefix
        if prefix is not None:
            copy.xmlns = attribute.xmlns
            if prefix is old.default_prefix:
                copy.prefix = new.default_prefix
            else:
                copy.prefix = new.prefixes[prefix.name.encode()]
        new.attributes[key] = copy
    for key, element in old.elements.items():
        twin = _Element(element.name)
        twin.local = element.local
        if element.prefix is not None:
            twin.prefix = new.prefixes[element.prefix.name.encode()]
        for default in element.defaults:
            name = default.attribute.name.encode()
            copied = _Default(new.attributes[name], default.cdata, default.value)
            twin.defaults.append(copied)
            if name not in twin.first:
                twin.first[name] = copied
        new.elements[key] = twin
    _copy_entities(new.general, old.general)
    _copy_entities(new.param, old.param)
    new.param_read = old.param_read
    new.keep_processing = old.keep_processing
    new.has_param_refs = old.has_param_refs
    new.standalone = old.standalone
    new.in_element = old.in_element
    new.nodes = old.nodes
    new.groups = old.groups


def _lines(text):
    """Text with each line end as a line feed."""
    if "\r" in text:
        return text.replace("\r\n", "\n").replace("\r", "\n")
    return text


def _public_id(text):
    """A public identifier with its white space normalized."""
    return " ".join([word for word in
                     text.replace("\r", " ").replace("\n", " ").split(" ") if word])


def _f32(value):
    """The nearest number that a C float can hold."""
    from math import frexp, ldexp
    mantissa, exponent = frexp(value)
    value = ldexp(round(ldexp(mantissa, 24)), exponent - 24)
    return value if value < 3.5e38 else float("inf")


def _type_name(value):
    kind = type(value)
    if kind.__module__ == "builtins" or kind.__module__ == "__main__":
        return kind.__qualname__
    return kind.__module__ + "." + kind.__qualname__


def _bytes(data):
    """The bytes of any object with a buffer."""
    view = None
    try:
        view = memoryview(data)
    except TypeError:
        pass
    if view is None:
        raise TypeError("a bytes-like object is required, not '"
                        + _type_name(data) + "'")
    if not view.c_contiguous:
        raise BufferError("memoryview: underlying buffer is not C-contiguous")
    return view.tobytes()


def _integer(value):
    """What an int parameter of a C function makes of its argument."""
    if isinstance(value, int):
        return int(value)
    return int(bin(value), 2)


def _long(value, bits, name):
    value = _integer(value)
    if not -(1 << bits) <= value < 1 << bits:
        raise OverflowError("Python int too large to convert to C " + name)
    return value


def _string(value, where, optional):
    """Check a str parameter of a C function."""
    if value is None and optional:
        return None
    if not isinstance(value, str):
        kind = "None" if value is None else _type_name(value)
        raise TypeError(
            where + " must be str"
            + (" or None" if optional else "") + ", not " + kind)
    value.encode()
    if "\0" in value:
        raise ValueError("embedded null character")
    return str(value)


def _is_space(code):
    return code == 0x20 or code == 0x0A or code == 0x0D or code == 0x09


class _Handler:
    """An attribute that holds one of a parser's handlers."""

    __slots__ = ("__name__", "_index")

    def __init__(self, name, index):
        self.__name__ = name
        self._index = index

    def __get__(self, parser, kind=None):
        if parser is None:
            return self
        return parser._handlers[self._index]

    def __set__(self, parser, value):
        parser._set_handler(self._index, value)

    def __delete__(self, parser):
        raise RuntimeError("Cannot delete attribute")


class _Field:
    """An attribute of a parser, or a setting that can be changed but not deleted."""

    __slots__ = ("__name__", "_getter", "_setter")

    def __init__(self, name, getter, setter=None):
        self.__name__ = name
        self._getter = getter
        self._setter = setter

    def __get__(self, parser, kind=None):
        if parser is None:
            return self
        return self._getter(parser)

    def __set__(self, parser, value):
        if self._setter is None:
            self._refuse()
        self._setter(parser, value)

    def __delete__(self, parser):
        if self._setter is None:
            self._refuse()
        raise RuntimeError("Cannot delete attribute")

    def _refuse(self):
        if self.__name__ == "intern":
            raise AttributeError("readonly attribute")
        raise AttributeError("attribute '" + self.__name__
                             + "' of 'pyexpat.xmlparser' objects is not writable")


def _threshold(value):
    """Check an unsigned long long parameter of a C function."""
    value = _integer(value)
    if value < 0:
        raise ValueError("Cannot convert negative int")
    if value >> 64:
        raise OverflowError("Python int too large for C unsigned long long")
    return value


class xmlparser:
    """XML parser"""

    __module__ = "pyexpat"
    __slots__ = (
        # What the Python side of CPython's module keeps.
        "_handlers", "_exc", "_in_callback", "_parts", "_size", "_used",
        "_ordered", "_specified", "_prefixes", "_intern",
        # Whether the engine sees a character data handler, and which default
        # handler: 0 for none, -1 for one that does nothing.
        "_chars", "_default", "_expand", "_failed",
        # The hierarchy of parsers for the entities of one document.
        "_parent", "_root", "_direct", "_indirect", "_act_threshold",
        "_max_factor", "_alloc_threshold", "_alloc_factor",
        # Bytes allocated in the hierarchy and by this parser, and how many of
        # them are room for tags and attribute values that is used again.
        "_allocated", "_held", "_depth", "_room",
        # The input buffer: its bytes, chunks not yet joined to it, how much is
        # parsed and filled, and how much would fit.
        "_data", "_chunks", "_parsed", "_filled", "_capacity", "_end", "_index",
        "_request", "_partial", "_deferral", "_final", "_input",
        # Offsets in the buffer, -1 for none.
        "_event", "_position", "_line", "_column",
        "_state", "_error", "_processor", "_reenter", "_running",
        "_protocol", "_encoding", "_init_name",
        "_ns", "_separator", "_triplets", "_base",
        "_tags", "_open", "_open_atts", "_open_values", "_value_next",
        "_inherited", "_attrs", "_n_specified",
        "_dtd", "_param_parsing", "_foreign", "_is_param",
        "_role_state", "_document", "_sections", "_level", "_connectors",
        "_in_value",
        "_doctype_name", "_doctype_system", "_doctype_public",
        "_decl_element", "_decl_attribute", "_decl_type", "_decl_text",
        "_decl_cdata", "_decl_id", "_decl_entity",
        "_decl_notation", "_decl_notation_public",
    )

    def __new__(cls, *args, **kwargs):
        raise TypeError("cannot create 'pyexpat.xmlparser' instances")

    def __init_subclass__(cls, **kwargs):
        raise TypeError("type 'pyexpat.xmlparser' is not an acceptable base type")

    def __reduce_ex__(self, protocol, /):
        raise TypeError("cannot pickle 'xmlparser' object")

    def _setup(self, encoding, separator, intern, parent):
        self._handlers = [None] * len(_HANDLERS)
        self._exc = None
        self._in_callback = False
        self._parts = None
        self._size = 8192
        self._used = 0
        self._ordered = False
        self._specified = False
        self._prefixes = False
        self._intern = intern
        self._chars = False
        self._default = 0
        self._expand = True
        self._failed = False
        self._parent = parent
        self._root = self if parent is None else parent._root
        self._direct = 0
        self._indirect = 0
        self._act_threshold = 8388608
        self._max_factor = 100.0
        self._alloc_threshold = 67108864
        self._alloc_factor = 100.0
        self._allocated = 0
        self._held = 0
        self._depth = 0
        self._room = 0
        self._data = b""
        self._chunks = []
        self._parsed = 0
        self._filled = 0
        self._capacity = 0
        self._end = 0
        self._index = 0
        self._request = 0
        self._partial = 0
        self._deferral = True
        self._final = False
        self._input = None
        self._event = -1
        self._position = -1
        self._line = 0
        self._column = 0
        self._state = _INITIALIZED
        self._error = 0
        self._processor = _P_PROLOG_INIT
        self._reenter = False
        self._running = False
        self._protocol = encoding
        self._encoding = None
        self._init_name = ""
        self._ns = separator is not None
        self._separator = separator or ""
        self._triplets = False
        self._base = None
        self._tags = []
        self._open = []
        self._open_atts = []
        self._open_values = []
        self._value_next = 0
        self._inherited = []
        self._attrs = []
        self._n_specified = 0
        self._dtd = None
        self._param_parsing = XML_PARAM_ENTITY_PARSING_NEVER
        self._foreign = False
        self._is_param = False
        self._role_state = _roles.PROLOG_START
        self._document = True
        self._sections = 0
        self._level = 0
        self._connectors = []
        self._in_value = False
        self._doctype_name = None
        self._doctype_system = None
        self._doctype_public = None
        self._decl_element = None
        self._decl_attribute = None
        self._decl_type = None
        self._decl_text = ""
        self._decl_cdata = False
        self._decl_id = False
        self._decl_entity = None
        self._decl_notation = None
        self._decl_notation_public = None
        self._allocate(_PARSER_SIZE)

    # Calls of handlers.

    def _set_handler(self, index, value):
        if index == _CHARACTER_DATA and not self._flush():
            raise self._take()
        self._handlers[index] = value
        if index == _CHARACTER_DATA:
            self._chars = value is not None or self._in_callback
        elif index == _DEFAULT or index == _DEFAULT_EXPAND:
            if value is not None:
                self._default = index
            else:
                self._default = -1 if self._in_callback else 0
            self._expand = index == _DEFAULT_EXPAND
        elif index == _EXTERNAL_ENTITY_REF:
            self._failed = False

    def _take(self):
        """The exception that a handler left, to raise it."""
        problem = self._exc
        self._exc = None
        trace = problem.__traceback__
        if trace is not None:
            # Drop the frame of the call in this module.
            problem = problem.with_traceback(trace.tb_next)
        return problem

    def _drop_handlers(self):
        handlers = self._handlers
        for index in range(len(handlers)):
            handlers[index] = None
        self._chars = False
        self._default = -1
        self._expand = True
        self._failed = True

    def _fail(self, problem):
        """Stop after an exception in a handler."""
        self._exc = problem
        if self._state == _PARSING:
            self._state = _DONE
        elif self._state == _DONE:
            self._error = _FINISHED
        else:
            self._error = _NOT_STARTED
        self._drop_handlers()

    def _ready(self, index):
        """Whether to go on with a call of this handler."""
        return (self._handlers[index] is not None and self._exc is None
                and self._flush())

    def _call(self, index, args):
        handler = self._handlers[index]
        if handler is None:
            return
        self._in_callback = True
        try:
            handler(*args)
        except BaseException as problem:
            self._in_callback = False
            self._fail(problem)
        else:
            self._in_callback = False

    def _ask(self, index, args):
        """Call a handler that returns a C int; whether that is not zero."""
        handler = self._handlers[index]
        if handler is None:
            return False
        self._in_callback = True
        try:
            result = handler(*args)
        except BaseException as problem:
            self._in_callback = False
            self._fail(problem)
            return False
        answer = True
        try:
            answer = _long(result, 63, "long") & 0xFFFFFFFF != 0
        except Exception as problem:
            # Parsing goes on until the engine returns.
            problem.add_note("invalid '" + _HANDLERS[index].removesuffix("Handler")
                             + "' event handler return value")
            self._exc = problem
        self._in_callback = False
        return answer

    def _name(self, text):
        table = self._intern
        if table is None:
            return text
        return table.setdefault(text, text)

    def _send(self, text):
        """Call the character data handler."""
        handler = self._handlers[_CHARACTER_DATA]
        if handler is None:
            return False
        self._in_callback = True
        try:
            handler(text)
        except BaseException as problem:
            self._in_callback = False
            self._fail(problem)
            self._chars = True
            return False
        self._in_callback = False
        return True

    def _flush(self):
        if not self._used:
            return True
        text = "".join(self._parts)
        # The handler may change the buffering; it must not see this text again.
        self._parts = []
        self._used = 0
        return self._send(text)

    def _characters(self, text, size):
        """Report character data of size bytes in UTF-8."""
        handlers = self._handlers
        if self._exc is not None or handlers[_CHARACTER_DATA] is None:
            return
        if self._parts is None:
            self._send(text)
            return
        if size > self._size - self._used:
            if not self._flush() or handlers[_CHARACTER_DATA] is None:
                return
            if self._parts is None or size > self._size - self._used:
                self._send(text)
                return
        self._parts.append(text)
        self._used += size

    def _default_text(self, text):
        index = self._default
        if index > 0 and self._ready(index):
            self._call(index, (text,))

    def _report_default(self, source, start, end):
        if source.encoding.direct:
            self._default_text(source.text(start, end))
            return
        end = min(end, source.size)
        while True:
            stop = source.piece(start, end)
            self._default_text(source.text(start, stop))
            start = stop
            if source.external:
                self._event = source.offset(start)
            if start == end or not self._default:
                return

    def _report_text(self, source, start, end, more_events):
        """Report character data that has no line ends or references."""
        if source.encoding.direct:
            self._characters(source.text(start, end), end - start)
            return
        while True:
            stop = source.piece(start, end)
            if self._chars:
                text = source.text(start, stop)
                size = len(text) if text.isascii() else len(text.encode())
                self._characters(text, size)
            start = stop
            if start == end or not more_events:
                return
            if source.external:
                self._event = source.offset(start)

    def _report_pi(self, source, start, end):
        if self._handlers[_PROCESSING_INSTRUCTION] is None:
            if self._default:
                self._report_default(source, start, end)
            return
        if not self._ready(_PROCESSING_INSTRUCTION):
            return
        start += 2
        stop = _scan.name_end(source.kinds, start)
        target = self._name(source.text(start, stop))
        stop = _scan.skip_space(source.kinds, stop)
        self._call(_PROCESSING_INSTRUCTION,
                   (target, _lines(source.text(stop, max(stop, end - 2)))))

    def _report_comment(self, source, start, end):
        if self._handlers[_COMMENT] is None:
            if self._default:
                self._report_default(source, start, end)
            return
        if self._ready(_COMMENT):
            self._call(_COMMENT, (_lines(source.text(start + 4, end - 3)),))

    def _skipped(self, name, is_param):
        if self._ready(_SKIPPED_ENTITY):
            self._call(_SKIPPED_ENTITY, (self._name(name), is_param))

    def _external(self, context, entity):
        """Ask the application for an external entity."""
        index = _EXTERNAL_ENTITY_REF
        if not self._ready(index):
            return False
        return self._ask(index, (
            context, self._name(entity.base), self._name(entity.system_id),
            self._name(entity.public_id)))

    def _has_external(self):
        # After an exception in a handler a function that returns 0 is left.
        return self._handlers[_EXTERNAL_ENTITY_REF] is not None or self._failed

    def _standalone(self):
        """Whether the application accepts a document that is not standalone."""
        if self._handlers[_NOT_STANDALONE_] is None:
            return True
        if not self._ready(_NOT_STANDALONE_):
            return False
        return self._ask(_NOT_STANDALONE_, ())

    # The amplification limit.

    def _tolerated(self, size, account):
        if account == _UNCOUNTED:
            return True
        root = self._root
        if account == _DIRECT and root is self:
            root._direct += size
        else:
            root._indirect += size
        return root._within(0)

    def _within(self, extra):
        direct = self._direct
        if direct + self._indirect + extra < self._act_threshold:
            return True
        indirect = _f32(_f32(self._indirect) + _f32(extra))
        # Without any input, assume the shortest reference to an entity.
        base = _f32(direct) if direct else 22.0
        return _f32(_f32(base + indirect) / base) <= self._max_factor

    # The limit on allocated memory. This is an estimate of what Expat would
    # allocate for the same document.

    def _allocate(self, size):
        root = self._root
        total = root._allocated + size
        if total >= root._alloc_threshold:
            direct = root._direct
            if not direct or _f32(_f32(total) / _f32(direct)) > root._alloc_factor:
                raise _NoMemory
        root._allocated = total
        self._held += size

    def _finish(self):
        self._state = _DONE
        if self._parent is not None and not self._is_param:
            self._root._allocated -= self._held
            self._held = 0

    # The input buffer and positions in it.

    def _join(self):
        chunks = self._chunks
        if chunks:
            self._data = b"".join([self._data, *chunks])
            self._chunks = []

    def _get_buffer(self, size):
        """Make room for size bytes."""
        if self._running:
            return False
        if self._state == _DONE:
            self._error = _FINISHED
            return False
        self._request = size
        capacity = self._capacity
        if not capacity or size > capacity - self._filled:
            parsed = self._parsed
            keep = min(parsed, _CONTEXT_BYTES)
            needed = size + self._filled - parsed + keep
            if not capacity or needed > capacity:
                capacity = capacity or _INIT_BUFFER_SIZE
                while capacity < needed:
                    capacity *= 2
                try:
                    self._allocate(capacity - self._capacity)
                except _NoMemory:
                    self._error = _NO_MEMORY
                    return False
                self._capacity = capacity
            drop = parsed - keep
            if drop:
                self._data = self._data[drop:]
                self._parsed -= drop
                self._filled -= drop
            self._event = -1
            self._position = -1
        return True

    def _advance(self, to):
        """Count the lines and columns up to an offset."""
        start = self._position
        if 0 <= start < to:
            source = self._input
            shift = source.shift
            self._line, self._column = _scan.advance(
                source.kinds, start >> shift, to >> shift, self._line, self._column)
        self._position = to

    def _locate(self):
        event = self._event
        if event >= 0 and event >= self._position:
            self._advance(event)

    def _line_number(self):
        self._locate()
        return self._line + 1

    def _column_number(self):
        self._locate()
        return self._column

    def _byte_index(self):
        if self._event < 0:
            return -1
        return self._index - (self._end - self._event)

    def _begin(self):
        """Check that more input can be parsed."""
        if self._running:
            return False
        if self._state == _DONE:
            self._error = _FINISHED
            return False
        if self._state == _INITIALIZED:
            if self._parent is None and self._ns:
                try:
                    self._set_context("xml=" + _XML_NAMESPACE)
                except _NoMemory:
                    self._error = _NO_MEMORY
                    return False
            self._state = _PARSING
        return True

    def _parse(self, data, final):
        if not self._begin():
            return False
        if self._index:
            return self._get_buffer(len(data)) and self._parse_buffer(data, final)
        # The first input is parsed where it is; the buffer gets what is left.
        size = len(data)
        buffer = self._capacity
        capacity = buffer
        self._request = size
        self._index = size
        self._final = final
        self._data = data
        self._parsed = 0
        self._filled = size
        self._capacity = size
        self._end = size
        self._position = 0
        self._event = -1
        problem = self._process()
        self._error = problem
        event = self._event
        if problem:
            if event >= 0:
                self._advance(event)
                self._index -= size - event
                capacity = capacity or _INIT_BUFFER_SIZE
                event = 0
            self._event = event
            self._position = event
            self._end = 0
            self._data = b""
            self._parsed = 0
            self._filled = 0
            self._capacity = capacity
            self._processor = _P_ERROR
            return False
        parsed = self._parsed
        context = 0
        if self._open or self._open_atts or self._open_values:
            if 0 <= event <= parsed:
                context = parsed - event
        if final:
            self._finish()
        self._advance(parsed)
        left = size - parsed
        keep = max(_CONTEXT_BYTES, context)
        copied = size if keep > parsed else keep + left
        capacity = capacity or _INIT_BUFFER_SIZE
        while capacity < copied:
            capacity *= 2
        if capacity > buffer:
            try:
                self._allocate(capacity - buffer)
            except _NoMemory:
                self._error = _NO_MEMORY
                self._data = b""
                self._parsed = 0
                self._filled = 0
                self._capacity = buffer
                self._event = -1
                self._position = -1
                self._processor = _P_ERROR
                return False
        self._data = data[size - copied:]
        self._capacity = capacity
        self._filled = copied
        self._end = copied
        self._parsed = copied - left
        self._position = copied - left
        self._event = copied - left - context
        return True

    def _parse_buffer(self, data, final):
        """Parse data for which ``_get_buffer`` made room."""
        if not self._begin():
            return False
        size = len(data)
        self._position = self._parsed
        if size:
            self._chunks.append(data)
        self._filled += size
        self._end = self._filled
        self._index += size
        self._final = final
        problem = self._process()
        self._error = problem
        if problem:
            self._processor = _P_ERROR
            return False
        if final and self._state != _DONE:
            self._finish()
            return True
        parsed = self._parsed
        self._advance(parsed)
        if not (self._open or self._open_atts or self._open_values):
            if self._event < parsed:
                self._event = parsed
        return True

    def _process(self):
        """Run the current processor on the buffer and move ``_parsed`` on."""
        parsed = self._parsed
        have = self._filled - parsed
        if self._deferral and not self._final:
            # Do not scan a long token again for each small piece of it.
            room = parsed - min(parsed, _CONTEXT_BYTES) + self._capacity - self._filled
            if have < 2 * self._partial and self._request <= room:
                return 0
        self._join()
        encoding = self._encoding
        if encoding is None:
            encoding = _scan.family(self._ns)["UTF-8"]
        source = _Input(encoding, self._data, True)
        source.next = parsed >> source.shift
        self._input = source
        self._running = True
        problem = _NO_MEMORY
        try:
            while True:
                problem = self._run(self._input.next)
                if self._state != _PARSING:
                    self._reenter = False
                if not self._reenter:
                    break
                self._reenter = False
                if problem:
                    break
        except _NoMemory:
            problem = _NO_MEMORY
        finally:
            self._running = False
        source = self._input
        self._parsed = source.offset(source.next)
        if not problem:
            self._partial = have if self._parsed == parsed else 0
        return problem

    def _run(self, start):
        processor = self._processor
        if processor == _P_CONTENT:
            return self._run_content(start)
        if processor == _P_INTERNAL_ENTITY:
            return self._run_internal_entity()
        if processor == _P_PROLOG:
            return self._run_prolog(start)
        if processor == _P_CDATA:
            return self._run_cdata(start)
        if processor == _P_EPILOG:
            return self._run_epilog(start)
        if processor == _P_ENTITY_CONTENT:
            return self._run_entity_content(start)
        if processor == _P_IGNORE:
            return self._run_ignore(start)
        if processor == _P_VALUE:
            return self._run_value(start)
        if processor == _P_PARAM:
            return self._run_param(start)
        if processor == _P_VALUE_INIT:
            return self._run_value_init(start)
        if processor == _P_ENTITY_INIT2:
            return self._run_entity_init2(start)
        if processor == _P_ENTITY_INIT3:
            return self._run_entity_init3(start)
        if processor == _P_ERROR:
            return self._error
        problem = self._init_encoding()
        if problem:
            return problem
        if processor == _P_PROLOG_INIT:
            self._processor = _P_PROLOG
            return self._run_prolog(start)
        if processor == _P_ENTITY_INIT:
            self._processor = _P_ENTITY_INIT2
            return self._run_entity_init2(start)
        self._dtd.param_read = True
        if self._in_value:
            self._processor = _P_VALUE_INIT
            return self._run_value_init(start)
        self._processor = _P_PARAM
        return self._run_param(start)

    # Encodings.

    def _use(self, encoding):
        """Read the rest of the input in another encoding."""
        self._encoding = encoding
        old = self._input
        if old.encoding is encoding:
            return
        source = _Input(encoding, old.data, True)
        source.next = old.next << old.shift >> source.shift
        self._input = source

    def _init_encoding(self):
        name = self._protocol
        if name is None:
            self._init_name = ""
        elif name.isascii() and name.upper() in _scan.family(self._ns):
            self._init_name = name.upper()
        else:
            return self._unknown_encoding(name)
        self._encoding = None
        return 0

    def _unknown_encoding(self, name):
        if self._exc is not None:
            return _UNKNOWN_ENCODING
        try:
            chars = bytes(range(256)).decode(name, "replace")
            if len(chars) != 256:
                raise ValueError("multi-byte encodings are not supported")
        except Exception as problem:
            self._exc = problem
            return _UNKNOWN_ENCODING
        encoding = _scan.mapped(chars, self._ns)
        if encoding is None:
            return _UNKNOWN_ENCODING
        self._use(encoding)
        return 0

    def _detect(self, start, in_content):
        """Find the encoding from the first bytes of an entity.

        Returns a token, or -1 if the encoding is now known and the first
        token starts there.
        """
        data = self._input.data
        size = len(data)
        if start >= size:
            return start << 7 | _scan.NONE
        name = self._init_name
        first = data[start]
        wide = name.startswith("UTF-16")
        # A text entity in a known encoding begins with text.
        plain = in_content and name == "ISO-8859-1"
        family = _scan.family(self._ns)
        if start + 1 == size:
            if wide or first == 0 or first == 0x3C or (first >= 0xEF and not plain
                                                       and first in (0xEF, 0xFE, 0xFF)):
                return start << 7 | _scan.PARTIAL
        else:
            second = data[start + 1]
            if first == 0xFE and second == 0xFF:
                if not plain:
                    self._use(family["UTF-16BE"])
                    return (start + 2 >> 1) << 7 | _scan.BOM
            elif first == 0xFF and second == 0xFE:
                if not plain:
                    self._use(family["UTF-16LE"])
                    return (start + 2 >> 1) << 7 | _scan.BOM
            elif first == 0x3C and second == 0:
                if not (in_content and (name == "UTF-16" or name == "UTF-16BE")):
                    self._use(family["UTF-16LE"])
                    return -1
            elif first == 0xEF and second == 0xBB:
                if not (plain or (in_content and wide)):
                    if start + 2 == size:
                        return start << 7 | _scan.PARTIAL
                    if data[start + 2] == 0xBF:
                        self._use(family["UTF-8"])
                        return (start + 3) << 7 | _scan.BOM
            elif first == 0:
                if not (in_content and name == "UTF-16LE"):
                    self._use(family["UTF-16BE"])
                    return -1
            elif second == 0 and not in_content:
                self._use(family["UTF-16LE"])
                return -1
        self._use(family[name or "UTF-8"])
        return -1

    def _prolog_token(self, start):
        if self._encoding is None:
            token = self._detect(start, False)
            if token >= 0:
                return token
        source = self._input
        if source.size <= start < source.limit:
            return start << 7 | _scan.PARTIAL
        return _scan.prolog(source.kinds, source.codes, start, source.size)

    def _content_token(self, start):
        if self._encoding is None:
            token = self._detect(start, True)
            if token >= 0:
                return token
        source = self._input
        if source.size <= start < source.limit:
            return start << 7 | _scan.PARTIAL
        return _scan.content(source.kinds, source.codes, start, source.size, [])

    def _pseudo_attribute(self, source, p, end):
        """Parse one part of an XML declaration.

        Returns whether it is well-formed, the start and end of its name, the
        start of its value, and where to go on or where the error is. The name
        starts at -1 at the end of the declaration.
        """
        if p == end:
            return True, -1, -1, -1, p
        if not _is_space(source.ascii(p, end)):
            return False, -1, -1, -1, p
        before = p
        while _is_space(source.ascii(p, end)):
            p += 1
        if p == end:
            return True, -1, -1, -1, before
        name = p
        while True:
            code = source.ascii(p, end)
            if code == -1:
                return False, name, -1, -1, p
            if code == 0x3D:
                name_end = p
                break
            if _is_space(code):
                name_end = p
                while _is_space(source.ascii(p, end)):
                    p += 1
                if source.ascii(p, end) != 0x3D:
                    return False, name, name_end, -1, p
                break
            p += 1
        if p == name:
            return False, name, name_end, -1, p
        p += 1
        while _is_space(source.ascii(p, end)):
            p += 1
        quote = source.ascii(p, end)
        if quote != 0x22 and quote != 0x27:
            return False, name, name_end, -1, p
        p += 1
        value = p
        while True:
            code = source.ascii(p, end)
            if code == quote:
                return True, name, name_end, value, p + 1
            if not (0x61 <= code <= 0x7A or 0x41 <= code <= 0x5A
                    or 0x30 <= code <= 0x39 or code in (0x2E, 0x2D, 0x5F)):
                return False, name, name_end, value, p
            p += 1

    def _parse_declaration(self, source, p, end, in_text):
        """The version, the range of the encoding's name and the standalone flag.

        Returns the place of an error as an int.
        """
        codes = source.codes
        p += 5
        end -= 2
        version = None
        first = -1
        last = -1
        fine, name, name_end, value, p = self._pseudo_attribute(source, p, end)
        if not fine or name < 0:
            return p
        if bytes(codes[name:name_end]) != b"version":
            if not in_text:
                return name
        else:
            number = bytes(codes[value:p - 1])
            if number[:2] != b"1." or not number[2:].isdigit():
                return value
            version = number.decode()
            fine, name, name_end, value, p = self._pseudo_attribute(source, p, end)
            if not fine:
                return p
            if name < 0:
                if in_text:
                    return p
                return version, first, last, -1
        if bytes(codes[name:name_end]) == b"encoding":
            code = source.ascii(value, end)
            if not (0x61 <= code <= 0x7A or 0x41 <= code <= 0x5A):
                return value
            first = value
            last = p - 1
            fine, name, name_end, value, p = self._pseudo_attribute(source, p, end)
            if not fine:
                return p
            if name < 0:
                return version, first, last, -1
        if in_text or bytes(codes[name:name_end]) != b"standalone":
            return name
        answer = bytes(codes[value:p - 1])
        if answer != b"yes" and answer != b"no":
            return value
        while _is_space(source.ascii(p, end)):
            p += 1
        if p != end:
            return p
        return version, first, last, 1 if answer == b"yes" else 0

    def _xml_declaration(self, in_text, start, end):
        source = self._input
        if not self._tolerated((end - start) << source.shift, _DIRECT):
            return _AMPLIFICATION_LIMIT_BREACH
        parts = self._parse_declaration(source, start, end, in_text)
        if isinstance(parts, int):
            self._event = source.offset(parts)
            return _TEXT_DECL if in_text else _XML_DECL
        version, first, last, standalone = parts
        if not in_text and standalone == 1:
            self._dtd.standalone = True
            if self._param_parsing == XML_PARAM_ENTITY_PARSING_UNLESS_STANDALONE:
                self._param_parsing = XML_PARAM_ENTITY_PARSING_NEVER
        name = None if first < 0 else source.text(first, last)
        if self._handlers[_XML_DECL_] is not None:
            if self._ready(_XML_DECL_):
                self._call(_XML_DECL_, (version, name, standalone))
        elif self._default:
            self._report_default(source, start, end)
        if self._protocol is not None or name is None:
            return 0
        current = self._encoding
        if len(name) < 128:
            upper = name.upper()
            if upper == "UTF-16" and current.shift:
                return 0
            encoding = None
            if upper != "INTERNAL":
                encoding = _scan.family(self._ns).get(upper)
            if encoding is not None:
                if encoding.shift != current.shift or (
                        current.shift and encoding is not current):
                    self._event = source.offset(first)
                    return _INCORRECT_ENCODING
                self._use(encoding)
                return 0
        problem = self._unknown_encoding(name)
        if problem:
            self._event = source.offset(first)
        return problem

    # Content.

    def _run_content(self, start):
        return self._content(self._input, start, 0 if self._parent is None else 1,
                             not self._final, _DIRECT)

    def _run_entity_content(self, start):
        return self._content(self._input, start, 1, not self._final, _EXPANSION)

    def _run_entity_init2(self, start):
        found = self._content_token(start)
        token = found & 127
        source = self._input
        final = self._final
        if token == _scan.BOM:
            after = found >> 7
            if not self._tolerated((after - start) << source.shift, _DIRECT):
                return _AMPLIFICATION_LIMIT_BREACH
            if after == source.limit and not final:
                source.next = after
                return 0
            start = after
        elif token == _scan.PARTIAL or token == _scan.PARTIAL_CHAR:
            if not final:
                source.next = start
                return 0
            self._event = source.offset(start)
            return _UNCLOSED_TOKEN if token == _scan.PARTIAL else _PARTIAL_CHAR
        elif token == _scan.NONE:
            if not final:
                source.next = start
            return 0
        self._processor = _P_ENTITY_INIT3
        return self._run_entity_init3(start)

    def _run_entity_init3(self, start):
        source = self._input
        self._event = source.offset(start)
        found = self._content_token(start)
        token = found & 127
        if token == _scan.XML_DECL:
            after = found >> 7
            problem = self._xml_declaration(True, start, after)
            if problem:
                return problem
            if self._state == _DONE:
                return _ABORTED
            if self._reenter:
                return _UNEXPECTED_STATE
            start = after << source.shift >> self._input.shift
        elif token == _scan.PARTIAL or token == _scan.PARTIAL_CHAR:
            if not self._final:
                source.next = start
                return 0
            return _UNCLOSED_TOKEN if token == _scan.PARTIAL else _PARTIAL_CHAR
        self._processor = _P_ENTITY_CONTENT
        # The entity's content counts as one level.
        self._tags.append(None)
        return self._run_entity_content(start)

    def _content(self, source, s, first_level, more, account):
        dtd = self._dtd
        tags = self._tags
        handlers = self._handlers
        external = source.external
        encoding = source.encoding
        kinds = source.kinds
        codes = source.codes
        shift = source.shift
        size = source.size
        limit = source.limit
        root = self._root
        counted = account == _DIRECT and root is self
        atts = []
        if external:
            self._event = source.offset(s)
        while True:
            if s >= size and s < limit:
                found = s << 7 | _scan.PARTIAL
            else:
                found = _scan.content(kinds, codes, s, size, atts)
            token = found & 127
            after = found >> 7
            if token > _scan.NONE:
                if token < _scan.START_TAG_WITH_ATTS:
                    # A carriage return or a bracket at the end of the input.
                    width = 0 if more else limit - s
                else:
                    width = after - s
                if counted and not root._indirect:
                    root._direct += width << shift
                    if root._direct >= root._act_threshold and not root._within(0):
                        return _AMPLIFICATION_LIMIT_BREACH
                elif not self._tolerated(width << shift, account):
                    return _AMPLIFICATION_LIMIT_BREACH

            if token == _scan.DATA_CHARS:
                if self._chars:
                    self._report_text(source, s, after, True)
                elif self._default:
                    self._report_default(source, s, after)

            elif token == _scan.START_TAG_NO_ATTS or token == _scan.START_TAG_WITH_ATTS:
                tag = _Tag(source.raw(s + 1, _scan.name_end(kinds, s + 1)))
                tag.bindings = []
                tags.append(tag)
                if len(tags) > self._depth:
                    self._depth = len(tags)
                    self._allocate(_TAG_SIZE + len(tag.raw))
                problem = self._start_tag(source, tag, atts, account)
                if problem:
                    return problem
                atts = []
                if handlers[_START_ELEMENT] is not None:
                    self._start_element(tag.name)
                elif self._default:
                    self._report_default(source, s, after)

            elif token == _scan.END_TAG:
                if len(tags) == first_level:
                    return _ASYNC_ENTITY
                stop = _scan.name_end(kinds, s + 2)
                tag = tags[-1]
                if tag.raw != source.raw(s + 2, stop):
                    if external:
                        self._event = source.offset(s + 2)
                    return _TAG_MISMATCH
                tags.pop()
                if handlers[_END_ELEMENT] is not None:
                    if self._exc is None and self._flush():
                        self._call(_END_ELEMENT, (self._name(tag.name),))
                elif self._default:
                    self._report_default(source, s, after)
                if tag.bindings:
                    self._unbind(tag.bindings)
                if not tags and self._state != _DONE:
                    if not self._reenter:
                        return self._run_epilog(after)
                    self._processor = _P_EPILOG

            elif token == _scan.DATA_NEWLINE:
                if self._chars:
                    self._characters("\n", 1)
                elif self._default:
                    self._report_default(source, s, after)

            elif token == _scan.EMPTY_ELEMENT_NO_ATTS or token == _scan.EMPTY_ELEMENT_WITH_ATTS:
                tag = _Tag(source.raw(s + 1, _scan.name_end(kinds, s + 1)))
                tag.bindings = []
                problem = self._start_tag(source, tag, atts, _UNCOUNTED)
                if problem:
                    self._unbind(tag.bindings)
                    return problem
                atts = []
                unseen = True
                if handlers[_START_ELEMENT] is not None:
                    self._start_element(tag.name)
                    unseen = False
                if handlers[_END_ELEMENT] is not None:
                    if handlers[_START_ELEMENT] is not None and external:
                        self._event = source.offset(after)
                    if self._exc is None and self._flush():
                        self._call(_END_ELEMENT, (self._name(tag.name),))
                    unseen = False
                if unseen and self._default:
                    self._report_default(source, s, after)
                if tag.bindings:
                    self._unbind(tag.bindings)
                if not tags and self._state != _DONE:
                    if not self._reenter:
                        return self._run_epilog(after)
                    self._processor = _P_EPILOG

            elif token == _scan.ENTITY_REF:
                problem = self._content_reference(source, s, after)
                if problem:
                    return problem

            elif token == _scan.CHAR_REF:
                code = _scan.reference_number(codes, s)
                if code < 0:
                    return _BAD_CHAR_REF
                if self._chars:
                    text = chr(code)
                    self._characters(text, len(text.encode()))
                elif self._default:
                    self._report_default(source, s, after)

            elif token == _scan.NONE:
                if more:
                    source.next = s
                    return 0
                if first_level > 0:
                    if len(tags) != first_level:
                        return _ASYNC_ENTITY
                    source.next = s
                    return 0
                return _NO_ELEMENTS

            elif token == _scan.INVALID:
                if external:
                    self._event = source.offset(after)
                return _INVALID_TOKEN

            elif token == _scan.PARTIAL or token == _scan.PARTIAL_CHAR:
                if more:
                    source.next = s
                    return 0
                return _UNCLOSED_TOKEN if token == _scan.PARTIAL else _PARTIAL_CHAR

            elif token == _scan.TRAILING_CR or token == _scan.TRAILING_RSQB:
                if more:
                    source.next = s
                    return 0
                if self._chars:
                    if token == _scan.TRAILING_CR:
                        self._characters("\n", 1)
                    else:
                        self._report_text(source, s, size, False)
                elif self._default:
                    self._report_default(source, s, limit)
                if first_level == 0 or len(tags) != first_level:
                    if token == _scan.TRAILING_RSQB and external:
                        self._event = source.offset(limit)
                    return _NO_ELEMENTS if first_level == 0 else _ASYNC_ENTITY
                source.next = limit
                return 0

            elif token == _scan.CDATA_SECT_OPEN:
                if handlers[_START_CDATA_SECTION] is not None:
                    if self._ready(_START_CDATA_SECTION):
                        self._call(_START_CDATA_SECTION, ())
                elif self._default:
                    self._report_default(source, s, after)
                problem = self._cdata(source, after, more, account)
                if problem > 0:
                    return problem
                if problem < 0:
                    self._processor = _P_CDATA
                    return 0
                after = source.next

            elif token == _scan.XML_DECL:
                return _MISPLACED_XML_PI

            elif token == _scan.PI:
                self._report_pi(source, s, after)

            elif token == _scan.COMMENT:
                self._report_comment(source, s, after)

            elif self._default:
                self._report_default(source, s, after)

            if self._state == _DONE:
                if external:
                    self._event = source.offset(after)
                return _ABORTED
            if self._reenter:
                source.next = after
                return 0
            s = after
            if external:
                self._event = s << shift

    def _start_element(self, name):
        if not self._ready(_START_ELEMENT):
            return
        attrs = self._attrs
        count = self._n_specified if self._specified else len(attrs)
        if self._ordered:
            found = attrs[:count]
            if self._intern is not None:
                for index in range(0, count, 2):
                    found[index] = self._name(found[index])
        else:
            found = {}
            for index in range(0, count, 2):
                found[self._name(attrs[index])] = attrs[index + 1]
        name = self._name(name)
        handler = self._handlers[_START_ELEMENT]
        if handler is None:
            return
        self._in_callback = True
        try:
            handler(name, found)
        except BaseException as problem:
            self._in_callback = False
            self._fail(problem)
        else:
            self._in_callback = False

    def _content_reference(self, source, s, after):
        dtd = self._dtd
        key = source.utf8(s + 1, after - 1)
        char = _PREDEFINED.get(key)
        if char is not None:
            self._tolerated(1, _EXPANSION)
            if self._chars:
                self._characters(char, 1)
            elif self._default:
                self._report_default(source, s, after)
            return 0
        entity = dtd.general.get(key)
        if not dtd.has_param_refs or dtd.standalone:
            if entity is None:
                return _UNDEFINED_ENTITY
            if not entity.is_internal:
                return _ENTITY_DECLARED_IN_PE
        elif entity is None:
            if self._handlers[_SKIPPED_ENTITY] is not None:
                self._skipped(key.decode(), 0)
            elif self._default:
                self._report_default(source, s, after)
            return 0
        if entity.open:
            return _RECURSIVE_ENTITY_REF
        if entity.notation is not None:
            return _BINARY_ENTITY_REF
        if entity.text is not None:
            if self._expand:
                return self._open_entity(entity, False, self._open)
            if self._handlers[_SKIPPED_ENTITY] is not None:
                self._skipped(entity.name, 0)
            elif self._default:
                self._report_default(source, s, after)
        elif self._has_external():
            entity.open = True
            context = self._get_context()
            entity.open = False
            if not self._external(context, entity):
                return _EXTERNAL_ENTITY_HANDLING
        elif self._default:
            self._report_default(source, s, after)
        return 0

    # Tags, attributes and namespaces.

    def _start_tag(self, source, tag, atts, account):
        """Find a tag's name and attributes; an error or 0."""
        dtd = self._dtd
        direct = source.encoding.direct
        key = tag.raw if direct else source.encoding.utf8(tag.raw)
        element = dtd.elements.get(key)
        if element is None:
            element = self._new_element(key)
        attributes = dtd.attributes
        names = []
        values = []
        prefixed = 0
        for index in range(0, len(atts), 5):
            start = atts[index]
            end = atts[index + 1]
            name = source.raw(start, end) if direct else source.utf8(start, end)
            attribute = attributes.get(name)
            if attribute is None:
                attribute = self._new_attribute(name)
            if attribute.mark:
                if source.external:
                    self._event = source.offset(start)
                return _DUPLICATE_ATTRIBUTE
            attribute.mark = 1
            start = atts[index + 2]
            end = atts[index + 3]
            if atts[index + 4]:
                value = source.text(start, end)
            else:
                cdata = True
                if attribute.tokenized:
                    default = element.first.get(name)
                    if default is not None:
                        cdata = default.cdata
                pool = bytearray()
                problem = self._attribute_value(source, cdata, start, end, pool,
                                                False, account)
                if problem:
                    return problem
                value = pool.decode()
            if attribute.prefix is not None:
                if attribute.xmlns:
                    problem = self._bind(attribute.prefix, attribute, value,
                                         tag.bindings)
                    if problem:
                        return problem
                    continue
                prefixed += 1
                attribute.mark = 2
            names.append(attribute)
            values.append(value)
        self._n_specified = 2 * len(names)
        for default in element.defaults:
            attribute = default.attribute
            if attribute.mark or default.value is None:
                continue
            if attribute.prefix is not None:
                if attribute.xmlns:
                    problem = self._bind(attribute.prefix, attribute, default.value,
                                         tag.bindings)
                    if problem:
                        return problem
                    continue
                attribute.mark = 2
                prefixed += 1
            else:
                attribute.mark = 1
            names.append(attribute)
            values.append(default.value)
        attrs = []
        if prefixed:
            seen = set()
            for index in range(len(names)):
                attribute = names[index]
                name = attribute.name
                if attribute.mark == 2:
                    binding = attribute.prefix.binding
                    if binding is None:
                        return _UNBOUND_PREFIX
                    name = binding.uri + attribute.local
                    if name in seen:
                        return _DUPLICATE_ATTRIBUTE
                    seen.add(name)
                    if self._triplets and self._separator:
                        name += self._separator + binding.prefix.name
                attribute.mark = 0
                attrs.append(name)
                attrs.append(values[index])
        else:
            for index in range(len(names)):
                attribute = names[index]
                attribute.mark = 0
                attrs.append(attribute.name)
                attrs.append(values[index])
        self._attrs = attrs
        if len(attrs) > 8:
            size = 0
            for value in attrs:
                size += len(value) + 1
            if size > self._room:
                self._allocate(size - self._room)
                self._room = size
        for binding in tag.bindings:
            binding.attribute.mark = 0
        tag.name = element.name
        if self._ns:
            prefix = element.prefix
            if prefix is not None:
                binding = prefix.binding
                if binding is None:
                    return _UNBOUND_PREFIX
            else:
                binding = dtd.default_prefix.binding
            if binding is not None:
                name = binding.uri + element.local
                if (self._triplets and self._separator
                        and binding.prefix.name is not None):
                    name += self._separator + binding.prefix.name
                tag.name = name
        return 0

    def _new_prefix(self, key):
        prefix = self._dtd.prefixes.get(key)
        if prefix is None:
            self._allocate(_PREFIX_SIZE + len(key))
            prefix = _Prefix(key.decode())
            self._dtd.prefixes[key] = prefix
        return prefix

    def _new_element(self, key):
        self._allocate(_ELEMENT_SIZE + len(key))
        element = _Element(key.decode())
        self._dtd.elements[key] = element
        if self._ns:
            colon = key.find(b":")
            if colon >= 0:
                element.prefix = self._new_prefix(key[:colon])
                element.local = key[colon + 1:].decode()
        return element

    def _declared_element(self, key):
        """The element type of a declaration."""
        element = self._dtd.elements.get(key)
        if element is None:
            self._allocate(_ELEMENT_SIZE + len(key))
            element = _Element(key.decode())
            self._dtd.elements[key] = element
            colon = key.find(b":")
            if colon >= 0:
                element.prefix = self._new_prefix(key[:colon])
                element.local = key[colon + 1:].decode()
        return element

    def _new_attribute(self, key):
        self._allocate(_ATTRIBUTE_SIZE + len(key))
        attribute = _Attribute(key.decode())
        dtd = self._dtd
        dtd.attributes[key] = attribute
        if self._ns:
            if key == b"xmlns":
                attribute.prefix = dtd.default_prefix
                attribute.xmlns = True
            elif key.startswith(b"xmlns:"):
                attribute.prefix = self._new_prefix(key[6:])
                attribute.xmlns = True
            else:
                colon = key.find(b":")
                if colon >= 0:
                    attribute.prefix = self._new_prefix(key[:colon])
                    attribute.local = key[colon + 1:].decode()
        return attribute

    def _bind(self, prefix, attribute, uri, bindings):
        """Bind a prefix to a namespace; an error or 0."""
        name = prefix.name
        if name is not None:
            if not uri:
                return _UNDECLARING_PREFIX
            if name == "xmlns":
                return _RESERVED_PREFIX_XMLNS
        separator = self._separator
        if separator and separator in uri and separator not in _URI_CHARS:
            return _SYNTAX
        if name == "xml":
            if uri != _XML_NAMESPACE:
                return _RESERVED_PREFIX_XML
        elif uri == _XML_NAMESPACE or uri == _XMLNS_NAMESPACE:
            return _RESERVED_NAMESPACE_URI
        self._allocate(_BINDING_SIZE + len(uri))
        binding = _Binding(prefix, uri + separator, attribute, prefix.binding)
        if not uri and prefix is self._dtd.default_prefix:
            prefix.binding = None
        else:
            prefix.binding = binding
        bindings.append(binding)
        if attribute is not None and self._ready(_START_NAMESPACE_DECL):
            self._call(_START_NAMESPACE_DECL, (
                self._name(name),
                self._name(uri if prefix.binding is not None else None)))
        return 0

    def _unbind(self, bindings):
        while bindings:
            binding = bindings.pop()
            if self._ready(_END_NAMESPACE_DECL):
                self._call(_END_NAMESPACE_DECL, (self._name(binding.prefix.name),))
            binding.prefix.binding = binding.previous
            size = _BINDING_SIZE + len(binding.uri) - len(self._separator)
            self._root._allocated -= size
            self._held -= size

    def _get_context(self):
        """What a parser for an external entity must know."""
        dtd = self._dtd
        cut = 1 if self._separator else 0
        items = []
        binding = dtd.default_prefix.binding
        if binding is not None:
            items.append("=" + binding.uri[:len(binding.uri) - cut])
        for prefix in dtd.prefixes.values():
            binding = prefix.binding
            if binding is not None:
                items.append(prefix.name + "=" + binding.uri[:len(binding.uri) - cut])
        for entity in dtd.general.values():
            if entity.open:
                items.append(entity.name)
        return "\f".join(items)

    def _set_context(self, context):
        dtd = self._dtd
        for item in context.split("\f"):
            name, equals, uri = item.partition("=")
            if equals:
                if name:
                    prefix = self._new_prefix(name.encode())
                else:
                    prefix = dtd.default_prefix
                if self._bind(prefix, None, uri, self._inherited):
                    return False
            else:
                entity = dtd.general.get(name.encode())
                if entity is not None:
                    entity.open = True
        return True

    # CDATA sections and ignored sections.

    def _run_cdata(self, start):
        source = self._input
        problem = self._cdata(source, start, not self._final, _DIRECT)
        if problem > 0:
            return problem
        if problem < 0:
            return 0
        if self._parent is None:
            self._processor = _P_CONTENT
            return self._run_content(source.next)
        self._processor = _P_ENTITY_CONTENT
        return self._run_entity_content(source.next)

    def _cdata(self, source, s, more, account):
        """Parse a CDATA section; -1 if it goes on after the input."""
        external = source.external
        kinds = source.kinds
        codes = source.codes
        size = source.size
        shift = source.shift
        if external:
            self._event = source.offset(s)
        while True:
            if s >= size and s < source.limit:
                found = s << 7 | _scan.PARTIAL
            else:
                found = _scan.cdata(kinds, codes, s, size)
            token = found & 127
            after = found >> 7
            if token > _scan.NONE and not self._tolerated((after - s) << shift, account):
                return _AMPLIFICATION_LIMIT_BREACH
            if token == _scan.CDATA_SECT_CLOSE:
                if self._handlers[_END_CDATA_SECTION] is not None:
                    if self._ready(_END_CDATA_SECTION):
                        self._call(_END_CDATA_SECTION, ())
                elif self._default:
                    self._report_default(source, s, after)
                source.next = after
                return _ABORTED if self._state == _DONE else 0
            if token == _scan.DATA_NEWLINE:
                if self._chars:
                    self._characters("\n", 1)
                elif self._default:
                    self._report_default(source, s, after)
            elif token == _scan.DATA_CHARS:
                if self._chars:
                    self._report_text(source, s, after, True)
                elif self._default:
                    self._report_default(source, s, after)
            elif token == _scan.INVALID:
                if external:
                    self._event = source.offset(after)
                return _INVALID_TOKEN
            else:
                if more:
                    source.next = s
                    return -1
                return (_PARTIAL_CHAR if token == _scan.PARTIAL_CHAR
                        else _UNCLOSED_CDATA_SECTION)
            if self._state == _DONE:
                if external:
                    self._event = source.offset(after)
                return _ABORTED
            s = after
            if external:
                self._event = s << shift

    def _run_ignore(self, start):
        source = self._input
        problem = self._ignore(source, start, not self._final)
        if problem > 0:
            return problem
        if problem < 0:
            return 0
        self._processor = _P_PROLOG
        return self._run_prolog(source.next)

    def _ignore(self, source, s, more):
        """Skip an ignored section; -1 if it goes on after the input."""
        if source.external:
            self._event = source.offset(s)
        if source.size <= s < source.limit:
            found = s << 7 | _scan.PARTIAL
        else:
            found = _scan.ignored(source.kinds, source.codes, s, source.size)
        token = found & 127
        after = found >> 7
        if token == _scan.IGNORE_SECT:
            if not self._tolerated((after - s) << source.shift, _DIRECT):
                return _AMPLIFICATION_LIMIT_BREACH
            if self._default:
                self._report_default(source, s, after)
            source.next = after
            return _ABORTED if self._state == _DONE else 0
        if token == _scan.INVALID:
            if source.external:
                self._event = source.offset(after)
            return _INVALID_TOKEN
        if more:
            source.next = s
            return -1
        return _PARTIAL_CHAR if token == _scan.PARTIAL_CHAR else _SYNTAX

    # The prolog and what follows the document element.

    def _run_epilog(self, start):
        self._processor = _P_EPILOG
        source = self._input
        self._event = source.offset(start)
        while True:
            found = self._prolog_token(start)
            token = found & 127
            after = found >> 7
            if token > _scan.NONE and not self._tolerated(
                    (after - start) << source.shift, _DIRECT):
                return _AMPLIFICATION_LIMIT_BREACH
            if token == _scan.PROLOG_S:
                if self._default:
                    self._report_default(source, start, after)
            elif token == _scan.PROLOG_S | _scan.AT_END:
                if self._default:
                    self._report_default(source, start, after)
                    if self._state == _DONE:
                        return _ABORTED
                source.next = after
                return 0
            elif token == _scan.NONE:
                source.next = start
                return 0
            elif token == _scan.PI:
                self._report_pi(source, start, after)
            elif token == _scan.COMMENT:
                self._report_comment(source, start, after)
            elif token == _scan.INVALID:
                self._event = source.offset(after)
                return _INVALID_TOKEN
            elif token == _scan.PARTIAL or token == _scan.PARTIAL_CHAR:
                if not self._final:
                    source.next = start
                    return 0
                return _UNCLOSED_TOKEN if token == _scan.PARTIAL else _PARTIAL_CHAR
            else:
                return _JUNK_AFTER_DOC_ELEMENT
            self._event = source.offset(after)
            if self._state == _DONE:
                return _ABORTED
            if self._reenter:
                return _UNEXPECTED_STATE
            start = after

    def _run_prolog(self, start):
        found = self._prolog_token(start)
        return self._prolog(self._input, start, found, not self._final, True, _DIRECT)

    def _token_problem(self, token, start):
        """What a scan without a token means; -1 to wait for more, 0 to go on."""
        if token != _scan.INVALID and not self._final:
            self._input.next = start
            return -1
        if token == _scan.INVALID:
            return _INVALID_TOKEN
        if token == _scan.PARTIAL:
            return _UNCLOSED_TOKEN
        if token == _scan.PARTIAL_CHAR:
            return _PARTIAL_CHAR
        return 0

    def _run_param(self, start):
        """Start on an external parameter entity."""
        found = self._prolog_token(start)
        token = found & 127
        if token <= _scan.NONE or token >= _scan.AT_END:
            problem = self._token_problem(token, start)
            if problem:
                return max(problem, 0)
        elif token == _scan.BOM:
            after = found >> 7
            if not self._tolerated((after - start) << self._input.shift, _DIRECT):
                return _AMPLIFICATION_LIMIT_BREACH
            start = after
            found = self._prolog_token(start)
        self._processor = _P_PROLOG
        return self._prolog(self._input, start, found, not self._final, True, _DIRECT)

    def _run_value_init(self, start):
        """Start on an external parameter entity inside an entity value."""
        first = start
        self._event = self._input.offset(start)
        while True:
            found = self._prolog_token(start)
            token = found & 127
            after = found >> 7
            source = self._input
            if token <= _scan.NONE or token >= _scan.AT_END:
                problem = self._token_problem(token, first)
                if problem:
                    return max(problem, 0)
                return self._entity_value(source, first, source.limit, _DIRECT)
            if token == _scan.XML_DECL:
                problem = self._xml_declaration(False, start, after)
                if problem:
                    return problem
                if self._state == _DONE:
                    return _ABORTED
                after = after << source.shift >> self._input.shift
                self._input.next = after
                self._processor = _P_VALUE
                return self._run_value(after)
            if token == _scan.BOM:
                if not self._tolerated((after - first) << source.shift, _DIRECT):
                    return _AMPLIFICATION_LIMIT_BREACH
                source.next = after
                first = after
            elif token == _scan.INSTANCE_START:
                source.next = after
                return _SYNTAX
            start = after
            self._event = source.offset(start)

    def _run_value(self, start):
        first = start
        while True:
            found = self._prolog_token(start)
            token = found & 127
            source = self._input
            if token <= _scan.NONE or token >= _scan.AT_END:
                problem = self._token_problem(token, first)
                if problem:
                    return max(problem, 0)
                return self._entity_value(source, first, source.limit, _DIRECT)
            start = found >> 7
            if token == _scan.INSTANCE_START:
                source.next = start
                return _SYNTAX

    def _role(self, source, token, start, end):
        """What a token means in the current state of the prolog."""
        state = self._role_state
        if state == _roles.FAILED:
            return _roles.NONE
        if state == _roles.EXTERNAL_START:
            state = _roles.EXTERNAL_SUBSET
            self._role_state = state
            if token == _scan.XML_DECL:
                return _roles.TEXT_DECL
        found = _roles.step(state, token)
        if found < 0:
            if token == _scan.DECL_OPEN:
                found = _roles.step_word(state, token, bytes(source.codes[start + 2:end]))
            elif token == _scan.POUND_NAME:
                found = _roles.step_word(state, token, bytes(source.codes[start + 1:end]))
            elif token == _scan.NAME:
                found = _roles.step_word(state, token, bytes(source.codes[start:end]))
        if found >= 0:
            after = found >> 8 & 255
            action = found >> 16
            if action:
                if action == _roles.OPEN_FIRST_GROUP:
                    self._level = 1
                elif action == _roles.OPEN_SECOND_GROUP:
                    self._level = 2
                elif action == _roles.OPEN_GROUP:
                    self._level += 1
                elif action == _roles.CLOSE_GROUP:
                    self._level -= 1
                    if self._level == 0:
                        after = _roles.CLOSE_ELEMENT
                elif action == _roles.OPEN_SECTION:
                    self._sections += 1
                elif action == _roles.CLOSE_SECTION:
                    if self._sections == 0:
                        after = -1
                    else:
                        self._sections -= 1
                elif self._sections:
                    after = -1
            if after >= 0:
                if after == _roles.TOP_LEVEL:
                    after = (_roles.INTERNAL_SUBSET if self._document
                             else _roles.EXTERNAL_SUBSET)
                self._role_state = after
                return found & 255
        if token == _scan.PARAM_ENTITY_REF and not self._document:
            return _roles.INNER_PARAM_ENTITY_REF
        self._role_state = _roles.FAILED
        return _roles.ERROR

    def _prolog(self, source, s, found, more, may_close, account):
        dtd = self._dtd
        handlers = self._handlers
        external = source.external
        while True:
            token = found & 127
            after = found >> 7
            # Where to go on, if not after the token.
            resume = -1
            if external:
                self._event = source.offset(s)
            if token <= _scan.NONE or token >= _scan.AT_END:
                if more and token != _scan.INVALID:
                    source.next = s
                    return 0
                if token == _scan.INVALID:
                    if external:
                        self._event = source.offset(after)
                    return _INVALID_TOKEN
                if token == _scan.PARTIAL:
                    return _UNCLOSED_TOKEN
                if token == _scan.PARTIAL_CHAR:
                    return _PARTIAL_CHAR
                if token == _scan.NONE:
                    if external or self._open[-1].between:
                        if external and not self._is_param:
                            return _NO_ELEMENTS
                        role = self._role(source, token, s, s)
                        if role == _roles.ERROR:
                            return _INCOMPLETE_PE
                    source.next = s
                    return 0
                token -= _scan.AT_END
                if token != _scan.PROLOG_S:
                    after = source.size
                    resume = source.limit
            role = self._role(source, token, s, after)
            if (role != _roles.INSTANCE_START and role != _roles.XML_DECL
                    and role != _roles.TEXT_DECL
                    and not self._tolerated((after - s) << source.shift, account)):
                return _AMPLIFICATION_LIMIT_BREACH

            handled = False
            if role == _roles.NONE:
                handled = token == _scan.BOM

            elif role == _roles.COMMENT:
                self._report_comment(source, s, after)
                handled = True

            elif role == _roles.PI:
                self._report_pi(source, s, after)
                handled = True

            elif role == _roles.XML_DECL or role == _roles.TEXT_DECL:
                problem = self._xml_declaration(role == _roles.TEXT_DECL, s, after)
                if problem:
                    return problem
                if self._input is not source:
                    after = after << source.shift >> self._input.shift
                    source = self._input
                handled = True

            elif role == _roles.INSTANCE_START:
                if self._foreign:
                    problem = self._external_subset()
                    if problem:
                        return problem
                self._processor = _P_CONTENT
                return self._run_content(s)

            elif role == _roles.ERROR:
                if token == _scan.PARAM_ENTITY_REF:
                    return _PARAM_ENTITY_REF
                if token == _scan.XML_DECL:
                    return _MISPLACED_XML_PI
                return _SYNTAX

            elif role < _roles.GENERAL_ENTITY_NAME:
                result = self._doctype_part(source, role, s, after, may_close)
                if result > 0:
                    return result
                handled = result < 0

            elif role < _roles.NOTATION_NONE:
                result = self._entity_part(source, role, s, after)
                if result > 0:
                    return result
                handled = result < 0

            elif role < _roles.ATTRIBUTE_NAME:
                result = self._notation_part(source, role, s, after)
                if result > 0:
                    return result
                handled = result < 0

            elif role < _roles.ELEMENT_NONE:
                result = self._attlist_part(source, role, s, after)
                if result > 0:
                    return result
                handled = result < 0

            elif role < _roles.PI:
                result = self._element_part(source, role, s, after)
                if result > 0:
                    return result
                handled = result < 0

            elif role == _roles.IGNORE_SECT:
                if self._default:
                    self._report_default(source, s, after)
                result = self._ignore(source, after, more)
                if result > 0:
                    return result
                if result < 0:
                    self._processor = _P_IGNORE
                    return 0
                after = source.next
                handled = True

            else:
                result = self._param_reference(source, role, s, after)
                if result > 0:
                    return result
                handled = result < 0

            if not handled and self._default:
                self._report_default(source, s, after)
            if self._state == _DONE:
                return _ABORTED
            if resume >= 0:
                after = resume
            if self._reenter:
                source.next = after
                return 0
            s = after
            if external:
                found = self._prolog_token(s)
            else:
                found = _scan.prolog(source.kinds, source.codes, s, source.size)

    # The parts of declarations. These return an error, 0 to report the text to
    # the default handler, or -1 if another handler takes it.

    def _external_subset(self):
        """Read the external DTD subset; an error or 0."""
        dtd = self._dtd
        had = dtd.has_param_refs
        dtd.has_param_refs = True
        if self._param_parsing and self._has_external():
            entity = self._entity(dtd.param, b"#")
            if self._foreign:
                entity.base = self._base
            dtd.param_read = False
            if not self._external(None, entity):
                return _EXTERNAL_ENTITY_HANDLING
            if dtd.param_read:
                if not dtd.standalone and not self._standalone():
                    return _NOT_STANDALONE
            elif self._doctype_system is None:
                dtd.has_param_refs = had
        return 0

    def _doctype_part(self, source, role, s, after, may_close):
        dtd = self._dtd
        has_start = self._handlers[_START_DOCTYPE_DECL] is not None
        if role == _roles.DOCTYPE_NONE:
            return -1 if has_start else 0

        if role == _roles.DOCTYPE_NAME:
            self._doctype_system = None
            if has_start:
                self._doctype_name = source.text(s, after)
                self._doctype_public = None
                return -1
            return 0

        if role == _roles.DOCTYPE_INTERNAL_SUBSET:
            if has_start:
                self._start_doctype(1)
                self._doctype_name = None
                return -1
            return 0

        if role == _roles.DOCTYPE_PUBLIC_ID:
            self._foreign = False
            self._decl_entity = self._entity(dtd.param, b"#")
            dtd.has_param_refs = True
            problem = self._check_public_id(source, s, after)
            if problem:
                return problem
            public_id = _public_id(source.text(s + 1, after - 1))
            if has_start:
                self._doctype_public = public_id
            if dtd.keep_processing:
                self._decl_entity.public_id = public_id
            return -1 if has_start else 0

        if role == _roles.DOCTYPE_SYSTEM_ID:
            self._foreign = False
            dtd.has_param_refs = True
            text = source.text(s + 1, after - 1)
            # Without a handler only its presence counts.
            self._doctype_system = text if has_start else "#"
            if (not dtd.standalone and not self._param_parsing
                    and not self._standalone()):
                return _NOT_STANDALONE
            if self._decl_entity is None:
                self._decl_entity = self._entity(dtd.param, b"#")
                self._decl_entity.public_id = None
            if dtd.keep_processing:
                self._decl_entity.system_id = text
                self._decl_entity.base = self._base
            return -1 if has_start else 0

        # The end of the declaration.
        if not may_close:
            return _INVALID_TOKEN
        result = 0
        if self._doctype_name is not None and has_start:
            self._start_doctype(0)
            result = -1
        if self._doctype_system is not None or self._foreign:
            problem = self._external_subset()
            if problem:
                return problem
            self._foreign = False
        if self._handlers[_END_DOCTYPE_DECL] is not None:
            if self._ready(_END_DOCTYPE_DECL):
                self._call(_END_DOCTYPE_DECL, ())
            result = -1
        return result

    def _start_doctype(self, has_internal_subset):
        if self._ready(_START_DOCTYPE_DECL):
            self._call(_START_DOCTYPE_DECL, (
                self._name(self._doctype_name), self._name(self._doctype_system),
                self._name(self._doctype_public), has_internal_subset))

    def _entity(self, table, key):
        entity = table.get(key)
        if entity is None:
            self._allocate(_ENTITY_SIZE + len(key))
            entity = _Entity(key.decode())
            table[key] = entity
        return entity

    def _check_public_id(self, source, s, after):
        bad = _scan.bad_public_id(source.kinds, source.codes, s, after)
        if bad < 0:
            return 0
        if source.external:
            self._event = source.offset(bad)
        return _PUBLICID

    def _entity_declared(self, entity, value, base, system_id, public_id, notation):
        if self._ready(_ENTITY_DECL):
            self._call(_ENTITY_DECL, (
                self._name(entity.name), 1 if entity.is_param else 0, value,
                self._name(base), self._name(system_id), self._name(public_id),
                self._name(notation)))

    def _entity_part(self, source, role, s, after):
        dtd = self._dtd
        entity = self._decl_entity
        keep = dtd.keep_processing
        has_handler = self._handlers[_ENTITY_DECL] is not None

        if role == _roles.ENTITY_NONE:
            return -1 if keep and has_handler else 0

        if role == _roles.GENERAL_ENTITY_NAME or role == _roles.PARAM_ENTITY_NAME:
            self._decl_entity = None
            key = source.utf8(s, after)
            is_param = role == _roles.PARAM_ENTITY_NAME
            if not is_param and key in _PREDEFINED:
                return 0
            table = dtd.param if is_param else dtd.general
            # The first declaration of an entity counts.
            if not keep or key in table:
                return 0
            entity = self._entity(table, key)
            entity.is_param = is_param
            entity.is_internal = self._parent is None and not self._open
            self._decl_entity = entity
            return -1 if has_handler else 0

        if role == _roles.ENTITY_VALUE:
            if not keep:
                return 0
            problem = self._declared_value(source, s + 1, after - 1)
            if problem:
                dtd.value = bytearray()
                return problem
            self._allocate(len(dtd.value))
            text = bytes(dtd.value)
            dtd.value = bytearray()
            if entity is not None:
                entity.text = text
                entity.source = None
                entity.scanned = 0
                if has_handler:
                    self._entity_declared(entity, text.decode(), self._base,
                                          None, None, None)
                    return -1
            return 0

        if role == _roles.ENTITY_PUBLIC_ID:
            problem = self._check_public_id(source, s, after)
            if problem:
                return problem
            if keep and entity is not None:
                entity.public_id = _public_id(source.text(s + 1, after - 1))
                return -1 if has_handler else 0
            return 0

        if not keep or entity is None:
            return 0

        if role == _roles.ENTITY_SYSTEM_ID:
            entity.system_id = source.text(s + 1, after - 1)
            entity.base = self._base
            return -1 if has_handler else 0

        if role == _roles.ENTITY_COMPLETE:
            if not has_handler:
                return 0
            self._entity_declared(entity, None, entity.base, entity.system_id,
                                  entity.public_id, None)
            return -1

        # The name of its notation: the entity cannot be parsed.
        entity.notation = source.text(s, after)
        if self._handlers[_UNPARSED_ENTITY_DECL] is not None:
            if self._ready(_UNPARSED_ENTITY_DECL):
                self._call(_UNPARSED_ENTITY_DECL, (
                    self._name(entity.name), self._name(entity.base),
                    self._name(entity.system_id), self._name(entity.public_id),
                    self._name(entity.notation)))
            return -1
        if has_handler:
            self._entity_declared(entity, None, entity.base, entity.system_id,
                                  entity.public_id, entity.notation)
            return -1
        return 0

    def _notation_part(self, source, role, s, after):
        has_handler = self._handlers[_NOTATION_DECL] is not None
        if role == _roles.NOTATION_NONE:
            return -1 if has_handler else 0

        if role == _roles.NOTATION_NAME:
            self._decl_notation_public = None
            self._decl_notation = source.text(s, after) if has_handler else None
            return -1 if has_handler else 0

        if role == _roles.NOTATION_PUBLIC_ID:
            problem = self._check_public_id(source, s, after)
            if problem:
                return problem
            if self._decl_notation is None:
                return 0
            self._decl_notation_public = _public_id(source.text(s + 1, after - 1))
            return -1

        system_id = None
        if role == _roles.NOTATION_SYSTEM_ID:
            wanted = self._decl_notation is not None
            if wanted:
                system_id = source.text(s + 1, after - 1)
        else:
            wanted = self._decl_notation_public is not None
        if not wanted or not has_handler:
            return 0
        if self._ready(_NOTATION_DECL):
            self._call(_NOTATION_DECL, (
                self._name(self._decl_notation), self._name(self._base),
                self._name(system_id), self._name(self._decl_notation_public)))
        return -1

    def _attlist_part(self, source, role, s, after):
        dtd = self._dtd
        keep = dtd.keep_processing
        wanted = keep and self._handlers[_ATTLIST_DECL] is not None

        if role == _roles.ATTRIBUTE_ENUM_VALUE or role == _roles.ATTRIBUTE_NOTATION_VALUE:
            if not wanted:
                return 0
            if self._decl_type is not None:
                before = "|"
            elif role == _roles.ATTRIBUTE_NOTATION_VALUE:
                before = "NOTATION("
            else:
                before = "("
            self._decl_text += before + source.text(s, after)
            self._decl_type = self._decl_text
            return -1

        if _roles.IMPLIED_ATTRIBUTE_VALUE <= role <= _roles.FIXED_ATTRIBUTE_VALUE:
            if not keep:
                if role <= _roles.REQUIRED_ATTRIBUTE_VALUE:
                    self._decl_text = ""
                return 0
            value = None
            if role >= _roles.DEFAULT_ATTRIBUTE_VALUE:
                pool = bytearray()
                problem = self._attribute_value(source, self._decl_cdata, s + 1,
                                                after - 1, pool, True, _UNCOUNTED)
                if problem:
                    return problem
                value = pool.decode()
                self._define_attribute(self._decl_cdata, False, value)
            else:
                self._define_attribute(self._decl_cdata, self._decl_id, None)
            kind = self._decl_type
            if wanted and kind is not None:
                if kind.startswith("(") or kind.startswith("NO"):
                    kind = self._decl_text + ")"
                    self._decl_type = kind
                self._decl_text = ""
                if self._ready(_ATTLIST_DECL):
                    self._call(_ATTLIST_DECL, (
                        self._name(self._decl_element.name),
                        self._name(self._decl_attribute.name), kind, value,
                        1 if role == _roles.REQUIRED_ATTRIBUTE_VALUE
                        or role == _roles.FIXED_ATTRIBUTE_VALUE else 0))
                return -1
            if role <= _roles.REQUIRED_ATTRIBUTE_VALUE:
                self._decl_text = ""
            return 0

        if role == _roles.ATTLIST_ELEMENT_NAME:
            self._decl_element = self._declared_element(source.utf8(s, after))
        elif role == _roles.ATTRIBUTE_NAME:
            key = source.utf8(s, after)
            attribute = dtd.attributes.get(key)
            if attribute is None:
                attribute = self._new_attribute(key)
            self._decl_attribute = attribute
            self._decl_cdata = False
            self._decl_type = None
            self._decl_id = False
        elif role != _roles.ATTLIST_NONE:
            if role == _roles.ATTRIBUTE_TYPE_CDATA:
                self._decl_cdata = True
            elif role == _roles.ATTRIBUTE_TYPE_ID:
                self._decl_id = True
            self._decl_type = _ATTRIBUTE_TYPES[role - _roles.ATTRIBUTE_TYPE_CDATA]
        return -1 if wanted else 0

    def _define_attribute(self, cdata, is_id, value):
        element = self._decl_element
        attribute = self._decl_attribute
        name = attribute.name.encode()
        if (value is not None or is_id) and name in element.first:
            return
        self._allocate(_DEFAULT_SIZE + (len(value) if value else 0))
        default = _Default(attribute, cdata, value)
        element.defaults.append(default)
        if not cdata:
            attribute.tokenized = True
        if name not in element.first:
            element.first[name] = default

    def _element_part(self, source, role, s, after):
        dtd = self._dtd
        has_handler = self._handlers[_ELEMENT_DECL] is not None
        taken = -1 if has_handler else 0
        if role == _roles.ELEMENT_NONE:
            return taken

        if role == _roles.ELEMENT_NAME:
            if has_handler:
                self._decl_element = self._declared_element(source.utf8(s, after))
                dtd.nodes = []
                dtd.groups = []
                dtd.in_element = True
            return taken

        if role == _roles.CONTENT_ANY or role == _roles.CONTENT_EMPTY:
            if not dtd.in_element:
                return 0
            dtd.in_element = False
            if has_handler:
                kind = 2 if role == _roles.CONTENT_ANY else 1
                self._element_declared((kind, 0, None, ()))
            return taken

        if role == _roles.CONTENT_PCDATA:
            if not dtd.in_element:
                return 0
            dtd.nodes[dtd.groups[-1]].kind = 3
            return taken

        if role == _roles.GROUP_OPEN:
            connectors = self._connectors
            while len(connectors) <= self._level:
                connectors.append(0)
            connectors[self._level] = 0
            if not dtd.in_element:
                return 0
            dtd.groups.append(self._add_node(6, 0, None))
            return taken

        if role == _roles.GROUP_SEQUENCE:
            if self._connectors[self._level] == 0x7C:
                return _SYNTAX
            self._connectors[self._level] = 0x2C
            return taken if dtd.in_element else 0

        if role == _roles.GROUP_CHOICE:
            connector = self._connectors[self._level]
            if connector == 0x2C:
                return _SYNTAX
            self._connectors[self._level] = 0x7C
            if dtd.in_element and not connector:
                node = dtd.nodes[dtd.groups[-1]]
                if node.kind != 3:
                    node.kind = 5
                    return taken
            return 0

        if role >= _roles.CONTENT_ELEMENT:
            if not dtd.in_element:
                return 0
            quant = 0
            if role != _roles.CONTENT_ELEMENT:
                after -= 1
                quant = (2 if role == _roles.CONTENT_ELEMENT_REP else
                         1 if role == _roles.CONTENT_ELEMENT_OPT else 3)
            element = self._declared_element(source.utf8(s, after))
            self._add_node(4, quant, element.name)
            return taken

        # The end of a group.
        if not dtd.in_element:
            return 0
        node = dtd.nodes[dtd.groups.pop()]
        if role != _roles.GROUP_CLOSE:
            node.quant = (2 if role == _roles.GROUP_CLOSE_REP else
                          1 if role == _roles.GROUP_CLOSE_OPT else 3)
        if not dtd.groups:
            dtd.in_element = False
            if has_handler:
                self._element_declared(self._model())
        return taken

    def _add_node(self, kind, quant, name):
        dtd = self._dtd
        index = len(dtd.nodes)
        self._allocate(_NODE_SIZE)
        dtd.nodes.append(_Node(kind, quant, name))
        if dtd.groups:
            dtd.nodes[dtd.groups[-1]].children.append(index)
        return index

    def _model(self):
        nodes = self._dtd.nodes
        models = [None] * len(nodes)
        self._root._allocated -= _NODE_SIZE * len(nodes)
        self._held -= _NODE_SIZE * len(nodes)
        # Children follow their parents.
        for index in range(len(nodes) - 1, -1, -1):
            node = nodes[index]
            children = tuple([models[child] for child in node.children])
            for child in node.children:
                models[child] = None
            models[index] = (node.kind, node.quant, node.name, children)
        return models[0]

    def _element_declared(self, model):
        if self._ready(_ELEMENT_DECL):
            self._call(_ELEMENT_DECL, (self._name(self._decl_element.name), model))

    # Entities.

    def _param_reference(self, source, role, s, after):
        dtd = self._dtd
        dtd.has_param_refs = True
        result = 0
        if not self._param_parsing:
            dtd.keep_processing = dtd.standalone
        else:
            key = source.utf8(s + 1, after - 1)
            entity = dtd.param.get(key)
            if self._document and dtd.standalone and not self._open:
                if entity is None:
                    return _UNDEFINED_ENTITY
                if not entity.is_internal:
                    return _ENTITY_DECLARED_IN_PE
            elif entity is None:
                dtd.keep_processing = dtd.standalone
                if (role == _roles.PARAM_ENTITY_REF
                        and self._handlers[_SKIPPED_ENTITY] is not None):
                    self._skipped(key.decode(), 1)
                    return -1
                return 0
            if entity.open:
                return _RECURSIVE_ENTITY_REF
            if entity.text is not None:
                problem = self._open_entity(entity, role == _roles.PARAM_ENTITY_REF,
                                            self._open)
                return problem or -1
            if not self._has_external():
                dtd.keep_processing = dtd.standalone
                return 0
            if not self._read_param(entity):
                return _EXTERNAL_ENTITY_HANDLING
            if not dtd.param_read:
                dtd.keep_processing = dtd.standalone
                return -1
            result = -1
        if not dtd.standalone and not self._standalone():
            return _NOT_STANDALONE
        return result

    def _read_param(self, entity):
        """Read an external parameter entity."""
        self._dtd.param_read = False
        entity.open = True
        status = self._external(None, entity)
        entity.open = False
        return status

    def _open_entity(self, entity, between, opened):
        """Go on with the text of an internal entity; an error or 0."""
        if opened is self._open:
            self._processor = _P_INTERNAL_ENTITY
        if entity.text and not entity.expanded:
            self._measure(entity)
        if entity.expanded and not self._root._within(entity.expanded):
            return _AMPLIFICATION_LIMIT_BREACH
        entity.open = True
        entity.has_more = True
        entity.processed = 0
        if entity.source is None:
            entity.source = _Input(_scan.family(self._ns)["internal"], entity.text,
                                   False)
        opened.append(_OpenEntity(entity, len(self._tags), between))
        if opened is self._open:
            self._reenter = True
        return 0

    def _measure(self, first):
        """Find how long an entity is with all entities in it expanded."""
        table = self._dtd.param if first.is_param else self._dtd.general
        first.analyzed = True
        stack = [first]
        while stack:
            entity = stack[-1]
            blocker = self._measure_text(entity, table)
            if blocker is None:
                entity.analyzed = False
                stack.pop()
            else:
                blocker.analyzed = True
                stack.append(blocker)

    def _measure_text(self, entity, table):
        """Go on measuring; stop at an entity that must be measured first."""
        text = entity.text
        size = len(text)
        mark = b"%" if entity.is_param else b"&"
        position = entity.scanned
        total = entity.expanded
        markup = -1
        reference = -1
        while position < size:
            if markup < position:
                markup = text.find(b"<", position)
                if markup < 0:
                    markup = size
            if reference < position:
                reference = text.find(mark, position)
                if reference < 0:
                    reference = size
            stop = min(markup, reference)
            total += stop - position
            position = stop
            if stop == size:
                break
            if stop == markup:
                closing = b""
                if text.startswith(b"<?", stop):
                    closing = b"?>"
                    start = stop + 2
                elif text.startswith(b"<![CDATA[", stop):
                    closing = b"]]>"
                    start = stop + 9
                elif text.startswith(b"<!--", stop):
                    closing = b"-->"
                    start = stop + 4
                if closing:
                    # No references in here.
                    end = text.find(closing, start)
                    end = size if end < 0 else end + len(closing)
                else:
                    end = stop + 1
                total += end - stop
                position = end
                continue
            end = text.find(b";", stop + 1)
            if end < 0:
                total += size - stop
                position = size
                break
            name = text[stop + 1:end]
            end += 1
            other = table.get(name)
            if other is None:
                if not entity.is_param and name in _PREDEFINED:
                    total += 1
            elif not other.analyzed:
                if other.expanded:
                    total += other.expanded
                elif other.text:
                    entity.scanned = stop
                    entity.expanded = total
                    return other
            total += end - stop
            position = end
        entity.scanned = size
        entity.expanded = total
        return None

    def _run_internal_entity(self):
        if not self._open:
            return _UNEXPECTED_STATE
        opened = self._open[-1]
        entity = opened.entity
        source = entity.source
        if entity.has_more:
            start = entity.processed
            source.next = start
            if entity.is_param:
                found = _scan.prolog(source.kinds, source.codes, start, source.size)
                problem = self._prolog(source, start, found, False, False, _EXPANSION)
            else:
                problem = self._content(source, start, opened.level, False, _EXPANSION)
            if problem:
                return problem
            if source.next != source.size and self._state == _PARSING and self._reenter:
                entity.processed = source.next
                return 0
            entity.has_more = False
            if not entity.is_param and opened.level != len(self._tags):
                return _ASYNC_ENTITY
            self._reenter = True
            return 0
        entity.open = False
        self._open.pop()
        if not self._open:
            self._processor = _P_PROLOG if entity.is_param else _P_CONTENT
        self._reenter = True
        return 0

    def _attribute_value(self, source, cdata, start, end, pool, in_dtd, account):
        """Normalize an attribute value into pool; an error or 0."""
        opened = self._open_atts
        problem = 0
        while True:
            if not opened:
                problem = self._append_value(source, cdata, start, end, pool,
                                             in_dtd, account)
                start = self._value_next
            else:
                entity = opened[-1].entity
                if entity.has_more:
                    text = entity.source
                    problem = self._append_value(text, cdata, entity.processed,
                                                 text.size, pool, in_dtd, _EXPANSION)
                    if problem:
                        return problem
                    if self._value_next < text.size:
                        entity.processed = self._value_next
                    else:
                        entity.has_more = False
                    continue
                entity.open = False
                opened.pop()
            if problem:
                return problem
            if not opened and start == end:
                break
        if not cdata and pool and pool[-1] == 0x20:
            pool.pop()
        return 0

    def _append_value(self, source, cdata, p, end, pool, in_dtd, account):
        """Append to an attribute value up to the next entity in it."""
        dtd = self._dtd
        kinds = source.kinds
        codes = source.codes
        shift = source.shift
        while True:
            found = _scan.attribute_value(kinds, codes, p, end)
            token = found & 127
            after = found >> 7
            if token > _scan.NONE and not self._tolerated((after - p) << shift, account):
                return _AMPLIFICATION_LIMIT_BREACH
            if token == _scan.DATA_CHARS:
                pool += source.utf8(p, after)
            elif (token == _scan.ATTRIBUTE_VALUE_S or token == _scan.DATA_NEWLINE
                    or token == _scan.TRAILING_CR):
                if token == _scan.TRAILING_CR:
                    after = p + 1
                if cdata or (pool and pool[-1] != 0x20):
                    pool.append(0x20)
            elif token == _scan.NONE:
                self._value_next = after
                return 0
            elif token == _scan.CHAR_REF:
                code = _scan.reference_number(codes, p)
                if code < 0:
                    if source.external:
                        self._event = source.offset(p)
                    return _BAD_CHAR_REF
                if cdata or code != 0x20 or (pool and pool[-1] != 0x20):
                    pool += chr(code).encode()
            elif token == _scan.ENTITY_REF:
                key = source.utf8(p + 1, after - 1)
                char = _PREDEFINED.get(key)
                if char is not None:
                    self._tolerated(1, _EXPANSION)
                    pool += char.encode()
                    p = after
                    continue
                entity = dtd.general.get(key)
                if in_dtd:
                    check = self._document and (
                        not self._open if dtd.standalone else not dtd.has_param_refs)
                else:
                    check = not dtd.has_param_refs or dtd.standalone
                if check:
                    if entity is None:
                        return _UNDEFINED_ENTITY
                    if not entity.is_internal:
                        return _ENTITY_DECLARED_IN_PE
                elif entity is None:
                    p = after
                    continue
                problem = 0
                if entity.open:
                    problem = _RECURSIVE_ENTITY_REF
                elif entity.notation is not None:
                    problem = _BINARY_ENTITY_REF
                elif entity.text is None:
                    problem = _ATTRIBUTE_EXTERNAL_ENTITY_REF
                if problem:
                    if source.external:
                        self._event = source.offset(p)
                    return problem
                self._value_next = after
                return self._open_entity(entity, False, self._open_atts)
            else:
                if source.external:
                    self._event = source.offset(
                        after if token == _scan.INVALID else p)
                return _INVALID_TOKEN
            p = after

    def _declared_value(self, source, start, end):
        """Read the value of a declared entity into ``dtd.value``."""
        opened = self._open_values
        problem = 0
        while True:
            if not opened:
                problem = self._entity_value(source, start, end, _UNCOUNTED)
                start = self._value_next
            else:
                entity = opened[-1].entity
                if entity.has_more:
                    text = entity.source
                    problem = self._entity_value(text, entity.processed, text.size,
                                                 _EXPANSION)
                    if problem:
                        return problem
                    if self._value_next != text.size:
                        entity.processed = self._value_next
                    else:
                        entity.has_more = False
                    continue
                entity.open = False
                opened.pop()
            if problem:
                return problem
            if not opened and start == end:
                return 0

    def _entity_value(self, source, p, end, account):
        """Append to an entity value up to the next internal entity in it."""
        before = self._in_value
        self._in_value = True
        problem = self._append_entity(source, p, min(end, source.size), account)
        self._in_value = before
        return problem

    def _append_entity(self, source, p, end, account):
        dtd = self._dtd
        kinds = source.kinds
        codes = source.codes
        while True:
            self._value_next = p
            if p >= end:
                return 0
            found = _scan.entity_value(kinds, codes, p, end)
            token = found & 127
            after = found >> 7
            self._value_next = after
            if token > _scan.NONE and not self._tolerated(
                    (after - p) << source.shift, account):
                return _AMPLIFICATION_LIMIT_BREACH
            if token == _scan.DATA_CHARS or token == _scan.ENTITY_REF:
                dtd.value += source.utf8(p, after)
            elif token == _scan.DATA_NEWLINE:
                dtd.value.append(0x0A)
            elif token == _scan.TRAILING_CR:
                after = p + 1
                dtd.value.append(0x0A)
            elif token == _scan.CHAR_REF:
                code = _scan.reference_number(codes, p)
                if code < 0:
                    if source.external:
                        self._event = source.offset(p)
                    return _BAD_CHAR_REF
                dtd.value += chr(code).encode()
            elif token == _scan.PARAM_ENTITY_REF:
                if source.external and not self._is_param:
                    self._event = source.offset(p)
                    return _PARAM_ENTITY_REF
                entity = dtd.param.get(source.utf8(p + 1, after - 1))
                if entity is None:
                    dtd.keep_processing = dtd.standalone
                    return 0
                if entity.open or entity is self._decl_entity:
                    if source.external:
                        self._event = source.offset(p)
                    return _RECURSIVE_ENTITY_REF
                if entity.system_id is None:
                    return self._open_entity(entity, False, self._open_values)
                if self._has_external():
                    if not self._read_param(entity):
                        return _EXTERNAL_ENTITY_HANDLING
                    if not dtd.param_read:
                        dtd.keep_processing = dtd.standalone
                else:
                    dtd.keep_processing = dtd.standalone
            else:
                if source.external:
                    self._event = source.offset(
                        after if token == _scan.INVALID else p)
                return _INVALID_TOKEN
            p = after

    # The methods that Python programs call.

    def _problem(self, code, message=None):
        line = self._line_number()
        column = self._column_number()
        if message is None:
            message = f"{ErrorString(code)}: line {line}, column {column}"
        problem = ExpatError(message)
        problem.code = code
        problem.lineno = line
        problem.offset = column
        return problem

    def _result(self, fine):
        """The exception to raise after parsing, or None."""
        if self._exc is not None:
            return self._take()
        if not fine:
            return self._problem(self._error)
        if not self._flush():
            return self._take()
        return None

    def SetReparseDeferralEnabled(self, enabled, /):
        """Enable/Disable reparse deferral; enabled by default with Expat >=2.6.0."""
        self._deferral = bool(enabled)

    def GetReparseDeferralEnabled(self, /):
        """Retrieve reparse deferral enabled status; always returns false with Expat <2.6.0."""
        return self._deferral

    def Parse(self, data, isfinal=False, /):
        """Parse XML data.

        'data' can be a bytes-like object or a string.  If it is a string,
        the encoding declaration in the XML data is ignored.
        'isfinal' should be true at end of input."""
        isfinal = bool(isfinal)
        if self._in_callback:
            raise RuntimeError("cannot call Parse() from within a handler")
        if isinstance(data, str):
            data = data.encode()
            if self._state != _PARSING:
                self._protocol = "utf-8"
        elif type(data) is not bytes:
            data = _bytes(data)
        size = len(data)
        start = 0
        while size - start > _CHUNK_SIZE:
            if not self._parse(data[start:start + _CHUNK_SIZE], False):
                raise self._result(False)
            start += _CHUNK_SIZE
        problem = self._result(self._parse(data[start:] if start else data, isfinal))
        if problem is not None:
            raise problem
        return 1

    def ParseFile(self, file, /):
        """Parse XML data from a binary file-like object.

        Its read() method should return bytes."""
        if self._in_callback:
            raise RuntimeError("cannot call ParseFile() from within a handler")
        read = getattr(file, "read", None)
        if read is None and not hasattr(file, "read"):
            raise TypeError("argument must have 'read' attribute")
        while True:
            if not self._get_buffer(_READ_SIZE):
                raise self._result(False)
            data = read(_READ_SIZE)
            if not isinstance(data, (bytes, bytearray)):
                raise TypeError("read() did not return a bytes object (type="
                                + _type_name(data)[:400] + ")")
            if len(data) > _READ_SIZE:
                raise ValueError("read() returned too much data: "
                                 f"{_READ_SIZE} bytes requested, {len(data)} returned")
            fine = self._parse_buffer(bytes(data), not data)
            if self._exc is not None or not fine or not data:
                problem = self._result(fine)
                if problem is not None:
                    raise problem
                return 1

    def SetBase(self, base, /):
        """Set the base URL for the parser."""
        self._base = _string(base, "SetBase() argument", False)

    def GetBase(self, /):
        """Return base URL string for the parser."""
        return self._base

    def GetInputContext(self, /):
        """Return the input which generated the current event as bytes.

        The data is in the encoding of the entity which contains the text.
        It extends to the end of the currently buffered input, therefore it
        can contain also the data of the following events, and if the event
        was generated by a large amount of text, not all of it may be
        available."""
        if not self._in_callback or not self._running or self._event < 0:
            return None
        return self._data[self._event:]

    def ExternalEntityParserCreate(self, context, encoding=_LAZY, /):
        """Create a parser for parsing an external entity based on the information passed to the ExternalEntityRefHandler."""
        context = _string(context, "ExternalEntityParserCreate() argument 1", True)
        if encoding is _LAZY:
            encoding = None
        else:
            encoding = _string(encoding, "ExternalEntityParserCreate() argument 2",
                               False)
        new = object.__new__(XMLParserType)
        fine = True
        try:
            new._setup(encoding, None, self._intern, self)
        except _NoMemory:
            fine = False
        if not fine:
            raise MemoryError
        new._ns = self._ns
        new._separator = self._separator
        new._triplets = self._triplets
        new._size = self._size
        if self._parts is not None:
            new._parts = []
        new._ordered = self._ordered
        new._specified = self._specified
        new._prefixes = self._prefixes
        new._deferral = self._deferral
        handlers = self._handlers
        new._handlers = handlers[:]
        new._chars = self._chars
        new._default = self._default
        new._expand = self._expand
        new._failed = self._failed
        if handlers[_DEFAULT_EXPAND] is not None:
            new._default = _DEFAULT_EXPAND
            new._expand = True
        elif handlers[_DEFAULT] is not None:
            new._default = _DEFAULT
            new._expand = False
        new._decl_element = self._decl_element
        new._param_parsing = self._param_parsing
        new._in_value = self._in_value
        if context is None:
            new._dtd = self._dtd
            new._is_param = True
            new._document = False
            new._role_state = _roles.EXTERNAL_START
            new._processor = _P_PARAM_INIT
        else:
            new._dtd = _Dtd()
            _copy_dtd(new._dtd, self._dtd)
            try:
                fine = new._set_context(context)
            except _NoMemory:
                fine = False
            if not fine:
                raise MemoryError
            new._processor = _P_ENTITY_INIT
        return new

    def SetParamEntityParsing(self, flag, /):
        """Controls parsing of parameter entities (including the external DTD subset).

        Possible flag values are XML_PARAM_ENTITY_PARSING_NEVER,
        XML_PARAM_ENTITY_PARSING_UNLESS_STANDALONE and
        XML_PARAM_ENTITY_PARSING_ALWAYS. Returns true if setting the flag
        was successful."""
        flag = _long(flag, 31, "int")
        if self._state == _PARSING:
            return 0
        self._param_parsing = flag
        return 1

    def UseForeignDTD(self, flag=True, /):
        """Allows the application to provide an artificial external subset if one is not specified as part of the document instance.

        This readily allows the use of a 'default' document type controlled
        by the application, while still getting the advantage of providing
        document type information to the parser.  'flag' defaults to True if
        not provided."""
        flag = bool(flag)
        if self._state == _PARSING:
            raise self._problem(_CANT_CHANGE_FEATURE_ONCE_PARSING)
        self._foreign = flag

    def _check_root(self):
        if self._parent is not None:
            raise self._problem(_INVALID_ARGUMENT, "parser must be a root parser")

    def _factor(self, value):
        from math import isfinite, ldexp
        value = ldexp(value, 0)
        if isfinite(value):
            value = _f32(value)
        if not value >= 1.0:
            raise self._problem(_INVALID_ARGUMENT,
                                "'max_factor' must be at least 1.0")
        self._check_root()
        return value

    def SetBillionLaughsAttackProtectionActivationThreshold(self, threshold, /):
        """Sets the number of output bytes needed to activate protection against billion laughs attacks.

        The number of output bytes includes amplification from entity
        expansion and reading DTD files.

        Parser objects usually have a protection activation threshold of
        8 MiB, but the actual default value depends on the underlying Expat
        library.

        Activation thresholds below 4 MiB are known to break support for
        DITA 1.3 payload and are hence not recommended."""
        threshold = _threshold(threshold)
        self._check_root()
        self._act_threshold = threshold

    def SetBillionLaughsAttackProtectionMaximumAmplification(self, max_factor, /):
        """Sets the maximum tolerated amplification factor for protection against billion laughs attacks.

        The amplification factor is calculated as "(direct + indirect) /
        direct" while parsing, where "direct" is the number of bytes read
        from the primary document in parsing and "indirect" is the number of
        bytes added by expanding entities and reading external DTD files,
        combined.

        The 'max_factor' value must be a non-NaN floating point value
        greater than or equal to 1.0.  Amplification factors greater than
        30,000 can be observed in the middle of parsing even with benign
        files in practice.  In particular, the activation threshold should
        be carefully chosen to avoid false positives.

        Parser objects usually have a maximum amplification factor of 100,
        but the actual default value depends on the underlying Expat
        library."""
        self._max_factor = self._factor(max_factor)

    def SetAllocTrackerActivationThreshold(self, threshold, /):
        """Sets the number of allocated bytes of dynamic memory needed to activate protection against disproportionate use of RAM.

        Parser objects usually have an allocation activation threshold of
        64 MiB, but the actual default value depends on the underlying Expat
        library."""
        threshold = _threshold(threshold)
        self._check_root()
        self._alloc_threshold = threshold

    def SetAllocTrackerMaximumAmplification(self, max_factor, /):
        """Sets the maximum amplification factor between direct input and bytes of dynamic memory allocated.

        The amplification factor is calculated as "allocated / direct" while
        parsing, where "direct" is the number of bytes read from the primary
        document in parsing and "allocated" is the number of bytes of
        dynamic memory allocated in the parser hierarchy.

        The 'max_factor' value must be a non-NaN floating point value
        greater than or equal to 1.0.  Amplification factors greater than
        100.0 can be observed near the start of parsing even with benign
        files in practice.  In particular, the activation threshold should
        be carefully chosen to avoid false positives.

        Parser objects usually have a maximum amplification factor of 100,
        but the actual default value depends on the underlying Expat
        library."""
        self._alloc_factor = self._factor(max_factor)

    # Settings.

    def _get_intern(self):
        return self._intern

    def _get_error(self):
        return self._error

    def _get_buffer_size(self):
        return self._size

    def _set_buffer_size(self, value):
        if not isinstance(value, int):
            raise TypeError("buffer_size must be an integer")
        value = _long(value, 63, "long")
        if value <= 0:
            raise ValueError("buffer_size must be greater than zero")
        if value == self._size:
            return
        if value > 0x7FFFFFFF:
            raise ValueError("buffer_size must not be greater than 2147483647")
        if self._parts is not None and not self._flush():
            raise self._take()
        # This turns buffering on, as in CPython.
        self._parts = []
        self._size = value

    def _get_buffer_text(self):
        return self._parts is not None

    def _set_buffer_text(self, value):
        if value:
            if self._parts is None:
                self._parts = []
        elif self._parts is not None:
            if not self._flush():
                raise self._take()
            self._parts = None

    def _get_buffer_used(self):
        return self._used

    def _get_prefixes(self):
        return self._prefixes

    def _set_prefixes(self, value):
        self._prefixes = bool(value)
        if self._state != _PARSING:
            self._triplets = self._prefixes

    def _get_ordered(self):
        return self._ordered

    def _set_ordered(self, value):
        self._ordered = bool(value)

    def _get_specified(self):
        return self._specified

    def _set_specified(self, value):
        self._specified = bool(value)

    intern = _Field("intern", _get_intern)
    ErrorCode = _Field("ErrorCode", _get_error)
    ErrorLineNumber = _Field("ErrorLineNumber", _line_number)
    ErrorColumnNumber = _Field("ErrorColumnNumber", _column_number)
    ErrorByteIndex = _Field("ErrorByteIndex", _byte_index)
    CurrentLineNumber = _Field("CurrentLineNumber", _line_number)
    CurrentColumnNumber = _Field("CurrentColumnNumber", _column_number)
    CurrentByteIndex = _Field("CurrentByteIndex", _byte_index)
    buffer_size = _Field("buffer_size", _get_buffer_size, _set_buffer_size)
    buffer_text = _Field("buffer_text", _get_buffer_text, _set_buffer_text)
    buffer_used = _Field("buffer_used", _get_buffer_used)
    namespace_prefixes = _Field("namespace_prefixes", _get_prefixes, _set_prefixes)
    ordered_attributes = _Field("ordered_attributes", _get_ordered, _set_ordered)
    specified_attributes = _Field("specified_attributes", _get_specified, _set_specified)

    StartElementHandler = _Handler("StartElementHandler", 0)
    EndElementHandler = _Handler("EndElementHandler", 1)
    ProcessingInstructionHandler = _Handler("ProcessingInstructionHandler", 2)
    CharacterDataHandler = _Handler("CharacterDataHandler", 3)
    UnparsedEntityDeclHandler = _Handler("UnparsedEntityDeclHandler", 4)
    NotationDeclHandler = _Handler("NotationDeclHandler", 5)
    StartNamespaceDeclHandler = _Handler("StartNamespaceDeclHandler", 6)
    EndNamespaceDeclHandler = _Handler("EndNamespaceDeclHandler", 7)
    CommentHandler = _Handler("CommentHandler", 8)
    StartCdataSectionHandler = _Handler("StartCdataSectionHandler", 9)
    EndCdataSectionHandler = _Handler("EndCdataSectionHandler", 10)
    DefaultHandler = _Handler("DefaultHandler", 11)
    DefaultHandlerExpand = _Handler("DefaultHandlerExpand", 12)
    NotStandaloneHandler = _Handler("NotStandaloneHandler", 13)
    ExternalEntityRefHandler = _Handler("ExternalEntityRefHandler", 14)
    StartDoctypeDeclHandler = _Handler("StartDoctypeDeclHandler", 15)
    EndDoctypeDeclHandler = _Handler("EndDoctypeDeclHandler", 16)
    EntityDeclHandler = _Handler("EntityDeclHandler", 17)
    XmlDeclHandler = _Handler("XmlDeclHandler", 18)
    ElementDeclHandler = _Handler("ElementDeclHandler", 19)
    AttlistDeclHandler = _Handler("AttlistDeclHandler", 20)
    SkippedEntityHandler = _Handler("SkippedEntityHandler", 21)


XMLParserType = xmlparser
del xmlparser


def ParserCreate(encoding=None, namespace_separator=None, intern=_LAZY):
    """Return a new XML parser object."""
    encoding = _string(encoding, "ParserCreate() argument 'encoding'", True)
    separator = _string(namespace_separator,
                        "ParserCreate() argument 'namespace_separator'", True)
    if separator is not None and len(separator.encode()) > 1:
        raise ValueError("namespace_separator must be at most one character, "
                         "omitted, or None")
    if intern is _LAZY:
        intern = {}
    elif intern is not None and not isinstance(intern, dict):
        raise TypeError("intern must be a dictionary")
    parser = object.__new__(XMLParserType)
    parser._setup(encoding, separator, intern, None)
    parser._dtd = _Dtd()
    return parser


def ErrorString(code, /):
    """Returns string error for given number."""
    code = _long(code, 63, "long") & 0xFFFFFFFF
    if 0 < code < len(_ERRORS):
        return _ERRORS[code][1]
    return None


def _submodule(name, doc):
    module = type(sys)("pyexpat." + name)
    module.__doc__ = doc
    sys.modules["pyexpat." + name] = module
    return module


def _make_errors():
    module = _submodule("errors", "Constants used to describe error conditions.")
    codes = {}
    messages = {}
    for code in range(1, len(_ERRORS)):
        name, message = _ERRORS[code]
        setattr(module, name, message)
        codes[message] = code
        messages[code] = message
    module.codes = codes
    module.messages = messages
    return module


def _make_model():
    module = _submodule("model",
                        "Constants used to interpret content model information.")
    module.XML_CTYPE_EMPTY = 1
    module.XML_CTYPE_ANY = 2
    module.XML_CTYPE_MIXED = 3
    module.XML_CTYPE_NAME = 4
    module.XML_CTYPE_CHOICE = 5
    module.XML_CTYPE_SEQ = 6
    module.XML_CQUANT_NONE = 0
    module.XML_CQUANT_OPT = 1
    module.XML_CQUANT_REP = 2
    module.XML_CQUANT_PLUS = 3
    return module


errors = _make_errors()
model = _make_model()
