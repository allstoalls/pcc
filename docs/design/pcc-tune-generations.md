# Ten generations of PCC Tune

[Issue 409](https://github.com/allstoalls/pcc/issues/409) extends the
[checked arithmetic experiment](pcc-tune-evolution.md). This protocol is
committed before drawing the first program. The research question is
whether the policy held after generation ten beats the policy held after
generation one. Both are outcomes of learning. Neither endpoint can be
chosen after inspecting the results.

## Protocol

1. Reserve the shape and normalized polynomial fingerprints of all 384
   earlier experimental inputs. Use independent 128-bit random seeds.
   Each generation gets 96 serial training programs, then 96 balanced
   holdout programs. The endpoint gets 128 further balanced programs.
   Compare both fingerprints against every earlier input, including other
   rounds and the other half of the current round. Only fingerprints are
   shared for exclusion. Missed gains, outputs and blind scores never
   enter the next training set.
2. Start from the fixed degree ranking. Each round runs one generation
   of the bounded learner, with up to eight distinct challenger programs.
   Both sides use the same two traversals and signed actions. The previous
   winner also optimizes the new ranking code. On a matching complete
   trace it is sufficient to update the option scores. Any differing
   decision requires rebuilding the candidate and verifying its result.
   Record the number of skipped traversals. A fresh comparison reruns the
   two selected policies, including the full arithmetic checks.
3. Select the lowest training cost among the challengers, breaking ties
   by proposal order. A plateau can still be observed in shadow mode but
   cannot advance. Seal the full search digest, parent chain, exact rank
   functions and policy trees before opening the blind seed. Verify each
   scorer against its tree, check the polynomial certificates and compare
   with CPython on 256 input tuples and four boundary inputs per source.
   Compile and run both rank functions over all observed feature vectors.
4. Count the emitted Darwin arm64 programs at 65,536 iterations per
   function, 4 times and 16 times that size. Independently emit and link
   the parent control and require byte identity. Each executable checks
   every function's own sum. Discard one warmup, then rotate and reverse
   three arms over five pairs. Retain all counts, diagnostic elapsed
   observations and resident sizes. Profile compilation separately in
   two cold processes, sample peak tree RSS and require a match to the
   exact largest images. Alternate compiler launch order by generation.
5. Require strict improvement on both the training and blind emitted loop
   totals, a resolved instruction win at 16n (at least four of five and
   above worst control noise), no resolved instruction loss at any size,
   and no increase in text bytes at any size. A single cold observation
   is a guard against excessive compiler cost. Veto CPU above 130% or
   sampled tree RSS above 120% of the opponent. These budgets are
   experimental limits. They do not establish improvements in compiler
   performance. On rejection retain the incumbent exactly, recording all
   reasons. Ten generations do not imply ten promotions.
6. Freeze the two endpoints and draw a separate final sample. Apply the
   same instruction and cost gates without changing either policy.
   Identical images are a tie. Keep a loss or an inconclusive comparison.
   The count driver records real durations for diagnostics. Timing
   qualification is a separate invocation of the standard expression
   trial, including quiet admission, independent controls, load rejection,
   early stops and replay. Report the 10% Python feature threshold
   separately. Never infer elapsed gains from instruction counts.

## Smallest gain

The recorded run accepted any resolved saving. Its endpoint passed with 0.0529%
fewer instructions. A campaign started after January 2, 2027 promotes a
challenger, and passes an endpoint, only when the 16n count falls by at least
[1%](../performance-workflow.md#decide-whether-an-idea-is-worth-an-experiment).
Of its four promotions only the first reaches that.

Each round also records `headroom_pct`, what the cheapest known plan of every
training program would save together. No ranking among those tried can save more.
Below 1% the campaign writes `stopped.json` and opens no blind input. Recomputed
for the recorded run the headroom lies between 2.33% and 3.44%, so this would not
have stopped it. The missing part is a ranking that finds more of those savings.

## Execution

Use the pinned CPython 3.15.3 and the recorded source revision. Run under
the coordinator's process-tree guard with `--no-performance-lock`. The
commands take the shared lock themselves. Keep outputs outside the tree.
Use fresh paths. No archive or bootstrap is necessary.

```sh
uv run --frozen --python 3.15.3 python -m scripts.pcc_tune evolve generations "$RUN"
uv run --frozen --python 3.15.3 python -m scripts.pcc_tune evolve generations "$COPY" \
  --replay "$RUN/report.json" --seal "$SEAL"
uv run --frozen --python 3.15.3 python -m scripts.pcc_tune evolve time-final "$RUN" \
  --seal "$SEAL" --output "$TIMING"
```

Record the printed report seal outside the run. Reconstruction regenerates
the sources from the sealed seeds, redoes training, checks the search and
blind digests and rebuilds the rank functions and executable images. It
recomputes all vetoes from the archived observations. It does not collect
new measurements. Neither a replay nor a second timing of the same
endpoint is another blind test. The ordinary compiler defaults remain
unchanged.

## Recorded run

The [ten rounds and endpoint comparison](../../benchmarks/results/tune-409/README.md)
include both portable scoring programs, the sealed evidence and the status
of the separate elapsed-time qualification.
