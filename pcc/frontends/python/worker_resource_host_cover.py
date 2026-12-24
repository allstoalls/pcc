"""Bounded, measured host singleton-codegen forecasts under a live tree guard.

Only the owning process pool may record a completion, after a successful
child exit and a fresh PID/attempt-bound final RSS report. This is a soft
forecast for peer admission, not an upper bound: live growth, the existing
margin, exclusive retry and the unchanged tree cap still own safety.
"""
from pcc.frontends.python.worker_resource_plan import (
    input_envelope_covers, peak_reservation, task_startup_prior_bytes,
)


# #690's 30-module resource-driver closure had 474–619 MB priors but
# completed peaks 82–172 MB. Two largest inputs both covered every remaining
# singleton. Do not extrapolate that observation to large source, AST or export
# views, other models, or a large Stage1 inventory.
_MAX_TASKS = 64
_MAX_TREE_BYTES = 1024 ** 3
_MAX_SOURCE_BYTES = 64 * 1024
_MAX_AST_BYTES = 512 * 1024
_MAX_EXPORT_BYTES = 1024 * 1024
# A larger, fully bound sibling may retain the original prior without
# disabling every small task. It is opaque to lowering, not a new measured
# size class. The ceilings below are all within the original small envelope.
_MAX_OPAQUE_SOURCE_BYTES = 128 * 1024
_MAX_OPAQUE_AST_BYTES = 1024 * 1024
_SMALL_COHORT = (_MAX_SOURCE_BYTES, _MAX_AST_BYTES)
_MODELS = ("host-codegen-module-v1", "host-codegen-module-v2")
_KEYS = frozenset(("class", "inputs", "estimate_bytes", "report_path", "observation_owner",
                   "diagnostic_phase", "diagnostic_modules", "diagnostic_indices",
                   "restartable", "source_identity", "startup_prior_model"))


def _digest(value):
    return len(value) == 64 and all(ch in "0123456789abcdef" for ch in value)


def _signature(task, *, permit_opaque=False):
    if (type(task) is not dict or any(type(key) is not str for key in task)
            or set(task) != _KEYS):
        # Other task protocols (dependencies, handoffs, retries, explicit
        # floors, callbacks) retain all original validation and admission.
        return None
    for key, expected in (("startup_prior_model", _MODELS), ("diagnostic_phase", ("codegen",))):
        value = task.get(key)
        if type(value) is not str or value not in expected:
            return None
    estimate = task["estimate_bytes"]
    if type(estimate) is not int or estimate != 0 or task["restartable"] is not True:
        return None
    execution_class, owner, identity, report = (
        task["class"], task["observation_owner"], task["source_identity"], task["report_path"],
    )
    if any(type(value) is not str or not value for value in (execution_class, owner, identity, report)):
        return None
    if not execution_class.startswith(owner + "|") or "|codegen|module-indexed|" not in execution_class:
        return None
    identities = identity.split("|")
    # Ordinary singleton codegen binds manifest, source, AST and shared export
    # bytes. Require the exact same export snapshot, not just its byte count.
    if len(identities) != 4 or not all(_digest(value) for value in identities):
        return None
    inputs = task.get("inputs")
    if (type(inputs) is not list or len(inputs) != 6
            or any(type(value) is not int or value < 0 for value in inputs)):
        return None
    if (inputs[0] != inputs[1] or inputs[2] != inputs[3] or inputs[5] != 1
            or inputs[0] > (_MAX_OPAQUE_SOURCE_BYTES if permit_opaque else _MAX_SOURCE_BYTES)
            or inputs[2] > (_MAX_OPAQUE_AST_BYTES if permit_opaque else _MAX_AST_BYTES)
            or not 0 < inputs[4] <= _MAX_EXPORT_BYTES):
        return None
    indices, modules = task.get("diagnostic_indices"), task.get("diagnostic_modules")
    if (type(indices) is not list or len(indices) != 1 or type(indices[0]) is not int or indices[0] < 0
            or type(modules) is not list or len(modules) != 1 or type(modules[0]) is not str or not modules[0]):
        return None
    return (execution_class, owner, identity, indices[0], modules[0], tuple(inputs),
            task_startup_prior_bytes(task), report)


def _in_cohort(signature, limits):
    shape = signature[5]
    return shape[0] <= limits[0] and shape[2] <= limits[1]


def _cohort_forecast(signature):
    inputs = signature[5]
    return peak_reservation(96 * 1024 ** 2 + 210 * (inputs[0] + inputs[2]) + 4 * inputs[4])


