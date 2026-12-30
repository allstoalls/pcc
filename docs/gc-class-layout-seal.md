# Freeze native instance geometry before allocation or class adoption

The existing collector and terminal instance disposer use the **current**
class's instance-size metadata to determine the number of physical owning
fields. The older class payload-reservation helper could grow that size
after an instance allocation. In particular, private weakref proxy classes
reserve their extra payload only after ordinary class creation. The fact
that a class body has not returned is not a sufficient GC visibility
condition: a tracked class can already appear in `gc.get_objects()`.

The runtime now serializes the cold first layout seal and payload
reservation through the existing graph lease. The seal is a private bit in
the class store-hooks word, independent of the inherited hook, weakref,
pattern or cached instance-check roles. The first ordinary instance
allocation seals **before reading the size**, and later allocations take
only an acquire read of the seal, not an unconditional graph acquisition.
A successful reserve of a missing payload must precede the seal; an
already allocated or adopted layout with no room refuses growth without
writing the metadata. An already present payload remains admissible
even after the seal. The reservation also refuses an extent outside the
signed metadata word.

Before checking equal physical geometry on `__class__` replacement, the
new owner is sealed. Thus a successful replacement preserves the number
of fields in the actual backing allocation, including subsequent
reserve attempts on either class. The equality check still rejects
incompatible declared fields, size, reserved owner, and slot flags.
The allocation tag is captured once atomically and used for both
allocation and its header; valueclass tag publication uses a release
store. It does not change the physical layout.

Builtin subclass marker calls propagate an unexpected reserve refusal;
the compiler checks the error at the marker calls. Weakref proxy
initialization completes both required payload reservations before either
class is installed in the private registry, and its reader uses an
acquire load. No class object or instance is enlarged after a seal,
nor is another field allocated for every class.

## Proof boundary

The source extractor checks the actual constructors, reserve and seal,
`__class__` check, marker and proxy registration, instance visitor and
ordinary terminal disposer, as well as the direct named geometry-store
roster and actual graph lease. The certificate composes the ordinary
class/instance slot role proof with a model of the completed graph-locked
reserve/seal transitions. After a successful seal, arbitrary later
reserve or seal operations preserve both the metadata size and the
exact bounded visitor count. Reclassification with equal field count
and extent has equal visitor count even after arbitrary later attempts
against either class. The rejected-growth branch changes neither the
shape nor its terminal owner count.

This applies to valid constructed ordinary PCC classes and extents fitting
the signed metadata word, with the platform's graph-lock and
acquire/release contract. It is not a hardware memory-model proof,
nor a claim about writes through arbitrary raw aliases or malformed
extensions. Mutable field values and their owner/stripe synchronization
are independent of their geometry: some runtime payload publication
paths still require a separate complete writer audit. Full GC proof
remains open. The change establishes no speedup or hard pause bound.

## Validation

The before/after regression was first built from
`df16733d91f4c86bcbe87aa37a4bc464cc9639f8` on Linux x86-64 with
threads and atomic counts enabled. Old runtime SHA-256
`e593c41a758f6686e29f049f29995eaf05024c0183a51db9fde00b67342158a2`;
candidate SHA-256
`9ed6c1ec54b64f930f23a28af4e84883b3074428e68f2018abbf5c9fbc893007`.
The actual old fixture observed the class metadata expanding from 32
to 40 bytes after instance allocation and exited immediately without
visiting or releasing the mismatched backing. The repair rejects the
growth and leaves the size unchanged. It admits reservation before
allocation and idempotent reservation afterward, and seals the target
of a successful class adoption. Four native runs executed 160
allocation/reservation interleavings and checked the actual bounded
visitor slot count. The class-slot/terminal ownership witness and two
native pcc0 class-reassignment regressions also passed.

The proof kernel checked 470 declarations and the independent checker
497; certificate SHA-256
`f4eb1681988cca71d5fab988b30a2c59485a2911635b63f9988c50d2a3a995f7`.
Sixteen proof/source regression cases passed, including rejecting
mutation controls; the actual source-body model covers 512 initial
shape/action scenarios and 3,072 completed transitions.

The collaborator's new parent
`2b2cd7d47df3bba845bd7a621aa4099f1edb2f29` changes runtime and
compiler method-call/unpack paths without modifying the geometry
functions. The identical patch applied without conflicts and eight
source-bound regressions passed again. The final runtime is rebuilt
against that parent before publication.

On the original candidate archive, the combined native
layout/scan-admission/descriptor/builtin-subclass suite passed all eight
tests; the two proxy runtime tests also passed. On the collaborator
parent the independent certificate was exported and rechecked again:
497 declarations, byte-identical certificate SHA-256.

The final source-current threaded/atomic Linux runtime archive SHA-256
is `5d5a77862c5767a8bfd693aab1c06fe621793677ba51315a226a746bfe7b0d53`.
All 16 current proof/source regressions passed. The current native
layout fixture again passed all three repetitions and one additional
direct run (160 successful reservation/allocation interleavings),
including the late-growth rejection and class-adoption case. The
current fixture executable SHA-256 is
`dfb43bb4d28037ce22066725bc29e45823b320ed182be9c0aba3d4c45a01da15`.

On the final rebased runtime, all eight layout/scan/descriptor and
builtin-subclass regressions, both proxy regressions, and all three
selected native slot-role and pcc0 class-reassignment integration
regressions passed (13 native tests). The pcc1 variants were not run.
No hosted CI was started.
