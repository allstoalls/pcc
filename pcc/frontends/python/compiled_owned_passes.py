"""Owned optimization dispatch shared by host self compilation and pcc1.

``mem2reg`` routes to ``pcc.ir.optimization.mem2reg``, the full Cytron algorithm
over pcc's own IR model: dominance frontiers, phi insertion and a
dominator-tree renaming walk, with no llvmlite.  The textual subset in
``compiled_default_passes`` runs after it as a mop-up for the function shapes
the CFG builder refuses to read; both fail closed, so composing them cannot
produce IR that neither would have produced alone.
"""

import os
import time

from pcc.ir.optimization.mem2reg import mem2reg_text
from pcc.ir.optimization.instsimplify import simplify_module_text
from pcc.ir.optimization.simplifycfg import simplify_cfg_text
from pcc.ir.optimization.foldselect import fold_two_entry_phi_text
from pcc.ir.optimization.instcombine import instcombine_text
from pcc.ir.optimization.dce import dce_module_text
from pcc.ir.optimization.inline import inline_module
from pcc.ir.optimization.jump_thread import jump_thread_text
from pcc.ir.optimization.outline_slow_paths import outline_last_slow_paths_text, outline_slow_paths_text
from pcc.ir.optimization.share_tls_address import share_tls_address_text

from pcc.frontends.python.compiled_default_passes import _has_py_cpy_call, _mem2reg_function, _sroa_function, run_compiled_default_tier
from pcc.frontends.python.pipeline_pass_config import owns_passes


# inline-defined-wide is the runtime archive's definition inliner. Runtime
# chains (allocation, release, root stores) pass through many small helpers
# whose bodies exceed the general 32-instruction limit, so each kept its
# call, frame, entry poll and thread-local lookup. Applications keep the
# general limit. inline-defined-keep is the same, but leaves a function that
# other modules are to copy small enough for that.
WIDE_DEFINITION_LIMIT = 96


def _single_scalar_pass(text: str, name: str) -> str:
    out: list[str] = []
    body: list[str] = []
    in_function = False
    for line in text.splitlines(keepends=True):
        if not in_function and line.lstrip().startswith("define "):
            body = [line]
            in_function = True
        elif in_function:
            body.append(line)
            if line.strip() == "}":
                if name == "mem2reg":
                    out.extend(_mem2reg_function(body))
                else:
                    out.extend(_sroa_function(body))
                body = []
                in_function = False
        else:
            out.append(line)
    out.extend(body)
    return "".join(out)


def record_indexed_passes(path, module, module_name, names):
    """Report the observed plan without serializing an IR module for telemetry."""
    import json

    records = [{"event": "start", "module": module_name, "passes": names,
                "owner": "pcc", "representation": "indexed"}]
    event = {"event": "pass" if len(names) == 1 else "pipeline", "module": module_name,
             "passes": names, "owner": "pcc", "representation": "indexed",
             "status": "run" if module._direct_indexed_passes else "skipped",
             "changed": module._direct_indexed_promotions > 0,
             "seconds": module._direct_indexed_pass_seconds}
    if len(names) == 1:
        event["pass"] = names[0]
    records.append(event)
    for decision in module._direct_indexed_decisions:
        decision["module"] = module_name
        records.append(decision)
    records.append({"event": "end", "module": module_name, "owner": "pcc",
                    "representation": "indexed"})
    with open(path, "a", encoding="utf-8") as stream:
        stream.write("".join(json.dumps(record) + "\n" for record in records))


def run_module_passes(current: str, names: list[str], module_name: str) -> str:
    """Share one observed route between the IR driver and direct workers.

    Only publish slot decisions once the requested group has finished. A
    group has one inclusive duration, and its steps report what each changed.
    """
    telemetry = os.environ.get("PCC_PYTHON_IR_PASS_TELEMETRY_PATH", "").strip()
    if not telemetry:
        return run_owned_passes(current, names)
    import json

    started = time.perf_counter()
    decisions = []
    steps = []
    records = [{"event": "start", "module": module_name, "passes": names,
                "owner": "pcc", "ir_bytes": len(current.encode("utf-8"))}]
    try:
        result = run_owned_passes(current, names, decisions, steps.append)
    except Exception as error:
        records.append({"event": "error", "module": module_name,
                        "owner": "pcc", "error": str(error), "steps": steps})
        with open(telemetry, "a", encoding="utf-8") as stream:
            stream.write("".join(json.dumps(record) + "\n" for record in records))
        raise
    record = {"event": "pass" if len(names) == 1 else "pipeline", "module": module_name,
              "passes": names, "owner": "pcc",
              "status": "skipped" if _has_py_cpy_call(current) else "run",
              "changed": result != current, "steps": steps,
              "seconds": time.perf_counter() - started}
    if len(names) == 1:
        record["pass"] = names[0]
    records.append(record)
    for decision in decisions:
        decision["module"] = module_name
        records.append(decision)
    records.append({"event": "end", "module": module_name, "owner": "pcc",
                    "ir_bytes": len(result.encode("utf-8"))})
    with open(telemetry, "a", encoding="utf-8") as stream:
        stream.write("".join(json.dumps(record) + "\n" for record in records))
    return result


