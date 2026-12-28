"""Compiles an ``ast`` tree for the machine of :mod:`_pcc_eval`.

A code object holds the instructions of one block for a stack machine: a list
of operations, a list of their arguments and a list of their places in the
source. The variables of a block have numbered slots in the machine's frame:
the parameters first, then the other variables, cells and hidden values as
they are met, and last the free variables. A cell is a list with one item,
which is ``UNBOUND`` while the variable has no value.
"""

import _ast as ast
import sys

import _pcc_symbols
from _ast_parser import FUTURE_ANNOTATIONS, docstring, future_flags, place_of, placed_error
from _pcc_symbols import (
    CELL_NAME, FREE_IN_CLASS, FREE_NAME, GLOBAL_NAME, LOCAL, LOCAL_NAME, NONLOCAL,
    UNBOUND_NAME,
)

# The functions that count toward the recursion limit: one in every cycle of calls.
__pcc_recursion_counts__ = (
    "expression", "statement", "with_statement", "pattern", "target", "remove", "jump_if", "generate",
    "check_subscript", "_number", "_constant_key", "_folded", "_count_items", "stored", "restored",
)

UNBOUND = object()


class _Nowhere:
    lineno = -1


class _Spot:
    """A place that no node has."""

    def __init__(self, line, last, column, end):
        self.lineno = line
        self.end_lineno = last
        self.col_offset = column
        self.end_col_offset = end


def _name_place(node, attribute):
    """The place of ``node``, an attribute or a call of it: if they are on
    several lines, it begins with the name of the attribute."""
    line = attribute.end_lineno
    if node.lineno == line:
        return node
    end = attribute.end_col_offset
    size = len(attribute.attr)
    if size > end:
        return _Spot(line, max(line, node.end_lineno), -1, -1)
    return _Spot(line, max(line, node.end_lineno), end - size, end)


# The place of an instruction that belongs to no line, such as the jump back
# at the end of a loop: that of the instruction before, if there is only one.
NOWHERE = _Nowhere()
_NO_PLACE = (-1, -1, -1, -1)

# The operations. The machine has these numbers in its text. It tests the
# first ones in this order, so the frequent ones come first.
LOAD_FAST = 1
LOAD_CONST = 2
LOAD_GLOBAL = 3
LOAD_NAME = 4
STORE_FAST = 5
STORE_NAME = 6
LOAD_ATTR = 7
CALL = 8
BINARY = 9
COMPARE = 10
JUMP_IF_FALSE = 11
JUMP_IF_TRUE = 12
JUMP = 13
FOR_ITER = 14
GET_ITER = 15
POP = 16
SUBSCRIPT = 17
RETURN = 18
LOAD_DEREF = 19
STORE_DEREF = 20
STORE_ATTR = 21
STORE_SUBSCRIPT = 22
IN_PLACE = 23
BUILD_TUPLE = 24
BUILD_LIST = 25
CALL_KEYWORDS = 26
DUP = 27
UNPACK = 28
SWAP = 29
ROT_THREE = 30
FALSE_OR_POP = 31
TRUE_OR_POP = 32
LIST_APPEND = 33
SETUP = 34
POP_BLOCK = 35
YIELD = 36
AWAIT = 37
DELEGATE = 38
RERAISE = 39
END_HANDLER = 40
CALL_FRAME = 41
JUMP_IF_NONE = 42
END_ASYNC_FOR = 43
SETUP_WITH = 44
NOP = 45                # stands for a statement that does nothing
# The rest is done by another function.
MATCH_ERROR = 50
BUILD_DICT = 51
BUILD_SET = 52
MAP_ADD = 53
SET_ADD = 54
LIST_EXTEND = 55
SET_UPDATE = 56
DICT_UPDATE = 57
DICT_MERGE = 58
CALL_UNPACKED = 59
MAKE_FUNCTION = 60
LOAD_CELL = 61
MAKE_CELL = 62
CLEAR_FAST = 63
UNARY = 64
FORMAT = 65
JOIN = 66
BUILD_SLICE = 67
UNPACK_STAR = 68
RAISE = 69
DELETE_FAST = 70
DELETE_NAME = 71
DELETE_GLOBAL = 72
DELETE_DEREF = 73
DELETE_ATTR = 74
DELETE_SUBSCRIPT = 75
STORE_GLOBAL = 76
IMPORT = 77
IMPORT_FROM = 78
IMPORT_STAR = 79
ENTER_WITH = 80
EXIT_WITH = 81
EXIT_ERROR = 82
PRINT = 83
LOAD_CLASS_DEREF = 84
LOAD_CLASS_GLOBAL = 85
LOAD_LOCALS = 86
BUILD_CLASS = 87
ASSERTION_ERROR = 88
SETUP_ANNOTATIONS = 89
GET_AITER = 90
GET_ANEXT = 91
ENTER_ASYNC = 92
EXIT_ASYNC = 93
EXIT_ASYNC_ERROR = 94
MATCH_SEQUENCE = 95
MATCH_MAPPING = 96
MATCH_KEYS = 97
MATCH_CLASS = 98
LENGTH = 99
MATCH_REST = 100
MATCH_GROUP = 101
COLLECT_GROUP = 102
MAKE_TYPE_PARAMETER = 103
MAKE_TYPE_ALIAS = 104
SET_TYPE_PARAMETERS = 105
GENERIC_BASE = 106
FAKE_GLOBALS = 107
BIND_READER = 108
LAZY_IMPORT = 109
CONVERT = 110
MAKE_INTERPOLATION = 111
MAKE_TEMPLATE = 112

_LEAVE = (JUMP, RETURN, RAISE, RERAISE)

_BINARY = {
    ast.Add: 0, ast.Sub: 1, ast.Mult: 2, ast.Div: 3, ast.FloorDiv: 4, ast.Mod: 5, ast.Pow: 6,
    ast.BitAnd: 7, ast.BitOr: 8, ast.BitXor: 9, ast.LShift: 10, ast.RShift: 11, ast.MatMult: 12,
}
_COMPARE = {
    ast.Lt: 0, ast.Gt: 1, ast.Eq: 2, ast.NotEq: 3, ast.LtE: 4, ast.GtE: 5, ast.In: 6,
    ast.NotIn: 7, ast.Is: 8, ast.IsNot: 9,
}
_UNARY = {ast.USub: 0, ast.Not: 1, ast.Invert: 2, ast.UAdd: 3}

# Builtins that read the block which calls them.
_READERS = ("globals", "locals", "vars", "dir", "eval", "exec", "compile", "super")

_OPTIMIZED = 1
_NEW_LOCALS = 2
_VARARGS = 4
_VARKEYWORDS = 8
_NESTED = 0x10
_GENERATOR = 0x20
_COROUTINE = 0x80
_ASYNC_GENERATOR = 0x200
_HAS_DOCSTRING = 0x4000000
_METHOD = 0x8000000
_COMPILER_FLAGS = 0x1fe0000

# The blocks a statement can leave with return, break or continue.
_LOOP = 1           # an iterator is on the stack
_WHILE = 2
_TRY = 3
_FINALLY = 4
_HANDLER = 5        # the error is on the stack
_CLEANUP = 6        # of the name of an error
_WITH = 7
_ASYNC_WITH = 8
_VALUE = 9          # the value of a return is on the stack
_GROUP = 10
_MOST_BLOCKS = 21
_MOST_ITEMS = 30    # of a list, set or dictionary that is made at once


# A program's code objects are instances of types.CodeType, those here too.
_CodeType = type((lambda: None).__code__) if sys.implementation.name == "pcc" else object


class code(_CodeType):
    """What compile() returns and what functions of such source run."""

    __module__ = "builtins"

    def __new__(cls):
        return _new_code(cls)

    def __init__(self):
        self._name = ""
        self._qualname = ""
        self._filename = ""
        self._first = 1
        self._flags = 0
        self._argcount = 0
        self._posonly = 0
        self._kwonly = 0
        self._parameters = 0        # with *args and **kwargs
        self._consts = []
        self._names = []
        self._varnames = ()
        self._cellvars = ()
        self._freevars = ()
        self._ops = []
        self._args = []             # numbers, for some operations a place in:
        self._data = []
        self._places = []           # (line, last line, column, last column), -1 if in no line
        self._size = 0              # the number of slots
        self._cells = ()            # the slots of the block's own cells
        self._shown = ()            # (name, slot, is a cell) of locals()
        self._slot_names = []
        self._guarded = False       # whether it has handlers
        # (first instruction, end, (name, slot, is a cell)...) of those inside
        self._comprehensions = ()
        self._loops = ()            # calls of a builtin function with a generator expression
        self._repeats = ()          # the jumps back of comprehensions

    @property
    def co_name(self):
        return self._name

    @property
    def co_qualname(self):
        return self._qualname

    @property
    def co_filename(self):
        return self._filename

    @property
    def co_firstlineno(self):
        return self._first

    @property
    def co_flags(self):
        return self._flags

    @property
    def co_argcount(self):
        return self._argcount

    @property
    def co_posonlyargcount(self):
        return self._posonly

    @property
    def co_kwonlyargcount(self):
        return self._kwonly

    @property
    def co_nlocals(self):
        return len(self._varnames)

    @property
    def co_consts(self):
        return tuple(self._consts)

    @property
    def co_names(self):
        return tuple(self._names)

    @property
    def co_varnames(self):
        return self._varnames

    @property
    def co_cellvars(self):
        return self._cellvars

    @property
    def co_freevars(self):
        return self._freevars

    @property
    def co_code(self):
        """What dis reads: two bytes for the start of the block and for each
        instruction. Only the start, a return and a yield are CPython's; the
        others are a NOP there, whose second byte tells them from each other."""
        code = bytearray((128, 0))
        for pc in range(len(self._ops)):
            op = abs(self._ops[pc])
            if op == RETURN or op == YIELD:
                code.append(33 if op == RETURN else 119)
                code.append(0)
            else:
                code.append(25)
                code.append((op * 7 + self._args[pc]) & 255)
        return bytes(code)

    @property
    def _co_code_adaptive(self):
        return self.co_code

    @property
    def co_exceptiontable(self):
        return b""

    def _varname_from_oparg(self, index, /):
        names = self._varnames
        return (names + tuple([name for name in self._cellvars if name not in names]) + self._freevars)[index]

    def co_positions(self):
        """The place in the source of each instruction, after that of the
        start of the block."""
        shift = self._shift
        line = 0 if self._qualname == "<module>" else self._first + shift
        yield line, line + (not line), 0, 0
        targets = self._targets()
        place = None, None, None, None
        for pc in range(len(self._places)):
            line, last, column, end = self._places[pc]
            if line >= 0:
                place = line + shift, last + shift, column, end
            elif pc in targets:
                place = None, None, None, None
            yield place

    def _targets(self):
        """The instructions that a jump or an error leads to."""
        found = set()
        for pc in range(len(self._ops)):
            op = abs(self._ops[pc])
            if (op == JUMP or op == JUMP_IF_FALSE or op == JUMP_IF_TRUE or op == FALSE_OR_POP or op == TRUE_OR_POP
                    or op == JUMP_IF_NONE or op == FOR_ITER or op == SETUP or op == SETUP_WITH):
                found.add(self._args[pc])
        return found

    def co_lines(self):
        """(start, end, line) of the instructions, two units each as f_lasti
        counts them: the first two are the start of the block."""
        lines = self._lines()
        targets = self._targets()
        for pc in range(1, len(lines)):
            if lines[pc] < 0 and pc not in targets:
                lines[pc] = lines[pc - 1]       # it goes on in that line
        current = 0 if self._qualname == "<module>" else self._first
        first = 0
        for index in range(len(lines) + 1):
            if index == len(lines) or lines[index] != current:
                yield first, 2 * index + 2, None if current < 0 else current + (self._shift if current else 0)
                first = 2 * index + 2
                current = lines[index] if index < len(lines) else -1

    def _lines(self):
        """The line of each instruction. The jump at the condition of a
        comprehension is in the line of the jump back, as CPython joins them."""
        lines = [place[0] for place in self._places]
        if self._repeats:
            for pc in range(len(lines)):
                op = abs(self._ops[pc])
                if (op == JUMP_IF_FALSE or op == JUMP_IF_TRUE) and self._args[pc] in self._repeats:
                    lines[pc] = lines[self._args[pc]]
        return lines

    def _landing(self, pc):
        """Where a jump to ``pc`` leads in CPython, which has no instruction
        for the end of a try statement's body or a statement that does nothing."""
        ops = self._ops
        while (abs(ops[pc]) == POP_BLOCK and abs(ops[pc - 2]) != GET_ANEXT) or abs(ops[pc]) == NOP:
            pc += 1
        return pc

    def co_branches(self):
        """(instruction, the next one, the one it may lead to) of the branches."""
        for pc in range(len(self._ops)):
            op = abs(self._ops[pc])
            if op == JUMP_IF_FALSE or op == JUMP_IF_TRUE or op == FALSE_OR_POP or op == TRUE_OR_POP or (
                    op == JUMP_IF_NONE or op == FOR_ITER):
                next = 2 * self._landing(pc + 1) + 2
                target = 2 * self._landing(self._args[pc]) + 2
                if self._args[pc] in self._repeats:
                    yield 2 * pc + 2, target, next
                else:
                    yield 2 * pc + 2, next, target
            elif op == POP_BLOCK and pc > 1 and abs(self._ops[pc - 2]) == GET_ANEXT:
                yield 2 * pc + 2, 2 * pc + 4, 2 * self._args[pc - 3] + 4

    def __repr__(self):
        return ("<code object " + self._name + " at " + hex(id(self)) + ', file "'
                + self._filename + '", line ' + str(self._first) + ">")

    def __eq__(self, other):
        """Whether both do the same; the file is not compared, the places are."""
        if type(other) is not Code:
            return NotImplemented
        return self is other or (
            self._name == other._name and self._first == other._first
            and self._flags == other._flags and self._argcount == other._argcount
            and self._posonly == other._posonly and self._kwonly == other._kwonly
            and _unmarked(self) == _unmarked(other) and self._args == other._args
            and self._names == other._names and self._slot_names == other._slot_names
            and self._shown == other._shown and self._data == other._data
            and self._places == other._places and _same_constants(self._consts, other._consts))

    def __hash__(self):
        return hash((self._name, self._first, self._flags, self._argcount, len(self._ops),
                     tuple(self._names), tuple(self._slot_names)))

    def replace(self, **changes):
        for name in changes:
            value = changes[name]
            if name == "co_filename" or name == "co_name" or name == "co_qualname":
                if not isinstance(value, str):
                    raise _replaced(name, "str", value)
            elif name == "co_consts" or name == "co_names":
                if not isinstance(value, tuple):
                    raise _replaced(name, "tuple", value)
            elif name == "co_firstlineno" or name == "co_flags":
                import operator

                value = operator.index(value)
                if value < -2147483648 or value > 2147483647:
                    raise OverflowError("Python int too large to convert to C int")
                if value < 0:
                    raise ValueError(name + " must be a positive integer")
                changes[name] = value
            else:
                raise TypeError("replace() got an unexpected keyword argument '" + name + "'")
        code = _new_code(Code)
        code._name = changes.get("co_name", self._name)
        code._qualname = changes.get("co_qualname", self._qualname)
        code._filename = changes.get("co_filename", self._filename)
        code._first = changes.get("co_firstlineno", self._first)
        code._shift = self._shift + code._first - self._first
        code._flags = changes.get("co_flags", self._flags)
        code._consts = list(changes.get("co_consts", self._consts))
        code._names = list(changes.get("co_names", self._names))
        code._argcount = self._argcount
        code._posonly = self._posonly
        code._kwonly = self._kwonly
        code._parameters = self._parameters
        code._varnames = self._varnames
        code._cellvars = self._cellvars
        code._freevars = self._freevars
        # Monitoring marks instructions in place, even if both objects
        # were unmonitored when replace() was called.
        code._ops = self._ops.copy() if self._watch is None else _unmarked(self)
        code._args = self._args
        code._data = self._data
        code._places = self._places
        code._size = self._size
        code._cells = self._cells
        code._shown = self._shown
        code._slot_names = self._slot_names
        code._guarded = self._guarded
        code._comprehensions = self._comprehensions
        code._loops = self._loops
        code._repeats = self._repeats
        return code

    def __replace__(self, /, **changes):
        return self.replace(**changes)


