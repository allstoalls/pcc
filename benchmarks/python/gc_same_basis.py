"""One program for both sides: lists that all live, by generation.

Prints one JSON line: seconds with automatic collection on and off, and for each
generation what gc.get_stats() has (collections, collected, candidates, duration).
An argument gives the number of lists, five million without one.

Run under CPython 3.15.3 on 2027-01-01 (docs/gc-incremental-cost-proof.md,
section 7). Not yet compiled and run by pcc: the comparison needs both on one
host, and the time with collection off says how much of a difference is the
collector and how much is allocation.
"""
import gc
import json
import sys
import time

COUNT = int(sys.argv[1]) if len(sys.argv) > 1 else 5_000_000


def grow(count):
    kept = []
    for i in range(count):
        kept.append([i])
    return len(kept)


def measured(count):
    gc.collect()
    before = gc.get_stats()
    start = time.perf_counter()
    made = grow(count)
    seconds = time.perf_counter() - start
    after = gc.get_stats()
    generations = []
    for first, last in zip(before, after):
        row = {}
        for key in ("collections", "collected", "candidates", "duration"):
            if key in last:
                row[key] = last[key] - first[key]
        generations.append(row)
    return made, seconds, generations


made, on, generations = measured(COUNT)
gc.collect()
gc.disable()
start = time.perf_counter()
grow(COUNT)
off = time.perf_counter() - start
gc.enable()
print(json.dumps({
    "implementation": sys.implementation.name, "version": sys.version.split()[0], "objects": made,
    "thresholds": gc.get_threshold(), "seconds_on": round(on, 3), "seconds_off": round(off, 3),
    "generations": generations,
}))
