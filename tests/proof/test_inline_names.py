"""The inliner against the proof that a body in the place of its call does the same."""
from pathlib import Path
import random
import re
from zlib import crc32

import pytest

from pcc.ir.optimization.inline import inline_module
from pcc.proof import extract_inline_names as extract
from pcc.proof import inline_names as names
from pcc.proof import spliced_call as proof
from pcc.proof.prelude import Inl
from pcc.proof.session import CheckError, Session
from pcc.proof.slot_values import Has, Nothing
from pcc.proof.source_shape import Unsupported
from tests.proof.support import confirm_natively

PROOF = Path(extract.__file__).parent

#: The theorem as it is to be read, so a weaker one fails here.
CLAIM = '''
from pcc.proof.inline_names import Calling, New, Ssa, body_names, itself, same_call_joined
from pcc.proof.prelude import And, Eq, Inl
from pcc.proof.runtime import Bool, Fn, Nat, Type
from pcc.proof.spliced_call import Call, Program, State, one, place, read, spliced, two


def the_same[Q: Type, P: Type](f: Program[Q], g: Program[P], call: Call[Q, P], fresh: Fn[Nat, Nat], held: Fn[Q, Nat, Bool], have: Fn[P, Nat, Bool],
        theirs: Fn[Nat, Bool], kept: Fn[Nat, Bool], caller: Ssa[Q, f, held], body: Ssa[P, g, have], new: New[fresh, theirs],
        calling: Calling[Q, P, f, g, call, held, have, theirs, kept], stale: Fn[Nat, Nat], tells: Fn[list[list[Nat]], Nat], goes: Fn[list[list[Nat]], Nat],
        start: Q, holds: Fn[Nat, Nat], steps: Nat) -> And[
    Eq[one(spliced(f, g, call, True, itself, body_names(call, fresh)), tells, goes, State(Inl(start), holds, []), steps).at,
       place(two(f, g, call, stale, tells, goes, State(start, holds, []), steps))],
    Eq[one(spliced(f, g, call, True, itself, body_names(call, fresh)), tells, goes, State(Inl(start), holds, []), steps).seen,
       read(two(f, g, call, stale, tells, goes, State(start, holds, []), steps))],
]:
    return same_call_joined(f, g, call, fresh, held, have, theirs, kept, caller, body, new, calling, stale, tells, goes, start, holds, steps)
'''


def test_the_inliner_splices_as_the_proof_says():
    extract.validate()


def test_the_theorem_checks_and_says_what_it_should():
    session = Session()
    session.check_file(str(PROOF / "inline_names.py"))
    session._check_source("<claim>", "claim", CLAIM)
    confirm_natively(str(PROOF / "inline_names.py"))


def changed(path, old, new):
    text = Path(path).read_text("utf-8")
    assert text.count(old) == 1, (old, text.count(old))
    return text.replace(old, new)


@pytest.mark.parametrize("file,old,new", [
    # The PHI takes another value than the one returned, or the caller goes on with the old name.
    ("spliced_call", "            return Put(name, inner(source), Stay())\n", "            return Put(name, source, Stay())\n"),
    ("spliced_call", "            return Put(name, inner(source), Stay())\n", "            return Stay()\n"),
    # A parameter keeps its name, or a name of the body does.
    ("inline_names", "    return lambda x: stands_for(call.passes(x), fresh(x))\n", "    return lambda x: fresh(x)\n"),
    ("inline_names", "    return lambda x: stands_for(call.passes(x), fresh(x))\n", "    return lambda x: stands_for(call.passes(x), x)\n"),
    # The result of a body of one block is not replaced.
    ("inline_names", "    return lambda n: chosen(n == r, place, n)\n", "    return lambda n: n\n"),
])
def test_another_splice_has_no_proof(file, old, new):
    session = Session()
    with pytest.raises(CheckError):
        session._check_source("<changed>", "pcc.proof." + file, changed(PROOF / (file + ".py"), old, new))
        session.load("pcc.proof.inline_names")