class CompletedSmallHostCodegenCover:
    """Private invocation-local state; never borrows explicit observations."""

    def __init__(self, signatures, permit_opaque=False):
        self.signatures = signatures
        self.permit_opaque = permit_opaque
        self.partitioned = any(not _in_cohort(value, _SMALL_COHORT) for value in signatures)
        self.completed = {}
        self.valid = True

    @classmethod
    def create(cls, tasks, observations, width, tree_budget, *, permit_opaque=False):
        # Cheap, bounded host-only eligibility before reading task dictionaries.
        if (type(tasks) is not list or not 3 <= len(tasks) <= _MAX_TASKS
                or type(observations) is not list
                or type(width) is not int or width < 2
                or type(tree_budget) is not int or not 0 < tree_budget <= _MAX_TREE_BYTES):
            return None
        signatures = tuple(_signature(task, permit_opaque=permit_opaque) for task in tasks)
        if (any(value is None for value in signatures)
                or sum(_in_cohort(value, _SMALL_COHORT) for value in signatures) < 3):
            return None
        first = signatures[0]
        if (any(value[:2] != first[:2] or value[2].split("|")[-1] != first[2].split("|")[-1]
                or value[5][4] != first[5][4] for value in signatures)
                or len({value[3] for value in signatures}) != len(signatures)
                or len({value[4] for value in signatures}) != len(signatures)
                or len({value[2] for value in signatures}) != len(signatures)
                or len({value[7] for value in signatures}) != len(signatures)):
            return None
        # The normal modeled history can include completed export/summary
        # phases from the same private directory. Do not lower this codegen
        # class if any evidence predates this actual pool's completion ledger.
        for sample in observations:
            if (type(sample) is not tuple or len(sample) not in (3, 4)
                    or type(sample[0]) is not str or sample[0] == first[0]):
                return None
        return cls(signatures, permit_opaque)

    def record(self, index, task, peak):
        """Called solely at the original verified-success retirement seam."""
        if not self.valid:
            return
        if (type(index) is not int or not 0 <= index < len(self.signatures)
                or index in self.completed or type(peak) is not int or peak <= 0
                or _signature(task, permit_opaque=self.permit_opaque) != self.signatures[index]):
            self.valid = False
            return
        padded = peak_reservation(peak)
        if padded > self.signatures[index][6]:
            # A genuine underestimated prior must retain the original
            # upward-only modeled history. Never lower on unstable evidence.
            self.valid = False
            return
        self.completed[index] = padded

    def choose(self, pending, tasks, active_reservations, width, available):
        """Return an optional lower peer forecast; otherwise use original policy."""
        if (not self.valid or len(self.completed) < 2
                or type(pending) is not list or not pending or type(tasks) is not list
                or len(tasks) != len(self.signatures) or type(width) is not int or width < 2
                or type(available) is not int or available <= 0
                or type(active_reservations) is not list or len(active_reservations) >= width
                or any(type(value) is not int or value <= 0 for value in active_reservations)
                or any(type(index) is not int or not 0 <= index < len(tasks) or index in self.completed for index in pending)
                or len(set(pending)) != len(pending)):
            return None
        if any(_signature(tasks[index], permit_opaque=self.permit_opaque) != self.signatures[index] for index in pending):
            self.valid = False
            return None
        priors = [self.signatures[index][6] for index in pending]
        # Only remove a proven serial prior floor. Where the original policy
        # can admit two forecast-sized peers, leave it exactly alone.
        if min(priors) * 2 <= available:
            return None
        if len(pending) == 1 and not active_reservations:
            return None
        # Preserve the original ordering; an opaque pending task can never
        # be bypassed or lowered by a completion in a smaller cohort.
        if any(not _in_cohort(self.signatures[index], _SMALL_COHORT)
               for index in pending):
            return None
        index = min(pending, key=lambda value: (-self.signatures[value][6], value))
        remaining = available - sum(active_reservations)

        def fits(demand):
            return demand < min(priors) and 2 * demand <= available and demand <= remaining

        # Keep the old all-bounded global decision whenever it is usable.
        if not self.partitioned:
            covered = 0
            for done in self.completed:
                if all(input_envelope_covers(self.signatures[done][5], self.signatures[other][5]) for other in pending):
                    covered += 1
                    if covered >= 2:
                        break
            if covered >= 2:
                demand = max(self.completed.values())
                if fits(demand):
                    return index, demand, False

        # Bounded small-host cohort only: fit the forecast to the 30
        # completed #690 native-resource-driver host codegen modules.
        # At 96 MiB fixed working RSS their worst residual slope was
        # 186.631 bytes per source+AST byte; use 210 (upward-rounded 10%
        # margin) plus the existing four-export-byte term. This remains a
        # soft forecast, not an RSS upper bound. Never authorize it from
        # historical data alone: TWO current complete covering reports
        # must attest the exact same small input/export class, and every
        # observed small member must satisfy its own forecast. An opaque
        # member has its original prior and cannot authorize lowering.
        if not self.permit_opaque:
            return None
        eligible = [member for member in self.completed
                    if _in_cohort(self.signatures[member], _SMALL_COHORT)]
        if any(self.completed[member] > _cohort_forecast(self.signatures[member])
               for member in eligible):
            return None
        covered = sum(input_envelope_covers(self.signatures[member][5], self.signatures[index][5])
                      for member in eligible)
        if covered >= 2:
            demand = _cohort_forecast(self.signatures[index])
            if fits(demand):
                return index, demand, False
        return None
