"""The grammar of a document type declaration for the XML parser in ``pyexpat``.

Expat is a C library; this module is a Python port of its prolog state machine
(version 2.11.0). ``pyexpat.LICENSE.txt`` has its license.

``step`` maps a state and a token to ``action << 16 | next state << 8 | role``.
"""

import _expat_scan as _scan

# What a token means where it stands.
ERROR = 0
NONE = 1
XML_DECL = 2
INSTANCE_START = 3
DOCTYPE_NONE = 4
DOCTYPE_NAME = 5
DOCTYPE_SYSTEM_ID = 6
DOCTYPE_PUBLIC_ID = 7
DOCTYPE_INTERNAL_SUBSET = 8
DOCTYPE_CLOSE = 9
GENERAL_ENTITY_NAME = 10
PARAM_ENTITY_NAME = 11
ENTITY_NONE = 12
ENTITY_VALUE = 13
ENTITY_SYSTEM_ID = 14
ENTITY_PUBLIC_ID = 15
ENTITY_COMPLETE = 16
ENTITY_NOTATION_NAME = 17
NOTATION_NONE = 18
NOTATION_NAME = 19
NOTATION_SYSTEM_ID = 20
NOTATION_NO_SYSTEM_ID = 21
NOTATION_PUBLIC_ID = 22
ATTRIBUTE_NAME = 23
ATTRIBUTE_TYPE_CDATA = 24
ATTRIBUTE_TYPE_ID = 25
ATTRIBUTE_TYPE_IDREF = 26
ATTRIBUTE_TYPE_IDREFS = 27
ATTRIBUTE_TYPE_ENTITY = 28
ATTRIBUTE_TYPE_ENTITIES = 29
ATTRIBUTE_TYPE_NMTOKEN = 30
ATTRIBUTE_TYPE_NMTOKENS = 31
ATTRIBUTE_ENUM_VALUE = 32
ATTRIBUTE_NOTATION_VALUE = 33
ATTLIST_NONE = 34
ATTLIST_ELEMENT_NAME = 35
IMPLIED_ATTRIBUTE_VALUE = 36
REQUIRED_ATTRIBUTE_VALUE = 37
DEFAULT_ATTRIBUTE_VALUE = 38
FIXED_ATTRIBUTE_VALUE = 39
ELEMENT_NONE = 40
ELEMENT_NAME = 41
CONTENT_ANY = 42
CONTENT_EMPTY = 43
CONTENT_PCDATA = 44
GROUP_OPEN = 45
GROUP_CLOSE = 46
GROUP_CLOSE_REP = 47
GROUP_CLOSE_OPT = 48
GROUP_CLOSE_PLUS = 49
GROUP_CHOICE = 50
GROUP_SEQUENCE = 51
CONTENT_ELEMENT = 52
CONTENT_ELEMENT_REP = 53
CONTENT_ELEMENT_OPT = 54
CONTENT_ELEMENT_PLUS = 55
PI = 56
COMMENT = 57
TEXT_DECL = 58
IGNORE_SECT = 59
INNER_PARAM_ENTITY_REF = 60
PARAM_ENTITY_REF = 61

# States.
FAILED = 0
PROLOG_START = 1
_PROLOG = 2
_AFTER_DOCTYPE = 3
_DOCTYPE = 4            # doctype0 to doctype5
INTERNAL_SUBSET = 10
_ENTITY = 11            # entity0 to entity10
_NOTATION = 22          # notation0 to notation4
_ATTLIST = 27           # attlist0 to attlist9
_ELEMENT = 37           # element0 to element7
EXTERNAL_START = 45
EXTERNAL_SUBSET = 46
_SECTION = 47           # condSect0 to condSect2
_CLOSE_ENTITY = 50
_CLOSE_NOTATION = 51
CLOSE_ELEMENT = 52
TOP_LEVEL = 53          # INTERNAL_SUBSET or EXTERNAL_SUBSET

# Actions on the nesting levels of groups and of included sections.
OPEN_FIRST_GROUP = 1
OPEN_SECOND_GROUP = 2
OPEN_GROUP = 3
CLOSE_GROUP = 4
OPEN_SECTION = 5
CLOSE_SECTION = 6
END_SECTIONS = 7

_steps = {}
_words = {}


