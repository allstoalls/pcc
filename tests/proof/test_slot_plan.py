"""The optimizer's check of a promotion to registers against its proof."""
from pathlib import Path
import random

import pytest

from pcc.ir.optimization import mem2reg
from pcc.ir.optimization.indexed_slots import _ids_resolved
from pcc.proof import extract_slot_plan as extract
from pcc.proof import slot_check as check
from pcc.proof import slot_plan as proof
from pcc.proof import slot_values as values
from pcc.proof.session import CheckError, Session
from pcc.proof.source_shape import Unsupported
from tests.proof.support import confirm_natively

PROOF = Path(extract.__file__).parent

#: The theorem as it is to be read, so a weaker one fails here.
CLAIM = '''
from pcc.proof.prelude import And, Eq
from pcc.proof.runtime import Fn, Nat
from pcc.proof.slot_plan import Checked, Function, Input, Inside, Place, Promotion, planned, program, same_function
from pcc.proof.slot_values import after_it, before_it, way_with, way_without


def the_same(f: Function, g: Promotion, accepted: Checked[f, g], ssa: Input[f, g], tells: Fn[list[Nat], Nat, Nat], goes: Fn[list[Nat], Place],
             env: Fn[Nat, Nat], rounds: Nat) -> And[
        Eq[way_with(program(f), tells, goes, env, Inside(f.entry, 0), rounds),
           way_without(program(f), planned(f, g), tells, goes, env, Inside(f.entry, 0), rounds)],
        Eq[before_it(program(f), tells, env, way_with(program(f), tells, goes, env, Inside(f.entry, 0), rounds)).seen,
           after_it(program(f), planned(f, g), tells, env, way_without(program(f), planned(f, g), tells, goes, env, Inside(f.entry, 0), rounds)).seen]]:
    return same_function(f, g, accepted, ssa, tells, goes, env, rounds)
'''


def test_the_optimizer_checks_as_the_proof_says():
    extract.validate()


def test_the_theorem_checks_and_says_what_it_should():
    Session().check_file(str(PROOF / "slot_plan.py"))
    confirm_natively(str(PROOF / "slot_plan.py"))
    Session()._check_source("<claim>", "claim", CLAIM)


def changed(path, old, new):
    text = path.read_text("utf-8")
    assert text.count(old) == 1, (old, text.count(old))
    return text.replace(old, new)


@pytest.mark.parametrize("old,new", [
    # A load that got another value, a block before that leaves another one, a block entered with two.
    ("accessed(rest, Has(left), expects) if left == value else Wrong()", "accessed(rest, Has(left), expects)"),
    ("asks(ends, reachable, value, rest, starts) if left == value(before) else Stops()", "asks(ends, reachable, value, rest, starts)"),
    ("unwritten, entering, rest) if had == value else Refused()", "unwritten, entering, rest)"),
    # A value asked for where nothing was written, in front of a handler, or from a block that is not asked.
    ("apart(block) or block == entry and (not value == unwritten)", "apart(block)"),
    ("Refused() if apart(block) or block == entry and", "Refused() if block == entry and"),
    ("[Wants(before, value(before)), *starts] if reachable(before) else starts", "starts"),
    ("accessed(rest, Has(value), [value, *expects])", "accessed(rest, Has(value), expects)"),
    # A second PHI for a block, blocks that lead out of their set, a name that stands for something else.
    ("block == entry or apart(block) or known_at(entering(block))", "block == entry or apart(block)"),
    ("member(block) or none_of(member, befores(block))", "member(block) or not none_of(member, befores(block))"),
    ("final(name) == final(replacements(name)) and ", ""),
])
def test_a_weaker_check_has_no_proof(old, new):
    session = Session()
    session._check_source("<changed>", "pcc.proof.slot_check", changed(PROOF / "slot_check.py", old, new))
    with pytest.raises(CheckError) as error:
        session.load("pcc.proof.slot_plan")
    assert Path(error.value.path).name == "slot_plan.py"


@pytest.mark.parametrize("file,old,new", [
    ("text", "                    if end[block] != value:\n                        return None\n", ""),
    ("text", "            if ends[before] != arriving[before]:\n                    return False\n", "            pass\n"),
    ("text", "if block in apart or block == entry and value != unwritten:", "if block in apart:"),
    ("text", "    if accesses is None or not _closed(reachable, predecessors) or not _closed(apart, predecessors):\n",
     "    if accesses is None or not _closed(reachable, predecessors):\n"),
    ("text", 'None if indexed else "undef"):\n            return None\n', 'None if indexed else "undef"):\n            pass\n'),
    ("text", '    if not _names_resolved(plan["replacements"], replacements):\n        return None\n', ""),
    ("indexed", " or not _ids_resolved(plan[\"replacements\"], mapping)", ""),
    ("indexed", "len(seed.value_names), unsafe)", "len(seed.value_names), set())"),
])
def test_any_other_check_is_refused(tmp_path, file, old, new):
    other = tmp_path / "changed.py"
    other.write_text(changed(getattr(extract, file.upper()), old, new), "utf-8")
    with pytest.raises(Unsupported):
        extract.validate(**{file: other})


