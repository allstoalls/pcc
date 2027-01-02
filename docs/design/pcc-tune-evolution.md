# Learning an optimizer policy

[Issue 408](https://github.com/allstoalls/pcc/issues/408) tests whether
an optimizer can improve its decisions and transfer the improvement to
new programs. The scope is the straight-line wrapping integer domain of
[PCC's checked expression optimizer](pcc-ir-optimization.md#checked-equality-saturation).
The ordinary compiler remains the incumbent. This experiment does not
install a compiler or modify any production default.

## Protocol fixed before drawing the programs

Use 96 Python functions per cohort, four positional `pcc.i64` inputs and
one arithmetic return per function. A uses serial sums of signed monomials.
B uses independently generated balanced expressions with different degree
bounds and occasional products of affine terms. Generation checks only
structural uniqueness and the proof budget. It cannot inspect costs.
The selector knows the task domain and the generator design. It never sees
B's seed, inputs or results. These are synthetic programs. Results here do
not establish transfer to Python packages, unannotated object operations or
unseen application domains.

1. Run the trusted CPython expression and project the same source through
   PCC's parser, type inference and structured IR. Compare modulo 2^64 for
   256 input tuples and four signed boundary cases. Check the entire original
   and each selected replacement with the independent polynomial certificate.
2. Compare three optimizers. Stock is the existing e-graph. Fixed and
   learned each start from that result, have the same recursive Horner
   factorization, common-subexpression reuse, 12 partitions per traversal
   and strict cost checks. In v1 fixed chooses the variable dividing the
   most terms in a single traversal.
   Learned synthesizes arithmetic programs over eight local features. Both
   keep stock on a tie or loss. Compiler search cost is separate from the
   generated program's cost. Record visited partitions, scored alternatives
   and the arithmetic cost of evaluating a learned policy.
3. Fork the first decision of each train case, simulate other choices under
   the current policy and retain the competing costs. Rank new scoring
   expressions using observed regret. Compare up to eight on the original
   IR per round, for at most six rounds. Only a strict aggregate cost
   improvement advances. Each winner optimizes the next scoring programs
   under the same checker. This recursive step operates on the optimizer's
   decision code. A full compiler bootstrap is a separate acceptance.
4. Save the learning history, emitted rank function and frozen digest.
   Open a single evaluation slot before drawing B. Reject overlaps by
   commutative syntax shape and by normalized polynomials under all
   argument permutations. Retain all B losses. A changed strategy needs
   a new experiment and new inputs. Replay checks even losing trials.
5. Measure on Darwin arm64 with the self backend. The programs are arm64
   Mach-O images, so the experiment does not run on Linux and its result
   says nothing about the x86-64 backend. Emit independent stock
   and fixed controls, require byte identity, then execute all five arms
   in rotating and reversed order. Each function checks its own sum. The
   native scoring function must agree with the host on every distinct
   observed feature vector. Use 32,768 iterations per program at n and
   scale by 4 and 16. Discard one warmup and collect five pairs at each size.
   Primary metric is retired instructions per batch at 16n. Require wins
   against both controls on both cohorts, above the worst control noise,
   at least four of five pairs, and no resolved losses at any scale. Report
   other gains separately if this fails. The result is an instruction
   count, without a claim about elapsed time. A run started after
   January 2, 2027 also needs every one of these gains to reach
   [1%](../performance-workflow.md#decide-whether-an-idea-is-worth-an-experiment).

### Second experiment, after the first transfer failure

Use two fresh cohorts of 96 with exactly the same distribution shift,
proof obligations, search rounds, execution sizes and acceptance criteria.
Do not initialize the learner with a previous winner or reuse a previous
program. Report the comparison across all four sets of identities.

* For each four-input kernel, compile the loop with PCC's Darwin arm64
  emitter. Count instructions along a single hot iteration including the
  taken backedge. Reject unexpected control flow. The comparison after the
  loop is outside this count. The selector receives no oracle answers.
  The IR size and weighted cost must still improve over stock. Score the
  eight-input decision code itself with the existing IR cost model.
* Give both planners the same two traversals from one immutable snapshot.
  The common traversal ranks factors by use count. On the second traversal
  fixed ranks by total remaining degree in the divisible terms. Learned
  starts from that same rule. Keep the first traversal on ties. These
  baselines prefer the positive sign on ties. Both planners can use
  either sign where a remainder exists, since `R + xG = R - x(-G)`.
  Record factor i as i for positive and ~i for negative.
* Include both signs in the training forks. Rank by the resulting loop
  lengths and retest each proposal across the complete training cohort.
  This is static feedback. Only the sealed native counts establish a gain.
  The two traversals and trial compilations cost extra optimization work.
  No compilation time improvement is assumed.

## Reproduction

The [first recipe](../../benchmarks/results/tune-408-estimated/recipe.json)
and [counts](../../benchmarks/results/tune-408-estimated/counts.json) belong
to 2eac43cc9f. The first experiment failed its transfer criterion. At 16n
the learned policy reduced instructions by 8.62% against stock on both
cohorts. Against fixed it saved 1.21% in training and only 0.015% on the
holdout with 0.146% control noise and three wins. A 1.49% improvement in
estimated holdout cost did not establish an instruction win. The result
includes all five holdout cases with a worse estimate than fixed.

The [second recipe](../../benchmarks/results/tune-408-emitted/recipe.json)
and [counts](../../benchmarks/results/tune-408-emitted/counts.json) belong to
7702c8d465. The [portable policy](../../benchmarks/results/tune-408-emitted/rank.py)
is the result of 31 proposals. The initial 2,991 hot instructions fell to
2,935, 2,917 and 2,913. No strict improvement occurred in the fourth round.
The selected expression is `degree - negative - linear + overlap`. It rewards
longer residual products and reuse of terms in the remainder. It penalizes
negative coefficients in the signed group and constant residuals. The native
rank function agreed on 1,343 distinct feature vectors from the two cohorts.

| 16n, median retired instructions saved | Against stock | Against fixed | Worst fixed control noise |
| --- | ---: | ---: | ---: |
| Training | 11.22% | 2.58% | 0.162% |
| Holdout | 12.15% | 2.22% | 0.081% |

All 12 paired comparisons over three sizes passed with five wins apiece.
Against fixed, holdout loop lengths improved on 34 functions, tied on 58
and grew by one instruction on programs 010, 058, 060 and 089. None exceeded
stock. The batch medians do not imply a win on each function. Across both
experiments all 384 shapes and all 384 normalized polynomials were distinct.
The learned policy is retained for offline use. Default compilation is
unchanged. This result does not qualify a wall-time improvement.

Run from the recorded checkout. The new directory must not exist. Save the
printed seal outside the campaign before starting the judge. The coordinator
runs the native measurement under the normal process-tree guard and lock.
No archive or model service is needed.

```sh
uv run --frozen python -m scripts.pcc_tune evolve train "$OUT" --count 96 --rounds 6
uv run --frozen python -m scripts.pcc_tune evolve judge "$OUT" --seal "$SEAL" --count 96
uv run --frozen python -m scripts.pcc_tune evolve replay "$OUT" --seal "$SEAL"
uv run --frozen python -m scripts.pcc_tune evolve measure "$OUT" --seal "$SEAL"
uv run --frozen python -m scripts.pcc_tune evolve audit "$OUT" --seal "$SEAL"
```

For external inputs supply `--source DIRECTORY` separately to train and
judge. Each file must import pcc and define one four-argument function with
a single pure return using addition, subtraction, multiplication and integer
literals. Parameter and function names are arbitrary. Unsupported programs
are errors. The implementation evaluates only validated arithmetic.

To inspect another kernel, use `evolve apply "$OUT" --seal "$SEAL" task.py
--emit-ir result.ll`. The portable policy consists of `frozen.json` and
`rank.py`. Its target and digest are fixed. A new run can inherit the code
with `evolve train "$NEW" --parent "$OUT" --parent-seal "$SEAL"`. No test
scores are imported. For a published generated experiment, `evolve reproduce
"$NEW" --recipe "$OUT/recipe.json" --seal "$SEAL"` re-creates both source
sets and checks their results. This is a reproduction, not a new blind test.

## Start the next generation

Each measured receipt binds the compiler and the entire learning engine.
Use its recorded revision for strict replay. The two portable files can
move forward independently. Every import checks the digest, projects the
scorer and proves it against the frozen policy. The selected second policy
can be used directly in this checkout.

```sh
POLICY=benchmarks/results/tune-408-emitted
SEAL=61cbe058d983f153b3c270c3a20d6a7c2fe0c48db5622a7641d37e89343f88ea
uv run --frozen python -m scripts.pcc_tune evolve apply "$POLICY" \
  --seal "$SEAL" task.py --inspect --emit-ir result.ll
uv run --frozen python -m scripts.pcc_tune evolve train "$NEW" \
  --parent "$POLICY" --parent-seal "$SEAL" --source "$TRAINING"
```

Inspection exposes original, stock and selected IR with SSA use sites,
block exits, movable values, proof and cost. Ownership is empty only
because admission rejects everything outside pure scalar arithmetic.
The extra forks explore every legal first choice on this input. They
cannot change the selected output. Keep inspection outside a blind test.

To submit a new scoring algorithm, copy the signature of `rank.py`. Use a
single return over the eight features, with at most eight additions,
subtractions or multiplications. `train --initial-rank proposal.py` uses
the checked expression as the initial strategy instead of inheriting a
parent. The driver never executes the supplied Python module. To apply
one optimizer to another, run
`evolve refine "$POLICY" --seal "$SEAL" proposal.py --output reduced.py`.
The output is reprojected and checked against the supplied expression.
The receipt distinguishes input, stock, optimized and reprojected costs.

In the [continuation](../../benchmarks/results/tune-408-continuation/summary.json),
the second winner received the first experiment's training files only.
It explored 24 more proposals. Total loop cost fell from 2,955 to 2,951
and then 2,948. It also reduced two of the successor scoring programs
from three arithmetic operations to one and from four to two beyond the
stock optimizer. The second blind experiment itself had no such reductions.
The successor is training-only. Do not substitute it for the judged policy.
No compiler bootstrap was performed.

## Compiler overhead

After auditing a campaign, run the command below under the coordinator's
outer lock and process-tree guard. Supply the digest of the audited
`counts.json`. Each fresh process projects the same sources, verifies the
optimizer, emits the largest workload and links it. Reject any mismatch
with the measured IR, text size or executable hash. The CPython oracle,
offline learning and test execution are outside this interval. One cold
observation per arm can expose runaway compiler work. It cannot establish
a change in elapsed performance.

The [cold compiler diagnostic](../../benchmarks/results/tune-408-emitted/overhead.json)
at a3cd8454d6 reproduced all six images from the second experiment. In
milliseconds of CPU, stock, fixed and learned used 376, 1,068 and 1,132
on training and 497, 1,294 and 1,360 on holdout. Learned peak process-tree
RSS was 53.89 MiB and 54.55 MiB. On holdout the measured text sections
were 19,392, 16,980 and 16,648 bytes. The additional planning and emission
are expensive compared with stock. Reserve this path for offline use.

```sh
uv run --frozen python -m benchmarks.bench_pcc_tune_policy "$OUT" \
  --seal "$SEAL" --counts-sha "$COUNTS_SHA" --out "$PROFILE"
```
