"""The Python edition of church-turing: checked, and run by Python itself."""

from __future__ import annotations

import importlib
import os
import re
import subprocess
import sys

import pytest

from pcc.proof.session import Session

from tests.proof.support import erased_normal_form, render_runtime_value

EDITIONS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "editions")
PACKAGE = os.path.join(EDITIONS, "church_turing")
MODULES = (
    "lambda_de_bruijn",
    "lambda_substitution",
    "lambda_untyped",
    "lambda_parallel",
    "lambda_weak_head",
    "lambda_standardization",
    "lambda_size",
    "lambda_normalization",
    "weak_head_examples",
    "abstract_lob",
    "demo",
)


@pytest.fixture(scope="module")
def session():
    previous = sys.getrecursionlimit()
    sys.setrecursionlimit(max(previous, 20000))
    try:
        checked = Session()
        for module in MODULES:
            checked.check_file(os.path.join(PACKAGE, module + ".py"))
        yield checked
    finally:
        sys.setrecursionlimit(previous)


@pytest.fixture(scope="module")
def running():
    """The edition imported by CPython, as any program would import it."""
    sys.path.insert(0, EDITIONS)
    try:
        yield {
            module: importlib.import_module(f"church_turing.{module}") for module in MODULES
        }
    finally:
        sys.path.remove(EDITIONS)
        for name in [name for name in sys.modules if name.split(".")[0] == "church_turing"]:
            del sys.modules[name]


def test_every_module_is_checked(session):
    counts = {
        module: len(session.reports[f"church_turing.{module}"][1]) for module in MODULES
    }
    assert counts == {
        "lambda_de_bruijn": 19,
        "lambda_substitution": 23,
        "lambda_untyped": 14,
        "lambda_parallel": 31,
        "lambda_weak_head": 47,
        "lambda_standardization": 25,
        "lambda_size": 14,
        "lambda_normalization": 27,
        "weak_head_examples": 12,
        "abstract_lob": 19,
        "demo": 25,
    }
    assert session.kernel.idle


def test_the_relations_are_indexed_families(session):
    sig = session.kernel.sig
    step = sig.datas["church_turing.lambda_untyped.Step"]
    assert (step.nparams, step.nindices) == (0, 2)
    assert [name.rsplit(".", 1)[-1] for name in step.constructors] == [
        "Beta", "App1", "App2", "Under",
    ]
    steps = sig.datas["church_turing.lambda_untyped.Steps"]
    assert (steps.nparams, steps.nindices) == (0, 2)


def test_logic_and_python_compute_the_same_values(session, running):
    """Each closed constant: its kernel normal form is the value Python holds."""
    scope = session.modules["church_turing.demo"]
    constants = [
        name
        for name in session.reports["church_turing.demo"][1]
        if scope[name].kind == "function" and not scope[name].callable
    ]
    assert len(constants) == 21
    for name in constants:
        logical = erased_normal_form(session, "church_turing.demo", name)
        executed = render_runtime_value(getattr(running["demo"], name))
        assert logical == executed, name


def test_known_values(running):
    demo = running["demo"]
    terms = running["lambda_de_bruijn"]
    reduction = running["lambda_untyped"]
    assert demo.LIFTED == terms.App(terms.Var(1), terms.Lam(terms.Var(2)))
    assert demo.SUBSTITUTED == terms.App(terms.Lam(terms.Var(0)), terms.Var(0))
    assert demo.CONTRACTED == terms.App(terms.Lam(terms.Var(0)), terms.Var(0))
    assert demo.SIZE_OF_THREE == 9
    assert demo.church(2) == terms.Lam(
        terms.Lam(terms.App(terms.Var(1), terms.App(terms.Var(1), terms.Var(0))))
    )
    assert demo.TWO_STEPS == reduction.BetaStep(
        reduction.App1(reduction.Beta()),
        reduction.BetaStep(reduction.Beta(), reduction.BetaRefl()),
    )
    assert demo.JOINED == demo.LIFTED_CONTEXT