def _unmarked(code):
    """The operations; those at which an event is wanted are negative."""
    return code._ops if code._watch is None else [abs(op) for op in code._ops]


def stored_names(code):
    """The module's names that a block stores, as dis._find_store_names()."""
    ops = _unmarked(code)
    for pc in range(len(ops)):
        if ops[pc] == STORE_NAME or ops[pc] == STORE_GLOBAL:
            yield code._names[code._args[pc]]


def imported_modules(code):
    """(name, level, names after ``import`` or None) of a block's imports, as
    dis._find_imports()."""
    ops = _unmarked(code)
    for pc in range(len(ops)):
        if ops[pc] == IMPORT or ops[pc] == LAZY_IMPORT:
            made = code._data[code._args[pc]]
            yield made[0], made[2], made[1]


def _replaced(name, expected, value):
    return TypeError("replace() argument '" + name + "' must be " + expected + ", not "
                     + ("None" if value is None else type(value).__name__))


def _same_constants(first, second):
    if len(first) != len(second):
        return False
    for index in range(len(first)):
        one = first[index]
        if type(one) is Code:
            if one != second[index]:
                return False
        elif _constant_key(one) != _constant_key(second[index]):
            return False
    return True


Code = code


def _new_code(cls):
    """Allocate the state that is fresh for every code object.

    Compiling, replacing and restoring each fill in the whole instruction
    stream and its tables. Only an empty Code() needs the default tables.
    """
    made = object.__new__(cls)
    made._shift = 0       # line adjustment from replace()
    made._version = 0     # -1 while _pcc_watch marks instructions
    made._watch = None
    made._definition = 0  # for _pcc_frames.described
    return made


# The fields of a code object that marshal writes as they are.
_STORED = (
    "_name", "_qualname", "_first", "_shift", "_flags", "_argcount", "_posonly", "_kwonly", "_parameters",
    "_names", "_varnames", "_cellvars", "_freevars", "_data", "_size", "_cells", "_shown", "_slot_names",
    "_guarded", "_comprehensions", "_loops", "_repeats",
)


def stored(code, filename=None):
    """The values that marshal writes for ``code``: its fields, its
    instructions and constants, those of the code objects inside, and its
    file unless that is ``filename``."""
    consts = []
    inside = []
    for value in code._consts:
        if type(value) is Code:
            inside.append((len(consts), stored(value, code._filename)))
            value = None
        consts.append(value)
    numbers = []
    line = 0
    for op, arg, place in zip(_unmarked(code), code._args, code._places):
        numbers.append(op)
        numbers.append(arg)
        if place[0] < 0:
            numbers.append(-1)
        else:
            step = place[0] - line
            numbers.append(step * 2 if step >= 0 else 1 - step * 2)
            line = place[0]
            numbers.append(place[1] - line)
            numbers.append(place[2])
            numbers.append(place[3])
    return (tuple([getattr(code, name) for name in _STORED]), _packed(numbers), tuple(consts), tuple(inside),
            None if code._filename == filename else code._filename)


def restored(values, filename=""):
    """The code object that ``stored`` made ``values`` of."""
    fields, instructions, consts, inside, own = values
    code = _new_code(Code)
    for name, value in zip(_STORED, fields, strict=True):
        setattr(code, name, value)
    code._filename = filename = filename if own is None else own
    code._consts = list(consts)
    for index, value in inside:
        code._consts[index] = restored(value, filename)
    numbers = _unpacked(instructions)
    ops = code._ops = []
    args = code._args = []
    places = code._places = []
    line = 0
    at = 0
    while at < len(numbers):
        ops.append(numbers[at])
        args.append(numbers[at + 1])
        step = numbers[at + 2]
        if step < 0:
            places.append((-1, -1, -1, -1))
            at += 3
            continue
        line += (1 - step) // 2 if step & 1 else step // 2
        places.append((line, line + numbers[at + 3], numbers[at + 4], numbers[at + 5]))
        at += 6
    return code


def _packed(numbers):
    """The numbers in groups of seven bits, the lowest group first. All of a
    number's bytes but the last have the highest bit set. The numbers begin
    at -1, so each is stored as one more."""
    data = bytearray()
    for number in numbers:
        number += 1
        if number < 0:
            raise ValueError("unmarshallable object")
        while number > 127:
            data.append(number & 127 | 128)
            number >>= 7
        data.append(number)
    return bytes(data)


def _unpacked(data):
    numbers = []
    number = 0
    shift = 0
    for byte in data:
        if byte > 127:
            number |= (byte & 127) << shift
            shift += 7
        else:
            numbers.append((number | byte << shift) - 1)
            number = shift = 0
    return numbers


class _Label:
    def __init__(self):
        self.position = -1
        self.uses = []


def _constant_key(value):
    """What tells constants apart: 1, 1.0 and True are equal, 0.0 and -0.0 too."""
    kind = type(value)
    if kind is str or kind is int or kind is bytes or kind is bool or value is None or value is Ellipsis:
        return kind, value
    if kind is tuple:
        return kind, tuple([_constant_key(item) for item in value])
    if kind is frozenset:
        return kind, frozenset([_constant_key(item) for item in value])
    if kind is slice:
        return kind, _constant_key((value.start, value.stop, value.step))
    if kind is float or kind is complex:
        return kind, repr(value)
    return kind, id(value)


def clean_docstring(text):
    """Remove the indentation that all lines but the first share."""
    text = text.expandtabs(8)
    lines = text.split("\n")
    margin = -1
    for line in lines[1:]:
        stripped = line.lstrip(" ")
        if stripped and (margin < 0 or len(line) - len(stripped) < margin):
            margin = len(line) - len(stripped)
    first = lines[0].lstrip(" ")
    if margin <= 0:
        return "\n".join([first] + lines[1:])
    return "\n".join([first] + [line[margin:] for line in lines[1:]])


class _Unit:
    """The code of one block while it is made."""

    def __init__(self, block, name, parent, first):
        self.block = block
        self.name = name
        self.parent = parent
        self.first = first
        self.qualname = name
        self.ops = []
        self.args = []
        self.nodes = []
        self.pending = None         # a statement without an instruction yet
        self.targets = {}           # position -> the instructions that go there
        self.consts = []
        self.const_places = {}
        self.names = []
        self.name_places = {}
        self.slots = {}             # name -> the slot of a variable or cell
        self.slot_names = []
        self.varnames = []
        self.cellvars = []
        self.freevars = []
        self.cells = []
        self.guarded = False
        self.left = []              # blocks that a return leaves
        self.inlined = []           # comprehensions whose code goes in here
        self.comprehensions = []    # the instructions of each
        self.loops = []             # see _loops
        self.repeats = []           # see _repeats
        self.annotations = []       # (statement, number or -1)
        self.numbered = 0
        self.conditions = 0
        self.static = set()         # attributes that a class assigns on self
        self.argument_counts = (0, 0, 0)