# -- functions made by chance ----------------------------------------------------------

UNDEFINED = 999
FIRST_PHI = 5000


class Made:
    """A function in SSA form with slots, as the optimizer sees it and as the proof does."""

    def __init__(self, chance, blocks, slots):
        self.chance, self.count, self.slots = chance, blocks, slots
        self.successors = {0: [chance.randrange(1, blocks) for _ in range(chance.choice([1, 2, 2]))]}
        for block in range(1, blocks):
            self.successors[block] = [chance.randrange(1, blocks) for _ in range(chance.choice([0, 1, 1, 2, 2]))]
        self.predecessors = {block: [] for block in range(blocks)}
        for block, after in self.successors.items():
            for other in after:
                self.predecessors[other].append(block)
        order = mem2reg._reverse_postorder(0, self.successors)
        self.reachable = set(order)
        idom = mem2reg._immediate_dominators(order, self.predecessors, self.reachable)
        self.frontiers = mem2reg._dominance_frontiers(order, self.predecessors, idom, self.reachable)
        self.children = mem2reg._dominator_children(order, idom, 0)
        self.code = {block: [] for block in range(blocks)}
        self.old_phis = {block: {} for block in range(blocks)}
        self.at_end = {}
        self.next_name = 1
        pending = [(0, [1000, 1001, 1002])]
        while pending:
            block, names = pending.pop()
            names = list(names)
            if len(set(self.predecessors[block])) > 1 and chance.random() < 0.5:
                names.append(self.name())
                self.old_phis[block][names[-1]] = {}
            for _ in range(chance.randrange(5)):
                self.instruct(block, names)
            self.code[block].append(values.Step([chance.choice(names)], lambda y: False))
            self.at_end[block] = names
            pending.extend((child, names) for child in self.children[block])
        for block, phis in self.old_phis.items():
            for name in phis:
                phis[name] = {p: chance.choice(self.at_end[p]) for p in self.predecessors[block] if p in self.reachable}

    def name(self):
        self.next_name += 1
        return self.next_name

    def instruct(self, block, names):
        kind, slot = self.chance.choice(["step", "store", "store", "load", "load"]), "s" + str(self.chance.randrange(self.slots))
        if kind == "store":
            self.code[block].append(values.Store(slot, self.chance.choice(names)))
            return
        name = self.name()
        if kind == "load":
            self.code[block].append(values.Load(slot, name))
        else:
            self.code[block].append(values.Step([self.chance.choice(names), self.chance.choice(names)], lambda y, name=name: y == name))
        names.append(name)

    def uses(self):
        found = {}
        for block, items in self.code.items():
            for index, item in enumerate(items):
                if isinstance(item, (values.Load, values.Store)):
                    slot = found.setdefault(item.slot, {"type": "i64", "loads": [], "stores": []})
                    if isinstance(item, values.Load):
                        slot["loads"].append((block, index, item.name))
                    else:
                        slot["stores"].append((block, index, item.value))
        return found

    def plan(self):
        return mem2reg.plan_slot_values(
            self.uses(), self.successors, self.predecessors, self.frontiers, self.children, 0, self.reachable, None, set(), FIRST_PHI, set())

    def function(self):
        def took(p):
            return lambda k: lambda q: [ways[p] for ways in self.old_phis[q].values()]

        return proof.Blocks(
            lambda b: self.code.get(b, []), lambda b: self.predecessors.get(b, []), lambda b: lambda k: lambda q: False, took,
            lambda q: lambda y: y in self.old_phis[q], 0, lambda y: y >= FIRST_PHI, UNDEFINED)


def told(value):
    return UNDEFINED if value is None else value


class Read:
    """The plan of the optimizer, for the check and for the proof."""

    def __init__(self, made, plan):
        self.made, self.plan = made, plan
        self.slots = plan["allocas"]
        self.replacement = {name: told(value) for name, value in plan["replacements"].items()}
        self.rows = {slot: [] for slot in self.slots}
        self.slot_of = {}
        for number, (block, slot, name) in enumerate(plan["phi_sequence"]):
            self.rows[slot].append([block, FIRST_PHI + number, {p: told(value) for p, value in plan["incoming"][name]}])
            self.slot_of[FIRST_PHI + number] = slot

    def final(self):
        """Each removed name resolved, or None if they go round in a circle."""
        final = {}
        for name in self.replacement:
            value, turns = name, 0
            while value in self.replacement:
                value, turns = self.replacement[value], turns + 1
                if turns > len(self.replacement):
                    return None
            final[name] = value
        return final if _ids_resolved(self.replacement, final) else None

    def real(self, slot):
        """The optimizer's check, and what it starts from."""
        events = {}
        for block, items in self.made.code.items():
            for index, item in enumerate(items):
                if isinstance(item, (values.Load, values.Store)) and item.slot in self.slots:
                    kind, value = ("load", item.name) if isinstance(item, values.Load) else ("store", item.value)
                    events.setdefault(block, {})[index] = (kind, item.slot, value)
        accesses = mem2reg._slot_accesses(self.slots, events, self.replacement)
        if accesses is None:
            return False
        ends, starts = accesses
        return mem2reg._slot_holds(ends[slot], list(starts[slot]), self.rows[slot], self.made.predecessors, self.made.reachable, set(), 0, UNDEFINED)

    def modelled(self, slot):
        """The same in the words of the proof: what the slot holds on entry to the blocks, or None."""
        ends, starts = {}, []
        for other in self.slots:
            for block, items in self.made.code.items():
                ended = check.accessed(proof.accesses(items, other, lambda y: self.replacement.get(y, 0)), values.Nothing(), [])
                if isinstance(ended, check.Wrong):
                    return None
                if other == slot:
                    ends[block] = ended.end
                    starts.extend(check.Wants(block, value) for value in ended.expects)
        answer = check.holds(
            10000, lambda b: ends[b], lambda b: self.made.predecessors[b], lambda b: b in self.made.reachable, lambda b: False, 0, UNDEFINED,
            [check.Joins(block, value, lambda p, ways=ways: ways.get(p, 0)) for block, value, ways in self.rows[slot]], starts)
        return answer.entering if isinstance(answer, check.Going) else None


