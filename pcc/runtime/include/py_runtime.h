/* pcc/runtime/include/py_runtime.h */
#ifndef PY_RUNTIME_H
#define PY_RUNTIME_H

#include <stdint.h>
#include <stddef.h>

/* Opaque PyObject; concrete definition lives in py_obj.c */
typedef struct PyObject PyObject;
typedef struct PyClassObject PyClassObject;
typedef struct PccGcSchedulerQueue PccGcSchedulerQueue;

/* Type tag values — used in PyObject header and tagged int */
enum {
    PY_TYPE_NONE    = 0,
    PY_TYPE_BOOL    = 1,
    PY_TYPE_INT     = 2,    /* bignum; non-tagged form */
    PY_TYPE_FLOAT   = 3,
    PY_TYPE_STR     = 4,
    PY_TYPE_LIST    = 5,
    PY_TYPE_DICT    = 6,
    PY_TYPE_TUPLE   = 7,
    PY_TYPE_SET     = 8,
    PY_TYPE_FUNC    = 9,
    PY_TYPE_CLASS   = 10,
    PY_TYPE_INSTANCE= 11,
    PY_TYPE_EXC     = 12,
    PY_TYPE_FILE    = 13,
    PY_TYPE_ITER    = 14,
    PY_TYPE_GEN     = 15,
    PY_TYPE_COMPLEX = 16,
    PY_TYPE_BYTES   = 17,
    PY_TYPE_BYTEARRAY = 18,
    PY_TYPE_MEMORYVIEW = 19,
    PY_TYPE_COROUTINE = 20,
    PY_TYPE_WEAKREF = 21,
    PY_TYPE_THREAD_LOCK = 22,
    PY_TYPE_THREAD_RLOCK = 23,
    PY_TYPE_THREAD_EVENT = 24,
    PY_TYPE_THREAD_CONDITION = 25,
    PY_TYPE_THREAD_SEMAPHORE = 26,
    PY_TYPE_THREAD = 27,
    PY_TYPE_TASK = 28,
    PY_TYPE_CONTINUATION = 29,
    PY_TYPE_VIRTUAL_THREAD = 30,
    /* Shared bounded-channel storage and its sender/receiver endpoints.  The
     * kind field at byte 16 distinguishes the three layouts; every variant
     * participates in the normal tracked-object and slot-visitor contracts. */
    PY_TYPE_VTHREAD_CHANNEL = 31,
    /* Owned handle to a foreign CPython object (J2': generator-frame
     * storage for cpy locals). No pcc pointer slots — the foreign ref
     * is released by the dealloc hook via py_cpy_decref. Tag 32 remains
     * distinct from the tracked lifecycle objects at tags 29..31. */
    PY_TYPE_CPY_HANDLE = 32,
    /* Immortal, pointer-free Ellipsis singleton; no heap instances. */
    PY_TYPE_ELLIPSIS = 33,
    /* Immortal, pointer-free NotImplemented singleton; no heap instances. */
    PY_TYPE_NOTIMPLEMENTED = 34,
    /* Compiler-described backing; allocate only through its private geometry owner. */
    PY_TYPE_DESCRIBED_LAYOUT = 35,
    PY_TYPE_USER = 100,
    PY_TYPE_PROPERTY = 101,
    PY_TYPE_CLASSMETHOD = 102,
    PY_TYPE_STATICMETHOD = 103,
    PY_TYPE_USER_CLASS_START = 104,
    /* First tag handed out by pcc_capi_register_cext_type.  Everything from
     * PY_TYPE_USER_CLASS_START up to here is a pcc user class; only at or
     * above it does the cext registry decide.  The refcount guards used to
     * spell this as the literal 500, which silently turned py_incref and
     * py_decref into no-ops for every user class past roughly the 440th --
     * pcc's own closure defines enough classes to cross it, while small
     * programs never reach it.
     *
     * Known limit: the guards' other half, py_type_tag_is_valid, ends at
     * `tag >= PY_TYPE_USER` with no upper bound, so every value in
     * [PY_TYPE_USER, PY_TYPE_CEXT_TAG_BASE) now passes as a user class --
     * a wider window than the old literal allowed.  Closing it needs the
     * compiler to publish the highest tag it actually defined; the runtime
     * has no such count today.  PCC_GC_REFCOUNT_PROVENANCE_PROBE and the
     * allocator's double-free detector cover the same corruption from the
     * other side in the meantime. */
    PY_TYPE_CEXT_TAG_BASE = 0x10000,
    PY_TYPE_VALUEBOX = 200
};

/* Built-in exception tags accepted by py_exc_new / py_exc_builtin_class. */
enum {
    PY_EXC_BASE              = 0,   /* BaseException */
    PY_EXC_EXCEPTION         = 1,   /* Exception */
    PY_EXC_VALUEERROR        = 2,
    PY_EXC_TYPEERROR         = 3,
    PY_EXC_KEYERROR          = 4,
    PY_EXC_INDEXERROR        = 5,
    PY_EXC_ATTRIBUTEERROR    = 6,
    PY_EXC_RUNTIMEERROR      = 7,
    PY_EXC_STOPITERATION     = 8,
    PY_EXC_ZERODIVISIONERROR = 9,
    PY_EXC_NAMEERROR         = 10,
    PY_EXC_NOTIMPLEMENTEDERROR = 11,
    PY_EXC_ARITHMETICERROR   = 12,
    PY_EXC_LOOKUPERROR       = 13,
    PY_EXC_OSERROR           = 14,
    PY_EXC_OVERFLOWERROR     = 15,
    PY_EXC_ASSERTIONERROR    = 16,
    PY_EXC_STOPASYNCITERATION = 17,
    PY_EXC_REFERENCEERROR    = 18,
    PY_EXC_MEMORYERROR       = 19,
    PY_EXC_IMPORTERROR       = 20,
    PY_EXC_MODULENOTFOUNDERROR = 21,
    PY_EXC_WARNING           = 22,
    PY_EXC_USERWARNING       = 23,
    PY_EXC_DEPRECATIONWARNING = 24,
    PY_EXC_PENDINGDEPRECATIONWARNING = 25,
    PY_EXC_SYNTAXWARNING     = 26,
    PY_EXC_RUNTIMEWARNING    = 27,
    PY_EXC_FUTUREWARNING     = 28,
    PY_EXC_IMPORTWARNING     = 29,
    PY_EXC_UNICODEWARNING    = 30,
    PY_EXC_BYTESWARNING      = 31,
    PY_EXC_ENCODINGWARNING   = 32,
    PY_EXC_RESOURCEWARNING   = 33,
    PY_EXC_FILENOTFOUNDERROR = 34,
    PY_EXC_FILEEXISTSERROR = 35,
    PY_EXC_PERMISSIONERROR = 36,
    PY_EXC_ISADIRECTORYERROR = 37,
    PY_EXC_NOTADIRECTORYERROR = 38,
    PY_EXC_PROCESSLOOKUPERROR = 39,
    PY_EXC_CHILDPROCESSERROR = 40,
    PY_EXC_TIMEOUTERROR = 41,
    PY_EXC_INTERRUPTEDERROR = 42,
    PY_EXC_BLOCKINGIOERROR = 43,
    PY_EXC_CONNECTIONERROR = 44,
    PY_EXC_BROKENPIPEERROR = 45,
    PY_EXC_CONNECTIONABORTEDERROR = 46,
    PY_EXC_CONNECTIONREFUSEDERROR = 47,
    PY_EXC_CONNECTIONRESETERROR = 48,
    PY_EXC_SYNTAXERROR = 49,
    PY_EXC_INDENTATIONERROR = 50,
    PY_EXC_TABERROR = 51,
    PY_EXC_EOFERROR = 52,
    PY_EXC_SYSTEMEXIT = 53,
    PY_EXC_KEYBOARDINTERRUPT = 54,
    PY_EXC_GENERATOREXIT = 55,
    PY_EXC_RECURSIONERROR = 56,
    PY_EXC_UNICODEERROR = 57,
    PY_EXC_UNICODEDECODEERROR = 58,
    PY_EXC_UNICODEENCODEERROR = 59,
    PY_EXC_UNICODETRANSLATEERROR = 60,
    PY_EXC_FLOATINGPOINTERROR = 61,
    PY_EXC_BUFFERERROR = 62,
    PY_EXC_UNBOUNDLOCALERROR = 63,
    PY_EXC_SYSTEMERROR = 64,
    PY_EXC_N_BUILTIN         = 65
};

/* Every PyObject has this header prefix. */
typedef struct {
    int64_t refcount;
    int32_t  type_tag;
    int32_t  flags;        /* bit 0 = immortal, bit 1 = gc-tracked, ... */
} PyObjectHeader;

typedef struct PyContinuationStackChunk PyContinuationStackChunk;
typedef struct PyContinuationObject {
    PyObjectHeader h;
    void *resume_pc;
    PyContinuationStackChunk *stack_chunk;
    int64_t mounted;
    int64_t resume_abi;
} PyContinuationObject;

#define PCC_CONTINUATION_RESUME_ABI_LEGACY_NOARG 0
#define PCC_CONTINUATION_RESUME_ABI_VTHREAD 1

/* ---- GC interface ------------------------------------------------------ */
/* These are the memory-management ABI that codegen should target. The
 * default backend is reference counting; future tracing / generational /
 * moving collectors must preserve this surface rather than teaching codegen
 * about their internals. `py_incref` / `py_decref` are compatibility shims
 * for the refcount-shaped runtime helpers and should not be treated as the
 * foundational ABI for new code. */
PyObject *pcc_gc_alloc(int64_t size, int32_t type_tag, int32_t flags);
/* The other half of pcc_gc_alloc, and part of the same public contract.
 * pcc_gc_alloc hands back an object still marked PY_FLAG_GC_FRESH_ALLOC,
 * which is what keeps a half-built object out of the relocating backend's
 * evacuation set: pcc_gc_relocation_set_add and the zpage candidate scan both
 * refuse a fresh owner.  Call this once the object's pointer slots are
 * initialized.  Skipping it is silent -- the object simply never relocates,
 * for the life of the process -- so an allocator that cannot reach this
 * declaration cannot use pcc_gc_alloc correctly.  That is why it lives here
 * and not only in py_internal.h.  Backends other than the relocating one
 * ignore the call. */
void pcc_gc_publish_initialized(PyObject *obj);
/* Exact object provenance.  These functions compare pointer values through
 * runtime-owned indexes and never inspect an unproven candidate header. */
int64_t pcc_gc_pointer_is_managed(PyObject *obj);
int64_t pcc_gc_pointer_register(PyObject *obj);
/* Compiler-created scalar headers in process-lifetime image storage only. */
int64_t pcc_gc_pointer_register_static_literal(PyObject *obj);
/* Slab-granule provenance map (design: ARCH-P0-PROVENANCE-GRANULE-MAP).
 * Registration serializes its own sole writer; callers must not hold the
 * allocator lock.  A duplicate granule is rejected without changing its
 * immutable descriptor.  The registered 64 KiB mapping and its descriptor
 * are permanent.  For kind 1, every carved cell's lifecycle word must be
 * initialized before registration publishes any key. */
int64_t pcc_gc_granule_register_slab(void *slab, int64_t kind, int64_t stride);
void *pcc_gc_granule_span(void *ptr);
int64_t pcc_gc_granule_kind(void *ptr);
int64_t pcc_gc_granule_is_object_start(void *ptr);
/* Object-family slot lifecycle.  publish: 1 handled, 0 unknown, -1 invalid;
 * retire: 1 handled/idempotent, 0 unknown, -1 invalid.  Allocation reserves
 * a slot; only a fully initialized PyObject may be published LIVE.  These
 * operations and the objecthood query are ownership-epoch provenance checks,
 * not a pin/lease or an address-generation token: a stale pointer must never
 * publish or retire a cell after its ownership epoch has ended. */
int64_t pcc_gc_granule_object_publish(void *ptr);
int64_t pcc_gc_granule_object_retire(void *ptr);
/* Diagnostic alias for the production LIVE-positive predicate.  Production
 * callers use the normal managed-pointer API; this helper has no callers. */
int64_t pcc_gc_pointer_unregister(PyObject *obj);
PyObject *pcc_gc_retain(PyObject *o);
void      pcc_gc_release(PyObject *o);
/* Compiler-proven initialized object references only (also NULL/tagged/immortal).
 * Foreign/raw pointers must use the checked APIs above. GC1-4 retain their
 * existing path. Enable verification before a diagnostic workload to audit
 * the proof via PCC_GC_COUNTER_UNMANAGED_REFCOUNT_OPS. */
PyObject *pcc_gc_retain_known(PyObject *o);
void      pcc_gc_release_known(PyObject *o);
/* Both old/new owners are compiler-proven initialized native objects. */
void      pcc_gc_store_root_known(PyObject **slot, PyObject *value);
void      pcc_gc_store_root_take_known(PyObject **slot, PyObject *value);
void      pcc_gc_set_known_ref_checks(int64_t enabled);
extern int32_t pcc_thread_stop_requested;
/* Publication request only: neither a stop nor a completed-mark signal. */
extern int32_t pcc_gc_gray_worklist_flush_requested;
void      pcc_debug_check_release(const char *name, void *obj);
void      pcc_debug_bad_str_concat(void *a, void *b,
                                   int64_t tag_a, int64_t tag_b);
PyObject *pcc_gc_load_ptr(PyObject *owner, PyObject **slot);
PyObject *pcc_gc_load_borrowed_ptr(PyObject *owner, PyObject **slot);
PyObject *pcc_gc_resolve_owned_ptr(PyObject *value);
void      pcc_gc_store_ptr(PyObject *owner, PyObject **slot, PyObject *value);
void      pcc_gc_store_root(PyObject **slot, PyObject *value);
void      pcc_gc_clear_root(PyObject **slot); /* pcc_gc_store_root(slot, NULL) */
/* A function's shared return slot: a root that owns no reference (GC0
   stores it uncounted; tracing collectors use pcc_gc_store_root). */
void      pcc_gc_store_return_root(PyObject **slot, PyObject *value);
void      pcc_gc_store_root_take(PyObject **slot, PyObject *value); /* consumes value's reference */
/* A literal's fresh container while it is filled: uncounted and unpinned in
 * container mode, the counted pinned root otherwise; cleared only by leave. */
void      pcc_gc_temp_root_enter_fresh(PyObject **slot, PyObject *value);
void      pcc_gc_temp_root_leave_fresh(PyObject **slot);
/* The private, registered slot already owns a freshly returned reference. */
int64_t   pcc_gc_publish_owned_root(PyObject **slot);
/* Consume value into a heap slot under GC0. Other collectors return 0 with
 * no mutation or ownership change; the caller must use its ordinary store. */
int64_t pcc_gc_try_store_ptr_take(PyObject *owner, PyObject **slot, PyObject *value);
PyObject *pcc_gc_try_take_ptr(PyObject *owner, PyObject **slot); /* GC0: move slot owner out, replace with None */
void      pcc_gc_note_write_barrier(PyObject *owner, PyObject *value);
void      pcc_gc_note_slot_write_barrier(
    PyObject *owner,
    PyObject **slot,
    PyObject *value
);
void     *pcc_gc_scheduler_root_register_handle(PyObject **slot);
void      pcc_gc_scheduler_root_unregister_handle(void *handle);
void      pcc_gc_scheduler_root_register(PyObject **slot);
void      pcc_gc_scheduler_root_unregister(PyObject **slot);
void      pcc_gc_register_continuation_root(const void *frame_map, PyObject **slots);
/* Same registration, returning the node.  A caller that keeps it can remove
 * the root in O(1) through pcc_gc_unregister_continuation_root_node instead of
 * having the runtime search the root list for a matching slots pointer. */
void     *pcc_gc_register_continuation_root_node(const void *frame_map, PyObject **slots);
void      pcc_gc_unregister_continuation_root_node(void *node);
void      pcc_gc_unregister_continuation_root(PyObject **slots);
int64_t   pcc_gc_trace_continuation_roots(void);

/* Opaque external-device resources live in the C-level kernel, outside the
 * PyObject graph. The same registry is consumed by every GC backend and by
 * both the C-authored and pcc-Python-authored runtimes. A zero resource id or
 * a negative operation result denotes failure. Release callbacks run outside
 * the registry lock and at most once, after both final host release and fence
 * completion have been observed. */
enum {
    PCC_GC_EXTERNAL_RESOURCE_GPU_BUFFER = 1,
    PCC_GC_EXTERNAL_RESOURCE_GPU_FENCE = 2
};
typedef int64_t (*PccGcExternalReleaseFn)(
    uint64_t native_handle,
    void *context
);
typedef void (*PccGcExternalContextFreeFn)(void *context);
uint64_t  pcc_gc_external_resource_register(
    int32_t kind,
    uint64_t native_handle,
    PccGcExternalReleaseFn release_fn,
    void *release_context,
    PccGcExternalContextFreeFn context_free_fn
);
int64_t   pcc_gc_external_resource_retain(uint64_t resource_id);
int64_t   pcc_gc_external_resource_release_after_fence(uint64_t resource_id);
int64_t   pcc_gc_external_resource_mark_fence_complete(uint64_t resource_id);
int64_t   pcc_gc_external_resource_poll(void);
int64_t   pcc_gc_external_resource_backend(uint64_t resource_id);
int64_t   pcc_gc_external_resource_active_count(void);
int64_t   pcc_gc_external_resource_pending_count(void);
int64_t   pcc_gc_external_resource_release_count(void);
int64_t   pcc_gc_external_resource_release_failure_count(void);
int64_t   pcc_gc_external_resource_last_release_error(void);
uint64_t  pcc_gc_external_metal_buffer_register(
    const char *runtime_library_path,
    uint64_t native_handle
);

/* Classic DLPack kDLMetal bridge for pcc-native/no-libpython producers and
 * consumers. The capsule remains a generic PyCapsule object; this packet is
 * the POD re-entry boundary used by Kernel IR launch plumbing. */
#define PCC_DLPACK_MAX_NDIM 8
typedef struct PccDlpackBufferHandlePacket {
    uint64_t native_handle;
    uint64_t external_resource_id;
    uint64_t nbytes;
    int64_t shape[PCC_DLPACK_MAX_NDIM];
    int64_t ndim;
    int32_t device_type;
    int32_t device_id;
    int32_t dtype_code;
    int32_t dtype_bits;
    int32_t dtype_lanes;
} PccDlpackBufferHandlePacket;
int64_t   pcc_dlpack_buffer_handle_packet_size(void);
PyObject *pcc_dlpack_metal_capsule_new(
    uint64_t external_resource_id,
    uint64_t native_handle,
    int32_t dtype_code,
    int32_t dtype_bits,
    int32_t dtype_lanes,
    int64_t ndim,
    const int64_t *shape
);
int64_t   pcc_dlpack_capsule_name_code(PyObject *capsule);
int64_t   pcc_dlpack_capsule_consume(
    PyObject *capsule,
    PccDlpackBufferHandlePacket *out_handle,
    void **out_managed_tensor
);
int64_t   pcc_dlpack_managed_tensor_release(void *managed_tensor);

int64_t   pcc_gc_scheduler_queue_push(PccGcSchedulerQueue *queue, PyObject *value);
int64_t   pcc_gc_scheduler_queue_pop_into(PccGcSchedulerQueue *queue, PyObject **out_slot);
/* Frame map format, v0: frame_map points at a signed int32 slot count.
 * Positive counts are owning roots; negative counts are borrowed roots.
 * slots points at a contiguous PyObject* local/root array. Future precise
 * maps can extend this block; a NULL frame_map means "no roots". */
/* Compiler-proven activation-private roots; never shared/persistent. */
void      pcc_gc_frame_enter_local(const void *frame_map, PyObject **slots);
void      pcc_gc_frame_leave_local(PyObject **slots);
void      pcc_gc_frame_enter_local_mapped(const void *frame_map, PyObject **slots);
void      pcc_gc_frame_leave_local_mapped(PyObject **slots);
void      pcc_gc_frame_enter_lifo_local(const void *frame_map, PyObject **slots);
void      pcc_gc_frame_leave_lifo_local(PyObject **slots);
void      pcc_gc_frame_enter_lifo_local_mapped(const void *frame_map, PyObject **slots);
void      pcc_gc_frame_leave_lifo_local_mapped(PyObject **slots);
void      pcc_gc_frame_enter(const void *frame_map, PyObject **slots);
void      pcc_gc_frame_leave(PyObject **slots);
void      pcc_gc_frame_enter_lifo(const void *frame_map, PyObject **slots);
void      pcc_gc_frame_leave_lifo(PyObject **slots);
/* Frames of code that carries precise stack-map records: skipped while the
 * stack walk roots them, registered otherwise. */
void      pcc_gc_frame_enter_mapped(const void *frame_map, PyObject **slots);
void      pcc_gc_frame_leave_mapped(PyObject **slots);
void      pcc_gc_frame_enter_lifo_mapped(const void *frame_map, PyObject **slots);
void      pcc_gc_frame_leave_lifo_mapped(PyObject **slots);
int64_t   pcc_gc_frame_slots_walked(PyObject **slots);
/* Differential consumer for pcc precise-stackmap v1.  backend3/4 may mark
 * (mode=1) or rewrite (mode=3) the exact PC record.  backend0/1/2 are no-op;
 * negative results are fail-closed ABI/PC errors.  Registered slots remain
 * authoritative until root-identity gates prove equality. */
int64_t   pcc_gc_consume_precise_stackmap(
    const void *payload,
    int64_t payload_size,
    int64_t program_counter,
    void *frame_pointer,
    int64_t expected_arch,
    int64_t mode
);
/* A table-enabled executable's main publishes the linked table's start
 * (pcc_precise_stackmap_table) before any module statement runs. */
void      pcc_gc_register_precise_stackmap_table(const void *table);
void      pcc_gc_safepoint(void);
int64_t   pcc_gc_collect(int32_t reason);
/* NULL/tagged values and the five image-defined intrinsic singletons
 * (None, True, False, NotImplemented, Ellipsis) are intrinsically nonmoving:
 * pin/unpin leave their flags and pin-balance metric unchanged. Heap objects,
 * including objects made immortal at runtime, retain the normal protocol. */
