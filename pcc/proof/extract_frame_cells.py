"""Project which cells of a new generator's frame py_gen_make fills, and with what.

The codegen packs three numbers into one word, and ``py_gen_make`` takes them
apart, copies the arguments with ``pcc_gc_share_run`` and fills the other cells
in two loops. This translator prints the packed word, the three numbers read
from it, and the cells that each of the three parts writes. A digest covers
everything else, such as the fields of the object, that nobody has it before it
is returned, and when the codegen may use this way. After a change there,
review the projection and run this module with ``--locks``.
"""
from __future__ import annotations

import ast
from pathlib import Path
import sys

from pcc.proof.extract_keyword_words import digest, require

SOURCES = {
    'maker': Path(__file__).resolve().parents[1] / 'runtime/py/py_gen.py',
    'caller': Path(__file__).resolve().parents[1] / 'frontends/python/codegen/generator_lowering.py',
}
#: The function of each file whose terms or shape the proof uses.
FUNCTIONS = {'maker': 'py_gen_make', 'caller': '_arguments_fill_the_frame'}
NUMBERS = ('given', 'bound', 'count')
PACKED = {'len(runtime_args)': 'given', 'source_frame_count': 'bound', 'len(frame_names)': 'count'}


def term(node, names):
    """A number that a part of the word gives."""
    if isinstance(node, ast.Name) and node.id in names:
        return node.id
    if isinstance(node, ast.Constant) and type(node.value) is int and node.value >= 0:
        return str(node.value)
    require(isinstance(node, ast.BinOp), 'term ' + ast.unparse(node))
    left = term(node.left, names)
    if isinstance(node.op, ast.RShift):
        require(isinstance(node.right, ast.Constant), 'shift')
        return f'{left} // {1 << node.right.value}'
    if isinstance(node.op, ast.BitAnd):
        require(isinstance(node.right, ast.Constant) and node.right.value & (node.right.value + 1) == 0, 'mask')
        return f'{left} % {node.right.value + 1}'
    require(isinstance(node.op, ast.Add), 'operation ' + ast.unparse(node))
    return f'{left} + {term(node.right, names)}'


def packed(node):
    """``a | b << n | ...`` as a sum. Each number is below its field: the
    digest has the comparison."""
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.BitOr):
        return packed(node.left) + ' + ' + packed(node.right)
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.LShift):
        require(isinstance(node.right, ast.Constant), 'shift')
        return f'{1 << node.right.value} * {packed(node.left)}'
    name = PACKED.get(ast.unparse(node))
    require(name is not None, 'packed number ' + ast.unparse(node))
    return name


def assigned(function, name):
    found = [node for node in ast.walk(function) if isinstance(node, (ast.Assign, ast.AnnAssign))
             and ast.unparse(node.target if isinstance(node, ast.AnnAssign) else node.targets[0]) == name and node.value is not None]
    return found


def hidden(node, field):
    value = getattr(node, field)
    setattr(node, field, ast.Constant(0))
    return value


def fills(loop):
    """The end of a loop that writes one value into each cell, and that value."""
    test = loop.test
    require(isinstance(test, ast.Compare) and ast.unparse(test.left) == 'index' and isinstance(test.ops[0], ast.Lt), 'loop of cells')
    store, step = loop.body
    require(ast.unparse(step) == 'index = index + 1', 'next cell')
    call = store.value
    require(ast.unparse(call.func) == 'store_ptr' and ast.unparse(call.args[0]) == 'cells' and ast.unparse(call.args[1]) == 'index * C_POINTER_SIZE',
            'store into a cell')
    value = {'none': '1', 'null()': '0'}.get(ast.unparse(call.args[2]))
    require(value is not None, 'value of a cell')
    test.comparators[0], end = ast.Constant(0), term(test.comparators[0], NUMBERS)
    call.args[2] = ast.Constant(0)
    return end, value


