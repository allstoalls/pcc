# Ordinary FUNC initialization and supplied-capture ownership

## Formal scope

The source extracts the real selected successful allocation and ordinary
supplied-capture initialization through the retaining store. It stops
before the self/temporary capture branches, tracking and constructor return.

The new proof modules keep the finite ordered write plan neutral (a list
of pointer words with an equality to the actual generated source plan).
Theorems preserve the explicit stable configuration, successful allocator,
fresh cell, valid distinct mortal tuple, signed count bound, existing
sound heap and caller-ownership premises:

| Proof module | Obligation |
| --- | --- |
| `func_capture_prefix_model` | A reached initialization and retaining store, exact execution and whole-memory model equality; individual word and ownership-role observations. |
| `func_capture_neutral_adapter` | The allocator's actual successful result, the exact generated plan, and the actual source bind through initialization and retaining store agree with the neutral model. |
| `func_capture_reached_source` | Construct the named reached state from original source premises, not a post-state assumption. Derive actual five owning-role locations and values, function header count/tag/flags and tuple header count, exact whole-memory equality and complete fixed visitor geometry. |
| `func_capture_reached_ownership` | The actual retain/store agrees with the local Allocate then HeapLink model; the original caller retains ownership of its tuple, the new function has one owner and count one, the tuple count increases by one, the declared local edge and model Sound are preserved. |

The proofs do not assume a caller-supplied final Memory or observations of
it, or treat field-wise equality as whole Memory equality. The existing
`func_capture` retaining-store proof is imported and independently checked
with the new full leaf; complete original declaration-group coverage remains
required. No proof checker or production runtime changes are involved.

## Verification entrypoints

- `tests/proof/test_func_capture_reached.py`: exact selected current source
  projections, premise audit, harmless AST-only source-order refusal and
  benign false logical plan, role, header, count and owner controls. No
  mutated runtime is compiled or executed.
- `tests/proof/test_recheck.py::test_exported_proofs_are_accepted[func_capture_reached_ownership]`:
  the existing project checker, Writer and unchanged independent verifier,
  with the exact complete accepted signature covered by its existing
  standalone whole-group partition helper. It includes the prior capture
  proof and all four new source modules.
- `tests/python/test_gc_func_capture_ownership_native.py::test_actual_ordinary_supplied_capture_owner`:
  ordinary public constructor and callback, live owned tuple and function,
  public refcount observation and normal release. Source-matched owned
  artifacts are mandatory. The actual returned function's callback and
  ordinary release supplement the formal prefix proof; they do not prove
  the later constructor stages or collector.

## Explicitly open

The stronger concrete literal standalone corollary linking the actual
source allocation/prefix bind to the expanded concrete model is still a
separate formal acceptance obligation. The neutral exact equality and
pointwise observations above do not replace its own checked source-bound
proof gate.

Also open are actual constructor tracking and completed return, mapping
live owner tokens and tracked candidates into the complete root registry
and collector census, generation/young-log/TLS and virtual-thread root
coverage, full mark/disposition/sweep and terminal release, resource and
failure paths, and concurrency. The named source state is a prefix state;
a fresh untracked FUNC is not asserted immediately markable. These scoped
theorems and valid ordinary native observations are not a complete
end-to-end GC proof.