void      pcc_gc_pin(PyObject *o);
void      pcc_gc_unpin(PyObject *o);
/* Foreign-address leases require an already traced, owning slot containing a
 * compiler-proven initialized managed value; the caller keeps the slot stable
 * during raw-pointer use. NULL/tagged words return 0 without an address guard.
 * Heap values retain provenance/mode guards and reload after any parking lock.
 * Tokens: 0 intrinsic no-op, 1 counted node, 2 proven nonmoving/mode guard.
 * Negative acquire: -1 invalid provenance/transition, -2 counter overflow.
 * Release exactly once with its token, after all raw-pointer uses, before
 * dropping the root. Token 0 is always a no-op. Return 0 on success, -1 bad
 * token/slot, -3 underflow/invariant failure. Neither API touches a pending
 * Python exception. The collector predicate requires graph lock or STW. */
int64_t   pcc_gc_foreign_lease_acquire(PyObject **slot);
/* A private traced borrowed slot backed by an owner alive through release.
 * Relocation changes its address without transferring refcounts. The slot
 * must not be rebound until pcc_gc_foreign_lease_release consumes its token. */
int64_t   pcc_gc_borrowed_lease_acquire(PyObject **slot);
int64_t   pcc_gc_foreign_lease_release(PyObject **slot, int64_t acquired);
/* Diagnostic total only after the caller has quiesced all lease changes.
 * Includes indexed, mode-only and terminal-tail reservations. Not an exact
 * concurrent snapshot and never backend-transition admission. Returns -1
 * while a transition is reserved, -2 if the sum cannot fit in int64_t. */
int64_t   pcc_gc_foreign_lease_count_quiescent(void);
/* Slot-to-slot runtime-entry handoff. Destination is an already registered
 * owning root. Source is an owning root, or (copy_lease only) a traced owning
 * heap slot whose container/payload already has a caller-owned address lease.
 * Both slot addresses remain valid; destination must be empty and distinct.
 * The simple copy entries require no caller-owned outer graph transaction;
 * use prepare_locked/finish below when lookup already holds that lock.
 * copy_lease reloads source under the graph lock, retains into destination,
 * and returns an ordinary foreign-lease token (0/1/2) owned by destination.
 * Release that token through destination before dropping its root.
 * move transfers one owner and any existing lease to destination, clears
 * source, and returns 0. It changes no reference or lease count.
 * Negative results leave owners unchanged: -1 invalid slots, -2 overflow,
 * -3 lease rollback invariant failure, -4 nonempty destination/store failure.
 * Neither entry consumes nor replaces a pending Python exception. */
int64_t   pcc_gc_root_copy_lease(PyObject **destination, PyObject **source);
int64_t   pcc_gc_root_move(PyObject **destination, PyObject **source);
/* As copy_lease, but source is an authoritative registered BORROWED root or
 * traced borrowed heap metadata with a caller-leased container/payload.
 * Healing it must not retain or release a source-slot reference. Its actual
 * owner remains live for the call. Destination gains one owner and lease. */
int64_t   pcc_gc_root_copy_borrowed_lease(PyObject **destination, PyObject **source);
/* Copy between distinct registered private roots, retaining into an empty
 * destination without an address lease. Source is not a shared global/field;
 * its owner and slot stay live throughout. source_borrowed is exactly 0/1.
 * Returns zero on success; later raw-address consumers acquire their own lease. */
int64_t pcc_gc_root_copy_local(PyObject **destination, PyObject **source,
                              int64_t source_borrowed);
/* The one collector's root copies. Retain source's value into a distinct,
 * empty, registered destination and return a status only: no lease token
 * exists and nothing is released afterwards. Source is an owning root or a
 * traced owning slot whose container the caller keeps alive; for _borrowed,
 * an authoritative borrowed root whose owner stays live. 0 on success; -1
 * invalid slots or a terminal object, -4 a nonempty destination or a
 * failed store, with both owners unchanged. No Python exception changes. */
int64_t pcc_gc_root_copy(PyObject **destination, PyObject **source);
int64_t pcc_gc_root_copy_borrowed(PyObject **destination, PyObject **source);
/* The one collector's split copy inside an existing transaction (the lock
 * the lease form required). plan128 is writable 128-byte storage; finish it
 * with pcc_gc_store_root_plan_finish after the OUTERMOST unlock, on success
 * and failure alike. Status only, with pcc_gc_root_copy's codes. */
int64_t pcc_gc_root_copy_prepare_locked(PyObject **destination, PyObject **source,
                                        int64_t source_borrowed, void *plan128);
/* Split form for atomic lookup/selection callers already holding graph lock.
 * Runtime configuration is complete; plan256 is writable 256-byte storage.
 * Prepare initializes it and never runs deferred refcount/log work. Always
 * finish it after the OUTERMOST unlock, on success and failure alike. */
/* Copy an owned source into an empty registered root under the graph lock,
 * without an address lease. Source payload must stay protected. Finish the
 * initialized plan128 with pcc_gc_store_root_plan_finish after outer unlock. */
int64_t pcc_gc_root_copy_owned_prepare_locked(PyObject **destination,
    PyObject **source, void *plan128);
int64_t   pcc_gc_root_copy_lease_prepare_locked(PyObject **destination,
    PyObject **source, int64_t source_borrowed, void *plan256);
void      pcc_gc_root_copy_lease_finish(void *plan256);
int64_t   pcc_gc_object_is_address_pinned(PyObject *obj);
/* GC0 no-callback retirement of at most 64 trailing references in a dying
 * owner's contiguous array. Returns unconsumed prefix; leaves slots intact. */
int64_t pcc_gc_release_nonterminal_tail(void *slots, int64_t count);
/* Under the graph lock, initialize a private unowned field from a stable
 * owning/borrowed source root or permanent literal. Returns 1 after retaining
 * and writing, 0 without effects. Caller publishes length only on success. */
int64_t pcc_gc_try_init_ptr_locked(PyObject **destination, PyObject **source);
/* Transfer one owned reference from a stable pointer slot to the return value.
 * The caller has acquired one pin and saved the pre-acquisition pin bit in
 * prior_pin (0 or PY_FLAG_GC_PINNED), and has completed all parking operations.
 * The slot need not remain registered, but its storage must remain valid.
 * Clear the slot, balance exactly that pin acquisition, restore its prior bit,
 * and return without allocation, callbacks, parking, or reference-count changes.
 * NULL slot/value and tagged immediates are accepted without pin-metric changes.
 * The caller must consume/root/pin the returned owner before it can park. */
PyObject *pcc_gc_take_pinned_slot(PyObject **slot, int64_t prior_pin);
PyObject *pcc_gc_take_slot(PyObject **slot);

void      pcc_gc_immortalize(PyObject *o);
int64_t   py_obj_id(PyObject *o);
/* Historical raw edge installer.  Returns -3 without mutation when the
 * selected backend needs relocation/oldification payload-commit adjuncts
 * which this public seam cannot provide. */
/* Raw graph-lock-held cross-object transaction used by relocation-source
 * retirement.  prepare allocates and snapshots without mutation; commit
 * detaches owner store/remembered/zpage metadata without decref; finish
 * releases the detached store-buffer references.  prepare/preflight may
 * report failure; an invariant failure after commit starts mutating is an
 * unconditional fail-stop and never returns partial state to the caller. */
/* Relocation-source ownership cleanup.  The caller holds the GC graph lock
 * and preserves the source forwarding edge/flags through this call.  The
 * transaction also removes any still-live source zpage owner/payload-span
 * accounting before independent raw payload storage is freed. */
PyObject *pcc_gc_note_relocation_read(PyObject *o);

enum {
    PCC_GC_KIND_REFCOUNT_CYCLE = 0,
    PCC_GC_KIND_INCREMENTAL_TRICOLOR = 1,
    PCC_GC_KIND_CONCURRENT_MARK_SWEEP = 2,
    PCC_GC_KIND_GENERATIONAL_MINOR_MAJOR = 3,
    PCC_GC_KIND_COLORED_RELOCATING = 4
};

enum {
    PCC_GC_COUNTER_ALLOCATIONS = 0,
    PCC_GC_COUNTER_WRITE_BARRIERS = 1,
    /* Read-barrier slow-path entries; fast-path returns are excluded.
     * Backend 4 null/tagged values skip checks. A counted check need not
     * forward an object; backend 3 keeps its existing counting behavior. */
    PCC_GC_COUNTER_READ_BARRIERS = 2,
    PCC_GC_COUNTER_SAFEPOINTS = 3,
    PCC_GC_COUNTER_PIN_BALANCE = 4,
    /* Accumulated step-call count, with 64-bit raw storage. */
    PCC_GC_COUNTER_WORK_STEPS = 5,
    PCC_GC_COUNTER_DEBT_BYTES = 6,
    PCC_GC_COUNTER_MAX_PAUSE_US = 7,
    PCC_GC_COUNTER_MINOR_ALLOCATIONS = 8,
    PCC_GC_COUNTER_MINOR_COLLECTIONS = 9,
    PCC_GC_COUNTER_MINOR_BYTES = 10,
    PCC_GC_COUNTER_CMS_WORKER_STARTS = 11,
    PCC_GC_COUNTER_CMS_QUEUE_PUSHES = 12,
    PCC_GC_COUNTER_CMS_WORKER_DRAINS = 13,
    PCC_GC_COUNTER_CMS_MUTATOR_ASSISTS = 14,
    PCC_GC_COUNTER_RELOCATION_FORWARDS = 15,
    PCC_GC_COUNTER_RELOCATION_BARRIER_FORWARDS = 16,
    PCC_GC_COUNTER_RELOCATION_PIN_REJECTS = 17,
    PCC_GC_COUNTER_CMS_WORKER_TRACES = 18,
    PCC_GC_COUNTER_MINOR_ARENA_REFILLS = 19,
    PCC_GC_COUNTER_MINOR_ARENA_BUMPS = 20,
    PCC_GC_COUNTER_MINOR_ARENA_FALLBACKS = 21,
    PCC_GC_COUNTER_CMS_WORKER_STOPS = 22,
    PCC_GC_COUNTER_CMS_WB_FLUSHES = 23,
    PCC_GC_COUNTER_RELOCATION_SET_SIZE = 24,
    PCC_GC_COUNTER_FORWARDING_ENTRIES = 25,
    PCC_GC_COUNTER_STABLE_IDS = 26,
    PCC_GC_COUNTER_RELOCATION_FRAGMENTATION_SCORE = 27,
    PCC_GC_COUNTER_CMS_PRODUCTION_SCORE = 28,
    PCC_GC_COUNTER_CMS_WORKBUFFER_SCORE = 29,
    PCC_GC_COUNTER_GEN_MINOR_PRODUCTIVITY_SCORE = 30,
    PCC_GC_COUNTER_GEN_REMEMBERED_UPDATE_SCORE = 31,
    /* Recorded collect/step windows, inclusive of nested work. These are not
     * total GC CPU time or exclusive stop-the-world time. MAX_PAUSE_US,
     * PAUSE_COUNT and PAUSE_SUM_US have 64-bit raw storage; histogram bins
     * retain their existing 32-bit storage. Metric IDs and the i64 API stay
     * unchanged. MAX_PAUSE_US is a maximum since reset, not a phase delta. */
    PCC_GC_COUNTER_PAUSE_COUNT = 32,
    PCC_GC_COUNTER_PAUSE_SUM_US = 33,
    PCC_GC_COUNTER_PAUSE_HIST_LT_100US = 34,
    PCC_GC_COUNTER_PAUSE_HIST_LT_1MS = 35,
    PCC_GC_COUNTER_PAUSE_HIST_LT_10MS = 36,
    PCC_GC_COUNTER_PAUSE_HIST_GE_10MS = 37,
    PCC_GC_COUNTER_SCHEDULER_ROOTS = 38,
    PCC_GC_COUNTER_FRAME_ROOT_SLOTS = 39,
    PCC_GC_COUNTER_COROUTINE_ROOT_SCORE = 40,
    PCC_GC_COUNTER_GENZGC_STORE_BARRIERS = 41,
    PCC_GC_COUNTER_GENZGC_STORE_BUFFER_ENTRIES = 42,
    PCC_GC_COUNTER_GENZGC_YOUNG_PROMOTIONS = 43,
    PCC_GC_COUNTER_GENZGC_EVACUATION_CANDIDATES = 44,
    PCC_GC_COUNTER_GENZGC_EVACUATED_BYTES = 45,
    PCC_GC_COUNTER_GENZGC_PAGE_POLICY_SCORE = 46,
    PCC_GC_COUNTER_GENZGC_LARGE_OBJECT_DEFERS = 47,
    PCC_GC_COUNTER_GENZGC_LARGE_OBJECT_DEFERRED_BYTES = 48,
    PCC_GC_COUNTER_GENZGC_SMALL_PAGE_CANDIDATES = 49,
    PCC_GC_COUNTER_GENZGC_MEDIUM_PAGE_CANDIDATES = 50,
    PCC_GC_COUNTER_GENZGC_EVACUATION_CANDIDATE_BYTES = 51,
    PCC_GC_COUNTER_GENZGC_SMALL_PAGE_CANDIDATE_BYTES = 52,
    PCC_GC_COUNTER_GENZGC_MEDIUM_PAGE_CANDIDATE_BYTES = 53,
    PCC_GC_COUNTER_GENZGC_STORE_BUFFER_DRAIN_BATCHES = 54,
    PCC_GC_COUNTER_GENZGC_STORE_BUFFER_DRAINED_ENTRIES = 55,
    PCC_GC_COUNTER_GENZGC_STORE_BUFFER_DUPLICATE_SKIPS = 56,
    PCC_GC_COUNTER_GENZGC_STORE_BUFFER_HIGH_WATER = 57,
    PCC_GC_COUNTER_GENZGC_PAGE_PRESSURE_SCORE = 58,
    PCC_GC_COUNTER_GENZGC_STORE_BUFFER_OWNER_FANOUT_HIGH_WATER = 59,
    PCC_GC_COUNTER_GENZGC_STORE_BUFFER_OWNER_COUNT_HIGH_WATER = 60,
    PCC_GC_COUNTER_GENZGC_STORE_BUFFER_INCOMPLETE_DRAINS = 61,
    PCC_GC_COUNTER_GENZGC_EVACUATION_INCOMPLETE_BATCHES = 62,
    PCC_GC_COUNTER_GENZGC_STORE_BUFFER_BATCH_CAPACITY = 63,
    PCC_GC_COUNTER_GENZGC_STORE_BUFFER_MAX_BATCH_SIZE = 64,
    PCC_GC_COUNTER_GENZGC_STORE_BUFFER_FULL_BATCHES = 65,
    PCC_GC_COUNTER_GENZGC_REMEMBERED_SET_ENTRIES = 66,
    PCC_GC_COUNTER_GENZGC_REMEMBERED_SET_DUPLICATE_SKIPS = 67,
    PCC_GC_COUNTER_GENZGC_REMEMBERED_SET_HIGH_WATER = 68,
    PCC_GC_COUNTER_GENZGC_STORE_BUFFER_MEDIUM_CAPACITY = 69,
    PCC_GC_COUNTER_GENZGC_STORE_BUFFER_MEDIUM_PENDING = 70,
    PCC_GC_COUNTER_GENZGC_STORE_BUFFER_MEDIUM_FLUSHES = 71,
    PCC_GC_COUNTER_GENZGC_STORE_BUFFER_MEDIUM_FLUSHED_ENTRIES = 72,
    PCC_GC_COUNTER_GENZGC_STORE_BUFFER_MEDIUM_FULL_FLUSHES = 73,
    PCC_GC_COUNTER_GENZGC_EVACUATION_EFFICIENCY_PER_MILLE = 74,
    PCC_GC_COUNTER_GENZGC_FRAGMENTATION_BACKLOG_BYTES = 75,
    PCC_GC_COUNTER_GENZGC_FRAGMENTATION_POLICY_SCORE = 76,
    PCC_GC_COUNTER_GENZGC_SMALL_PAGE_LIMIT_BYTES = 77,
    PCC_GC_COUNTER_GENZGC_MEDIUM_PAGE_LIMIT_BYTES = 78,
    PCC_GC_COUNTER_GENZGC_LARGE_DEFER_LIMIT_BYTES = 79,
    PCC_GC_COUNTER_GENZGC_LARGE_OBJECT_RECONSIDERATIONS = 80,
    PCC_GC_COUNTER_GENZGC_YOUNG_OBJECTS = 81,
    PCC_GC_COUNTER_GENZGC_OLD_OBJECTS = 82,
    PCC_GC_COUNTER_GENZGC_YOUNG_BYTES = 83,
    PCC_GC_COUNTER_GENZGC_OLD_BYTES = 84,
    PCC_GC_COUNTER_GENZGC_SMALL_PAGE_OBJECTS = 85,
    PCC_GC_COUNTER_GENZGC_MEDIUM_PAGE_OBJECTS = 86,
    PCC_GC_COUNTER_GENZGC_LARGE_PAGE_OBJECTS = 87,
    PCC_GC_COUNTER_GENZGC_SMALL_PAGE_BYTES = 88,
    PCC_GC_COUNTER_GENZGC_MEDIUM_PAGE_BYTES = 89,
    PCC_GC_COUNTER_GENZGC_LARGE_PAGE_BYTES = 90,
    PCC_GC_COUNTER_GENZGC_STORE_BUFFER_CROSS_THREAD_MEDIUM_FLUSHES = 91,
    PCC_GC_COUNTER_GENZGC_STORE_BUFFER_CROSS_THREAD_MEDIUM_FLUSHED_ENTRIES = 92,
    PCC_GC_COUNTER_GENZGC_REMEMBERED_PAGE_ENTRIES = 93,
    PCC_GC_COUNTER_GENZGC_REMEMBERED_PAGE_SLOT_ENTRIES = 94,
    PCC_GC_COUNTER_GENZGC_REMEMBERED_PAGE_HIGH_WATER = 95,
    PCC_GC_COUNTER_GENZGC_ZPAGE_COUNT = 96,
    PCC_GC_COUNTER_GENZGC_ZPAGE_CAPACITY_BYTES = 97,
    PCC_GC_COUNTER_GENZGC_ZPAGE_FRAGMENTATION_BYTES = 98,
    PCC_GC_COUNTER_GENZGC_ZPAGE_LARGE_PAGES = 99,
    PCC_GC_COUNTER_GENZGC_ZPAGE_USED_BYTES = 100,
    PCC_GC_COUNTER_GENZGC_ZPAGE_FRAGMENTATION_PER_MILLE = 101,
    PCC_GC_COUNTER_GENZGC_ZPAGE_POLICY_SCORE = 102,
    PCC_GC_COUNTER_GENZGC_ZPAGE_REMEMBERED_SLOTS = 103,
    PCC_GC_COUNTER_GENZGC_ZPAGE_DIRTY_PAGES = 104,
    PCC_GC_COUNTER_GENZGC_ZPAGE_FRAGMENTED_PAGES = 105,
    PCC_GC_COUNTER_GENZGC_ZPAGE_YOUNG_PAGES = 106,
    PCC_GC_COUNTER_GENZGC_ZPAGE_OLD_PAGES = 107,
    PCC_GC_COUNTER_GENZGC_ZPAGE_REMEMBERED_CARDS = 108,
    PCC_GC_COUNTER_GENZGC_ZPAGE_REMEMBERED_CARD_RATIO_PER_MILLE = 109,
    PCC_GC_COUNTER_GENZGC_ZPAGE_FREE_PAGES = 110,
    PCC_GC_COUNTER_GENZGC_ZPAGE_FREE_CAPACITY_BYTES = 111,
    PCC_GC_COUNTER_GENZGC_EVACUATION_CANDIDATE_ZPAGE_BYTES = 112,
    PCC_GC_COUNTER_GENZGC_SMALL_PAGE_CANDIDATE_ZPAGE_BYTES = 113,
    PCC_GC_COUNTER_GENZGC_MEDIUM_PAGE_CANDIDATE_ZPAGE_BYTES = 114,
    PCC_GC_COUNTER_GENZGC_EVACUATION_PAGE_CANDIDATES = 115,
    /* A refcount operation reached a pointer that is not a managed object.
     *
     * py_incref/py_decref probe provenance before touching a header, and that
     * probe is the largest single share of self time on the virtual-thread
     * gateway workload.  Removing it was measured and DENIED: the probe is
     * masking real over-releases from compiled ownership cleanup, so the
     * prerequisite is to drive this counter to zero, not to drop the check.
     * See docs/investigations/vthread-asyncio-throughput-gap.md and the
     * Phase A/B record in runtime-module-optimizer-throughput.md.  Non-zero
     * means some caller is refcounting a non-object; it is a correctness
     * ratchet first and an optimization prerequisite second.
     *
     * The prerequisite closed on 2026-09-08 (this counter read 0 on the
     * gateway workload and on the set/ownership-cleanup probes), so
     * PCC_GC_REFCOUNT_PROVENANCE_PROBE now selects whether the hot path
     * probes at all: 0 trusts the caller, 1 probes and counts here, 2 probes,
     * counts and reports the first miss on stderr for audits such as a Stage2
     * self-compile, 3 also aborts on that first miss so the crash report
     * names the site.  PCC_GC_KNOWN_REF_CHECKS=1 makes pcc_gc_retain_known /
     * pcc_gc_release_known take the checked path too, so an audit covers the
     * compiler-proven lanes.  Unset resolves per backend: 0 on the non-moving
     * collectors (0-2), 1 on the relocating collectors (3-4), where a refcount
     * can legitimately reach a pre-move address and the probe is what makes
     * that a no-op.  The counter only moves in modes 1 and 2. */
    PCC_GC_COUNTER_UNMANAGED_REFCOUNT_OPS = 116,
    /* Current PCC_GC_REFCOUNT_PROVENANCE_PROBE mode (0..3). */
    PCC_GC_COUNTER_REFCOUNT_PROVENANCE_PROBE = 117,
    /* Object cells handed to the free list while already free.  Non-zero means
     * two owners share one address; the allocator leaks the cell rather than
     * linking it twice, and under audit mode reports the second free. */
    PCC_GC_COUNTER_ALLOCATOR_DOUBLE_FREES = 118,
    /* Complete collection-owned STW windows, from successful stop acquisition
     * to just before resume. Includes nested mark/sweep/remap steps, excludes
     * rendezvous and callbacks outside STW. Separate from PAUSE_* step/call
     * metrics: never sum these inclusive scopes. Histogram gives ranges, not
     * an exact p99. Direct pcc_gc_step/pcc_gc_collect_tracing stops outside
     * explicit/automatic collection entrypoints are not counted here.
     * Each slot is an atomic 64-bit counter, not a joint seven-value snapshot.
     * Reset/read with collectors quiescent for consistent interval results. */
    PCC_GC_COUNTER_COLLECTION_STW_COUNT = 119,
    PCC_GC_COUNTER_COLLECTION_STW_SUM_US = 120,
    PCC_GC_COUNTER_COLLECTION_STW_MAX_US = 121,
    PCC_GC_COUNTER_COLLECTION_STW_HIST_LT_100US = 122,
    PCC_GC_COUNTER_COLLECTION_STW_HIST_LT_1MS = 123,
    PCC_GC_COUNTER_COLLECTION_STW_HIST_LT_10MS = 124,
    PCC_GC_COUNTER_COLLECTION_STW_HIST_GE_10MS = 125,
    /* Local tracing sweep phases (GC1..4), independently accumulated, not
     * additional STW windows. NODES counts ObjectNode list visits, including
     * inactive nodes and repeat passes; it excludes nested root/mark walks.
     * CANDIDATE counts uncached discovery walks only and excludes lock wait;
     * FOUND counts walks returning true, not the whole candidate population.
     * PASS0 counts actual user-finalizer runs, PASS1 completed clear calls,
     * PASS2 completed typed-deallocation calls (not physical allocator frees
     * or released pages). RECHECK counts removed candidate verdicts, including
     * forwarding shells; it is not a resurrection count. SUM_US includes
     * callback/root work and their internal waits, with a 1-us minimum per valid
     * clock pair; invalid clocks still count work but add no time. Slots are
     * atomic; quiescent read/reset is required for an interval snapshot. */
    PCC_GC_COUNTER_SWEEP_CANDIDATE_CALLS = 126,
    PCC_GC_COUNTER_SWEEP_CANDIDATE_NODES = 127,
    PCC_GC_COUNTER_SWEEP_CANDIDATE_FOUND = 128,
    PCC_GC_COUNTER_SWEEP_CANDIDATE_SUM_US = 129,
    PCC_GC_COUNTER_SWEEP_PASS0_CALLS = 130,
    PCC_GC_COUNTER_SWEEP_PASS0_NODES = 131,
    PCC_GC_COUNTER_SWEEP_PASS0_FINALIZER_RUNS = 132,
    PCC_GC_COUNTER_SWEEP_PASS0_SUM_US = 133,
    PCC_GC_COUNTER_SWEEP_PASS1_CALLS = 134,
    PCC_GC_COUNTER_SWEEP_PASS1_NODES = 135,
    PCC_GC_COUNTER_SWEEP_PASS1_CLEARED = 136,
    PCC_GC_COUNTER_SWEEP_PASS1_SUM_US = 137,
    PCC_GC_COUNTER_SWEEP_PASS2_CALLS = 138,
    PCC_GC_COUNTER_SWEEP_PASS2_NODES = 139,
    PCC_GC_COUNTER_SWEEP_PASS2_RECLAIMED = 140,
    PCC_GC_COUNTER_SWEEP_PASS2_SUM_US = 141,
    PCC_GC_COUNTER_SWEEP_RECHECK_CALLS = 142,
    PCC_GC_COUNTER_SWEEP_RECHECK_NODES = 143,
    PCC_GC_COUNTER_SWEEP_RECHECK_CANDIDATES_CLEARED = 144,
    PCC_GC_COUNTER_SWEEP_RECHECK_SUM_US = 145,
    /* Completed contended outer graph-lock acquisition calls, by the site
     * that actually waits: OTHER includes unclassified calls; BARRIER is
     * note_slot_write_barrier; ALLOCATION is pointer_register,
     * note_object_allocated_sized, try_zpage_alloc and publish_initialized;
     * STORE is store_ptr, store_field_ptr and store_field_ptr_if_empty.
     * Nested acquisitions do not wait and are not counted again. Fast CAS
     * success and recursive entries read no clock. SUM/MAX_US cover first
     * CAS failure to acquisition, including pending-stop service, queue
     * setup and OOM fallback polls, but not the critical section or recorder.
     * This is acquisition latency, not pure spin or mutex-only wait time.
     * Concurrent waits can overlap; their sum is not elapsed wall time.
     * COUNT includes invalid clocks; SUM/MAX omit them. Valid zero duration
     * remains zero. Slots are individually atomic, not a joint snapshot;
     * read/reset only while collectors and mutators are quiescent. */
    PCC_GC_COUNTER_GRAPH_WAIT_OTHER_COUNT = 146,
    PCC_GC_COUNTER_GRAPH_WAIT_OTHER_SUM_US = 147,
    PCC_GC_COUNTER_GRAPH_WAIT_OTHER_MAX_US = 148,
    PCC_GC_COUNTER_GRAPH_WAIT_BARRIER_COUNT = 149,
    PCC_GC_COUNTER_GRAPH_WAIT_BARRIER_SUM_US = 150,
    PCC_GC_COUNTER_GRAPH_WAIT_BARRIER_MAX_US = 151,
    PCC_GC_COUNTER_GRAPH_WAIT_ALLOCATION_COUNT = 152,
    PCC_GC_COUNTER_GRAPH_WAIT_ALLOCATION_SUM_US = 153,
    PCC_GC_COUNTER_GRAPH_WAIT_ALLOCATION_MAX_US = 154,
    PCC_GC_COUNTER_GRAPH_WAIT_STORE_COUNT = 155,
    PCC_GC_COUNTER_GRAPH_WAIT_STORE_SUM_US = 156,
    PCC_GC_COUNTER_GRAPH_WAIT_STORE_MAX_US = 157
};

