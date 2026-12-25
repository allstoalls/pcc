# Ordinary FUNC allocation with a full initialized numeric header

## Formal scope

The existing ordinary successful FUNC allocation source proof models the
object header's **semantic projected flags**. The existing projected
`disabled()` word is not an assertion about all physical flag bits.
This separate proof establishes the actual selected source allocation in
a full numeric view of its one initialized flag word, retains the exact
previous allocation proof, and derives a relation between the two
actual named allocation results. Production GC and the proof engine are
unchanged.

- `extract_full_func_header_alloc` reruns and compares the existing
  actual projected allocator source generator exactly. It locks the
  ordinary constructor's actual literal zero flag argument, unique
  `stored_flags: int = flags` value flow, actual full signed i32 header
  store and previous source symbol map. The ordinary numeric view
  translates that selected argument/store as a numeric count cell
  containing the full word; nothing else in the source run is changed.
  A structural AST comparison maps the numeric argument and the two
  generated occurrences of the single actual header store back to the
  previous semantic representation and recovers its exact prior
  allocator definition. This is a source-generation correspondence
  check, not an assumed successful allocation.
- `full_allocates` retains all eleven original binder arguments (the same
  four state/host/world arguments and seven explicit successful allocation
  premises) and derives the entire selected numeric source result
  `Done(full_headed(n), At(n.next,0))`. Its actual preallocation gate,
  fresh successful physical cell/payload-preserving publication, stable
  no-log/configuration and retirement premises are those of the previous
  ordinary allocation theorem. `full_initialized_word` derives the
  complete selected numeric flag word zero from this exact named source
  poststate. The selected literal's signed i32 range is proved.
- `project_header` uses the genuine object-header semantic mappings,
  **not** the physical word's low seven bits:

  | Actual object-header mask | Existing projected field |
  | --- | --- |
  | `PY_FLAG_IMMORTAL = 1` | b0 |
  | `PY_FLAG_GC_TRACKED = 2` | b1 |
  | `PY_FLAG_GC_DEALLOCATING = 524288` | b2 |

  The existing allocator header projection uses false for the remaining
  fields. The actual masks are positive single bits, and the checked
  `projection_zero` establishes the semantic projected disabled value
  from the selected actual numerical zero. No inference of full zero
  solely from the old projected flags is made. Other source flags and
  word values are not generally proved here.
- `actual_full_allocation_pair` retains the already proved complete
  previous projected allocation result as well as the exact complete new
  numeric allocation result, under the same premises. Its explicit
  `HeaderPair` relates the two actual named memories: the full numeric
  selected word, its semantic projected counterpart, exact per-word
  equality off that distinguished location, global words and allocation
  frontier. It is a checked representation relation, **not** equality
  between the entire different memory representations. Neither exact
  source execution equality is substituted with pointwise observations
  or assumed function extensionality.

The new source view is an independently checked model of the selected
actual source operation, not a general arbitrary signed i32 word,
physical allocator concurrency or runtime validation claim.

## Verification

Linux x86-64, Python 3.15.3, pytest 9.0.3. The initial successful
verification used the 42 audited runtime, source, proof, codegen-binding
and fixture files at `92995f3fc1673a7529e2ccfe19bd327cd4ff2250`.
The same proof and test bytes were rechecked against the exact selected
source scope at `f4181279e3daaeb95c287727ce23624c960cd14d`.

The intervening commits through `a372e18ff944cec42f6cfa88a4b0df5616730be9`
changed 90 disjoint paths. The next five commits changed 31 paths,
including one of the 42 originally audited source binding files.
The selected ordinary source operations and their conservative 24-method
local binding dependency closure retained exact normalized ASTs. The
previous fixed-owner extractor's selected tag-predicate source also
remained exact. Nevertheless, a fresh scoped verification used the
complete upstream replacement bytes for both changed binding/source
files and the current pytest report support, identified by their exact
Git blob IDs. The audited source, proof/dependency and fixture identities
were recorded before execution and all 107 scoped file hashes were
rechecked unchanged afterwards. This is a selected source scope, not a
claim of a full repository build or backend equivalence. The selected
physical allocation and publication premises remain explicit.

