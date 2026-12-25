"""Setting ``f_lineno``: where a debugger may continue in source that exec() runs.

A line can be reached if what it expects on the evaluator's stack is there
now, with or without more above it. So a jump may leave a loop, a ``with``
block or a handler but not enter one.
"""

from __future__ import annotations

import warnings

from _pcc_compile import UNBOUND as _UNBOUND

# These stand for C code: none of them counts toward the recursion limit.
__pcc_recursion_counts__ = ()

# What is on the stack. An error that a handler has is not there but in the
# frame's list, and has its own mark.
_OBJECT = "object"
_ITERATOR = "iterator"
_RAISED = "raised"
_ERROR = "error"

# How many objects each operation of _pcc_compile adds. The others depend on
# their argument, see _change().
_CHANGES = {
    1: 1, 2: 1, 3: 1, 4: 1, 5: -1, 6: -1, 7: 0, 9: -1, 10: -1, 16: -1, 17: -1, 19: 1, 20: -1, 21: -2, 22: -3,
    23: -1, 33: -1, 36: 0, 37: 0, 38: 0, 45: 0, 50: 0, 53: -2, 54: -1, 55: -1, 56: -1, 57: -1, 58: -1, 59: -2,
    61: 1, 62: 0, 63: 0, 64: 0, 67: -2, 70: 0, 71: 0, 72: 0, 73: 0, 74: -1, 75: -2, 76: -1, 77: 1, 78: 1,
    79: -1, 80: 1, 81: 0, 82: 1, 83: -1, 84: 0, 85: 0, 86: 1, 87: -2, 88: 1, 89: 0, 91: 1, 92: 1, 93: 0, 94: 1,
    95: 0, 96: 0, 97: -1, 98: -1, 99: 0, 100: -1, 101: 0, 102: -2, 104: -2, 105: -1, 106: 0, 107: 0, 108: 0,
    109: 1, 110: 0, 112: -1,
}


def _change(op, arg, data):
    found = _CHANGES.get(op)
    if found is not None:
        return found
    if op == 8:         # CALL
        return -arg
    if op == 24:        # BUILD_TUPLE
        return 1 - arg if arg >= 0 else 0
    if op == 25 or op == 52 or op == 66:
        return 1 - arg
    if op == 26:        # CALL_KEYWORDS
        return -data[arg][0] - len(data[arg][1])
    if op == 27:        # DUP
        return 2 if arg else 1
    if op == 28:        # UNPACK
        return arg - 1
    if op == 41:        # CALL_FRAME
        return -arg
    if op == 51:        # BUILD_DICT
        return 1 - 2 * arg
    if op == 60:        # MAKE_FUNCTION
        return 1 - data[arg][2] - data[arg][1].bit_count()
    if op == 65:        # FORMAT
        return -1 if arg else 0
    if op == 68:        # UNPACK_STAR
        return data[arg][0] + data[arg][1]
    if op == 103:       # MAKE_TYPE_PARAMETER
        return -(1 if data[arg][1] else 0) - (1 if data[arg][2] else 0)
    if op == 111:       # MAKE_INTERPOLATION
        return -1 if data[arg][2] else 0
    raise SystemError("unknown operation " + str(op))


