# An Agda-class proof checker in pcc: driving a Python edition of church-turing

Assessment: 2026-11-12. The maintainer then selected this work the same day.
The implementation is `pcc/proof/`, with tests and the Python edition under
`tests/proof/`; see "Implementation state" at the end. The assessment below is
kept as written, including its source-reading claim about `match`, which was
then confirmed by native execution and fixed.

## Question

Stated purpose (translated from the maintainer's request of 2026-11-12): pcc
should be, for a Python edition of the church-turing development, what Lean is
for its Lean edition and Agda is for its Agda edition. That is: read the
edition's definitions, statements and proofs, check them, and run its
executable part.

This note explores what "a system like Agda" inside pcc would consist of, what
the existing editions demand from it, what pcc already has, and a staged route.
Everything under "Recommendation" is the author's judgment, not a decision.

## Assessment in brief

1. It fits the ownership contracts. A proof checker is an ordinary Python
   program using only the standard library. It runs under host CPython and is
   compiled by pcc into a native checker. Agda, Lean and GHC stay outside the
   product path, usable only as labeled reference oracles.
2. Recommendation: build an **Agda-class** system (explicit proof terms,
   dependent pattern matching, coverage and termination checking), with the
   Agda edition as its first corpus. That edition is 75 modules of explicit,
   constructive, `--safe` proofs with no tactics. The Lean edition is about
   thirty times larger and is written in Mathlib tactics; re-authoring it needs
   a tactic framework and a library pcc does not have.
3. A Lean-compatible replay kernel is a different tool with a different
   meaning. It would re-check Lean's exported terms; it would not produce a
   Python edition. Keep it as an optional later track.
4. The first blocker is not in the checker. pcc's owned Python parser lowers
   `match` class patterns without `__match_args__`, so the constructor-class
   idiom every such edition is written in probably does not behave as in
   CPython (source reading, unexecuted).
5. This is new work outside the current frontend priority in `AGENTS.md`.
   Selecting it is the maintainer's decision.

## The existing editions

Counts are keyword censuses over source text (comments included). They size the
surface; they are not elaborated inventories.

| Edition | Identity | Size | Driven by |
| --- | --- | --- | --- |
| Lean | `church-turing` at `5474f4f`, Lean/Mathlib/cslib v4.34.0 | `Start/`: 2,209 modules, 496,700 lines, 27,416 `theorem`/`lemma`, 12,572 `def`/`abbrev`, 1,100 `inductive`/`structure`/`class` | `lake build --wfail` plus the repository's packaging gate (manifest, `sorry`, closure checks) |
| C | `c/` in the same repository | Round 1: base, lambda, Cobham terms, QBF. Round 2: seven machine modules; parts G-K not started | `make test`; properties proved by an external prover |
| Agda | `ChurchTuring` at `7aaed61` (2026-10-04), Agda with standard-library 2.3 | 75 modules, 17,059 lines, about 1,245 top-level signatures | one `agda` invocation per module |

Lean edition, proof style: about 39,700 `by` blocks, 25,949 `simp`, 11,814
`omega`, 2,045 `decide`, 203 `grind`, 64 `aesop` occurrences, no
`native_decide`. `noncomputable` occurs 2,076 times. Its README states that the
headline results depend only on `propext`, `Classical.choice` and `Quot.sound`.

C edition, what it teaches: its contract is "whenever a function returns
`CT_OK`, its result equals the Lean value", with the Lean definitions restated
in `c/spec/CTSpec.lean`. Its task board records 64 round-1 properties reported
proved with no proof artifact returned, so that verification cannot be
re-checked, and 2 of 32 round-2 properties proved. An executable edition is
only as trustworthy as the artifacts someone else can re-check. That is the
argument for a checker the project owns.

Agda edition, what it demands: 74 of 75 modules carry `--safe`. Its recorded
scope is that every Lean result is independently verified in Agda; keeping the
Lean source or a successful Lean build does not count. Its ledger pins 470 Lean
modules with 7,996 named claims, of which 107 have reviewed Agda proofs.

Agda feature use (regex census):

| Used heavily | Count | Not used |
| --- | ---: | --- |
| `Fin` | 489 | `postulate` (the one hit is an identifier) |
| `with`-abstraction | 371 | termination or positivity override pragmas |
| absurd patterns `()` | 258 | instance arguments |
| `where` blocks | 253 | `--without-K`, cubical |
| `rewrite` | 232 | tactics, reflection |
| pattern synonyms | 211 | user-level universe polymorphism (3 hits) |
| `Dec`/`yes`/`no` | 204 | coinduction, sized types |
| `Σ`/`∃` | 199 | |
| pattern-matching lambdas | 132 | |
| `data` 37, `record` 26, `Vec` 37, parameterized modules 20, `Set₁` 17, `mutual` 1 | | |

Standard-library surface: `Data.Nat`, `Data.Fin`, `Data.Vec`, `Data.List`,
`Data.Maybe`, `Data.Product`, `Data.Sum`, `Data.Bool`, `Data.Empty`,
`Data.Unit`, `Relation.Binary.PropositionalEquality`, `Relation.Nullary`,
`Data.List.Relation.Unary.{All,Any}`, list membership, and the `Properties`
modules for naturals, lists and `Fin`.

This census is the requirement list. A checker that handles inductive
families, dependent pattern matching with absurd cases, `with` and `rewrite`,
records, `Set` and `Set₁`, and implicit-argument inference covers the corpus.
It does not need tactics, type classes, coinduction or universe polymorphism to
start.

## What "like Lean" and "like Agda" decompose into

| Role | Lean | Agda | pcc today |
| --- | --- | --- | --- |
| Surface language | Lean syntax, tactics, macros | Agda syntax, mixfix, pattern clauses | Python, through an owned parser |
| Elaboration | large elaborator, unifier, type classes | implicit arguments, `with`, case splitting | type inference for lowering; no logic |
| Trusted checking | small kernel over fully explicit terms | the type checker itself, including coverage and termination | none |
| Re-checkability | export format and independent kernels | no comparable exported core (from general knowledge, not re-verified) | not applicable |
| Running definitions | separate compiler; outside the kernel's trust | GHC and JS backends | native code through the self backend |
| Driver and gates | `lake`, `--wfail`, `sorry` and axiom audits | per-module check, `--safe` | compiler CLI only |

pcc already supplies the bottom half: a parser and a native execution path for
Python. The top half does not exist. Existing formal work in this repository is
all oracle-style and says so:

- `pcc/diagnostics/contracts/category.py` opens with "This is not a proof
  assistant"; it is an executable model of composition laws.
- `scripts/research/pcc_ttf_verified/FoldCompare.lean` proves one compare-fold
  rewrite in Lean; `VERIFIED_FOLD.md` records the transfer gap between that
  model and the Python source.
- `specs/tla/` and `scripts/research/flow_gc_tlc_check.py` model one GC
  transfer protocol in TLA+, with a deliberately broken negative configuration.

None of these checks a proof inside pcc. The pattern worth keeping from them is
the explicit transfer gap and the mandatory negative control.

## Contract consequences

- **Ownership.** `docs/compiler-contract.md` allows only CPython and its
  standard library for host pcc and no external toolchain for pcc1. Agda,
  Lean, GHC, `lean4export` and any SMT solver are reference tools at most.
  Local inventory at the time of writing: Agda 2.8.0, GHC 9.6.7, Lean through
  elan.
- **Mode labels.** "Checked under host CPython" and "checked by the
  pcc1-compiled checker" are different evidence, as are "proof accepted" and
  "compiled definition behaves as the proof assumes".
- **No special cases.** The checker and the Python edition are ordinary
  programs. If they need a compiler capability, that capability is fixed
  generically.
- **CLI parity.** A public check command would fall under the same
  `pcc` / `python -m pcc` / `pcc1` parity contract as every other command.
- **Priority.** `AGENTS.md` puts the C++, Rust, Java and Go frontends first.
  This work is none of them and must not displace them unless reselected.

## Design sketch

### One source, two readings

Python-edition modules are valid Python.

- **Execution reading.** Ordinary Python semantics. CPython runs the module;
  pcc compiles it. No erasure step exists because nothing was added.
- **Logical reading.** A restricted fragment is read as terms of a dependent
  type theory. Annotations are types, indexed classes are inductive families,
  and a function whose result type is a proposition is a proof.

The checker accepts only the fragment where the two readings agree by
construction: frozen data, no mutation, no identity, total structural
recursion, exhaustive `match`.

The following fragment parses and runs under host CPython 3.15.0, where `Data`
is a stand-in base class whose `__class_getitem__` returns the class. It was
not compiled by pcc, and no checker gives the annotations meaning yet.

```python
class Term(Data): pass

@dataclass(frozen=True)
class Var(Term):
    index: Nat

@dataclass(frozen=True)
class Lam(Term):
    body: Term

@dataclass(frozen=True)
class App(Term):
    fn: Term
    arg: Term

def lift(c: Nat, t: Term) -> Term:
    match t:
        case Var(i):
            return Var(i) if i < c else Var(i + 1)
        case Lam(b):
            return Lam(lift(c + 1, b))
        case App(f, a):
            return App(lift(c, f), lift(c, a))

# One-step beta reduction: an indexed family. Type parameters are the
# implicit arguments; the base subscript gives each constructor's indices.
class Step[t: Term, u: Term](Data): pass

@dataclass(frozen=True)
class Beta[t: Term, u: Term](Step[App(Lam(t), u), subst(u, 0, t)]): pass

@dataclass(frozen=True)
class AppL[t1: Term, t1p: Term, t2: Term](Step[App(t1, t2), App(t1p, t2)]):
    step: Step[t1, t1p]

class Steps[t: Term, u: Term](Data): pass

@dataclass(frozen=True)
class Done[t: Term](Steps[t, t]): pass

@dataclass(frozen=True)
class More[t1: Term, t2: Term, t3: Term](Steps[t1, t3]):
    head: Step[t1, t2]
    tail: Steps[t2, t3]

# A theorem is a function; its proof is a total program.
def steps_trans[t1: Term, t2: Term, t3: Term](
    r1: Steps[t1, t2], r2: Steps[t2, t3]
) -> Steps[t1, t3]:
    match r1:
        case Done():
            return r2
        case More(s, r):
            return More(s, steps_trans(r, r2))
```

Because proofs are programs here, a derivation is a value: running
`steps_trans` on concrete reductions returns the composed reduction. The Agda
edition already works this way (its compilers return traces), so a natively
compiled Python edition can emit witnesses that the checker re-checks.

### Mapping from the Agda corpus

| Agda | Python surface | State |
| --- | --- | --- |
| `data T : Set` | base class plus frozen constructor classes | sketched |
| indexed family | generic class; constructor base subscript carries indices | sketched |
| implicit arguments | type parameters on `def` and `class` | sketched |
| function clauses, absurd patterns | `match`; impossible cases omitted and discharged by coverage | sketched |
| `with e` | `match e:` on a non-variable scrutinee, with goal abstraction | needs design |
| `rewrite eq` | `return rewrite(eq, value)` | checked, elaborated to `subst` |
| pattern synonyms | `match` has no user-defined pattern abbreviations | open (211 uses) |
| `where`, pattern lambdas | nested `def` | straightforward |
| records | frozen dataclasses | straightforward |
| parameterized modules | no direct counterpart | open (20 uses) |
| mixfix operators | named functions | cosmetic |

### Components

1. **Reader.** Reuse the owned parser (`pcc/frontends/python/py_parse.py`) so
   the host and native checkers read the same tree. It already parses type
   parameters on `class` and `def`.
2. **Elaborator.** Implicit-argument inference, `with`-abstraction, coverage
   checking, translation of `match` to case trees.
3. **Core checker.** Dependent function types, `Set`/`Set₁`, inductive
   families with positivity, case trees, termination, conversion by
   normalization.
4. **Prelude.** The standard-library subset listed above, ported with its
   used lemmas. Licence and notices need per-file review under the source
   discipline in the multi-language roadmap.
5. **Driver and gates.** The counterpart of `--safe` and of the Lean
   edition's packaging gate: check every module, reject escape hatches, list
   assumptions, record source hashes.
6. **Ledger.** A proof map from Python symbols to Agda symbols and Lean
   claims, following the Agda edition's inventory.

### What is trusted

- The core checker, including coverage, termination and index unification.
  This is the Agda trust model, larger than a Lean-style kernel.
- The reader's interpretation of Python syntax as logic.
- The prelude's primitive correspondences, for example natural numbers as
  non-negative Python integers.
- For the execution reading only: pcc's compiler and runtime. A proof about
  `lift` is about the logical reading. That native `lift` computes the same
  function is a compiler-correctness assumption, the same one Lean and Agda
  make about their compilers. Differential execution is test evidence.

### Where Python and type theory disagree

- **Naturals.** Python `-` is not truncated subtraction and `int` includes
  negatives. The fragment needs a natural-number type with explicit monus.
- **Identity and mutation.** Excluded: `is`, `id`, mutable containers. This is
  the same boundary the opt-in value model draws for identity-free payloads.
- **Totality versus completion.** A function accepted as terminating can
  still hit the recursion limit on a deep input
  (`pcc/runtime/py/py_recursion_runtime.py` raises `RecursionError`). Claims
  about execution are partial correctness unless depth is bounded, as in the C
  edition's fuel and limit statuses.
- **Fall-through.** A `match` with no matching case returns `None` in Python.
  Coverage checking has to make that unreachable.
- **Equality.** Structural `==` on frozen dataclasses is a program; `≡` is a
  type. Decidable equality must be derived and proved.
- **Eager evaluation of indices.** CPython evaluates base-class subscripts
  when a class is created. In the sketch, `subst(u, 0, t)` runs on type
  variables at import time and happens to return `None`. This is the weakest
  point of the surface and needs a rule or a deferred form.
- **Classical reasoning.** The Agda corpus is constructive and axiom-free. The
  Lean capstones that use choice are out of reach without a labeled axiom mode.

### pcc gaps the sketch exposes

Source reading only; re-probe before relying on any of these.

- `_match_pattern_condition_bindings` in `py_parse.py` lowers a class pattern
  to `isinstance` and then binds one positional sub-pattern to the subject
  itself and several to `subject[0]`, `subject[1]`, .... `__match_args__` does
  not occur in `pcc/` or `tests/`. `case App(f, a)` on a dataclass therefore
  likely differs from CPython. This is a Python-semantics gap independent of
  any proof system.
- Guards, or-patterns and keyword sub-patterns have no dedicated handling in
  that function.
- Type parameters are parsed for `class` and `def`; their lowering was not
  examined.

## The Lean replay alternative

Lean can export its checked environment with `lean4export` as NDJSON, and an
independent kernel can re-check it. The [Lean Kernel Arena][arena] compares
such kernels on accept and reject tests. Search summaries on 2026-11-12 (not
read first-hand) report: one kernel written in RPython, [rpylean][rpylean], at
80 of 94 accepted and 25 of 42 rejected; an `Init` export of 309.5 MB and 6.1
million lines; a CSLib export of 1.2 GB and 22.8 million lines. The Mathlib
export size and check time were not confirmed.

What a pcc-built replay kernel would give: every Lean-edition theorem
re-checked by pcc-compiled native code, and a long-running, allocation-heavy
real workload for the five collectors. What it would not give: a Python
edition, or independence from Lean's elaborator and exporter. It also needs
Lean's type theory (recursors, proof-irrelevant propositions, quotients,
universe polymorphism), which the Agda corpus does not.