class _Compiler:
    def __init__(self, blocks, filename, flags, optimize, fail, warn):
        self.blocks = blocks
        self.filename = filename
        self.flags = flags
        self.optimize = optimize
        self.fail = fail
        self.show_warning = warn
        self.quiet = 0
        self.interactive = False
        self.unit = None
        self.module = None          # its block

    def warn(self, text, node):
        if not self.quiet:
            self.show_warning(text, node)

    # -- units -------------------------------------------------------------------

    def enter(self, key, name, first):
        block = self.blocks[key]
        parent = self.unit
        unit = _Unit(block, name, parent, first)
        if parent is not None:
            unit.qualname = _qualified(parent, block, name)
        self.unit = unit
        for parameter in block.parameters:
            unit.slots[parameter] = self.slot(parameter)
            unit.varnames.append(parameter)
        names = block.names
        if block.is_function():
            for known in names:
                if names[known] == CELL_NAME:
                    unit.cellvars.append(known)
        elif block.kind == "class":
            if block.needs_class_cell:
                unit.cellvars.append("__class__")
            if block.needs_class_dict:
                unit.cellvars.append("__classdict__")
            if block.conditional_annotations:
                unit.cellvars.append("__conditional_annotations__")
        unit.cellvars.sort()
        for known in unit.cellvars:
            if known not in unit.slots:
                unit.slots[known] = self.slot(known)
            unit.cells.append(unit.slots[known])
        for known in names:
            if names[known] == FREE_NAME or (
                    names[known] != CELL_NAME and block.symbols.get(known, 0) & FREE_IN_CLASS):
                unit.freevars.append(known)
        unit.freevars.sort()
        return unit

    def leave(self):
        """End the present unit and return its code."""
        unit = self.unit
        block = unit.block
        args = unit.args
        ops = unit.ops
        nodes = unit.nodes
        size = len(unit.slot_names)
        data = []
        places = []
        if unit.pending is not None:
            self.settle(None)
        targets = unit.targets
        last = None
        place = (unit.first, unit.first, 0, 0)
        start = (0, 1, 0, 0) if block.kind == "module" else place
        for index in range(len(ops)):
            op = ops[index]
            if type(args[index]) is not int:
                data.append(args[index])
                args[index] = len(data) - 1
            elif (op == LOAD_DEREF or op == STORE_DEREF or op == LOAD_CELL or op == DELETE_DEREF
                    or op == LOAD_CLASS_DEREF) and args[index] < 0:
                # A free variable, see cell_slot.
                args[index] = size - 1 - args[index]
            node = nodes[index]
            if node is NOWHERE:
                last = node
                if index in targets:
                    place = _source_place(ops, places, targets[index], index)
                elif not index:
                    place = start
            elif node is not last and node is not None:
                last = node
                place = (node.lineno, node.end_lineno, node.col_offset, node.end_col_offset)
            places.append(place)
        shown = []
        for name in unit.varnames:
            if name in unit.slots and name not in unit.cellvars:
                shown.append((name, unit.slots[name], False))
        for name in unit.cellvars:
            shown.append((name, unit.slots[name], True))
        for name in unit.freevars:
            shown.append((name, len(unit.slot_names), True))
            unit.slot_names.append(name)
        code = _new_code(Code)
        code._name = unit.name
        code._qualname = unit.qualname
        code._filename = self.filename
        code._first = unit.first
        code._argcount, code._posonly, code._kwonly = unit.argument_counts
        # A function of type parameters has names for defaults it may not get.
        code._parameters = unit.argument_counts[0] if block.kind == "parameters" else len(block.parameters)
        code._consts = unit.consts
        code._names = unit.names
        code._varnames = tuple(unit.varnames)
        code._cellvars = tuple(unit.cellvars)
        code._freevars = tuple(unit.freevars)
        code._ops = ops
        code._args = args
        code._data = data
        code._places = places
        code._size = len(unit.slot_names)
        code._cells = tuple(unit.cells)
        code._shown = tuple(shown)
        code._slot_names = unit.slot_names
        code._guarded = unit.guarded
        code._comprehensions = tuple(unit.comprehensions)
        code._loops = tuple(unit.loops)
        code._repeats = tuple(unit.repeats)
        flags = self.flags & _COMPILER_FLAGS
        if block.is_function():
            flags |= _OPTIMIZED | _NEW_LOCALS
            if block.nested:
                flags |= _NESTED
            if block.varargs:
                flags |= _VARARGS
            if block.varkeywords:
                flags |= _VARKEYWORDS
            if block.has_docstring:
                flags |= _HAS_DOCSTRING
            if block.kind == "function" and block.parent.kind == "class":
                flags |= _METHOD
        if block.generator and block.coroutine:
            flags |= _ASYNC_GENERATOR
        elif block.generator:
            flags |= _GENERATOR
        elif block.coroutine:
            flags |= _COROUTINE
        code._flags = flags
        self.unit = unit.parent
        return code

    def slot(self, name=""):
        """A new slot in the frame."""
        names = self.unit.slot_names
        names.append(name)
        return len(names) - 1

    # -- instructions ------------------------------------------------------------

    def emit(self, op, arg, node):
        unit = self.unit
        if unit.pending is not None:
            node = self.settle(node)
        unit.ops.append(op)
        unit.args.append(arg)
        unit.nodes.append(node)

    def nothing(self, node):
        """A statement that needs no instruction, but has a line to show."""
        unit = self.unit
        if unit.pending is not None:
            self.settle(node)
        nodes = unit.nodes
        if not nodes or len(nodes) in unit.targets or nodes[-1] is None or nodes[-1].lineno != node.lineno:
            unit.pending = node

    def settle(self, node):
        """Give the place of the pending statement to the next instruction, or
        an instruction to the statement if that has another line."""
        unit = self.unit
        pending = unit.pending
        unit.pending = None
        if node is NOWHERE:
            return pending
        if node is None or node.lineno != pending.lineno:
            # At the start two, as dis skips what CPython has after RESUME.
            for _ in range(1 if unit.ops else 2):
                unit.ops.append(NOP)
                unit.args.append(0)
                unit.nodes.append(pending)
        return node

    def constant(self, value, node):
        self.emit(LOAD_CONST, self.constant_place(value), node)

    def constant_place(self, value):
        unit = self.unit
        key = _constant_key(value)
        place = unit.const_places.get(key, -1)
        if place < 0:
            place = len(unit.consts)
            unit.const_places[key] = place
            unit.consts.append(value)
        return place

    def name_place(self, name):
        unit = self.unit
        place = unit.name_places.get(name, -1)
        if place < 0:
            place = len(unit.names)
            unit.name_places[name] = place
            unit.names.append(name)
        return place

    def named(self, op, name, node):
        self.emit(op, self.name_place(name), node)

    def jump(self, op, label, node):
        unit = self.unit
        if unit.pending is not None:
            node = self.settle(node)
        if label.position < 0:
            label.uses.append(len(unit.ops))
        else:
            unit.targets[label.position].append(len(unit.ops))
        self.emit(op, label.position, node)

    def mark(self, label):
        unit = self.unit
        if unit.pending is not None:
            self.settle(None)
        label.position = len(unit.ops)
        for index in label.uses:
            unit.args[index] = label.position
        known = unit.targets.get(label.position)
        if known is None:
            unit.targets[label.position] = label.uses
        else:
            known.extend(label.uses)

    def setup(self, label, node, op=SETUP):
        self.unit.guarded = True
        self.jump(op, label, node)

    def push(self, kind, first, second, node):
        """Enter a block that return, break and continue can leave."""
        left = self.unit.left
        depth = 0
        for block in left:
            depth += 2 if block[0] == _CLEANUP else 1
        if depth >= _MOST_BLOCKS:
            self.fail("too many statically nested blocks", node)
        left.append((kind, first, second, node))

    # -- names -------------------------------------------------------------------

    def load(self, name, node):
        self.variable(name, node, 0)

    def store(self, name, node):
        self.variable(name, node, 1)

    def delete(self, name, node):
        self.variable(name, node, 2)

    def variable(self, name, node, use):
        """Load, store or delete (``use`` 0, 1, 2) the variable ``name``."""
        unit = self.unit
        block = unit.block
        name = block.mangle(name)
        if unit.inlined:
            for _, slots in reversed(unit.inlined):
                found = slots.get(name)
                if found is not None:
                    slot, is_cell = found
                    self.emit((LOAD_DEREF if is_cell else LOAD_FAST) if use == 0 else
                              (STORE_DEREF if is_cell else STORE_FAST), slot, node)
                    return
            where = unit.inlined[-1][0].names.get(name, UNBOUND_NAME)
            if where == FREE_NAME:
                if block.kind == "class":
                    # The class's own names are not visible here.
                    self.emit(LOAD_DEREF if use == 0 else STORE_DEREF, self.cell_slot(name), node)
                    return
            elif where == GLOBAL_NAME or block.kind != "module":
                self.named(LOAD_GLOBAL if use == 0 else STORE_GLOBAL, name, node)
                return
        where = block.names.get(name, UNBOUND_NAME)
        if where == LOCAL_NAME and block.is_function():
            slot = unit.slots.get(name, -1)
            if slot < 0:
                slot = unit.slots[name] = self.slot(name)
                if name not in unit.varnames:
                    unit.varnames.append(name)
            self.emit(LOAD_FAST if use == 0 else STORE_FAST if use == 1 else DELETE_FAST, slot, node)
        elif where == FREE_NAME or where == CELL_NAME:
            slot = self.cell_slot(name)
            if use == 0 and block.kind == "class":
                self.emit(LOAD_LOCALS, 0, node)
                self.emit(LOAD_CLASS_DEREF, slot, node)
            elif use == 0 and block.sees_class and name != "__classdict__":
                self.emit(LOAD_DEREF, self.cell_slot("__classdict__"), node)
                self.emit(LOAD_CLASS_DEREF, slot, node)
            else:
                self.emit(LOAD_DEREF if use == 0 else STORE_DEREF if use == 1 else DELETE_DEREF,
                          slot, node)
        elif where == GLOBAL_NAME or block.is_function():
            if use == 0 and block.sees_class and where != GLOBAL_NAME:
                self.emit(LOAD_DEREF, self.cell_slot("__classdict__"), node)
                self.named(LOAD_CLASS_GLOBAL, name, node)
            else:
                self.named(LOAD_GLOBAL if use == 0 else STORE_GLOBAL if use == 1 else DELETE_GLOBAL,
                           name, node)
        else:
            self.named(LOAD_NAME if use == 0 else STORE_NAME if use == 1 else DELETE_NAME, name, node)

    def cell_slot(self, name):
        """The slot of a cell. A free variable counts from -1 down until the
        number of the other slots is known."""
        unit = self.unit
        for _, slots in reversed(unit.inlined):
            if name in slots:
                return slots[name][0]
        if name in unit.slots:
            return unit.slots[name]
        return -1 - unit.freevars.index(name)

    # -- functions ---------------------------------------------------------------

    def function(self, code, node, flags=0):
        """Make a function of ``code``. The stack has what ``flags`` names:
        1 defaults, 2 defaults of keywords, 4 the function of annotations."""
        for name in code._freevars:
            self.emit(LOAD_CELL, self.cell_slot(name), node)
        self.emit(MAKE_FUNCTION, (self.constant_place(code), flags, len(code._freevars)), node)

    def defaults(self, arguments, node):
        flags = 0
        if arguments.defaults:
            self.tuple(arguments.defaults, node)
            flags = 1
        count = 0
        for index in range(len(arguments.kwonlyargs)):
            value = arguments.kw_defaults[index]
            if value is not None:
                self.constant(self.unit.block.mangle(arguments.kwonlyargs[index].arg), node)
                self.expression(value)
                count += 1
        if count:
            self.emit(BUILD_DICT, count, node)
            flags |= 2
        return flags

    def count_arguments(self, arguments):
        self.unit.argument_counts = (
            len(arguments.posonlyargs) + len(arguments.args), len(arguments.posonlyargs),
            len(arguments.kwonlyargs))

    def definition(self, node):
        self.expressions(node.decorator_list)
        first = node.decorator_list[0].lineno if node.decorator_list else node.lineno
        arguments = node.args
        flags = self.defaults(arguments, node)
        passed = 0
        if node.type_params:
            passed = (flags & 1) + (flags >> 1)
            self.enter(("parameters", id(node)), "<generic parameters of " + node.name + ">", first)
            self.unit.argument_counts = (passed, 0, 0)
            self.type_parameters(node.type_params)
            for index in range(passed):
                self.emit(LOAD_FAST, index, node)
        if self.blocks[id(arguments)].has_annotations:
            self.function_annotations(node, arguments)
            flags |= 4
        self.enter(id(node), node.name, first)
        self.count_arguments(arguments)
        body = node.body
        if self.unit.block.has_docstring:
            self.constant_place(clean_docstring(docstring(body)))
            body = body[1:]
        self.statements(body)
        self.constant(None, NOWHERE)
        self.emit(RETURN, 0, NOWHERE)
        self.function(self.leave(), node, flags)
        if node.type_params:
            self.emit(SET_TYPE_PARAMETERS, 0, node)
            self.emit(RETURN, 0, node)
            self.function(self.leave(), node)
            if passed == 2:
                self.emit(ROT_THREE, 0, node)
            elif passed:
                self.emit(SWAP, 0, node)
            self.emit(CALL, passed, node)
        self.decorate(node)

    def decorate(self, node):
        for decorator in reversed(node.decorator_list):
            self.emit(CALL, 1, decorator)
        self.store(node.name, node)

    def function_annotations(self, node, arguments):
        self.enter(id(arguments), "__annotate__", node.lineno)
        self.begin_annotations(node)
        count = 0
        found = arguments.posonlyargs + arguments.args
        if arguments.vararg is not None:
            found.append(arguments.vararg)
        found.extend(arguments.kwonlyargs)
        if arguments.kwarg is not None:
            found.append(arguments.kwarg)
        for argument in found:
            annotation = argument.annotation
            if annotation is None:
                continue
            self.constant(self.unit.block.mangle(argument.arg), node)
            self.annotation(annotation)
            count += 1
        if node.returns is not None:
            self.constant("return", node)
            self.annotation(node.returns)
            count += 1
        self.emit(BUILD_DICT, count, node)
        self.end_annotations(node, 0)

    def lambda_expression(self, node):
        flags = self.defaults(node.args, node)
        self.enter(id(node), "<lambda>", node.lineno)
        self.count_arguments(node.args)
        self.expression(node.body)
        self.emit(RETURN, 0, node.body)
        self.function(self.leave(), node, flags)

    def annotation(self, node):
        if self.flags & FUTURE_ANNOTATIONS:
            from _pcc_annotation_text import annotation_text

            self.constant(annotation_text(node), node)
        elif type(node) is ast.Starred:
            self.expression(node.value)
            self.emit(UNPACK, 1, node)
        else:
            self.expression(node)

    def begin_annotations(self, node):
        self.unit.argument_counts = (1, 1, 0)
        with_values = _Label()
        self.emit(FAKE_GLOBALS, 0, node)
        self.jump(JUMP_IF_FALSE, with_values, node)
        self.emit(LOAD_FAST, 0, node)
        self.emit(RETURN, 0, node)
        self.mark(with_values)

    def end_annotations(self, node, flags):
        self.emit(RETURN, 0, node)
        code = self.leave()
        code._varnames = ("format",) + code._varnames[1:]
        self.function(code, node, flags)

    def variable_annotations(self, node):
        """Make the function of the annotations of a module or class."""
        unit = self.unit
        is_class = unit.block.kind == "class"
        inner = self.enter(("annotations", id(unit.block)), "__annotate__", node.lineno)
        if is_class and unit.numbered and "__conditional_annotations__" not in inner.freevars:
            inner.freevars.append("__conditional_annotations__")
            inner.freevars.sort()
        self.begin_annotations(node)
        self.emit(BUILD_DICT, 0, node)
        for statement, number in unit.annotations:
            skip = _Label()
            if number >= 0:
                self.constant(number, statement)
                if is_class:
                    self.emit(LOAD_DEREF, self.cell_slot("__conditional_annotations__"), statement)
                else:
                    self.named(LOAD_GLOBAL, "__conditional_annotations__", statement)
                self.emit(COMPARE, 6, statement)
                self.jump(JUMP_IF_FALSE, skip, statement)
            self.constant(unit.block.mangle(statement.target.id), statement)
            self.expression(statement.annotation)
            self.emit(MAP_ADD, 0, node)
            self.mark(skip)
        self.end_annotations(node, 0)

    def type_expression(self, node, name, key, starred=False):
        """A function of a bound, a default or an alias, called when it is
        asked for."""
        self.constant((1,), node)
        self.enter(key, name, node.lineno)
        self.begin_annotations(node)
        if type(node) is ast.Starred and starred:
            self.expression(node.value)
            self.emit(UNPACK, 1, node)
        else:
            self.expression(node)
        self.end_annotations(node, 1)

    def type_parameters(self, nodes):
        seen_default = False
        for node in nodes:
            kind = type(node)
            self.constant(node.name, node)
            bound = node.bound if kind is ast.TypeVar else None
            if bound is not None:
                self.type_expression(bound, node.name, ("bound", id(node)))
            if node.default_value is not None:
                seen_default = True
                self.type_expression(node.default_value, node.name, ("default", id(node)),
                                     kind is ast.TypeVarTuple)
            elif seen_default:
                self.fail("non-default type parameter '" + node.name
                          + "' follows default type parameter", node)
            self.emit(MAKE_TYPE_PARAMETER, (
                0 if kind is ast.TypeVar else 1 if kind is ast.TypeVarTuple else 2,
                0 if bound is None else 2 if type(bound) is ast.Tuple else 1,
                node.default_value is not None), node)
            self.emit(DUP, 0, node)
            self.store(node.name, node)
        self.emit(BUILD_TUPLE, len(nodes), nodes[0])

    def type_alias(self, node):
        name = node.name.id
        if node.type_params:
            self.enter(("parameters", id(node)), "<generic parameters of " + name + ">", node.lineno)
            self.constant(name, node)
            self.type_parameters(node.type_params)
        else:
            self.constant(name, node)
            self.constant(None, node)
        self.type_expression(node.value, name, ("alias", id(node)))
        self.emit(MAKE_TYPE_ALIAS, 0, node)
        if node.type_params:
            self.emit(RETURN, 0, node)
            self.function(self.leave(), node)
            self.emit(CALL, 0, node)
        self.store(name, node)

    def class_definition(self, node):
        self.expressions(node.decorator_list)
        first = node.decorator_list[0].lineno if node.decorator_list else node.lineno
        if node.type_params:
            self.enter(("parameters", id(node)), "<generic parameters of " + node.name + ">", first)
            self.type_parameters(node.type_params)
            self.store(".type_params", node)
        code = self.class_body(node, first)
        for name in code._freevars:
            self.emit(LOAD_CELL, self.cell_slot(name), node)
        self.emit(BUILD_TUPLE, len(code._freevars), node)
        if node.type_params:
            self.load(".type_params", node)
            self.emit(GENERIC_BASE, 0, node)
            self.store(".generic_base", node)
        self.unpacked(node.bases, node)
        if node.type_params:
            self.load(".generic_base", node)
            self.emit(LIST_APPEND, 0, node)
        self.unpacked_keywords(node.keywords, node)
        self.emit(BUILD_CLASS, (self.constant_place(code), node.name), node)
        if node.type_params:
            self.emit(RETURN, 0, node)
            self.function(self.leave(), node)
            self.emit(CALL, 0, node)
        self.decorate(node)

    def class_body(self, definition, first):
        unit = self.enter(id(definition), definition.name, first)
        block = unit.block
        node = _Spot(first, first, 0, 0)
        self.load("__name__", node)
        self.store("__module__", node)
        self.constant(unit.qualname, node)
        self.store("__qualname__", node)
        self.constant(first, node)
        self.store("__firstlineno__", node)
        if definition.type_params:
            self.load(".type_params", node)
            self.store("__type_params__", node)
        if block.needs_class_dict:
            self.emit(LOAD_LOCALS, 0, node)
            self.emit(STORE_DEREF, unit.slots["__classdict__"], node)
        if block.conditional_annotations:
            self.emit(BUILD_SET, 0, node)
            self.emit(STORE_DEREF, unit.slots["__conditional_annotations__"], node)
        self.body(definition.body, node)
        self.constant(tuple(sorted(unit.static)), NOWHERE)
        self.store("__static_attributes__", NOWHERE)
        # The result is the cells that the new class fills.
        for name in ("__class__", "__classdict__"):
            if name in unit.cellvars:
                self.emit(LOAD_CELL, unit.slots[name], NOWHERE)
            else:
                self.constant(None, NOWHERE)
        self.emit(BUILD_TUPLE, 2, NOWHERE)
        self.emit(RETURN, 1, NOWHERE)
        return self.leave()

    # -- statements --------------------------------------------------------------

    def body(self, body, node):
        """The statements of a module or class with a docstring and annotations."""
        unit = self.unit
        is_class = unit.block.kind == "class"
        reserved = -1
        if self.flags & FUTURE_ANNOTATIONS:
            if unit.block.has_annotations:
                self.emit(SETUP_ANNOTATIONS, 0, node)
        elif unit.block.annotations is not None and not is_class:
            # A module has its __annotate__ from the start.
            reserved = len(unit.ops)
            self.emit(JUMP, reserved + 2, node)
            self.named(STORE_NAME, "__annotate__", node)
        if unit.block.has_docstring:
            self.constant(clean_docstring(body[0].value.value), body[0].value)
            self.store("__doc__", NOWHERE)
            body = body[1:]
        self.statements(body)
        if unit.annotations:
            self.variable_annotations(node)
            if is_class:
                self.store("__annotate_func__", node)
            else:
                unit.ops[reserved] = unit.ops.pop()
                unit.args[reserved] = unit.args.pop()
                unit.nodes.pop()

    def statements(self, body):
        for node in body:
            self.statement(node)

    def conditional(self, body):
        self.unit.conditions += 1
        self.statements(body)
        self.unit.conditions -= 1

    def statement(self, node):
        kind = type(node)
        if kind is ast.Expr:
            value = node.value
            if self.interactive and self.unit.parent is None:
                self.expression(value)
                self.emit(PRINT, 0, node)
            elif type(value) is not ast.Constant:
                self.expression(value)
                self.emit(POP, 0, NOWHERE)
            else:
                self.nothing(node)
        elif kind is ast.Assign:
            last = len(node.targets) - 1
            if not last and self.exchange(node.value, node.targets[0]):
                return
            self.expression(node.value)
            for index in range(last + 1):
                if index < last:
                    self.emit(DUP, 0, node)
                self.target(node.targets[index])
        elif kind is ast.If:
            self.if_statement(node)
        elif kind is ast.Return:
            self.return_statement(node)
        elif kind is ast.For:
            self.for_statement(node)
        elif kind is ast.While:
            self.while_statement(node)
        elif kind is ast.AugAssign:
            self.augmented(node)
        elif kind is ast.FunctionDef or kind is ast.AsyncFunctionDef:
            self.definition(node)
        elif kind is ast.ClassDef:
            self.class_definition(node)
        elif kind is ast.Pass:
            self.nothing(node)
        elif kind is ast.Global or kind is ast.Nonlocal:
            pass
        elif kind is ast.Try or kind is ast.TryStar:
            self.unit.conditions += 1
            if node.finalbody:
                self.finally_statement(node)
            else:
                self.try_statement(node)
            self.unit.conditions -= 1
        elif kind is ast.With or kind is ast.AsyncWith:
            self.unit.conditions += 1
            self.with_statement(node, 0, kind is ast.AsyncWith)
            self.unit.conditions -= 1
        elif kind is ast.Raise:
            count = 0
            if node.exc is not None:
                self.expression(node.exc)
                count = 1
                if node.cause is not None:
                    self.expression(node.cause)
                    count = 2
            self.emit(RAISE, count, node)
        elif kind is ast.Import:
            self.import_statement(node)
        elif kind is ast.ImportFrom:
            self.import_from(node)
        elif kind is ast.Break or kind is ast.Continue:
            self.leave_loop(node, kind is ast.Break)
        elif kind is ast.Delete:
            for target in node.targets:
                self.remove(target)
        elif kind is ast.Assert:
            self.assertion(node)
        elif kind is ast.AnnAssign:
            self.annotated(node)
        elif kind is ast.Match:
            self.unit.conditions += 1
            self.match_statement(node)
            self.unit.conditions -= 1
        elif kind is ast.TypeAlias:
            self.type_alias(node)
        elif kind is ast.AsyncFor:
            self.async_for(node)
        else:
            raise SystemError("unknown statement " + kind.__name__)

    def if_statement(self, node):
        """An If with all of its ``elif`` clauses."""
        end = _Label()
        outer = self.unit.conditions
        while True:
            orelse = _Label()
            self.jump_if(node.test, orelse, False)
            self.conditional(node.body)
            if node.orelse:
                self.jump(JUMP, end, NOWHERE)
            self.mark(orelse)
            if len(node.orelse) != 1 or type(node.orelse[0]) is not ast.If:
                break
            node = node.orelse[0]
            self.unit.conditions += 1
        self.conditional(node.orelse)
        self.unit.conditions = outer
        self.mark(end)

    def for_statement(self, node):
        start = _Label()
        done = _Label()
        end = _Label()
        self.push(_LOOP, start, end, node)
        self.unchanged(node.iter)
        self.emit(GET_ITER, 0, node.iter)
        self.mark(start)
        self.jump(FOR_ITER, done, node.iter)
        self.target(node.target)
        self.conditional(node.body)
        self.jump(JUMP, start, NOWHERE)
        self.unit.left.pop()
        self.mark(done)
        self.conditional(node.orelse)
        self.mark(end)

    def async_for(self, node):
        start = _Label()
        failed = _Label()
        end = _Label()
        self.push(_LOOP, start, end, node)
        self.expression(node.iter)
        self.emit(GET_AITER, 0, node.iter)
        self.mark(start)
        self.setup(failed, node)
        self.emit(GET_ANEXT, 0, node)
        self.emit(AWAIT, 0, node)
        self.emit(POP_BLOCK, 0, node)
        self.target(node.target)
        self.conditional(node.body)
        self.jump(JUMP, start, NOWHERE)
        self.unit.left.pop()
        self.mark(failed)
        self.emit(END_ASYNC_FOR, 0, node.iter)
        self.conditional(node.orelse)
        self.mark(end)

    def while_statement(self, node):
        start = _Label()
        done = _Label()
        end = _Label()
        self.mark(start)
        self.push(_WHILE, start, end, node)
        self.jump_if(node.test, done, False)
        self.conditional(node.body)
        self.jump(JUMP, start, NOWHERE)
        self.unit.left.pop()
        self.mark(done)
        self.conditional(node.orelse)
        self.mark(end)

    def unwind(self, node, has_value, to_loop):
        """Leave the blocks around a statement, up to a loop that is returned
        with the place of what follows."""
        left = self.unit.left
        saved = []
        found = None
        while left:
            block = left.pop()
            saved.append(block)
            kind = block[0]
            if kind == _GROUP:
                self.fail("'break', 'continue' and 'return' cannot appear in an except* block", node)
            if to_loop and (kind == _LOOP or kind == _WHILE):
                found = block
                break
            if kind == _LOOP or kind == _VALUE:
                self.drop_below(has_value, node)
            elif kind == _TRY:
                self.emit(POP_BLOCK, 0, node)
            elif kind == _FINALLY:
                self.emit(POP_BLOCK, 0, node)
                if has_value:
                    self.push(_VALUE, None, None, node)
                self.statements(block[1])
                if has_value:
                    left.pop()
                node = NOWHERE
            elif kind == _HANDLER:
                self.drop_below(has_value, node)
                self.emit(END_HANDLER, 0, node)
            elif kind == _CLEANUP:
                if block[1] is not None:
                    self.emit(POP_BLOCK, 0, node)
                self.emit(END_HANDLER, 0, node)
                self.forget(block[1], node)
            elif kind == _WITH or kind == _ASYNC_WITH:
                context = block[3]
                self.emit(POP_BLOCK, 0, context)
                if has_value:
                    self.emit(SWAP, 0, context)
                self.exit_context(context, kind == _ASYNC_WITH)
                node = NOWHERE
        left.extend(reversed(saved))
        return found, node

    def drop_below(self, has_value, node):
        if has_value:
            self.emit(SWAP, 0, node)
        self.emit(POP, 0, node)

    def forget(self, name, node):
        """Unbind the name of an error at the end of its handler."""
        if name is not None:
            self.constant(None, node)
            self.store(name, node)
            self.delete(name, node)

    def return_statement(self, node):
        block = self.unit.block
        if not block.is_function():
            self.fail("'return' outside function", node)
        value = node.value
        if value is not None and block.coroutine and block.generator:
            self.fail("'return' with value in async generator", node)
        if value is not None and type(value) is not ast.Constant:
            self.expression(value)
            if value.lineno != node.lineno:
                self.nothing(node)
            _, place = self.unwind(node, True, False)
        else:
            place = node
            if value is not None:
                self.nothing(value)
                if value.lineno == node.lineno:
                    place = value
            if place is node:
                self.nothing(node)
            _, place = self.unwind(place, False, False)
            self.constant(None if value is None else value.value, place)
        self.emit(RETURN, 0, place)

    def leave_loop(self, node, is_break):
        self.nothing(node)
        loop, place = self.unwind(node, False, True)
        if loop is None:
            self.fail("'break' outside loop" if is_break else "'continue' not properly in loop", node)
        if not is_break:
            self.jump(JUMP, loop[1], place)
            return
        if loop[0] == _LOOP:
            self.emit(POP, 0, place)
        self.jump(JUMP, loop[2], place)

    def try_statement(self, node):
        failed = _Label()
        end = _Label()
        self.setup(failed, node)
        self.push(_TRY, None, None, node)
        self.statements(node.body)
        self.unit.left.pop()
        self.emit(POP_BLOCK, 0, NOWHERE)
        self.statements(node.orelse)
        self.jump(JUMP, end, NOWHERE)
        self.mark(failed)
        if type(node) is ast.TryStar:
            self.group_handlers(node)
        else:
            self.handlers(node, end)
        self.mark(end)

    def handlers(self, node, end):
        count = len(node.handlers)
        for index in range(count):
            handler = node.handlers[index]
            name = handler.name
            following = _Label()
            if handler.type is not None:
                self.expression(handler.type)
                self.emit(MATCH_ERROR, 0, handler)
                self.jump(JUMP_IF_FALSE, following, handler)
            elif index < count - 1:
                self.fail("default 'except:' must be last", handler)
            if name is None:
                self.emit(POP, 0, handler)
                self.push(_CLEANUP, None, None, handler)
                self.statements(handler.body)
                self.unit.left.pop()
                self.emit(END_HANDLER, 0, NOWHERE)
                self.jump(JUMP, end, NOWHERE)
            else:
                cleanup = _Label()
                self.store(name, handler)
                self.setup(cleanup, handler)
                self.push(_CLEANUP, name, None, handler)
                self.statements(handler.body)
                self.unit.left.pop()
                self.emit(POP_BLOCK, 0, NOWHERE)
                self.emit(END_HANDLER, 0, NOWHERE)
                self.forget(name, NOWHERE)
                self.jump(JUMP, end, NOWHERE)
                self.mark(cleanup)
                self.forget(name, NOWHERE)
                self.emit(RERAISE, 1, NOWHERE)
            self.mark(following)
        self.emit(RERAISE, 0, NOWHERE)

    def finally_statement(self, node):
        failed = _Label()
        end = _Label()
        self.setup(failed, node)
        self.push(_FINALLY, node.finalbody, None, node)
        if node.handlers:
            self.try_statement(node)
        else:
            self.statements(node.body)
        self.unit.left.pop()
        self.emit(POP_BLOCK, 0, NOWHERE)
        self.statements(node.finalbody)
        self.jump(JUMP, end, NOWHERE)
        self.mark(failed)
        self.push(_HANDLER, None, None, node)
        self.quiet += 1
        self.statements(node.finalbody)
        self.quiet -= 1
        self.unit.left.pop()
        self.emit(RERAISE, 0, NOWHERE)
        self.mark(end)

    def group_handlers(self, node):
        """The ``except*`` clauses of ``node``, with the error on the stack."""
        original = self.slot()
        raised = self.slot()            # the list of what the clauses raise
        rest = self.slot()              # what is not handled yet
        first = node.handlers[0]
        self.emit(DUP, 0, first)
        self.emit(STORE_FAST, original, first)
        self.emit(STORE_FAST, rest, first)
        self.emit(BUILD_LIST, 0, first)
        self.emit(STORE_FAST, raised, first)
        self.push(_GROUP, None, None, node)
        for handler in node.handlers:
            following = _Label()
            unmatched = _Label()
            cleanup = _Label()
            self.emit(LOAD_FAST, rest, handler)
            self.expression(handler.type)
            self.emit(MATCH_GROUP, 0, handler)          # the rest and the matched part
            self.emit(SWAP, 0, handler)
            self.emit(STORE_FAST, rest, handler)
            self.emit(DUP, 0, handler)
            self.jump(JUMP_IF_NONE, unmatched, handler)
            if handler.name is None:
                self.emit(POP, 0, handler)
            else:
                self.store(handler.name, handler)
            self.setup(cleanup, handler)
            self.push(_CLEANUP, handler.name, None, handler)
            self.statements(handler.body)
            self.unit.left.pop()
            self.emit(POP_BLOCK, 0, NOWHERE)
            self.forget(handler.name, NOWHERE)
            self.jump(JUMP, following, NOWHERE)
            self.mark(cleanup)
            self.forget(handler.name, NOWHERE)
            self.emit(LOAD_FAST, raised, NOWHERE)
            self.emit(SWAP, 0, NOWHERE)
            self.emit(LIST_APPEND, 0, NOWHERE)
            self.emit(POP, 0, NOWHERE)
            self.emit(END_HANDLER, 0, NOWHERE)
            self.jump(JUMP, following, NOWHERE)
            self.mark(unmatched)
            self.emit(POP, 0, handler)
            self.mark(following)
        self.unit.left.pop()
        for slot in (original, raised, rest):
            self.emit(LOAD_FAST, slot, NOWHERE)
        self.emit(COLLECT_GROUP, 0, NOWHERE)
        self.emit(CLEAR_FAST, (original, raised, rest), NOWHERE)
        finished = _Label()
        self.emit(DUP, 0, NOWHERE)
        self.jump(JUMP_IF_NONE, finished, NOWHERE)
        self.emit(END_HANDLER, 0, NOWHERE)
        self.emit(RAISE, 3, NOWHERE)
        self.mark(finished)
        self.emit(POP, 0, NOWHERE)
        self.emit(END_HANDLER, 0, NOWHERE)

    def with_statement(self, node, index, is_async):
        item = node.items[index]
        context = item.context_expr
        failed = _Label()
        suppressed = _Label()
        end = _Label()
        self.expression(context)
        self.emit(ENTER_ASYNC if is_async else ENTER_WITH, 0, context)
        if is_async:
            self.emit(AWAIT, 0, context)
        # The stack has the context's __exit__ and the value.
        self.setup(failed, context, SETUP_WITH)
        self.push(_ASYNC_WITH if is_async else _WITH, None, None, context)
        if item.optional_vars is None:
            self.emit(POP, 0, context)
        else:
            self.target(item.optional_vars)
        if index + 1 < len(node.items):
            self.with_statement(node, index + 1, is_async)
        else:
            self.statements(node.body)
        self.unit.left.pop()
        self.emit(POP_BLOCK, 0, context if is_async else NOWHERE)
        self.exit_context(context, is_async)
        self.jump(JUMP, end, context)
        self.mark(failed)
        self.emit(EXIT_ASYNC_ERROR if is_async else EXIT_ERROR, 0, context)
        if is_async:
            self.emit(AWAIT, 0, context)
        self.jump(JUMP_IF_TRUE, suppressed, NOWHERE)
        self.emit(RERAISE, 2, NOWHERE)
        self.mark(suppressed)
        self.emit(POP, 0, NOWHERE)
        self.emit(END_HANDLER, 0, NOWHERE)
        self.emit(POP, 0, NOWHERE)
        self.mark(end)

    def exit_context(self, context, is_async):
        self.emit(EXIT_ASYNC if is_async else EXIT_WITH, 0, context)
        if is_async:
            self.emit(AWAIT, 0, context)
        self.emit(POP, 0, context)

    def assertion(self, node):
        test = node.test
        if (type(test) is ast.Tuple and test.elts) or (
                type(test) is ast.Constant and type(test.value) is tuple and test.value):
            self.warn("assertion is always true, perhaps remove parentheses?", node)
        if self.optimize:
            return
        end = _Label()
        self.jump_if(test, end, True)
        self.emit(ASSERTION_ERROR, 0, node)
        if node.msg is not None:
            self.expression(node.msg)
            self.emit(CALL, 1, node)
        self.emit(RAISE, 1, test)
        self.mark(end)

    def import_statement(self, node):
        for alias in node.names:
            name = alias.name
            if node.is_lazy:
                self.emit(LAZY_IMPORT, (name, None, 0, alias.asname is None), node)
                self.store(alias.asname or name.partition(".")[0], node)
                continue
            self.name_place(name)
            self.emit(IMPORT, (name, None, 0), node)
            if alias.asname is None:
                self.store(name.partition(".")[0], node)
            else:
                for part in name.split(".")[1:]:
                    self.name_place(part)
                    self.emit(IMPORT_FROM, part, node)
                    self.emit(SWAP, 0, node)
                    self.emit(POP, 0, node)
                self.store(alias.asname, node)

    def import_from(self, node):
        if node.is_lazy:
            for alias in node.names:
                self.emit(LAZY_IMPORT, (node.module or "", (alias.name,), node.level or 0, False), node)
                self.store(alias.asname or alias.name, node)
            return
        self.name_place(node.module or "")
        names = tuple([alias.name for alias in node.names])
        self.emit(IMPORT, (node.module or "", names, node.level or 0), node)
        if names[0] == "*":
            self.emit(IMPORT_STAR, 0, node)
            return
        for alias in node.names:
            self.name_place(alias.name)
            self.emit(IMPORT_FROM, alias.name, node)
            self.store(alias.asname or alias.name, node)
        self.emit(POP, 0, node)

    def annotated(self, node):
        target = node.target
        if node.value is not None:
            self.expression(node.value)
            self.target(target)
        kind = type(target)
        if kind is ast.Name:
            unit = self.unit
            if not node.simple or unit.block.is_function():
                return
            if self.flags & FUTURE_ANNOTATIONS:
                self.annotation(node.annotation)
                self.named(LOAD_NAME, "__annotations__", node)
                self.constant(unit.block.mangle(target.id), node)
                self.emit(STORE_SUBSCRIPT, 0, node)
                return
            number = -1
            if unit.block.kind == "module" or unit.conditions:
                number = unit.numbered
                unit.numbered += 1
                if unit.block.kind == "class":
                    self.emit(LOAD_DEREF, unit.slots["__conditional_annotations__"], node)
                else:
                    self.named(LOAD_NAME, "__conditional_annotations__", node)
                self.constant(number, node)
                self.emit(SET_ADD, 0, node)
                self.emit(POP, 0, node)
            unit.annotations.append((node, number))
        elif node.value is None:
            self.check(target.value)
            if kind is ast.Subscript:
                self.check_subscript(target.slice)

    def check(self, node):
        """Evaluate a part of a target that gets no value."""
        if node is not None:
            self.expression(node)
            self.emit(POP, 0, node)

    def check_subscript(self, node):
        if type(node) is ast.Slice:
            self.check(node.lower)
            self.check(node.upper)
            self.check(node.step)
        elif type(node) is ast.Tuple:
            for item in node.elts:
                self.check_subscript(item)
        else:
            self.check(node)

    def augmented(self, node):
        target = node.target
        op = _BINARY[type(node.op)]
        kind = type(target)
        if kind is ast.Name:
            self.load(target.id, target)
            self.expression(node.value)
            self.emit(IN_PLACE, op, node)
            self.store(target.id, target)
        elif kind is ast.Attribute:
            name = self.unit.block.mangle(target.attr)
            self.expression(target.value)
            self.emit(DUP, 0, target)
            place = _name_place(target, target)
            self.named(LOAD_ATTR, name, place)
            self.expression(node.value)
            self.emit(IN_PLACE, op, node)
            self.emit(SWAP, 0, place)
            self.named(STORE_ATTR, name, place)
        elif kind is ast.Subscript:
            self.expression(target.value)
            self.expression(target.slice)
            self.emit(DUP, 2, target)
            self.emit(SUBSCRIPT, 0, target)
            self.expression(node.value)
            self.emit(IN_PLACE, op, node)
            self.emit(ROT_THREE, 0, target)
            self.emit(STORE_SUBSCRIPT, 0, target)
        else:
            raise SystemError("invalid node type for augmented assignment")

    def target(self, node):
        """Assign the value on the stack to ``node``."""
        kind = type(node)
        if kind is ast.Name:
            self.store(node.id, node)
        elif kind is ast.Attribute:
            if type(node.value) is ast.Name and node.value.id == "self":
                unit = self.unit.parent
                while unit is not None:
                    if unit.block.kind == "class":
                        unit.static.add(node.attr)
                        break
                    unit = unit.parent
            self.expression(node.value)
            self.named(STORE_ATTR, self.unit.block.mangle(node.attr), _name_place(node, node))
        elif kind is ast.Subscript:
            self.expression(node.value)
            self.expression(node.slice)
            self.emit(STORE_SUBSCRIPT, 0, node)
        elif kind is ast.Tuple or kind is ast.List:
            items = node.elts
            star = -1
            for index in range(len(items)):
                if type(items[index]) is ast.Starred:
                    if star >= 0:
                        self.fail("multiple starred expressions in assignment", node)
                    if index >= 256:
                        self.fail("too many expressions in star-unpacking assignment", node)
                    star = index
            if star < 0:
                self.emit(UNPACK, len(items), node)
            else:
                self.emit(UNPACK_STAR, (star, len(items) - star - 1), node)
            for item in items:
                self.target(item.value if type(item) is ast.Starred else item)
        elif kind is ast.Starred:
            self.fail("starred assignment target must be in a list or tuple", node)
        else:
            raise SystemError("unknown target " + kind.__name__)

    def exchange(self, value, target):
        """``a, b = b, a`` without a tuple; false if the assignment is not
        like that."""
        if type(value) is not ast.Tuple or type(target) is not ast.Tuple and type(target) is not ast.List:
            return False
        count = len(value.elts)
        if count != len(target.elts) or not 0 < count < 4:
            return False
        for item in value.elts + target.elts:
            if type(item) is ast.Starred:
                return False
        self.expressions(value.elts)
        if count == 3:
            self.emit(ROT_THREE, 0, target)
        if count > 1:
            self.emit(SWAP, 0, target)
        for item in target.elts:
            self.target(item)
        return True

    def remove(self, node):
        kind = type(node)
        if kind is ast.Name:
            self.delete(node.id, node)
        elif kind is ast.Attribute:
            self.expression(node.value)
            self.named(DELETE_ATTR, self.unit.block.mangle(node.attr), _name_place(node, node))
        elif kind is ast.Subscript:
            self.expression(node.value)
            self.expression(node.slice)
            self.emit(DELETE_SUBSCRIPT, 0, node)
        else:
            for item in node.elts:
                self.remove(item)

    # -- expressions -------------------------------------------------------------

    def expressions(self, nodes):
        for node in nodes:
            self.expression(node)

    def expression(self, node):
        kind = type(node)
        if kind is ast.Name:
            if node.id == "__debug__":
                self.constant(not self.optimize, node)
            else:
                self.variable(node.id, node, 0)
                if node.id in _READERS:
                    self.emit(BIND_READER, 0, node)
        elif kind is ast.Constant:
            self.emit(LOAD_CONST, self.constant_place(node.value), node)
        elif kind is ast.Call:
            self.call(node)
        elif kind is ast.Attribute:
            self.expression(node.value)
            self.named(LOAD_ATTR, self.unit.block.mangle(node.attr), _name_place(node, node))
        elif kind is ast.BinOp:
            nodes = []
            while type(node) is ast.BinOp:
                nodes.append(node)
                node = node.left
            known = _folded(node)
            if known is None:
                self.expression(node)
            while nodes:
                left = node
                node = nodes.pop()
                if known is not None:
                    value = _combined(type(node.op), known[0], _folded(node.right))
                    if value is not None:
                        known = value
                        continue
                    self.constant(known[0], left)
                    known = None
                self.expression(node.right)
                self.emit(BINARY, _BINARY[type(node.op)], node)
            if known is not None:
                self.constant(known[0], node)
        elif kind is ast.Compare:
            self.comparison(node)
        elif kind is ast.Subscript:
            self.check_subscripted(node)
            self.expression(node.value)
            self.expression(node.slice)
            self.emit(SUBSCRIPT, 0, node)
        elif kind is ast.BoolOp:
            end = _Label()
            op = FALSE_OR_POP if type(node.op) is ast.And else TRUE_OR_POP
            last = len(node.values) - 1
            for index in range(last):
                value = node.values[index]
                known = _folded(value)
                if known is None:
                    self.expression(value)
                    self.jump(op, end, node)
                elif (not known[0]) == (op == FALSE_OR_POP):
                    self.constant(known[0], value)
                    self.jump(JUMP, end, node)
                else:
                    self.nothing(value)
            self.expression(node.values[last])
            self.mark(end)
        elif kind is ast.Tuple or kind is ast.List or kind is ast.Set:
            self.display(node, kind)
        elif kind is ast.UnaryOp:
            nodes = []
            while type(node) is ast.UnaryOp:
                nodes.append(node)
                node = node.operand
            known = _folded(node)
            while known is not None and nodes:
                value = _changed(type(nodes[-1].op), known[0])
                if value is None:
                    break
                known = value
                node = nodes.pop()
            if known is not None:
                self.constant(known[0], node)
            else:
                self.expression(node)
            while nodes:
                node = nodes.pop()
                self.emit(UNARY, _UNARY[type(node.op)], node)
        elif kind is ast.IfExp:
            end = _Label()
            while type(node) is ast.IfExp:
                orelse = _Label()
                self.jump_if(node.test, orelse, False)
                self.expression(node.body)
                self.jump(JUMP, end, NOWHERE)
                self.mark(orelse)
                node = node.orelse
            self.expression(node)
            self.mark(end)
        elif kind is ast.JoinedStr:
            self.expressions(node.values)
            if len(node.values) != 1:
                self.emit(JOIN, len(node.values), node)
        elif kind is ast.FormattedValue:
            self.expression(node.value)
            if node.conversion != -1:
                if node.conversion not in (115, 114, 97):
                    raise SystemError("Unrecognized conversion character " + str(node.conversion))
                self.emit(CONVERT, node.conversion, node)
            if node.format_spec is not None:
                self.expression(node.format_spec)
            self.emit(FORMAT, 0 if node.format_spec is None else 1, node)
        elif kind is ast.Dict:
            self.dictionary(node)
        elif kind is ast.Lambda:
            self.lambda_expression(node)
        elif kind is ast.ListComp or kind is ast.SetComp or kind is ast.DictComp or (
                kind is ast.GeneratorExp):
            self.comprehension(node)
        elif kind is ast.Slice:
            for part in (node.lower, node.upper, node.step):
                if part is None:
                    self.constant(None, node)
                else:
                    self.expression(part)
            self.emit(BUILD_SLICE, 0, node)
        elif kind is ast.NamedExpr:
            self.expression(node.value)
            self.emit(DUP, 0, node)
            self.store(node.target.id, node.target)
        elif kind is ast.Yield:
            if not self.unit.block.is_function():
                self.fail("'yield' outside function", node)
            if node.value is None:
                self.constant(None, node)
            else:
                self.expression(node.value)
            self.emit(YIELD, 0, node)
        elif kind is ast.YieldFrom:
            block = self.unit.block
            if not block.is_function():
                self.fail("'yield from' outside function", node)
            if block.coroutine:
                self.fail("'yield from' inside async function", node)
            self.expression(node.value)
            self.emit(DELEGATE, 0, node)
        elif kind is ast.Await:
            self.expression(node.value)
            self.emit(AWAIT, 0, node)
        elif kind is ast.Starred:
            self.fail("can't use starred expression here", node)
        elif kind is ast.TemplateStr:
            self.template(node)
        elif kind is ast.Interpolation:
            self.expression(node.value)
            if node.format_spec is not None:
                self.expression(node.format_spec)
            if node.conversion not in (-1, 115, 114, 97):
                raise SystemError("Unrecognized conversion character " + str(node.conversion))
            self.emit(MAKE_INTERPOLATION, (
                node.str, None if node.conversion == -1 else chr(node.conversion),
                node.format_spec is not None), node)
        else:
            raise SystemError("unknown expression " + kind.__name__)

    def template(self, node):
        """The strings of ``t"..."``, an empty one between two interpolations,
        then the interpolations."""
        strings = 0
        after_string = False
        for value in node.values:
            if type(value) is ast.Interpolation:
                if not after_string:
                    self.constant("", node)
                    strings += 1
                after_string = False
            else:
                self.expression(value)
                strings += 1
                after_string = True
        if not after_string:
            self.constant("", node)
            strings += 1
        self.emit(BUILD_TUPLE, strings, node)
        count = 0
        for value in node.values:
            if type(value) is ast.Interpolation:
                self.expression(value)
                count += 1
        self.emit(BUILD_TUPLE, count, node)
        self.emit(MAKE_TEMPLATE, 0, node)

    def jump_if(self, node, label, wanted):
        """Jump to ``label`` if the truth of ``node`` is ``wanted``."""
        kind = type(node)
        if kind is ast.UnaryOp and type(node.op) is ast.Not:
            self.jump_if(node.operand, label, not wanted)
        elif kind is ast.BoolOp:
            stops = type(node.op) is ast.Or
            if stops == wanted:
                for value in node.values:
                    self.jump_if(value, label, wanted)
            else:
                past = _Label()
                last = len(node.values) - 1
                for index in range(last):
                    self.jump_if(node.values[index], past, stops)
                self.jump_if(node.values[last], label, wanted)
                self.mark(past)
        elif kind is ast.IfExp:
            orelse = _Label()
            end = _Label()
            self.jump_if(node.test, orelse, False)
            self.jump_if(node.body, label, wanted)
            self.jump(JUMP, end, NOWHERE)
            self.mark(orelse)
            self.jump_if(node.orelse, label, wanted)
            self.mark(end)
        else:
            known = _folded(node)
            if known is None:
                self.expression(node)
                self.jump(JUMP_IF_TRUE if wanted else JUMP_IF_FALSE, label, node)
            elif (not known[0]) == (not wanted):
                self.jump(JUMP, label, node)
            else:
                self.nothing(node)

    def comparison(self, node):
        self.check_comparison(node)
        self.expression(node.left)
        last = len(node.ops) - 1
        if not last:
            op = _COMPARE[type(node.ops[0])]
            if op == 6 or op == 7:
                self.unchanged(node.comparators[0])
            else:
                self.expression(node.comparators[0])
            self.emit(COMPARE, op, node)
            return
        failed = _Label()
        end = _Label()
        for index in range(last):
            self.expression(node.comparators[index])
            self.emit(DUP, 0, node)
            self.emit(ROT_THREE, 0, node)
            self.emit(COMPARE, _COMPARE[type(node.ops[index])], node)
            self.jump(FALSE_OR_POP, failed, node)
        self.expression(node.comparators[last])
        self.emit(COMPARE, _COMPARE[type(node.ops[last])], node)
        self.jump(JUMP, end, NOWHERE)
        self.mark(failed)
        self.emit(SWAP, 0, node)
        self.emit(POP, 0, node)
        self.mark(end)

    def tuple(self, items, node):
        values = _constants(items)
        if values is not None:
            self.constant(values, node)
        elif len(items) > _MOST_ITEMS:
            self.unpacked(items, node)
            self.emit(BUILD_TUPLE, -1, node)
        else:
            self.expressions(items)
            self.emit(BUILD_TUPLE, len(items), node)

    def unchanged(self, node):
        """An operand that is only read, so a tuple does for a list."""
        kind = type(node)
        if (kind is ast.List or kind is ast.Set) and len(node.elts) <= _MOST_ITEMS:
            values = _constants(node.elts)
            if values is not None:
                self.constant(values if kind is ast.List else frozenset(values), node)
                return
            if kind is ast.List and not any([type(item) is ast.Starred for item in node.elts]):
                self.expressions(node.elts)
                self.emit(BUILD_TUPLE, len(node.elts), node)
                return
        self.expression(node)

    def display(self, node, kind):
        items = node.elts
        starred = False
        for item in items:
            if type(item) is ast.Starred:
                starred = True
        if not starred and kind is ast.Tuple:
            self.tuple(items, node)
        elif not starred and len(items) <= _MOST_ITEMS:
            values = _constants(items) if len(items) > 2 else None
            if values is None:
                self.expressions(items)
                self.emit(BUILD_LIST if kind is ast.List else BUILD_SET, len(items), node)
            elif kind is ast.List:
                self.emit(BUILD_LIST, 0, node)
                self.constant(values, node)
                self.emit(LIST_EXTEND, 0, node)
            else:
                self.emit(BUILD_SET, 0, node)
                self.constant(frozenset(values), node)
                self.emit(SET_UPDATE, 0, node)
        elif kind is ast.Set:
            self.emit(BUILD_SET, 0, node)
            for item in items:
                if type(item) is ast.Starred:
                    self.expression(item.value)
                    self.emit(SET_UPDATE, 0, node)
                else:
                    self.expression(item)
                    self.emit(SET_ADD, 0, node)
        else:
            self.unpacked(items, node)
            if kind is ast.Tuple:
                self.emit(BUILD_TUPLE, -1, node)

    def unpacked(self, items, node):
        """A list of ``items``, some of them starred."""
        self.emit(BUILD_LIST, 0, node)
        for item in items:
            if type(item) is ast.Starred:
                self.expression(item.value)
                self.emit(LIST_EXTEND, 0, node)
            else:
                self.expression(item)
                self.emit(LIST_APPEND, 0, node)

    def unpacked_keywords(self, keywords, node):
        """A dictionary of keyword arguments, above the list of the others."""
        self.check_keywords(keywords)
        self.emit(BUILD_DICT, 0, node)
        for keyword in keywords:
            if keyword.arg is None:
                self.expression(keyword.value)
                self.emit(DICT_MERGE, 0, node)
            else:
                self.constant(keyword.arg, keyword)
                self.expression(keyword.value)
                self.emit(MAP_ADD, 0, node)

    def dictionary(self, node):
        keys = node.keys
        unpacks = 2 * len(keys) > _MOST_ITEMS
        for key in keys:
            if key is None:
                unpacks = True
        if not unpacks:
            for index in range(len(keys)):
                self.expression(keys[index])
                self.expression(node.values[index])
            self.emit(BUILD_DICT, len(keys), node)
            return
        self.emit(BUILD_DICT, 0, node)
        for index in range(len(keys)):
            if keys[index] is None:
                self.expression(node.values[index])
                self.emit(DICT_UPDATE, 0, node)
            else:
                self.expression(keys[index])
                self.expression(node.values[index])
                self.emit(MAP_ADD, 0, node)

    def check_keywords(self, keywords):
        seen = set()
        for keyword in keywords:
            if keyword.arg is not None:
                if keyword.arg in seen:
                    self.fail("keyword argument repeated: " + keyword.arg, keyword)
                seen.add(keyword.arg)

    def call(self, node):
        function = node.func
        args = node.args
        keywords = node.keywords
        reads = False
        if type(function) is ast.Name and function.id != "__debug__":
            # Compiled extensions run "getframe()" with sys._getframe by any name.
            reads = (function.id in _READERS or (not args and self.unit.block.kind == "module")
                     or (function.id == "type" and args and (len(args) > 1 or type(args[0]) is ast.Starred)))
            self.variable(function.id, function, 0)
        else:
            kind = _literal_type(function)
            if kind and type(function) is not ast.Lambda:
                self.warn("'" + kind + "' object is not callable; perhaps you missed a comma?", function)
            self.expression(function)
            reads = type(function) is ast.Attribute and function.attr == "_getframe"
        starred = False
        for item in args:
            if type(item) is ast.Starred:
                starred = True
        for keyword in keywords:
            if keyword.arg is None:
                starred = True
        if reads and (starred or keywords):
            self.emit(BIND_READER, 0, node)
        if starred:
            self.unpacked(args, node)
            self.unpacked_keywords(keywords, node)
            self.emit(CALL_UNPACKED, 0, node)
            return
        self.expressions(args)
        if type(function) is ast.Attribute:
            if len(args) + len(keywords) + (1 if keywords else 0) < _MOST_ITEMS and (
                    type(function.value) is not ast.Name
                    or not self.module.symbols.get(function.value.id, 0) & _pcc_symbols.IMPORT):
                node = _name_place(node, function)
        elif len(args) == 1 and not keywords and type(args[0]) is ast.GeneratorExp and (
                type(function) is ast.Name and function.id in ("all", "any", "tuple", "list", "set")):
            self.unit.loops.append(len(self.unit.ops))
        if keywords:
            self.check_keywords(keywords)
            for keyword in keywords:
                self.expression(keyword.value)
            self.emit(CALL_KEYWORDS, (len(args), tuple([keyword.arg for keyword in keywords])), node)
        elif reads or (self.unit.parent is None and len(args) < 2):
            self.emit(CALL_FRAME, len(args), node)
        else:
            self.emit(CALL, len(args), node)

    # -- comprehensions ----------------------------------------------------------

    def comprehension(self, node):
        block = self.blocks[id(node)]
        first = node.generators[0]
        is_generator = block.comprehension == "generator"
        if block.inlined:
            self.expression(first.iter)
            unit = self.unit
            slots = {}
            for name in block.symbols:
                flags = block.symbols[name]
                where = block.names[name]
                if flags & LOCAL and not flags & NONLOCAL and (where == LOCAL_NAME or where == CELL_NAME):
                    slots[name] = (self.slot(name), where == CELL_NAME)
                    if where == CELL_NAME:
                        self.emit(MAKE_CELL, slots[name][0], node)
                    elif unit.block.is_function() and name not in unit.varnames:
                        unit.varnames.append(name)
            unit.inlined.append((block, slots))
            self.begin_comprehension(node)
            self.emit(SWAP, 0, node)
            first_place = len(unit.ops)
            self.generate(node, 0, 1, 0)
            unit.inlined.pop()
            if slots:
                shown = tuple([(name,) + slots[name] for name in slots])
                unit.comprehensions.append((first_place, len(unit.ops), shown))
                self.emit(CLEAR_FAST, tuple([slot for slot, _ in slots.values()]), node)
            return
        self.enter(id(node), block.name, node.lineno)
        self.unit.argument_counts = (1, 0, 0)
        if not is_generator:
            self.begin_comprehension(node)
        self.emit(LOAD_FAST, 0, first.iter)
        self.generate(node, 0, 0 if is_generator else 1, 0)
        if is_generator:
            self.constant(None, NOWHERE)
        self.emit(RETURN, 0, NOWHERE if is_generator else node)
        self.function(self.leave(), node)
        self.expression(first.iter)
        if is_generator:
            # The first iterator is made here, before the generator starts.
            self.emit(GET_AITER if first.is_async else GET_ITER, 0, first.iter)
        self.emit(CALL, 1, node)
        if block.coroutine and not is_generator:
            self.emit(AWAIT, 0, node)

    def begin_comprehension(self, node):
        kind = type(node)
        self.emit(BUILD_LIST if kind is ast.ListComp else BUILD_SET if kind is ast.SetComp
                  else BUILD_DICT, 0, node)

    def generate(self, node, index, given, depth):
        """The loops of a comprehension from ``generators[index]`` on. The
        stack has ``depth`` iterators and above them this one's iterator if
        ``given`` is 0, its iterable if it is 1."""
        generators = node.generators
        generator = generators[index]
        start = _Label()
        done = _Label()
        skip = _Label()
        loops = True
        if generator.is_async:
            if given == 2:
                self.expression(generator.iter)
            if given:
                self.emit(GET_AITER, 0, generator.iter)
            self.mark(start)
            self.setup(done, node)
            self.emit(GET_ANEXT, 0, node)
            self.emit(AWAIT, 0, node)
            self.emit(POP_BLOCK, 0, node)
        else:
            if given == 2:
                items = generator.iter.elts if type(generator.iter) in (ast.List, ast.Tuple) else ()
                loops = len(items) != 1 or type(items[0]) is ast.Starred
                if loops:
                    self.unchanged(generator.iter)
                else:
                    self.expression(items[0])       # for y in [f(x)]
            if loops:
                if given:
                    self.emit(GET_ITER, 0, generator.iter)
                self.mark(start)
                self.jump(FOR_ITER, done, generator.iter)
        if loops:
            depth += 1
        self.target(generator.target)
        for condition in generator.ifs:
            self.jump_if(condition, skip, False)
        if index + 1 < len(generators):
            self.generate(node, index + 1, 2, depth)
        else:
            self.element(node, depth)
        self.mark(skip)
        if not loops:
            return
        self.jump(JUMP, start, node.key if type(node) is ast.DictComp else node.elt)
        self.unit.repeats.append(len(self.unit.ops) - 1)
        self.mark(done)
        if generator.is_async:
            self.emit(END_ASYNC_FOR, 0, node)

    def element(self, node, depth):
        kind = type(node)
        if kind is ast.DictComp:
            self.expression(node.key)
            if node.value is None:
                self.emit(DICT_UPDATE, depth, node.key)
            else:
                self.expression(node.value)
                self.emit(MAP_ADD, depth, node.key)
            return
        element = node.elt
        starred = type(element) is ast.Starred
        self.expression(element.value if starred else element)
        if kind is ast.ListComp:
            self.emit(LIST_EXTEND if starred else LIST_APPEND, depth, element)
        elif kind is ast.SetComp:
            self.emit(SET_UPDATE if starred else SET_ADD, depth, element)
        else:
            start = _Label()
            done = _Label()
            if starred:
                self.emit(GET_ITER, 0, element)
                self.mark(start)
                self.jump(FOR_ITER, done, element)
            self.emit(YIELD, 0, element)
            self.emit(POP, 0, element)
            if starred:
                self.jump(JUMP, start, NOWHERE)
                self.mark(done)

    # -- match -------------------------------------------------------------------
    #
    # The subject, its parts and the captured values have slots, so a pattern
    # that fails only has to jump.

    def match_statement(self, node):
        names = self.unit.slot_names
        subject = self.slot()
        self.expression(node.subject)
        self.emit(STORE_FAST, subject, NOWHERE)
        end = _Label()
        last = len(node.cases) - 1
        for index in range(last + 1):
            case = node.cases[index]
            pattern = case.pattern
            following = _Label()
            stores = []
            self.nothing(pattern)
            self.pattern(pattern, subject, following, stores, case.guard is not None or index == last)
            for name, slot in stores:
                self.emit(LOAD_FAST, slot, pattern)
                self.store(name, pattern)
            if case.guard is not None:
                self.jump_if(case.guard, following, False)
            self.emit(CLEAR_FAST, tuple(self.hidden(subject, len(names))), NOWHERE)
            self.statements(case.body)
            self.jump(JUMP, end, NOWHERE)
            self.mark(following)
        hidden = tuple(self.hidden(subject, len(names)))
        if type(pattern) is ast.MatchValue or type(pattern) is ast.MatchSingleton or type(pattern) is ast.MatchOr:
            # CPython has nothing to clean up here.
            self.mark(end)
            self.emit(CLEAR_FAST, hidden, NOWHERE)
        else:
            self.emit(CLEAR_FAST, hidden, pattern)
            self.mark(end)

    def hidden(self, first, end):
        """The slots from ``first`` on that no variable has."""
        names = self.unit.slot_names
        return [slot for slot in range(first, end) if not names[slot]]

    def capture(self, name, slot, stores, node):
        if name is not None:
            for known, _ in stores:
                if known == name:
                    self.fail("multiple assignments to name " + repr(name) + " in pattern", node)
            stores.append((name, slot))

    def pattern(self, node, subject, fail, stores, irrefutable=True):
        """Match the value at ``subject``; jump to ``fail`` if it differs."""
        kind = type(node)
        if kind is ast.MatchValue:
            self.emit(LOAD_FAST, subject, node)
            self.literal(node.value, "patterns may only match literals and attribute lookups", node)
            self.emit(COMPARE, 2, node)
            self.jump(JUMP_IF_FALSE, fail, node)
        elif kind is ast.MatchSingleton:
            self.emit(LOAD_FAST, subject, node)
            self.constant(node.value, node)
            self.emit(COMPARE, 8, node)
            self.jump(JUMP_IF_FALSE, fail, node)
        elif kind is ast.MatchAs:
            if node.pattern is not None:
                self.pattern(node.pattern, subject, fail, stores, irrefutable)
            elif not irrefutable:
                if node.name is not None:
                    self.fail("name capture " + repr(node.name)
                              + " makes remaining patterns unreachable", node)
                self.fail("wildcard makes remaining patterns unreachable", node)
            self.capture(node.name, subject, stores, node)
        elif kind is ast.MatchSequence:
            self.sequence_pattern(node, subject, fail, stores)
        elif kind is ast.MatchMapping:
            self.mapping_pattern(node, subject, fail, stores)
        elif kind is ast.MatchClass:
            self.class_pattern(node, subject, fail, stores)
        elif kind is ast.MatchOr:
            self.alternatives(node, subject, fail, stores, irrefutable)
        elif kind is ast.MatchStar:
            self.capture(node.name, subject, stores, node)
        else:
            raise SystemError("invalid match pattern node " + kind.__name__)

    def literal(self, node, message, pattern):
        """Load a literal or an attribute of a pattern; return a literal."""
        value = _number(node)
        if value is not None:
            self.constant(value, node)
        elif type(node) is ast.Constant or type(node) is ast.Attribute:
            self.expression(node)
            if type(node) is ast.Constant:
                value = node.value
        else:
            self.fail(message, pattern)
        return value

    def compare_length(self, subject, count, op, fail, node):
        self.emit(LOAD_FAST, subject, node)
        self.emit(LENGTH, 0, node)
        self.constant(count, node)
        self.emit(COMPARE, op, node)
        self.jump(JUMP_IF_FALSE, fail, node)

    def sequence_pattern(self, node, subject, fail, stores):
        patterns = node.patterns
        size = len(patterns)
        star = -1
        wildcards = 0
        for index in range(size):
            if type(patterns[index]) is ast.MatchStar:
                if star >= 0:
                    self.fail("multiple starred names in sequence pattern", node)
                star = index
            if _is_wildcard(patterns[index]):
                wildcards += 1
        self.emit(LOAD_FAST, subject, node)
        self.emit(MATCH_SEQUENCE, 0, node)
        self.jump(JUMP_IF_FALSE, fail, node)
        if star < 0:
            self.compare_length(subject, size, 2, fail, node)
        elif size > 1:
            self.compare_length(subject, size - 1, 5, fail, node)
        if wildcards == size:
            return
        if star >= 0 and patterns[star].name is None:
            # Only the items that are asked for are read.
            for index in range(size):
                if _is_wildcard(patterns[index]):
                    continue
                part = self.slot()
                self.emit(LOAD_FAST, subject, node)
                if index < star:
                    self.constant(index, node)
                else:
                    self.emit(LOAD_FAST, subject, node)
                    self.emit(LENGTH, 0, node)
                    self.constant(size - index, node)
                    self.emit(BINARY, 1, node)
                self.emit(SUBSCRIPT, 0, node)
                self.emit(STORE_FAST, part, node)
                self.pattern(patterns[index], part, fail, stores)
            return
        self.emit(LOAD_FAST, subject, node)
        if star < 0:
            self.emit(UNPACK, size, node)
        else:
            self.emit(UNPACK_STAR, (star, size - star - 1), node)
        self.parts(patterns, fail, stores, node)

    def parts(self, patterns, fail, stores, node):
        """Match the unpacked values on the stack."""
        slots = []
        for _ in patterns:
            slot = self.slot()
            slots.append(slot)
            self.emit(STORE_FAST, slot, node)
        for index in range(len(patterns)):
            if not _is_wildcard(patterns[index]):
                self.pattern(patterns[index], slots[index], fail, stores)

    def mapping_pattern(self, node, subject, fail, stores):
        keys = node.keys
        if len(keys) != len(node.patterns):
            self.fail("keys (" + str(len(keys)) + ") / patterns (" + str(len(node.patterns))
                      + ") length mismatch in mapping pattern", node)
        self.emit(LOAD_FAST, subject, node)
        self.emit(MATCH_MAPPING, 0, node)
        self.jump(JUMP_IF_FALSE, fail, node)
        if keys:
            self.compare_length(subject, len(keys), 5, fail, node)
        elif node.rest is None:
            return
        seen = set()
        for key in keys:
            value = self.literal(
                key, "mapping pattern keys may only match literals and attribute lookups", node)
            if type(key) is not ast.Attribute:
                if value in seen:
                    self.fail("mapping pattern checks duplicate key (" + repr(value) + ")", node)
                seen.add(value)
        self.emit(BUILD_TUPLE, len(keys), node)
        names = self.slot()
        self.emit(STORE_FAST, names, node)
        self.emit(LOAD_FAST, subject, node)
        self.emit(LOAD_FAST, names, node)
        self.emit(MATCH_KEYS, 0, node)
        self.found_parts(node.patterns, fail, stores, node)
        if node.rest is not None:
            rest = self.slot()
            self.emit(LOAD_FAST, subject, node)
            self.emit(LOAD_FAST, names, node)
            self.emit(MATCH_REST, 0, node)
            self.emit(STORE_FAST, rest, node)
            self.capture(node.rest, rest, stores, node)

    def found_parts(self, patterns, fail, stores, node):
        """Match the tuple of values on the stack, or fail if it is None."""
        found = self.slot()
        self.emit(STORE_FAST, found, node)
        self.emit(LOAD_FAST, found, node)
        self.jump(JUMP_IF_NONE, fail, node)
        self.emit(LOAD_FAST, found, node)
        self.emit(UNPACK, len(patterns), node)
        self.parts(patterns, fail, stores, node)

    def class_pattern(self, node, subject, fail, stores):
        names = node.kwd_attrs
        for index in range(len(names)):
            for other in range(index + 1, len(names)):
                if names[other] == names[index]:
                    self.fail("attribute name repeated in class pattern: " + names[index],
                              node.kwd_patterns[other])
        self.emit(LOAD_FAST, subject, node)
        self.expression(node.cls)
        self.emit(MATCH_CLASS, (len(node.patterns), tuple(names)), node)
        self.found_parts(node.patterns + node.kwd_patterns, fail, stores, node)

    def alternatives(self, node, subject, fail, stores, irrefutable):
        end = _Label()
        slots = {}
        last = len(node.patterns) - 1
        is_long = node.lineno != node.end_lineno
        for index in range(last + 1):
            following = fail if index == last and not is_long else _Label()
            found = []
            self.pattern(node.patterns[index], subject, following, found, index == last and irrefutable)
            if not index:
                for name, _ in found:
                    slots[name] = self.slot()
            same = len(found) == len(slots)
            for name, slot in found:
                if name in slots:
                    self.emit(LOAD_FAST, slot, node)
                    self.emit(STORE_FAST, slots[name], node)
                else:
                    same = False
            if not same:
                self.fail("alternative patterns bind different names", node)
            if index < last or is_long:
                self.jump(JUMP, end, node.patterns[index])
                self.mark(following)
        if is_long:
            self.jump(JUMP, fail, node)
        self.mark(end)
        if is_long:
            self.nothing(node)
        for name in slots:
            self.capture(name, slots[name], stores, node)

    # -- warnings ----------------------------------------------------------------

    def check_comparison(self, node):
        operand = node.left
        for index in range(len(node.ops)):
            op = type(node.ops[index])
            right = node.comparators[index]
            if op is ast.Is or op is ast.IsNot:
                shown = operand if _is_plain(operand) else right
                if _is_plain(shown):
                    self.warn(('"is" with \'' if op is ast.Is else '"is not" with \'')
                              + _literal_type(shown) + "' literal. Did you mean "
                              + ('"=="?' if op is ast.Is else '"!="?'), node)
                    return
            operand = right

    def check_subscripted(self, node):
        value = node.value
        kind = _literal_type(value)
        if kind in ("NoneType", "ellipsis", "int", "bool", "float", "complex", "set", "generator",
                    "function", "string.templatelib.Template"):
            self.warn("'" + kind + "' object is not subscriptable; perhaps you missed a comma?", value)
        elif kind in ("str", "bytes", "tuple", "list"):
            index = _literal_type(node.slice)
            if index and index != "int" and index != "bool":
                self.warn(kind + " indices must be integers or slices, not " + index
                          + "; perhaps you missed a comma?", value)


