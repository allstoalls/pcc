"""Python wrapper for Expat parser."""

# This is a Python port of CPython's module of the same name, which is written
# in C. ``tokenize.LICENSE.txt`` has the license of CPython. The parser itself
# is in ``_expat``.

import sys
from _types import ModuleType as _ModuleType

from _expat import (
    ExpatError, _ERRORS, _LAZY, _Dtd, _long, _string, xmlparser as XMLParserType,
)

# CPython has these functions in C.
__pcc_builtin_functions__ = True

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

error = ExpatError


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
    module = _ModuleType("pyexpat." + name, doc)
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