def project(texts=None):
    functions, trees = {}, {}
    for role, path in SOURCES.items():
        text = (texts or {}).get(role)
        trees[role] = ast.parse(path.read_text(encoding='utf-8') if text is None else text)
        found = [node for node in trees[role].body if isinstance(node, ast.FunctionDef) and node.name == FUNCTIONS[role]]
        require(len(found) == 1, FUNCTIONS[role])
        functions[role] = found[0]
        if ast.get_docstring(found[0]) is not None:
            found[0].body = found[0].body[1:]
    terms = {}
    words = assigned(trees['caller'], 'shape')
    require(len(words) == 1, 'packed word')
    terms['shape'] = packed(words[0].value)
    maker = functions['maker']
    for name in NUMBERS:
        found = assigned(maker, name)
        require(len(found) == 1, name)
        terms[name] = term(hidden(found[0], 'value'), ('shape',))
    copies = [node for node in ast.walk(maker) if isinstance(node, ast.Call) and ast.unparse(node.func) == 'pcc_gc_share_run']
    require(len(copies) == 1 and ast.unparse(copies[0].args[2]) == '1' and ast.unparse(copies[0].args[3]) == 'cells', 'copy of the arguments')
    terms['copied'] = term(copies[0].args[1], NUMBERS)
    copies[0].args[1] = ast.Constant(0)
    begin = [node for node in assigned(maker, 'index') if isinstance(node, ast.AnnAssign)]
    require(len(begin) == 1, 'first cell')
    terms['begin'] = term(hidden(begin[0], 'value'), NUMBERS)
    loops = [node for node in maker.body if isinstance(node, ast.While)]
    require(len(loops) == 2, 'two loops')
    (terms['first_end'], terms['first_value']), (terms['second_end'], terms['second_value']) = map(fills, loops)
    allocations = [node for node in ast.walk(maker) if isinstance(node, ast.Call) and ast.unparse(node.func) == 'pcc_gc_alloc']
    size = allocations[0].args[0]
    require(len(allocations) == 1 and isinstance(size, ast.BinOp) and isinstance(size.op, ast.Add)
            and ast.unparse(size.left) == 'PYINLINEGENOBJECT_ITEMS_OFFSET' and isinstance(size.right, ast.BinOp)
            and isinstance(size.right.op, ast.Mult) and ast.unparse(size.right.right) == 'C_POINTER_SIZE', 'size of the object')
    terms['room'] = term(size.right.left, NUMBERS)
    size.right.left = ast.Constant(0)
    lengths = [node for node in ast.walk(maker) if isinstance(node, ast.Call) and ast.unparse(node.func) == 'store_i64'
               and ast.unparse(node.args[1]) == 'PYINLINEGENOBJECT_LENGTH_OFFSET']
    require(len(lengths) == 2 and ast.unparse(lengths[0].args[2]) == '0', 'length of the frame')
    terms['length'] = term(lengths[1].args[2], NUMBERS)
    lengths[1].args[2] = ast.Constant(0)
    return terms, {FUNCTIONS[role]: digest(node) for role, node in functions.items()}


LOCKS = {
    'py_gen_make': 'd6fb219840e4ebd0e8f4f8aee3f8f8bcfa9c2fea6f1a077da0d49e2f43f06e02',
    '_arguments_fill_the_frame': 'a13b41921f995fe9b90afd4c19162425034cbc75e95d6dfd1e88328f56b397c2',
}

TEMPLATE = '''"""The cells of a new generator's frame, projected from py_gen_make.

Generated by python -m pcc.proof.extract_frame_cells. Do not edit.
"""
from __future__ import annotations
from pcc.proof.prelude import monus
from pcc.proof.runtime import Nat
from pcc.proof.set_words import upto


def shape(given: Nat, bound: Nat, count: Nat) -> Nat:
    """The word that the codegen passes."""
    return {shape}


def given_of(shape: Nat) -> Nat:
    return {given}


def bound_of(shape: Nat) -> Nat:
    return {bound}


def count_of(shape: Nat) -> Nat:
    return {count}


def argument_cells(given: Nat, bound: Nat, count: Nat) -> list[Nat]:
    """The cells that get an argument, each with an owner of its own."""
    return upto(0, {copied})


def local_cells(given: Nat, bound: Nat, count: Nat) -> list[Nat]:
    return upto({begin}, monus({first_end}, {begin}))


def operand_cells(given: Nat, bound: Nat, count: Nat) -> list[Nat]:
    """The loop goes on where the one before ended."""
    return upto({first_end}, monus({second_end}, {first_end}))


def in_a_local() -> Nat:
    """What such a cell holds: 0 for NULL, 1 for None."""
    return {first_value}


def in_an_operand() -> Nat:
    return {second_value}


def room(given: Nat, bound: Nat, count: Nat) -> Nat:
    """The cells that the new object has."""
    return {room}


def length(given: Nat, bound: Nat, count: Nat) -> Nat:
    """The number of cells that the collector and the release visit."""
    return {length}
'''


def translate(texts=None):
    terms, digests = project(texts)
    changed = [name for name, value in digests.items() if LOCKS.get(name) != value]
    require(not changed, 'changed since the review: ' + ', '.join(changed))
    return TEMPLATE.format(**terms)


if __name__ == '__main__':
    if '--locks' in sys.argv[1:]:
        for name, value in project()[1].items():
            print(f'    {name!r}: {value!r},')
    else:
        print(translate(), end='')
