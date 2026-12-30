# Common GC production contract suite

Python runtime semantics that the collector must keep. Run it with:

```bash
scripts/run_test_gates.py --gate gc-production-contract
```

**Asserted here:** object reachability; root safety; exception/frame survival;
container graph safety; weakref / finalizer / resurrection safety policy;
extension object lifetime; ValueBox / value-payload pointer safety; pcc-native
extension module-state roots; virtual-thread suspended-frame and scheduler-root
safety; no-libpython pcc1 behavior.

**Not asserted here:** pause times, throughput, RSS, fragmentation and the
collection schedule. The collector's own algorithm and stress suites live in
`tests/python/test_freestanding_gc_*.py` and `tests/python/test_gc_*.py`.

## A new runtime object, before merge

Every new runtime object declares its reference slots once (strong / weak /
borrowed / native-handle / value-payload-pointer / frame-local /
scheduler-root, non-traced scalar payloads, and finalizer/resurrection
behavior), consumed by the collector through one slot walk
(`freestanding_gc_cycle_slots.py`), never by a hand-coded graph walker.