int64_t   pcc_gc_backend(void);
int64_t   pcc_gc_telemetry(int64_t metric);
/* G-P3-LONGRUN: process RSS sampling (C-only; -1 on failure). */
int64_t   pcc_os_current_rss_bytes(void);
int64_t   pcc_os_peak_rss_bytes(void);
/* Windows report publication: 0 confirms commit+close; negative errno means
 * no commit and confirmed cleanup; positive primary_errno*65536+close_errno
 * means close failed (primary==0 means committed). Positive must not retry. */
int64_t   pcc_worker_resource_replace(const char *source, const char *destination);
/* Same status; diagnostic_address is the integer address of three writable
 * int64_t slots, initialized
 * per call: stage, primary Win32 DWORD, close Win32 DWORD. No shared state.
 * Stages: 0 none, 1 destination path, 2 source path, 3 source validation,
 * 4 rename buffer allocation, 5 open source, 6 rename, 7 close. A zero DWORD
 * denotes no captured API error (e.g. owned validation/allocation failure). */
int64_t   pcc_worker_resource_replace_detailed(const char *source, const char *destination,
                                               int64_t diagnostic_address);
/* G-P3-LONGRUN: malloc-heap statistics for backends 0-3 fragmentation
 * (C-only; -1 on failure). in_use = bytes handed to the program;
 * capacity = bytes the allocator holds from the OS. */
int64_t   pcc_os_heap_in_use_bytes(void);
int64_t   pcc_os_heap_capacity_bytes(void);
/* Value-position enumerate(): eager (index, item) tuple list. */
PyObject *py_enumerate_list(PyObject *iterable, int64_t start);
/* int.to_bytes / int.from_bytes (unsigned; CPython-matching errors). */
PyObject *py_int_to_bytes(PyObject *v, int64_t length, PyObject *byteorder);
PyObject *py_int_to_bytes_args(PyObject *v, PyObject *length, PyObject *byteorder, PyObject *signed_value);
PyObject *py_int_from_bytes(PyObject *bytes_obj, PyObject *byteorder);
PyObject *py_int_from_bytes_signed(PyObject *bytes_obj, PyObject *byteorder, int64_t is_signed);
/* Deterministic diagnostic seam for relocation-reseed revalidation and OOM
 * tests. pause is a phase bitmask (1=count/prepare, 2=aggregate, 4=page scan).
 * Defaults are
 * pause=0/allocation_limit=-1; production callers should not configure it. */
/* Deterministic Backend-3 remembered-owner OOM seam.  -1 is the production
 * default, 0 forces overflow fallback, and positive values allow that many
 * remembered-node allocations before forcing fallback. */
#ifndef PCC_GC_BACKEND4_ZPAGE_SPAN_CARD_BYTES
#define PCC_GC_BACKEND4_ZPAGE_SPAN_CARD_BYTES 512
#endif
int64_t   pcc_gc_backend4_zpage_unregister_owner_payload_span(PyObject *owner, void *base);
int64_t   pcc_gc_backend4_zpage_retarget_owner_payload_span(PyObject *owner, void *old_base, void *new_base, int64_t size_bytes);
int64_t   pcc_gc_scheduler_root_count(void);
int64_t   pcc_gc_frame_root_slot_count(void);
int64_t   pcc_gc_continuation_root_slot_count(void);
int64_t   pcc_gc_coroutine_root_score(void);
PyObject *py_gc_callbacks_list(void);
void      py_gc_callbacks_append(PyObject *callback);
void      py_gc_callbacks_remove(PyObject *callback);

/* ---- Runtime threading substrate -------------------------------------- */
/*
 * The shared substrate of native threads and the concurrent collectors. It
 * is not a Python-level ``threading`` module. Every runtime is threaded:
 * pcc_threads_enabled() returns 1, mutators register on first use, park at
 * safepoints and run "exited" in kernel waits, and the precise stack walk
 * roots every registered mutator's mapped frames under a stopped world.
 */
#define PCC_REFCOUNT_KIND_NONATOMIC 0
#define PCC_REFCOUNT_KIND_ATOMIC    1
#define PCC_REFCOUNT_KIND_BIASED    2
#define PCC_REFCOUNT_KIND_DEFERRED  3

enum {
    PCC_REFCOUNT_STRATEGY_NONATOMIC = PCC_REFCOUNT_KIND_NONATOMIC,
    PCC_REFCOUNT_STRATEGY_ATOMIC    = PCC_REFCOUNT_KIND_ATOMIC,
    PCC_REFCOUNT_STRATEGY_BIASED    = PCC_REFCOUNT_KIND_BIASED,
    PCC_REFCOUNT_STRATEGY_DEFERRED  = PCC_REFCOUNT_KIND_DEFERRED
};

int64_t pcc_threads_enabled(void);
int64_t pcc_thread_live_count(void);
void    pcc_thread_safepoint_gate(void);
int64_t pcc_thread_all_stopped_at_gates(void);
int64_t pcc_thread_stack_high(void);
/* Exited state around a blocking platform call (frame = caller's frame address). */
int64_t pcc_thread_blocking_enter(void *frame);
void    pcc_thread_blocking_leave(int64_t entered);
void   *pcc_thread_blocking_interrupt(void);
int64_t pcc_thread_collect_stopped_frames(void *frames, int64_t capacity);
void pcc_thread_enable_conservative_roots(void);
int64_t pcc_current_thread_id(void);
void   *pcc_current_native_thread_token(void);
int64_t pcc_refcount_strategy(void);
void    pcc_thread_safepoint(void);
/* Acquire-only observation of the thread-kernel stop publication.  This
 * diagnostic performs no registration, lock, or safepoint and is not the
 * generated-code poll contract.  Threaded stop/resume publish with release;
 * the nonthread implementation always returns zero. */
int64_t pcc_thread_stop_requested_acquire(void);
/* Bounded, non-blocking native no-park regions.  A safepoint reached at
 * nonzero depth returns without parking; the outermost exit always services
 * the real safepoint path.  Regions may protect only short owner-derived raw
 * memory transactions.  They must not span user callbacks, decref/finalizer
 * execution, condition/join waits, blocking I/O, or any other unbounded call.
 *
 * A raw/extension pthread must register with pcc_current_thread_id() before it
 * acquires a managed owner/raw address.  pcc_thread_no_park_enter() verifies
 * registration defensively, but cannot make a pointer obtained before first
 * registration safe retroactively.  These primitives do not yet wrap GC4
 * graph/collector/container operations, do not prove acquire/release
 * visibility for generated-code stop polls, and do not prove that a managed
 * pcc_thread_start argument or result can survive relocation across its raw
 * native handle/pthread handoff. */
/* Scheduler ownership is tracked independently of the no-park lease.
 * Mark acquisition immediately after a successful lock and release only
 * after a successful unlock. These markers do not register or safepoint. */
void    pcc_thread_scheduler_lock_acquired(void);
void    pcc_thread_scheduler_lock_released(void);
void    pcc_thread_no_park_enter(void);
void    pcc_thread_no_park_exit(void);
int64_t pcc_thread_no_park_depth(void);
int64_t pcc_thread_owns_stopped_world(void);
/* Diagnostic only: number of first-registration pthreads currently waiting
 * for an active stopped-world epoch to resume.  It is protected by the world
 * lock and is not an additional liveness lease. */
int64_t pcc_thread_registration_waiter_count(void);
/* Raw pthreads that called pcc_current_thread_id() must unregister before
 * native thread exit.  Repeated/unregistered calls are safe no-ops; calling
 * with a live no-park depth, or while the threaded runtime caller owns an
 * active stopped-world epoch, is an unconditional fail-stop.  Recursive
 * threaded teardown during exception/buffer cleanup also fail-stops instead
 * of running cleanup twice.  The nonthread implementation remains a
 * depth-checked no-op.  pcc_thread_start uses the same teardown path from its
 * trampoline. */
void    pcc_thread_unregister_current(void);
int64_t pcc_stop_the_world(void);
int64_t pcc_resume_world(void);
int64_t pcc_runtime_now_us(void);
int64_t pcc_runtime_monotonic_us(void);
int64_t pcc_runtime_sleep_ns(int64_t delay_ns);
void    pcc_py_gc_minor_current_set(void *block);
void   *pcc_py_gc_pending_minor_block_get(void);
void    pcc_py_gc_pending_minor_block_set(void *block);
void    pcc_py_gc_minor_graph_lock(void);
/* Classification applies to this outer contended acquisition only. */
enum {
    PCC_GC_GRAPH_LOCK_SITE_OTHER = 0,
    PCC_GC_GRAPH_LOCK_SITE_BARRIER = 1,
    PCC_GC_GRAPH_LOCK_SITE_ALLOCATION = 2,
    PCC_GC_GRAPH_LOCK_SITE_STORE = 3
};
void    pcc_py_gc_minor_graph_lock_for(int64_t site);
void    pcc_py_gc_minor_graph_unlock(void);
/* ---- Native threading module substrate -------------------------------- */
/* Low-level C ABI backing the Python-visible threading shim. These helpers
 * are deliberately small: user-facing semantics live in pcc.stdlib.threading
 * while the runtime owns mutex/condition storage and thread identity. */
int64_t   py_threading_get_ident(void);
PyObject *py_threading_current_thread(void);
PyObject *py_threading_lock_new(void);
int64_t   py_threading_lock_acquire(PyObject *lock);
/* Resumable Lock/RLock/Semaphore acquire: 0 acquired, 1 queued and parked,
 * -1 error. A notification does not transfer ownership; callers retry the
 * same acquire after every resume and enter the critical section only on 0.
 * Compiler and runtime receipts must agree on this continuation protocol. */
int64_t   py_threading_lock_acquire_vthread(PyObject *lock);
/* Abandon a parked acquire on close/cancellation and forward a free unit's
 * notification. Does not release a lock already owned by the caller. */
int64_t   py_threading_acquire_wait_cancel(PyObject *resource);
int64_t   py_threading_lock_release(PyObject *lock);
PyObject *py_threading_rlock_new(void);
int64_t   py_threading_rlock_acquire(PyObject *lock);
int64_t   py_threading_rlock_release(PyObject *lock);
PyObject *py_threading_event_new(void);
int64_t   py_threading_event_set(PyObject *event);
int64_t   py_threading_event_clear(PyObject *event);
int64_t   py_threading_event_is_set(PyObject *event);
int64_t   py_threading_event_wait(PyObject *event);
int64_t   py_threading_event_wait_vthread(PyObject *event);
PyObject *py_threading_condition_new(PyObject *lock);
int64_t   py_threading_condition_acquire(PyObject *cond);
int64_t   py_threading_condition_acquire_args(PyObject *cond, PyObject *blocking, PyObject *timeout);
int64_t   py_threading_condition_release(PyObject *cond);
int64_t   py_threading_condition_locked(PyObject *cond);
PyObject *py_threading_condition_wait_for(PyObject *cond, PyObject *predicate, PyObject *timeout);
int64_t   py_threading_condition_wait(PyObject *cond);
int64_t   py_threading_condition_wait_vthread(PyObject *cond);
/* wait status: 0 notified, 1 vthread parked, 2 timeout, -1 error.
   Resume/cancel restore Condition's held mutex before a completed/error wait. */
int64_t   py_threading_condition_wait_timeout(PyObject *cond, PyObject *timeout);
int64_t   py_threading_condition_wait_vthread_timeout(PyObject *cond, PyObject *timeout);
int64_t   py_threading_condition_wait_resume(PyObject *cond);
int64_t   py_threading_condition_wait_cancel(PyObject *cond);
int64_t   py_threading_condition_notify(PyObject *cond);
int64_t   py_threading_condition_notify_args(PyObject *cond, PyObject *n);
int64_t   py_threading_condition_notify_all(PyObject *cond);
PyObject *py_threading_semaphore_new(int64_t initial);
int64_t   py_threading_semaphore_acquire(PyObject *sem);
int64_t   py_threading_semaphore_acquire_vthread(PyObject *sem);
int64_t   py_threading_semaphore_release(PyObject *sem);
PyObject *py_threading_thread_new(PyObject *callable, PyObject *args);
int64_t   py_threading_thread_is_alive(PyObject *thread);
int64_t   py_threading_thread_start(PyObject *thread);
int64_t   py_threading_thread_join(PyObject *thread);
/* CPython-argument forms: NULL operands are omitted arguments; 0 True,
 * 1 False (not acquired / timed out), -1 with the exception raised. */
int64_t   py_threading_lock_acquire_args(PyObject *lock, PyObject *blocking, PyObject *timeout);
int64_t   py_threading_lock_locked(PyObject *lock);
int64_t   py_threading_rlock_acquire_vthread(PyObject *lock);
int64_t   py_threading_event_wait_args(PyObject *event, PyObject *timeout);
PyObject *py_threading_semaphore_new_args(PyObject *value, int64_t bounded);
int64_t   py_threading_semaphore_acquire_args(PyObject *sem, PyObject *blocking, PyObject *timeout);
int64_t   py_threading_semaphore_release_args(PyObject *sem, PyObject *n);
int64_t   py_threading_thread_join_args(PyObject *thread, PyObject *timeout);

/* ---- INCREF/DECREF compatibility -------------------------------------- */
void py_incref(PyObject *o);
void py_decref(PyObject *o);

/* Negative means type-predicate versions saturated and must not be cached. */
extern int64_t pcc_object_type_epoch;

/* ---- None -------------------------------------------------------------- */
extern PyObject *const py_None;
extern PyObject *const py_NotImplemented;
extern PyObject *const py_Ellipsis;

/* ---- Bool -------------------------------------------------------------- */
extern PyObject *const py_True;
extern PyObject *const py_False;
PyObject *py_bool_from_bit(int b);           /* b: 0 or 1 */

/* ---- Tagged int (fast path) + bignum (slow path) ---------------------- */
/* Tagged: low bit = 1 means tagged int; real value is (val >> 1).
 * Non-tagged: regular PyObject* with PY_TYPE_INT header. */
PyObject *py_int_from_i64(int64_t v);
int64_t   py_int_to_i64(PyObject *o, int *overflow);   /* returns 0 on overflow */
int64_t   py_int_to_i64_lane(PyObject *o, int *overflow); /* raises OverflowError on overflow */
/* For a value whose type is not proven: another type raises TypeError. */
int64_t   py_int_to_i64_checked(PyObject *o, int *overflow);
PyObject *py_int_add(PyObject *a, PyObject *b);
PyObject *py_int_sub(PyObject *a, PyObject *b);
PyObject *py_int_mul(PyObject *a, PyObject *b);
PyObject *py_int_floordiv(PyObject *a, PyObject *b);   /* Python floor semantics */
PyObject *py_int_truediv(PyObject *a, PyObject *b);    /* returns float */
PyObject *py_int_mod(PyObject *a, PyObject *b);        /* Python sign semantics */
PyObject *py_int_pow(PyObject *a, PyObject *b);
PyObject *py_int_pow_mod(PyObject *base, PyObject *exp, PyObject *mod);  /* 3-arg pow */
PyObject *py_int_isqrt(PyObject *n);  /* math.isqrt: bignum floor sqrt */
PyObject *py_int_neg(PyObject *a);
PyObject *py_int_and(PyObject *a, PyObject *b);
PyObject *py_int_or(PyObject *a, PyObject *b);
PyObject *py_int_xor(PyObject *a, PyObject *b);
PyObject *py_int_shl(PyObject *a, PyObject *b);
PyObject *py_int_shr(PyObject *a, PyObject *b);
int       py_int_cmp(PyObject *a, PyObject *b);        /* -1, 0, 1 */
PyObject *py_int_format_hex(PyObject *o, int64_t width, int64_t zero_pad);
PyObject *py_int_format_decimal(PyObject *o, int64_t width, int64_t zero_pad, int64_t comma);
/* bin()/hex()/oct() builtins: base-prefixed string ("0b101"/"0xff"/"0o10"). */
PyObject *py_builtin_bin(PyObject *o);
PyObject *py_builtin_hex(PyObject *o);
PyObject *py_builtin_oct(PyObject *o);
/* ``callable(x)`` builtin: returns py_True/py_False. A tagged int, None, or
 * any non-callable type tag yields False; PY_TYPE_FUNC/CLASS/WEAKREF and any
 * instance whose class defines ``__call__`` yield True. */
