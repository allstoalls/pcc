# Ordinary FUNC full-header lexical prefix (B1)

This is a checked source-refinement milestone before tracking, not a whole-collector proof. It composes the existing ordinary full numeric allocation proof with the previously extracted supplied-capture lexical prefix. The source substitution is exactly the named verified full-header allocator, while the existing neutral 27-argument binder and other lexical operations are retained. The paired reached-state result preserves the relation between the full initialized numeric header and its semantic projection through the selected initialization and retaining writes; the initial full-word result is derived from the checked allocation rather than assumed. It does not assert global heap extensionality or a complete ownership/tracking transition.

## Acceptance

- Original base: `77ed9ba78d6d45828023835d4caae582f89c04dd` (Linux x86-64, locked CPython 3.15.3 and pytest 9.0.3). All 54 audited prior source/proof files and all five new proof/test file hashes matched the verified draft.
- `tests/proof/test_recheck.py::test_exported_proofs_are_accepted[full_func_lexical_prefix]`: project checker and independent certificate recheck passed, 1/1 (pytest 60.76 s; guarded elapsed 64.460 s).
- `tests/proof/test_full_func_lexical_prefix.py`: 5/5 source/binder/identity checks passed (pytest 1.21 s); all 4/4 benign false-theorem controls rejected by the unchanged project checker, in separate serial runs (50.83, 53.76, 51.24, 48.39 s). No runtime variants were executed for these formal controls. All ten selected acceptance nodes are accounted for, with the positive generic gate separate from the nine focused controls.
- Existing current-base ordinary native public count/callback witness is `77ed9ba`; this is corroborating ordinary behavior, not a native attestation of the internal representation or complete collector. No production GC or proof engine change was made here.

## Remaining obligations

Connect the checked lexical cut to the existing local ownership and caller-root proofs, then to actual tracking registration, count and young-log behavior, materialized census, marking, disposal and sweeping. Full-path, concurrent, finalization, platform/compiler and other supported-path obligations still remain. Issue #231 remains open; this milestone does not close it.