A second alternative, an Agda backend that emits Python, would need a
GHC-built Agda in the loop and erases proofs. It could serve as a reference
generator for differential tests, not as a checker.

## Recommendation: staged route

Not selected work. Each milestone stands on its own. The milestones are
numbered P0-P5, apart from the bootstrap stages (Stage1-Stage3) and the
local-model milestones (M0-M6).

| Milestone | Content | Exit |
| --- | --- | --- |
| P0 | Executable slice in ordinary Python: terms, substitution, reduction search, machine step, the TM-to-lambda compiler, the demo facts. No checker. | Same output under host CPython and native pcc1, compared with the Agda demo's `refl` facts and the C edition's tests |
| P1 | Checker under host CPython for inductive families, `match` with index unification and coverage, structural termination, `Set`/`Set₁`, implicit arguments | Python counterparts of the de Bruijn, reduction and weak-head modules accepted; four negative controls rejected (ill-typed proof, non-covering `match`, non-terminating recursion, non-positive datatype) |
| P2 | `with`, `rewrite`, records, `Fin`, `Vec`, `Dec`, prelude lemmas | Lambda meta-theory through confluence and standardization checked, with a proof map to Agda symbols |
| P3 | The checker compiled by pcc1 | Same accept and reject corpus natively, on pcc's one collector; time and RSS recorded |
| P4 | Machine side: finite tape machines and the TM-to-lambda equivalence | Decide whether proofs by computation need compiled evaluation; if so, label the compiler as trusted for those proofs |
| P5 | Automation outside the kernel that emits checked proof terms; compiler use of proofs (range proofs for the "proven-in-range" raw-integer lane of the value model). Optional: Lean replay kernel | Linear arithmetic goals from the bounded-loop certificates closed without handwritten proofs |
| P6 | Proofs about pcc itself: a checked semantics for the IR, then passes, code generation and the runtime | To be set per component; each states what remains trusted |
| P7 | Proofs about programs that pcc users write: contracts and invariants on Python source, checked at compile time | To be set with the decisions below |

### Direction set by the maintainer

On 2026-12-22 the maintainer set the goal of this work. It replaces the
earlier view that whole-compiler verification, obligations on user programs,
automation, a large library and univalence are outside it.

- The checker should be able to prove what the established proof assistants
  and verified systems languages can.
- It should prove properties of pcc itself and of the programs pcc users write.
- Proofs are to become required, not an optional mode.

The order of work that follows from it:

1. Finish the expressiveness that every later step needs. Local names,
   projections, mutual functions and nested families are done.
2. Study the kernels, trusted bases, automation and program-verification
   methods of those systems from their sources. For each capability record
   which part of pcc it serves, what property of pcc or of a Python program it
   proves, and whether the kernel must change. Done:
   [capability study](proof-capability-study.md).
3. Decide the foundation (decisions 6 and 7) before P3 fixes a native kernel.

Stop signals:

- P1 cannot express index unification for a family like `Step` in valid
  Python without relying on eager-evaluation accidents. Then reconsider the
  surface.
- Host-CPython checking of the P2 corpus is too slow to iterate. Then go
  native first.
- Porting the lemma closure of the standard library dominates the work. Then
  cut the prelude to a monomorphic core.

Cost, as an unmeasured judgment: a checker for this feature set is on the
order of ten thousand lines of Python plus the prelude. Most of the difficulty
is in implicit-argument inference and `with`-abstraction, which the corpus
uses too heavily to skip. The main soundness risk is the size of the trusted
checker; the arena's reject scores for young kernels show how commonly a new
checker accepts wrong proofs, so the negative corpus has to exist from P1.

## Decisions that belong to the maintainer

1. First corpus: the Agda edition, or Lean replay.
2. Surface: one runnable Python source with two readings, or proofs in a
   separate non-executable notation.
3. Foundations: constructive and axiom-free like the `--safe` corpus, or a
   labeled classical mode for the Lean capstones.
4. Trust model: Agda-style trusted pattern matching, or a smaller eliminator
   core underneath.
5. Location: inside pcc with a public command, or a sibling project that pcc
   compiles until P3 shows the native checker working.