PyObject *py_builtin_callable(PyObject *o);
/* ``int(str)`` / ``int(str, base)`` — returns a tagged or heap int
 * matching strtoll(); on parse error, returns NULL. Base 0 auto-
 * detects 0x / 0o / 0b prefixes. Use base 10 for Python's default. */
PyObject *py_int_from_cstr(const char *s, int base);
PyObject *py_int_from_cstr_or_raise(const char *s, int base);  /* ValueError on invalid */
PyObject *py_obj_as_int_object(PyObject *o, int base);  /* int(o[,base]) -> object */
PyObject *py_obj_as_int_object_args(PyObject *o, PyObject *base); /* NULL base means omitted */

/* ---- Float ------------------------------------------------------------- */
PyObject *py_float_from_f64(double v);
double    py_float_to_f64(PyObject *o);
double    py_float_to_f64_checked(PyObject *o);
double    py_float_value_of(PyObject *o);  /* float(x): str-aware (parses) */
PyObject *py_float_add(PyObject *a, PyObject *b);
PyObject *py_float_sub(PyObject *a, PyObject *b);
PyObject *py_float_mul(PyObject *a, PyObject *b);
PyObject *py_float_round_ndigits(double v, int64_t ndigits);
double    pcc_float_round_fixed_f64(double v, int64_t ndigits);
PyObject *py_float_format_fixed(PyObject *o, int64_t precision);
PyObject *py_float_repr_shortest(PyObject *o);
int64_t   py_float_is_integer(PyObject *o);     /* float.is_integer() -> bool */
/* float.fromhex(s): parse a hexadecimal floating-point string (optional 0x
 * prefix, 'p' binary exponent) exactly like CPython float.fromhex; raises
 * ValueError on a malformed string and OverflowError when out of range. */
PyObject *py_float_fromhex(PyObject *text);
/* ... sub, mul, div, mod, pow, neg, cmp ... */

/* ---- Complex ----------------------------------------------------------- */
PyObject *py_complex_new(double real, double imag);
PyObject *py_complex_real(PyObject *o);
PyObject *py_complex_imag(PyObject *o);
PyObject *py_complex_add(PyObject *a, PyObject *b);
PyObject *py_complex_sub(PyObject *a, PyObject *b);
PyObject *py_complex_mul(PyObject *a, PyObject *b);
PyObject *py_complex_div(PyObject *a, PyObject *b);
/* base ** exp; mirrors CPython _Py_c_pow. Raises ZeroDivisionError for
 * 0 ** (negative or complex power); returns NULL after py_raise. */
PyObject *py_complex_pow(PyObject *a, PyObject *b);
PyObject *py_complex_neg(PyObject *a);
PyObject *py_complex_conjugate(PyObject *a);
PyObject *py_complex_abs(PyObject *a);  /* returns a float (magnitude) */
/* complex(x) (NULL x: complex()) and complex(real, imag) (NULL real: 0),
 * as CPython's complex_new: str, __complex__, __float__/__index__. */
PyObject *py_complex_from_object(PyObject *value);
PyObject *py_complex_from_parts(PyObject *real, PyObject *imag);
PyObject *py_complex_repr(PyObject *a); /* "(re+imj)"; str==repr for complex */

/* ---- Bytes / bytearray / memoryview ------------------------------------ */
PyObject *py_bytes_new(const char *data, int64_t byte_len);
PyObject *py_bytearray_from_obj(PyObject *o);
PyObject *py_bytes_from_obj(PyObject *o);
PyObject *py_memoryview_new(PyObject *o);
int64_t py_text_codec_id(PyObject *encoding);
int64_t py_text_decode_codec_id(PyObject *encoding);  /* bytes.decode's LookupError text */
int64_t py_list_sort_keyed(PyObject *list, PyObject *key, int64_t reverse);  /* 0, or -1 with an exception */
int64_t py_list_sort_by_keys(PyObject *values, PyObject *keys, int64_t reverse);  /* likewise; sorts values by the parallel keys */
int64_t py_text_error_id(PyObject *errors);
PyObject *py_text_encode_ids(PyObject *text, int64_t codec, int64_t errors);
PyObject *py_text_decode(const char *data, int64_t count, int64_t codec, int64_t errors);
int64_t py_text_decode_buffer(const char *data, int64_t count, int64_t codec,
                              int64_t errors, int64_t final, void *result);
int64_t py_text_decode_buffer_spans(const char *data, int64_t count, int64_t codec,
                                    int64_t errors, int64_t final, void *result,
                                    void *spans);
PyObject *py_bytes_decode(PyObject *o);
PyObject *py_bytes_decode_utf8_surrogateescape(PyObject *o);
PyObject *py_bytes_decode_utf8_ignore(PyObject *o);
PyObject *py_bytes_decode_with_encoding(PyObject *o,
                                        PyObject *encoding,
                                        PyObject *errors);
PyObject *py_bytes_hex(PyObject *o);    /* bytes.hex() -> lowercase hex str */
PyObject *py_bytes_upper(PyObject *o);
PyObject *py_bytes_lower(PyObject *o);
PyObject *py_bytes_strip(PyObject *o);
PyObject *py_bytes_lstrip(PyObject *o);
PyObject *py_bytes_rstrip(PyObject *o);
PyObject *py_bytes_getitem(PyObject *o, PyObject *k);
PyObject *py_bytes_slice(PyObject *o, PyObject *lo, PyObject *hi, PyObject *step);
PyObject *py_bytes_concat(PyObject *a, PyObject *b);
PyObject *py_bytes_join(PyObject *sep, PyObject *list); /* bytes/bytearray sep, list|tuple of bytes-like */
PyObject *py_bytes_repeat(PyObject *src, int64_t count);
PyObject *py_bytes_maketrans(PyObject *x, PyObject *y);
PyObject *py_bytes_translate(PyObject *src, PyObject *table);
PyObject *py_bytes_fromhex(PyObject *text);
PyObject *py_bytes_replace(PyObject *src, PyObject *old, PyObject *new_value);
int64_t   py_bytes_len(PyObject *o);
/* Compiler-owned fixed-length signed-i64 buffer helpers.  The value remains
 * an exact immutable bytes object; these helpers own its canonical little-
 * endian layout and the ordered Python-int scalar fallback. */
PyObject *py_i64_buffer_new(int64_t element_count);
int64_t   py_i64_buffer_set_item(PyObject *buffer, int64_t index,
                                 PyObject *value);
PyObject *py_i64_buffer_get_item(PyObject *buffer, int64_t index);
const char *py_i64_buffer_data(PyObject *buffer); /* borrowed while pinned */
int64_t   py_i64_buffer_layout_version(PyObject *buffer);
int64_t   py_i64_buffer_version(PyObject *buffer);
PyObject *py_i64_buffer_dot_scalar(PyObject *left, PyObject *right,
                                   int64_t expected_count);
int64_t   py_guarded_loop_counter_add(int64_t counter, int64_t delta);
int64_t   py_guarded_loop_counter_get(int64_t counter);
int64_t   py_bytes_find(PyObject *src, PyObject *needle);
int64_t   py_bytes_find_from(PyObject *src, PyObject *needle, PyObject *start);
int64_t   py_bytes_find_range(PyObject *src, PyObject *needle, int64_t start, int64_t end);
int64_t   py_bytes_rfind(PyObject *src, PyObject *needle);
int64_t   py_bytes_count(PyObject *src, PyObject *needle);
PyObject *py_bytes_split(PyObject *src, PyObject *sep);
PyObject *py_bytes_partition(PyObject *src, PyObject *sep);
/* Mutate the existing bytearray. Return a new reference to None, or NULL on error. */
PyObject *py_bytearray_extend(PyObject *o, PyObject *iterable);
PyObject *py_bytearray_append(PyObject *o, PyObject *item);
PyObject *py_bytearray_insert(PyObject *o, PyObject *index, PyObject *item);
PyObject *py_bytearray_pop(PyObject *o, PyObject *index);
void      py_bytearray_reverse(PyObject *o);
int64_t   py_bytearray_setitem(PyObject *o, PyObject *k, PyObject *v);
int64_t   py_bytearray_del_slice(PyObject *o, PyObject *lo, PyObject *hi, PyObject *step);

/* ---- Str --------------------------------------------------------------- */
PyObject *py_str_new(const char *utf8, int64_t byte_len);
int64_t   py_str_len(PyObject *s);             /* in codepoints */
int64_t   py_str_byte_len(PyObject *s);        /* in UTF-8 bytes */
/* Compiler-only exact ASCII 40-bit polynomial, or -1 for codepoint fallback. */
int64_t   pcc_compiler_ascii_text_bucket(PyObject *s);
const char *py_str_utf8(PyObject *s);          /* borrowed, NUL-terminated */
const char *pcc_capi_str_utf8_pinned(PyObject *s);
int64_t   py_str_ord(PyObject *s);             /* first codepoint, -1 on empty/invalid */
int64_t   py_str_ord_at_i64(PyObject *s, int64_t i); /* codepoint at index, -1 invalid */
int64_t   py_str_byte_at_i64(PyObject *s, int64_t i); /* raw UTF-8 byte, -1 invalid */
PyObject *py_str_latin1_encode(PyObject *s);
PyObject *py_str_utf8_encode(PyObject *s);
PyObject *py_str_encode_with_encoding(PyObject *s, PyObject *encoding, PyObject *errors);
PyObject *py_str_byte_slice_i64(PyObject *s, int64_t lo, int64_t hi);
PyObject *py_str_concat(PyObject *a, PyObject *b);
/* The parts of an f-string, three to six of them; NULL ends the list. */
PyObject *py_str_concat_parts(PyObject *a, PyObject *b, PyObject *c,
                              PyObject *d, PyObject *e, PyObject *f);
PyObject *py_str_repeat(PyObject *s, PyObject *n);
PyObject *py_str_slice(PyObject *s, PyObject *lo, PyObject *hi, PyObject *step);
PyObject *py_str_index(PyObject *s, PyObject *i);    /* returns single-char str */
int64_t py_str_codepoint_at(PyObject *s, int64_t idx); /* code point of s[idx], -1 + IndexError */
int64_t py_str_contains_codepoint(PyObject *t, int64_t cp); /* c in t for one-char c */
int64_t   py_str_eq(PyObject *a, PyObject *b);
int64_t   py_str_contains(PyObject *s, PyObject *sub);
int64_t   py_str_find(PyObject *s, PyObject *sub);   /* -1 if not found */
int64_t   py_str_rfind(PyObject *s, PyObject *sub);  /* -1 if not found */
/* find/rfind with codepoint start/end window (CPython ADJUST_INDICES) */
int64_t   py_str_find_range(PyObject *s, PyObject *sub,
                            int64_t start, int64_t end);   /* -1 if not found */
int64_t   py_str_rfind_range(PyObject *s, PyObject *sub,
                             int64_t start, int64_t end);  /* -1 if not found */
PyObject *py_str_upper(PyObject *s);
PyObject *py_str_lower(PyObject *s);
PyObject *py_str_capitalize(PyObject *s);
PyObject *py_str_swapcase(PyObject *s);
PyObject *py_str_title(PyObject *s);
PyObject *py_str_casefold(PyObject *s);
PyObject *py_str_expandtabs(PyObject *s, int64_t tabsize);
PyObject *py_str_rpartition(PyObject *s, PyObject *sep);
PyObject *py_str_translate(PyObject *s, PyObject *table);  /* dict {ord:ord|str|None} */
PyObject *py_str_maketrans1(PyObject *x);                  /* str.maketrans(dict) */
PyObject *py_str_maketrans(PyObject *x, PyObject *y);      /* {ord(x[i]):ord(y[i])} */
PyObject *py_str_maketrans3(PyObject *x, PyObject *y, PyObject *z); /* plus z -> None */
PyObject *py_textwrap_dedent(PyObject *s);
PyObject *py_str_strip(PyObject *s);
PyObject *py_str_split(PyObject *s, PyObject *sep);  /* returns list */
PyObject *py_str_split_maxsplit(PyObject *s, PyObject *sep, int64_t maxsplit);
PyObject *py_str_join(PyObject *sep, PyObject *list);
PyObject *py_str_replace(PyObject *s, PyObject *old, PyObject *replacement);
PyObject *py_str_replace_count(PyObject *s, PyObject *old, PyObject *replacement, int64_t maxreplace);
int64_t   py_str_startswith(PyObject *s, PyObject *prefix);
int64_t   py_str_endswith(PyObject *s, PyObject *suffix);
int64_t   py_str_tailmatch_range(PyObject *s, PyObject *needle,
                                int64_t start, int64_t end, int64_t suffix);
PyObject *py_chr_from_i64(int64_t codepoint);
PyObject *py_json_loads(PyObject *text);
/* Private AST sidecar parser: NEW dict / NEW None (unsupported) / NULL + error. */
PyObject *pcc_json_try_loads_owned_ast(PyObject *text);
PyObject *py_json_dumps(PyObject *obj);
PyObject *py_json_dumps_ex(PyObject *obj, int64_t sort_keys);
PyObject *py_copy_copy(PyObject *o);
PyObject *py_copy_deepcopy(PyObject *o);
PyObject *py_os_urandom(PyObject *n);

/* ---- List -------------------------------------------------------------- */
PyObject *py_list_new(int64_t initial_capacity);
PyObject *py_list_from_static_items(PyObject *const *items, int64_t count);
/* Move distinct, registered owning roots into an empty output root.
 * Sources are stable root addresses; successful construction empties them. */
int64_t py_list_from_owned_roots(void *sources, int64_t count, void *output);
void      py_list_append(PyObject *lst, PyObject *item);
/* Stable traced sources, or a proven permanent item slot; mask bits 0/1 mark
 * borrowed list/item slots. The call retains the item without consuming it. */
void py_list_append_from_slots(void *list_slot, void *item_slot, int64_t borrowed_mask);
/* Borrowed-item append for compiler-proven fresh native instances.  This is
 * not ownership transfer: the caller keeps and releases its owned ref. */
void      py_list_append_fresh_native_instance(PyObject *lst, PyObject *item);
PyObject *py_list_get(PyObject *lst, int64_t i);     /* new ref */
PyObject *py_list_getitem(PyObject *lst, int64_t i); /* a[i]; IndexError if OOB */
/* A value typed list or dict may be an instance of a subclass
 * (py_typed_containers.py). A loop reads the NEW source one of these gives
 * through py_list_loop_item or py_list_loop_i64, up to NULL or 0. */
PyObject *py_list_loop_source(PyObject *value);
PyObject *py_dict_loop_source(PyObject *value);
PyObject *py_dict_loop_keys(PyObject *source);
/* The live views of an exact dict (py_dict_view.py): kind 0 keys, 1 values,
 * 2 items. py_dict_walk is iter() of the view without making it. */
PyObject *py_dict_view_new(PyObject *mapping, int64_t kind);
PyObject *py_dict_walk(PyObject *mapping, int64_t kind);
PyObject *py_list_loop_item(PyObject *source, int64_t i);
int64_t   py_list_loop_i64(PyObject *source, int64_t i, int64_t *output);
PyObject *py_list_items_source(PyObject *value);     /* NEW exact list of its items */
int64_t   py_list_get_i64(PyObject *lst, int64_t i); /* borrowed typed-int fast path */
int64_t   py_list_get_i64_nonnegative(PyObject *lst, int64_t i); /* non-negative typed-int fast path */
void      py_list_set(PyObject *lst, int64_t i, PyObject *item);
void py_list_set_from_owned_root(PyObject *lst, int64_t i, void *source_slot, void *owned_flag);
PyObject *py_list_get_for_frame(PyObject *lst, int64_t i); /* GC0 moves; GC1-4 retain. Private frames only. */
int64_t   py_list_setitem(PyObject *lst, int64_t i, PyObject *item); /* a[i]=v; IndexError if OOB */
int64_t   py_list_len(PyObject *lst);
PyObject *py_list_slice(PyObject *lst, PyObject *lo, PyObject *hi, PyObject *step);
int64_t   py_list_set_slice(PyObject *lst, PyObject *lo, PyObject *hi, PyObject *step, PyObject *replacement);
int64_t   py_list_del_slice(PyObject *lst, PyObject *lo, PyObject *hi, PyObject *step);
PyObject *py_list_concat(PyObject *a, PyObject *b);
PyObject *py_list_copy(PyObject *src);
PyObject *py_list_repeat(PyObject *src, int64_t count);
void      py_list_extend(PyObject *a, PyObject *b);
void      py_list_insert(PyObject *lst, int64_t i, PyObject *item);
PyObject *py_list_pop(PyObject *lst, int64_t i);
void      py_list_remove(PyObject *lst, PyObject *item);
void      py_list_clear(PyObject *lst);
void      py_obj_clear(PyObject *obj);
int64_t   py_list_contains(PyObject *lst, PyObject *item);
int64_t   py_list_index(PyObject *lst, PyObject *item);
int64_t   py_list_index_range(PyObject *lst, PyObject *item,
                              int64_t start, int64_t end);
int64_t   py_list_count(PyObject *lst, PyObject *item);
void      py_list_reverse(PyObject *lst);

/* ---- Dict -------------------------------------------------------------- */
PyObject *py_dict_new(void);
PyObject *py_dict_new_presized(int64_t expected_items);
PyObject *py_dict_from_static_pairs(PyObject *const *pairs, int64_t count);
void      py_dict_set(PyObject *d, PyObject *k, PyObject *v);
PyObject *py_dict_get(PyObject *d, PyObject *k);     /* new ref; NULL if missing */
PyObject *py_dict_getitem(PyObject *d, PyObject *k); /* d[k]; KeyError if missing */
PyObject *py_dict_fromkeys(PyObject *iterable, PyObject *value);  /* dict.fromkeys */
PyObject *py_dict_get_default(PyObject *d, PyObject *k, PyObject *def);
/* Returns 1 if k is in d, 0 otherwise. int64_t for pcc-Python ABI parity. */
int64_t   py_dict_contains(PyObject *d, PyObject *k);
/* Returns 0 on success, -1 if missing. int64_t for pcc-Python ABI parity. */
int64_t   py_dict_del(PyObject *d, PyObject *k);
/* dict.popitem(): remove+return last (key,value) 2-tuple; KeyError if empty. */
PyObject *py_dict_popitem(PyObject *d);
void      py_dict_clear(PyObject *d);
int64_t   py_dict_len(PyObject *d);
int64_t   py_dict_entries_used(PyObject *d);
/* 0 while d still holds expected items; else -1 with CPython's
   "dictionary changed size during iteration" RuntimeError. */
int64_t   py_dict_watch_check(PyObject *d, int64_t expected);
PyObject *py_dict_entry_key_at(PyObject *d, int64_t i);
PyObject *py_dict_entry_value_at(PyObject *d, int64_t i);
PyObject *py_dict_keys(PyObject *d);                 /* new list ref */
PyObject *py_dict_values(PyObject *d);               /* new list ref */
PyObject *py_dict_items(PyObject *d);                /* new list-of-tuples ref */
void      py_dict_update(PyObject *dst, PyObject *src);

/* ---- Tuple ------------------------------------------------------------- */
PyObject *py_tuple_new(int64_t n);
/* Consume distinct, registered roots into a fresh tuple output: 0 or -1. */
int64_t py_tuple_from_owned_roots(void *sources, int64_t count, void *output);
PyObject *py_tuple_from_static_items(PyObject *const *items, int64_t count);
PyObject *py_tuple_from_list(PyObject *lst);         /* new tuple from list elems */
PyObject *py_tuple_from_splat(PyObject *seq);        /* new tuple from tuple/list/len+getitem seq */
PyObject *py_tuple_loop_source(PyObject *value);     /* NEW exact tuple of a value typed tuple */
void      py_tuple_set_item(PyObject *t, int64_t i, PyObject *item); /* during construction only */
PyObject *py_tuple_get(PyObject *t, int64_t i);      /* new ref */
PyObject *py_tuple_get_known(PyObject *t, int64_t i); /* new ref */
PyObject *py_tuple_getitem(PyObject *t, int64_t i); /* t[i]; IndexError if OOB */
int64_t   py_tuple_len(PyObject *t);
int64_t   py_tuple_count(PyObject *t, PyObject *item);
int64_t   py_tuple_index(PyObject *t, PyObject *item);  /* raises ValueError if absent */
PyObject *py_tuple_concat(PyObject *a, PyObject *b);
PyObject *py_tuple_repeat(PyObject *t, int64_t count);
PyObject *py_tuple_slice(PyObject *t, PyObject *lo, PyObject *hi, PyObject *step);

/* ---- Set --------------------------------------------------------------- */
PyObject *py_set_new(void);
PyObject *py_set_from_iterable(PyObject *src);
void      py_set_add(PyObject *s, PyObject *item);
void      py_set_update(PyObject *dst, PyObject *src);
/* Inputs and empty output are authoritative caller-owned, traced slots. */
int64_t   py_set_call_method_slots(PyObject **receiver_slot, int64_t method,
                                  PyObject **args_slot, PyObject **kwargs_slot,
                                  PyObject **result_slot);
/* Binary algebra borrows its inputs and returns a new owning reference. */
PyObject *py_set_union(PyObject *a, PyObject *b);
PyObject *py_set_intersection(PyObject *a, PyObject *b);
PyObject *py_set_difference(PyObject *a, PyObject *b);
PyObject *py_set_symmetric_difference(PyObject *a, PyObject *b);
/* In-place variants: mutate `dst` to hold the corresponding result and
 * return None-less (void). The receiver identity is preserved so aliases
 * observe the change, matching CPython's set.*_update methods. */
