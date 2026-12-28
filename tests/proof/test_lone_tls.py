"""The kept address of a thread-local variable: the blocks of a lookup against the proof."""
from pathlib import Path

import pytest

from pcc.ir.optimization.lone_tls_address import lookup_blocks
from pcc.proof import extract_lone_tls as extract
from pcc.proof.extract_keyword_words import Unsupported
from pcc.proof.session import CheckError, Session
from tests.proof.support import confirm_natively

PROOF = Path(extract.__file__).parent


def altered(old, new):
    """The blocks of a lookup, with one line changed."""
    def made(p, variable, result):
        blocks = lookup_blocks(p, variable, result)
        assert sum(line == old for _name, lines in blocks for line in lines) == 1, old
        return [(name, [new if line == old else line for line in lines]) for name, lines in blocks]
    return made


def test_the_projection_is_current():
    assert (PROOF / 'lone_tls_source.py').read_text() == extract.translate()


def test_the_theorems_check():
    proof = str(PROOF / 'lone_tls.py')
    Session().check_file(proof)
    confirm_natively(proof)


#: The theorem as it is to be read. A weaker one fails here.
CLAIMS = '''
from pcc.proof.lone_tls import Process, Run, State, finds_its_own
from pcc.proof.lone_tls_source import answer
from pcc.proof.prelude import Eq
from pcc.proof.runtime import Bool, Nat


def start() -> Process:
    return State(1, True, False, lambda _: False, 0)


def an_address_is_the_threads_own(v: Process, run: Run[start(), v], t: Nat, again: Bool) -> Eq[answer(v.saw(t), again, v.known, t + 1), t + 1]:
    return finds_its_own(v, run, t, again)
'''


def test_the_theorem_says_that_an_address_is_the_threads_own():
    Session()._check_source('<claims>', 'claims', CLAIMS)


READ = '  br i1 %p.alone, label %p.read, label %p.find\n'
HAS = '  br i1 %p.has, label %p.done, label %p.find\n'
STILL = '  br i1 %p.still, label %p.keep, label %p.done\n'
WAYS = '  %r = phi ptr [ %p.known, %p.read ], [ %p.found, %p.find ], [ %p.found, %p.keep ]\n'


@pytest.mark.parametrize('old,new', [
    # The kept address is read whatever the word says.
    (READ, '  br i1 %p.alone, label %p.read, label %p.read\n'),
    (READ, '  br i1 %p.alone, label %p.find, label %p.read\n'),
    # A null is taken for an address.
    (HAS, '  br i1 %p.has, label %p.find, label %p.done\n'),
    # The address is written while other threads may run.
    (STILL, '  br i1 %p.still, label %p.keep, label %p.keep\n'),
    (STILL, '  br i1 %p.still, label %p.done, label %p.keep\n'),
])
def test_a_wrong_way_has_no_proof(old, new):
    generated = extract.translate(altered(old, new))
    assert generated != extract.translate()
    session = Session()
    session._check_source('<altered lookup>', 'pcc.proof.lone_tls_source', generated)
    with pytest.raises(CheckError) as error:
        session.load('pcc.proof.lone_tls')
    assert Path(error.value.path).name == 'lone_tls.py'


@pytest.mark.parametrize('old,new', [
    ('  %p.word = load i32, ptr @pcc_counts_alone, align 4\n', '  %p.word = load i32, ptr @pcc_sole_thread, align 4\n'),
    ('  %p.known = load ptr, ptr @pcc.tls.known.v, align 8\n', '  %p.known = load ptr, ptr @pcc.tls.known.w, align 8\n'),
    ('  store ptr %p.found, ptr @pcc.tls.known.v, align 8\n', '  store atomic ptr %p.found, ptr @pcc.tls.known.v release, align 8\n'),
    (WAYS, WAYS.replace('phi ptr', 'select ptr')),
])
def test_another_line_asks_for_a_review(old, new):
    with pytest.raises(Unsupported):
        extract.translate(altered(old, new))


def test_a_change_of_the_step_asks_for_a_review():
    text = extract.SOURCE.read_text(encoding='utf-8')
    old = '    if not is_darwin_module(ir_text):\n'
    assert text.count(old) == 1
    with pytest.raises(Unsupported):
        extract.translate(text=text.replace(old, '    if False:\n'))
