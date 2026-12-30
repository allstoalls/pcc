"""The second checker: what it accepts, what it refuses, and its independence.

``shadow`` compares both checkers on every other proof test as well.
"""

from __future__ import annotations

import ast
import random
import subprocess
import sys
from pathlib import Path

import pytest

from pcc.proof import recheck
from pcc.proof.__main__ import main
from pcc.proof.certificate import HEADER, certificate_lines
from pcc.proof.kernel import KernelError
from pcc.proof.session import Session
from pcc.proof.terms import App, Const, Field, Lam, Leaf, NatLit, Pi, Sort, Split, Var, With
from tests.proof.support import check

PROOF = Path(recheck.__file__).parent
EDITIONS = Path(__file__).parent / "editions"


def proof_modules():
    library = sorted(PROOF.glob("*.py"))
    checked = [
        path for path in library
        if "from pcc.proof.runtime import" in path.read_text("utf-8") and not path.name.startswith("extract")
    ]
    checked += sorted((EDITIONS / "church_turing").glob("[a-z]*.py"))
    # A certificate holds what a module imports as well, so the modules that no other one imports cover all of them.
    imported = {
        node.module.rpartition(".")[2] for path in checked for node in ast.walk(ast.parse(path.read_text("utf-8")))
        if isinstance(node, ast.ImportFrom) and node.module
    }
    return [path for path in checked if path.stem not in imported]


def session_of(path):
    session = Session(roots=[str(EDITIONS)])
    session.check_file(str(path))
    return session


def test_the_second_checker_shares_no_code():
    tree = ast.parse((PROOF / "recheck.py").read_text("utf-8"))
    imported = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            imported.add(node.module)
    assert imported == {"__future__", "os", "sys"}


@pytest.mark.parametrize("path", proof_modules(), ids=lambda path: path.stem)
def test_exported_proofs_are_accepted(path, request):
    if path in (PROOF / "scheduler_roster_bridge.py", PROOF / "fixed_func_alloc.py",
                PROOF / "root_handoff_roster.py", PROOF / "func_alloc_handoff_roster.py",
                PROOF / "func_capture.py", PROOF / "func_capture_reached_ownership.py",
                PROOF / "func_lexical_return.py"):
        # Large leaves: check all accepted declarations in independent
        # standalone complete dependency partitions, not merely their new
        # theorem declarations. The exact union covers the entire signature.
        from tests.proof.closure_support import run_checked
        directory=request.getfixturevalue("tmp_path") / "complete-partition"
        run_checked(path, directory, "all")
        if path==PROOF/"func_alloc_handoff_roster.py":
            from tests.proof.test_func_alloc_handoff import check_missing_owner_dependency
            check_missing_owner_dependency(directory)
        if path in (PROOF/"func_capture_reached_ownership.py", PROOF/"func_lexical_return.py"):
            from tests.proof.test_func_capture_reached import check_reached_capture_signature
            check_reached_capture_signature(directory)
        if path==PROOF/"func_lexical_return.py":
            from tests.proof.test_func_lexical_return import check_lexical_return_signature
            check_lexical_return_signature(directory)
        return
    session = session_of(path)
    reader = recheck.recheck(certificate_lines(session.kernel))
    assert reader.declarations == sum(len(names) for names in session.kernel.accepted)
    checker = reader.checker
    assert set(checker.families) == set(session.kernel.sig.datas)
    assert set(checker.functions) == set(session.kernel.sig.functions)


def test_the_command_line(tmp_path):
    certificate = tmp_path / "vectors.proof"

    def run(*words):
        return subprocess.run([sys.executable, *words], capture_output=True, text=True, timeout=600)

    exported = run("-m", "pcc.proof", "export", str(certificate), str(PROOF / "vectors.py"))
    assert exported.returncode == 0, exported.stderr
    # The checker is one file that runs without the rest of pcc.
    alone = tmp_path / "alone.py"
    alone.write_text((PROOF / "recheck.py").read_text("utf-8"), "utf-8")
    done = run("-I", str(alone), str(certificate))
    count = certificate.read_text("utf-8").splitlines()[-1].split()[1]
    assert (done.returncode, done.stdout) == (0, f"rechecked {count} declarations\n"), done.stderr

    lines = certificate.read_text("utf-8").splitlines(keepends=True)
    certificate.write_text("".join(lines[:-1]), "utf-8")
    cut = run("-I", str(alone), str(certificate))
    assert cut.returncode == 1 and "the certificate has no end" in cut.stderr