| Exact upstream replacement | Git blob |
| --- | --- |
| `pcc/frontends/python/codegen/unsafe_lowering.py` | `e09756d5582c4cb2e003524253615f47f5a26580` |
| `pcc/runtime/py/py_capi_type_runtime.py` | `0b8985e79ab386281a451e1d4450eb0eb864e161` |
| `scripts/pytest_live_report.py` | `e8ac3d0c8aa657c927bdc5f94b24c6840b85febb` |

| Source | SHA-256 |
| --- | --- |
| Previous complete generated projected allocator | `926b2fb9aa4e10376728e44d823605ccbcb500885b5d68c30b6deb95b5b17414` |
| Existing actual allocator source extractor | `be88eeea5c017a4bdc04cc263da15f4646ee05237f587b50d6f06917cdea591f` |
| Existing semantic header map source | `853c13d69cf1b78be99b502a65fe42028230ce2f3c1157e144fd6ebe1bef3365` |
| New generated actual selected full numeric source | `fe7d483c6f283bcc706b8e6a57397c37b10418aeedd6ed51002abc715554138f` |
| Checked new full numeric allocator and pair proof | `fe09217aa991412ccbbdfc04bb5895ce25a0aef28883c36cbb90a2ca308ed1ff` |

Complete actual normalized allocator and constructor AST fingerprints
and unchanged source symbol identities are present in the generated
numeric source.

| Check | Result |
| --- | --- |
| Actual numeric source and exact previous-source AST correspondence | Exact |
| Original allocation binder identity and semantic map | Exact, all 11 binder arguments retained |
| Default project and complete independent generic proof gate | 1/1 passed |
| Source and formal controls | 9/9 passed |
| Exact designated false theorem rejections | 4/4 (wrong semantic projection, substituting projected memory for numeric source result, wrong initialized full value, changed unrelated modeled word) |
| Semantics-preserving source syntax refusals | 2/2 |

The original generic test checks equality of the actual independently
accepted declaration count and complete family/function signature sets
with the project-kernel signature; it checks the entire certificate
stream, not only new declarations. It does not print the numeric
declaration count or persist the certificate bytes. No numeric
declaration count or exported certificate digest is claimed.

The current complete original generic test passed in 35.94 s; its
process-tree guard completed normally, status COMPLETE, return code 0,
elapsed 38.259 s and peak tree RSS 296,087,552 B. The nine controls passed
in 120.59 s; their guard completed normally, status COMPLETE, return code
0, elapsed 121.188 s and peak tree RSS 160,219,136 B. Both had empty
stderr. The existing ordinary 2,400 s / 16 GiB outer bounds and 90 s
individual formal rejection subprocess bounds remained unchanged.

The initial check rejected division by a mask not explicitly proven
nonzero in the pure helper. The original successful proof revision adds
only a totality guard for the zero-mask case; all selected actual masks
are validated positive. The subsequent scoped rerun used the exact same
verified theorem, proof, generated source and tests, with no production
source or engine modification, no change to the original premises and
no relaxed guard. These are correctness receipts, not performance
comparisons.

Repository entrypoints:

- `tests/proof/test_recheck.py::test_exported_proofs_are_accepted[full_func_header_alloc]`
- `tests/proof/test_full_func_header_alloc.py`

No new native execution is claimed for this proof-only tranche. Scope
is exact selected source arithmetic and modeled allocation/header
initialization, not inspection of physical object words during native
execution. Prior public ordinary constructor behavior evidence is
separate.

## Remaining GC proof

The full numeric header must next be carried through the actual selected
constructor initialization and retaining capture sequence to the actual
lexical reached state, deriving preservation of the full value rather
than assuming it there. The selected actual full-header atomic and
newly-tracked branch need their genuine full-word old/new result and
semantic projection correspondence, including the actual young bit
outside the existing header fields. Only after that source transition
can the already checked ordinary count/log suffix be instantiated from
the actual named post-header state and the complete lexical preserving
tracking action established. The materialized census/index, whole
root/compiler/virtual-thread correspondence, marking/disposition/sweep,
other ordinary branches, resource failures and concurrency remain
separate obligations. The earlier concrete specialized literal
whole-memory corollary is separately required. This is not a complete
end-to-end GC proof.