void      py_set_intersection_update(PyObject *dst, PyObject *other);
void      py_set_difference_update(PyObject *dst, PyObject *other);
void      py_set_symmetric_difference_update(PyObject *dst, PyObject *other);
int64_t   py_set_issubset(PyObject *a, PyObject *b);
int64_t   py_set_tables_equal(PyObject *a, PyObject *b);
int64_t   py_set_issuperset(PyObject *a, PyObject *b);
int64_t   py_set_isdisjoint(PyObject *a, PyObject *b);
PyObject *py_set_items(PyObject *s);                 /* new list ref */
PyObject *py_set_pop(PyObject *s);                   /* set.pop(); KeyError if empty */
/* Returns 1 if item is in the set, 0 otherwise. Returns int64_t so the
 * pcc-Python port (py_set.py) emits under pcc's default `int` lowering
 * without a type mismatch. */
int64_t   py_set_contains(PyObject *s, PyObject *item);
int64_t   py_set_contains_hash(PyObject *s, PyObject *item, int64_t hash);
void      py_set_add_hash(PyObject *s, PyObject *item, int64_t hash);
/* Removes item; returns 0 on success, -1 if item not present. */
int64_t   py_set_remove(PyObject *s, PyObject *item);
int64_t   py_set_len(PyObject *s);

/* ---- Generic object ops ----------------------------------------------- */
PyObject *py_obj_call(PyObject *callable, PyObject *args_tuple, PyObject *kwargs_dict);
/* Internal compatibility kernel after slot-based special lookup. Caller
 * holds input address leases through the call and immediately publishes the
 * owned result into an already registered empty slot. These raw signatures
 * are not independently concurrent-safe public entry or return boundaries. */
PyObject *py_obj_call_default(PyObject *callable, PyObject *args_tuple, PyObject *kwargs_dict);
PyObject *py_obj_call_default_sync(PyObject *callable, PyObject *args_tuple, PyObject *kwargs_dict);
/* Ordinary callbacks execute compiler-lifted callees to completion. Explicit
 * continuation callers defer one semantic callee; transparent adapters forward
 * that request only to their actual target, not to unrelated body callbacks. */
PyObject *py_obj_call_sync(PyObject *, PyObject *, PyObject *);
int64_t py_obj_call_context_is_deferred(void);
PyObject *py_obj_call_deferred(PyObject *, PyObject *, PyObject *);
/* Descriptor lookup has already selected method and optional bound receiver.
 * Invoke with defer semantics without allocating another bound-method object. */
PyObject *py_obj_call_method_deferred(PyObject *method, PyObject *receiver, PyObject *args);
PyObject *py_obj_call_forward(PyObject *, PyObject *, PyObject *);
/* Already-bound positional slots, including self; do not rebind */
PyObject *py_func_call_bound_forward(PyObject *, PyObject *);

PyObject *py_obj_call_method1(PyObject *o, const char *name, PyObject *arg);
PyObject *py_obj_add(PyObject *a, PyObject *b);
PyObject *py_obj_abs(PyObject *o);
PyObject *py_obj_mod(PyObject *a, PyObject *b);
PyObject *py_obj_divmod(PyObject *a, PyObject *b);
PyObject *py_str_mod(PyObject *fmt, PyObject *args);
PyObject *py_bytes_mod(PyObject *fmt, PyObject *args);
PyObject *py_weakref_new(PyObject *target, PyObject *callback);
PyObject *py_weakref_call(PyObject *ref);
void      py_weakref_invalidate(PyObject *target);
void      py_dealloc_weakref(PyObject *ref);
PyObject *py_obj_getattr(PyObject *o, const char *name);
/* The `_at` forms take 40 bytes that begin as zero and that only calls of the
 * same form with this name share. The runtime keeps there what it found out
 * about the object's class. */
PyObject *py_obj_getattr_at(PyObject *o, const char *name, void *site);
PyObject *py_obj_getattr_with_default(PyObject *o, PyObject *fallback, const char *name);
const char *py_builtin_attr_name_text(PyObject *name); /* borrowed while name is owned */
PyObject *py_obj_load_method(PyObject *obj, const char *name, PyObject **out_self);
PyObject *py_obj_load_method_at(PyObject *obj, const char *name, PyObject **out_self, void *site);
PyObject *py_obj_call_method(PyObject *method, PyObject *self_obj, PyObject *args);
PyObject *py_obj_call_loaded_method(PyObject *method, PyObject *receiver, PyObject *args,
                                    int64_t has_self);
int64_t py_obj_call_value_roots(void *callable_slot, void *sources, int64_t count, void *result_slot);
int64_t py_obj_call_loaded_method_owned_roots(void *method_slot, void *receiver_slot, void *sources, int64_t count, void *result_slot);
int64_t py_obj_call_vector_borrowed_roots(void *callable_slot, void *receiver_slot, void *sources, int64_t count, void *result_slot, int64_t loaded_method);
PyObject *py_obj_call_method_kwargs(PyObject *method, PyObject *self_obj, PyObject *args, PyObject *kwargs);
PyObject *py_obj_getattr_default(PyObject *o, const char *name);
PyObject *py_obj_getattr_maybe(PyObject *o, const char *name);
PyObject *py_obj_vars(PyObject *o);
/* Native dir publishes a NEW sorted list through registered owning slots. */
int64_t py_obj_dir_slots(PyObject **source_slot, PyObject **result_slot);
int64_t   py_obj_setattr(PyObject *o, const char *name, PyObject *v);
int64_t   py_obj_setattr_at(PyObject *o, const char *name, PyObject *v, void *site);
int64_t   py_obj_delattr(PyObject *o, const char *name);
/* object.__setattr__ and object.__delattr__, then type's: no __setattr__ or
 * __delattr__ of the object's own class is asked. */
int64_t   py_obj_generic_setattr(PyObject *o, const char *name, PyObject *value);
int64_t   py_obj_generic_delattr(PyObject *o, const char *name);
int64_t   py_type_generic_setattr(PyObject *cls, const char *name, PyObject *value);
int64_t   py_type_generic_delattr(PyObject *cls, const char *name);
/* Make a class a frozen dataclass. `names` lists its fields, each between
 * spaces. */
int64_t   py_class_freeze_fields(PyObject *cls, const char *names);
PyObject *py_obj_type_name(PyObject *o);
PyObject *py_type_builtin(PyObject *o);
PyObject *py_builtin_type_for_tag(int64_t tag);
int64_t py_builtin_type_class_tag(PyObject *value);
PyObject *py_obj_getitem(PyObject *o, PyObject *k);
PyObject *py_obj_getitem_i64(PyObject *o, int64_t idx);
/* Raising subscript entry points for frontend ``o[k]`` / ``o[i]``: the
 * getitem primitives above stay silent-NULL for internal callers. */
PyObject *py_obj_subscript(PyObject *o, PyObject *k);
PyObject *py_obj_subscript_i64(PyObject *o, int64_t idx);
int64_t   py_obj_setitem(PyObject *o, PyObject *k, PyObject *v);
int64_t   py_obj_setitem_i64(PyObject *o, int64_t idx, PyObject *v);
int64_t   py_obj_delitem(PyObject *o, PyObject *k);
/* User syntax wrappers retain the primitive status APIs above. */
int64_t   py_obj_assign_subscript(PyObject *o, PyObject *k, PyObject *v);
int64_t   py_obj_delete_subscript(PyObject *o, PyObject *k);
int64_t   py_obj_len(PyObject *o);
/* The length a __len__ method's NEW result stands for, which it consumes; 0
 * with an exception when that is no length (or `result` is NULL). */
int64_t   py_user_len_result(PyObject *result);
int64_t   py_obj_contains(PyObject *container, PyObject *item);
/* Traced private slots; exact strings return 0/1, others require leased dispatch. */
int64_t   py_obj_contains_builtin_rooted(PyObject **container, PyObject **item);
PyObject *py_str_splitlines(PyObject *s);
PyObject *py_str_splitlines_keepends(PyObject *s, int keepends);
PyObject *py_str_lstrip(PyObject *s);
PyObject *py_str_rstrip(PyObject *s);
PyObject *py_str_strip_chars(PyObject *s, PyObject *chars);
PyObject *py_str_lstrip_chars(PyObject *s, PyObject *chars);
PyObject *py_str_rstrip_chars(PyObject *s, PyObject *chars);
int64_t   py_str_count(PyObject *s, PyObject *sub);
int64_t   py_str_count_range(PyObject *s, PyObject *sub,
                             PyObject *start, PyObject *end);
int64_t   py_str_isdigit(PyObject *s);
int64_t   py_str_isalpha(PyObject *s);
int64_t   py_str_isspace(PyObject *s);
int64_t   py_str_isalnum(PyObject *s);
int64_t   py_str_isupper(PyObject *s);
int64_t   py_str_islower(PyObject *s);
int64_t   py_str_isascii(PyObject *s);        /* all bytes < 0x80 (empty True) */
int64_t   py_str_isidentifier(PyObject *s);   /* XID_Start or _, then XID_Continue */
int64_t   py_str_isprintable(PyObject *s);    /* ASCII printable [0x20,0x7E] */
int64_t   py_str_isnumeric(PyObject *s);
int64_t   py_str_isdecimal(PyObject *s);
int64_t   py_str_istitle(PyObject *s);
int64_t   py_str_index_of(PyObject *s, PyObject *sub);  /* find(); ValueError if absent */
int64_t   py_str_rindex_of(PyObject *s, PyObject *sub); /* rfind(); ValueError if absent */
/* index/rindex with codepoint start/end window; ValueError if absent */
int64_t   py_str_index_of_range(PyObject *s, PyObject *sub,
                                int64_t start, int64_t end);
int64_t   py_str_rindex_of_range(PyObject *s, PyObject *sub,
                                 int64_t start, int64_t end);
/* ``sorted(x)`` — returns a new list with elements of ``x`` in
 * py_obj_eq / py_int_cmp order. ``x`` must be any py_obj_len /
 * py_obj_getitem-friendly container. Only numeric / string
 * element types order correctly; mixed types fall back to
 * py_obj_hash order (stable but not Python-equivalent). */
PyObject *py_obj_sorted(PyObject *x);
/* Slot inputs remain rooted; successful output is a NEW owning reference. */
int64_t py_obj_sorted_slots(PyObject **source_slot, PyObject **key_slot,
                            PyObject **compare_slot, int64_t reverse,
                            PyObject **result_slot);
/* Truth-convert reverse after iterable snapshot, before key callbacks. */
int64_t py_obj_sorted_reverse_slots(PyObject **source_slot, PyObject **key_slot,
                                    PyObject **compare_slot, PyObject **reverse_slot,
                                    PyObject **result_slot);
/* Registered owning inputs; distinct empty output. Returns 0 or -1. */
PyObject *py_obj_mul_values(PyObject *a, PyObject *b);
int64_t py_obj_mul_slots(PyObject **left_owner, PyObject **right_owner,
                         PyObject **output_owner);
/* int64_t returns for pcc-Python ABI parity (default-int lowering). */
int64_t   py_obj_truthy(PyObject *o);                /* 0 or 1 */
int64_t   py_obj_type_tag(PyObject *o);
PyObject *py_param_annotation_check(PyObject *value, int64_t expected, int64_t allow_none,
                                    const char *function_name, const char *param_name);
int64_t   py_obj_eq(PyObject *a, PyObject *b);       /* identity-or-equality for containers */
int64_t   py_obj_eq_value(PyObject *a, PyObject *b); /* direct Python value equality */
int64_t   py_obj_ne_value(PyObject *a, PyObject *b); /* != by the selected __ne__ */
int64_t   py_int_compare(PyObject *a, PyObject *b, int64_t op); /* int-annotated a <op> b */
/* Traced private input slots; 0/1 for exact primitives, -1 requires leases.
 * op uses rich-compare codes (0,1,2,4,5); != negates the equality result. */
int64_t   py_obj_compare_builtin_rooted(PyObject **left, PyObject **right, int64_t op);
#define PY_OBJ_CMP_UNORDERED 2
/* int (or bool) against a double by exact value, as CPython's
 * float_richcompare: -1 / 0 / 1, or PY_OBJ_CMP_UNORDERED when f is NaN. */
int64_t   py_int_f64_cmp(PyObject *o, double f);
PyObject *py_obj_min_max(PyObject *iterable, int64_t want_max);  /* min/max over iterable */
PyObject *py_obj_min_max_slots(void *sources, int64_t count, int64_t want_max);
int64_t   py_obj_lt(PyObject *a, PyObject *b);
int64_t   py_obj_le(PyObject *a, PyObject *b);
int64_t   py_obj_gt(PyObject *a, PyObject *b);
int64_t   py_obj_ge(PyObject *a, PyObject *b);
int64_t   py_obj_hash(PyObject *o);
int64_t   py_obj_index_i64(PyObject *o);
int64_t   py_index_i64_checked(PyObject *o);
/* Authoritative registered owning caller roots, never addresses of raw copies.
 * index_slots publishes one NEW integer in a distinct empty output; 0/-1 status.
 * checked_slots returns the scalar with TLS exception on failure/overflow. */
int64_t   py_obj_index_slots(PyObject **receiver_slot, PyObject **result_slot);
/* Container narrowing raises IndexError; __index__ callback errors survive. */
int64_t   py_obj_index_i64_slots(PyObject **receiver_slot);
int64_t   py_index_i64_checked_slots(PyObject **receiver_slot);
int64_t   py_slice_index_i64(PyObject *o, int64_t default_value);
PyObject *py_obj_repr(PyObject *o);
PyObject *py_obj_ascii(PyObject *o);
PyObject *py_obj_str(PyObject *o);
int64_t   py_obj_isinstance(PyObject *o, PyObject *cls);
int64_t   py_obj_isinstance_any(PyObject *o, PyObject **classes, int64_t count);
int64_t   py_obj_issubclass(PyObject *derived, PyObject *cls);
PyObject *py_obj_iter(PyObject *o);
/* Compiler-private nonsuspending loop, cursor is a raw i64 local. */
PyObject *py_obj_private_for_begin(PyObject *o, int64_t *cursor);
PyObject *py_obj_private_for_next(PyObject **owner_slot, int64_t *cursor);
PyObject *py_obj_next(PyObject *it);
/* Consumer entry: NULL may be ordinary exhaustion without an exception.
 * StopIteration from a user/generator/wrapper path must still be consumed. */
PyObject *py_obj_iter_next(PyObject *it);
/* py_obj_iter_next for the iterator that a loop made of a range itself. */
PyObject *py_range_iter_next(PyObject *iterator);
/* py_obj_next, or py_obj_iter_next with quiet_exhaustion, with the waits of
   py_gen_step. */
PyObject *py_obj_next_step(PyObject *it, int64_t quiet_exhaustion, int64_t *waits);
/* iter(callable, sentinel): callable-iterator over the existing PY_TYPE_ITER
 * object. Returns a new reference to a callable-iterator that yields
 * callable() until a result compares equal to sentinel. */
PyObject *py_iter_callable_new(PyObject *callable, PyObject *sentinel);

/* User-defined protocol / dunder dispatch helpers. These are exposed so the
 * C runtime and pcc-Python runtime ports can share one ABI surface. */
PyObject *py_user_str_dispatch(PyObject *o);
PyObject *py_user_repr_dispatch(PyObject *o);
int64_t   py_user_hash_dispatch(PyObject *o, int64_t *handled);
int64_t   py_user_eq_dispatch(PyObject *a, PyObject *b);
int64_t   py_user_order_dispatch(PyObject *a, PyObject *b, int64_t op);
PyObject *py_user_iter_dispatch(PyObject *o);
PyObject *py_user_next_dispatch(PyObject *o);
int64_t py_async_has_next(PyObject *iterator);
PyObject *py_builtin_aiter_call(PyObject *iterable);
PyObject *py_builtin_anext(PyObject *iterator);
PyObject *py_obj_async_iter(PyObject *o);
PyObject *py_obj_async_next(PyObject *iterator);
PyObject *py_user_matmul_dispatch(PyObject *a, PyObject *b);

PyObject *py_call_merge_posargs(PyObject *base_tuple, PyObject *star_args);
PyObject *py_call_merge_kwargs(PyObject *base_kwargs, PyObject *star_kwargs);
PyObject *py_zip_star(PyObject *rows);
PyObject *py_obj_call_splat(PyObject *callable,
                            PyObject *base_args,
                            PyObject *star_args,
                            PyObject *base_kwargs,
                            PyObject *star_kwargs);
PyObject *py_module_attrs_dict(const char *module_name, int64_t create);
int64_t   py_module_attr_set(const char *module_name,
                             const char *attr_name,
                             PyObject *value);
PyObject *py_module_attr_get(const char *module_name, const char *attr_name);
/* Existing callers supply two zero-initialized words, namespace and key. */
PyObject *py_module_attr_get_site(void *site, const char *module_name,
                                  const char *attr_name);
/* One zero-initialized cell per (module, attribute), shared by all reads. */
typedef struct {
    int64_t attrs;
    int64_t key;
    int64_t place;
} PccModuleAttrSite;
PyObject *py_module_attr_get_site_indexed(PccModuleAttrSite *site,
                                          const char *module_name,
                                          const char *attr_name);
int64_t   py_module_import_star(const char *module_name,
                                PyObject *source_module);
int64_t   py_compiled_module_register_init(const char *module_name,
                                           void *init_fn);
/* The same for a module of the pcc package that belongs to the library:
 * importing it runs no initializer of the packages around it. */
int64_t   py_compiled_module_register_component(const char *module_name,
                                                void *init_fn);
/* Make the program's module, whose namespace is named storage,
 * sys.modules["__main__"]. Returns 0, or -1 with an exception. */
int64_t   py_main_module_publish(const char *storage);
PyObject *py_main_module(void);
/* The same for a program that can run its module by itself, as
 * multiprocessing's children do: main registers the module's code and starts
 * it, unless py_main_module_run ran it under another __name__. file is None
 * after that. */
void      py_main_module_register(const char *storage, const char *file, void *code);
int64_t   py_main_module_start(void);
PyObject *py_main_module_name(void);
PyObject *py_main_module_file(void);
PyObject *py_main_module_run(PyObject *name);
/* __package__ and __spec__ of the program's module. Both are None for a file.
 * For a module that -m runs, the import system makes the spec from its name,
 * and its packages run first.
 * A relative import first asks whether its level stays in the package. */
PyObject *py_main_module_package(void);
PyObject *py_main_module_spec_name(void);
void      py_main_module_describe(const char *storage);
int64_t   py_main_module_relative_import(int64_t level);
/* Raise ModuleNotFoundError for the module name. parent is NULL, or the
 * module that would hold it and is not a package. */
void      py_raise_module_not_found(const char *name, const char *parent);
/* An initializer asks first how it runs again: 0 not at all, 1 with the
 * globals it has (importlib.reload), 2 without them; 3 asks for the module's
 * source file, a constant C string or NULL. */
int64_t   py_compiled_module_runs_again(const char *module_name);
void      py_compiled_module_note_file(const char *module_name, const char *file);
/* What an import statement gives. The finders of the import system answer
 * once the program has started one (pcc/stdlib/_imp.py). */
PyObject *py_compiled_module_import_by_name(const char *module_name);
/* The module of this program with the name, past the import system. */
PyObject *py_linked_module_import(const char *module_name);
int64_t   py_import_system_start(PyObject *find_and_load);
int64_t   py_import_system_started(void);
/* 0 for a module the program does not have, 1 before its code ran, 2 after. */
int64_t   py_linked_module_state(const char *module_name);
PyObject *py_linked_module_names(void);
PyObject *py_linked_module_file(const char *module_name);
/* A new module object with the globals of a module whose code did not run
 * yet, and the run of a linked module's code for a module object. */
PyObject *py_linked_module_new(const char *module_name);
int64_t   py_linked_module_exec(const char *module_name, PyObject *module, int64_t reload);
/* Run the guarded top-init of each '.'-prefix parent package of module_name
 * (CPython imports parents before the child; in-progress parents return
 * early, keeping partial-module semantics). Returns 0, or -1 with an
 * exception set. */
int py_compiled_module_ensure_parent_packages(const char *module_name);
PyObject *py_builtin_import(PyObject *name, PyObject *fromlist);
PyObject *py_builtin_import_call(PyObject *name, PyObject *globals, PyObject *locals,
                                 PyObject *fromlist, PyObject *level);
/* Import statements. ``importer`` is the module that runs one, ``name`` the
 * module as written, ``absolute`` its whole name, ``fromlist`` the imported
 * names on lines of their own or NULL. ``level`` counts the leading dots, plus
 * 256 outside functions. py_import_replaced: NEW result of a replaced
 * builtins.__import__, or NULL. py_import_unlinked: NEW module, for one that
 * the program does not have; ``form`` is 0 for "import a.b", 1 for "import a.b
 * as c", 2 for "from a.b import c". py_import_member: NEW value of that c. */
int32_t py_import_set_original(PyObject *function);
PyObject *py_import_replaced(const char *importer, const char *name,
                             const char *fromlist, int64_t level);
PyObject *py_import_unlinked(const char *importer, const char *name,
                             const char *absolute, const char *fromlist,
                             int64_t level, int64_t form);
PyObject *py_import_member(PyObject *module, const char *name);
/* The global __spec__ or __loader__ of a module, NEW: importing _imp, when the
 * program has it, gives them to every module. py_import_attributes_missing
 * does that import and returns whether the attribute is worth another look. */
PyObject *py_module_import_attribute(const char *module_name, const char *name);
int64_t py_import_attributes_missing(const char *name);
PyObject *py_module_attr_value_or_default(PyObject **slot,
                                          PyObject *default_value);
int64_t   py_module_attr_del(const char *module_name, const char *attr_name);
int64_t   py_module_attr_len(const char *module_name);
/* Embedders register an already-linked PyInit before importing by name.
 * The exact full name is copied. Identical registration is idempotent. */