def test_the_demo_runs_as_a_script():
    environment = dict(os.environ)
    environment["PYTHONPATH"] = os.pathsep.join(
        [EDITIONS, os.path.dirname(os.path.dirname(os.path.dirname(EDITIONS)))]
    )
    result = subprocess.run(
        [sys.executable, os.path.join(PACKAGE, "demo.py")],
        capture_output=True,
        text=True,
        env=environment,
        timeout=60.0,
    )
    assert result.returncode == 0, result.stderr
    assert "SIZE_OF_THREE = 9" in result.stdout
    assert "THREE = Lam(body=Lam(body=App(" in result.stdout


def test_the_command_line_checks_the_edition():
    environment = dict(os.environ)
    result = subprocess.run(
        [sys.executable, "-m", "pcc.proof", "check", PACKAGE],
        capture_output=True,
        text=True,
        env=environment,
        timeout=120.0,
        cwd=os.path.dirname(os.path.dirname(os.path.dirname(EDITIONS))),
    )
    assert result.returncode == 0, result.stderr
    assert "church_turing.lambda_untyped: 14 declarations" in result.stdout


def _tampered(tmp_path, module, old, new):
    """A copy of the edition with one edit to ``module``; returns its path."""
    import shutil

    copy = tmp_path / "church_turing"
    shutil.copytree(PACKAGE, copy, ignore=shutil.ignore_patterns("__pycache__"))
    target = copy / f"{module}.py"
    text = target.read_text(encoding="utf-8")
    assert old in text
    target.write_text(text.replace(old, new), encoding="utf-8")
    return target


def _check_rejects(path, message):
    from pcc.proof.session import CheckError

    previous = sys.getrecursionlimit()
    sys.setrecursionlimit(max(previous, 20000))
    try:
        with pytest.raises(CheckError, match=message):
            Session().check_file(str(path))
    finally:
        sys.setrecursionlimit(previous)


def test_determinism_needs_both_cases(tmp_path):
    path = _tampered(
        tmp_path,
        "lambda_weak_head",
        """        case (WhApp(s1), WhApp(s2)):
            return cong_app_function(wh_deterministic(s1, s2))
""",
        "",
    )
    _check_rejects(path, "does not cover the case WhApp")


def test_a_redex_is_not_in_weak_head_normal_form(tmp_path):
    path = _tampered(
        tmp_path,
        "lambda_weak_head",
        "def whnf_lam(b: Term) -> IsWhnf(Lam(b)):",
        "def whnf_lam(b: Term) -> IsWhnf(App(Lam(b), b)):",
    )
    _check_rejects(path, "is required")


def test_a_wrong_reduct_is_rejected(tmp_path):
    path = _tampered(
        tmp_path,
        "demo",
        "ONE_STEP: Step[App(IDENTITY, Var(7)), Var(7)] = Beta()",
        "ONE_STEP: Step[App(IDENTITY, Var(7)), Var(8)] = Beta()",
    )
    _check_rejects(path, "is required")


def test_a_bound_cannot_be_lowered(tmp_path):
    path = _tampered(
        tmp_path,
        "lambda_weak_head",
        "def whn_in_weaken(n: Nat, m: Term, h: WHNIn(n, m)) -> WHNIn(suc(n), m):",
        "def whn_in_weaken(n: Nat, m: Term, h: WHNIn(suc(n), m)) -> WHNIn(n, m):",
    )
    _check_rejects(path, "is required|cannot match|does not cover")


def test_sizes_agree_with_python(session, running):
    sizes = running["lambda_size"]
    for count in range(8):
        numeral = sizes.church(count)
        assert sizes.size(numeral) == 3 * count + 3
        assert sizes.nodes(numeral) == 2 * count + 3
    term = sizes.App(sizes.Var(4), sizes.Lam(sizes.Var(0)))
    assert sizes.nodes(running["lambda_de_bruijn"].rename(lambda x: x + 7, term)) == sizes.nodes(term)