@pytest.mark.parametrize("file,old,new", [
    ("inline", "    if len(own) != count:\n        return False\n", ""),
    ("inline", "                if name not in own:\n                    return False\n", "                pass\n"),
    ("inline", "                if occupied.isdisjoint(new_names):\n                    break\n", "                break\n"),
    ("inline", "            while \"%\" + prefix + \".\" in fn_text:\n                counter += 1\n                prefix = f\"inl{counter}\"\n", ""),
    ("inline", "_resolved(value_replacements)), counter", "value_replacements), counter"),
    ("inline", " or not _names_are_its_own(blocks, arg_names)", ""),
    ("mutator", "                    value_renames[inst.result_name] = f\"{prefix}.{inst.result_name}\"\n", "                    pass\n"),
])
def test_any_other_inliner_is_refused(tmp_path, file, old, new):
    other = tmp_path / "changed.py"
    other.write_text(changed(getattr(extract, file.upper()), old, new), "utf-8")
    with pytest.raises(Unsupported):
        extract.validate(**{file: other})


# -- programs made by chance ----------------------------------------------------------------------

class Made:
    """A module in SSA form: ``main`` and functions that it calls, as the text that the inliner gets."""

    def __init__(self, chance):
        self.chance = chance
        self.functions = []
        self.texts = []
        for at in range(chance.choice([1, 2, 3])):
            self.function(f"f{at}", chance.choice([0, 1, 1, 2, 3]), True)
        self.function("main", 2, False)
        self.text = ("declare i64 @source(i64)\n\n" + "\n".join(self.texts)).replace("  ret i64 %gone", "  ret i64 0")

    def function(self, name, parameters, internal):
        chance = self.chance
        self.count, self.lines, self.blocks = 0, [], []
        self.style = chance.choice(["v", "x.", "inl1.", "inl.cfg.1.", "inl.cfg.2.v"])
        known = [self.name() for _ in range(parameters)]
        head = ", ".join("i64 %" + one for one in known)
        self.open("entry")
        known, loops = list(known), 0
        # A function of one block now and then, for the other way to put it in.
        for _ in range(chance.choice([0, 0, 1, 2, 3])):
            self.plain(known)
            kind = chance.random()
            if kind < 0.45:
                self.diamond(known)
            elif kind < 0.7 and not internal or kind < 0.55:
                self.loop(known)
        self.plain(known)
        self.lines.append("  ret i64 " + self.value(known))
        self.close()
        blocks = self.blocks[1:]
        if chance.random() < 0.5:
            chance.shuffle(blocks)
        self.texts.append(f"define {'internal ' if internal else ''}i64 @{name}({head}) {{\n" + "".join(self.blocks[:1] + blocks) + "}\n")
        if internal:
            self.functions.append((name, parameters))

    def name(self):
        self.count += 1
        return self.style + str(self.count)

    def open(self, label):
        self.label, self.lines = label, []

    def close(self):
        self.blocks.append(self.label + ":\n" + "".join(line + "\n" for line in self.lines))

    def value(self, known):
        return "%" + self.chance.choice(known[-6:]) if known and self.chance.random() < 0.85 else str(self.chance.randrange(9))

    def plain(self, known):
        chance = self.chance
        for _ in range(chance.randrange(4)):
            name, kind = self.name(), chance.random()
            if kind < 0.5 and self.functions:
                callee, parameters = chance.choice(self.functions)
                arguments = ", ".join("i64 " + self.value(known) for _ in range(parameters))
                self.lines.append(f"  %{name} = call i64 @{callee}({arguments})")
            elif kind < 0.7:
                self.lines.append(f"  %{name} = call i64 @source(i64 {self.value(known)})")
            else:
                self.lines.append(f"  %{name} = {chance.choice(['add', 'sub', 'xor'])} i64 {self.value(known)}, {self.value(known)}")
            known.append(name)

    def choose(self, known, yes, no):
        asked, truth = self.name(), self.name()
        self.lines += [f"  %{asked} = call i64 @source(i64 {self.value(known)})", f"  %{truth} = icmp eq i64 %{asked}, 0",
                       f"  br i1 %{truth}, label %{yes}, label %{no}"]

    def diamond(self, known):
        yes, no, after = self.name(), self.name(), self.name()
        self.choose(known, yes, no)
        self.close()
        ways = []
        for label in (yes, no):
            self.open(label)
            inside = list(known)
            self.plain(inside)
            if label == yes and self.chance.random() < 0.2:
                self.diamond(inside)
            if self.chance.random() < 0.15:
                self.lines.append("  ret i64 " + self.value(inside))
            else:
                ways.append((self.value(inside), self.label))
                self.lines.append(f"  br label %{after}")
            self.close()
        self.open(after)
        if ways:
            joined = self.name()
            self.lines.append(f"  %{joined} = phi i64 " + ", ".join(f"[ {value}, %{label} ]" for value, label in ways))
            known.append(joined)
        else:
            self.lines.append("  ret i64 %gone")
            self.close()
            self.open(self.name())

    def loop(self, known):
        head, after = self.name(), self.name()
        before, start, carried = self.label, self.value(known), self.name()
        self.lines.append(f"  br label %{head}")
        self.close()
        self.open(head)
        inside = [*known, carried]
        at = len(self.blocks)
        self.plain(inside)
        if self.chance.random() < 0.3:
            self.diamond(inside)
        again = self.value(inside)
        phi = f"  %{carried} = phi i64 [ {start}, %{before} ], [ {again}, %{self.label} ]\n"
        self.choose(inside, head, after)
        self.close()
        for index in range(at, len(self.blocks)):
            if self.blocks[index].startswith(head + ":\n"):
                self.blocks[index] = self.blocks[index].replace(":\n", ":\n" + phi, 1)
        self.open(after)
        known += inside[len(known):]