def test_export_does_not_write_over_a_source_file(tmp_path, capsys):
    source = tmp_path / "first.py"
    source.write_text("keep = 1\n", "utf-8")
    assert main(["export", str(source), str(PROOF / "vectors.py")]) == 2
    assert "is a Python file" in capsys.readouterr().err
    assert source.read_text("utf-8") == "keep = 1\n"


def test_native_arithmetic_needs_the_usual_definition(tmp_path):
    session = check(
        tmp_path,
        """
        def plus(n: Nat, m: Nat) -> Nat:
            match m:
                case 0:
                    return n
                case _:
                    return suc(plus(n, m - 1))

        def odd_plus(n: Nat, m: Nat) -> Nat:
            match m:
                case 0:
                    return n
                case _:
                    return plus(odd_plus(n, m - 1), n)
        """,
    )
    functions = recheck.recheck(certificate_lines(session.kernel)).checker.functions
    native = {name.rsplit(".", 1)[-1]: function.native for name, function in functions.items()}
    assert native["plus"] == native["add"] == "add"
    assert native["odd_plus"] is None
    for name in ("mul", "monus", "lt", "le", "nat_eq"):
        assert native[name] == name


# Terms 0 to 5 and trees 0 to 2, for the certificates below.
START = """\
s 0
data Empty 0 0 0
c Nat
p 1 1
data Nat 0 0 0 zero 1 suc 2
c Empty
c zero
v 0
leaf 4
leaf 5
split 0 zero 0 suc 1
functions 0 pred 1 2 2
""".splitlines()


def verdict(*lines):
    recheck.recheck([HEADER, *lines])


def test_a_certificate_written_by_hand():
    verdict(*START, "end 3")


@pytest.mark.parametrize(
    "lines, message",
    [
        (["leaf 4", "functions 0 absurd 0 3 3"], "does not have the type"),
        (["c absurd", "leaf 6", "functions 0 absurd 0 3 3"], "refers to itself"),
        (["c loop", "a 6 5", "leaf 7", "functions 0 loop 1 2 3"], "the recursion need not end"),
        (["c absurd", "leaf 6", "functions 0 f 0 3 3"], "absurd is not declared"),
        (["leaf 0", "functions 0 U 0 0 3"], "does not have the type"),
        (["split 0 zero 0", "functions 0 f 1 2 3"], "the case suc is missing"),
        (["split 0 zero 0 suc 1 no 0", "functions 0 f 1 2 3"], "no does not build Nat"),
        (["split 0 zero 0 zero 0", "functions 0 f 1 2 3"], "two cases for zero"),
        (["split 7 zero 0 suc 1", "functions 0 f 1 2 3"], "a case on an unknown variable"),
        (["functions 0 pred 1 2 2"], "declared twice"),
        (["functions 0 f 2 2 2"], "more arguments than its type has"),
        (["functions 0 f 0 5 0"], "f is not closed"),
        (["functions 0 f 0 4 0"], "a term stands where a type is"),
        # data Bad: make(Bad -> Empty)
        (["c Bad", "p 6 3", "p 7 6", "data Bad 0 0 0 make 8"], "left of an arrow|positive"),
        # data Big in the lowest universe that keeps a type of that universe
        (["c Big", "p 0 6", "data Big 0 0 0 make 7"], "too large"),
        (["s 0,0:0", "leaf 6", "functions 0 f 0 6 3"], "a level parameter is not declared"),
        (["a 4 4", "leaf 6", "functions 0 f 0 1 3"], "not a function"),
        (["a 9 4"], "a term is used before it is written"),
        (["split 0 zero 9"], "a case tree is used before it is written"),
        (["v -1"], "malformed number"),
        (["v"], "malformed line"),
        (["v  1"], "malformed line"),
        (["axiom Empty"], "unknown line"),
        (["end 4"], "the number of declarations is wrong"),
        (["end 3", "s 0"], "text after the end"),
        ([], "the certificate has no end"),
    ],
)
def test_wrong_certificates_are_refused(lines, message):
    with pytest.raises(recheck.Rejected, match=message):
        verdict(*START, *lines)


def test_other_text_is_refused():
    for lines in ([], ["pcc-proof-certificate 2", "end 0"]):
        with pytest.raises(recheck.Rejected):
            recheck.recheck(lines)


# -- changed proofs ----------------------------------------------------------


def subterms(term):
    found = [term]
    for field in ("fn", "arg", "domain", "body", "codomain"):
        if isinstance(term, (App, Lam, Pi)) and hasattr(term, field):
            found += subterms(getattr(term, field))
    return found