def _states(code):
    """For each instruction, what is on the stack and which handlers there
    are when it runs, or None if it never does."""
    ops = code._ops
    args = code._args
    data = code._data
    found = [None] * len(ops)
    todo = [(0, (), ())]
    while todo:
        pc, kinds, blocks = todo.pop()
        while found[pc] is None:
            found[pc] = kinds, blocks
            op = abs(ops[pc])
            arg = args[pc]
            pc += 1
            if op == 13:
                pc = arg
            elif op == 11 or op == 12 or op == 42:
                kinds = kinds[:-1]
                todo.append((arg, kinds, blocks))
            elif op == 31 or op == 32:
                todo.append((arg, kinds, blocks))
                kinds = kinds[:-1]
            elif op == 14:
                todo.append((arg, kinds[:-1], blocks))
                kinds += (_OBJECT,)
            elif op == 15 or op == 90:
                kinds = kinds[:-1] + (_ITERATOR,)
            elif op == 18 or op == 39 or op == 69:
                break
            elif op == 29:
                kinds = kinds[:-2] + (kinds[-1], kinds[-2])
            elif op == 30:
                kinds = kinds[:-3] + (kinds[-1], kinds[-3], kinds[-2])
            elif op == 34 or op == 44:
                below = kinds if op == 34 else kinds[:-1]
                level = below.count(_ERROR)
                todo.append((arg, below + (_ERROR, _RAISED), blocks))
                blocks += ((arg, len(below) - level, level),)
            elif op == 35:
                blocks = blocks[:-1]
            elif op == 40:
                place = len(kinds) - 1
                while kinds[place] is not _ERROR:
                    place -= 1
                kinds = kinds[:place] + kinds[place + 1:]
            elif op == 43:
                kinds = kinds[:-3]
            else:
                change = _change(op, arg, data)
                if change < 0:
                    kinds = kinds[:change]
                elif change:
                    kinds += (_OBJECT,) * change
    return found


def _line_marks(lines, states):
    """The instructions that begin a line, without code that never runs."""
    found = {}
    last = -1
    for pc in range(len(lines)):
        if lines[pc] != last and lines[pc] >= 0 and states[pc] is not None:
            last = lines[pc]
            found[pc] = last
    return found


def _is_compatible(kinds, wanted):
    if len(kinds) < len(wanted):
        return False
    for index in range(len(wanted)):
        if wanted[index] is not _OBJECT and wanted[index] is not kinds[index]:
            return False
    return True


def _refuse_event(event):
    if event < 0:
        raise ValueError("f_lineno can only be set in a trace function")
    if event == 0:
        raise ValueError("can't jump from the 'call' trace event of a new frame")
    if event == 4 or event == 16:
        raise ValueError("can't jump during a call")
    if event not in (1, 3, 5, 7, 8, 9):
        raise ValueError("can only jump from a 'line' trace event")


def jump(state, value, event):
    """Let ``state`` go on at line ``value`` after the callback of ``event``."""
    _refuse_event(event)
    code = state.code
    if not -0x80000000 <= value <= 0x7fffffff:
        raise ValueError("lineno out of range")
    if value < code._first + code._shift:
        raise ValueError("line " + str(value) + " comes before the current code block")
    states = _states(code)
    marks = _line_marks(code._watch.lines, states)
    line = min([mark for mark in marks.values() if mark + code._shift >= value], default=None)
    if line is None:
        raise ValueError("line " + str(value) + " comes after the current code block")
    # After a branch the evaluator took away what it looked at.
    kinds = states[state.view.next if event == 8 or event == 9 else state.pc - 1][0]
    target = None
    problem = None
    for pc in marks:
        if marks[pc] != line:
            continue
        if _is_compatible(kinds, states[pc][0]):
            if target is None or len(states[pc][0]) > len(states[target][0]):
                target = pc
        elif problem is None:
            kind = states[pc][0][-1]
            problem = ("incompatible stacks" if kind is _OBJECT else
                       "can't jump into the body of a for loop" if kind is _ITERATOR else
                       "can't jump into an 'except' block as there's no exception")
    if target is None:
        raise ValueError(problem)
    _bind_locals(state)
    wanted, blocks = states[target]
    removed = kinds[len(wanted):]
    level = removed.count(_ERROR)
    count = len(removed) - level
    if count:
        del state.stack[-count:]
    if state.blocks is not None:
        state.blocks[:] = blocks
    state.view.leaves = level
    state.pc = target + 1
    code._ops[target] = -abs(code._ops[target])


def _bind_locals(state):
    slots = {name: slot for name, slot, is_cell in state.code._shown if not is_cell}
    names = [name for name in state.code._varnames if name not in slots or state.fast[slots[name]] is _UNBOUND]
    if names:
        warnings.warn("assigning None to " + str(len(names)) + " unbound local" + ("" if len(names) == 1 else "s"),
                      RuntimeWarning, stacklevel=1)
        for name in names:
            if name in slots:
                state.fast[slots[name]] = None