class Stuck(Exception):
    """More steps than were asked for."""


def run(text, arguments, world):
    """What ``main`` gives, and what ``source`` was asked on the way."""
    functions = {}
    for name, head, rest in re.findall(r"^define [^@]*@([\w.$-]+)\(([^)]*)\)[^{\n]*\{\n(.*?)^\}", text, re.M | re.S):
        blocks, label = {}, None
        for line in rest.splitlines():
            if line and not line.startswith(" "):
                label = line.split(":")[0]
                blocks[label] = []
            elif line.strip():
                blocks[label].append(line.strip())
        functions[name] = re.findall(r"%([\w.$-]+)", head), blocks
    asked, steps = [], 0

    def call(name, values):
        nonlocal steps
        parameters, blocks = functions[name]
        holds = dict(zip(parameters, values, strict=True))

        def value(word):
            return holds[word[1:]] if word.startswith("%") else 0 if word == "undef" else int(word) % 2 ** 64

        before, label = None, next(iter(blocks))
        while True:
            taken = {}
            for line in blocks[label]:
                phi = re.match(r"%([\w.$-]+) = phi i64 (.*)", line)
                if phi:
                    taken[phi[1]] = value(dict((way, word) for word, way in re.findall(r"\[ (\S+), %([\w.$-]+) \]", phi[2]))[before])
            holds.update(taken)
            for line in blocks[label]:
                steps += 1
                if steps > 4000:
                    raise Stuck
                words = line.replace(",", "").split()
                if " = phi " in line:
                    continue
                if words[0] == "ret":
                    return value(words[2])
                if words[0] == "br":
                    goes = words[2] if words[1] == "label" else words[4] if value(words[2]) else words[6]
                    before, label = label, goes[1:]
                    break
                given = words[0][1:]
                if words[2] == "call":
                    name, inside = re.search(r"@([\w.$-]+)\((.*)\)", line).groups()
                    values = [value(one.split()[1]) for one in inside.split(", ") if one]
                    if name == "source":
                        asked.append(values[0])
                        holds[given] = world[len(asked) % len(world)]
                    else:
                        holds[given] = call(name, values)
                elif words[2] == "icmp":
                    left, right = value(words[5]), value(words[6])
                    holds[given] = int({"eq": left == right, "ne": left != right}[words[3]])
                else:
                    left, right = value(words[-2]), value(words[-1])
                    holds[given] = {"add": left + right, "sub": left - right, "xor": left ^ right}[words[2]] % 2 ** 64
            else:
                raise AssertionError(line)

    return call("main", arguments), asked