def _source_place(ops, places, sources, index):
    """The place of the instruction ``index`` in no line that others jump to:
    of the only one that leads there, if so."""
    found = -1
    if index and ops[index - 1] not in _LEAVE:
        found = index - 1
    for source in sources:
        if ops[source] != SETUP and ops[source] != SETUP_WITH:
            if found >= 0 or source >= index:
                return _NO_PLACE
            found = source
    return places[found] if found >= 0 else _NO_PLACE


def _qualified(parent, block, name):
    """The qualified name of the block ``name`` in the unit ``parent``."""
    outer = ""
    if parent.parent is not None:
        kind = parent.block.kind
        if kind != "module" and kind != "class" and kind != "function":
            parent = parent.parent
            if parent.parent is None:
                return name
        is_global = False
        if block.kind == "class" or (
                block.kind == "function" and not block.comprehension and name != "<lambda>"):
            known = _pcc_symbols.mangled(parent.block.private, name)
            is_global = parent.block.names.get(known) == GLOBAL_NAME
        if not is_global:
            outer = parent.qualname
            if parent.block.kind == "function" and not parent.block.comprehension:
                outer += ".<locals>"
    if block.where and block.kind == "annotation":
        outer = outer + "." + block.where if outer else block.where
    return outer + "." + name if outer else name


