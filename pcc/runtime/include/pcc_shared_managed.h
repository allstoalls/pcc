#ifndef PCC_SHARED_MANAGED_H
#define PCC_SHARED_MANAGED_H
#include <stdint.h>
#ifdef __cplusplus
extern "C" {
#endif
/* Experimental opt-in ABI v1 on the one collector. Not in the default runtime archive.
 * The compiler/link caller must explicitly select the managed runtime object.
 * A descriptor is immutable process-lifetime metadata. Per-allocation count
 * computes fixed + count * element sizes with checked arithmetic.
 * Scalars/bytes and managed reference slots are distinct storage regions;
 * never write pointers into scalar payload and expect them to be traced.
 * Handles are opaque owning root cells, NOT object addresses or registry nodes.
 * Calls require a carrier registered with the existing PCC thread runtime.
 * Do not race other managed mutators with this first serialized lane.
 * Exact live handles, valid descriptor/output storage and caller-serialized
 * handle/field/payload use are preconditions. Stale pointers/ABA are not checked.
 * Output storage must not alias a live handle or managed payload. On failure
 * output is unchanged. Clone/load return NEW owning handles; a null edge or
 * clone(NULL) succeeds with a null output. drop(NULL) does nothing.
 * data is stable only while an owning handle lives (the collector does not relocate).
 * Do not free/realloc it or expose the private envelope as a Python tuple.
 * Language identity, String immutability/interning, bounds and constructors
 * belong to the frontend. No language finalizer or pinning claim.
 */
typedef struct {
    uint64_t version;
    uint64_t fixed_payload_bytes;
    uint64_t element_payload_bytes;
    uint64_t payload_alignment; /* power of two, 1..16 */
    uint64_t fixed_reference_slots;
    uint64_t element_reference_slots;
} pcc_rt_managed_descriptor_v1;
typedef struct pcc_rt_managed_handle pcc_rt_managed_handle;
enum { PCC_RT_MANAGED_OK=0, PCC_RT_MANAGED_OOM=1,
       PCC_RT_MANAGED_OVERFLOW=2, PCC_RT_MANAGED_BAD_LAYOUT=3,
       PCC_RT_MANAGED_UNSUPPORTED=4 };
int32_t pcc_rt_managed_alloc(const pcc_rt_managed_descriptor_v1 *descriptor,
                           uint64_t count, pcc_rt_managed_handle **out);
int32_t pcc_rt_managed_clone(pcc_rt_managed_handle *, pcc_rt_managed_handle **out);
void pcc_rt_managed_drop(pcc_rt_managed_handle *);
void *pcc_rt_managed_data(pcc_rt_managed_handle *);
const pcc_rt_managed_descriptor_v1 *pcc_rt_managed_descriptor(pcc_rt_managed_handle *);
uint64_t pcc_rt_managed_element_count(pcc_rt_managed_handle *);
uint64_t pcc_rt_managed_payload_size(pcc_rt_managed_handle *);
int32_t pcc_rt_managed_identity_equal(pcc_rt_managed_handle *, pcc_rt_managed_handle *);
int32_t pcc_rt_managed_ref_store(pcc_rt_managed_handle *, uint64_t index,
                               pcc_rt_managed_handle *child);
int32_t pcc_rt_managed_ref_load(pcc_rt_managed_handle *, uint64_t index,
                              pcc_rt_managed_handle **out);
/* Per-class initialization, for the selected Linux x86-64 source lane.
 * State storage is an eight-byte aligned, zero-initialized process-lifetime
 * word, accessed only by these functions. No class unload.
 * enter: 1 owns initialization, 0 initialized or recursive on this carrier,
 * -1 erroneous/invalid. publish(owner only, 1 success / 0 failure): 0 on
 * success, -1 on misuse. Waiting cooperates with the PCC thread safepoint.
 * This serializes class initialization, not arbitrary managed mutator use. */
int32_t pcc_rt_java_class_enter(int64_t *state);
int32_t pcc_rt_java_class_publish(int64_t *state, int32_t succeeded);
/* The collector's actual cycle collection; negative UNSUPPORTED otherwise. */
int64_t pcc_rt_managed_collect(void);
#ifdef __cplusplus
}
#endif
#endif
