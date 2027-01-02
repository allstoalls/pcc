# PCC architecture evolution

## Start here for “推进架构演进”

Start with the [work order](#independent-work-and-integration-order) below.
The [structured IR](../../pcc/ir/structured/) accepts regions with proven
fixed-width semantics. Inspect the selected consumer before claiming that
ordinary compilation uses it. Preserve the [compiler contract](../compiler-contract.md).

```sh
git status --short --branch
BASE=$(git rev-parse HEAD)
echo "$BASE"
export PCC_NO_AUTO_PCC1=1 PCC_TEST_NO_NATIVE_PROVISIONING=1
uv run --frozen python -c 'import sys, pcc; print(sys.executable, pcc.__file__)'
uv run --frozen python -m tests.ir_evolution --next
```

The [runner](../../tests/ir_evolution.py) tests every host binding. Repair a
failure first. Use the [outcome order](#independent-work-and-integration-order)
to select the workload and its first failing producer. For a matching host
case keep the trusted starting SHA, check the printed import path and set
`CASE` to its name. Exercise it before editing.

```sh
uv run --frozen python -m tests.ir_evolution "$CASE"
```

Exit 2 is expected for an unbound case. Read its witness and trace the
producer and consumer. Check issue ownership and publication permissions
under [the repository rules](../../AGENTS.md). Readiness is local to the
checkout. If the named case is taken, record the issue and choose the first
free `READY` row serving that outcome. A passing host row proves only its
stated boundary. With no matching row, start with the failing workload and
add a regression at its owner before the fix.
For `BLOCKED` inspect `--list` and report the missing dependency.
`HOST-COMPLETE` covers only the executable host inventory. Check the
separate native, thread, bootstrap, package and device evidence below.

Implement one missing capability at its owner, or reproduce and repair a
broken architecture contract. Keep pass tuning and default changes separate.
Bind real behavior in `CASES`, keep the rejection tests and exercise the
[actual consumer](#validation). Stage new implementation files before the
round check. A case is done with `READY -> PASS` or a reproduced
`FAIL -> PASS` and the focused tests. Unchanged checks, placeholders and
speedups alone cannot complete it.

Report in Chinese and write repository changes in English. Give the starting
and final revisions, the selected case, its transition, the tested consumer,
unverified boundaries and the next action. Distinguish opt-in IR, production
use, Stage2 timings, device execution and [package compatibility](#package-acceptance).

| Command suffix | Meaning |
| --- | --- |
| `--list` | Show bindings and missing owners without execution. |
| `--current` | Execute bound cases only. A green result covers just those cases. |
| `--next` | Print `NEXT` for eligible host work, `REPAIR` on a failed check, `BLOCKED` for unmet prerequisites or `HOST-COMPLETE` when the host inventory passes. `DEFER` records the missing workload evidence. `REVIEW-GOALS` returns selection to the outcome order. |
| `--check-round BASE CASE` | Run the current inventory, replay previous contracts on the new adapters and compare the selected case to its baseline. Exit 1 for failure or no demonstrated progress. |
| One or more case names | Run exactly those checks. Unbound exits 2. A broken binding exits 1. |
| No arguments | Check the complete inventory. Missing work stays visible and returns nonzero. |

## Architecture and boundaries

```text
  Python   C   C++   Rust   Java   Go         typed DSL
    |      |    |      |     |     |             |
  existing language-specific type and ownership decisions
    |                                            |
    |    Python returns and explicit adapters     | Builder
    |                 v                          v
    |       structured Function (typed SSA, verified)
    |          |       |               |
    |       use sites  effects       interpreter
    |          |       |               | independent result
    |          +--- rewrite <--- ordered passes
    |                    |
    |           verified Function
    |              /           \
    +-----> PCC IR builder   i32 fill or map -> Kernel IR
             /       \                         /     \
          text     indexed records       CPU oracle   Metal source
             \       /                                   |
           owned emit and link                     device readback
```

A frontend keeps responsibility for Python objects, C conversions, exceptions,
lifetimes and overflow rules. It can project an eligible region into the
shared layer. Existing source paths remain authoritative for everything else.
Ordinary Python [return lowering](../../pcc/frontends/python/codegen/return_lowering.py)
uses the verified expression for eligible module functions returning a single
`pcc.i64` sum, difference or product, including nested arithmetic. The caller
keeps its existing arguments, frames, safepoints and cleanup. Library and
runtime compilation keep their existing paths. Control flow and the C
projection remain explicit. This is a host codegen boundary. Check native
compilation and bootstrap separately.

### Checked equality saturation

The ordinary Python path above sends its projected expression through
[`optimize`](../../pcc/ir/eqsat/optimize.py) before emission. The explicit
structured API also accepts homogeneous wrapping i8, i16, i32 and i64
expressions. It preserves the original argument order and arity. An
unsupported region, exhausted proof budget or failed equality check leaves
the original function available. Invalid input IR is a verifier error.

The [search](../../pcc/ir/eqsat/graph.py) interns nodes, merges classes and
rebuilds congruence between rounds. Node, match and round limits bound its
work. Even an incomplete search can supply a cheaper expression. Extraction
counts shared operations once and keeps a finite plan per class. The score
is a heuristic. It makes no claim of minimum machine time. The
[target comparison](../../pcc/ir/eqsat/cost.py) requires fewer arithmetic
operations and a strict estimated reduction after accounting for possible
AArch64 i64 multiply-add or multiply-subtract fusion. Register pressure and
optimization level can prevent fusion. [Target tests](../../tests/python/test_eqsat_cost.py)
inspect the actual emitted assembly for all four supported triples.

The [checker](../../pcc/ir/eqsat/certificate.py) reads both functions without
consulting the graph. It bounds expanded tree size and polynomial terms
before running the executable predicate in [the proof](../../pcc/proof/eqsat.py).
For mask `k = 2**width - 1`, subtraction adds the second operand multiplied by
`k`. Coefficients reduce modulo `k + 1`. The theorem `sound` proves equality
for all inputs when both terms match the certificate, with wrapping at
every operation. This validates the complete proposed change even if a
search rule is wrong. The structured-to-term adapter, executing the checked
predicate faithfully and lowering the result remain assumptions. The kernel
checks the general theorem separately from each compile.

[Proof tests](../../tests/proof/test_eqsat.py) include a false checker and a
concrete theorem. [Consumer tests](../../tests/python/test_eqsat.py) inject an
incorrect extraction, check the ordinary worker on acceptance and rejection,
and compare structured, text, indexed, decoded and native results. Export
the arithmetic, call, allocator, tagged-value, handler and map theorems for a separate check
with the following commands.

```sh
uv run --frozen python -m pcc.proof export "$CERT" pcc/proof/eqsat.py \
    pcc/proof/eqsat_call.py pcc/proof/eqsat_allocator.py \
    pcc/proof/eqsat_tagged.py pcc/proof/eqsat_star.py \
    pcc/proof/eqsat_map.py
uv run --frozen python -m pcc.proof.recheck "$CERT"
```

The [native checker tests](../../tests/proof/test_native_checker.py) also
compare the host and compiled checkers' certificates and execute the
predicates on accepted and rejected inputs in a separate native program.
The [executable regression](../../tests/python/test_eqsat_native.py) inspects
the module captured during the same compilation that produced the tested
binary. For both pcc0 and pcc1 it checks scalar cancellation, a tagged mask,
literal and opaque keyword mappings, and the outer numeric constructors and
their inner super calls. It then compares the program's output with CPython.

The same bounded graph has three other Python consumers. Each has a separate
checker and keeps the ordinary route on rejection.

- [Call packing](../../pcc/ir/eqsat/calls.py) proposes a vector for a single
  private literal keyword mapping with distinct exact identifier keys or a
  dynamic `super` call with named arguments. [The layout proof](../../pcc/proof/eqsat_call.py)
  recovers the positional slots, named slots and names in order. It assumes
  authoritative slots and the runtime's non-consuming call contract. The
  live method lookup still precedes argument evaluation. A binder without
  a vector entry can still materialize the containers at run time.
  For positional `super().__new__` calls the [allocator proof](../../pcc/proof/eqsat_allocator.py)
  checks each occurrence and the argument count. It also relates two roots
  to a bound class and one payload. The [runtime](../../pcc/runtime/py/py_class_builtin_types.py)
  requires the selected native entry, a real numeric subclass and an exact
  input of the matching type. It retains an integer or copies a float.
  Conversions keep their ordinary hooks. The proof assumes correct lookup,
  rooting and allocation. The same graph proposes a single argument root
  for a direct int or float subclass with its own allocator. The runtime
  checks the live class and allocator after argument evaluation. On entry
  the allocator runs once. Its actual result determines whether to look up
  an initializer and which class to query. The [executable cases](../../tests/python/test_number_subclasses.py)
  exercise both drivers on allocator replacement, foreign results, returned
  subclasses, initializer changes and errors.
  The same graph passes the arguments of a class over list, tuple, dict or
  set as roots. The [class call](../../pcc/runtime/py/py_class_special.py)
  keeps with each class whose `__new__` and `__init__` come first in its
  method resolution order, until a class changes. [This choice](../../pcc/proof/container_construction.py)
  is proved to be the one that the lookups make. When both are inherited, the
  runtime makes the container, then the instance, and fills the container.
  It asks again after the allocation when a class has changed meanwhile, and
  a replacement of `__init__` receives the same instance and arguments. The
  [constructor trace](../../pcc/proof/container_calls.py) covers allocation
  failure, initializer selection and population, and the
  [root events](../../pcc/proof/numeric_constructor_roots.py) the owners in
  between. The [regression](../../tests/fixtures/native/builtin_subclass_construction.py)
  compares argument shapes, live replacements, finalizers and errors with
  CPython.
  In a class with an `__init__` of its own, `super().__init__(items)` and
  `list.__init__(self, items)` find the initializer of list, dict or set. It
  [fills the value](../../pcc/runtime/py/py_inherited_members.py) of the
  instance from the slot of the argument, without a tuple of the arguments
  and a second binding. A second argument, and keywords for list or set, take
  the ordinary call with its errors. [The two are proved equal](../../pcc/proof/container_init.py),
  except that a list or set without items is not cleared. The
  [regression](../../tests/fixtures/native/builtin_subclass_initializers.py)
  covers arguments, second calls and errors, and
  [another](../../tests/fixtures/native/builtin_subclass_given_itself.py) an
  object that is given to itself.
  In a class over an exception the same calls give the arguments to the
  exception, up to eight of them. `Exception` and the classes that inherit its
  initializer keep one argument without a tuple. A class with members of its
  own, as `OSError`, gets the tuple and the keywords, without the binding.
  [The proof](../../pcc/proof/exception_init.py) compares both with the
  ordinary call, and the [regression](../../tests/fixtures/native/exception_subclass_initializers.py)
  has a [part](../../tests/fixtures/native/unicode_error_subclasses.py) for the
  Unicode errors, which check their arguments.
  For a leading `**mapping`, `same_first_merge` checks that no earlier
  keywords exist and that the mapping and optional diagnostic target
  retain their order. The [runtime merge](../../pcc/runtime/py/py_call_splat_runtime.py)
  treats a null base as an empty accumulator. The mapping still runs its
  normal protocol and produces a fresh dictionary, published directly in
  the result root. A later merge retains the old dictionary until the new
  one is rooted. A sole `*args` operand is evaluated before keywords and
  iterated after the merge, including on a dynamic `super` call.
- [Tagged tests](../../pcc/ir/eqsat/tagged.py) simplify the truth of
  `local & nonnegative_literal` in branch conditions. A private local must be
  bound and its low bit must identify a tagged integer. [The proof](../../pcc/proof/eqsat_tagged.py)
  checks mask alignment and that the result fits in the tagged payload.
  Heap integers, user-defined operators and exceptional truth tests keep
  their ordinary lowering. No observed Python object is replaced.

- [Exception group handlers](../../pcc/ir/eqsat/handlers.py) move the private
  `ExceptStar` box through each clause and eliminate it at the final merge.
  For up to 16 clauses the [parser](../../pcc/frontends/python/except_star.py)
  can keep the remainder, matched subgroup and raised exceptions in local
  slots. Only a nonempty remainder or a new exception materializes the merge
  context. The [proof](../../pcc/proof/eqsat_star.py) relates both traces for
  arbitrary selection results, including a failed type check after the group
  is exhausted. A proposed sequence must contain every original clause in
  order. The [runtime](../../pcc/stdlib/_pcc_exception_groups.py) still calls
  the live split and derive hooks and owns traceback and exception state.
  The [exception owner](../../pcc/runtime/py/py_exc_objects.py) keeps the
  message, original child tuple and display data in one traced member slot.
  The snapshot theorem covers changes to public arguments and attributes.
  Group layout conflicts are checked when the class is constructed.

These checks assume faithful lowering of the selected operations. They
do not establish the semantics of every descriptor, binder, collector or
target instruction. The regression programs exercise these boundaries
separately from the arithmetic theorem.

The [async yield graph](../../pcc/ir/eqsat/async_yield.py) can carry the
origin of a value in the existing resume word. Only a compiler-generated
`Yielded(value)` can be replaced. The [packing proof](../../pcc/proof/eqsat_yield.py)
checks the low 22 bits (resume index and wait bit), the 20-bit delegate
cell, the 20-bit source line and bit 62. A set bit 62 with a positive
cell still steps the delegate. A set bit with cell zero means the async
generator itself yielded. Both fit a signed word even when the throw
protocol temporarily negates the state. If the layout or the proposed
payload fails validation, the compiler keeps the wrapper.
[Regression tests](../../tests/python/test_async_yield_state.py) exercise
both runtime readers and pass the same object through a yield and an await.
A positive delegate cell takes precedence even when an awaitable passes
a wrapper object. A separate [send proof](../../pcc/proof/await_send.py)
checks one explicit resume of a coroutine or a freshly loaded method on
a foreign iterator. Resolution, argument identities and failures remain
observable. The ordinary next, throw and close operations stay separate.

For the one-input i32 map, [the lifting theorem](../../pcc/proof/eqsat_map.py)
extends the scalar check to arbitrary lane sequences and bounds the padded
grid of 32-thread groups. The [Metal emitter](../../pcc/kernel_ir/metal_finalize.py)
uses unsigned arithmetic and bitcasts the result back to i32. It admits
wrapping operations on prior top-level i32 scalar definitions. The guard
precedes the first load. The [host tests](../../tests/kernel/test_eqsat_map.py)
check rejected certificates and malformed operands. The [device test](../../tests/gpu_hardware/test_metal_device_packet.py)
runs 33 elements in two groups, then compares every output bit with the
original structured interpreter. Set `PCC_GPU_HARDWARE_STRICT=1` to require
a device. This path uses the host compiler's owned launcher. It does not
automatically migrate a Python loop or choose a device based on timing.

### Shared backend checks

For a shared backend change, account for every row of the
[source language table](../project-intent.md#the-source-languages-are-a-closed-list).
Use [the actual programs](../../tests/shared_backend.txt) under the
[coordinator's guard](../validation-workflow.md#heavy-builds-timing-and-bootstrap)
on a supported host with the matching runtime and native compiler.

```sh
export PCC_NO_AUTO_PCC1=1 PCC_TEST_NO_NATIVE_PROVISIONING=1
PCC1="$PCC1_BINARY" uv run --frozen python -m pytest -x -v @tests/shared_backend.txt
```

* Python, C, C++, Rust, Go and Java must compile and run with both pcc0
  and pcc1. Rust also checks accepted and rejected borrows and executes
  the original version function from uv.
* TypeScript, Scheme, OCaml, Prolog and Haskell reach the backend through
  their library frontends. Their existing programs check execution.
* Scala is missing. Both compilers must diagnose Spark's pinned
  `Partition.scala`. This is a rejection control. Java and Scala share
  the [Spark target](../multilanguage-roadmap.md#scala-and-apache-spark).

Report any unrun case and keep [upstream project gates](../multilanguage-status.md)
separate. A program can pass without reaching the changed optimization.
Show the actual route and compare decisions or output with the full
algorithm before attributing a benefit to a language.

### One executable example

```python
from pcc.ir.structured.model import Builder
from pcc.ir.structured.passes import run
from pcc.ir.structured.interpreter import execute
from pcc.ir.structured.cpu import lower_cpu
from pcc.ir.structured.kernel import lower_fill

b = Builder()
six = b.literal("i32", 6)
seven = b.literal("i32", 7)
source = b.finish(b.binary("mul", six, seven))
folded, events = run(source, ("fold-constants",))
assert events[0].changed and execute(source, ()) == execute(folded, ()) == 42
cpu_module = lower_cpu(source, "arm64-apple-darwin")
kernel_module = lower_fill(folded, (2, 3))
```

### Interfaces and limits

| Owner | What works in this layer | Next boundary |
| --- | --- | --- |
| [model.py](../../pcc/ir/structured/model.py) | `Builder.emit` and `verify` share operation declarations. `arg`, `const`, `add`, `sub`, `mul` admit matching i8/i16/i32/i64 operands and one result. Ten comparisons give an `i1` condition. A function has one or more blocks that end in a return, a jump or a branch. An edge passes one argument per `param` of its target. Verification requires reachable blocks and definitions that dominate their uses and precede them in layout order. | Conversions, division, attributes and aggregate types. Exceptional edges need defined effects first. |
| [uses.py](../../pcc/ir/structured/uses.py) | `uses(fn)` returns ordered (user, operand) pairs including duplicates, block exits and edge arguments. An ID is a definition index in one immutable function. | Exceptional edges, indexed mutation and invalidation. |
| [effects.py](../../pcc/ir/structured/effects.py) | `permits(action, opcode)` admits pure scalars. Unknown effects and argument changes are refused. | Connect call, release, alias, suspension and device fence facts. Purity alone cannot establish dominance. |
| [rewrite.py](../../pcc/ir/structured/rewrite.py) | One forward traversal redirects values or replaces definitions across blocks. Blocks and edges stay as they are, also when a branch condition folds. Replacement types, dominance and effect permissions are checked. Rebuild uses after each new function. | Removal of folded branches, cross-block movement, convergence checks and provenance of transformations. |
| [passes.py](../../pcc/ir/structured/passes.py) | `run(fn, names)` preflights the ordered list and reports every actual change. It preserves repeated names. | Share analysis lifetimes and per-pass reporting with the production dispatcher. |
| [interpreter.py](../../pcc/ir/structured/interpreter.py) | `execute(fn, args, budget=...)` evaluates one structured function, including loops, within the step budget. `execute_ir(text, args, budget=..., name=...)` runs one integer definition with branches, switches and PHIs. It reads the blocks and edges that the emitters use, after their verifier accepts them. `execute_indexed(module, args, budget=..., name=...)` runs those same verified integer records directly from the builder or decoder. Inline error edges are rejected before execution. Every operation, PHI and terminator costs one step. Results are wrapped bit patterns, computed without the constant folder. Poison is followed, and a branch, divisor or result that depends on it is refused. So are calls, memory, floating point, pointers, integers above i64 and flags the parser does not record, on every path. | Calls and memory need defined effects first. Runtime behavior remains a separate gate. |
| [cpu.py](../../pcc/ir/structured/cpu.py) | The [CPU builder](../../pcc/ir/ir.py) emits either an entire `evaluate` function or one expression in an existing block. `emit_expression` checks argument counts and widths before emission and leaves the exit to its caller. | In-place control flow and target-specific native ABI qualification. |
| [kernel.py](../../pcc/ir/structured/kernel.py) | A closed i32 constant supplies a fill. `lower_map` takes one verified i32 argument and applies the function to each element of a rank-two `src` buffer. Both use [Kernel IR](pcc-kernel-ir.md). | A checked map can run through the owned Metal packet launcher. The CPU reference remains independent. This test does not cover an application-owned GC or persistent device buffer. |
| [structured_projection.py](../../pcc/frontends/python/structured_projection.py) | `project_module_function(module, name)` projects one typed function whose parameters, locals and result are `pcc.i64`. Its body can assign locals, use `if`, `while` and early returns, compare two lanes and combine them with `+`, `-` or `*`. The operations wrap modulo 2**64. Ordinary `int`, `pcc.u64`, calls, globals, truth tests, `break`, possibly unassigned locals and other statements are refused with their source location. | Ordinary Python uses the single-return arithmetic subset. Argument conversion, recursion accounting, safepoints and frames stay with that route. |
| [C structured_projection.py](../../pcc/frontends/c/structured_projection.py) | `project_translation_unit_function(unit, name, target)` projects one definition whose parameters and result share an `unsigned int`, `unsigned long` or `unsigned long long` lane sized by the target layout. Its body returns `+`, `-` or `*` of parameters and integer constants that do not outrank the lane. The operations wrap modulo 2**N. Signed and promoted types, volatile access, pointers, casts, calls, globals, typedef names, operations between two constants and other statements are refused with their source location. | The ordinary C route does not select it. Typedef resolution, mixed widths and conversions need conversion operations first. |
| [ownership effects.py](../../pcc/analysis/ownership/effects.py) | `permits` checks erase, duplicate and move. DCE, InstCombine and SimplifyCFG share function attributes collected after the complete parameter list. SimplifyCFG checks speculation before hoisting. | Moves involving a pointer need lifetime and root facts. Indexed transformations still need their own operand and effect checks. |
| [runtime_calls.py](../../pcc/analysis/ownership/runtime_calls.py) | The Python ABI emitter and poll policies use the same owned call records. The optimizer consumes the emitted attributes. A parameter's read-only promise cannot cover other arguments. A bounded leaf requires a separate body check. | Ownership describes audited calls. Unknown callees remain conservative. Native unwinding and Python's exception slot are separate effects. |
| [compiled_owned_passes.py](../../pcc/frontends/python/compiled_owned_passes.py) | `run_owned_passes(text, names, observe=...)` rejects an unknown name before it reads the module, then reports each finished step with its name, duration and whether the text changed. The runtime archive driver and pass telemetry use the same report. | The indexed route reports one inclusive result for its group. Analyses are not shared between steps. |

### How to add a capability

1. Run the case's positive and negative witnesses through the real owner.
   A test adapter may translate input or result formats. Keep semantics in
   the owner. The runner is outside the shipped compiler.
2. Make one change with a focused regression. Reject unsupported inputs
   explicitly. Validate before and after rewrites. Never register an
   identity placeholder as implemented.
3. Bind the adapter in `CASES`, retaining its owner and prerequisites.
   Stage new files so Git can compare them. Run the validation below.
4. Leave the branch, commit, exact command, first remaining failure and next
   check. Label the host, compiled provider, native compiler and bootstrap
   evidence independently.

## Independent work and integration order

Select one outcome with a measurable gap in the [work order](../status.md#acceptance-targets).
An explicit request selects its own target. Keep the ordinary program unchanged.
For performance work, prioritize the largest measured cost in ordinary Python
use or Stage2. When they share an implementation, verify both consumers.

| Priority and outcome | First checks | Evidence that closes the gap |
| --- | --- | --- |
| P0. Replace CPython, starting with NumPy | Verify the original sources, configuration, generators and target. Use the [NumPy census](../../scripts/numpy_compile_census.py) to reproduce the first missing input with both compilers. Fix the language, ABI, runtime, loader or packaging owner. | Each compiler builds and links the package independently. Run meaningful array operations and upstream tests with each result. Apply the [package checks](#package-acceptance). |
| P0. Ordinary Python performance | Run [the same program](../../benchmarks/bench_pcc_user.py) with CPython and pcc1. Check the result and native linkage before profiling a slower case. | Compare pcc0 and pcc1 compilation, first and cached script launches, and execution of the compiled program separately. Report time and peak memory per workload, including regressions. |
| P0. Stage2 performance | Compile the same PCC source with pcc0 and pcc1. Trace the effective passes, direct records, codec and emitter. Separate wall time from summed task durations and distinguish active work from idle slots. | Preserve verification, equivalent output, zero fallback and the native execution barriers. Compare Stage1 and Stage2 separately under the [measurement protocol](#stage2-decision). Verify any whole-stage claim with whole-stage measurements. |
| asyncio and aiohttp | Check identical requests and responses, then isolate scheduling, wakeups, allocations and reference traffic in the handler and real server. | Compare throughput, latency and peak RSS against CPython and the prior compiler at one and four workers. Use the [runtime workflow](../performance-workflow.md) and the scaling targets in item 3. |
| Concurrent collection | Identify the actual transition for a root, an owner, a handoff or retirement. Extend the [proof checker](../../pcc/proof/) coverage at that transition and test a counterexample. | Match the proof to the implementation. Also run native concurrency, exception, finalizer, weak reference and resurrection cases. Measure pauses, throughput and memory with the same collector. |

Look for performance problems during every repair. Measure compile cost apart
from program execution. Compare identical results before investigating a gap
against CPython. Report caller, workload size, control noise and cost on the
ordinary path. A default change must preserve performance. A host-only adapter,
an enabled switch or a microbenchmark cannot establish an end-to-end gain.
The speed targets are a native pcc1 that compiles the same program faster than
CPython-hosted pcc0, and a compiled application faster than CPython on the
same input. Include user-visible cold and repeat compilation, direct script
execution, executable startup, steady work and memory. Record the effective
cache settings and include the cost of compiling a script in its first run.
Report results per workload, including slower cases. Keep the build of the
compiler itself separate from ordinary applications.
When new commits arrive, review each diff and recheck affected consumers before
integrating. The CI owner handles CI separately.

State a correctness obligation for the changed code. Use PCC's own proof
checker where possible. Connect the statement to the implementation with
source extraction or a comparison against actual inputs and outputs, and
include a counterexample to an incorrect rule. Record the assumptions.
For an open obligation distinguish an actual counterexample, a missing
premise, a missing lemma and a checker limitation. Record the first failing
step and the next way to check it. A failed proof attempt leaves the claim open.

Within the IR work for that outcome:

1. **Correctness.** Repair a failing binding before opening a new case.
   For a newly found bug, extend the existing witness. Include a counterexample
   that distinguishes the wrong output from the expected output. In particular
   reject narrowing a rebound machine marker and erasing a call because one
   parameter is read-only. Exercise ordinary code generation and the runtime
   pass list as applicable.
2. **Shared semantics and consumers.** Establish the runtime call contract
   from the actual ABI. Compare execution across text, direct records and their
   decoded form before connecting a projected region to ordinary Python codegen.
   Check that changing the projected value actually changes the emitted body.
   Preserve frames, argument checks, object ownership, error edges and polls.
3. **Concurrent use and kernels.** Keep [counted objects](functional-layer.md#what-is-missing)
   confined to one thread until an isolated native producer and consumer exercise a
   handoff, a collection, an exception and final release. Check for balanced ownership
   and the process-wide collector policy. Coordinate that separate native check
   with the runtime owner. Qualify the indexed map on a device separately
   from its host checks. Keep indexed elimination last and
   outside the default schedule pending new evidence.

Each row below has a prewritten acceptance function in
[tests/ir_evolution.py](../../tests/ir_evolution.py). Use separate issues
and worktrees. One integrator owns `CASES` and changes to `model.py`.
An adapter can land against the current immutable function without editing
the model. Recheck dependencies after integration.

| Case and primary files | Deliverable and rejection test | Dependencies |
| --- | --- | --- |
| `python-input` — [Python frontend](../../pcc/frontends/python/) | Use [parse_and_lift](../../pcc/frontends/python/py_lift.py) and [infer_module](../../pcc/frontends/python/type_infer.py) to project `pcc.i64` plus an integer literal into a verified `i64 -> i64` function. Exercise different literals, high bits and wraparound. Reject unbounded `int`, rebound marker names such as `class Local: i64 = int`, and observable calls in the adapter. Preserve the normal Python path. | constraints, scalar-execution |
| `c-input` — [C frontend](../../pcc/frontends/c/) | Project a proven unsigned 32-bit expression including wraparound. Reject volatile access. Compare the generated function with the existing C route. | constraints, scalar-execution |
| `effects` — [ownership](../../pcc/analysis/ownership/), [call facts](../../pcc/frontends/python/codegen/runtime_call_effects.py) | Check erase, move and duplicate against ownership, observable calls and memory ordering. Retain releases and fences. | scalar-effects |
| `schedule` — [dispatch](../../pcc/frontends/python/compiled_owned_passes.py) | Report each actual transformation in order, including repeated passes. Reject unknown names before modifying input. | scalar-schedule, text-rewrite |
| `interpret` — [reference execution](../../pcc/ir/structured/interpreter.py) | Interpret verified branches and PHIs, check the step limit and reject unsupported calls. Agree with the model owner on block and edge representation first. | ssa, scalar-execution |
| `control-flow` — [structured layer](../../pcc/ir/structured/) | Project a loop with a branch and an early return. Compare reference execution before and after rewriting with the lowered blocks and PHIs. Reject a local that may be unassigned and a path without a return. | constraints, ssa, scalar-execution, python-input |
| `runtime-calls` — [ownership](../../pcc/analysis/ownership/) | Share memory and unwind promises, ownership and polling facts. Check actual runtime declarations and retained calls. A GC count flush and an acquire load must survive. | effects, text-dce |
| `indexed-execution` — [interpreter](../../pcc/ir/structured/interpreter.py) | Execute verified direct and decoded graphs without text. Compare Python loop and C wraparound cases before and after rewriting. Enforce a budget and refuse unsupported implicit error transfers. | interpret, control-flow, c-input, indexed-uses |
| `python-consumer` — [Python frontend](../../pcc/frontends/python/) | Bind the ordinary `L1CodeGen.generate` entry. Substitute a scalar in the projected function in the test and require that value in the emitted body. Keep ordinary integers boxed. Check the native call boundary separately. | runtime-calls, indexed-execution, python-input |
| `kernel-map` — [kernel lowering](../../pcc/ir/structured/kernel.py) | Lower a typed i32 expression over a shaped `src` buffer to `out`. Compare individual elements with the scalar interpreter. Reject invalid shapes and widths. Device qualification remains separate. | indexed-execution, kernel-reference, dual-lowering |
| `indexed-publication` — [direct builder](../../pcc/ir/direct_indexed_kernel.py) | Use the ordinary worker on PCC's own entry module. Publish complete operand facts once. Compare the first write with the verified graph and the decoded records. Check full stages separately. | indexed-uses, indexed-execution, python-consumer |
| `indexed-dce` — [direct builder](../../pcc/ir/direct_indexed_kernel.py) | Use indexed operands without rendering text. Preserve exceptional uses and effects. Verify the codec round trip. Read the [measured ceiling](#indexed-dce-ceiling) first. | runtime-calls, indexed-execution, indexed-uses |

After the first two adapters, compare equivalent unsigned or explicitly
bounded computations from both frontends. Bring C++, Rust, Java and Go into
the layer one proved operation at a time. Use unchanged source and compare
with each language's existing execution tests. Extend device lowering only
when types, bounds, synchronization and buffer ownership can be preserved.

## Validation

```sh
uv run --frozen python -m tests.ir_evolution "$CASE"
uv run --frozen pytest -x tests/python/test_structured_ir.py tests/python/test_ir_evolution.py
uv run --frozen python -m tests.ir_evolution --check-round "$BASE" "$CASE"
uv run --frozen python -m tests.ir_evolution --next
```

The [round check](../../tests/ir_round.py) replays a trusted ancestor from
a temporary Git archive using the same interpreter. It keeps the current
checkout in place. A new capability must move from `READY` to `PASS` and
change its implementation owner. A repair must move from `FAIL` to `PASS`.
For a newly discovered bug, strengthen the bound witness so it fails on
the old compiler. All previously passing witnesses and the original selected
witness must accept the current adapters. Keep outstanding cases visible.
Removing a case, editing tests alone or retiming a passing case
cannot demonstrate progress. Keep performance investigations separate.

Run the producer's own regression and the relevant consumer as well. Follow
the [validation limits](../../AGENTS.md#validation) for any native work.
Use the standard worker count for local pytest. Run native batches and
performance measurements in your session under the shared performance lock.

- For indexed elimination, remove the dead chain and preserve the live
  multiply used only by a PHI, the value read on the error path and the
  condition used only by an inline error edge. Deleting a prefix must
  move the trigger with its condition. Compare observable stores, volatile
  and atomic accesses, the fence, PHIs, block exits, edge records and arm64
  assembly with an independent program containing only the survivors.
  Check both the direct and decoded forms. The bound `indexed-uses` case
  checks preservation without deleting anything. It also requires an
  indirect tail call to retain the callee, argument and jump after encoding,
  even when optional sibling calls are disabled. The negative
  controls in `test_ir_evolution.py` must reject over-deletion, stale
  decoded locations, identity and a detour through rendered module text.
- For `python-consumer`, [substitute a constant](../../tests/ir_evolution.py)
  in the projected value and check ordinary output. Exercise the direct
  worker and its codec in `test_structured_python_projection.py` and retain
  the native boundary checks in `test_explicit_machine_arithmetic_boundaries.py`.
- For Python and C input, compare the interpreter with the intended scalar
  result. The case checks that text, direct indexed and decoded records
  emit identical arm64 assembly. On Darwin arm64 or Linux x86-64 run
  `uv run --frozen pytest -x -v tests/python/test_ir_metamorph.py::test_structured_ir_before_and_after_lowering`.
  Require a passed node bearing the frontend's name. Builder-only nodes
  cover the control programs. Check the ordinary source route separately.
  For C input also run
  `uv run --frozen pytest -x -v tests/python/test_ir_metamorph.py::test_c_projection_matches_the_existing_c_route`.
  It links the projected function with the C route's own `f` at -O0 and
  the default level and compares their native results. For control flow run
  `uv run --frozen pytest -x -v tests/python/test_ir_metamorph.py::test_projected_control_flow_runs_natively`.
- For a text pass, compare results with reference execution:
  `uv run --frozen pytest -x tests/python/test_ir_reference_execution.py`.
  [Seeded programs](../../tests/ir_programs.py) run through each scalar pass,
  slot promotion and inlining. Every input with a defined result must keep it.
  Reduce a failure to a named program there. For a backend change run
  `uv run --frozen pytest -x tests/python/test_ir_metamorph.py -k "generated_programs or one_bit or narrow"`.
  It executes the same programs natively on Darwin arm64 or Linux x86-64.
- For indexed uses run `uv run --frozen pytest -x tests/python/test_direct_indexed_fused_uses_default.py`.
  Confirm local argument IDs, callee order and type errors across the codec.
  For publication run `uv run --frozen pytest -x tests/proof/test_indexed_operands.py`.
  The [operand proof](../../pcc/proof/indexed_operands.py) covers count, order,
  repeated operands, the overflow offset and the bounds of a read with other
  instructions on either side. Its inputs are resolved value IDs. The tests
  compare the model with direct, text and decoded instruction records. The
  proof assumes faithful arena operations and machine-sized offsets. It does
  not prove slot promotion, memory allocation or the upstream choice of IDs.
  Export with `python -m pcc.proof export "$CERT" pcc/proof/indexed_operands.py`
  and recheck with `python -m pcc.proof.recheck "$CERT"` in the same environment.
  For the related static call checks run
  `uv run --frozen pytest -x tests/python/test_llvm_capi_direct_indexed_kernel.py -k hot_calls`.
- For `kernel-map` run `uv run --frozen pytest -x tests/kernel/test_structured_map.py`.
  Compare the scalar interpreter with the indexed CPU reference before and
  after freezing to plain TIR. A single straight-line function reads a signed
  i32 lane, binds one local per SSA definition and stores its selected result.
  Constants and add, subtract and multiply use the low 32 bits at every step.
  A positive rank-two shape supplies the exact row-major extent, which must fit
  in u32. Reject other widths, control flow and extra or missing arguments.
  The C witness uses the bit pattern of an unsigned lane. Neither this adapter
  nor the CPU reference selects a device or changes ordinary C compilation.
- For device fill work run `uv run --frozen pytest -x tests/kernel/test_structured_fill.py`.
  Check the selected count and require device submission, completion,
  numerical readback and resource release. Report missing hardware or tools.

### Evidence by representation

Use **connected** only for a named default entry with execution evidence,
**local** for an explicit path or isolated implementation, and **missing**
for a required behavior without a working implementation. Record an unrun
gate as unverified. A registered name alone proves no execution.

| Representation | Selection and scope | Evidence to collect |
| --- | --- | --- |
| Text IR | [Runtime builder](../../pcc/frontends/python/owned_runtime_build.py) reads the Makefile list, accounts for the frontend prefix, inlining exclusions and deferred outlining, and calls [the driver](../../pcc/ir/optimization/driver.py). It dispatches to `run_owned_passes`. | Connected for the host runtime build. Record the observed passes, changed modules, archive and executed consumer. Native execution of the optimizer is a separate check. |
| Direct indexed records | [Frontend worker](../../pcc/frontends/python/pipeline_frontend_worker_execution.py) selects indexed slot promotion when eligible. Every capture publishes operand uses as the builder appends records, so the kernel adopts them without rescanning the function. | Local evidence from the indexed cases includes a codec round trip. Indexed DCE is missing. Confirm the actual worker route on a stage before claiming coverage there. |
| C frontend | Its [registry](../../pcc/frontends/c/passes/registry.py) maps pass requests to [SSA ADCE](../../pcc/frontends/c/passes/ssa_adce.py) and other passes over C source. | Check the selected C profile and [the C pass tests](../../tests/c/test_ssa_adce_pass.py) separately. A C assignment removal is independent of text and indexed IR deletion. |
| Kernel IR | The kernel validator and CPU reference cover a constant fill and an indexed map from a scalar function. | `kernel-reference` and `kernel-map` give local numerical evidence. The [device fill check](../../tests/kernel/test_structured_fill.py) cannot qualify a map. |

## Stage2 decision

[bootstrap.py](../../scripts/bootstrap.py) defaults to Python passes off.
[bootstrap_platform.py](../../scripts/bootstrap_platform.py) pins them off
and prepares the runtime archive before the stage loop. The
[self-backend gate](../../scripts/run_self_backend_bootstrap_gate.py) defaults
to the [application tier](../../pcc/frontends/python/pipeline_pass_config.py)
of `mem2reg,sroa`. The [runtime build](../../pcc/runtime/Makefile) separately
selects text DCE. Keep archive build time separate from Stage2 wall time.

Before adding work to the default path, sample a real compiler module with
the effective settings recorded. Count candidates and survivors using the
indexed operands, include analysis cost, and compare the same input and
emitter with and without the change. Check output, peak tree RSS and zero
fallbacks. Use [matched measurements](../development-tools.md#choosing-a-compiler-measurement)
and the [validation workflow](../validation-workflow.md) for authorized
stage runs. Retain the current defaults if evidence is absent or inconclusive.

### Indexed DCE ceiling

At `6a2541b25`, seven compiler modules captured with the settings of
`bootstrap.py` held 1,251,346 instructions. A complete worklist deletion
would remove 5,860 of them (0.47%), and 5,848 of those are ordinary loads.
Only eight fall in a chain behind another deletion. With `mem2reg,sroa` the
share is 0.46%. The arm64 and x86-64 emitters printed no instruction for an
unused load, addition or address in a small probe, so the assembly would
barely change. The capture ran on a CPython host without a stage build.
Keep this pass out of the default path unless a new producer changes the count.

### Decided defaults

A setting that leaves opt-in loses its switch, so the default path is the
only path. Record the measurement and the regression that holds it.

| Former setting | Decision and evidence | Regression |
| --- | --- | --- |
| `PCC_DIRECT_INDEXED_KERNEL_FUSE_USES` | Direct capture always records uses. The builder resolves local argument IDs and puts an indirect callee before the arguments. [Host measurements](https://github.com/allstoalls/pcc/commit/28a8f8f456b237c54e3f1734dd31d21ee44dd462) on seven compiler modules used CPython and Darwin arm64 structured emission at `0e97ce32`. They reported identical output, zero fallbacks, unchanged peak RSS and 1–3% faster generation plus emission. Bootstrap already enabled this path. Its wall time requires a separate measurement. | [Default capture](../../tests/python/test_direct_indexed_fused_uses_default.py) |
| `PCC_DIRECT_INLINE_ERROR_EDGE_CAPTURE` | Every direct builder that omits text encodes exceptional successors directly. Ordinary builds, measured Stage1 and bootstrap use the same rule. Text and validation builds retain explicit blocks. | [Builder and text control](../../tests/python/test_llvm_capi_direct_indexed_kernel.py) and [exception behavior](../../tests/python/test_inline_error_edge_runtime.py) |
| `PCC_OWNED_STDLIB_ONLY` | Both compiler stages use the PCC standard library. Application sources and explicit package roots retain their own search order. Missing imports raise where executed. | [Host exclusion and package resolution](../../tests/python/test_host_discovery_interpreter.py) |

## Package acceptance

For NumPy, run [both compiler paths](../developer-reference.md#numpy-and-other-packages)
from unmodified source. Include generator execution, all configured C and C++
units, extension linking by the selected compiler, the installed import closure,
array creation, arithmetic, sorting, linear algebra and upstream tests. Record
failures and omissions. Count each input once. Check tool invocations and
linked libraries as well as results. Neither Clang nor a borrowed object,
prebuilt extension or libpython can supply a step. CPython may host pcc0 and
the independent reference. The pcc1 toolchain and both native applications
must work without it. A scalar census over existing Meson output is partial.

Record distribution versions, wheel hashes, installed site and reference
Python. Use the [package harness](../../tests/integration/pcc_native_e2e.py)
with pcc0 and a matching pcc1 separately. Run the emitted executable with
host tools and host Python unavailable and verify its linkage. Keep each
of the following results separate. For each program record L0 (CPython
reference), L1 (pcc0 compiles the required module closure and runs it), L2
(matching pcc1 compiles and runs the same input) and L3 (binary dependency,
undefined-symbol and isolated execution checks on each passing native image).
Report the closure separately from whole-distribution coverage. Executing
the application's optimizer or interpreter proves only application behavior.

| Step | Required evidence |
| --- | --- |
| Import | Execute the installed package initializer, query the actual version, and check missing metadata behavior. |
| Library | Run a nontrivial data structure through mutation, lookup and an error case. |
| IR | Create two typed constants and an addition. Check both operand identities, verify, remove dead operations, then verify the operation count again. |
| Execution | Parse, print and reparse a live function. Execute it on two inputs and compare results and diagnostics with the reference. |
| Upstream | Pin and run unchanged upstream tests for the accepted subset. Track unsupported cases separately. |

No package-specific branches, substituted library code or host execution
inside a compiled program. An import, a single emitted module, and a verified
native application are different results.

## Appendix. Text DCE acceptance

The worklist in `dce_module_text` operates on one function at a time.
Only explicitly classified result-only instructions, ordinary loads and
proven direct calls qualify. Calls require `nounwind`, `willreturn` and a
read-only or no-memory contract. Keep unknown operations, indirect calls,
operand bundles, mandatory tail calls, volatile and atomic accesses, and
exception handling instructions. A function with quoted local names stays
unchanged. Count operands from all retained lines, including terminators
and unwind PHIs. Ignore comments and quoted string contents.

Use the regular tests for exact text, an independently linked program and
the native test for byte equality between host and standalone compiled DCE. Supply
a matching runtime and follow the [resource limits](../validation-workflow.md#heavy-builds-timing-and-bootstrap).

```sh
uv run pytest -x tests/python/test_owned_dce.py tests/python/test_ir_evolution.py
uv run pytest -x tests/python/test_ir_metamorph.py::test_dce_preserves_observed_result_after_removing_long_chain
uv run pytest -x -m integration tests/python/test_owned_dce.py::test_native_dce_matches_host_bytes
```

For a runtime comparison, build the base and candidate at the same absolute
source path. The frontend embeds paths in the IR. Compare the full sets of
`.ll` and `.o` members by name and bytes, then inspect added and removed
instructions per function. A difference in the provenance digest is expected
when the compiler changes. Preserve all checks even when no member differs.