def _constants(items):
    """The values of expressions that are all constant as a tuple, or None."""
    values = []
    for item in items:
        value = _folded(item)
        if value is None:
            return None
        values.append(value[0])
    return tuple(values)


def _folded(node):
    """The value of a constant expression as the only item of a tuple, or
    None for any other expression."""
    kind = type(node)
    if kind is ast.Constant:
        return (node.value,)
    if kind is ast.BinOp:
        nodes = []
        while type(node) is ast.BinOp:
            nodes.append(node)
            node = node.left
        found = _folded(node)
        while nodes and found is not None:
            node = nodes.pop()
            found = _combined(type(node.op), found[0], _folded(node.right))
        return found
    if kind is ast.UnaryOp:
        nodes = []
        while type(node) is ast.UnaryOp:
            nodes.append(node)
            node = node.operand
        found = _folded(node)
        while nodes and found is not None:
            found = _changed(type(nodes.pop().op), found[0])
        return found
    if kind is ast.Tuple:
        values = _constants(node.elts)
        return None if values is None else (values,)
    if kind is ast.Subscript:
        found = _folded(node.value)
        index = None if found is None else _folded(node.slice)
        if index is not None:
            try:
                return (found[0][index[0]],)
            except Exception:
                return None
    return None


def _changed(op, value):
    try:
        if op is ast.Not:
            return (not value,)
        if op is ast.USub:
            return (-value,)
        if op is ast.UAdd:
            return (+value,)
        return None if type(value) is bool else (~value,)
    except Exception:
        return None


