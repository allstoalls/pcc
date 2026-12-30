# Selected numeric subclass constructor root ownership

This closes the local root-handoff argument for the existing checked
one-argument numeric constructor path, not concurrent class selection.
The seven-slot direct call frame is registered before the callable root is
stored. The caller's positional source remains owned. The selected method
is retained before entry; an owned result is stored into the registered
result slot and published before releasing that method or classifying the
result. The actual result stays rooted through initializer lookup and
entry; an owned initializer return gets its own root. Success transfers the
result owner to the empty caller output before clearing temporaries. Error
paths save the pending exception in the frame before dropping a partially
constructed result or initializer return, then restore it before leaving.
A binder decline is before program entry and consumes no caller owner.

The source projection binds the slots, frame map, selected call functions,
root publish/move and exception swap. Its event proof composes with the
existing call-equivalence and root-transfer proofs. It assumes a live
caller source, a valid selected method until it is retained, and the usual
native callee/result-owner and GC root primitive contracts. In particular,
selection through borrowed mutable class-method tables has a separate
concurrent lookup/retain obligation. This proof does not certify it.

## Native check on Linux x86-64

The existing runtime from `0a19b52217d19234a6417c679bd25d14a1a39138` was
used unchanged. With automatic collection disabled, explicitly invoke
`gc.collect()` during integer and float conversion, `__new__`, after creation
of the result, and `__init__`. The test requires a new unrelated cycle's
finalizer to run once at every stop, anchors to stay live, exactly one
constructor/initializer call, and an initializer exception to release its
otherwise unreachable cyclic payload. The pcc0-produced self-backend
executable matched the CPython oracle. The exact executable IR dump shows
one checked vector call and no generic slot call/owned-argument tuple
packing in each of the three constructor transport wrappers. The inner
super calls also contain checked vector calls. This is executable route
and output evidence, not an assertion that every runtime guard hit.

- Combined root-handoff, existing allocator-trace and root-transfer proof:
  701 project kernel declarations, 708 independently rechecked.
- Source mutation and actual runtime entry host model: 16 tests passed.
- Native pcc0: passed; pcc1 was not selected or assessed in this run.
- Source SHA-256: `47bda50c1ed39c2e5c6f2213dd980c921a38c641b2478c042538d8aa4bb1d09d`
- Runtime archive: `0f9c8b003e4bfbbe80c614f67b89d721b0afa92a92c53bdd2bc2166e040df648`
- Executable: `02b1df293334f46b497205d5145a8ed28de9d3a0722b7d87823e0c8ae4a15939`
- Observed executable input module: `564678ecad55df420b21bcbe3dc2e968a2719aa7289f15ba21ac3baf21d72520`

Follow-up: [numeric initializer lookup after allocator thread start](gc-numeric-initializer-lease.md)
closes the selected numeric post-allocator borrow-to-own lifetime boundary.
It does not imply all method-table readers are synchronized.