6. Equality. Decided on 2026-12-22: uniqueness of identity proofs holds only at
   first-order data, so univalence is not refuted
   ([reasons and rules](proof-capability-study.md#choice-1-equality)).
7. What "required" means. Decided on 2026-12-22: every contract and every
   optimization that removes a check needs a proof, and a module may opt in to
   more ([options](proof-capability-study.md#choice-2-what-required-means)).

## Evidence boundary

- Read: this repository at `4e2feca72`; the Lean edition at `5474f4f`; the
  Agda edition at `7aaed61`.
- Executed: the syntax sketch under host CPython 3.15.0; tool version queries.
- Not executed: any pcc compilation, any Agda or Lean check, any export.
- External facts are search summaries from 2026-11-12 and are marked where
  they were not read first-hand.

## Implementation state

P1 and P2 of the route above exist. For P3, host pcc compiles the checker to
a native program that reaches CPython's verdicts
([results](#the-checker-as-a-native-program)). pcc1 has not compiled it yet.

Layers in `pcc/proof/`, trusted first:

- `terms`, `machine`: de Bruijn terms, values with closures, case trees;
  evaluation, readback and conversion with eta for functions and records.
- `kernel`: the trusted checker. Inductive families must be strictly positive
  and live in a universe as large as their arguments and indices. A function is a case
  tree: splits must cover exactly the constructors whose indices unify
  (deletion at first-order data only, solution, injectivity, conflict, cycle), and recursion must
  terminate by the size-change principle, also across a group of functions that
  call each other. A family may occur inside a parameter of another family
  that uses it strictly positively, such as `List[Tree]`. A `With` node abstracts the
  goal and chosen hypotheses over an expression and is re-checked against the
  original types. No axiom can be declared.
- `surface`: the only module that reads Python syntax; anything outside the
  fragment is rejected with its position.
- `elaborate`, `session`: untrusted elaboration of implicit arguments, match
  statements, operators and module imports; every result is re-checked by the
  kernel.
- `runtime`, `prelude`: the run-time meaning of the primitives, and 37 checked
  declarations that are also plain importable Python.

- `certificate`, `recheck`: the export of accepted declarations, and a second
  checker for them that shares no code with the kernel
  ([study](proof-capability-study.md#a-second-checker)).

Entry points: `python -m pcc.proof check PATH...`,
`python -m pcc.proof export CERTIFICATE PATH...` and
`python -m pcc.proof.recheck CERTIFICATE`.

The edition in `tests/proof/editions/church_turing` has eleven modules so far:
`LambdaDeBruijn`, `LambdaSubstitution`, `LambdaUntyped`, `LambdaParallel`,
`LambdaWeakHead`, `LambdaStandardization`, `LambdaSize`, part of `Demo`, and
since 2027-01-01 `LambdaNormalization` (a term with a normal form reaches it by
developing often enough, and whether a term is normal is decided),
`WeakHeadExamples` and `AbstractLob` (Loeb's theorem for any system with the
derivability conditions and diagonal sentences; a consistent one does not prove
its own consistency). What these three showed the checker to lack is in the
[capability study](proof-capability-study.md#what-three-more-modules-of-the-edition-showed).
The Agda edition has 75. It reaches the P2 exit: confluence, uniqueness of
normal forms and standardization are checked, and the
[proof map](../../tests/proof/editions/church_turing/PROOF_MAP.md) names the
Agda symbol behind each declaration. On 2026-12-22 host
CPython on macOS arm64 checked all 235 declarations, prelude included, in
0.36 s. The tests compare the two readings of the edition: for every closed
constant, the kernel's normal form with implicit arguments erased
equals the value CPython computes when it imports the module.

The surface keeps both readings in agreement by rejecting what would diverge:
calls must pass every parameter, function values are unary, a type parameter
may appear only in types because Python never receives it, `n - k` is
accepted only where `n` is known to be at least `k`, and every `match` is
exhaustive. `rewrite(eq, value)` replaces the left side of `eq` in the goal,
not in the context, and returns `value` when it runs; the elaborator turns it
into `subst`, so the kernel has no rule for it.

`x = value` and `x: T = value` name a value inside a function. The checker
rejects what Python would read differently: binding a name again, binding a
name that an earlier lambda refers to, and using a module's name in a function
that also binds it. `value.field` works on a family with one constructor. The
elaborator declares each projection as an ordinary function, and a field has
none when its type mentions an argument the family does not give. Adjacent
functions may call each other; while a group is being checked none of its
members computes, and none may occur in a member's type.

Families may use each other, as `Tree` and `Forest` do, when their classes are
written first and all their constructors follow. Their parameters are the same.

A family declared on its own is a record when it has one constructor with
at least one field, no index, and no occurrence of itself. A record equals
its constructor applied to its fields. For example, `p` and
`Both(p.left, p.right)` are the same without a proof, and a
`match` on a record computes when its constructor is not known. A field of a
value counts as a part of it, so a function may recurse on `t.both.left`.

A value may be written `...`. The checker then refuses the declaration and
reports, for every such place in it, the type needed, the names known there and
which of them would do. `check --json` gives the same as data.

`follows(e1, e2, lemma)` proves an equation from others: it chains them, turns
them around, replaces equals inside calls, computes again when an equation tells
which constructor an argument is, and applies a named lemma wherever one side of
it occurs, proving equations the lemma asks for. It does not rewrite under a
binder or inside an argument that a type depends on. The search is untrusted;
its result is a term over `sym`, `trans` and `cong` that both checkers check.

A universe holds the members of the smaller ones: a `Type` may stand where
`Type1` is asked for, and a function into `Type` where one into `Type1` is. The
domain of a function type and the arguments of a family stay exact, so
`List[Type]` is not `List[Type1]`; its elements may still come from `Type`.

A type parameter may be a family, as `P` in `P(n)`. The checker finds it when it
is applied to different variables, and otherwise takes what the result type says
about the argument as a last guess, which the kernel then checks.

Known limits: a type parameter that nothing determines must be written, and
no automation beyond equations and [linear arithmetic](proof-capability-study.md#what-each-capability-is-for). Indices in a constructor's base class are evaluated by CPython
at class creation, which is harmless only because the result is discarded. Numerals are native: a literal of any size is one term,
and the prelude's `+`, `*`, `-`, `<`, `<=` and `==` on literals compute on
machine integers once the kernel has found each definition identical to its
reference, so a bound such as `2**63 - 1` is decided by computation.

The `match` gap from item 4 of the assessment was confirmed: natively compiled
`case App(f, a)` on a dataclass raised `TypeError: object of type 'App' has
no len()`, where CPython matched. The owned parser now lowers class patterns
through `__match_args__` and keyword attributes, and compile-time `@dataclass`
expansion defines `__match_args__`; see `tests/python/test_match_class_patterns.py`.

### The kernel's core rules, proved

`pcc/proof/rules_*.py` state the kernel's own rules for variables, universes,
function types, functions and application, and for the type of numbers with zero,
successor and recursion over a number, as data of the system, and prove:

- Two reductions of one term can be joined (`confluence`). A universe never
  equals a function type, and equal function types have equal parts.
- A universe fits only one that is at least as large. If one function type fits
  another, the domains agree up to conversion and the results fit
  (`sort_fits`, `prod_fits`).
- Replacing a variable by a term of its type keeps types (`typed_put_in`), and
  so does reduction (`typed_pars`).
- Every type is a member of a universe (`type_sort`), which is why the kernel
  need not check a function's result type. Every typed term has a type that fits
  all its others (`least_type`).
- `infer` returns a type together with its derivation, so its answers are
  correct by construction.
- A closed term without a redex is no proof of falsity (`no_finished_proof`).
- The type of numbers is a member of the first universe. It fits only its
  conversion class (`above_num`, `below_num`). A well-formed type in that
  class reduces to the type of numbers (`reaches_num`).
- A recursion over a number has the type that its motive gives for the number
  (`rec_type`), and the result may be a term or a type. Over zero it reduces to
  its first case, and over a successor to its step applied to the number before
  and to the recursion over it (`rec_at_zero`, `rec_at_succ`). Each statement
  above holds with these two reductions.

`tests/proof/test_rules.py` states these claims again, changes seventeen rules or
definitions and sees the proofs refused, and gives the same terms to `infer`
and to the kernel that runs: every term of up to five symbols in three
contexts, 4,500 larger ones, most with redexes, every term with numbers of
up to four symbols in two contexts, and 1,728 recursions whose parts are right
or wrong, in each of two contexts. The kernel's `Nat` stands for the type of numbers, and
a function `rec` that the test declares in the kernel by its two cases stands
for the recursion. Both accept the same terms with the same types, and the
machine ends in the numeral that the proved reduction ends in.

What is not covered:

- Record uses are interpreted through field binders as described below.
  The core term grammar has no general declaration or pattern compiler.
- Numbers are the one data type of these rules, with one recursion. The rules
  leave out inductive families in general, case trees, level parameters and
  numerals written as literals. What is proved about them stands in the next
  sections, apart from these rules.
- That every reduction of a typed term ends is not proved. That some reduction
  ends in a normal term is, in "Every typed term has a normal form" below, and
  "The core rules, decided" uses it in place of the bound that `infer` takes.
- Tests compare `kernel.py` and `machine.py` with the proved checker. The
  source of those modules as a whole has no equivalence proof. They call
  proved programs for termination, omitted branches and record comparison.

### Function equality at a common type

`rules_eta.py` checks expansion at a dependent product. Applying a shifted
function to the newest variable gives the codomain. The expansion has the
original type and agrees with the function on every argument. Contracting
eta on raw annotated terms would lose the domain. The module gives two
different normal identities that such a step would identify.

`rules_eta_compare.py` decides beta agreement after one fresh application.
`rules_eta_results.py` normalizes the common type and continues at each
leading product. Both work within the tower of the supplied derivations.
The second comparison handles functions returning functions and types
that compute to products.

`rules_eta_index.py` checks the indices of a neutral family `Q`.
The applications `Q f` and `Q (lambda x: f(x))` can be distinct beta
normal forms. A substitution may replace the family by a function that
computes on the index. In `rules_eta_transport.py`, `applications` proves
that comparison survives such a substitution and `transport` carries
membership to the other type, including when the head starts computing.

`Fits` uses this comparison at types and product domains. It allows
universe growth only along results. The implementation separates
comparison from ordinary computation.

- `rules_extensional.py` proves confluence of parallel beta, eta and
  number computation on comparison terms. `rules_erasure.py` fixes
  lambda labels to a single annotation, preserves product domains and
  embeds ordinary computation. `Ext` requires a common reduct of those
  comparison copies. The typing rule for a lambda still checks its domain.
- `rules_eta_lift.py` recovers ordinary computation followed by shortening
  for a typed input. A type cannot compute to a lambda. The original
  annotated type therefore exposes an actual universe, product or number
  head when the comparison requires one.
- `rules_short.py` removes a final application to the bound variable
  only if the function is independent of that variable. On normal terms
  `rules_short_normal.py` proves stability and uniqueness of the result.
  This gives both directions of the equality decision.

In the regression, `q` has type `Q (lambda x: f(x))` and `g` expects
`Q f`. The derivation `apply_at_expansion` retains the dependent result
of applying `g` to the original `q`. The running kernel, `infer`, `decide`
and quick inference accept the application. All four reject replacing
the expansion by the identity function when `f` is a free variable.
`rules_eta_application.py` proves validity of both five-entry contexts
and the two answers of `infer` at zero fuel. It also constructs the
typing derivation for the accepted application.

### Record equality at a fixed instance

The smallest witness needs one field and one neutral value. For
`r : Box` with a number field `x`, the machine compares `r` equal to
`box(r.x)`. If get and box are ordinary functions on an opaque type, the
same two expressions are distinct normal forms even with function eta.
`rules_record_gap.py` proves that distinction. Giving an arbitrary function
the name of a projection cannot justify converting terms of its carrier.

The two parts of the implementation share a checked field traversal.

- In `Machine.record_of` and the constructor/neutral branch of conversion,
  `rules_record_scan.py` checks saturation and compares constructor argument
  `p + i` with projection `i`, where `p` counts the parameters. It proves
  necessity at every in-range index and sufficiency of all field comparisons.
  The signature provides the record flag. The machine supplies projections
  and recursive conversion. The certificate rechecker has its own algorithm.
- `rules_record.py` interprets a record at one instance with parameters
  fixed. Each field type can refer to the preceding fields. A subject
  supplies its projections and a constructor supplies its arguments.
  A consumer is a term in the context extended by these fields.
  `rules_record_check.py` checks the telescope, projections, value and
  consumer. Its result is an ordinary core typing derivation.
- `rules_record_equal.py` shows that two such values agree field by field
  exactly when all consumers agree. Substitution preserves agreement.
  `rules_record_decide.py` computes a sufficient tower height from both
  derivations and uses the field traversal on normalizing observations.
  A bounded attempt to obtain the derivations may run out of fuel.
  Comparing checked values at the required height gives a decision.

In `rules_record_application.py`, `Q` is an arbitrary family over Box.
Its form under the field binder is `Q (box x)`. Applying it to a subject
instantiates x with the projection. Applying it to a construction uses
the supplied field. The module proves the actual answers of `infer_call`
and `infer` on `g q` when q has index r and g expects the reconstruction
of r or a box containing zero. The kernel test uses the native declaration
and projection syntax. Both accept the reconstruction and refuse the
changed index. The general `apply_equal` proof retains a result type
that depends on q.

### From a record declaration to its projections

A well-typed reader alone cannot establish that a family is a record.
For a recursive constructor `roll : R -> R`, the identity function on R
has the reader's type. The family still fails record qualification.
`rules_record_decl_gap.py` checks this distinction. For a genuine
record with a field A that is a type and a field x of type A, the type
of `r.x` is `r.A`. It can be derived before r has a constructor value.

The kernel uses two more checked programs.

- `rules_record_eligible.py` decides the exact shape condition and
  absence of self references in the normalized binder domains.
  `Kernel._is_record` supplies the group and constructor counts and the
  occurrences from quotation. The constructor result is excluded.
- `rules_record_prefix.py` opens the constructor at the chosen universe
  levels using the family's arguments and then the earlier projections.
  For field i, the traversal reads exactly projections 0 through i - 1.
  Its trace determines a unique result. Changing any field starting at
  i leaves that result unchanged. The kernel supplies closure application
  and domain extraction. The certificate reader remains independent.

In the core model, `rules_record_occurrence.py` locates the family name
under each successive binder. Its absence in a normal domain is equivalent
to independence under substitutions differing only at that name.
`rules_record_projection.py` instantiates the kernel traversal with
substitutions and proves that each selected value has the computed type.
`rules_record_open.py` obtains the projections from the declaration's
variables. `rules_record_specialize.py` proves that actual parameters
retain their order and cannot capture the new field variables.

`rules_record_declaration.py` builds the parameterized header, checks
field universes, decides eligibility at the computed height and types the
projections and reconstruction at legal arguments. `rules_record_values.py`
checks constructor fields at that instance. Reassembling all projections
recovers every checked row. The field decision compares such rows with
the fresh record. Tests use a four-field family with two parameters,
including a family-valued parameter and a field that is itself a type.

The model handles a declaration at a chosen level instance. It uses
the record shape with a single constructor returning the family at
its declared parameters. The live kernel still checks general inductive
headers and positivity, instantiates symbolic levels and quotes values.
The proofs concern the programs and rules above. Tests compare their
interfaces with the kernel on concrete declarations.

### A condition inside a function can be used in its proof

`if x < y:` inside a function distinguishes the cases of a computed value. The
elaborator gives such a distinction a function of its own (`pcc/proof/lift.py`)
whose last argument is that value. A call that cannot go on then shows what it
waits for, and a proof that writes `if x < y:` again gets both cases reduced.
The kernel checks the new function like any other. If it refuses one, the whole
declaration is read again in the plain form.

This makes more functions call each other. Termination checking therefore looks
only at parameters that can shrink on the way round and claims nothing about the
others, which can only make it refuse more.

### Loops and assignments

A checked function may assign to a name again, with `=`, `+=`, `-=`, `*=` or
several names at once, and may use `for i in range(n)`, `while`, `break`,
`continue` and `return` inside loops. Python runs the source as it is written.

- One round becomes a function from the changing values to their next values. A
  `for` loop is that function applied `n` times (`repeat` in `pcc/proof/loops.py`),
  so a proof by recursion on `n` sees the loop unfold.
- `while` starts with `decreases(size)`. The checker has to show that the number
  shrinks in every round that goes on. `loops.py` proves that the loop then ends
  with its condition false, and that it equals its first round followed by the loop.
- An annotated name keeps its annotation, which is read with the values of the
  moment. `ok: Eq[2 * s + k, k * k]` is therefore an invariant: each assignment
  to `ok` has to prove it for the new `s` and `k`. After a loop its invariants
  and its false condition are what is known about it.
- Inside `if`, and after `while`, `linear` knows the condition. `given()` is the
  proof of it.
- `assert test` has to be shown to hold, and `raise Error("...")` never to be
  reached. Both use the equations and conditions known at that place. What
  follows an `assert` knows its condition.
- Not allowed: `else` after a loop, a
  `while` loop that calls the function it stands in, a loop name that has a value
  before the loop, and a lambda that refers to a name which is assigned later.

`tests/proof/test_loops.py` compares random programs with loops against CPython.
The kernel gained no rule. It can now declare a helper function while another
function is being declared.

### Python's own values

A checked function uses Python's types directly; no class of the library stands
between it and the program that runs.

| Python | In the logic | Shown first |
| --- | --- | --- |
| `n // m`, `n % m` on naturals | `div`, `mod` in `pcc/proof/division.py`, with `n == m * (n // m) + n % m` | `m` is not 0 |
| `list[A]`: `[a, *xs]`, `xs + ys`, `len`, `sum`, `xs[i:j]`, comprehensions, list patterns | an inductive list, `pcc/proof/lists.py` | |
| `xs[i]`, `s[i]` | `item`, `letter` | `i` is below the length |
| `for x in xs`, `enumerate(xs)`, `zip(xs, ys)` | `each`, `numbered`, `zipped` | |
| `tuple[A, B]` to six items, unpacking, `t[0]` | a record for each length | |
| `str`: literals, `+`, `len`, slices, `==`, iteration | the numbers of its letters, `pcc/proof/strings.py` | |
| `f(x, by=2)`, `def f(x: Nat, by: Nat = 2)` | the same call with every argument | |

What a condition says is known where Python reads the next part: in both sides of
`a if test else b`, to the right of `and` and `or`, and below `if`, `while` and
`assert`. So `xs[0] if len(xs) > 0 else 0` and `i < len(xs) and xs[i] == x` are
accepted as they stand. `a - b` is accepted where `b <= a` is known.

A list is a value here, so nothing may change one: `xs += ys` and `xs.append(x)`
are refused, because another name could hold the same list. Objects that change,
dictionaries, sets, floats, `try` and generators are not in the checked language
yet. `tests/proof/test_lists.py` and `test_python_forms.py` run every program
in CPython as well and compare the results.

### What `linear` knows, and the library

`linear` proves equations and inequalities between sums. Without being asked it
also uses:

- products of unknowns, multiplied out and brought into one order
  (`pcc/proof/ring.py` proves the rearrangement); it does not find that a product
  of larger factors is larger, `mul_mono_right` says that
- quotient and rest for a divisor that is written out: `n == 10 * (n // 10) + n % 10`
  and `n % 10 < 10`
- `a - b + b == a` where the other facts give `b <= a`
- the lengths of joined, sliced, mapped, filtered and reversed lists

`(a + b) * (a + b)` equals `a * a + 2 * (a * b) + b * b` is therefore
`return linear()`. Reasons that need whole numbers, such as `2 * a != 2 * b + 1`,
are not found.

| Module | Programs | Proved |
| --- | --- | --- |
| `numbers.py` | `gcd`, `power` | quotient and rest are the only ones; laws of divisors; `gcd` divides both numbers and every common divisor divides it |
| `sorting.py` | `merge_sort`, `count` | the result is sorted and holds every number as often as before |
| `induction.py` | recursion down a size or a relation without endless ways down | the step may use every smaller case |
| `finite.py` | a question about each number up to a bound, for sources with a table of constants | the bound is a number |
| `lists.py`, `strings.py`, `division.py` | what Python's own operations mean | their usual laws |

`tests/proof/test_library.py` runs these programs in Python against the standard
library and uses the theorems from other files.

### The core proves no falsehood

`pcc/proof/rules_consistent.py` reads each type as the terms that belong to it. A
free variable that stands for a type is read as a type without members. Every
typing rule leads from terms that belong to their types to a term that belongs to
its type (`sound`), so a closed term of type "everything" would belong to a type
without members (`nothing_proves_all`). This speaks of all closed terms, also
those that still compute, where `rules_falsity.py` spoke of finished ones. The
type of numbers is read as the terms that compute to zero or to the successor of
such a term, and a recursion belongs to its type by induction on how its number
is read (`rec_member`).

How the types of one universe are read is said in a larger universe of this
language. `stage_0` and `next_stage` build the readings one universe at a time,
and `none_so_high` turns `n` of them into a proof for every derivation that
speaks of at most `n` universes. Each derivation speaks of finitely many. A
single proof for all of them at once is out of reach for any such system, because
it would prove its own consistency. `tests/proof/test_consistent.py` builds five.

### Every typed term has a normal form

`pcc/proof/rules_normal.py` proves that a typed term and its type reduce to terms
without a redex (`typed_halts`), in any valid context. A type is read as a set of
terms that halt and that holds every term reducing to a variable applied to
normal arguments. A function belongs to a function type when it halts and sends
members of the domain to members of the result. A term belongs to the type of
numbers when it computes to zero, to the successor of such a term, or to a
neutral term: a variable applied to normal arguments, or a recursion over a
neutral number. A recursion belongs to its type by induction on that reading
(`rec_belongs`). Over a neutral number it is neutral, and the type it then has
is read from the motive (`motive_meant`).

The functions of these rules carry their domain, which plain lambda terms do not,
and a proof for plain terms says nothing about a redex inside a written domain.
Here the domain is a type, so it halts as a member of its universe, and the body
halts because a variable is a member of every type (`lam_halts`, `halts_body`).

The readings are built one universe at a time as in the section above (`ground`,
`taller`), and `halts_so_high` turns `n` of them into a proof for every derivation
and context that speak of at most `n` universes. The proof is a program: applied
to a derivation it returns the normal form. `tests/proof/test_normal.py` builds
five universes, reads six normal forms off the proof, one of a function whose
domain has a redex, one of a number and one of a recursion under variables, and
sees seven wrong readings refused.

What this does not give: that every order of reduction ends, and any of the rules
that the proved core leaves out.

### The core rules, decided

`pcc/proof/rules_decide.py` answers three questions with a proof either way, and
without a bound on the work:

- Whether two terms that halt have a common reduct (`alike_decided`): exactly
  when their normal forms are the same term.
- Whether one type that halts fits another (`fits_decided`), by comparing
  the eta-short copies of the normal forms.
- Which least type a term has, or that it has none (`decide`), and whether it has
  a given type (`check`). Where `infer` answers `Nothing`, `decide` returns a
  function from any typing of the term to a contradiction.

`decide` asks for the normal form of each type it meets, so it takes a proof that
typed terms halt. `rules_normal.py` has that proof for derivations that speak of
at most `n` universes, and none covers all of them. The proof may therefore
decline, and `decide` passes the reason on. With `in_universes(n, ...)` the reason
is a typed term whose derivation speaks of more than `n` universes. Where nothing
is declined the answers are decisions (`typing_decided`, `checking_decided`).

`tests/proof/test_decide.py` states the claims again, sees eight wrong decisions
refused, and runs `decide` beside the kernel on every term of up to five symbols
in three contexts, on 400 larger ones with redexes, on every term with
numbers of up to four symbols in two contexts, and on 108 recursions in each of
two contexts. With six universes nothing is declined, and both accept the same
terms with the same types. A member of a type that a recursion computes is
accepted by `decide` where `infer` with three steps finds nothing.

What it costs: run as a program, `decide` is slow where types compute. Each
derivation carries the evidence that its types are types, every conversion adds
more of it, and the proofs walk that evidence as a tree. A member of the type of
functions of `k` numbers, a type computed by recursion over `k`, applied `k`
times, took 0.9, 4.3, 14 and 50 seconds for `k` from 1 to 4 on one machine.
`infer` has the same growth with a smaller factor. The tests therefore use
small numbers, and the decision is not yet a checker to run on proofs of size.
The next section has the checker to run.

`rules_total.py` proves that substitution, type formation with enough room,
and parallel reduction preserve the universe bound. In `rules_decide_total.py`,
`bound(valid, t)` takes the maximum of 2, the height of the context derivation
and `k + 3` for every `Sort(k)` in the term. The third level lets a function
body have a type whose own type must be formed. The bound is sufficient,
not claimed minimal.

For every supplied tower of at least this height, `total` proves that
`decide(in_universes(...), ...)` cannot decline. The positive case bounds
the derivation and leaves room for `type_sort`. The negative case refutes
every typing. Thus `below_tower` gives `Dec[Found[ctx, t]]`. The tests build
a tower from the bound, including for a nonempty context. Constructing the
tower still takes a separate instance at each height. Equivalence with the
checker in `kernel.py` remains open.

### The checker without its derivations

`pcc/proof/rules_quick.py` has `type_of`, the search of `infer` that answers with
the type alone. Each step of `infer` has a counterpart that works on types:
`place` for the variable, `level_in` for the universe a type reduces to,
`parts_in` for the domain and result of a function type, `does_fit` for
`find_fits`, and one function for each kind of term.

`erased` proves, for every bound on the work, context and term, that the type
`type_of` answers is the type `infer` answers, and that one declines exactly
when the other does. So:

- `sound`: a type that `type_of` answers is a type of the term.
- `in_a_universe`: a term whose quick type reduces to a universe is a type in it.
- `checked`: a term that `type_of` accepts as a member of such a type is a
  member. The derivation exists, and `type_of` did not build it.

The program to run is `type_of`, and what is proved about `infer` holds of its
answers. Measured on one machine on 2027-01-01: five lemmas of arithmetic,
proved by induction in the core (`cong_suc`, `zero_add`, `suc_add`, `add_comm`,
`add_assoc`, proofs of 35 to 651 symbols), are accepted in 0.03 seconds together
with eight rounds of reduction; through the derivations `add_comm` was not
inferred in 60 seconds. The member of the type of functions of `k` numbers,
applied `k` times, takes 0.004, 0.02 and 0.12 seconds for `k` of 16, 32 and 64.
Through the derivations `infer` took 0.02 to 1.55 seconds for `k` from 1 to 7 and
`decide` 0.4, 2.4, 9.8 and 27 seconds for `k` from 1 to 4. Most of the time of
`decide` is the proof that typed terms halt, run as a program for each type.

`tests/proof/test_rules_quick.py` states the claims again and sees eight quick
checkers that answer otherwise refused. It runs both checkers on every term of
one and three symbols and 600 of five in three contexts, on every term with
numbers of up to four symbols in two contexts, and on 400 recursions in each of
two contexts: the answers are the same. It checks the five lemmas in under ten
seconds, and sees each proof refused for the statements of the other four.

`rules_quick_complete.py` proves the converse for a sufficient number of
rounds. A run to a normal form bounds the rounds of `settle` by its length.
On normal types `does_fit` recognizes exactly `Fits`. Combining these bounds
along `decide` gives `complete`. If the decision answers `Has(p, ...)`, there
is a budget from which `type_of` always returns `Just(p)`. For `HasNone` it
returns `Nothing()` at every budget. `tower_complete` excludes the third
case at the universe bound. Doubling the budget therefore eventually finds
a type when one exists. A single `Nothing()` cannot establish rejection.

The terms are those of the core. pcc's own libraries also use declared
data and matches, which the core does not have.

### What closed terms reduce to

`pcc/proof/rules_canonical.py` draws the consequences of normal forms for terms
without free variables:

- A neutral term waits for a variable, also when it is a recursion over a
  neutral number, so no closed typed term is neutral
  (`closed_not_neutral`), and a closed typed term reduces to a universe, a
  function type, a function, the type of numbers, zero or a successor
  (`canonical`).
- A closed term of a function type reduces to a function (`closed_function`), and
  a closed type to a universe, a function type or the type of numbers
  (`closed_type`).
- A closed term of the type of numbers reduces to a numeral: zero under
  successors (`closed_number`).
- Falsity has no proof (`nothing_proves_falsity`): a proof would reduce to one
  without a redex, which `rules_falsity.py` excludes. This is a second proof of
  what `rules_consistent.py` shows, by normal forms and the fact that reduction
  keeps types, and like it for each number of universes.

`tests/proof/test_canonical.py` states the claims again for four universes, sees
six wrong claims refused, and runs the proofs on every closed term of up to five
symbols that has a type: each reduces to the kind of value its type asks for.
It also runs `closed_number` on every closed term with numbers of up to six
symbols: each that has the type of numbers reduces to a numeral, the one that
reduction by steps ends in. So do closed recursions: `2 + 3` and twice twice
two, with addition and doubling defined by recursion, reduce to the numerals
five and eight.

Numbers are the only data of the core so far. A closed number may be computed
by recursion and still reduces to a numeral. There is no statement here about
other data.

### The same rules in Lean, for every universe

The proofs above hold for each number of universes and no proof in pcc covers all
of them: the reading of `n + 1` universes lives one universe above the reading of
`n`. Lean's propositions have no such levels, so there one proof does.
`church-turing` at `96de98e` has it:

- `Start/MLTTPTSCumulative.lean` states these rules, a constructor for each of
  `At`, `Typed`, `Valid` and `Fits`, and proves that a term typed in a valid
  context, and its type, have normal forms (`MLTT.Cumulative.typed_wn`). The
  reading of types and the order of the lemmas are those of `rules_normal.py`.
- Without the rule that a universe fits a higher one, the rules are the pure type
  system `mlttPTS` of that repository (`typed_alike_iff`), which it proves
  normalizing in every order of reduction (`Start/MLTTPTSNormal.lean`) and
  consistent (`MLTT.mlttPTS_consistent`, `Start/MLTTPTS.lean`).

What this says about pcc: the hypothesis of `typing_decided` and
`checking_decided`, that every typed term halts, is a theorem for the rules
without numbers. The proofs of pcc do not rest on it: they stand in this language
alone, and `decide` takes its halting proof as an argument, built for the number
of universes that is asked for. The Lean statement has no numbers. That the Lean
rules are these rules is by reading the two side by side; no tool checks it.

### Why recursion ends, proved and run

`pcc/proof/terminate.py` holds the kernel's test on recursive calls. The kernel
lists the calls and the paths they make and asks `terminates`, an ordinary checked
program. `no_endless_run` proves that when it accepts, every state is accessible:
whatever the arguments are, no run of these calls goes on for ever, provided that
the order on arguments is transitive and well founded. What remains to be trusted
is that the kernel reads the calls and the relation between arguments correctly.
`tests/proof/test_terminate.py` states the theorem again, sees five wrong checks
refused, and compares the answers with the usual form of the principle.

### Which cases a match has, proved

A match must cover every constructor whose indices can agree with those of the
value. `pcc/proof/unify.py` settles such equations as the kernel does.
Values are finite trees there, and a function application may stand for any tree
that depends only on its arguments. It is proved that

- an answer of "no solution" means that there is none, so a left-out case can
  never arise;
- a solution says exactly what the equations say, and brings in no variable that
  they do not mention;
- whatever the remaining variables are, the solved ones can be given values that
  fit, and every solution arises in this way.

The kernel leaves out a branch only when this program agrees that it can never be
reached. Its own search still finds the solutions. Types play no part, so the
kernel's restriction on equations between equal things
is not covered. `tests/proof/test_unify.py` compares the answers with those of
the kernel on random equations.

### Why strictly positive declarations are safe, proved

`pcc/proof/rules_positive.py` lists the ways in which a family may occur in its
own constructors: as a field, under a function, next to or after other fields,
and inside another family that uses it in these ways. Each gives a shape with
places for members, at every universe level, and the two forms are translated
into each other. One family, `Made`, then stands for every such declaration, with
its constructor, matching and induction. A group of families is one family whose
index says which member is meant.

### Deciding strict positivity

A field of type `D` in a constructor of `D` rules out record eta. It is
perfectly legal for an inductive type. A field of type `D -> D` is illegal
even there. `rules_inductive_gap.py` proves why the record test rejects
both. `rules_strict.py` distinguishes them and proves that its executable
test accepts exactly the views satisfying the structural rules. For a
recursive reference it checks full application, uniform parameters and
absence from indices. For an older family it follows only the permitted
parameter positions, opening arguments of higher kind at fresh variables.

`rules_strict_group.py` checks each constructor's fields and result indices.
For a parameter to be positive, every constructor of every sibling must
pass and every later header domain must omit it. The live kernel calls
these checked programs. It still supplies normalized heads, fresh variables,
occurrence and conversion tests, and signature information. The independent
certificate reader computes its own answer. The term interpretation and
the simulation at the observation boundary are described below.

For the core syntax, `rules_inductive_ref.py` builds the reference to
an unindexed family at its parameters under any number of binders.
It uses the proved conversion test, including function eta.
`rules_inductive.py` derives observations from normal forms and proves
that the decision is independent of the chosen normalization.
`rules_inductive_family.py` checks an arbitrary list of constructors
against one header. Its result type is implicit in each constructor.
This earlier single-family entry takes formation fuel. The maximum of the computed
field heights suffices for the positivity decision. This covers direct
and functional recursion in a single family.

### From typed core groups to strict positivity inputs

`rules_extraction.extract(depth, fuel, previous, group)` takes a list of
earlier groups (newest first) and a new group. It replays the earlier
groups from the empty signature. Every stored parameter permission
comes from a group that passed formation and strict positivity.
An unsuccessful search, ill-formed input or unavailable history returns
`Nothing()`. A successful reading includes a decision on the extracted
tables. A negative decision refutes the structural rule on those inputs.

- `rules_mutual.py` introduces a nonempty group with shared parameters,
  dependent indices and explicit constructor results. Header slot zero
  names the most recently introduced family. Only the constructors see
  the group. Result heads must be the declared owner at its original
  parameters and exactly its index arity.
- `rules_spine.py` supplies a reduction path and a normal form, with a
  reconstruction equation for the head and arguments in order. Uniform
  references use function eta. Index absence means independence under
  substitution for the target.
- `rules_observe.py` relates each field to its view. A nested reference
  uses the earlier family's declared kind at that occurrence. Each
  argument instantiates the remaining kind. Higher-order arguments open
  at fresh variables, shifting the term and target under each binder.
- `rules_group_input.py` collects fields and result indices for every
  member and shared parameter. It also checks later header domains.
  `permission` and `enabled` prove both directions of the stored flag.

`rules_extraction_examples.py` computes the indexed, mutual and nested
examples inside the checker. `test_rules_extraction.py` translates the
same groups to kernel declarations and compares outcomes and permissions.
This correspondence covers the de Bruijn core at a selected universe
instance. Comparing against the independent reader exercises the live
implementation.

### Interpretation of accepted families

`rules_instance.py` locates a particular constructor in an approved
history. The position of each family survives extension by newer groups
and by local binders. Supplying actual parameters and dependent fields
gives a typed result that reduces to the declared member at its indices.

`rules_field_model.py` gives a term model. In a valid extension of that
signature, take a constructor symbol at its declared type. The proof
derives the type of the full application. Its construction tree is
indexed by type and realizing term. A dependent field uses the actual
realizations of its predecessors. A function gives a position at each
typed argument. An earlier family is visited at the specialized type
of the field, so nested and mutual cases use one positive family over
the history. In particular an arbitrary open term of data type does
not automatically supply a construction tree.

The checked introduction, case analysis, reconstruction and dependent
induction laws use `rules_positive.Declared`. In `rules_field_example.py`
the checker calculates the tag of a successor and uses induction to
calculate its depth. Both equal one by reflexivity.

### Which machine observations are checked

`rules_locations.py` relates local levels and signature slots to
de Bruijn indices under fresh extension. The table simulation in
`rules_simulation.py` and `rules_correspondence.py` handles flattened
products, nested slots, repeated headers and reordered constructors.
Its conclusion is equality of the group decision and each permission
bit. It requires an injective signature map, matching declarations,
arities and slot order, corresponding earlier permissions and coverage
of the observations in both directions.

The default inspector computes the primitives itself. The optional
`live` argument checks actual machine observations before consuming
them in either request tree.

- `rules_machine.py` evaluates an open term in a captured environment.
  Its primitive steps produce a reduction of the substituted source.
  A saved body takes an argument in the newest slot. Fresh opening
  first shifts the saved environment. Forcing joins the residual
  computation to the normal form obtained at the calculated tower
  height. The result retains its typing derivation.
- `rules_machine_quote.py` encodes levels, named slots and compact
  natural numbers. Decoding after encoding is the identity. A
  separate scope condition rejects an out-of-range level even if
  truncated subtraction gives an otherwise legal index. Scanning
  the image agrees with substitution independence.
- `rules_machine_certificate.py` decides whether a proposed quote
  is a typed normal reduct. It also checks occurrence and conversion
  results, including negative answers. The bridges `observed` and
  `compared` relate those bits to any independently normalized core
  operands. The caller of `certify` supplies no reduction path.
- `rules_live_request.py` proves that consuming a certified report
  descends in the formation or inspection tree. `live_inspection.py`
  calls the machine and checks the readback, occurrences, spine and
  parameter comparisons. A disagreement raises `Disagreement`.
  It cannot be mistaken for a negative declaration verdict.

The scope is the common term language at a concrete universe instance.
During inspection, open variables stand for signature entries,
including families yet to be admitted. For already declared families
use `live_inspection.Boundary(kernel, ctx, names)` with the names
in signature order. Its `evaluate(valid, term)` and
`compare(valid, left, right)` methods check individual calls.
Supply a kernel with the corresponding numeric declarations for
terms using natural numbers or the recursor. The host adapter and
the ordinary kernel remain Python programs. These proofs establish
what an accepted report means. They do not prove that arbitrary
Python calls terminate or that every external definition has this
semantics.

### Deciding formation without a search budget

`inspection.inspect_auto(previous, group)` takes raw groups with the
newest preceding group first. It replays the prefix in dependency
order. An invalid prefix or a refuted formation returns `Nothing()`.
Both positive and negative structural decisions return `Just(budget)`.
Use `inspection.decide_formation(ctx, valid, group)` for the proof
or refutation of `Typed[ctx, group]` itself.

- `rules_raw_query.py` obtains a least typing and normal forms of
  both the term and type, or refutes every typing. The tower height
  is calculated from the valid context and the input syntax. It
  decides both whether a term is a type and whether it belongs to
  a specified universe.
- `rules_raw_result.py` inverts application of a bare head. Every
  normal result has the same owner and arguments. This justifies
  rejection for a wrong owner, arity or uniform parameter.
- `rules_raw_formation.py` composes these decisions through dependent
  scopes, sibling declarations and constructor results. Each request
  makes progress at its computed tower. Accessibility excludes an
  infinite path. Every leaf contains a decision.
- `rules_raw_examples.py` computes two former search misses inside
  the proof language. The constructor returns its family through
  the identity, or by recursion on two successors. It also checks
  that zero reads back as a compact zero and rejects a changed digit.

```python
from pcc.proof.inspection import inspect_auto, inspect_raw
from pcc.proof.kernel import Kernel
from pcc.proof.prelude import Nil, Nothing, Yes
from pcc.proof.rules_extraction_examples import ROLL
from pcc.proof.rules_raw_examples import BETA, ITERATED

assert inspect_raw(0, Nil(), BETA) == Nothing()
assert inspect_raw(3, Nil(), ITERATED) == Nothing()
assert isinstance(inspect_auto(Nil(), BETA, live=Kernel()).value.value.decision, Yes)
assert isinstance(inspect_auto(Nil(), ITERATED).value.value.decision, Yes)
b = inspect_auto(Nil(), ROLL).value
assert (b.depth, b.fuel) == (1, 0)
assert isinstance(b.value.decision, Yes)
```

The older `inspect_raw(formation_fuel, previous, group)` keeps its
explicit limit for reproducing bounded searches.

### Computing sufficient limits after formation

An already approved state and a typed declaration can go directly
to `inspection.inspect_formed(previous, state, group, typed)`.

- `rules_run_total.py` stabilizes the actual reduction certificate at
  every sufficient limit. `rules_open_depth.py` proves that opening a
  higher-order argument at fresh variables preserves its inspection cost
  and that entry into an occupied slot strictly decreases the cost.
- `rules_kind_prefix.py` recovers all formal parameter binders of older
  families from the approved signature. `rules_typed_reading.py` uses
  the least type of each application prefix to construct a finite tree
  of typed requests for each field.
- `rules_schedule.py` computes the number of requests on the chosen path
  and the maximum number of developments per request.
  `rules_plan_progress.py` proves accessibility of this tree and progress
  given the tower at the requested finite height. The host constructs
  towers with `ground` and `taller`. The checked `advance` function selects
  the next subtree.
- `rules_typed_group.py` covers every member, constructor and parameter.
  Its `inspect` uses the computed bounds. Every pair of larger limits
  gives the same judgment. `rules_budget_example.py` computes the example
  above in the proof language itself.

The original raw search and the typed evaluator have different depth
units. Use the computed budgets with `rules_typed_group.inspect` and the
same state and formation evidence. These limits do not bound Python
recursion or wall time. The automatic formation decision uses its own
finite tower requests.

### A second kernel: equality as a path

`pcc/proof/paths` is a separate theory in which a proof of `x == y` is a line
from `x` to `y`, a function on the places from 0 to 1. Three things follow that
the main kernel cannot have together with its rules for data:

- **Univalence is a theorem and computes.** `ua` makes a path between types from
  an equivalence, and carrying a value along it applies the equivalence.
  `univalence` proves that paths between two types are the same as the
  equivalences between them.
- **Quotients.** `Quotient[A, R]` has the elements of `A` with a path between
  related ones. A function out of it has to give related elements equal results.
  `lift(...)(Cls(a))` is `f(a)` by computation.
- **Functions that agree everywhere are equal** (`funext`), in one line.

```python
def ua[A: Type, B: Type](e: Equiv[A, B]) -> Path[Type, A, B]:
    return lambda i: Glue[B, {i == 0: (A, e), i == 1: (B, id_equiv(B))}]
```

A type may have constructors that are paths; `sides` says where they end. The
circle has a point and a loop, and `circle.py` counts how often a path goes
round it by carrying 0 along the path:

```console
$ python -m pcc.proof.paths show pcc/proof/paths/circle.py twice back_three
twice = Pos(2)
back_three = Neg(2)
```

`Neg(2)` is minus three. The numbers come out of univalence by computation; an
axiom would leave them stuck.

What is trusted: `formula.py`, `terms.py`, `values.py` and `kernel.py`.
`source.py` reads the Python syntax and finds what is left out, and the kernel
checks the finished terms again. `tests/proof/test_paths.py` holds the theorems
that are computed and the attacks that are refused: a type that takes itself as
an argument, a universe inside a small type, a circle whose loop is not closed, a
quotient that tells related elements apart, boxes whose walls do not meet,
recursion that does not go down.

Its limits:

- The kernel's own rules are not proved, unlike those of the main kernel.
- Theorems do not pass between the two kernels.
- Families have parameters but no indices; a path takes the place of an index.
- `match` looks at one variable at a time. A type with path constructors is
  matched only as a parameter.
- A definition works in every larger universe as a whole; two levels cannot be
  chosen separately.
- `linear`, `follows` and holes belong to the main kernel.
- The files are Python syntax and their functions run on plain data in Python.
  A numeral stands for `Zero()` and `Suc(...)` in the checker only, so a function
  that is to run writes these. Boxes and glued types are computed by the checker alone.

### The checker as a native program

`pcc.proof` compiles with host pcc and the self backend. The program is 42 MB,
links only libSystem on macOS arm64 and parses source with pcc's own `ast`
module. `PCC_PROOF_NATIVE_CHECKER` names such a program, and `tests/proof` then
gives every accepted and rejected source to it as well as to CPython:

```sh
printf 'import sys\nfrom pcc.proof.__main__ import main\nsys.exit(main())\n' > build/checker.py
uv run python -m pcc --backend=self -o build/checker build/checker.py
PCC_PROOF_NATIVE_CHECKER=$PWD/build/checker uv run pytest tests/proof
```

On 2026-12-22 all 426 tests passed that way. The first complete run had not:
the native checker accepted three sources that bind a captured name again,
because `dataclasses.fields()` was empty in compiled code. The compiler now
publishes the fields. Compiling the checker also exposed wrong results for
nested and starred assignment targets, dataclass field options, values typed
`tuple` that are namedtuples, and `str.isidentifier()` outside ASCII. Each has
a regression test under `tests/python`.

`tests/proof/test_native_checker.py` keeps this true: it compiles the checker
and the path checker with host pcc and compares their output with CPython's
for 18 libraries and for five sources that must be refused. It passed on macOS
arm64 on 2026-12-24.

One run per library on a machine with other work, whole process:

| Library | Declarations | Native | CPython 3.15 |
| --- | ---: | ---: | ---: |
| `candidate_revalidation` | 47 | 0.13 s, 23 MB | 0.10 s, 35 MB |
| `reachability` | 62 | 0.24 s, 23 MB | 0.15 s, 35 MB |
| `arithmetic` | 85 | 0.82 s, 25 MB | 0.20 s, 35 MB |
| `linear` | 119 | 1.44 s, 27 MB | 0.35 s, 35 MB |
| `bounded_loop` | 126 | 1.76 s, 28 MB | 0.34 s, 36 MB |
| `integer` | 146 | 6.28 s, 41 MB | 1.43 s, 38 MB |

The native checker is slower, about four times on the larger libraries. A
profile of `integer` spends most of its time counting references, reading
thread-local state, probing dictionaries and dispatching `isinstance`.

Two limits remain. The program finds `prelude.py` and the libraries through
the source tree it was compiled from, so it cannot be moved to a machine
without that tree. The exit of P3 also asks for a build by pcc1, which needs a
pcc1 made from sources with these fixes.

### P2 example on the cycle collector

The [finite positions and vectors](../../pcc/proof/vectors.py) support a total
lookup and a length-preserving update. Induction proves that reading the
updated position gives the new value. A zero-length vector has no possible
position. Python erases the indices when a checked constructor class is
imported. The checker still sees each successor in its family index.

[Candidate revalidation](../../pcc/proof/candidate_revalidation.py) models
the stopped-world count check in the
[collector](../../pcc/runtime/py/freestanding_gc_backend0_collector.py).
For any number of internal edges, removing the collector's optional hold and
subtracting those edges recovers the external count. A positive count or a
registered borrowed root retains the candidate. The
[root bitmap theorem](../../pcc/proof/root_slots.py) applies the update
lemma to a registration published before revalidation.

```sh
uv run python -m pcc.proof check pcc/proof/root_slots.py
uv run pytest -x tests/proof/test_vectors.py tests/proof/test_candidate_revalidation.py
uv run pytest -x -m integration tests/python/test_gc0_candidate_revalidation.py tests/python/test_concurrent_collector_workers.py
```

On 2026-12-20 the host checker accepted 57 declarations in four modules.
It rejected subtracting an extra edge, ignoring positive counts, dropping
roots and reading the old bitmap. On macOS arm64 the C probe from
`666875f99` ran three times against the threaded runtime from `222b507d5`.
All 32 combinations per run matched the model. Separate native tests saw
the background worker progress alongside writes, including a run that
disabled automatic collection during the scan.

These results assume current identities, stable counts that fit the runtime
word, complete edge and root visits, and correct synchronization at the
handover. They do not establish those assumptions, graph traversal, liveness,
finalizer ordering or the safety of every interleaving. The native probes
exercise parts of that boundary.

### Preserving a path through the candidate graph

The [reachability model](../../pcc/proof/reachability.py) separates the
collector's sequence of slot visits from a witness that a particular
strong path occurs in that sequence. For example, if A is a registered
root, visiting A → B, an unrelated weak slot and then B → C marks C.
Visiting B → C before A → B need not do so. The collector must revisit
B's outgoing edge after it reaches B.

`keep_registered_path` proves that a witnessed endpoint is marked after
replay for every vector length, initial bitmap and visit sequence. The
induction preserves earlier marks through arbitrary intervening visits.
`weak_unchanged` proves that a weak visit alone leaves the bitmap intact.
The checker accepted 61 declarations across the three modules in this
example. The [negative tests](../../tests/proof/test_reachability.py)
reject three invalid witnesses and five changes to the propagation rules.

```sh
uv run python -m pcc.proof check pcc/proof/reachability.py
uv run pytest -x tests/proof/test_reachability.py
uv run pytest -x -m integration tests/python/test_gc0_candidate_revalidation.py
```

The [native probe](../../tests/python/test_gc0_candidate_revalidation.py)
adds edges after recording candidates. It compares 64 directed graphs on
three self-cycles with all eight choices of root set. Each selected edge
is stored twice. An independent search checks the model. A separate
69-object graph forces worklist growth and leaves one isolate. The
probe compares the identities present in an owned snapshot before
unregistering the roots, then checks the remaining collection count.

On macOS arm64 the pcc0 and pcc1 compilers at `a32b8b81b` each built
the same C probe against the threaded runtime. Both binaries linked
only libSystem. Each ran three times. All six runs returned zero with
empty stderr and all 546 expected lines, including the 32 original
count cases and the 513 graph cases. The checker ran on host CPython.

The theorem assumes that the visitor reports the current strong edges in
the required order. Proving that the worklist produces such a trace,
including across a concurrent handover, remains open.

### Rechecking a changed graph after handover

The [handover proof](../../pcc/proof/handover.py) combines the two results.
For either a current borrowed root or at least one counted external owner,
the collector marks every endpoint with a current strong path witness.
The earlier selection can be arbitrary. It cannot substitute an old count
for the one observed with the world stopped. The [negative checks](../../tests/proof/test_handover.py)
drop a root, lose an external count, restrict publication to unselected
objects or subtract a collector hold unconditionally.

The [native test](../../tests/python/test_gc_handover_revalidation.py)
starts with four isolated old self-cycles. It requires discovery to hand all
four to the young collector, then reacquires them through weak references
and adds A → B → C. With no root the young pass reclaims four. With a
counted owner or borrowed scheduler root at A it reclaims D, preserves
the identities of A, B and C, then reclaims all three after release.
The concurrent case checks for a positive worker batch count after
acquiring the worker's completion flag. The serial control requires zero.

On macOS arm64 the [C program](../../tests/python/fixtures/gc_revalidate_handover.c)
ran against the threaded runtime from `a32b8b81b`. Each compiler built a
binary linked only to libSystem. Three runs for each of the six cases per
compiler matched the model. The [dual-compiler test](../../tests/python/test_gc_handover_revalidation.py)
also passed all twelve cases on each of macOS arm64 and Linux arm64
using the runtime and compilers at `8211d64bb`. Linux ran in an isolated
arm64 container. The test checks the exact live bitmap and both
reclamation counts.
The proof assumes a coherent current view.
The test exercises one ordering of mutations. Neither establishes race
freedom, completeness of root discovery or progress under every schedule.

```sh
uv run python -m pcc.proof check pcc/proof/handover.py
uv run pytest -x tests/proof/test_handover.py
uv run pytest -x -m integration tests/python/test_gc_handover_revalidation.py
```

### No interleaving frees a reachable object

This is the first part of P6. Two modules state and prove the collector's
safety for heaps, batches and runs of any size.

[The verdict](../../pcc/proof/collection.py) models one stopped view: the
strong references, the counts, the collector's holds, the borrowed roots and
any batch of objects. `only_reclaimed_refer` proves that every object that
refers to a reclaimed one is reclaimed with it. `reclaimed_is_unowned`,
`reclaimed_is_no_root` and `pending_release_is_kept` add that no thread owns
it, no root names it and no thread is about to free it. The marking work is a
list of seeds and scans in any order. The only premise is that the pass ended:
its queue is empty and no seed was skipped. The proof keeps the invariant that
a marked object is queued or has all its references marked.

[The heap](../../pcc/proof/heap_safety.py) is a state machine with eleven
moves. A run is any finite sequence of allowed moves, so it covers every order
in which threads, finalizers and the collector take turns. `run_good` proves
that each move keeps counts exact and names only live storage.
`reachable_is_live` and `no_reference_dangles` follow for every run from the
empty heap. The second also covers garbage that waits for a later collection.

| Move | Runtime | What the runtime must ensure |
| --- | --- | --- |
| `Acquire`, `Release` | `py_incref`, `py_decref`, a collector thread's `_hold` and `_release` | The count changes atomically, and only a live object is acquired |
| `Link`, `Unlink` | Field and container stores | The slot and both counts change as one step for any observer |
| `Allocate` | Object allocation | A cell is reused only after its storage was released |
| `Root`, `Unroot` | Registered roots without a count | The root is registered while the object is live |
| `Hold`, `Unhold` | `_COLLECTOR_HELD` in `_collect` | One hold for each member of the batch |
| `Dispose` | The last `py_decref` | The count is zero and no borrowed root remains |
| `Collect` | The verdict and disposal in `_collect` | The world is stopped, visitors report every strong reference, the root walk is complete, and the batch that is freed is the batch whose references were subtracted |

The concurrent discovery pass in
[the incremental module](../../pcc/runtime/py/freestanding_gc_backend0_incremental.py)
needs no move of its own beyond its holds. It only selects candidates, and the
theorem holds for every selection, stale or wrong.

**A defect the proof found.** The last obligation of `Collect` did not hold.
After finalizers ran, the runtime recomputed reachability over all objects but
freed only the original batch. A finalizer could store its object in another
object that lost its last owner at the same time. Both were then unreachable,
only the first was freed, and the second one's finalizer read freed storage.
`_recheck_batch` in
[the collector](../../pcc/runtime/py/freestanding_gc_backend0_collector.py)
now subtracts references from the batch alone. The
[native test](../../tests/python/test_gc_finalizer_stores_in_garbage.py)
compares the program with CPython.

The [tests](../../tests/proof/test_heap_safety.py) check a run that does
collect a cycle, so the premises can be met. Eight unsafe variants fail in the
kernel, the defect above among them. Random runs of the same functions in
Python agree with an independent search. The second checker accepts both
modules.

What this does not establish:

- The table is a reading of the source, except for the part that
  [the source proof](#what-is-proved-about-the-source) covers.
- The moves are atomic. Lock and memory ordering, and the parts of one store
  that another thread can see, are outside the model.
- Counts are unbounded, and weak references are not modelled.
- Safety only. That garbage is collected in the end, that marking ends and
  that finalizers run once are separate statements.

```sh
uv run python -m pcc.proof check pcc/proof/heap_safety.py
uv run pytest -x tests/proof/test_heap_safety.py tests/proof/test_recheck.py
uv run pytest -x -m integration tests/python/test_gc_finalizer_stores_in_garbage.py
```

### From the model to the runtime source

On 2026-12-23 the maintainer set the goal: both the model and the
implementation of the concurrent collector are to be proved. The section above
covers the model. This is the plan for the implementation. The next section
says what exists.

1. **Memory.** A checked module defines the runtime's raw memory and the
   meaning of the operations in `pcc.unsafe` that the collector uses: loads and
   stores of both widths, pointer arithmetic, bit operations and atomics.
2. **Extraction.** A small translator reads the runtime's own source and
   writes each function as a checked definition over that memory. A loop
   becomes a recursion with a bound. A test repeats the translation, so a
   change of the source without its proof fails. The translator is trusted.
   [A script](../../scripts/check_proof_sources.py) repeats all translations
   and, as a hook, stops a push that leaves one behind.
3. **The verdict.** For each function prove that it does what the model says,
   in this order: `subtract_slot`, `mark_slot`, `mark_reachable`,
   `_recompute_subset`, `_recheck_batch`, then `_collect`. The model's premises
   about counts and seeds become theorems about these functions.
4. **Visitors and roots.** The slot visitors report every strong reference of
   each object layout, and the root walk reports every root.
5. **Threads.** The moves stop being atomic. Shard, container and graph locks,
   stops and the atomic counts get their own steps, first under sequential
   consistency and then with acquire and release ordering.
6. **What the model leaves out.** Weak references, bounded counts, and that
   garbage is collected in the end.

The compiler that turns this source into machine code is a separate part of P6.

The goal after this one, set the same day, is a pause that does not grow with
the heap or with the garbage. The change counts as done only when the model and
the runtime source are both proved. "Garbage in pieces" below says how far it is.

### What is proved about the source

`python -m pcc.proof.extract` reads the runtime's own files and writes
[their translation](../../pcc/proof/collector_source.py) over
[a model of raw memory](../../pcc/proof/memory.py). A pointer is a block and an
offset. A cell holds a count, flags or a pointer, or nothing. An access of the
wrong kind or to a missing cell is a fault, so a proof of a normal end is also
a proof that no freed storage is read or written.

The verdict is proved as a whole, for all three ways the collector computes it:

| Source function | Theorem | What it covers |
| --- | --- | --- |
| `_recompute_reachability` | [`recompute_marks`](../../pcc/proof/collector_recompute.py) | Every node, by the list from `py_gc_head` |
| `_recompute_subset` | [`subset_marks`](../../pcc/proof/collector_recompute.py) | The recorded candidates, stale records included |
| `_recheck_batch` | [`recheck_marks`](../../pcc/proof/collector_recheck.py) | One batch, after callbacks or finalizers ran |

Below them are the subtraction of references, `mark_reachable` with a worklist
that grows or finds no storage to grow, and `_mark_runtime_roots` with pinned
objects, registered slots, native frames, mapped frames, suspended frames and
scheduler handles. For a heap, a batch and roots of any size:

- The function ends without a fault.
- It changes nothing that existed before but the scratch count and the flags of nodes.
- It marks each object of the batch that has an owner outside the batch, that a
  root names, or that a parked last decrement is about to free.
- Marks are closed under the strong references within the batch.

[`judged_safe`](../../pcc/proof/collector_recheck.py) joins this to the model.
If the heap was sound before the verdict, it is sound after every unmarked
object of the batch is freed: counts stay exact, and no reference, owner or
root names a freed object.

The premises describe the state before the call. The world is stopped. The
index finds each tracked object's node and no node twice. The arrays, lists and
records are well formed. The slot visitor reports each object's strong
references once. A registered map names at most 100000 slots, which is the
walker's own limit. A checked example, an unowned cycle, meets all of them.

[The tests](../../tests/proof/test_collector_source.py) repeat the translation
and compare it with the checked-in text. They run the source under CPython and
its translation on 1500 random heaps, half of them damaged, and compare the
memory and the faults. Fourteen wrong edits of the source leave the theorems
without a proof.

`python -m pcc.proof.extract disposal` translates the disposal: the loops of
`_collect` and the functions that clear an object's slots. These loops are proved:

| Loop of `_collect` | Theorem | What it leaves |
| --- | --- | --- |
| Selection | [`picks_line`, `picks_pairs`](../../pcc/proof/collector_select.py), [`selected_are_reclaimed`](../../pcc/proof/collector_selection.py) | The array holds exactly the objects that the model reclaims |
| Weak candidates | [`flags_batch`, `rearms_batch`](../../pcc/proof/collector_hold.py) | One flag, on every member or on the unmarked ones |
| Hold | [`holds_batch`](../../pcc/proof/collector_hold.py) | One more count and the hold flag on each member, and whether a finalizer has to run |
| Clearing | [`clears_batch`](../../pcc/proof/collector_clear.py) | The owned slots of dead members are empty, and each object that the loop below does not free lost one count for each of them that named it |
| Freeing | [`frees_batch`](../../pcc/proof/collector_free.py) | Each unmarked object that is no class ended once, its class lost a count, the first array names the nodes to drop and the second every object that stays |
| Draining | [`drains_nodes`](../../pcc/proof/collector_finish.py) | Each of those nodes ended once |
| Release | [`lets_go`](../../pcc/proof/collector_finish.py) | Each object that stays gave up the collection's hold |

Each ends without a fault and changes no other word. No count goes below zero:
[`heap_pays`](../../pcc/proof/collector_payment.py) shows that exact counts can
pay for every slot that is cleared. The premises are those of the verdict, and
that an object's visitor reports no slot twice and no slot of another object.
The selection of a full collection also needs that no node carries the flags of
an earlier collection. A dead cycle with a live child meets the premises of the
clearing.

[`disposes_batch`](../../pcc/proof/collector_dispose.py) puts the clearing, the
freeing, the draining and the release in a row and joins them to the verdict's
marks and the model's heap. From a sound heap, the four loops end without a
fault. The storage of each freed object and of its node is gone. Every other
object has exactly the count that the model gives it, which again is the number
of its owners and references. No reference, owner or root names a freed object.
Apart from that, only the flags of nodes, the cleared slots and the two arrays
changed. [A checked example](../../tests/proof/test_collector_dispose.py),
a dead cycle whose class lives on, meets the premises. A test compares the order
and the arguments of the four loops with the source.

[The disposal tests](../../tests/proof/test_collector_disposal.py) refuse twenty
wrong edits. The loops run beside the source on random heaps as well.

The proof of the freeing loop found a leak. The clearing left a dead child its
count, because the loop frees such a child whatever its count says. A dead class
is not freed there but by its last release, so a class that a dead list or
closure cell named was never freed. A cleared reference to a class now gives its
count back.

#### Threads, locks and counts

`python -m pcc.proof.extract_world` translates how the runtime stops the world:
registering a thread, the poll, asking for a stop and waiting for the others,
the resume, a blocking region and leaving for good. Each part under the world's
lock is one step of [a protocol](../../pcc/proof/world_stop.py) with any number
of threads. For every run of the protocol, of any length:

| Theorem | What it says |
| --- | --- |
| [`nobody_else`](../../pcc/proof/world_runs.py) | While a stop is held, no thread but its owner runs |
| [`collector_sees`](../../pcc/proof/world_runs.py) | The owner has then seen every write that any thread made before |
| [`others_see`](../../pcc/proof/world_runs.py) | A thread that runs after the stop has seen every write made during it |
| [`ask_follows`, `poll_follows`, ...](../../pcc/proof/world_conforms.py) | Each translated part takes only steps of the protocol |

[The proofs about orders](../../pcc/proof/orders.py) assume nothing of a relaxed
atomic. `holder_sees` says that who takes a spin lock has seen all that was done
under it. `last_sees` says that the thread that drops the last reference to an
object has seen every use of it, so the free races with none.
`python -m pcc.proof.extract_orders` lists the order of every lock and of every
decrement in the runtime, and those are the orders that the theorems ask for.

The proof of the protocol found an error. A native extension may call
`PyGILState_Ensure` between `Py_BEGIN_ALLOW_THREADS` and its end. On a thread
that the runtime knew already this did nothing, so the thread used objects while
it was still counted as blocked, and a collection could run beside it. The call
now attaches the thread and the matching release detaches it. A thread in a
blocking region that asks for a stop, or would park, aborts: it would be
counted twice.

[The tests](../../tests/proof/test_world_stop.py) repeat both translations and
refuse fourteen wrong edits. They also refuse a function outside these parts
that writes one of the protocol's words.

Assumed here: the platform's mutex excludes other threads and publishes what was
done under it, and each part is called by a thread in the state that its theorem
names. The epoch is unbounded. The generated file lists the statements that the
translation leaves out, which are signals, traces and root snapshots. Not proved:
that a stop is reached in the end, that the runtime reads and writes a container
only under its lock, and that a borrowed reference is covered by a counted one.

#### Garbage in pieces

A full collection already ran in bounded stops or on its own thread, but one
last stop judged and freed all candidates. It now groups the candidates that
references connect, writes them out in pieces of whole groups with at least 1024
objects, and lets one young collection judge each piece before the next is
handed over. A young collection that comes in the middle of a handover leaves
the piece alone. Before, it judged the whole heap in one stop.

Which objects a piece holds cannot make it unsafe, because the safety theorem
holds for any batch. A bad piece could only keep garbage. These theorems say
that a piece of whole groups does not:

| Theorem | What it says |
| --- | --- |
| [`piece_frees_as_much`](../../pcc/proof/collector_pieces.py) | If no reference joins a piece to other candidates, its verdict frees each of its objects that one verdict on all candidates frees |
| [`one_ring`](../../pcc/proof/collector_rings.py) | Exchanging one link of each of two rings makes one ring through the members of both and nothing else |
| [`joins_groups`](../../pcc/proof/collector_groups.py) | The source of `_group_root` and `_group_join`, run for any list of references, ends normally, writes only the two links of nodes, and leaves the ends of each reference in one group |

[The tests](../../tests/proof/test_collector_groups.py) repeat the translation
and refuse seven wrong edits.
[A native test](../../tests/python/fixtures/gc_full_unreachable_scaling.c)
checks that no stop frees more than one piece, that no ring is split and that a
piece waits for the verdict on the last one.

Measured on an arm64 Mac under heavy load from other work, for one collection of
old garbage. A node here is two tracked objects:

| Garbage | Stops | Under 0.1 ms | Under 1 ms | Under 10 ms | Longer |
| --- | --- | --- | --- | --- | --- |
| 1,000 rings of ten nodes, with a collector thread | 93 | 60 | 33 | 0 | 0 |
| 10,000 rings of ten nodes, with a collector thread | 851 | 495 | 353 | 3 | 0 |
| 100,000 rings of ten nodes, with a collector thread | 7525 | 3910 | 3599 | 16 | 0 |
| 100,000 rings of ten nodes, one thread | 6194 | 1932 | 4164 | 96 | 2 |
| One ring of 1,000,000 nodes, one thread | 2395 | 17 | 2377 | 0 | 1, of 805 ms |

One ring is one group, so its verdict still takes one stop that grows with it.
Judging it beside the program would need a barrier on every new reference. A
second scan alone does not do, because a reference can move between two objects
without a change of any count. These stops grow as well: an explicit
`gc.collect()`, the first collection after `gc.enable()`, a collection after the
log of new objects overflowed, and the scan of the roots.

Not proved about the source here: the pass that visits the references, the
writing of the pieces and the handover. A node is a block of its own in the
model, while in the runtime many nodes share a block.

#### Young objects before the verdict

Most young collections find nothing. The sieve in front of the verdict counts
the references from outside the young objects in one spare word of each cell and
gives nodes only to the objects that none of them reaches.

| Theorem | What it says |
| --- | --- |
| [`sizes_are_back`](../../pcc/proof/young_sieve.py) | The borrowed word of each cell is at the end what it was |
| [`no_garbage_is_missed`](../../pcc/proof/young_sieve.py) | Young objects that only young objects of the same set refer to all get a node |
| [`room`](../../pcc/proof/young_sieve.py) | The stack of the rescued objects never needs more places than the view has objects |

That nothing else is freed needs no theorem here: the verdict is safe for any
set of nodes. Assumed: the world stands, the walk over an object gives each of
its references once, and no object has 2**62 of them.

A program of temporaries fills the list of new objects without a collection
being due. The only thread then drops the entries of objects that are gone:
[`still_named`, `only_those` and `not_ahead`](../../pcc/proof/swept_log.py) say
that every other entry stays and that the list is rewritten in place safely.

#### What a program keeps for good

`gc.freeze()` moves all tracked objects into the permanent generation, which no
collection looks at.

| Theorem | What it says |
| --- | --- |
| [`nothing_is_left`](../../pcc/proof/permanent_generation.py) | After a freeze no object is tracked but the tasks and the C extension's own |
| [`still_asked`, `still_asked_after`](../../pcc/proof/permanent_generation.py) | `gc.is_tracked` answers as before the freeze and after the thaw |
| [`given_back`](../../pcc/proof/permanent_generation.py) | A thaw tracks again what the freeze took |
| [`freeze_counts`, `unfreeze_counts`](../../pcc/proof/permanent_generation.py) | The population changes by the number of objects that moved |

A permanent object is an outside reference to what it holds, so a verdict on
the others stays safe by the theorems above.

#### One collection at a time

[The heap's machine](../../pcc/proof/heap_safety.py) begins a collection only
when none runs. GC0 lets the world run while its finalizers do, so another
thread can stop the world in the middle of a collection.
[`one_at_a_time`](../../pcc/proof/collection_entry.py) says that in every run
two threads that are inside a collection are the same thread, and
`the_batch_is_kept` that nobody judges or frees while another thread's
finalizers run.

The runtime asked whether a collection runs before it stopped the world, and
not after. With that source `after_enter` has no proof: a thread that asked
before the first collection began got its stop while the finalizers ran, and
freed the batch of the first. A program with two threads and cycles with
`__del__` crashed. `_collect` asks again after its stop now, as the stops of
the full collection do. [The translator](../../pcc/proof/extract_collection_entry.py)
reads that answer from the source, and checks that the word is written only in
a stop and by nobody else.

#### Shorter ways to count, track and free

Some hot paths of the runtime leave out a count, a lookup or a call. Each needs
a proof that nothing depended on it:

| Theorem | What it says |
| --- | --- |
| [`take_moves_the_reference`](../../pcc/proof/transfers.py) | The source of `_set_take_entry_locked` ends with the key, writes the count of no object, and leaves a `Sound` heap in which the caller owns the reference that the table had |
| [`give_moves_the_reference`](../../pcc/proof/transfers.py) | The source of `_sorted_key_moved` puts the key behind the last item, empties the root slot, writes the count of no object, and leaves a `Sound` heap |
| [`take_good`, `give_good`](../../pcc/proof/heap_safety.py) | Both steps keep the heap `Sound` between any steps of other threads and of the collector, so `reachable_is_live` covers them |
| [`sole_reference`](../../pcc/proof/transfers.py) | A count of one that a variable itself gives means that no object, no other owner and no collection has the object. A `str` with such a count grows in place |
| [`setdefault_finds`, `setdefault_inserts`, `setdefault_keeps`](../../pcc/proof/transfers.py) | The counts that `dict.setdefault` makes in one table transaction are allowed steps |
| [`borrowed_is_live`](../../pcc/proof/transfers.py) | A callback may use an argument without a count while a root slot of its caller keeps it |
| [`dealloc_ends_as_before`](../../pcc/proof/dead_instance.py) | When `pcc_gc_free_dead_instance` answers yes, it leaves the state that noting, untracking and freeing leave. Otherwise those three steps run |
| [`operand_lives`, `call_leaves_the_count`](../../pcc/proof/operand_owner.py) | A call that borrows an operand from a name keeps it alive, because the compiler takes a reference whenever the callee or a later operand can rebind the name. The call gives back that reference and no other |
| [`item_lives`](../../pcc/proof/operand_owner.py) | A list or tuple display holds an item that a later item can take the last name from, so it is there when the display is made |
| [`never_given`](../../pcc/proof/operand_cells.py) | A function gives the cell of an operand to no other operand before it has written an end for the first one's owner, whatever expressions and statements are over in between |
| [`slot_owns_what_its_flag_says`](../../pcc/proof/operand_owner.py) | After an assignment expression stores a borrowed value, the slot owns a reference exactly when its flag says so |
| [`one_thread_until_then`, `same_count`](../../pcc/proof/lone_reader.py) | A thread that finds that the process has one thread loads a field and counts it without the owner's lock: no other thread was there since the load, and the count is that of the reader under the lock |
| [`word_means`, `as_written`](../../pcc/proof/counts_word.py) | The word that a short way asks first is 1 only while the process has one thread, no count is probed, and the log and the debug checks are off |
| [`same_answer`, `finds_the_name`](../../pcc/proof/attr_load.py) | An attribute read from the record of its class is what the whole lookup gives, and a record is found for its own name only |
| [`as_searched`](../../pcc/proof/char_set.py) | The set of ASCII characters that the runtime keeps for a literal answers `c in text` as a search through it does |
| [`same_class_answer`](../../pcc/proof/attr_load.py) | The same for an attribute of a class object, and for the default of `getattr` when no class has the name |
| [`same_value_answer`](../../pcc/proof/attr_load.py) | The default of `getattr` for a value of a builtin type whose class is known to lack the name is what the whole lookup gives |
| [`site_answers`, `field_answers`, `method_answers`, `entry_answers`, `store_answers`](../../pcc/proof/attr_site.py) | A place of a compiled program that keeps the record of an attribute has one of its class and its name that no change of a class has ended, and what the place reads, stores or calls with it is what the lookup from the record gives |
| [`released_as_taken`, `left_as_left`, `no_other`](../../pcc/proof/lone_transaction.py) | A process with one thread leaves the container locks alone: until the end of a transaction every thread is the one that runs it, and the unlock finds the answer that the lock found. What the holder may do, no new thread and no code of the program, is the rule that the lock states, and is not checked at each caller |
| [`same_answer`, `in_an_end`](../../pcc/proof/dict_first.py) | A dict that finds a key at the first place of its probe order gives the entry, and the place to insert at, that the whole probe gives |
| [`shared_are_spared`, `no_room`, `finds_nothing`, `never_back`, `an_entry`](../../pcc/proof/dict_tables.py) | All empty dicts share one table of one place. A lookup finds nothing there, no insert finds room, and no operation on the dict, its end and the collector's clearing included, writes or frees it. Tables of a dict's own have more places, so the capacity tells for its life whose they are, and the entries end with the memory of the tables |
| [`as_cpython`](../../pcc/proof/declined_compare.py) | A comparison that asks the methods written in Python first and what remains afterwards gives the answer of CPython's `do_richcompare`, which asks one class after the other: all 2700 cases of two operands, an operator and an order are computed |
| [`by_words_as_at_once`](../../pcc/proof/word_carry.py) | `&`, `\|` and `^` of negative ints, made in one pass over words of any width with a carry that goes on from a word that became 0, are those of the whole two's complements |
| [`either_half`, `one_count`](../../pcc/proof/word_bits.py) | `int.bit_length` and `int.bit_count` of a word in six steps: a half that is not 0 tells the length, and adding neighbours keeps the sum without overflow |
| [`in_words_as_at_once`, `needs_no_bit`](../../pcc/proof/mask_bits.py) | The numbers of the set bits of a mask are the same when the mask is taken apart sixty bits at a time, and a value that no block takes from another needs no bit in the live sets |
| [`first_tells`](../../pcc/proof/joined_ranges.py) | When ranges of a frame are sorted and joined, the first one that ends above a byte tells whether any of them is met |
| [`as_asked`, `magnitude`, `sign`, `all_words`, `one_word`](../../pcc/proof/float_words.py) | The condition that the x86-64 backend reads from the flags after a floating comparison is LLVM's answer for each of its fourteen predicates and four outcomes, also when a side is no number; two shifts clear or keep the sign of a number and nothing else; a record copied word by word is the record, and one more store changes one word of it |
| [`rows_hold`, `never_two`](../../pcc/proof/live_points.py) | The walk of the x86-64 register allocator writes for each value exactly the points where it is live or defined, and a register that takes a value only when none of its points is taken holds no point for two values and none where an instruction clobbers it |
| [`same_function`](../../pcc/proof/slot_plan.py) | A promotion of stack slots to registers that the optimizer's own check accepts leaves a function that takes the same way and reads the same values ([what it rests on](proof-capability-study.md#how-each-part-of-pcc-would-be-proved)) |
| [`same_call_joined`](../../pcc/proof/inline_names.py) | In the place of a call, the body of a function with new names does what the call did: the same way, the same values read by every instruction ([what it rests on](proof-capability-study.md#how-each-part-of-pcc-would-be-proved)) |
| [`same_result`](../../pcc/proof/loop_ranges.py) | A loop that the compiler takes for one that stays in i64 runs on machine words as on Python's integers, also where a part of a sum leaves the word and comes back ([what it rests on](proof-capability-study.md#choice-2-what-required-means)) |
| [`same_answer`](../../pcc/proof/class_check.py) | A yes or no of `isinstance` from what it knows of the class is the answer of all its questions, for ten sorts of classes and of objects |
| [`same_claim`](../../pcc/proof/class_check.py) | `isinstance` gathers from the classes in the MRO what the whole look asks last: whether an object may claim another class |
| [`same_import`](../../pcc/proof/import_known.py) | An import of a module whose code has run, answered from its first question, gives the entry of `sys.modules` that the whole import gives, also when `importlib` has run and the module's spec says that it is not running |
| [`last_as_before`, `dies_as_before`, `item_as_before`](../../pcc/proof/lone_death.py) | In a process with one thread the last reference to a str, int, float, tuple, list or dict ends it on the short way with the steps of the long one, in their order, or the short way has done nothing |
| [`leaf_as_before`, `memory_as_before`, `instance_as_before`](../../pcc/proof/lone_death.py) | The same for the free of a dead object's cell, and for the note, untracking and free of an instance |
| [`unfound_leaf_as_before`, `unfound_memory_as_before`](../../pcc/proof/lone_death.py) | The same where the quickest way of a cell back to its list does not take it and the next one is asked |
| [`born_as_before`, `place_as_before`, `a_list`](../../pcc/proof/lone_birth.py) | The same for a new object of up to 128 bytes, for both layouts of a cell, from the list that the long way takes for its size |
| [`all_cleared`, `zeros_fit`, `back_as_before`, `room_as_before`](../../pcc/proof/lone_birth.py) | Each byte of the object that its header does not have is cleared and none behind its cell, and a cell of up to 128 bytes goes back to the list that it came from, as long as the long way would leave it there |
| [`born_as_before`](../../pcc/proof/list_birth.py) | A list of up to four items that is made without a root is the one that the long way makes, and without memory the long way raises the error |
| [`tracked_as_before`, `untracked_as_before`, `forgotten_as_before`](../../pcc/proof/lone_tracking.py) | The only thread tells the collector of an object and takes it back with plain stores: the same flags, the same number of objects and the same entries of the young log, in their order |
| [`never_late`, `one_log`, `one_magazine`](../../pcc/proof/lone_tracking.py) | Between two questions whether a collection is due the collector gets at most 63 objects more than it loses, and the words that the only thread reads in the place of its own have the same as those or nothing |
| [`same_move`, `same_copy`, `move_keeps`, `copy_keeps`](../../pcc/proof/slot_owners.py) | A move or a copy between two stack cells of one function, done with plain loads, stores and one counted reference, is what the runtime's own functions do, and no reference is lost or added |
| [`same_place`](../../pcc/proof/frame_part.py) | The address of a part of a stack cell, computed by each x86-64 instruction that uses it, is the address that the sum in the IR has |
| [`answers`, `kept_by_set`, `kept_by_swap`](../../pcc/proof/pending_exception.py) | `py_err_occurred`, which asks a count of all threads first, says whether the thread's own word holds an exception, because both functions that write the word keep the count |
| [`field_as_before`, `root_as_before`, `cleared_as_before`, `assigned_as_before`](../../pcc/proof/lone_store.py) | The same for a store that lets a field or a root own a value or nothing, and for a store to a field of an instance |
| [`named_as_before`, `marked`, `noted_after`](../../pcc/proof/lone_store.py) | A store by name that the record of the class answers finds the field that the whole lookup finds, and the record holds the mark for it only where nothing else answers for the name |
| [`as_called`](../../pcc/proof/container_method.py) | A bound `append`, `add`, `get` or `setdefault` called with the roots of its arguments does what the function of the method does with a tuple of them |
| [`tuple_words`, `frame_words`, `short_words`, `every_reference_is_seen`](../../pcc/proof/kept_method.py) | A method object holds its function and its receiver, and nothing else that the collector has to find. Each way of calling it gives the function the receiver and then the arguments |
| [`same_releases`, `bound_is_not_null`, `one_exit`](../../pcc/proof/owned_cells.py) | A cell that always owns what it holds, and is empty otherwise, needs no flag that says so: its one exit lets go of the same references as the exits that asked the flags |
| [`same_steps`, `same_words`](../../pcc/proof/cleared_roots.py) | One call that clears the roots which the bits of a word name lets go of the same objects, in the same order, as a call for each root |
| [`sum_or_not`, `product_or_not`, `masked_word`](../../pcc/proof/small_int_words.py) | `+`, `-`, `*`, `&`, `\|`, `^`, a remainder for a power of two and comparisons of small ints are done on their tagged words; the overflow flag is set exactly where the result is no small int |
| [`unsigned`, `wide_factor`, `negative_product`, `floors`](../../pcc/proof/constant_division.py) | A division by a constant is a multiplication by its reciprocal, rounded up, for each dividend of a machine word and with the factors that the x86-64 backend looks for; Python's quotient of a negative number comes from that of its complement |
| [`same_cells`, `same_slots`, `owners_stay`](../../pcc/proof/frame_moves.py) | A generator body that moves its locals between its slots and its frame itself leaves both as a call for each local does, and each object keeps its number of references |
| [`one_owner_each`, `ends_alike`, `the_first_stays`, `all_kept`](../../pcc/proof/callable_birth.py) | A `def` or a lambda that is run without leases and roots of its own leaves the counts that it left with them; the pair that all callables of one definition share is made once and holds only immortal objects |
| [`plain_as_called`, `exception_as_called`, `text_as_called`, `fresh_cells`](../../pcc/proof/class_making.py) | A call of a program's class that makes the instance from the record of the class does what the general call does: the same `__new__` and `__init__` with the same arguments, the same `args` of an exception, and the same errors |
| [`entered_alike`, `restores`, `never_below`](../../pcc/proof/frame_entry.py) | A function that links the record of its frame and counts itself does what the runtime's call does, the thread is as before when it leaves, and the count is never 0 there |
| [`same_way_on`, `same_value`](../../pcc/proof/threaded_join.py) | Where several ways bring an answer to a block that only branches on it, each way can branch itself: it goes on in the same place, and the phis there get the same |
| [`one_each`, `none_left`, `each_once`, `counts`](../../pcc/proof/display_of_values.py) | A tuple or list that one call makes of the words of a display has one reference to each item, and without memory the references that were given are gone |
| [`as_before`](../../pcc/proof/sequence_death.py) | The last reference to a tuple or list ends its items in the order of the long way, wherever the short way stops and leaves the rest to it |
| [`as_before`](../../pcc/proof/dict_death.py) | The same for the keys and values of a dict and for its tables, also when a key is gone and its value is left to the long way |
| [`same_arguments`, `same_steps`, `both_failures`](../../pcc/proof/method_call.py) | A method that one call finds and enters gets the same words, and is held and let go of, as when it is loaded and then called; the answer tells a failed lookup from a failed call |
| [`every_value_in_order`, `every_owner_goes_back`, `held_has_room`, `same_as_python`](../../pcc/proof/unpacked_call.py) | A call with `*` and `**` operands that points at a slot for each value gives the callable the values of Python's tuple and dict, in order, and what it copies from a list or a dict has an owner until the call has returned; an operand that the compiler leaves in its slot is unpacked with the value that it has in Python's order |
| [`field_as_before`, `entry_as_before`](../../pcc/proof/lone_field.py) | The same as `field_as_before` of a store for a field that is read, and for the question whether an object still has a method's code |
| [`made_once`](../../pcc/proof/lone_field.py) | A builtin type that is in its place is given without the lock, and it was put there complete |
| [`item_as_before`, `appended_as_before`, `in_the_list`](../../pcc/proof/lone_list.py) | The same as `field_as_before` for an item read from a list and for an append, and an item comes only from a place that the list has |
| [`step_as_before`, `subscript_as_before`](../../pcc/proof/lone_list.py) | The same for a step of a loop over a list and for `o[k]` |
| [`same_as_scan`](../../pcc/proof/plain_contains.py) | `x in (…)` answered from identities and from equal texts and small integers is the answer of the whole scan |
| [`undisturbed`](../../pcc/proof/sole_thread.py) | A process with one thread runs an atomic operation as a plain load and store, and no update is lost: the word that says so changes before a second thread exists, also for one that a loaded library starts |
| [`undisturbed_on_macos`](../../pcc/proof/darwin_threads.py) | The same on macOS, where the main thread runs a few operations before `main` writes the word: what it read before does not matter, and the word changes in front of every place that starts a thread or runs foreign code which could have a function of pcc |
| [`noted_as_found`](../../pcc/proof/dict_place.py) | The value of a noted entry that still has the key's object is what a lookup by the text of the key finds, also after the table was rebuilt |
| [`table_has_the_scan`](../../pcc/proof/names_below.py) | The table of names below a linked package has the names that a scan of all names found |
| [`log_means_identity`, `same_answer`](../../pcc/proof/admission.py) | A thread with a young log has an ID, also while it exits. So `py_gc_track` and `py_gc_untrack` admit the threads that they admitted when they looked up the ID each time |

[`ways.py`](../../pcc/proof/ways.py) translates a pair of a short and a long way.
It goes through the functions of both and writes each as the list of what it
does for each answer of its questions, so a theorem compares the lists. Its tables
name the questions and the steps, and it refuses any other statement.

`dealloc_ends_as_before` holds for any answers and any steps. It found that the
one step read its questions before it untracked the object, which can wait, and
used the answers after it. It asks again now, as the three steps do.

The tests of [the moves](../../tests/proof/test_transfers.py), of
[the free](../../tests/proof/test_dead_instance.py), of
[the admission](../../tests/proof/test_admission.py) and of
[the operands](../../tests/proof/test_operand_owner.py) repeat the translations
and refuse 42 wrong edits.

Assumed here: a set's table lock excludes other threads from its table, a sort's
key list is its own, and a key's slot is one place of one owner. `setdefault` is
proved about the model alone, and so are the sole reference and the borrowed
argument. `operand_lives` assumes that no other thread rebinds the name between
its read and the count that the call takes. The admission follows calls by name
through the runtime, where a function whose address is taken counts as called.

#### Objects that compiled code counts

Programs of the [functional layer](../design/functional-layer.md) count the owners
of their objects in generated code. The runtime allocates such an object, reads
its slots and collects cycles. Three things are proved: the model, that the
runtime's source fits it, and that the generated code does what the model says.

**The model.** A program retains, releases, ends, makes and stores objects, and
takes over what a slot owned. At a gate the collector and the rest of the process
may do anything that the heap model above allows. For every such program:

| Theorem | What it says |
| --- | --- |
| [`stays_reachable`](../../pcc/proof/collector_counted_programs.py) | What the program can still reach has its storage |
| [`lost_cycle_goes`](../../pcc/proof/collector_counted_programs.py) | A set of objects that nothing outside it names, owns or roots is gone after the next collection whose batch has it, in whatever order the marking goes from the objects that the verdict keeps |
| [`ends_run`](../../pcc/proof/collector_counted_heap.py) | Ending an object, and all that ends with it, is a run of allowed moves of the heap model, in whatever order the slots are taken |
| [`can_end`](../../pcc/proof/collector_counted_heap.py) | That work comes to an end, after at most as many objects as there are references |

The first says that nothing in use is freed, the second that no cycle stays.

**The runtime's source.** `python -m pcc.proof.extract_counted` translates it as the
other extractors do:

| Source function | Theorem | What it covers |
| --- | --- | --- |
| `pcc_gc_visit_object_slots` | [`visits_slots`](../../pcc/proof/collector_counted_slots.py) | The visitor sees each slot that names an object, in order, and no constant or empty slot |
| The verdict and the disposal | [`subtracts_counted`](../../pcc/proof/collector_counted_walk.py), [`marks_counted`](../../pcc/proof/collector_counted_passes.py), [`clears_counted`](../../pcc/proof/collector_counted_clear.py) | Subtraction, marking and clearing treat these objects as their theorems ask of any object, so the results above hold for them |
| `pcc_rt_object_alloc` | [`allocates`, `refuses`, `turns_back`](../../pcc/proof/collector_counted_alloc.py) | A zeroed object with one owner that the collector can read, or null and no storage lost |
| `pcc_rt_object_free` | [`frees`, `frees_once`](../../pcc/proof/collector_counted_free.py) | One block goes, and a second call for it is a fault |
| The switch of the collector's thread | [`never_again`, `barred_stays`, `ends_quietly`, `prepares`](../../pcc/proof/collector_counted_thread.py) | The thread takes no batch once such an object may exist, and no call starts it again |

The proof found a case that it did not cover at first. A dead object that the
program keeps for later links the next one in the word that otherwise holds the
number of its elements. The walker multiplies that word by zero, so the theorem
now speaks of the product instead of the word.

[The tests](../../tests/proof/test_collector_counted.py) state the claims again,
refuse eleven wrong edits of the source and compare the model of an end with a
count from scratch. [Others](../../tests/proof/test_collector_counted_source.py)
run the source beside its translation on random memories.

**The generated code.** `python -m pcc.proof.extract_compiled` lets
[`objects.py`](../../pcc/ir/objects.py) generate its functions and translates
their PCC IR. A relation, [`Shown`](../../pcc/proof/collector_counted_shown.py),
says how memory shows a heap of the model: counts, slots, descriptors and the
pools of dead objects that the code keeps. For memory that shows a heap of any
shape:

| Generated function | Theorem | What it covers |
| --- | --- | --- |
| `retain`, `release` | [`retains`, `releases`](../../pcc/proof/collector_counted_operations.py) | One count more or less. The last count ends the object. Constants are left alone |
| `end` | [`it_ends`](../../pcc/proof/collector_counted_ends.py) | The loop comes to an end and has ended what the model ends, cycles included |
| `discard` | [`lets_go_of`](../../pcc/proof/collector_counted_letting.py) | An object without slots goes to the pool of its size or back to the runtime |
| `fixed_0` to `fixed_16` | [`reuses`](../../pcc/proof/collector_counted_reuse.py) | A pool gives out a live object with one owner, and never gives it out twice |
| no code for a `retain` and a `release` | [`same_counts`, `stays_alive`, `no_trace`](../../pcc/proof/taken_back.py) | `take_back` leaves the two out when the code between them only reads or retains: every count, owner and word of memory is as with them, and the release would not have ended the object |

After each of them memory shows the heap of the model again, so they can follow
one another in any order. [The tests](../../tests/proof/test_collector_counted_code.py)
state the claims again and refuse fourteen wrong edits of the generator.
[Another](../../tests/proof/test_collector_counted_code_runs.py) runs the IR
beside its translation on random heaps.

Not proved yet: the generated `take`, `discard` for a size that the compiler
knows, and the opening and closing of the pools; that a gate of the allocator
leaves memory that shows a heap; and that a language's compiler places these
operations rightly and fills each new object, including the values that
[`emission.py`](../../pcc/ir/functional/emission.py) does not count because an
operation reads them as integers. Tests with an observer check them.
The start of the collector's thread is not translated. The protocol covers it by
letting a start happen at any time.

Not proved yet about the source: that the state after the selection, the holds,
the finalizers and the weak references meets the premises of the disposal, and
steps 4 and 6 above. The world resumes after the freeing loop, but the theorem
lets nothing run between the four loops. That the draining and the release may
run beside other threads is the open part of step 5. The translation leaves out weak
references, the list and the index of nodes during the disposal, an object's own
tracking bits, and the lengths and hash words that a container keeps beside its
slots. A release that reaches zero starts an ordinary deallocation, which is
outside these loops. Trusted here: the translator, the memory model with its
unbounded counts, and the compiler.

The elaborator gained one rule. When nothing else decides an implicit argument,
it takes two equal calls to have equal arguments. The kernel checks the
finished term, so a wrong guess is an error and never a wrong proof.

The kernel no longer evaluates an argument that the result type does not
mention. Before, a proof by `linear` about the limit 100000 ran as a program
and overflowed the stack. The argument's type is checked as before.

[arena]: https://arena.lean-lang.org/
[rpylean]: https://arena.lean-lang.org/checker/rpylean/