def test_a_program_asks_and_gives_the_same_with_its_calls_replaced():
    chance = random.Random(20270104)
    ran = several = 0
    for _ in range(1500):
        text = Made(chance).text
        after, was_changed = inline_module(text, include_definitions=True)
        world = [chance.choice([0, 0, 1, 2, 3]) for _ in range(37)]
        arguments = [chance.randrange(5), chance.randrange(5)]
        try:
            before = run(text, arguments, world)
        except Stuck:
            continue
        assert run(after, arguments, world) == before, text
        ran += was_changed
        several += "inl.cfg." in after and ".continuation" in after
    assert ran > 800 and several > 300, (ran, several)


# -- what the theorem asks for, on the same programs ----------------------------------------------------

class Form:
    """A function of the text as the proof has it. A constant is a name too, one that every call passes."""

    def __init__(self, text, name, number):
        found = re.search(r"^define [^@]*@" + re.escape(name) + r"\(([^)]*)\)[^{\n]*\{\n(.*?)^\}", text, re.M | re.S)
        self.parameters = [number(one) for one in re.findall(r"%[\w.$-]+", found[1])]
        self.items, self.ways, self.gives, self.joins, self.calls = {}, {}, {}, {}, {}
        phis, ends, first = {}, {}, {}
        label = None
        for line in found[2].splitlines():
            if line and not line.startswith(" "):
                label, at = line.split(":")[0], 0
                phis[label] = []
                first[label] = (label, 0)
                continue
            words = line.replace(",", "").split()
            if " = phi " in line:
                phis[label].append((number(words[0]), {way: number(word) for word, way in re.findall(r"\[ (\S+), %([\w.$-]+) \]", line)}))
                continue
            here = (label, at)
            at += 1
            if words[0] == "ret":
                self.items[here] = proof.Stops(Has(number(words[2])))
            elif words[0] == "br" and words[1] == "label":
                self.items[here], ends[here] = proof.Goes(), [words[2][1:]]
            elif words[0] == "br":
                self.items[here], ends[here] = proof.Does([number(words[2])], Nothing()), [words[4][1:], words[6][1:]]
            else:
                inside = re.search(r"\((.*)\)", line)
                reads = [number(one.split()[1]) for one in inside[1].split(", ") if one] if inside else [number(one) for one in words[-2:]]
                self.items[here] = proof.Does(reads, Has(number(words[0])))
                if inside:
                    self.calls[here] = re.search(r"@([\w.$-]+)", line)[1], reads, number(words[0])
        self.start = next(iter(self.items))
        for here, item in self.items.items():
            self.ways[here] = [first[to] for to in ends[here]] if here in ends else [] if isinstance(item, proof.Stops) else [(here[0], here[1] + 1)]
            self.joins[here] = [[(name, incoming[here[0]]) for name, incoming in phis[to]] for to in ends[here]] if here in ends else [[]]
        self.before = {here: set() for here in self.items}
        for here, ways in self.ways.items():
            for way in ways:
                self.before[way].add(here)
        # The positions that come before one on every way from the start.
        every = set(self.items)
        self.dominators = {here: {here} if here == self.start else every for here in self.items}
        moved = True
        while moved:
            moved = False
            for here in self.items:
                if here != self.start and self.before[here]:
                    now = set.intersection(*(self.dominators[one] for one in self.before[here])) | {here}
                    moved, self.dominators[here] = moved or now != self.dominators[here], now
        self.held = {}
        for here, others in self.dominators.items():
            held = set(self.parameters) | number.constants
            for other in others:
                if other != here:
                    held |= set(proof.given_by(self.items[other]))
                if other[1] == 0:
                    held |= {name for name, _ in phis[other[0]]}
            self.held[here] = held

    def moves(self, here, way):
        moves = proof.Stay()
        for name, source in reversed(self.joins[here][way % len(self.joins[here])]):
            moves = proof.Put(name, source, moves)
        return moves

    def code(self, call=None):
        def following(here):
            return lambda way: here if here == call or not self.ways[here] else self.ways[here][way % len(self.ways[here])]
        return proof.Code(lambda here: proof.Calls() if here == call else self.items[here], following,
                          lambda here: lambda way: proof.Stay() if here == call or not self.ways[here] else self.moves(here, way))

    def reached(self):
        seen, left = set(), [self.start]
        while left:
            here = left.pop()
            if here not in seen:
                seen.add(here)
                left += self.ways[here]
        return seen