def _combined(op, left, right):
    """The folded value of an operation, unless it fails or gets large."""
    if right is None:
        return None
    right = right[0]
    try:
        if op is ast.Add:
            return (left + right,)
        if op is ast.Sub:
            return (left - right,)
        if op is ast.Mult:
            return (left * right,) if _is_small_product(left, right) else None
        if op is ast.Div:
            return (left / right,)
        if op is ast.FloorDiv:
            return (left // right,)
        if op is ast.Mod:
            return None if isinstance(left, (str, bytes)) else (left % right,)
        if op is ast.BitAnd:
            return (left & right,)
        if op is ast.BitOr:
            return (left | right,)
        if op is ast.BitXor:
            return (left ^ right,)
        if op is ast.RShift:
            return (left >> right,)
        if op is ast.LShift:
            if left and right and left.bit_length() + right > 128:
                return None
            return (left << right,)
        if op is ast.Pow:
            if isinstance(left, int) and isinstance(right, int) and left and right > 0 and (
                    left.bit_length() > 128 // right):
                return None
            return (left ** right,)
    except Exception:
        pass
    return None


def _is_small_product(left, right):
    if isinstance(left, int) and isinstance(right, int):
        return not left or not right or left.bit_length() + right.bit_length() <= 128
    if isinstance(right, int):
        left, right = right, left
    if not isinstance(left, int) or not isinstance(right, (str, bytes, tuple)) or not right:
        return True
    if type(right) is not tuple:
        return 0 <= left <= 4096 // len(right)
    return 0 <= left <= 256 // len(right) and (not left or _count_items(right) <= 1024 // left)


def _count_items(value):
    return len(value) + sum([_count_items(item) for item in value if type(item) is tuple])


def _is_plain(node):
    """Whether ``is`` with this operand compares a value."""
    if type(node) is ast.Tuple:
        for item in node.elts:
            if type(item) is not ast.Constant:
                return False
        return True
    return type(node) is ast.Constant and node.value is not None and node.value is not Ellipsis and (
        type(node.value) is not bool)


_LITERAL_TYPES = {
    ast.Tuple: "tuple", ast.List: "list", ast.ListComp: "list", ast.Dict: "dict", ast.DictComp: "dict",
    ast.Set: "set", ast.SetComp: "set", ast.GeneratorExp: "generator", ast.Lambda: "function",
    ast.JoinedStr: "str", ast.FormattedValue: "str", ast.TemplateStr: "string.templatelib.Template",
    ast.Interpolation: "string.templatelib.Template",
}


def _literal_type(node):
    """The name of the type that a literal has, else an empty string."""
    if type(node) is ast.Constant:
        return type(node.value).__name__
    return _LITERAL_TYPES.get(type(node), "")


def _is_wildcard(node):
    return (type(node) is ast.MatchAs and node.pattern is None or type(node) is ast.MatchStar) and (
        node.name is None)


def _number(node):
    """The value of a number with a sign or a complex one in a pattern, or None."""
    if type(node) is ast.UnaryOp and (type(node.op) is ast.USub or type(node.op) is ast.UAdd):
        value = _number(node.operand)
        return value if value is None or type(node.op) is ast.UAdd else -value
    if type(node) is ast.BinOp and (type(node.op) is ast.Add or type(node.op) is ast.Sub):
        left = _number(node.left)
        right = _number(node.right)
        if left is None or right is None:
            return None
        return left + right if type(node.op) is ast.Add else left - right
    if type(node) is ast.Constant and type(node.value) in (int, float, complex):
        return node.value
    return None


def compile_tree(tree, filename, flags, optimize, warn):
    """The code of a whole ``ast`` tree. ``warn`` gets the text and node of
    each SyntaxWarning."""
    def fail(message, node):
        raise SyntaxError(message, place_of(filename, node))

    def refuse(message, node):
        raise placed_error(message, filename, node)

    future, last_future = future_flags(tree, filename)
    flags |= future
    blocks = _pcc_symbols.build(tree, refuse, warn, flags, last_future, optimize)
    compiler = _Compiler(blocks, filename, flags, optimize, fail, warn)
    compiler.interactive = type(tree) is ast.Interactive
    unit = compiler.enter(id(tree), "<module>", 1)
    compiler.module = unit.block
    if type(tree) is ast.Expression:
        compiler.expression(tree.body)
    else:
        if unit.block.conditional_annotations and not flags & FUTURE_ANNOTATIONS:
            compiler.emit(BUILD_SET, 0, None)
            compiler.named(STORE_NAME, "__conditional_annotations__", None)
        compiler.body(tree.body, _Spot(1, 1, 0, 0))
        compiler.constant(None, NOWHERE)
    compiler.emit(RETURN, 0, NOWHERE)
    return compiler.leave()