int pcc_register_linked_extension(const char *module_name, PyObject *(*init_fn)(void));
PyObject *py_native_extension_import(const char *module_name, const char *path);
PyObject *py_native_extension_import_by_name(const char *module_name);
/* The same without the import system, and the file that a name finds. */
PyObject *py_native_extension_load(const char *module_name, const char *path);
PyObject *py_native_extension_path(const char *module_name);

/* ---- Native function objects -------------------------------------------- */
/* A pcc-native function value. `entry` has ABI:
 *
 *     PyObject *entry(PyObject *captures_tuple, PyObject *args_tuple)
 *
 * Codegen synthesizes that adapter around the real typed FuncDef ABI, so the
 * runtime does not need to know the function's concrete parameter types.
 */
PyObject *py_func_new(void *entry, PyObject *captures_tuple);
/* 1 if the root `slot` holds an unbound function object whose native entry
 * is `entry`, the body a caller can then call directly. */
int64_t py_func_slot_has_native_entry(PyObject **slot, void *entry);
/* 1 if `obj.name` is a plain method of the live class whose native entry is
 * `entry`. Answers from recorded resolutions only and runs no user code. */
int64_t py_obj_method_has_native_entry(PyObject *obj, const char *name, void *entry);
int64_t py_obj_method_has_native_entry_at(PyObject *obj, const char *name, void *entry, void *site);
/* 1 if `obj.name` is a property of the live class whose getter's native entry
 * is `entry`, under the same terms. */
int64_t py_obj_property_has_native_getter(PyObject *obj, const char *name, void *entry);
/* `obj.name` and `obj.name = value` for any object, fast when `name` is a
 * stored field of its class. `name` must be an immutable image constant: its
 * address identifies it. The getter returns a new reference or NULL, and the
 * setter a negative status, as py_obj_getattr and py_obj_setattr do. */
PyObject *py_obj_get_declared_field(PyObject *obj, const char *name);
int64_t py_obj_set_declared_field(PyObject *obj, const char *name, PyObject *value);
/* object.__setattr__ with the same immutable name requirement. */
int64_t py_obj_generic_set_declared_field(PyObject *obj, const char *name, PyObject *value);
PyObject *py_func_new_named(void *entry, PyObject *captures_tuple, const char *name);
/* Borrow evaluated authoritative inputs. Output must be distinct, registered
 * and empty. It may own NEW even on failure; caller must clean it up. */
int64_t py_func_new_signature_slots(
    PyObject **captures_slot, PyObject **signature_slot, void *entry,
    const char *name, PyObject **output_slot
);
/* Borrows the authoritative callable owner and preserves pending errors. */
int64_t py_func_init_metadata_slots(
    PyObject **callable_slot, const char *module_name, const char *qualname
);
/* One capture-free callable from a static signature descriptor, with its
 * metadata, optional immortal docstring, role flag and definition cache.
 * Output follows py_func_new_signature_slots. */
int64_t py_func_new_static_def(
    void *entry, const char *name, const void *signature_desc,
    const char *module_name, const char *qualname, PyObject *doc,
    int64_t role, PyObject **cache, PyObject **output_slot
);
/* Record a compiled function's static vector-call descriptor
 * `{PyObject *(*entry)(PyObject **frame), int64_t arity}`. The frame is a
 * registered root array: inner captures, then `arity` positional arguments. */
void py_func_set_vector_entry(PyObject *fn, const void *descriptor);
/* Canonical builtin function values return one owner; the cache is a traced
 * global root shared by all compiled modules. */
PyObject *py_builtin_function_value(void *entry, const char *name);
/* Publish a compiled wrapper as the one builtin function of `module` named
 * `name` (sys.exit), cached under `key`; returns the published owner. */
PyObject *py_builtin_function_publish_in(PyObject *candidate, const char *module,
                                         const char *name, const char *key);
PyObject *py_builtin_abs_entry(PyObject *captures_tuple, PyObject *args_tuple);
PyObject *py_func_new_bound(
    void *entry,
    PyObject *captures_tuple,
    const char *name,
    PyObject *self_obj
);
int64_t py_func_attach_code_metadata(
    PyObject *func,
    PyObject *signature,
    const char *name
);
PyObject *py_func_get_code_metadata(PyObject *func);
PyObject *py_func_get_defaults_metadata(PyObject *func);
extern PyObject *py_func_code_class_cache;
PyObject *py_func_call(PyObject *callable, PyObject *args_tuple);
PyObject *py_func_call_kwargs(
    PyObject *callable,
    PyObject *args_tuple,
    PyObject *kwargs
);
PyObject *py_instance_bind_method(PyObject *method, PyObject *self, const char *name);
/* Owned override result; NULL/no error means use default type construction. */
PyObject *py_class_metaclass_call(PyObject *cls, PyObject *args, PyObject *kwargs);
/* Authoritative slot call entry: every non-NULL source/output slot is an
 * already registered owning root and output starts empty. Status 0 is
 * success/absence; negative is failure. handled is 0 only for absent special
 * lookup and 1 for selection or error, independent of an old TLS exception.
 * Success transfers one owned reference into result_slot before cleanup.
 * NULL argument slot pointers denote empty positional/keyword arguments. */
int64_t py_obj_special_call_slots(PyObject **receiver_slot, const char *name,
    PyObject **args_slot, PyObject **kwargs_slot, PyObject **result_slot,
    int64_t *handled);
int64_t py_obj_call_slots(PyObject **callable_slot, PyObject **args_slot,
    PyObject **kwargs_slot, PyObject **result_slot);
int64_t py_obj_call_slots_sync(PyObject **callable_slot, PyObject **args_slot,
    PyObject **kwargs_slot, PyObject **result_slot);
/* Foreign-base initializers consume authoritative owning root addresses.
 * from_class_slot records super(From, receiver), including implicit super.
 * Return 0 on success, negative on failure; initialization returns None. */
int64_t py_builtin_super_validate_slots(PyObject **receiver_slot,
                                       PyObject **from_class_slot);
int64_t py_dict_subclass_init_slots(PyObject **receiver_slot,
    PyObject **from_class_slot, PyObject **args_slot, PyObject **kwargs_slot);
int64_t py_exception_subclass_init_slots(PyObject **receiver_slot,
    PyObject **from_class_slot, PyObject **args_slot, PyObject **kwargs_slot);
int64_t py_dict_set_slots(PyObject **dict_slot, PyObject **key_slot,
    PyObject **value_slot);
int64_t py_dict_update_slots(PyObject **dict_slot, PyObject **source_slot);
/* Dictionary displays accept mappings only. Later values replace earlier ones. */
int64_t py_dict_merge_mapping_slots(PyObject **dict_slot, PyObject **source_slot);
int64_t py_dict_setdefault_slots(PyObject **dict_slot, PyObject **key_slot,
    PyObject **default_slot, PyObject **result_slot);
/* Read-only lookup: retaining result publication into an EMPTY caller root;
 * all input/output slots remain registered through callbacks and cleanup. */
int64_t py_dict_get_default_slots(PyObject **dict_slot, PyObject **key_slot,
    PyObject **default_slot, PyObject **result_slot);
PyObject *py_property_new(PyObject *fget, PyObject *fset, PyObject *fdel);
PyObject *py_classmethod_new(PyObject *func);
PyObject *py_staticmethod_new(PyObject *func);
PyObject *py_slice_new(PyObject *start, PyObject *stop, PyObject *step);
/* isinstance(x, slice): 1 if x is a slice instance, else 0. */
int64_t   py_obj_is_slice(PyObject *o);

/* ---- Native generator objects ------------------------------------------ */
PyObject *py_gen_frame_new(int64_t slot_count); /* fixed-size, None-filled list frame */
/* GC0 private generator storage; other collectors return a list frame. */
PyObject *py_gen_inline_frame_new(int64_t slot_count);
PyObject *py_gen_inline_frame_new_sized(int64_t slot_count, int64_t scalar_words);
PyObject *py_gen_from_inline_frame(void *resume, PyObject *frame);
int64_t py_gen_frame_len(PyObject *frame);
/* Compiler-private fixed-size frames: caller owns the frame, every slot is
 * a managed object, tagged value or NULL. Get returns NEW; take moves the
 * slot's owner out and leaves NULL; set retains. GC1-4 use the ordinary
 * list operations and their existing barriers. */
PyObject *py_gen_frame_get(PyObject *frame, int64_t index);
PyObject *py_gen_frame_take(PyObject *frame, int64_t index);
/* Try 2..16 consecutive cells. outputs must be empty, disjoint caller-owned
 * root slots registered before entry and kept registered after return.
 * Returns 1 after consuming every cell, 0 without consuming any. On 0 the
 * caller reloads its frame root before the original scalar take sequence. */
int64_t py_gen_frame_take_group(PyObject *frame, int64_t start, int64_t count,
                                PyObject **outputs);
void      py_gen_frame_set(PyObject *frame, int64_t index, PyObject *value);
/* Try replacing 2..16 consecutive NULL/tagged-int/actual-None cells with None.
 * Heap-owned ranges decline. Caller keeps a live frame owner.
 * Returns 1 after every cell is replaced, 0 with all cells
 * unchanged. On 0 reload the caller root and retain the serial setter/error
 * sequence. Managed generator terminal lowering may try this primitive. */
int64_t py_gen_frame_clear_group(PyObject *frame, int64_t start, int64_t count);
/* Empty the cells from start on in a frame its factory just filled with None. */
void      py_gen_frame_empty_from(PyObject *frame, int64_t start);
/* Save compiler-owned, rooted local slots. Returns 0 without mutation when
 * the collector/frame is not eligible; callers retain their ordinary path. */
int64_t py_gen_frame_save(PyObject *frame, void *slot_addresses, int64_t slot_count);
PyObject *py_gen_new(void *resume, PyObject *frame);
PyObject *py_gen_completed(PyObject *value); /* owned completed continuation */
PyObject *py_gen_take_completed(PyObject *gen); /* borrowed value, NULL if not ready */
PyObject *py_gen_run_may_park_sync(PyObject *gen); /* new ref, NULL on error */
void      py_gen_set_may_park(PyObject *gen);
int64_t   py_gen_is_may_park(PyObject *gen);
/* A source generator is data, even when its body carries MAY_PARK. */
int64_t   py_gen_is_continuation(PyObject *gen);
PyObject *py_gen_next(PyObject *gen);
PyObject *py_gen_send(PyObject *gen, PyObject *value);
PyObject *py_gen_throw(PyObject *gen, PyObject *exc);
PyObject *py_gen_close(PyObject *gen);
void      py_gen_finalize(PyObject *gen);
int64_t   py_gen_finalize_from_dealloc(PyObject *gen);
int64_t   py_gen_close_preserving_exception(PyObject *gen);
/* Deliver a virtual thread's cancellation: raise GeneratorExit once in the
   suspended generator and let its cleanup suspend again. Returns the value it
   suspended with, or NULL with GeneratorExit or the cleanup's error pending.
   The child form passes an unwinding parent's pending exit to the child it was
   driving; any other throw closes that child first and returns NULL. */
PyObject *py_gen_unwind(PyObject *gen);
PyObject *py_gen_unwind_child(PyObject *parent, PyObject *child);
/* Resume a generator for a function that can wait while its body waits in a
   virtual thread. *waits is 1 after such a step; the caller then waits too and
   steps the generator again with that 1. Every other step stores 0 and throws
   exc, or sends value when exc is NULL. py_gen_next, py_gen_send and
   py_gen_throw end a generator that waits with a RuntimeError. */
PyObject *py_gen_step(PyObject *gen, PyObject *value, PyObject *exc, int64_t *waits);
PyObject *py_gen_take_send(PyObject *gen);
int64_t   py_gen_state(PyObject *gen);
void      py_gen_set_state(PyObject *gen, int64_t state);
void      py_gen_set_done(PyObject *gen);
/* A pending StopIteration that leaves the body of a generator (coroutine 0)
   or of a coroutine (nonzero) becomes a RuntimeError. */
void      py_gen_convert_stop(int64_t coroutine);
int64_t   py_gen_is_done(PyObject *gen);
PyObject *py_gen_finish(PyObject *gen, PyObject *value);

/* ---- Native coroutine shell objects ------------------------------------ */
PyObject *py_coroutine_new(const char *name);
PyObject *py_coroutine_new_native(const char *name, void *entry, PyObject *captures_tuple, PyObject *args_tuple);
PyObject *py_coroutine_new_resumable(const char *name, void *entry, PyObject *captures_tuple, PyObject *args_tuple);
PyObject *py_coroutine_send(PyObject *coro, PyObject *value, PyObject *error);
PyObject *py_coroutine_bound_method(PyObject *coro, int64_t operation);
/* Original throw arguments use the generator's traced send slot. */
int64_t py_coroutine_has_throw_arguments(PyObject *gen);
PyObject *py_coroutine_take_throw_arguments(PyObject *gen);
PyObject *py_await_throw_arguments(PyObject *iterator, PyObject *args);
PyObject *py_await_iterator(PyObject *awaitable);
PyObject *py_await_step(PyObject *iterator, PyObject *value, PyObject *error);
/* A compiled await may consume an owned return value with *returned = 1.
 * A yielded owner or an exception has *returned = 0. */
PyObject *py_await_step_direct(PyObject *iterator, PyObject *value, PyObject *error, int64_t *returned);
/* py_await_step with the waits of py_gen_step. */
PyObject *py_yield_from_step(PyObject *iterator, PyObject *value, PyObject *error, int64_t *waits);
PyObject *py_coroutine_run(PyObject *coro);
PyObject *py_coroutine_close(PyObject *coro);
PyObject *py_coroutine_class(void);
int64_t   py_coroutine_is_done(PyObject *coro);
PyObject *py_coroutine_get_result(PyObject *coro);
PyObject *py_await(PyObject *awaitable);
PyObject *py_asyncio_sleep(PyObject *delay);
PyObject *py_coroutine_get_args(PyObject *coro);
int64_t   py_asyncio_fd_relay(PyObject *fd1_in_obj, PyObject *fd1_out_obj,
                              PyObject *fd2_in_obj, PyObject *fd2_out_obj);
PyObject *py_asyncio_fd_relay_step(PyObject *fd1_in_obj, PyObject *fd1_out_obj,
                                   PyObject *fd2_in_obj, PyObject *fd2_out_obj,
                                   PyObject *active_mask_obj);
PyObject *py_asyncio_fd_relay_step_last_progress(void);
PyObject *py_asyncio_io_waitset_backend(void);
PyObject *py_continuation_class(void);
PyObject *py_continuation_new(const void *frame_map, PyObject **slots, void *resume_pc);
PyObject *py_continuation_new_typed(const void *frame_map, PyObject **slots, void *resume_pc);
int64_t   py_continuation_mount(PyObject *cont, PyObject **slots_out);
int64_t   py_continuation_unmount(PyObject *cont, PyObject **slots_in, void *resume_pc);
int64_t   py_continuation_is_mounted(PyObject *cont);
void     *py_continuation_resume_pc(PyObject *cont);
int64_t   py_continuation_resume_abi(PyObject *cont);
int64_t   py_continuation_slot_count(PyObject *cont);
PyObject *py_continuation_get_slot(PyObject *cont, int64_t index);
int64_t   py_continuation_set_slot(PyObject *cont, int64_t index, PyObject *value);
PyObject *py_virtual_thread_new(PyObject *continuation);
PyObject *py_virtual_thread_current(void);
int64_t   py_virtual_thread_current_identity(void);
/* Dealloc cascades: any thread inside one / deaths queued by any thread. */
int64_t   pcc_dealloc_cascade_active(void);
int64_t   pcc_dealloc_trash_pending(void);
/* Whether a freeing note of `o` ran between begin and end (24-byte record). */
void      pcc_gc_free_watch_begin(void *record, PyObject *o);
int64_t   pcc_gc_free_watch_end(void *record);
int64_t   py_virtual_thread_resume_generator(PyObject *vthread, PyObject *continuation);
int64_t   py_virtual_thread_start(PyObject *vthread);
int64_t   py_virtual_thread_park(PyObject *vthread);
int64_t   py_virtual_thread_unpark(PyObject *vthread);
int64_t   py_virtual_thread_sleep(PyObject *vthread, int64_t delay_ms);
int64_t   py_virtual_thread_cancel(PyObject *vthread);
int64_t   py_virtual_thread_cancel_requested(PyObject *vthread);
int64_t   py_virtual_thread_cancel_complete(PyObject *vthread);
int64_t   py_virtual_thread_cancel_timer(PyObject *vthread);
int64_t   py_virtual_thread_poll_timers(void);
int64_t   py_virtual_thread_timer_count(void);
int64_t   py_virtual_thread_block_on_fd(PyObject *vthread, int64_t fd, int64_t events, int64_t timeout_ms);
/* Register without a synchronous poll; returns 0 parked or -1 on failure.
 * Readiness before/during registration must still wake the task. */
int64_t   py_virtual_thread_wait_on_fd(PyObject *vthread, int64_t fd, int64_t events, int64_t timeout_ms);
int64_t   py_virtual_thread_poll_io(int64_t timeout_ms);
int64_t   py_virtual_thread_io_wait_count(void);
int64_t   py_virtual_thread_io_wait_active(void);
/* Sequential TCP resource generations are scheduler-owned.  Successful
 * operation/close begin calls retain the scheduler mutex until the matching
 * end, making validation plus one nonblocking syscall atomic with close/reuse.
 * The generation-aware park validates and registers under the same mutex. */
int64_t   py_virtual_thread_io_resource_register(int64_t fd);
int64_t   py_virtual_thread_io_resource_generation(int64_t fd);
int64_t   py_virtual_thread_io_resource_operation_begin(int64_t fd, int64_t generation);
void      py_virtual_thread_io_resource_operation_end(void);
int64_t   py_virtual_thread_io_resource_close_begin(int64_t fd);
int64_t   py_virtual_thread_block_on_fd_generation(PyObject *vthread, int64_t fd, int64_t generation, int64_t events, int64_t timeout_ms);
/* Sequential nonblocking TCP. Observe status: 0=progress, 1=would-block,
 * 2=EOF, 3=connected; negative values carry a pending exception. */
int64_t   py_virtual_thread_tcp_listen(PyObject *host, PyObject *port, int64_t backlog);
int64_t   py_virtual_thread_tcp_accept_observe(int64_t listener_fd, int64_t generation, int64_t *output_fd);
int64_t   py_virtual_thread_tcp_register_accepted(int64_t fd);
int64_t   py_virtual_thread_tcp_connect_start(PyObject *host, PyObject *port, int64_t *output_fd);
int64_t   py_virtual_thread_tcp_connect_observe(int64_t fd, int64_t generation);
PyObject *py_virtual_thread_tcp_recv_observe(int64_t fd, int64_t generation, int64_t max_bytes, int64_t *output_status);
int64_t   py_virtual_thread_tcp_send_observe(int64_t fd, int64_t generation, PyObject *data, int64_t offset, int64_t *output_count);
int64_t   py_virtual_thread_tcp_close(int64_t fd);
int64_t   py_virtual_thread_tcp_close_quiet(int64_t fd);
int64_t   py_virtual_thread_tcp_deadline(int64_t timeout_ms);
int64_t   py_virtual_thread_tcp_remaining(int64_t deadline_ms);
int64_t   py_virtual_thread_tcp_raise_timeout(void);
enum {
    PCC_VTHREAD_IO_BACKEND_POLL = 0,
    PCC_VTHREAD_IO_BACKEND_KQUEUE = 1,
    PCC_VTHREAD_IO_BACKEND_EPOLL = 2
};
enum {
    PCC_VTHREAD_OUTCOME_PENDING = 0,
    PCC_VTHREAD_OUTCOME_RETURNED = 1,
    PCC_VTHREAD_OUTCOME_RAISED = 2,
    PCC_VTHREAD_OUTCOME_CANCELLED = 3
};
enum {
    PCC_VTHREAD_WAIT_NONE = 0,
    PCC_VTHREAD_WAIT_TIMER = 1,
    PCC_VTHREAD_WAIT_IO_READ = 2,
    PCC_VTHREAD_WAIT_IO_WRITE = 3,
    PCC_VTHREAD_WAIT_JOIN = 4,
    PCC_VTHREAD_WAIT_CHANNEL_SEND = 5,
    PCC_VTHREAD_WAIT_CHANNEL_RECV = 6,
    PCC_VTHREAD_WAIT_CHANNEL_SELECT2 = 7
};
int64_t   py_virtual_thread_io_backend(void);
int64_t   py_virtual_thread_pin_enter(PyObject *vthread, const char *reason);
int64_t   py_virtual_thread_pin_leave(PyObject *vthread);
int64_t   py_virtual_thread_pin_count(PyObject *vthread);
int64_t   py_virtual_thread_pinned_count(void);
int64_t   py_virtual_thread_pin_event_count(void);
PyObject *py_virtual_thread_poll_ready(void);
int64_t   py_virtual_thread_ready_count(void);
enum {
    PCC_VTHREAD_NODE_READY = 0,
    PCC_VTHREAD_NODE_WAITER = 1,
    PCC_VTHREAD_NODE_TIMER = 2,
    PCC_VTHREAD_NODE_IO = 3
};
enum {
    PCC_VTHREAD_POOL_ALLOCATIONS = 0,
    PCC_VTHREAD_POOL_REUSES = 1,
    PCC_VTHREAD_POOL_CACHED = 2
};
int64_t   py_virtual_thread_node_pool_stat(int64_t family, int64_t metric);

