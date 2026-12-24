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

_LAZY = object()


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
            new.source = old.source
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
    return ldexp(round(ldexp(mantissa, 24)), exponent - 24)


def _type_name(value):
    kind = type(value)
    if kind.__module__ == "builtins" or kind.__module__ == "__main__":
        return kind.__qualname__
    return kind.__module__ + "." + kind.__qualname__


def _integer(value):
    """What an int parameter of a C function makes of its argument."""
    if isinstance(value, int):
        return int(value)
    return int(bin(value), 2)


def _long(value, bits, name):
    value = _integer(value)
    if not -(1 << bits) <= value < 1 << bits:
        if name == "int" and -(1 << 63) <= value < 1 << 63:
            if value > 0:
                raise OverflowError("signed integer is greater than maximum")
            raise OverflowError("signed integer is less than minimum")
        raise OverflowError("Python int too large to convert to C long")
    return value


def _string(value, function, argument, optional):
    """Check a str parameter of a C function."""
    if value is None and optional:
        return None
    if not isinstance(value, str):
        kind = "None" if value is None else _type_name(value)
        raise TypeError(
            function + "() argument " + argument + " must be str"
            + (" or None" if optional else "") + ", not " + kind)
    value.encode()
    if "\0" in value:
        raise ValueError("embedded null character")
    return str(value)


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


class _Meta(type):
    def __call__(cls, *args, **kwargs):
        raise TypeError("cannot create 'pyexpat.xmlparser' instances")
