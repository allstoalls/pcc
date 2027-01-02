"""Project how the runtime finds a thread-local variable on macOS.

``pcc/ir/optimization/lone_tls_address.py`` replaces each lookup with a few
blocks: they read ``pcc_sole_thread``, and may take the address from an
ordinary word or write it there. This translator follows every way through
these blocks and prints ``pcc/proof/lone_tls_source.py``: the address that a
lookup gives, whether it writes the word, and what it writes.

It is trusted. A digest covers the functions that put the blocks into a
module. After a change there, review them and run this module with ``--locks``.
"""
from __future__ import annotations

import ast
from pathlib import Path
import re
import sys

from pcc.ir.optimization import lone_tls_address
from pcc.proof.extract_keyword_words import digest, require

SOURCE = Path(lone_tls_address.__file__)
LOCKED = ('_keep_in_function', 'lone_tls_address_text')
LOAD = re.compile(r'  %(\S+) = load (i32|ptr), ptr @(\S+), align \d')
TEST = re.compile(r'  %(\S+) = icmp (?:eq i32 %(\S+), 1|ne ptr %(\S+), null)')
FIND = re.compile(r'  %(\S+) = call ptr \(ptr\) @(\S+)\(ptr @(\S+)\)')
KEEP = re.compile(r'  store ptr %(\S+), ptr @(\S+), align \d')
FORK = re.compile(r'  br i1 %(\S+), label %(\S+), label %(\S+)')
JUMP = re.compile(r'  br label %(\S+)')
PHI = re.compile(r'  %(\S+) = phi ptr (.*)')
EDGE = re.compile(r'\[ %(\S+), %(\S+) \]')


def choice(test, yes, no):
    if yes == no:
        return yes
    if (yes, no) == ('True', 'False'):
        return test if test != 'known' else 'not known == 0'
    if test == 'known':
        return f'({no} if known == 0 else {yes})'
    return f'({yes} if {test} else {no})'


def follow(blocks, name, before, values, wrote, steps=0):
    """The answer and the written value of the ways from ``name`` on, as two expressions."""
    require(steps < 8 and name in blocks, 'way of a lookup')
    values = dict(values)
    lines = blocks[name]
    for index, line in enumerate(lines):
        line = line.rstrip('\n')
        if match := LOAD.fullmatch(line):
            result, _kind, cell = match.groups()
            if cell == lone_tls_address.WORD:
                values[result] = 'again' if 'word' in values.values() else 'word'
            else:
                require(cell == lone_tls_address.KNOWN + 'v', 'word of another variable')
                values[result] = 'known'
        elif match := TEST.fullmatch(line):
            values[match.group(1)] = values[match.group(2) or match.group(3)]
        elif match := FIND.fullmatch(line):
            require(match.groups()[1:] == (lone_tls_address.LOOKUP, 'v'), 'resolver')
            values[match.group(1)] = 'own'
        elif match := KEEP.fullmatch(line):
            require(match.group(2) == lone_tls_address.KNOWN + 'v' and wrote is None, 'write')
            wrote = values[match.group(1)]
        elif match := PHI.fullmatch(line):
            require(match.group(1) == 'r' and index + 1 == len(lines), 'end of a lookup')
            sources = {block: value for value, block in EDGE.findall(match.group(2))}
            return values[sources[before]], 'False' if wrote is None else 'True', wrote
        elif match := FORK.fullmatch(line):
            require(index + 1 == len(lines), 'end of a block')
            test, yes, no = match.groups()
            answers = [follow(blocks, target, name, values, wrote, steps + 1) for target in (yes, no)]
            values_written = {answer[2] for answer in answers} - {None}
            require(len(values_written) <= 1, 'two written values')
            return (choice(values[test], answers[0][0], answers[1][0]), choice(values[test], answers[0][1], answers[1][1]),
                    values_written.pop() if values_written else None)
        elif match := JUMP.fullmatch(line):
            require(index + 1 == len(lines), 'end of a block')
            return follow(blocks, match.group(1), name, values, wrote, steps + 1)
        else:
            require(False, 'line ' + line)
    require(False, 'block without an end')


def project(made=None, text=None):
    blocks = dict((made or lone_tls_address.lookup_blocks)('p.', 'v', 'r'))
    answer, writes, written = follow(blocks, '', '', {}, None)
    require(written is not None, 'a lookup that writes')
    tree = ast.parse(SOURCE.read_text(encoding='utf-8') if text is None else text)
    functions = {node.name: node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name in LOCKED}
    require(len(functions) == len(LOCKED), 'functions')
    return {'answer': answer, 'writes': writes, 'written': written}, {name: digest(functions[name]) for name in LOCKED}


LOCKS = {
    '_keep_in_function': 'f0b4429dbc50920066213e3cffc8a7e99acae47b4214833a169d898ad9ce15de',
    'lone_tls_address_text': '2781a0ff8222600f170ca316ce2a1ef11f3c4fdda1a0a3cfcac9441577e9fdd1',
}

TEMPLATE = '''"""How the runtime finds a thread-local variable on macOS.

Written by ``python -m pcc.proof.extract_lone_tls``. Do not edit: change
pcc/ir/optimization/lone_tls_address.py and write it again.
"""
from __future__ import annotations

from pcc.proof.runtime import Bool, Nat


def answer(word: Bool, again: Bool, known: Nat, own: Nat) -> Nat:
    """The address that a lookup gives. ``word`` and ``again``: whether
    pcc_sole_thread was 1 at its first and at its second read; ``known``: the
    kept address or 0; ``own``: what the resolver gives to this thread."""
    return {answer}


def writes(word: Bool, again: Bool, known: Nat) -> Bool:
    """Whether the lookup keeps an address."""
    return {writes}


def written(own: Nat) -> Nat:
    """The address that it keeps."""
    return {written}
'''


def translate(made=None, text=None):
    terms, digests = project(made, text)
    changed = [name for name, value in digests.items() if LOCKS.get(name) != value]
    require(not changed, 'changed since the review: ' + ', '.join(changed))
    return TEMPLATE.format(**{name: term[1:-1] if term.startswith('(') and term.endswith(')') else term for name, term in terms.items()})


if __name__ == '__main__':
    if '--locks' in sys.argv[1:]:
        for name, value in project()[1].items():
            print(f'    {name!r}: {value!r},')
    else:
        print(translate(), end='')
