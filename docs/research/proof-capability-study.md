# Proof capability study: what pcc.proof needs next

Study date: 2026-12-22. It covers the sources and documentation of four
established systems: their kernels, trusted code, automation and methods for
verifying programs and compilers. This note records only what follows for pcc.
Costs in lines are estimates, not measurements. "Kernel" below means
`terms`, `machine` and `kernel` in `pcc/proof/`, about 1,800 lines.

The [route](agda-class-proof-checker-exploration.md#recommendation-staged-route)
owns the milestones. The maintainer took option B in both choices at the end
on 2026-12-22.

## Defects the study found, now fixed

The logical rules survived about 40 attempts to prove a falsehood. That is a
manual search, not a soundness proof. The code around them did not survive:

| Defect | Effect | Fix |
| --- | --- | --- |
| A module was identified by its dotted name only | A second file with the same name was skipped and reported as success | A name stands for one real path; a second file or an ambiguous import is an error |
| A project's `pcc/proof/prelude.py` took precedence over pcc's | A file could "prove" `Empty` or `0 = 1` | `pcc.proof.*` is reserved for pcc's own files |
| The kernel read a caller's iterable several times | A generator left a function declared but unchecked, that is, an axiom | The kernel copies every declaration into its own immutable terms first |
| A universe level could be `inf` | `Type : Type` | Levels must be exact integers |
| An interrupt while a family was declared could leave it without constructors | The family would look empty | The declaration is undone on every exit |

The first two were reachable from the command line. The next two needed a
direct call of the kernel. The last was found by reading and has not been
exploited.

The lesson for a mandatory proof system is that most danger lies outside the
logic: what a name refers to, what a statement means, and what a cache claims.

## What each capability is for

| # | Capability | Serves | Kernel change | Cost |
| --- | --- | --- | --- | --- |
| 1 | Statement report: the resolved statement, its dependencies and their hashes | Every claim | no | 200-500 |
| 2 | Integers and linear arithmetic: untrusted search, certificate checked in the kernel | Overflow, bounds and reference counts, in pcc and in user code | no; native division helps | 1,000-1,500 |
| 3 | Exported certificates and a second checker with a different algorithm and no shared code | Trust in the kernel | export only | 1,500-3,000 |
| 4 | Accessibility library for recursion on any well-founded order | Worklists, passes, collectors, user loops | no, already checks | 150-300 |
| 5 | Universe levels as declaration parameters | Libraries, equality between types | yes | 200-400 |
| 6 | Mutual families, record eta, descent through fields (done) | IR syntax trees, runtime state | yes | 400-600 |
| 7 | Rewriting and congruence automation (`follows`; not under binders) | All proofs | no | 800-1,200 |
| 8 | Holes, named goals, machine-readable errors, step limits | Proofs written by agents | small | 1,000-2,000 |
| 9 | Validators for stack maps and register allocation | Native backends | no | 4,000-8,000 |
| 10 | Executable IR semantics and a simulation library | Every IR pass | no | 5,000-10,000 |
| 11 | Contracts, invariants and obligations on Python source (loops with invariants, lists, tuples, strings, `assert` and unreachable `raise` done; mutable objects, dictionaries and caught exceptions open) | User programs | no | 3,000-6,000 |
| 12 | Heap logic with ownership and reachability | Runtime, collector, mutable objects | probably none | 5,000-25,000 |

Capability 2 exists since 2026-12-22, first for natural numbers. In checked source,
`return linear(h1, h2)` proves `<=`, `<`, `==`, `Eq`, conjunctions of
comparisons, their negations, and `Empty` from contradictory facts:

- The search (`linear_search.py`) is not trusted. It finds one multiplier for
  each fact with an exact simplex method, or values that satisfy the facts and
  refute the goal, which the error message shows.
- The certificate checker (`linear.py`) is an ordinary checked program with a
  proof that a passing check is a contradiction. The kernel gained no rule.
- On the maintainer's machine loading the library takes about 0.25 s and a
  small goal about 10 ms. Thirty facts that are all needed take about 3 s.

Integers followed the same day (`integer.py`). `Int` is Python's `int`: at run
time a plain number, in the logic `nonneg(n)` or `negsuc(n)`. Source matches
`case nonneg(n)` and otherwise uses `~i`, the natural number `-i - 1`. The
operators `+ - *`, comparisons, unary minus and literals work on it, a natural
number next to an integer is read as one, and `linear(...)` proves goals about
it. It does so with checked theorems that split an integer into
`pos(i) - neg(i)`, so the search and the certificate stay the same. A test
compares every operation with CPython, including values around the 64-bit limits.

The trusted machine changed in one place: `n + k` and `n * k` with unknown `n`
and a literal `k` above 64 are left as they are. They used to unfold one unit at
a time and ran out of stack. Leaving them alone can only make the kernel accept
less.

Limits: no `//`, `%`, shifts or bit operations on integers, no reason that needs
divisibility, no `a != b` facts, and no product of two variables beyond treating
it as one unknown. Loading the integer library takes about 0.7 s. A bound such
as `i + 1 <= 9223372036854775807` takes about 5 ms, and reordering a sum of
eight integers about 1 s. The range certificates keep their handwritten proofs,
which load faster.

An impredicative sort of propositions should not simply be added. By reading,
it would combine with the current descent rule, which counts `f(x)` as smaller
than the constructor holding `f`, into a proof of `Empty`.

## How each part of pcc would be proved

| Part | Method |
| --- | --- |
| Algebraic IR rewrites (`instcombine`, `instsimplify`) | One lemma per rule and one proof about the rewriting engine |
| Structural passes (`mem2reg`, `simplifycfg`, `jump_thread`, `dce`) | The pass emits a witness; a small proved validator checks every run |
| Register allocation | Proved validator |
| Precise stack maps | Proved validator: at each safepoint the live managed references are exactly those in the map. Not first any more: since 2026-12-23 no object moves, no collection reads a stack frame and no map is made unless `PCC_PRECISE_STACKMAP_TABLES=1` asks for it, so an error in one corrupts nothing |
| Instruction encoding | Decode after encoding and compare |
| Object files and linking | Validate the final binary |
| Reference counts and cycle collection | Heap logic with reachability; sequential first, then concurrent |
| Python frontend | Executable semantics compared with CPython, then proofs for a growing subset |

`mem2reg` has its validator since 2027-01-02, on both routes, the text and the
direct records. Before a plan is given out, `mem2reg._slot_holds` asks from each
load and each new PHI backwards whether the slot has the planned value on every
way. [`same_function`](../../pcc/proof/slot_plan.py) proves for every function in
SSA form: if the check accepts, the function without the slots takes the same way
and reads the same values, whatever its other instructions do. A plan that does
not pass leaves the function as it was. The check takes about 2% of the pass.
Read and not proved: that a slot with any other use than a load or a store is left
alone, that its `alloca` runs once, and that the planned names are put into every
instruction.

`inline` needs no validator: it makes the names for a body itself, so one proof
covers every run. [`same_call_joined`](../../pcc/proof/inline_names.py) and
`same_call_alone` prove for two functions in SSA form that the body in the place
of the call takes the same way, and that every instruction reads the same values,
as with two frames. The inliner looks that the body gives each name once and
reads no other one, and that the caller has none of the new names. Writing it
showed one value lost where the blocks stand in another order than they run. A
replay of the archive's 278 modules gives the same code as before.

Open: `simplifycfg`, `instcombine`, `dce`, and `jump_thread` but for
[the values behind an edge that it leads past a block](../../pcc/proof/behind_successor.py).
[`slot_values.py`](../../pcc/proof/slot_values.py) has what they share: programs by
their positions, ways through them, and the replacement of a name by another.

Validators fit pcc because its passes change often: a proved validator
survives a rewrite of the heuristic it checks. A bootstrap fixed point shows
reproducibility, not correctness, and replaces none of this.

## A second checker

Added on 2026-12-22. `python -m pcc.proof export` writes every declaration the
kernel accepted as text, down to the prelude and the natural numbers.
`python -m pcc.proof.recheck` reads that text and checks all of it again. It is
one file that imports nothing else from pcc and runs alone.

It answers the same questions in other ways, so that one mistake is unlikely
to be made twice:

| Question | Kernel | Second checker |
| --- | --- | --- |
| Running a term | values with closures | replacing variables in terms |
| Matching a variable | a definition in the context | the variable is replaced |
| Comparing universe levels | normal forms | values at chosen points |
| Termination | closing calls both ways | extending paths by one call |

Results:

- It accepts all library modules and the lambda-calculus edition.
- Every proof test now also asks it about each declaration the kernel decides,
  except malformed ones that the text format cannot express.
  Both must accept or both must refuse. They agree in all of them.
- 45,624 declarations, each with one random change, got the same verdict from
  both: 34,114 refused, 11,510 accepted. A smaller run is part of the tests.
- For the largest library module it takes 0.07 s, after 0.98 s for elaboration
  and the kernel. The certificate has 61 KB.

One difference turned up while it was written: it first allowed a case on a
variable that matching had already determined, which the kernel refuses. That
was harmless, and it now follows the kernel's rule.

What this does not cover: both checkers implement the same rules and were
written in the same project, so a rule that is wrong is wrong in both. The next
step, proofs about the rules themselves, is for that. The certificate also does
not say whether a statement means what its reader expects.

## Where pcc can go further

These are targets that are still open.

- A proof about the source the user reads. Verified systems commonly start
  after the front end, whose errors then escape the theorem.
- A proof that the kernel's rules are consistent with inductive families
  included. For the core without them it is done, one number of universes at a
  time.
- One file that is both the running program and the proof, with the agreement
  of the two readings proved instead of tested.
- Run-time guards where unverified callers enter verified code, so that a
  precondition is not merely assumed.
- A mechanized proof of a reference-counting collector with concurrent cycle
  collection. One literature search found none.

## Choice 1: equality

Measured on 2026-12-22 by recording every unification step over the prelude,
the lambda-calculus edition and the collector examples: of 214 checked
functions, 2 use a step that depends on uniqueness of identity proofs. Both
compare a natural number with itself, where uniqueness is provable.

| Option | What it allows | Cost |
| --- | --- | --- |
| A. Keep strict equality everywhere | All set-level mathematics and program proofs. Univalence is refuted once equality of types can be stated | none |
| B. Allow the deletion step only at first-order data such as `Nat`, `Bool` and syntax trees | Existing proofs keep checking, by the measurement above. A theorem may take univalence as a hypothesis; it would not compute | about 300 kernel lines; index injectivity, descent and solution order must change together; needs capability 5 |
| C. B, and a separate kernel whose equality is a path | Univalence that computes, and quotients | a second theory to keep sound; about 2,100 lines are trusted |

**Decided: B** on 2026-12-22, and C was added on 2026-12-23 as the
[path theory](agda-class-proof-checker-exploration.md#a-second-kernel-equality-as-a-path).
B is implemented:

- The kernel drops `t = t` only at a type it recognizes as first-order data.
- An indexed constructor is taken apart only if its index types are such data.
- A solution may not make a variable depend on itself through types.
- A parameter counts as decreasing only if its declared type is a data type or
  a function into one. Without this rule univalence would give a proof of
  `Empty`; a test holds that attack.
- A family that stores types or is indexed by them lives in the next universe,
  so equality of types can be stated and a theorem can take univalence as a
  hypothesis.

All earlier proofs check unchanged.

Capability 5, universe levels as parameters, exists since 2026-12-22:

    def sym[u: Level, A: Type[u], x: A, y: A](e: Eq[x, y]) -> Eq[y, x]: ...

- A level is a number, a parameter, `u + 1` or `max(u, v)`. Each level has one
  spelling, so the kernel decides equality and order for every choice of the
  parameters.
- A fully applied family, alias or constructor can give all its levels first,
  in declaration order. For example, `Carrier[s]`, `List[1, Type]` and
  `Holds[1](Type, Nat)` use the same level expressions as `Type[s]`.
  The extra arguments distinguish a level from an ordinary numeric index.
  With the ordinary arity or a partial application the elaborator infers the
  levels as before. A declaration refers to itself at its own levels only.
- The prelude's `Eq`, `List`, `And`, `Exists` and the rest take levels, so
  `Eq[Nat, Bool]`, `List[Type]` and transport along an equation between types
  need no family of their own.

The trusted files grew from 2,003 to 2,235 lines. Since
2026-12-23 a universe holds the members of the smaller ones, and a level that the
source leaves open is the least that fits.

## Choice 2: what "required" means

Python semantics hold in every option.

| Option | Must be proved | Code without a proof |
| --- | --- | --- |
| A. Every claim | Each contract written in source, and each optimization that removes a check, a box or a barrier | Runs with full dynamic semantics and all checks |
| B. A, and checked modules | Also, in a module that opts in: no uncaught exception, bounds, declared effects | A module that opts in fails to build; others follow A |
| C. Every program | The properties of B for all code | Does not build. Most existing packages, NumPy included, would stop working |

**Decided: B** for user code, with pcc's own modules opted in one component at
a time and the unproved ones listed. C can be reached later by making the
opt-in the default. Not implemented yet.

A holds for raw integers since 2027-01-03. A loop that runs on machine words
without overflow checks needs the yes of `_prove_loop_root`, and
[`same_result`](../../pcc/proof/loop_ranges.py) proves that what it accepts gives
on machine words what it gives on Python's integers, turn by turn, for all values
that the calls allow. The proof is about the question and not about one program,
so it costs a build nothing and holds in `pcc1` too, where the checker does not
run. Writing it showed four ways to a wrong number without an error, all in
main since October. `PCC_PYTHON_BOUNDED_INT_CERTIFICATE` still asks the kernel
for a certificate of its own for each loop.

Read and not proved there: that every call of the function was seen, and that the
code of a function on raw integers computes what its expressions say. No list yet
says which other optimizations leave a check, a box or a barrier out. The
reference counts that `pcc/ir/functional/emission.py` leaves out for values read as
integers are one without a proof.

## What three more modules of the edition showed

On 2027-01-01 `LambdaNormalization`, `WeakHeadExamples` and `AbstractLob` of the
Agda edition were written in the Python edition (58 declarations). Two went
through as they stand in Agda, apart from the known idioms: a derivation does
not store its terms, and a refutation that needs a `match` is a function with a
name, six of them in `lambda_normalization`. A recursion on a part that the
pattern names only piece by piece, `App(g, b)` under `App(App(g, b), a)`, is
accepted as written.

`AbstractLob` showed three things:

| Observed | Effect | What the port does |
| --- | --- | --- |
| A universe level that no argument fixes became zero, and nothing was reported | The record had its sentences as a field, `Sen: Type[s]`, as in Agda. Every theorem declared `s` and `t` and was accepted, and was then a theorem about the lowest universe only. The first sign was the example whose sentences are the types: `Type1` where `Type` is required | The functions name both levels in their signatures |
| A family used to have no place for its levels | `ProvabilitySystem[s, t]` used to be refused as two arguments too many | `Sen` and `Thm` are now record fields. The example uses `ProvabilitySystem[1, 0]` |
| A module with a parameter has no counterpart | The fourteen declarations of `For`, which Agda opens once for a system, each take a system at its two levels | Written out |

The first is the one that matters for what a statement means: a declaration
could name a level that nothing in it determined, and the statement that was
checked was then narrower than the one that was read. Since 2027-01-01 a
function or an alias whose declared level does not occur in its statement is
refused, with the level named and the remark that it would be 0. A level
left open by omitting the prefix and unconstrained by the arguments is
still taken to be 0. The explicit prefix lets a record field live at a
declared level even when no ordinary parameter fixes it.

Not tried: fields with implicit arguments (`mp` is used with its two sentences
written out), and any module of the edition outside the lambda calculus and
this one.

## Not checked

- No other system was run. Claims about their size and speed were read, not
  reproduced; for two of them only documentation or a partial source tree was
  available.
- The new equality rules have tests and a written argument, not a proof that
  they are consistent with univalence.
- The checker has run as a native program built by host pcc, but not by pcc1.