enum {
    PCC_VTHREAD_CHANNEL_KIND_CORE = 0,
    PCC_VTHREAD_CHANNEL_KIND_SENDER = 1,
    PCC_VTHREAD_CHANNEL_KIND_RECEIVER = 2
};
enum {
    PCC_VTHREAD_CHANNEL_MODE_MPSC = 0,
    PCC_VTHREAD_CHANNEL_MODE_ONESHOT = 1
};
enum {
    PCC_VTHREAD_CHANNEL_SEND_RECEIVER_CLOSED = 0,
    PCC_VTHREAD_CHANNEL_SEND_ACCEPTED = 1,
    PCC_VTHREAD_CHANNEL_SEND_ERROR = -1
};
enum {
    PCC_VTHREAD_CHANNEL_RECV_VALUE = 1,
    PCC_VTHREAD_CHANNEL_RECV_SENDER_CLOSED = 2,
    PCC_VTHREAD_CHANNEL_RECV_RECEIVER_CLOSED = 3
};
enum {
    PCC_VTHREAD_CHANNEL_SELECT_LEFT = 0,
    PCC_VTHREAD_CHANNEL_SELECT_RIGHT = 1
};
#define PCC_VTHREAD_CHANNEL_MAX_CAPACITY 1048576LL

/* Tokio-inspired bounded channel ABI.  Constructors return their public
 * endpoint tuple; endpoint accessors and receive/select result helpers return
 * ordinary pcc objects.  Begin returns -1 on error, zero when the virtual
 * thread was parked, and one for an immediate terminal result. */
PyObject *py_virtual_thread_channel_mpsc(int64_t capacity);
PyObject *py_virtual_thread_channel_oneshot(void);
PyObject *py_virtual_thread_channel_sender_clone(PyObject *sender);
int64_t   py_virtual_thread_channel_send_begin(
    PyObject *vthread,
    PyObject *sender,
    PyObject *value
);
int64_t   py_virtual_thread_channel_send_result(PyObject *vthread);
int64_t   py_virtual_thread_channel_recv_begin(
    PyObject *vthread,
    PyObject *receiver
);
PyObject *py_virtual_thread_channel_recv_result(PyObject *vthread);
int64_t   py_virtual_thread_channel_close_sender(PyObject *sender);
int64_t   py_virtual_thread_channel_close_receiver(PyObject *receiver);
int64_t   py_virtual_thread_channel_select2_begin(
    PyObject *vthread,
    PyObject *receiver0,
    PyObject *receiver1
);
PyObject *py_virtual_thread_channel_select2_result(PyObject *vthread);
/* Fixed-capacity production scheduler-effect trace. Reset/read are intended
 * for quiescent diagnostics and gates; recording itself is allocation-free. */
enum {
    PCC_VTHREAD_EFFECT_ROOT_ENTER = 1,
    PCC_VTHREAD_EFFECT_ROOT_LEAVE = 2,
    PCC_VTHREAD_EFFECT_READY_ENQUEUE = 3,
    PCC_VTHREAD_EFFECT_START = 4,
    PCC_VTHREAD_EFFECT_PARK = 5,
    PCC_VTHREAD_EFFECT_UNPARK = 6,
    PCC_VTHREAD_EFFECT_RESUME = 7,
    PCC_VTHREAD_EFFECT_TIMER_PARK = 8,
    PCC_VTHREAD_EFFECT_TIMER_WAKE = 9,
    PCC_VTHREAD_EFFECT_IO_PARK = 10,
    PCC_VTHREAD_EFFECT_IO_WAKE = 11,
    PCC_VTHREAD_EFFECT_CANCEL_TIMER = 12,
    PCC_VTHREAD_EFFECT_CANCEL_IO = 13,
    PCC_VTHREAD_EFFECT_COMPLETE = 14,
    PCC_VTHREAD_EFFECT_FAIL = 15,
    PCC_VTHREAD_EFFECT_CANCEL_COMPLETE = 16
};
int64_t   py_virtual_thread_effect_reset(void);
int64_t   py_virtual_thread_effect_count(void);
int64_t   py_virtual_thread_effect_dropped(void);
int64_t   py_virtual_thread_effect_kind_at(int64_t index);
int64_t   py_virtual_thread_effect_detail_at(int64_t index);
int64_t   py_virtual_thread_effect_root_delta_at(int64_t index);
int64_t   py_virtual_thread_effect_state_at(int64_t index);
int64_t   py_virtual_thread_carrier_count(void);
int64_t   py_virtual_thread_carrier_steal_count(void);
int64_t   py_virtual_thread_run_once(void);
int64_t   py_virtual_thread_run_until_idle(int64_t max_steps);
int64_t   py_virtual_thread_run_carrier_pool(int64_t carrier_count, int64_t max_steps);
int64_t   py_virtual_thread_carrier_pool_start(int64_t carrier_count);
/* Have a pool run while an ordinary thread waits for virtual threads: >0
   started here, 0 already running, -1 not possible now, -2 on a system that
   starts no thread. release stops a claimed pool unless carrier_pool_start
   took it over. */
int64_t   py_virtual_thread_carrier_pool_claim(int64_t carrier_count);
int64_t   py_virtual_thread_carrier_pool_release(void);
int64_t   py_virtual_thread_carrier_pool_stop(void);
int64_t   py_virtual_thread_state(PyObject *vthread);
int64_t   py_virtual_thread_complete(PyObject *vthread, PyObject *result);
int64_t   py_virtual_thread_fail(PyObject *vthread, PyObject *exception);
int64_t   py_virtual_thread_join_ready(PyObject *vthread, PyObject *target);
int64_t   py_virtual_thread_join(PyObject *vthread, PyObject *target);
PyObject *py_virtual_thread_join_result(PyObject *vthread);
PyObject *py_virtual_thread_result(PyObject *vthread);
PyObject *py_virtual_thread_exception(PyObject *vthread);
int64_t   py_virtual_thread_outcome(PyObject *vthread);
PyObject *py_task_new(PyObject *coro);
PyObject *py_task_step(PyObject *task);
int64_t   py_task_is_done(PyObject *task);
void      py_task_set_result(PyObject *task, PyObject *result);
void      py_task_set_waiter(PyObject *task, PyObject *waiter);
PyObject *py_task_get_coro(PyObject *task);
PyObject *py_task_get_result(PyObject *task);
PyObject *py_task_get_waiter(PyObject *task);
int64_t py_context_check(PyObject *manager);
PyObject *py_context_enter(PyObject *manager);
int64_t   py_context_exit(PyObject *manager, PyObject *exc_type, PyObject *exc, PyObject *tb);
PyObject *py_obj_format(PyObject *o, PyObject *spec);

/* ---- File I/O ---------------------------------------------------------- */
PyObject *py_file_open(PyObject *path, PyObject *mode);
PyObject *py_file_open_options(PyObject *path, PyObject *mode, PyObject *encoding,
                               PyObject *errors, PyObject *newline);
PyObject *py_file_fdopen_function(void);
PyObject *py_file_fspath(PyObject *path);
PyObject *py_os_open_function(void);
PyObject *py_os_close_function(void);
PyObject *py_os_pwrite_function(void);
PyObject *py_os_ftruncate_function(void);
PyObject *py_os_mkdir_function(void);
PyObject *py_file_fdopen_options(PyObject *descriptor, PyObject *mode, PyObject *encoding,
                                PyObject *errors, PyObject *newline, int64_t closefd,
                                int64_t buffering);
void      py_file_close_checked(PyObject *file);
PyObject *py_file_read_all(PyObject *file);
PyObject *py_file_read(PyObject *file, int64_t limit);
PyObject *py_file_write(PyObject *file, PyObject *text);
void      py_file_close(PyObject *file);
/* readline/seek/tell/flush mirror CPython's file-object surface. ``limit``
 * < 0 means "no size limit". seek/tell positions are byte offsets; whence
 * follows os.SEEK_SET/CUR/END (0/1/2). All four raise ValueError("I/O
 * operation on closed file.") on a closed file and return NULL; callers
 * must check py_err_occurred(). */
PyObject *py_file_readline(PyObject *file, int64_t limit);
PyObject *py_file_seek(PyObject *file, int64_t offset, int64_t whence);
PyObject *py_file_tell(PyObject *file);
PyObject *py_file_flush(PyObject *file);
PyObject *py_file_fileno(PyObject *file);
PyObject *py_file_readlines(PyObject *file);
PyObject *py_file_writelines(PyObject *file, PyObject *lines);
/* Attribute load on a file object (``closed`` and bound methods); NULL
 * without an exception when ``name`` is not a file attribute. */
PyObject *py_file_getattr(PyObject *file, const char *name);
/* type(f): 0 TextIOWrapper, 1 BufferedReader, 2 BufferedWriter,
 * 3 BufferedRandom. */
int64_t   py_file_type_kind(PyObject *file);
/* sys.stdin / sys.stdout / sys.stderr (fd 0/1/2) as values; NEW ref. */
PyObject *py_sys_stream_object(int64_t fd);
/* time.perf_counter_ns / monotonic_ns / time_ns (NEW int). */
PyObject *py_time_perf_counter_ns(void);
PyObject *py_time_monotonic_ns(void);
PyObject *py_time_time_ns(void);
/* fn.__qualname__ when set, else __name__ (NEW str). */
PyObject *py_func_display_name(PyObject *fn);
/* NEW original function for a managed native bound-method wrapper, or NULL
 * without an exception for other callables. Never returns raw native code. */
PyObject *py_bound_method_function(PyObject *bound);
/* f(**a, **b) keyword merge with CPython's duplicate-key TypeError. */
PyObject *py_call_merge_kwargs_unique(PyObject *base_kwargs, PyObject *star_kwargs);
/* Ordinary calls supply the live callable for qualified duplicate-key errors.
 * Inputs are borrowed; result is NEW or NULL with an exception. Non-string
 * keys survive merging and are validated only after call operands finish. */
PyObject *py_call_merge_kwargs_for_call(PyObject *base_kwargs, PyObject *star_kwargs,
                                      PyObject *callable_obj);
/* After all operands are evaluated: 0 for string keys, -1 with an exception. */
int64_t py_call_validate_kwargs(PyObject *kwargs);
/* Inputs keep an independent counted address lease throughout these calls. */
int64_t py_obj_special_present(PyObject *value, const char *name);
/* 1 when both are native instances whose classes select no __eq__. */
int64_t py_instances_lack_eq(PyObject *a, PyObject *b);
int64_t py_call_require_star_iterable(PyObject *value);
/* print(..., file=<object>): writes through file.write; -1 on error. */
int64_t   py_print_to_file(PyObject *file, PyObject *args_tuple, PyObject *sep,
                           PyObject *end, PyObject *flush);
PyObject *py_fileinput_new(PyObject *files, PyObject *openhook);
PyObject *py_fileinput_readline(PyObject *state);
PyObject *py_fileinput_filename(PyObject *state);
PyObject *py_fileinput_lineno(PyObject *state);
PyObject *py_fileinput_filelineno(PyObject *state);
PyObject *py_fileinput_isfirstline(PyObject *state);
PyObject *py_fileinput_close(PyObject *state);

/* ---- Printing ---------------------------------------------------------- */
void py_print(PyObject *o);                 /* writes repr + "\n" to stdout */
void py_print_many(PyObject *args_tuple, PyObject *sep, PyObject *end);
PyObject *py_sys_stdout_write(PyObject *text);
PyObject *py_sys_stderr_write(PyObject *text);

/* ---- Process startup --------------------------------------------------- */
/* Borrow argc/argv for the lifetime of the program. The runner passes
 * MARKER, ENTRY_MODE, [NATIVE_LAUNCHER,] LOGICAL_ARGV0 after the image name.
 * Only --pcc-internal-python-argv0-v2 supplies NATIVE_LAUNCHER, the reusable
 * sys.executable. The original v1 format and direct runs use the image itself.
 * Neither envelope is part of the application's sys.argv. */
void py_set_program_args(int argc, const char **argv);
int64_t py_program_argc(void);
const char *py_program_argv(int64_t index);
const char *py_program_executable(void);
int32_t py_program_mode(void); /* 0=direct, 1=script, 2=module, 3=-c, 4=stdin */
const char *py_program_module(void); /* what -m runs, else NULL */
void py_process_exit(int64_t code);
const char *py_sys_executable_resolve(void);
PyObject *py_sys_executable_str(void);
PyObject *py_sys_prefix_str(int64_t kind);
PyObject *py_os_getpid(void);
PyObject *py_os_kill(PyObject *pid, PyObject *signal_number);
PyObject *py_subprocess_check_output(PyObject *argv);
int64_t py_process_normalize_wait_status(int64_t status);
int64_t py_subprocess_run(PyObject *argv, int32_t capture_output);
int64_t pcc_worker_process_pool(PyObject *specs, int64_t width);
int64_t pcc_worker_process_start(PyObject *specs, int64_t index);
int64_t pcc_worker_process_poll(int64_t pid);
int64_t pcc_worker_process_stop(int64_t pid);
int64_t pcc_weighted_worker_process_pool(
    PyObject *specs, PyObject *weights, int64_t width, int64_t budget
);
int64_t pcc_chained_worker_process_pool(
    PyObject *specs, PyObject *weights, PyObject *followups,
    PyObject *followup_paths, PyObject *followup_floor,
    int64_t width, int64_t budget
);
int64_t py_subprocess_run_timeout(
    PyObject *argv, int32_t capture_output, int64_t timeout_ms
);
PyObject *py_os_listdir(PyObject *path);
PyObject *py_shlex_split(PyObject *text);
PyObject *py_shutil_which(PyObject *name);
PyObject *py_shutil_which_path(PyObject *name, PyObject *path);
PyObject *py_shutil_rmtree(PyObject *path, int32_t ignore_errors);
PyObject *py_time_monotonic(void);
PyObject *py_time_perf_counter(void);
PyObject *py_time_time(void);
PyObject *py_time_strftime(PyObject *fmt);
PyObject *py_sys_stdin_readline(void);

/* ---- Narrow os.path subset --------------------------------------------- */
/* Native helpers used by the Python frontend for the no-libpython subset of
 * ``os.path``. ``join`` expects a list/tuple of path components and returns
 * a pcc string; ``basename`` returns the last path component; ``exists``
 * returns 0/1. */
/* Borrow key/default for the call; return NEW on hit or miss (including the
 * retained default), or NULL with a pending error. The key must be a str. */
PyObject *py_os_getenv(PyObject *key, PyObject *default_value);
PyObject *py_os_putenv(PyObject *key, PyObject *value);
PyObject *py_os_unsetenv(PyObject *key);
/* os.environ mapping semantics: getitem raises KeyError (carrying the
 * key) when unset and TypeError for non-str keys; setitem requires str
 * key/value (TypeError otherwise) and stores via setenv. getenv returns its
 * retained default on a missing key; putenv keeps its legacy coercion. */
PyObject *py_os_environ_getitem(PyObject *key);
PyObject *py_os_environ_setitem(PyObject *key, PyObject *value);
int32_t   py_os_environ_contains(PyObject *key);
PyObject *py_os_path_join(PyObject *parts);
PyObject *py_os_path_basename(PyObject *path);
PyObject *py_os_path_dirname(PyObject *path);
PyObject *py_os_path_split(PyObject *path);
int       py_os_path_exists(PyObject *path);
int       py_os_path_isabs(PyObject *path);
int       py_os_path_isfile(PyObject *path);
int       py_os_path_islink(PyObject *path);
int       py_os_path_isdir(PyObject *path);
PyObject *py_msvcrt_locking(PyObject *fd, PyObject *mode, PyObject *nbytes);
PyObject *py_os_path_getmtime(PyObject *path);
int64_t py_os_path_stat_fields(PyObject *path, void *output, int64_t operation);
PyObject *py_os_path_getsize(PyObject *path);
PyObject *py_os_path_abspath(PyObject *path);
PyObject *py_os_path_expanduser(PyObject *path);
PyObject *py_os_path_realpath(PyObject *path);
PyObject *py_os_path_commonpath(PyObject *paths);
PyObject *py_os_path_expandvars(PyObject *path);
PyObject *py_os_path_relpath(PyObject *path, PyObject *start);
PyObject *py_os_path_commonprefix(PyObject *paths);
PyObject *py_os_path_splitext(PyObject *path);
PyObject *py_os_path_normcase(PyObject *path);
PyObject *py_os_path_normpath(PyObject *path);
PyObject *py_os_path_splitdrive(PyObject *path);
PyObject *py_os_cpu_count(void);
/* Low-level platform-portable stat classifier — returns 0=missing,
 * 1=regular file, 2=directory, 3=other. The pcc-Python port of
 * py_os_path uses this to keep stat-buffer layout out of the
 * pcc-Python source. */
int32_t   py_path_stat_kind(const char *path);
/* Last-modification time as IEEE-754 seconds-since-epoch double; NaN
 * if stat() fails. Hides struct timespec layout from the pcc-Python
 * port. */
double      py_path_stat_mtime(const char *path);
/* Current working directory as a NUL-terminated cstring. Pointer is
 * borrowed (thread-local static buffer); copy before the next call. */
const char *py_path_getcwd(void);
const char *py_path_realpath(const char *path);
/* Boxed `sys.platform` value — same value Python's sys.platform
 * exposes (e.g. "darwin", "linux"). Picked at C compile time, no
 * libpython dependency. */
PyObject   *py_sys_platform_str(void);
/* `sys.path`: one list for the whole program, made at its first read
 * with the folder of the script as its only entry. */
PyObject   *py_sys_path_list(void);
/* `sys.path = value`. */
void        py_sys_path_set(PyObject *value);
/* Boxed `platform.machine()` value, e.g. "arm64" or "x86_64". */
PyObject   *py_platform_machine_str(void);
/* Boxed `platform.release()` value from uname(2). */
PyObject   *py_platform_release_str(void);
/* Boxed `os.getcwd()` value. NULL if getcwd() fails. */
PyObject   *py_os_getcwd_str(void);
/* Recursive `os.makedirs(path, exist_ok=...)`; raises OSError on failure. */
PyObject   *py_os_makedirs(PyObject *path, int64_t mode, int32_t exist_ok);
/* Durable filesystem mutation helpers used by native persistence code. */
PyObject   *py_os_unlink(PyObject *path);
PyObject   *py_os_rmdir(PyObject *path);
PyObject   *py_os_replace(PyObject *source, PyObject *destination);
PyObject   *py_os_rename(PyObject *source, PyObject *destination);
PyObject   *py_os_chmod(PyObject *path, int64_t mode);
PyObject   *py_os_fsync(int64_t fd);
/* `os.access(path, mode)` — returns 1 (accessible) / 0 (not). */
int32_t     py_os_access(PyObject *path, int32_t mode);
/* `os.write(fd, data)` — writes bytes/str data to fd. Returns number of bytes written. */
int32_t     py_os_write(int32_t fd, PyObject *data);


/* HTTP(S) GET to a file. Borrow the URL and destination strings and,
 * for an explicit request, a list of validated header lines.
 * Returns 0 on success, negative on error. */
int64_t     py_http_download_to_file(PyObject *url, PyObject *dest_path);
int64_t     py_http_request_to_file(PyObject *url, PyObject *dest_path,
                                    PyObject *headers, int64_t timeout_ms);
PyObject   *py_sha256_file_hex(PyObject *path);
PyObject   *py_sha256_file_hex_bounded(PyObject *path, int64_t max_bytes);
PyObject   *py_sha256_bytes_digest(PyObject *data);
const char *py_bytes_data_ptr(PyObject *data);
/* Private hashlib ABI: immutable 144-byte state, bytes input, owned results. */
PyObject   *py_sha256_state_new(void);
PyObject   *py_sha256_state_update(PyObject *state, PyObject *data);
PyObject   *py_sha256_state_digest(PyObject *state);
/* Private hashlib ABI: immutable 112-byte MD5 state, bytes input, owned
 * results. Layout: four little-endian i64 state words at offsets 0/8/16/24,
 * u64 byte count at 32, u64 buffered length at 40, 64-byte block at 48. */
PyObject   *py_md5_state_new(void);
PyObject   *py_md5_state_update(PyObject *state, PyObject *data);
PyObject   *py_md5_state_digest(PyObject *state);
PyObject   *py_md5_bytes_digest(PyObject *data);

/* Block compression for the hash modules (py_hash_blocks.py): a state after
 * the whole blocks of data, PBKDF2's chain, and scrypt's mixing. */
void        pcc_sha256_transform(void *context, const void *block);
void        pcc_md5_transform(void *context, const void *block);
PyObject   *py_hash_blocks(int64_t kind, PyObject *state, PyObject *data, int64_t detail);
PyObject   *py_hash_hmac_iterations(int64_t kind, PyObject *inner, PyObject *outer,
                                    PyObject *value, int64_t count);
PyObject   *py_hash_scrypt_mix(PyObject *block, int64_t n, int64_t r);

/* ---- Exceptions (Phase 3) --------------------------------------------- */

/* Install `exc` as the thread-local current exception. Return-code
 * exception model: py_raise returns normally; callers (codegen-emitted
 * code) must check py_err_occurred() after each call that could raise
 * and branch to an error-handler / function epilogue. */
void py_raise(PyObject *exc);

/* Raise a freshly-created exception object and release the caller-owned
 * temporary reference after py_raise has installed its TLS-owned reference. */
void py_raise_owned(PyObject *exc);

/* Return the active exception (borrowed), or NULL if none is set. */
PyObject *py_current_exception(void);

/* 1 if an exception is currently pending in the TLS slot, else 0.
 * Used by codegen-emitted post-call checks in the return-code model.
 * Returns int64_t so the pcc-Python port (py_exc_tls.py) can emit it
 * under pcc's default `int` lowering without a type mismatch. */
int64_t py_err_occurred(void);

/* Drop the thread-local current-exception slot (decref + NULL). */
void py_clear_exception(void);

/* Allocate a new builtin exception with the given PY_EXC_* tag and
 * message. Returns a new owned reference; tag outside
 * [0, PY_EXC_N_BUILTIN) falls back to Exception. */
PyObject *py_exc_new(int64_t type_tag, const char *msg);

/* Allocate a builtin exception whose primary value/args[0] is an existing
 * PyObject rather than a C string. Used for StopIteration.value. `value` is
 * borrowed; the exception stores its own reference. */
PyObject *py_exc_new_with_value(int64_t type_tag, PyObject *value);

/* OSError/FileNotFoundError positional construction. Borrows args and returns
 * a NEW exception; exact OSError may select an errno-derived builtin class. */
