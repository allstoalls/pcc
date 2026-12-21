# Investigation: process-tree guard swap-pressure false positive on high-RAM / small-swap hosts

## Status

fixed

## Problem

`scripts/run_process_tree_sample.py`'s Darwin preflight refused every guarded
stage build for a whole session with "swap is already pressured; refusing
guarded process tree", even though the host has 96 GiB physical RAM (about
52 GiB reclaimable at the time) and the capped tree peaks at ~4.7 GiB.

## Cause

The refusal fired on `swap_used*2 > swap_total and swap_free < 4 GiB`.  On a
96 GiB-RAM host macOS keeps only a small (4 GiB) dynamic swap file, which
Docker/VM background use keeps ">half used" indefinitely; macOS does not drain
it after the culprit exits.  So the tiny-swap ratio always looks "pressured"
even though the machine has tens of GiB of reclaimable physical memory and the
capped tree cannot thrash.  A 50-minute swap-watch confirmed the state never
clears on its own.

## Fix [CONFIRMED]

Waive the swap-pressure refusal when reclaimable physical memory clears
`_SWAP_PRESSURE_RECLAIMABLE_MARGIN` (2x) of the required budget
(`max_tree_rss + reserve`); the hard `reclaimable < required` floor still fails
closed on a genuinely starved host, and the swap refusal still applies when
reclaimable is low.  The preflight receipt records
`swap_pressure_waived_by_reclaimable`.  Tests:
`tests/python/test_process_tree_sample_tool.py::{test_swap_pressure_waived_when_reclaimable_ram_is_ample,
test_swap_pressure_still_refuses_when_reclaimable_is_low,
test_reclaimable_hard_floor_still_fails_closed}` (3 passed).  On the real host
the preflight now reports reclaimable 52.3 GiB vs required 16.0 GiB,
waived=True.

## Follow-up: swap left from an earlier peak [CONFIRMED]

The waiver needs reclaimable memory of twice the budget, which a 16 GiB host
cannot show. One such host kept 2.2 of 3 GiB swap from an earlier peak. The
kernel reported normal pressure and `vm_stat` counted no swap-outs, but with
7.2 GiB reclaimable every automatic Stage1 budget was refused, whether the
reserve was 4 or 8 GiB.

A nearly full swap now counts as pressure only while
`kern.memorystatus_vm_pressure_level` is above normal or `vm_stat` swap-outs
grow during a one-second window. If either signal is unavailable, the old
reading applies. The receipt records `vm_pressure_level`,
`swapouts_during_window` and `swap_pressured`. Tests in
`tests/python/test_process_tree_sample_tool.py`:
`test_swap_left_from_an_earlier_peak_is_not_pressure`,
`test_nearly_full_swap_refuses_under_pressure_or_without_signals` and
`test_swapouts_are_counted_across_the_observation_window`.

On that host the same observation now admits a 3.46 GiB Stage1 budget with a
4 GiB reserve. Bootstrap Stage1 at `28a8f8f4` with this guard and Python
passes off completed in 1,921 s with a 1.99 GB tree peak; its pcc1 passed the
smoke and parity checks. The small budget admitted one or two codegen workers,
so compilation took 1,789 s of the 1,800 s stage limit. The default 8 GiB
reserve still needs more than 8 GiB reclaimable.

## 2026-12-21. Skip unnecessary swap sampling [CONFIRMED]

At `73baf6e73` a Mac with zero swap still waited one second for a second
`vm_stat` sample. Only sample pressure and swap-outs when swap is more
than half used and has less than 4 GiB free. The receipt leaves both
optional signals unset otherwise. The memory and disk floors still apply.
`test_swap_with_headroom_needs_no_activity_window` covers zero swap and
both threshold equalities. The near-full tests above retain the refusal
checks for active pressure and missing observations.