class Numbers(dict):
    """A number for each name, and for each constant."""

    def __init__(self):
        self.constants = set()

    def __call__(self, word):
        if word not in self:
            self[word] = len(self)
            if not word.startswith("%"):
                self.constants.add(self[word])
        return self[word]


def in_form(form, code, held, here_all):
    """``SsaForm``."""
    for q in here_all:
        item = code.item(q)
        assert set(proof.read_by(item)) <= held[q]
        given = set(proof.given_by(item))
        assert not held[q] & given
        for way in range(2):
            moves = code.moves(q)(way)
            assert set(proof.sources(moves)) <= held[q] | given
            assert held[code.next(q)(way)] <= held[q] | given | set(proof.targets(moves))


def test_programs_in_ssa_form_are_what_the_theorem_asks_for_and_run_the_same():
    chance = random.Random(20270105)
    joined = alone = 0
    for _ in range(500):
        text = Made(chance).text
        number = Numbers()
        # Every constant has its number before a function is read.
        for word in re.findall(r"(?<=[\s(])\d+(?=[,)\n ])", text):
            number(word)
        main = Form(text, "main", number)
        sites = [here for here in main.reached() if here in main.calls and main.calls[here][0] != "source"]
        if not sites:
            continue
        site = chance.choice(sorted(sites))
        name, passes, r = main.calls[site]
        other = Numbers()
        other.constants = number.constants
        other.update((word, at) for word, at in number.items() if at in number.constants)
        for _ in range(len(number) - len(other)):
            other[f"unused {len(other)}"] = len(other)
        body = Form(text, name, other)
        f, g = main.code(site), body.code()
        after = (site[0], site[1] + 1)
        passed = {**{c: c for c in number.constants}, **dict(zip(body.parameters, passes))}
        call = proof.Site(lambda x: Has(passed[x]) if x in passed else Nothing(), Has(r), body.start, after)
        theirs, mine, far = set(number.values()), set(other.values()), 10 ** 6
        fresh = lambda x: far + x
        in_form(main, f, main.held, main.reached())
        in_form(body, g, body.held, body.reached())
        # ``CalledIn``.
        kept = main.held[site]
        assert set(passes) <= main.held[site] and r not in kept
        assert body.held[body.start] <= set(passed)
        assert main.held[after] <= kept | {r}
        for p in body.reached():
            written = set(proof.given_by(g.item(p))) | {y for way in range(2) for y in proof.targets(g.moves(p)(way))}
            assert not written & set(passed)
        returns = {item.value.name for p in body.reached() if isinstance(item := g.item(p), proof.Stops)}
        ways = [(True, names.itself)]
        if len(returns) == 1:
            # ``ReturnsIt``.
            (v,) = returns
            ways.append((False, names.with_result(r, names.body_names(call, fresh)(v))))
            for q in main.reached() - {site}:
                given = set(proof.given_by(f.item(q)))
                assert r not in given and (r not in main.held[q] or passed.get(v) not in given)
                for way in range(2):
                    targets = set(proof.targets(f.moves(q)(way)))
                    assert r not in targets and (r not in main.held[f.next(q)(way)] or passed.get(v) not in targets)
        holds = lambda n: 7 * n + 1
        tells = lambda seen: crc32(str(seen).encode()) % 1000003
        goes = lambda seen: crc32(str(seen).encode()) // 7 % 2
        for way, outer in ways:
            new = proof.spliced(f, g, call, way, outer, names.body_names(call, fresh))
            one, two = proof.State(Inl(main.start), holds, []), proof.Outside(proof.State(main.start, holds, []))
            for _ in range(60):
                one = proof.acted(new, tells, goes, one, new.item(one.at))
                two = proof.further(f, g, call, lambda n: 3, tells, goes, two)
                assert one.at == proof.place(two) and one.seen == proof.read(two), text
            joined, alone = joined + way, alone + (not way)
    assert joined > 200 and alone > 100, (joined, alone)
