# Atomic GC phase, enable, threshold and slice-budget words

Incremental worker and mutator gates used to mix ordinary accesses to
`pcc_gc_full_phase` with a concurrently advancing cycle. The public
pause-budget setter also loaded and stored separately while returning the
previous value. This is a synchronization specification gap. The runtime
now publishes the phase and individual enable/threshold controls with
release stores and reads them with acquire loads. The budget setter
exchanges the value atomically and returns the preceding word; a negative
argument reads it unchanged. Run counters which the worker increments
atomically are now individually loaded atomically as well.

The source census and model in `extract_gc_shared_controls.py` /
`gc_shared_controls.py` cover each direct runtime reader and writer.
The initialized cycle state precedes the release publication of BUILD.
Outside the graph/world lease a phase observation is only an admission
hint: both worker and mutator paths recheck the actual current phase
under their existing exclusive protection before using the state. A
completed phase-zero publication follows cleanup, and the old worker
must have ended before another start. The checked state invariant applies
at completed exclusive transitions, not in the middle of freeing state.

`PCC_GC_THRESHOLD` stores the first threshold once, before the collector's
configuration is published. `pcc/proof/gc_setting.py` proves that it stores the
number that the digits spell, at most 2147483647, and nothing for another text.

The threshold values are individual words, not an atomic three-value
tuple; the concurrent control policy may sample different updates.
The relaxed counter loads are also individual observations, not a
coherent multi-counter snapshot. These semantics do not imply a hard
pause limit or a guarantee of callback/worker scheduling.

Evidence on original Linux x86-64: two actual runtime threads completed
200 synchronized pairs of budget exchanges and both returned values
always respected one of the two legal atomic orders. Incremental
collection, concurrent full-view untracking, worker exit, generations,
and the middle-generation tests also passed. AArch64 owned codegen
checks require acquire/release accesses and atomic exchange instructions;
this is not a claim of native ARM execution.
