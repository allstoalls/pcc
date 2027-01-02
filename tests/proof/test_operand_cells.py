"""The cells of operands: the code generator against the proof."""
from pathlib import Path
import random

import pytest

from pcc.frontends.python.codegen.operand_cells import OperandCells
from pcc.proof import extract_operand_cells as extract
from pcc.proof import operand_cells as model
from pcc.proof.session import CheckError, Session
from pcc.proof.source_shape import Unsupported
from tests.proof.support import confirm_natively

PROOF = Path(extract.__file__).parent

#: The theorem as it is to be read, so a weaker one fails here.
CLAIM = '''
from pcc.proof.operand_cells import End, GiveBack, Move, Over, after, born, given, never_given, through
from pcc.proof.prelude import Eq, Refl
from pcc.proof.runtime import Bool, Fn, Nat


def nobody_else_gets_the_cell(moves: list[Move], ended: Fn[Nat, Bool], count: Nat, cursor: Nat) -> Eq[
        given(through(moves, born(ended, count, cursor))), False]:
    return never_given(moves, ended, count, cursor)


def an_end_is_the_only_way_out(ended: Fn[Nat, Bool]) -> Eq[through([End(0), GiveBack(0, 9)], born(ended, 0, 0)), Over()]:
    return Refl()
'''


def test_the_translation_is_that_of_the_source():
    assert (PROOF / "operand_cells_source.py").read_text("utf-8") == extract.translate()


def test_the_theorem_checks_and_says_what_it_should():
    proof = str(PROOF / "operand_cells.py")
    Session().check_file(proof)
    confirm_natively(proof)
    Session()._check_source("<claim>", "claim", CLAIM)


def changed(tmp_path, path, old, new):
    text = path.read_text("utf-8")
    assert text.count(old) == 1, (old, text.count(old))
    other = tmp_path / path.name
    other.write_text(text.replace(old, new), "utf-8")
    return other


@pytest.mark.parametrize("old,new", [
    ("while cursor > start and self.ended[cursor - 1] and", "while cursor > start and"),
    ("while cursor > start and self.ended[cursor - 1] and", "while cursor > start and not self.ended[cursor - 1] and"),
    ("        self.ended[index] = False\n", "        self.ended[index] = True\n"),
    ("self.ended.append(False)", "self.ended.append(True)"),
    ("            if not self.ended[index]:\n", "            if self.ended[index]:\n"),
])
def test_another_stack_has_no_proof(tmp_path, old, new):
    source = extract.translate(changed(tmp_path, extract.CELLS, old, new))
    assert source != extract.translate()
    session = Session()
    session._check_source("<changed>", "pcc.proof.operand_cells_source", source)
    with pytest.raises(CheckError) as error:
        session.load("pcc.proof.operand_cells")
    assert Path(error.value.path).name == "operand_cells.py"


@pytest.mark.parametrize("file,old,new", [
    ("cells", "        self.cursor = index + 1\n", "        self.cursor = index\n"),
    ("cells", "        self.cursor = len(self.cells)\n", ""),
    ("cells", "                del self.ended[index]\n", ""),
    ("cells", "for index in range(self.cursor - 1, start - 1, -1):", "for index in range(start, self.cursor):"),
    ("cells", "            cursor -= 1\n", "            cursor -= 2\n"),
    ("cells", "self.cells[cursor - 1] is not result", "self.cells[cursor] is not result"),
    ("calls", "            cells.add(slot)\n", "            pass\n"),
    ("calls", "            slot = cells.take()\n", "            slot = cells.cells[0]\n"),
    ("calls", "            cells.note_end(slot)\n", "            cells.ended = []\n"),
])
def test_any_other_change_is_refused(tmp_path, file, old, new):
    with pytest.raises(Unsupported):
        extract.translate(**{file: changed(tmp_path, getattr(extract, file.upper()), old, new)})


def test_the_model_runs_as_the_generator_does():
    """Every cell of random runs: where it is, and that no second owner gets it."""
    chance = random.Random(7)
    for _ in range(300):
        cells = OperandCells(None, None)
        owners = {}  # cell -> what the proof knows of its owner
        open_starts = []
        for _ in range(chance.randrange(1, 40)):
            move = None
            kind = chance.choice(["take", "take", "end", "end", "open", "give", "statement"])
            if kind == "take":
                ended, count, cursor = list(cells.ended), len(cells.cells), cells.cursor
                slot = cells.take()
                if slot is None:
                    slot = object()
                    cells.add(slot)
                assert id(slot) not in owners or not isinstance(owners[id(slot)][1], model.Has)
                move = model.Take()
                fresh = model.born(lambda j, ended=ended: ended[j], count, cursor)
            elif kind == "end":
                place = chance.randrange(len(cells.cells) + 1)
                if place == len(cells.cells):
                    cells.note_end(object())
                    continue
                cells.note_end(cells.cells[place])
                move = model.End(place)
            elif kind == "open":
                open_starts.append(cells.cursor)
                continue
            elif open_starts:
                start = open_starts.pop()
                if kind == "give":
                    result = chance.choice([None, *cells.cells])
                    place = cells.cells.index(result) if result is not None else len(cells.cells) + 5
                    cells.give_back(start, result)
                    move = model.GiveBack(start, place)
                else:
                    cells.end_statement(start, 0)
                    move = model.EndStatement(start)
            else:
                continue
            owners = {key: (slot, model.after(move, state)) for key, (slot, state) in owners.items()}
            if kind == "take":
                owners[id(slot)] = (slot, fresh)
            for slot, state in owners.values():
                assert not model.given(state)
                if isinstance(state, model.Has):
                    assert cells.cells[state.place] is slot and not cells.ended[state.place]
                    assert (state.count, state.cursor) == (len(cells.cells), cells.cursor)
                    assert [state.ended(j) for j in range(state.count)] == cells.ended
                elif isinstance(state, model.Away):
                    assert all(slot is not other for other in cells.cells)
