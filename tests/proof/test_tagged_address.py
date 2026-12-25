"""A raw-memory operation reads at the address that a word of unknown type holds."""
import re
from pathlib import Path

import pytest

from pcc.frontends.python.pipeline import compile_python
from pcc.proof import tagged_address
from pcc.proof.session import CheckError, Session
from tests.proof.support import confirm_natively

PROOF = tagged_address.__file__


def test_the_theorems_check():
    Session().check_file(PROOF)
    confirm_natively(PROOF)


@pytest.mark.parametrize('old,new,theorem', [
    ('return word // 2\n', 'return word\n', 'boxed'),
    ('return 2 * address + 1', 'return 2 * address', 'boxed'),
    ('return word % 2 == 1', 'return word % 2 == 0', 'boxed'),
])
def test_another_decoding_has_no_proof(tmp_path, old, new, theorem):
    text = Path(PROOF).read_text(encoding='utf-8')
    assert text.count(old) == 1
    changed = tmp_path / 'changed_address.py'
    changed.write_text(text.replace(old, new), encoding='utf-8')
    with pytest.raises(CheckError) as error:
        Session(roots=[str(tmp_path)]).check_file(str(changed))
    body = text[:text.index('def ' + theorem)].count('\n') + 1
    assert body <= error.value.line <= body + 5


def run_word(lines, word):
    """The address operand of the call, as the emitted instructions compute it from ``word``."""
    values = {}

    def value(text):
        return values[text] if text in values else int(text)

    for line in lines:
        name, op, rest = re.fullmatch(r'\s*(%\S+) = (\S+) (.*)', line).groups()
        if op == 'ptrtoint':
            values[name] = word
        elif op == 'inttoptr':
            return value(rest.split()[1])
        elif op == 'select':
            chosen, yes, no = re.fullmatch(r'i1 (\S+), i64 (\S+), i64 (\S+)', rest).groups()
            values[name] = value(yes if value(chosen) else no)
        else:
            left, right = re.fullmatch(r'(?:ne )?i64 (\S+), (\S+)', rest).groups()
            values[name] = {'and': int.__and__, 'ashr': int.__rshift__, 'icmp': int.__ne__}[op](value(left), value(right))


@pytest.mark.parametrize('operation', ['strlen(base)', 'load_i8(base, 0)'])
def test_the_emitted_conversion_is_the_model(tmp_path, operation):
    source = tmp_path / 'reader.py'
    source.write_text(f'from pcc.unsafe import load_i8, strlen\ndef read(base):\n    return {operation}\n', encoding='utf-8')
    output = tmp_path / 'reader.ll'
    compile_python(str(source), str(output), emit_llvm_only=True, python_library=True, backend='self',
                   ir_scaffold_mode='on')
    body = output.read_text(encoding='utf-8').split('@user_reader_read(', 1)[1].split('\n}', 1)[0]
    lines = [line for line in body.splitlines() if line.lstrip().startswith('%unsafe.dyn.')]
    assert len(lines) == 6
    for address in (0, 1, 2, 4093, 4096, 0x7FFFF66AE05B, 2 ** 62 - 1):
        word = tagged_address.tagged(address)
        assert run_word(lines, word) == tagged_address.decoded(word) == address
    for pointer in (0, 8, 0x7FFFF7E938D0):
        assert run_word(lines, pointer) == tagged_address.decoded(pointer) == pointer
