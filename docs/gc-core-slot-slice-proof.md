# Core GC slot traversal and budget accounting

The actual whole-object entry delegates to the same bounded visitor with
cursor zero and the largest signed 64-bit limit. The proof binds that
wrapper, the complete production slice dispatch and the relevant ABI
constants. The model covers the stable-layout ordinal mapping of list,
tuple, dict, set, virtual-channel core/endpoint, instance class/fields,
and weak-reference target/callback. It distinguishes role 1 counted
owned fields, role 2 class ownership and role 3 borrowed/weak metadata.

For an admitted layout and nonnegative cursor/limit:

* every examined position is counted even when it produces no visited
  slot (missing list storage, absent dict key, empty or dummy set entry);
* the number examined is at most the limit and never passes the current
  layout end;
* an adequate budget visits the full ordinal interval; any split of
  that interval concatenates to exactly the same stable-layout trace;
* dict ordinals 2i and 2i+1 visit value then key of live entry i,
  preserving the clearing order; instance class and field roles, and
  weak target versus callback roles, are distinguished explicitly.

These results model the collector's exact stopped-world traversal.
Across incremental stops the graph can change and the same ordinal may
refer to a different current element: the concurrent pass is an
approximation and the fresh exact verdict still decides reclamation.
The proof does not establish ownership completeness for all other
builtin shapes, arbitrary finalizer mutation during a visitor, native
extension tp_traverse implementations, or the entire heap-layout
refinement. Existing fixed/descriptor proofs cover other named cuts,
not an unconditional end-to-end certificate.

Linux runtime archive SHA-256
`9fdc0ba20ea2f755460da391bdb0cda9e35515dac20eedaa464e0b5f9c8a9793`.
The kernel checked 358 declarations; independent recheck 363.
A separate seven-case proof/negative-control suite passed. The real
owned-runtime visitor on the existing independent layout fixture
matched whole and sliced roles/addresses for every tested bound.
A new live-container witness compared the whole visits to successive
slices of budgets 1, 2 and 3, including actual dict deletion and set
tombstones. The exact collection reclaimed just the deleted dict
value's cycle, preserved three currently owned cycles, and reclaimed
those three exactly after the owning containers were released.