PyObject *py_os_error_new(int64_t type_tag, PyObject *args);

/* Owned UnicodeEncodeError/UnicodeDecodeError with independent args/fields. */
PyObject *py_unicode_decode_error_new(PyObject *args);
PyObject *py_unicode_decode_error_normalize(PyObject *value);
/* Copies caller-stable native bytes before publishing the exception in TLS. */
void py_unicode_decode_error_from_buffer(const char *data, int64_t count,
                                        const char *encoding, int64_t start,
                                        int64_t end, const char *reason);
PyObject *py_unicode_encode_error_new(PyObject *args);
PyObject *py_unicode_encode_error_normalize(PyObject *value);
void py_unicode_encode_error(PyObject *object, const char *encoding,
                             int64_t start, int64_t end, const char *reason);
PyObject *py_unicode_error_get_field(PyObject *error, int64_t index);
int64_t py_unicode_error_set_field(PyObject *error, int64_t index, PyObject *value);
PyObject *py_unicode_error_format(PyObject *error, int64_t repr_mode);

/* Allocate a user-defined exception using a pre-existing class object.
 * `cls` must be a PyClassObject*; `msg` may be NULL. Returns a new
 * owned reference. */
PyObject *py_exc_new_with_class(PyObject *cls, const char *msg);

/* Borrowed reference to the builtin exception class for a PY_EXC_* tag. */
PyClassObject *py_exc_builtin_class(int64_t type_tag);

/* `raise X from Y` chaining: set `exc.__cause__ = cause`. `exc` and
 * `cause` are both borrowed (ref is acquired on cause). Safe to call
 * with cause = NULL (clears existing cause). */
void py_exc_set_cause(PyObject *exc, PyObject *cause);

/* Implicit context chain — used by codegen when `raise Y` fires inside
 * an active `except` clause. `exc.__context__ = context`. */
void py_exc_set_context(PyObject *exc, PyObject *context);
void py_exc_set_implicit_context_slots(void *exception_slot, void *context_slot);

/* Borrowed primary constructor argument (args[0]), which need not be str.
 * Returns NULL for no arguments and never exposes private structured payloads.
 * Use py_obj_str(exc), a NEW reference, for exception display text. */
PyObject *py_exc_get_message(PyObject *exc);
PyObject *py_exc_get_cause(PyObject *exc);
PyObject *py_exc_get_context(PyObject *exc);
int64_t   py_exc_traceback_len(PyObject *exc);

/* Walk `exc`'s class MRO and test whether `type` appears. Either arg
 * may be an exception instance (we auto-project to the class) or a
 * PyClassObject*. Returns 1 on match, 0 otherwise. */
int64_t py_exc_matches(PyObject *exc, PyObject *type);
/* Strict except-clause validation; sets TypeError and returns -1 on error. */
int64_t py_exc_match_handler(PyObject *exc, PyObject *type);

/* Append a PyFrameRecord to the exception's traceback. `func_name`,
 * `filename`, and optional `source_line` are borrowed — the caller must
 * guarantee they outlive the exception (typically static rodata strings
 * emitted by the compiler).  The four-argument entry remains the C-oracle
 * compatibility surface; compiler-emitted frames use the source-aware form. */
void py_exc_append_frame(PyObject *exc,
                         const char *func_name,
                         const char *filename,
                         int32_t line);
/* Append the frame the current exception leaves. `site` is the function's
 * constant record of its name, file and the module's line, source and caret
 * tables; `index` selects the raise site in those tables. */
void py_exc_append_current_frame(const void *site, int32_t index);
void py_exc_append_frame_source(PyObject *exc,
                                const char *func_name,
                                const char *filename,
                                const char *source_line,
                                int32_t line);
/* As py_exc_append_frame_source, with the packed caret line printed under
 * the source line (0 for none; see PyFrameRecord). */
void py_exc_append_frame_carets(PyObject *exc,
                                const char *func_name,
                                const char *filename,
                                const char *source_line,
                                int32_t line,
                                int64_t carets);
/* Move source's frame records to the end of destination's. */
void py_exc_take_frames(PyObject *destination, PyObject *source);

/* Turn a runtime helper's otherwise-silent failure into a RuntimeError and
 * attach an innermost synthetic traceback frame naming the helper.  Existing
 * pending exceptions are preserved unchanged.  `helper_name` must have static
 * storage (the frame borrows it); `message` is copied by py_exc_new. */
PyObject *py_runtime_error_if_unset(const char *helper_name,
                                    const char *message);

/* Format exception traceback-style text and write to stdout. Used by
 * the unhandled-exception handler at program top level. */
void py_exc_print_unhandled(PyObject *exc);

/* The text that the interpreter prints for an exception, for library modules
 * that do not import traceback. `exc` is borrowed; NULL formats as
 * "NoneType: None\n". Returns a new owned PyStrObject reference. */
PyObject *py_exc_traceback_format_exc(PyObject *exc);

/* exc.__traceback__: traceback -> frame -> code objects built from the
 * frame records; NEW reference, None when no frame was recorded. */
PyObject *py_exc_traceback_object(PyObject *exc);

/* Exit status for an uncaught exception (SystemExit code, 130 for
 * KeyboardInterrupt, else 1 after printing the traceback). */
int64_t py_exc_handle_uncaught(PyObject *exc);

/* ---- GC ---------------------------------------------------------------- */
void py_gc_init(void);
int64_t py_gc_collect(void);
void py_gc_track(PyObject *o);
void py_gc_untrack(PyObject *o);
int64_t pcc_gc_tracked_node_pool_cached_count(void);
void pcc_gc_tracked_node_pool_drain(void);
void py_gc_enable(void);
void py_gc_disable(void);
int64_t py_gc_is_enabled(void);
int64_t py_gc_is_tracked(PyObject *o);
int64_t py_gc_is_finalized(PyObject *o);
int64_t py_gc_get_count(int32_t generation);
int64_t py_gc_get_threshold(int32_t generation);
void py_gc_set_threshold(int32_t gen0, int32_t gen1, int32_t gen2);
void py_gc_freeze(void);
void py_gc_unfreeze(void);
int64_t py_gc_get_freeze_count(void);
PyObject *py_gc_get_objects(void);
PyObject *py_gc_get_referents(PyObject *o);
PyObject *py_gc_get_referrers(PyObject *o);

/* ---- Phase 4: CPython C-API fallback ----------------------------------- */
/* Opaque CPython ``PyObject *`` type — distinct from pcc's own PyObject*
 * and exposed as ``void *`` at the codegen ABI boundary. All CPython
 * pointers returned from these helpers own a reference that the caller
 * must release via :c:func:`py_cpy_decref` (the codegen emits the
 * decref when a dyn-typed value falls out of scope). */
void  py_cpy_ensure_init(void);
void *py_cpy_import(const char *name);
void *py_cpy_getattr(void *obj, const char *name);
int   py_cpy_setattr(void *obj, const char *name, void *value);
/* Consume any pending unhandled CPython exception at program exit and
 * return the corresponding process status.
 *
 * - no pending exception: returns 0
 * - SystemExit(None) / SystemExit(0): returns 0 and clears it
 * - SystemExit(n): returns n and clears it
 * - other exceptions: prints via CPython's traceback printer, clears
 *   the error indicator, and returns 1
 */
int   py_cpy_main_exitcode(void);
void *py_cpy_call_noargs(void *callable);
void *py_cpy_call1(void *callable, void *a);
void *py_cpy_call2(void *callable, void *a, void *b);
void *py_cpy_call3(void *callable, void *a, void *b, void *c);
/* Arbitrary-arity call. ``argv[0..n)`` must each own a reference; the
 * callee steals each reference (via PyTuple_SetItem) whether the call
 * succeeds or fails. Returns a new CPython reference, or NULL. */
void *py_cpy_call_argv(void *callable, int64_t n, void **argv);
int64_t py_cpy_len(void *obj);
void   *py_cpy_getitem(void *obj, void *key);
int     py_cpy_setitem(void *obj, void *key, void *value);
int     py_cpy_truthy(void *obj);
void   *py_cpy_iter(void *obj);
void   *py_cpy_iter_next(void *it);

/* J2' boxed cpy handle (PY_TYPE_CPY_HANDLE): generator-frame-safe
 * carrier for an OWNED foreign reference. new() takes ownership;
 * get() borrows; the dealloc hook releases the foreign ref. */
PyObject *py_cpy_handle_new(void *cpy_ref);
void     *py_cpy_handle_get(PyObject *o);
/* Move the one owned foreign reference from `from` to `to`.  `to` may hold
 * the same pointer after a bytewise GC copy, or NULL during rollback. */
void      pcc_cpy_handle_move_owned_ref(PyObject *from, PyObject *to);
void      py_dealloc_cpy_handle(PyObject *o);
void      py_cpy_handle_set_release_fn(void (*fn)(void *));
PyObject *py_cpy_to_pcc_str(void *cpy_obj);
/* Best-effort CPython PyObject* -> pcc PyObject* converter. Handles
 * None/bool/int/float/str/list/tuple/dict/set recursively, preserving aliases
 * and container cycles within one conversion; unsupported foreign objects
 * fall back to index/float/str conversion. Returns a new pcc-owned ref. */
PyObject *py_cpy_to_pcc_obj(void *cpy_obj);
void  py_cpy_decref(void *obj);
void  py_cpy_incref(void *obj);
/* pcc <-> CPython scalar marshalling. */
void   *py_cpy_from_i64(int64_t value);
int64_t py_cpy_to_i64(void *obj);
void   *py_cpy_from_f64(double value);
double  py_cpy_to_f64(void *obj);
void   *py_cpy_from_pccstr(PyObject *s);
/* Universal pcc PyObject → CPython PyObject* converter. Rebuilds lists,
 * tuples, dicts, and sets so CPython APIs receive real CPython containers,
 * and preserves aliases plus mutable-only container cycles within one
 * conversion. Cycles that re-enter a tuple under construction fail closed;
 * PyTuple_SetItem cannot safely publish such a tuple early. Returns NULL on
 * error. Caller owns the new ref. */
void   *py_cpy_from_pcc_obj(PyObject *o);

/* Positional + keyword call. The callee consumes every owned
 * ``argv[0..n_pos)`` reference on every return path (normally by stealing
 * it into the positional tuple), so the caller must not decref it.
 * ``kw_vals`` are borrowed by the keyword dict, so the caller retains ownership.
 * ``kw_names`` are NUL-terminated C strings (static lifetime).
 * Returns a new owned ref or NULL on error. */
void   *py_cpy_call_kw(void *callable,
                       int64_t n_pos, void **argv,
                       int64_t n_kw, const char **kw_names, void **kw_vals);

/* Call ``callable(*args, **kwargs_dict)`` where ``kwargs_dict`` is
 * already a CPython mapping object. The callee consumes every owned
 * positional ref on every return path; ``kwargs_dict`` is borrowed.
 * Returns a new owned ref or NULL on error. */
void   *py_cpy_call_kwdict(void *callable,
                           int64_t n_pos, void **argv,
                           void *kwargs_dict);
/* Like ``py_cpy_call_kwdict``, with additional explicit keywords. The
 * positional refs are always consumed; explicit keyword values and the
 * mapping are borrowed. Duplicate explicit/mapping keys raise TypeError. */
void   *py_cpy_call_kwdict_plus(void *callable,
                                int64_t n_pos, void **argv,
                                int64_t n_kw,
                                const char **kw_names, void **kw_vals,
                                void *kwargs_dict);
void   *py_cpy_call_list_kwdict(void *callable,
                                PyObject *args,
                                void *kwargs_dict);

/* Dynamic slice dispatch for pcc-native objects whose static type is not
 * specific enough at compile time. */
PyObject *py_obj_slice(PyObject *obj, PyObject *lo, PyObject *hi, PyObject *step);
int64_t   py_obj_set_slice(PyObject *obj, PyObject *lo, PyObject *hi, PyObject *step, PyObject *replacement);
int64_t   py_obj_del_slice(PyObject *obj, PyObject *lo, PyObject *hi, PyObject *step);

/* Call ``callable(*args)`` where ``args`` is a pcc list / tuple. The
 * helper converts the container to a CPython tuple via
 * ``py_cpy_from_pcc_obj`` and dispatches through ``PyObject_Call``.
 * Returns a new owned ref or NULL on error. */
void   *py_cpy_call_list(void *callable, PyObject *args);

/* Wrap a pcc user FuncDef's function pointer as a CPython callable so
 * it can be passed to ``sorted(..., key=<fn>)`` / ``re.sub(pat, <fn>,
 * text)`` / any other CPython API that consumes a ``PyObject *``
 * callable. ``fn_ptr`` must target a pcc function with signature
 * ``CPyObject *(CPyObject *, ...)`` — arity-specific variants
 * dispatch via per-arity trampoline + PyMethodDef. */
void   *py_cpy_wrap_pcc_0arg(void *fn_ptr);
void   *py_cpy_wrap_pcc_1arg(void *fn_ptr);
void   *py_cpy_wrap_pcc_2arg(void *fn_ptr);
void   *py_cpy_wrap_pcc_3arg(void *fn_ptr);
void   *py_cpy_wrap_pcc_4arg(void *fn_ptr);
void   *py_cpy_wrap_pcc_5arg(void *fn_ptr);
void   *py_cpy_wrap_pcc_6arg(void *fn_ptr);
void   *py_cpy_wrap_pcc_7arg(void *fn_ptr);
void   *py_cpy_wrap_pcc_8arg(void *fn_ptr);
void   *py_cpy_wrap_pcc_9arg(void *fn_ptr);

/* ---- Substrate primitives (Phase 4a) ---------------------------------- */
/*
 * Low-level memory-access helpers used by pcc-Python ports of runtime
 * modules. Each helper is a one-liner; cc inlines them, pcc emits them
 * directly. They give pcc-Python C-struct-equivalent authoring
 * (malloc, free, offset-based load/store) without requiring native
 * raw-pointer syntax in the Python subset.
 */
void   *py_mem_alloc(size_t bytes);
void    py_mem_free(void *p);
void   *py_mem_zero(void *p, size_t bytes);
void   *py_mem_copy(void *dst, const void *src, size_t bytes);
int64_t py_mem_load_i64(const void *p, int64_t offset);
int32_t py_mem_load_i32(const void *p, int64_t offset);
int8_t  py_mem_load_i8(const void *p, int64_t offset);
void   *py_mem_load_ptr(const void *p, int64_t offset);
void    py_mem_store_i64(void *p, int64_t offset, int64_t v);
void    py_mem_store_i32(void *p, int64_t offset, int32_t v);
void    py_mem_store_i8(void *p, int64_t offset, int8_t v);
void    py_mem_store_ptr(void *p, int64_t offset, void *v);
void   *py_mem_ptr_add(void *p, int64_t offset);
int32_t py_mem_ptr_is_tagged_int(const void *p);
void   *py_mem_null_ptr(void);
int32_t py_mem_ptr_is_null(const void *p);
int32_t py_mem_ptr_eq(const void *a, const void *b);

/* Raw TLS-slot accessors for the exception runtime. Lives in
 * py_substrate.c so the cc-compiled C helpers (py_exc_tls.c) and the
 * pcc-Python port (py_exc_tls.py) can both reach it via extern. */
void   *py_tls_exc_get(void);
void    py_tls_exc_set(void *exc);
void    py_tls_exc_swap_slot(void *slot);
void    py_cleanup_one_root_preserving_exception(void *slot);
void    py_cleanup_two_roots_preserving_exception(void *first, void *second);
void    py_cleanup_one_lease_preserving_exception(void *slot, int64_t acquired);
void    py_raise_rooted(void *borrowed_slots, void *owned_slot);
/* No-park handled-state links; exception slots use the normal GC root ABI. */
void py_handled_context_push(void *record, void *exception_slot);
int64_t py_handled_context_pop(void *record);
int64_t py_handled_context_enter(void *records, void *exception_slot);
void py_handled_context_leave(void *records, int64_t innermost);
void *py_handled_exception_slot(void);
void *py_handled_context_head(void);
void py_handled_context_set(void *value);
void py_handled_context_retire(void);
void *py_handled_context_swap(void *context);

/* Function-call accessors for the three immortal singletons. These are
 * retained for the C runtime path; pcc-Python ports use pcc.unsafe
 * global intrinsics to read the exported globals directly. */
void   *py_subs_none(void);
void   *py_subs_true(void);
void   *py_subs_false(void);

/* Legacy function-style accessors for the builtin exception tables. */
const char *py_subs_exc_name(int32_t tag);
int32_t     py_subs_exc_parent(int32_t tag);
int32_t     py_subs_exc_n_builtin(void);

/* Legacy function-style accessors for the builtin exception cache. */
void       *py_subs_exc_cache_get(int32_t tag);
void        py_subs_exc_cache_set(int32_t tag, void *cls);
void      **py_subs_exc_cache_slot(int64_t tag);
extern void **pcc_builtin_type_root_slots[];

/* py_set_dummy tombstone sentinel accessor (value of the global
 * const pointer). Lives in substrate so py_set.c can be replaced. */
void       *py_subs_set_dummy(void);

/* OS substrate primitives for py_os.py. Thin wrappers around libc so
 * the pcc-Python port does not need native getenv/setenv/access
 * syntax. */
const char *py_subs_getenv(const char *name);
int32_t     py_subs_setenv(const char *name, const char *value);
int32_t     py_subs_unsetenv(const char *name);
int32_t     py_subs_path_exists(const char *path);
int64_t     py_subs_cstr_len(const char *s);
int8_t      py_subs_cstr_at(const char *s, int64_t i);
void       *py_subs_realloc(void *p, size_t bytes);

/* stdio substrate primitives for py_print.py. Thin write() wrapper
 * returns the number of bytes actually written. */
int64_t     py_subs_write_fd(int32_t fd, const void *buf, int64_t n);

/* String substrate for py_class.py method/field name lookup. */
int32_t     py_subs_strcmp(const char *a, const char *b);

/* Shared atomic type-tag allocator for user-defined classes. Returns an
 * unreserved user tag, or -1 when the bounded user range is exhausted.
 * Both the substrate export and its callers use this signed 32-bit ABI. */
int32_t     py_subs_alloc_user_tag(void);

/* Lazily-bootstrapped root "object" class used as the universal MRO
 * tail. Hosted in substrate so a swap doesn't lose the once-only
 * static-storage object. Returns a PyClassObject*. */
void       *py_subs_object_root(void);

/* Metal runtime-source launch bridge. This is a narrow no-libpython ABI for
 * calling a prebuilt Objective-C/Metal bridge dylib from pcc-native code. */
int64_t     pcc_metal_source_runtime_call_prebuilt(
                const char *bridge_library_path,
                const char *symbol,
                const uint8_t *metal_source,
                uint64_t metal_source_nbytes,
                const uint64_t *native_buffer_ptrs,
                uint64_t num_buffers,
                const uint8_t *scalar_payload,
                const uint64_t *scalar_offsets,
                uint64_t num_scalars,
                int32_t wait_until_completed);
int64_t     pcc_metal_metallib_runtime_call_prebuilt(
                const char *bridge_library_path,
                const char *symbol,
                const char *metallib_path,
                const uint64_t *native_buffer_ptrs,
                uint64_t num_buffers,
                const uint8_t *scalar_payload,
                const uint64_t *scalar_offsets,
                uint64_t num_scalars,
                int32_t wait_until_completed);
int64_t     pcc_metal_buffer_runtime_create_prebuilt(
                const char *runtime_library_path,
                uint64_t nbytes,
                uint64_t *out_buffer_ptr);
int64_t     pcc_metal_buffer_runtime_length_prebuilt(
                const char *runtime_library_path,
                uint64_t buffer_ptr,
                uint64_t *out_nbytes);
int64_t     pcc_metal_buffer_runtime_write_prebuilt(
                const char *runtime_library_path,
                uint64_t buffer_ptr,
                uint64_t offset,
                const uint8_t *src,
                uint64_t nbytes);
int64_t     pcc_metal_buffer_runtime_read_prebuilt(
                const char *runtime_library_path,
                uint64_t buffer_ptr,
                uint64_t offset,
                uint8_t *dst,
                uint64_t nbytes);
int64_t     pcc_metal_buffer_runtime_release_prebuilt(
                const char *runtime_library_path,
                uint64_t buffer_ptr);

/* Exact strings and native str subtype values; preserves receiver identity. */
int64_t py_str_check(PyObject *value);
/* Tuple subtype storage keeps user instance identity plus one traced payload. */
int64_t py_class_is_tuple_subclass(PyObject *cls);
int64_t py_tuple_check(PyObject *value);
PyObject *py_tuple_payload(PyObject *value); /* immediate borrowed check only */
PyObject *py_tuple_getattr(PyObject *value, const char *name); /* NEW or absent */
PyObject *py_tuple_subclass_new(PyObject *cls, PyObject *args, PyObject *kwargs);
PyObject *py_tuple_class_call(PyObject *cls, PyObject *args, PyObject *kwargs);
PyObject *py_tuple_type_new(void); /* NEW reference to completed canonical type */
PyObject *py_tuple_iter_new(PyObject *wrapper);
PyObject *py_tuple_iter_next(PyObject *wrapper, int64_t index);
/* Slot inputs are registered authoritative owners; output must be empty.
 * The binary operation returns 0/-1; handled distinguishes absent/NotImplemented.
 * mode=0 arithmetic, mode=1 rich comparison. The result is one NEW owner. */
int64_t py_obj_binary_special_call_slots(PyObject **left, PyObject **right,
    const char *name, const char *reflected_name, int64_t mode,
    PyObject **result, int64_t *handled);
int64_t py_super_new_lookup_slots(PyObject **receiver, PyObject **from_class,
    PyObject **result);
/* Raw compatibility adapter: inputs retain counted address leases throughout. */
PyObject *py_user_special_dispatch(PyObject *receiver, const char *name,
    PyObject *arg0, PyObject *arg1, int64_t nargs, int64_t conversion,
    int64_t *scalar_result, int64_t *handled);


#endif /* PY_RUNTIME_H */