def _add(state, token, role, after=-1, action=0):
    if after < 0:
        after = state
    _steps[state << 6 | token] = action << 16 | after << 8 | role


def _add_word(state, token, word, role, after):
    key = state << 6 | token
    if key not in _words:
        _words[key] = {}
    _words[key][word] = after << 8 | role


def _build():
    name = _scan.NAME
    space = _scan.PROLOG_S
    literal = _scan.LITERAL
    close = _scan.DECL_CLOSE

    for state in (PROLOG_START, _PROLOG, _AFTER_DOCTYPE):
        after = _PROLOG if state == PROLOG_START else state
        _add(state, space, NONE, after)
        _add(state, _scan.PI, PI, after)
        _add(state, _scan.COMMENT, COMMENT, after)
        _add(state, _scan.INSTANCE_START, INSTANCE_START, FAILED)
        if state != _AFTER_DOCTYPE:
            _add(state, _scan.BOM, NONE)
            _add_word(state, _scan.DECL_OPEN, b"DOCTYPE", DOCTYPE_NONE, _DOCTYPE)
    _add(PROLOG_START, _scan.XML_DECL, XML_DECL, _PROLOG)

    for first, count, role in (
            (_DOCTYPE, 6, DOCTYPE_NONE), (_ENTITY, 11, ENTITY_NONE),
            (_NOTATION, 5, NOTATION_NONE), (_ATTLIST, 10, ATTLIST_NONE),
            (_ELEMENT, 8, ELEMENT_NONE), (_SECTION, 3, NONE),
            (_CLOSE_ENTITY, 1, ENTITY_NONE), (_CLOSE_NOTATION, 1, NOTATION_NONE),
            (CLOSE_ELEMENT, 1, ELEMENT_NONE)):
        for state in range(first, first + count):
            _add(state, space, role)
    _add(_CLOSE_ENTITY, close, ENTITY_NONE, TOP_LEVEL)
    _add(_CLOSE_NOTATION, close, NOTATION_NONE, TOP_LEVEL)
    _add(CLOSE_ELEMENT, close, ELEMENT_NONE, TOP_LEVEL)

    _add(_DOCTYPE, name, DOCTYPE_NAME, _DOCTYPE + 1)
    _add(_DOCTYPE, _scan.PREFIXED_NAME, DOCTYPE_NAME, _DOCTYPE + 1)
    for state in (_DOCTYPE + 1, _DOCTYPE + 4):
        _add(state, _scan.OPEN_BRACKET, DOCTYPE_INTERNAL_SUBSET, INTERNAL_SUBSET)
    for state in (_DOCTYPE + 1, _DOCTYPE + 4, _DOCTYPE + 5):
        _add(state, close, DOCTYPE_CLOSE, _AFTER_DOCTYPE)
    _add_word(_DOCTYPE + 1, name, b"SYSTEM", DOCTYPE_NONE, _DOCTYPE + 3)
    _add_word(_DOCTYPE + 1, name, b"PUBLIC", DOCTYPE_NONE, _DOCTYPE + 2)
    _add(_DOCTYPE + 2, literal, DOCTYPE_PUBLIC_ID, _DOCTYPE + 3)
    _add(_DOCTYPE + 3, literal, DOCTYPE_SYSTEM_ID, _DOCTYPE + 4)

    for state in (INTERNAL_SUBSET, EXTERNAL_SUBSET):
        _add(state, space, NONE)
        _add(state, _scan.PI, PI)
        _add(state, _scan.COMMENT, COMMENT)
        _add(state, _scan.PARAM_ENTITY_REF, PARAM_ENTITY_REF)
        opening = _scan.DECL_OPEN
        _add_word(state, opening, b"ENTITY", ENTITY_NONE, _ENTITY)
        _add_word(state, opening, b"ATTLIST", ATTLIST_NONE, _ATTLIST)
        _add_word(state, opening, b"ELEMENT", ELEMENT_NONE, _ELEMENT)
        _add_word(state, opening, b"NOTATION", NOTATION_NONE, _NOTATION)
    _add(INTERNAL_SUBSET, _scan.CLOSE_BRACKET, DOCTYPE_NONE, _DOCTYPE + 5)
    _add(INTERNAL_SUBSET, _scan.NONE, NONE)
    _add(EXTERNAL_SUBSET, _scan.NONE, NONE, -1, END_SECTIONS)
    _add(EXTERNAL_SUBSET, _scan.COND_SECT_OPEN, NONE, _SECTION)
    _add(EXTERNAL_SUBSET, _scan.COND_SECT_CLOSE, NONE, -1, CLOSE_SECTION)
    _add_word(_SECTION, name, b"INCLUDE", NONE, _SECTION + 1)
    _add_word(_SECTION, name, b"IGNORE", NONE, _SECTION + 2)
    _add(_SECTION + 1, _scan.OPEN_BRACKET, NONE, EXTERNAL_SUBSET, OPEN_SECTION)
    _add(_SECTION + 2, _scan.OPEN_BRACKET, IGNORE_SECT, EXTERNAL_SUBSET)

    _add(_ENTITY, _scan.PERCENT, ENTITY_NONE, _ENTITY + 1)
    _add(_ENTITY, name, GENERAL_ENTITY_NAME, _ENTITY + 2)
    _add(_ENTITY + 1, name, PARAM_ENTITY_NAME, _ENTITY + 7)
    for state in (_ENTITY + 2, _ENTITY + 7):
        _add_word(state, name, b"SYSTEM", ENTITY_NONE, state + 2)
        _add_word(state, name, b"PUBLIC", ENTITY_NONE, state + 1)
        _add(state, literal, ENTITY_VALUE, _CLOSE_ENTITY)
        _add(state + 1, literal, ENTITY_PUBLIC_ID, state + 2)
        _add(state + 2, literal, ENTITY_SYSTEM_ID, state + 3)
        _add(state + 3, close, ENTITY_COMPLETE, TOP_LEVEL)
    _add_word(_ENTITY + 5, name, b"NDATA", ENTITY_NONE, _ENTITY + 6)
    _add(_ENTITY + 6, name, ENTITY_NOTATION_NAME, _CLOSE_ENTITY)

    _add(_NOTATION, name, NOTATION_NAME, _NOTATION + 1)
    _add_word(_NOTATION + 1, name, b"SYSTEM", NOTATION_NONE, _NOTATION + 3)
    _add_word(_NOTATION + 1, name, b"PUBLIC", NOTATION_NONE, _NOTATION + 2)
    _add(_NOTATION + 2, literal, NOTATION_PUBLIC_ID, _NOTATION + 4)
    _add(_NOTATION + 3, literal, NOTATION_SYSTEM_ID, _CLOSE_NOTATION)
    _add(_NOTATION + 4, literal, NOTATION_SYSTEM_ID, _CLOSE_NOTATION)
    _add(_NOTATION + 4, close, NOTATION_NO_SYSTEM_ID, TOP_LEVEL)

    for token in (name, _scan.PREFIXED_NAME):
        _add(_ATTLIST, token, ATTLIST_ELEMENT_NAME, _ATTLIST + 1)
        _add(_ATTLIST + 1, token, ATTRIBUTE_NAME, _ATTLIST + 2)
        _add(_ATTLIST + 3, token, ATTRIBUTE_ENUM_VALUE, _ATTLIST + 4)
    _add(_ATTLIST + 1, close, ATTLIST_NONE, TOP_LEVEL)
    role = ATTRIBUTE_TYPE_CDATA
    for word in (b"CDATA", b"ID", b"IDREF", b"IDREFS", b"ENTITY", b"ENTITIES",
                 b"NMTOKEN", b"NMTOKENS"):
        _add_word(_ATTLIST + 2, name, word, role, _ATTLIST + 8)
        role += 1
    _add_word(_ATTLIST + 2, name, b"NOTATION", ATTLIST_NONE, _ATTLIST + 5)
    _add(_ATTLIST + 2, _scan.OPEN_PAREN, ATTLIST_NONE, _ATTLIST + 3)
    _add(_ATTLIST + 3, _scan.NMTOKEN, ATTRIBUTE_ENUM_VALUE, _ATTLIST + 4)
    _add(_ATTLIST + 5, _scan.OPEN_PAREN, ATTLIST_NONE, _ATTLIST + 6)
    _add(_ATTLIST + 6, name, ATTRIBUTE_NOTATION_VALUE, _ATTLIST + 7)
    for state in (_ATTLIST + 4, _ATTLIST + 7):
        _add(state, _scan.CLOSE_PAREN, ATTLIST_NONE, _ATTLIST + 8)
        _add(state, _scan.OR, ATTLIST_NONE, state - 1)
    word_token = _scan.POUND_NAME
    _add_word(_ATTLIST + 8, word_token, b"IMPLIED", IMPLIED_ATTRIBUTE_VALUE, _ATTLIST + 1)
    _add_word(_ATTLIST + 8, word_token, b"REQUIRED", REQUIRED_ATTRIBUTE_VALUE, _ATTLIST + 1)
    _add_word(_ATTLIST + 8, word_token, b"FIXED", ATTLIST_NONE, _ATTLIST + 9)
    _add(_ATTLIST + 8, literal, DEFAULT_ATTRIBUTE_VALUE, _ATTLIST + 1)
    _add(_ATTLIST + 9, literal, FIXED_ATTRIBUTE_VALUE, _ATTLIST + 1)

    for token in (name, _scan.PREFIXED_NAME):
        _add(_ELEMENT, token, ELEMENT_NAME, _ELEMENT + 1)
        _add(_ELEMENT + 4, token, CONTENT_ELEMENT, _ELEMENT + 5)
    _add_word(_ELEMENT + 1, name, b"EMPTY", CONTENT_EMPTY, CLOSE_ELEMENT)
    _add_word(_ELEMENT + 1, name, b"ANY", CONTENT_ANY, CLOSE_ELEMENT)
    _add(_ELEMENT + 1, _scan.OPEN_PAREN, GROUP_OPEN, _ELEMENT + 2, OPEN_FIRST_GROUP)
    _add_word(_ELEMENT + 2, word_token, b"PCDATA", CONTENT_PCDATA, _ELEMENT + 3)
    _add(_ELEMENT + 2, _scan.OPEN_PAREN, GROUP_OPEN, _ELEMENT + 6, OPEN_SECOND_GROUP)
    _add(_ELEMENT + 6, _scan.OPEN_PAREN, GROUP_OPEN, _ELEMENT + 6, OPEN_GROUP)
    for state in (_ELEMENT + 2, _ELEMENT + 6):
        _add(state, name, CONTENT_ELEMENT, _ELEMENT + 7)
        _add(state, _scan.PREFIXED_NAME, CONTENT_ELEMENT, _ELEMENT + 7)
        _add(state, _scan.NAME_QUESTION, CONTENT_ELEMENT_OPT, _ELEMENT + 7)
        _add(state, _scan.NAME_ASTERISK, CONTENT_ELEMENT_REP, _ELEMENT + 7)
        _add(state, _scan.NAME_PLUS, CONTENT_ELEMENT_PLUS, _ELEMENT + 7)
    _add(_ELEMENT + 3, _scan.CLOSE_PAREN, GROUP_CLOSE, CLOSE_ELEMENT)
    for state in (_ELEMENT + 3, _ELEMENT + 5):
        _add(state, _scan.CLOSE_PAREN_ASTERISK, GROUP_CLOSE_REP, CLOSE_ELEMENT)
        _add(state, _scan.OR, ELEMENT_NONE, _ELEMENT + 4)
    state = _ELEMENT + 7
    _add(state, _scan.CLOSE_PAREN, GROUP_CLOSE, state, CLOSE_GROUP)
    _add(state, _scan.CLOSE_PAREN_ASTERISK, GROUP_CLOSE_REP, state, CLOSE_GROUP)
    _add(state, _scan.CLOSE_PAREN_QUESTION, GROUP_CLOSE_OPT, state, CLOSE_GROUP)
    _add(state, _scan.CLOSE_PAREN_PLUS, GROUP_CLOSE_PLUS, state, CLOSE_GROUP)
    _add(state, _scan.COMMA, GROUP_SEQUENCE, _ELEMENT + 6)
    _add(state, _scan.OR, GROUP_CHOICE, _ELEMENT + 6)


_build()


def step(state, token):
    """What a token does in a state; -1 if it is not allowed there."""
    return _steps.get(state << 6 | token, -1)


def step_word(state, token, word):
    """Like ``step``, for a token whose spelling decides."""
    words = _words.get(state << 6 | token)
    if words is None:
        return -1
    return words.get(word, -1)