def test_a_wrong_numeral_size_is_rejected(tmp_path):
    path = _tampered(
        tmp_path,
        "lambda_size",
        "def size_church(n: Nat) -> Eq[size(church(n)), 3 * n + 3]:",
        "def size_church(n: Nat) -> Eq[size(church(n)), 3 * n + 2]:",
    )
    _check_rejects(path, "is required")


def test_development_finds_the_normal_form(running):
    """The theorem of Gross and Knuth as the program it is."""
    found, examples, sizes = running["lambda_normalization"], running["weak_head_examples"], running["lambda_size"]
    terms, prelude = running["lambda_de_bruijn"], importlib.import_module("pcc.proof.prelude")
    assert isinstance(found.is_normal(examples.IDENTITY), prelude.Yes)
    assert isinstance(found.is_normal(examples.ERASING_TERM), prelude.No)
    assert found.normal_form_at(0, examples.ERASING_TERM) == prelude.Nothing()
    assert found.normal_form_at(1, examples.ERASING_TERM) == prelude.Just(examples.IDENTITY)
    # Developing the loop gives the loop again, and it is never taken for normal.
    assert found.develop_iter(6, examples.OMEGA) == examples.OMEGA
    assert all(found.normal_form_at(count, examples.OMEGA) == prelude.Nothing() for count in range(6))
    # Two to the power two, with Church numerals: some number of developments ends in four.
    power = terms.App(sizes.church(2), sizes.church(2))
    answers = [found.normal_form_at(count, power) for count in range(8)]
    first = next(index for index, answer in enumerate(answers) if answer != prelude.Nothing())
    assert 0 < first and answers[first:] == [prelude.Just(sizes.church(4))] * (8 - first)


def test_a_wrong_normal_form_is_rejected(tmp_path):
    path = _tampered(
        tmp_path,
        "lambda_normalization",
        "def normal_form_at_sound(n: Nat, m: Term, v: Term, e: Eq[normal_form_at(n, m), Just(v)]) -> And[Steps[m, v], Normal(v)]:",
        "def normal_form_at_sound(n: Nat, m: Term, v: Term, e: Eq[normal_form_at(n, m), Just(v)]) -> And[Steps[m, v], Normal(m)]:",
    )
    _check_rejects(path, "is required")


def test_a_redex_is_not_normal(tmp_path):
    path = _tampered(
        tmp_path,
        "lambda_normalization",
        "        case App(Lam(b), a):\n            return No(lambda nf: nf(Pair(subst1(b, a), Beta())))",
        "        case App(Lam(b), a):\n            return Yes(lambda p: no_step_from_var(0, p))",
    )
    _check_rejects(path, "is required")


def test_the_loop_has_no_normal_form(tmp_path):
    path = _tampered(
        tmp_path,
        "weak_head_examples",
        "def erasing_term_normalizes() -> Steps[ERASING_TERM, IDENTITY]:",
        "def erasing_term_normalizes() -> Steps[OMEGA, IDENTITY]:",
    )
    _check_rejects(path, "is required")


def test_loeb_runs_as_a_program(running):
    """In the system whose sentences are types, a proof is a value: the theorem returns it."""
    lob = running["abstract_lob"]
    assert lob.lob(lob.TRUE_BOX, int, lambda provable: 42) == 42
    assert lob.lob_internal(lob.TRUE_BOX, int)(None) == importlib.import_module("pcc.proof.prelude").Tt()


def test_loeb_needs_the_sentence_to_follow_from_its_provability(tmp_path):
    path = _tampered(
        tmp_path,
        "abstract_lob",
        "T: ProvabilitySystem[Sen, Thm], b: Sen, h: Thm(T.imp(T.box(b))(b))) -> Thm(b):",
        "T: ProvabilitySystem[Sen, Thm], b: Sen, h: Thm(T.imp(T.box(b))(T.box(b)))) -> Thm(b):",
    )
    _check_rejects(path, "is required")