def changed_term(term, chance, names):
    """``term`` with one place replaced."""
    parts = subterms(term)
    place = chance.randrange(len(parts))
    old = parts[place]
    choices = [Var(chance.randrange(6)), NatLit(chance.randrange(3)), chance.choice(names), chance.choice(parts)]
    if isinstance(old, Var):
        choices += [Var(max(0, old.index + step)) for step in (-1, 1)] * 2
    if isinstance(old, App):
        choices += [old.fn, old.arg]
    if isinstance(old, Field):
        choices += [Field(old.constructor, old.index + step) for step in (-1, 1)] * 3
    new = chance.choice(choices)
    count = -1

    def go(node):
        nonlocal count
        count += 1
        if count == place:
            return new
        if isinstance(node, App):
            return App(go(node.fn), go(node.arg))
        if isinstance(node, Lam):
            return Lam(node.name, go(node.domain), go(node.body))
        if isinstance(node, Pi):
            return Pi(node.name, go(node.domain), go(node.codomain))
        return node

    return go(term)


def changed_tree(tree, chance, names):
    if isinstance(tree, Leaf):
        return Leaf(changed_term(tree.body, chance, names))
    if isinstance(tree, With):
        if chance.random() < 0.3:
            motive = changed_term(tree.motive, chance, names)
            return With(tree.scrutinee, motive, tree.body, tree.rebinds)
        return With(tree.scrutinee, tree.motive, changed_tree(tree.body, chance, names), tree.rebinds)
    branches = list(tree.branches)
    if not branches or chance.random() < 0.1:
        return Split(max(0, tree.level + chance.choice((-1, 1))), tree.branches)
    place = chance.randrange(len(branches))
    if chance.random() < 0.1:
        del branches[place]
    else:
        name, body = branches[place]
        branches[place] = (name, changed_tree(body, chance, names))
    return Split(tree.level, tuple(branches))


def renamed(term, new):
    if isinstance(term, Const):
        return Const(new.get(term.name, term.name), term.levels)
    if isinstance(term, App):
        return App(renamed(term.fn, new), renamed(term.arg, new))
    if isinstance(term, Lam):
        return Lam(term.name, renamed(term.domain, new), renamed(term.body, new))
    if isinstance(term, Pi):
        return Pi(term.name, renamed(term.domain, new), renamed(term.codomain, new))
    return term


def renamed_tree(tree, new):
    if isinstance(tree, Leaf):
        return Leaf(renamed(tree.body, new))
    if isinstance(tree, Split):
        return Split(tree.level, tuple((name, renamed_tree(body, new)) for name, body in tree.branches))
    rebinds = tuple((level, renamed(kind, new)) for level, kind in tree.rebinds)
    return With(
        renamed(tree.scrutinee, new), renamed(tree.motive, new), renamed_tree(tree.body, new), rebinds
    )


@pytest.mark.parametrize("module", ["vectors", "handover", "integer", "lambda_weak_head", "root_slots"])
def test_both_checkers_agree_on_changed_proofs(module, second_checker):
    """Change a proof at one place and offer it under a new name.

    The fixture raises when one checker accepts what the other refuses.
    """
    path = EDITIONS / "church_turing" / f"{module}.py"
    kernel = session_of(path if path.exists() else PROOF / f"{module}.py").kernel
    functions = kernel.sig.functions
    groups = [group for group in kernel.accepted if group[0] in functions]
    names = [
        Const(name, tuple(0 for _ in range(table[name].nlevels)))
        for table in (kernel.sig.datas, functions)
        for name in table
    ]
    chance = random.Random(module)
    refused = 0
    before = second_checker[kernel].compared if kernel in second_checker else 0
    for attempt in range(250):
        group = chance.choice(groups)
        new = {name: f"{name}'{attempt}" for name in group}
        target = chance.choice(group)
        members = []
        for name in group:
            info = functions[name]
            kind, tree = renamed(info.type, new), renamed_tree(info.tree, new)
            if name == target and chance.random() < 0.1:
                kind = changed_term(kind, chance, names)
            elif name == target:
                tree = changed_tree(tree, chance, names)
            members.append((new[name], kind, info.arity, tree))
        try:
            kernel.begin_functions(
                [(name, kind, arity) for name, kind, arity, _ in members], functions[group[0]].nlevels
            )
            kernel.finish_functions([(name, tree) for name, _, _, tree in members])
        except KernelError:
            refused += 1
    # Changes in both directions, or the comparison would say little.
    assert 100 < refused < 240
    assert second_checker[kernel].compared - before > 150
