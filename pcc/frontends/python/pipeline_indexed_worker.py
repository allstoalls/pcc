"""Emit an indexed module without loading the Python compiler frontend.

A deferred native build and a host handoff use the same backend worker.
Keep the timing, input validation and publication boundaries together.
"""

from __future__ import annotations

import os
import sys
import time

from pcc.backend.self_backend_indexed_emit import emit_indexed_module_file as _emit_indexed_module_file
from pcc.frontends.python import pipeline_frontend_workers as _pipeline_frontend_workers


def run_self_backend_indexed_emit_worker(
    sidecar_path: str,
    output_path: str,
    artifact_kind: str,
) -> int:
    phase_timing = None
    complete = False
    try:
        handoff_request = str(os.environ.get("PCC_INDEXED_HANDOFF_REQUEST", "") or "")
        if handoff_request:
            handoff_started = time.monotonic()
            from pcc.frontends.python.pipeline_indexed_handoff import (
                publish_handoff_result, validate_handoff_input,
            )

            request, _seal = validate_handoff_input(
                handoff_request, sidecar_path, output_path, artifact_kind,
            )
            if _pipeline_frontend_workers.worker_timing_enabled(
                os.environ.get("PCC_PY_FRONTEND_WORKER_TIMING", ""),
            ):
                try:
                    from pcc.backend.indexed_phase_timing import ModulePhaseTiming, mark_worker_owned_finalize_timing

                    phase_timing = ModulePhaseTiming(request["module"])
                    phase_timing.target = request["target"]
                    phase_timing.route = "indexed-sidecar-backend"
                    mark_worker_owned_finalize_timing(phase_timing)
                except Exception:
                    pass
            _emit_indexed_module_file(
                sidecar_path, output_path, artifact_kind,
                optimize=True,
                phase_timing=phase_timing, handoff_request=handoff_request,
            )
            publish_handoff_result(handoff_request)
            from pcc.frontends.python.worker_resource_plan import publish_worker_resource

            publish_worker_resource("complete")
            if phase_timing is not None:
                try:
                    sys.stderr.write(
                        "pcc indexed backend worker done index=" + str(request["index"])
                        + " module=" + request["module"]
                        + " elapsed_ms=" + str(int((time.monotonic() - handoff_started) * 1000))
                        + " artifact=PCO\n"
                    )
                except Exception:
                    pass
        else:
            # The native deferred Stage2 plan uses this route, not the host
            # handoff request. Preserve its production default and expose the
            # same emitter/assembler phase clocks only for an explicit run.
            if (artifact_kind == "PCO"
                    and os.environ.get("PCC_STAGE2_BACKEND_PHASE_TIMING", "") == "1"
                    and _pipeline_frontend_workers.worker_timing_enabled(
                        os.environ.get("PCC_PY_FRONTEND_WORKER_TIMING", ""),
                    )):
                try:
                    from pcc.backend.indexed_phase_timing import ModulePhaseTiming, mark_worker_owned_finalize_timing

                    # A deferred PIDX has no module name in its decoded IR.
                    # The basename is the exact plan artifact/index identity;
                    # consumers join it to the retained singleton manifest.
                    phase_timing = ModulePhaseTiming(os.path.basename(sidecar_path))
                    phase_timing.route = "indexed-deferred-sidecar"
                    mark_worker_owned_finalize_timing(phase_timing)
                except Exception:
                    phase_timing = None
            if phase_timing is None:
                _emit_indexed_module_file(
                    sidecar_path, output_path, artifact_kind, optimize=True,
                )
            else:
                _emit_indexed_module_file(
                    sidecar_path, output_path, artifact_kind, optimize=True,
                    phase_timing=phase_timing,
                )
        complete = True
        return 0
    except Exception as exc:
        sys.stderr.write(
            "self backend indexed emit worker failed: "
            + (str(exc) or type(exc).__name__)
            + "\n"
        )
        return 1
    finally:
        if phase_timing is not None:
            phase_timing.report(sys.stderr, complete)