def test_the_example_system_is_one_universe_up(session):
    """Its sentences are the types, so a record fixed at the lowest universe would not hold it."""
    type_ = session.kernel.sig.type_of("church_turing.abstract_lob.TRUE_BOX")
    family = type_.fn.fn
    assert (family.name, family.levels) == ("church_turing.abstract_lob.ProvabilitySystem", (1, 0))


def test_the_proof_map_covers_the_meta_theory(session):
    """Every mapped name is checked, and no declaration is left out."""
    with open(os.path.join(PACKAGE, "PROOF_MAP.md"), encoding="utf-8") as file:
        sections = re.split(r"^## ", file.read(), flags=re.MULTILINE)[1:]
    listed = {}
    for section in sections:
        module = re.match(r"\w+: `(\w+)`", section).group(1)
        names = re.findall(r"^\| `[^`]+` \| `(\w+)` \|$", section, re.MULTILINE)
        extra = re.search(r"^Python only: (.*)$", section, re.MULTILINE)
        listed[module] = set(names)
        if extra:
            listed[module].update(re.findall(r"`(\w+)`", extra.group(1)))
    assert set(listed) == set(MODULES) - {"lambda_size", "demo"}
    for module, names in listed.items():
        assert names == set(session.reports[f"church_turing.{module}"][1]), module


def test_confluence_and_standardization_state_the_theorems(session):
    from pcc.proof.pretty import show

    def statement(name):
        return show(session.kernel.sig.type_of(f"church_turing.{name}"))

    assert statement("lambda_parallel.CONFLUENCE") == "Confluence"
    assert statement("lambda_standardization.standardize") == (
        "Pi[n: Term, Pi[m: Term, Pi[rs: Steps(m, n), SRed(true, m, n)]]]"
    )


def test_confluence_computes_the_common_reduct(running):
    demo = running["demo"]
    terms = running["lambda_de_bruijn"]
    assert demo.COMMON_REDUCT.witness == terms.App(terms.Var(5), terms.Var(5))
    assert demo.DEVELOPED == demo.COMMON_REDUCT.witness


@pytest.mark.parametrize(
    ("module", "old", "new", "message"),
    [
        (
            "lambda_parallel",
            "rename_subst_commute(rho, bp, ap),",
            "rename_subst_commute(rho, ap, bp),",
            "rewrite finds no",
        ),
        (
            "lambda_parallel",
            "return Pair(n, Both(left, ParsStep(across, right)))",
            "return Pair(n, Both(left, ParsStep(across, left)))",
            "is required",
        ),
        (
            "lambda_parallel",
            "match par_confluence(mid, tail, down):",
            "match par_confluence(l, s1, s2):",
            "is required|not structurally decreasing",
        ),
        (
            "lambda_parallel",
            "return subst1(develop(b), develop(a))",
            "return App(Lam(develop(b)), develop(a))",
            "is required",
        ),
        (
            "lambda_substitution",
            "return cong(suc, eq(x - 1))",
            "return Refl()",
            "is required",
        ),
        (
            "lambda_weak_head",
            "whn_in_weaken(n - 1, q, tail),",
            "tail,",
            "is required",
        ),
        (
            "lambda_standardization",
            "return SrHead(WhBeta(), standard_single_subst(b, a, ap, rb, ra))",
            "return SrInt(standard_single_subst(b, a, ap, rb, ra))",
            "is required",
        ),
        (
            "lambda_standardization",
            "standard_step(m, n, i, step)",
            "standard_step(m, n, r, step)",
            "not structurally decreasing",
        ),
    ],
)
def test_a_damaged_proof_is_rejected(tmp_path, module, old, new, message):
    _check_rejects(_tampered(tmp_path, module, old, new), message)
