# Ordinary local FUNC registration cut

Source base: `267154d043c3dcd35d92dd9b5c69a07844b1d832`. This is a positive, local refinement of the before-tracking FUNC ownership cut, not an end-to-end proof of the collector.

The source projection follows the actual ordered object guards in `py_gc_track`. An allocated block is different from the image tuple symbol, and the present carrier log short-circuits the thread-admission branch. Two actual acquire reads select the flag-only representation. For the selected stable policy, tracked (2) and young (131072) are distinct one-hot bits. The exclusive RMW observation returns its **old** word; B2 supplies zero from the full numeric header, not from the seven projected semantic flags. This selects the existing consecutive count/query/log source suffix. The resulting full header is 131074; the stable carrier's local count and current chunk's used count each advance by one. The appended pointer is the newly allocated FUNC. It is a candidate, not an additional owning reference.

The input record names only the pre-operation mode, policy, count, initialized first/current log storage and free position, numeric bounds, and separation of those storage blocks from the FUNC. It does not assert the selected branch, returned value or later words. The input applies to an admitted stable carrier, with no interference during this operation and unchanged selected positive policy. It does not cover first-log allocation, full chunks, counter flush, materialized nodes, concurrency, another policy or collecting an object.

The formal entry combines this source run with the actual owning B2 cut (`after_actual_owned_cut`); a separate obligation must carry original gate-state storage and globals across the constructor prefix and supply all owning-heap frames required by the named return. Materialized census/layout, marking and sweeping are still separate. This cut introduces no changes or new tests in the native collector.

Focused commands (no native provisioning):
- `python -m pytest -o addopts= -q tests/proof/test_recheck.py::test_exported_proofs_are_accepted[ordinary_func_tracking]` (project kernel and independent certificate checker).
- `python -m pytest -o addopts= -q tests/proof/test_ordinary_func_tracking.py` (source identity, B2 inputs and two changed propositions).

## Acceptance record

The first complete proof-only attempt did not pass: the checker exhausted its stack on the closed two-mask predicate at `ordinary_func_tracking.py:65` (pytest 132.76 s). The project division definition uses repeated subtraction; the concrete tracked-bit quotient requires 65,537 steps. The revised proof derives both unchanged predicates and the same i32 bound by symbolic division uniqueness, and transports that result to the actual registered observation using the unchanged exact registered-header equality. No checker, limit, source projection, input or control was changed.

On the same Linux x86-64 boot, Python 3.15.3 and pytest 9.0.3, the revised proof-only tree `ea2e965bb73e6f674dc5f6ad95b7a599ff7ad865` (immutable base `ab8908352249bd6fb37c344ff9ab15bda4258925`) passed all seven selected nodes:
- Full existing project proof gate and independent complete certificate recheck: 1/1, pytest 66.30 s.
- Exact source, symbol-domain, original B2 argument and benign text identity controls: 4/4, pytest 0.20 s.
- Designated changed old-value proposition rejection: 1/1, pytest 56.31 s.
- Designated changed full-header proposition rejection: 1/1, pytest 56.07 s.

The original 2,400 s/16 GiB outer guard and 90 s individual changed-proposition subprocess limits were preserved. All revised runs exited zero with empty stderr. Before publication, all 34 relevant original source/arithmetical dependency identities (Git blob and SHA-256) and all five verified draft file identities were re-audited against main `36152277ae7a3a76df30d86d286e22cbd135ed63` (tree `18f6b16f677e97f255beb6d8893efe9b4214414b`); the intervening changes were four disjoint Windows-stdlib and C++/Windows test files. Only this evidence document is updated after testing; the extractor, generated source, checked proof and original controls remain byte-identical.

No new native/runtime test was executed for this cut. It proves the selected ordinary stable-carrier registration and its exact full header, local count and candidate-log result after the prior actual lexical cut. It does not prove the full constructor named return and its owning-heap frames (C2), materialized census, markability, marking, sweeping or whole GC.