def runs_the_same(made, read, final, holding, chance):
    """Both functions for some steps, with instructions that do what ``chance`` says."""
    f = made.function()
    rows = {slot: [check.Joins(block, value, lambda p, ways=ways: ways.get(p, 0)) for block, value, ways in read.rows[slot]] for slot in read.slots}
    g = proof.Promotes(
        lambda y: read.replacement.get(y, 0), lambda y: final.get(y, y), lambda s: rows.get(s, []), lambda b: b in made.reachable, lambda b: False,
        lambda y: read.slot_of.get(y, 0), lambda s: holding[s] if s in holding else (lambda b: values.Nothing()))
    c, p = proof.program(f), proof.planned(f, g)
    salt = chance.randrange(1 << 30)

    def tells(seen):
        return lambda y: hash((salt, tuple(seen[:6]), len(seen), y)) % 7

    def env(y):
        return y

    way = [proof.Inside(0, 0)]
    for _ in range(40):
        here = way[0]
        if isinstance(here, proof.Inside):
            if here.index + 1 < len(made.code[here.block]):
                after = proof.Inside(here.block, here.index + 1)
            else:
                ahead = made.successors[here.block]
                if not ahead:
                    break
                with_slots = values.before_it(c, tells, env, way).seen
                after = proof.Between(here.block, here.index, ahead[hash((salt, tuple(with_slots[:3]))) % len(ahead)])
        else:
            after = proof.Inside(here.target, 0)
        assert c.leads(here)(after)
        way = [after, *way]
    return values.before_it(c, tells, env, way).seen == values.after_it(c, p, tells, env, way).seen


def test_the_check_is_the_one_of_the_proof_and_accepted_plans_read_the_same():
    """Plans of the optimizer, and plans with a mistake made by chance."""
    chance = random.Random(20270102)
    accepted = refused = phis = 0
    for turn in range(400):
        made = Made(chance, chance.randrange(2, 8), 3)
        plan = made.plan()
        if plan is None:
            assert not any(made.uses())
            continue
        read = Read(made, plan)
        phis += len(plan["phi_sequence"])
        if turn % 2:
            # One wrong value: of a load, or of a PHI for one block before.
            places = [(read.replacement, name) for name in read.replacement]
            places += [(ways, p) for rows in read.rows.values() for _, _, ways in rows for p in ways]
            if not places:
                continue
            where, key = chance.choice(places)
            where[key] = chance.choice([*range(1, made.next_name + 1), UNDEFINED, 1000, *range(FIRST_PHI, FIRST_PHI + 3)])
        holding = {slot: read.modelled(slot) for slot in read.slots}
        for slot in read.slots:
            assert read.real(slot) == (holding[slot] is not None)
        final = read.final()
        if final is None or None in holding.values():
            assert turn % 2, "the optimizer's own plan is refused"
            refused += 1
            continue
        accepted += 1
        assert runs_the_same(made, read, final, holding, chance)
    assert accepted > 150 and refused > 80 and phis > 60


def test_a_plan_that_does_not_pass_is_not_given_out(monkeypatch):
    source = """define i64 @pick(i1 %condition) {
entry:
  %slot = alloca i64
  store i64 11, ptr %slot
  br i1 %condition, label %left, label %merge
left:
  store i64 22, ptr %slot
  br label %merge
merge:
  %value = load i64, ptr %slot
  ret i64 %value
}
"""
    assert mem2reg.mem2reg_text(source)[1]
    # A frontier that forgets a join makes the renaming wrong.
    monkeypatch.setattr(mem2reg, "_dominance_frontiers", lambda order, *_: {block: [] for block in order})
    assert mem2reg.mem2reg_text(source) == (source, False)
    monkeypatch.setattr(mem2reg, "_slot_holds", lambda *_: True)
    assert "ret i64 11" in mem2reg.mem2reg_text(source)[0]