def _report_step(observe, name: str, before: str, after: str, started: float) -> None:
    # Compare the text instead of trusting the flag each pass returns.
    observe({"pass": name, "changed": after != before,
             "seconds": time.perf_counter() - started})


def run_owned_passes(text: str, names: list[str], decisions=None, observe=None) -> str:
    """Run ``names`` in order over one module, or reject the list untouched.

    ``observe`` is called after every step with ``pass``, ``changed`` and
    ``seconds``. A repeated name reports each time. ``mem2reg`` directly
    followed by ``sroa`` runs as one step named ``mem2reg,sroa``.
    ``fused-protocol`` precedes every list and reports only when it changed
    the module. A module with a CPython fallback call runs no step.
    """
    if not names:
        raise ValueError("empty owned IR pass list")
    for name in names:
        if not owns_passes([name]):
            raise ValueError("unsupported owned IR pass: " + str(name))
    if _has_py_cpy_call(text):
        return text
    # The one collector answers these calls without work
    # (pcc/frontends/python/fused_protocol_pass.py).
    from pcc.frontends.python.fused_protocol_pass import fused_protocol_text

    started = time.perf_counter()
    current, fused = fused_protocol_text(text)
    if fused and observe is not None:
        _report_step(observe, "fused-protocol", text, current, started)
    index = 0
    while index < len(names):
        name = names[index]
        # Unobserved, a step must not keep its input text alive.
        previous = current if observe is not None else ""
        started = time.perf_counter()
        try:
            if name == "mem2reg":
                if decisions is None:
                    current, _changed = mem2reg_text(current)
                else:
                    from pcc.ir.optimization.mem2reg import mem2reg_with_decisions

                    current, _changed = mem2reg_with_decisions(current, decisions)
                if index + 1 < len(names) and names[index + 1] == "sroa":
                    current = run_compiled_default_tier(
                        current, ["mem2reg", "sroa"]
                    )
                    index += 1
                    name = "mem2reg,sroa"
                else:
                    current = _single_scalar_pass(current, name)
            elif name == "sroa":
                current = _single_scalar_pass(current, name)
            elif name == "instsimplify":
                current, changed = simplify_module_text(current)
            elif name == "simplifycfg":
                current, changed = simplify_cfg_text(current)
            elif name == "fold-two-entry-phi":
                current, changed = fold_two_entry_phi_text(current)
            elif name == "instcombine":
                current, changed = instcombine_text(current)
            elif name == "dce":
                current, changed = dce_module_text(current)
            elif name == "jump-thread":
                current, changed = jump_thread_text(current)
            elif name == "outline-slow-paths":
                current, changed = outline_slow_paths_text(current)
            elif name == "outline-slow-paths-last":
                current, changed = outline_last_slow_paths_text(current)
            elif name == "share-tls-address":
                current, changed = share_tls_address_text(current)
            elif name == "inline":
                current, changed = inline_module(current)
            elif name == "inline-defined":
                current, changed = inline_module(current, include_definitions=True)
            elif name in ("inline-defined-wide", "inline-defined-keep"):
                current, changed = inline_module(
                    current, include_definitions=True,
                    definition_limit=WIDE_DEFINITION_LIMIT,
                    keep_importable=name == "inline-defined-keep",
                )
        except Exception as exc:
            _write_owned_pass_exc(name, index, exc)
            raise
        if observe is not None:
            _report_step(observe, name, previous, current, started)
        index += 1
    return current


def _write_owned_pass_exc(name: str, index: int, exc: BaseException) -> None:
    try:
        with open("/tmp/owned_passes_exc.txt", "w", encoding="utf-8") as stream:
            stream.write("pass=" + str(name) + "\n")
            stream.write("index=" + str(index) + "\n")
            stream.write("type=" + str(type(exc).__module__) + "." + str(type(exc).__name__) + "\n")
            stream.write("args=" + repr(exc.args) + "\n")
            stream.write("message=" + str(exc) + "\n")
    except Exception:
        pass
