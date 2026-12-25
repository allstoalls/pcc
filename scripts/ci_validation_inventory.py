"""Read-only collection witness and exact planned-lane selector for unified CI.

Never admits an unmet pcc_gate or supplies a Rust certification token. Original
repository gates run first; their removed nodes remain explicit UNRUN records.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import platform
import re
import sys

import pytest


def source_group_override(item):
    """Validate an explicit item-local override; legacy pytest ignores it.

    This is not inferred from owners, gates, host identity or an environment
    variable. Keep the original xdist marker on the test and replace only the
    collected item's marker inside this explicitly loaded source plugin.
    """
    declarations = list(item.iter_markers("pcc_source_group"))
    if not declarations:
        return None
    if (len(declarations) != 1 or
            not any(mark is declarations[0] for mark in item.own_markers)):
        raise pytest.UsageError("pcc_source_group must be one item-local marker")
    declaration = declarations[0]
    if declaration.args or set(declaration.kwargs) != {"legacy", "name"}:
        raise pytest.UsageError("pcc_source_group requires exactly legacy and name")
    legacy, name = declaration.kwargs["legacy"], declaration.kwargs["name"]
    if (any(not isinstance(value, str) or
            re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", value) is None
            for value in (legacy, name)) or legacy == name):
        raise pytest.UsageError("pcc_source_group requires distinct valid group names")
    groups = list(item.iter_markers("xdist_group"))
    if (len(groups) != 1 or
            not any(mark is groups[0] for mark in item.own_markers)):
        raise pytest.UsageError("pcc_source_group requires one item-local legacy xdist group")
    group = groups[0]
    if not ((not group.args and group.kwargs == {"name": legacy}) or
            (group.args == (legacy,) and not group.kwargs)):
        raise pytest.UsageError("pcc_source_group legacy xdist marker differs")
    return group, name


def apply_source_groups(items):
    """Validate the whole input before changing any effective scheduling key."""
    changes = []
    for item in items:
        override = source_group_override(item)
        if override is not None:
            changes.append((item, *override))
    for item, legacy, name in changes:
        item.own_markers[:] = [mark for mark in item.own_markers if mark is not legacy]
        item.add_marker(pytest.mark.xdist_group(name=name))
    return {id(item): name for item, _legacy, name in changes}


def serial(value):
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    if isinstance(value, (tuple, list)):
        return [serial(item) for item in value]
    if isinstance(value, dict):
        return {str(key): serial(item) for key, item in value.items()}
    return {"type": type(value).__name__}


def classify(path, function, integration, registry):
    entry = registry.get(path, {}).get(function)
    if entry and not (isinstance(entry, dict) and entry.get("conditional")):
        return "reference"
    # Conditional Rust certification stays with the actual source test. Moving
    # it to an optional oracle lane would remove a production prerequisite.
    return "integration" if integration else "ordinary"


def pytest_configure(config):
    directory = os.environ.get("PCC_VALIDATION_INVENTORY")
    if not directory:
        raise pytest.UsageError("explicit inventory directory required")
    out = Path(directory)
    out.mkdir(parents=True, exist_ok=True)
    registry = json.loads(Path(os.environ["PCC_VALIDATION_REFERENCES"]).read_text())["functions"]
    selection_file = os.environ.get("PCC_VALIDATION_SELECTION")
    requested_selection = json.loads(Path(selection_file).read_text()) if selection_file else None
    allowed = set(requested_selection) if requested_selection is not None else None
    collecting = config.getoption("collectonly")
    requested_modules = (json.loads(Path(os.environ["PCC_VALIDATION_COLLECTION"]).read_text())
                         if collecting else [])
    if collecting and (not isinstance(requested_modules, list) or not requested_modules
                       or any(not isinstance(path, str) for path in requested_modules)
                       or len(requested_modules) != len(set(requested_modules))):
        raise pytest.UsageError("exact collection module manifest required")
    module_reports, collection_anomalies = [], []
    local_schedule = {"workers": config.getoption("numprocesses"), "dist": config.getoption("dist")}
    if hasattr(config, "workerinput"):
        schedule = config.workerinput.get("pcc_validation_schedule")
    else:
        schedule = local_schedule
    # The serial runner declares each batch's worker count: six, or fewer for
    # the declared compile-worker batches (pyproject [tool.pcc-ci]).
    declared = os.environ.get("PCC_VALIDATION_WORKERS", "6")
    controller_execution = not collecting and declared == "0"
    if controller_execution:
        from scripts.ci_validation_run import SHARED_SERIAL_INTEGRATION_NODES
        if (hasattr(config, "workerinput") or schedule != {"workers": 0, "dist": "no"} or
                type(schedule.get("workers")) is not int or sys.platform != "linux" or
                platform.machine().lower() not in ("x86_64", "amd64") or
                not isinstance(requested_selection, list) or len(requested_selection) != 1 or
                requested_selection[0] not in SHARED_SERIAL_INTEGRATION_NODES):
            raise pytest.UsageError("invalid declared batch worker count: controller execution requires exact Linux singleton")
    else:
        if not declared.isdigit() or not 1 <= int(declared) <= 6:
            raise pytest.UsageError("invalid declared batch worker count")
        if not collecting and schedule != {"workers": int(declared), "dist": "loadgroup"}:
            raise pytest.UsageError("execution requires the declared controller workers and loadgroup")
    if config.getoption("markexpr") or config.getoption("keyword"):
        raise pytest.UsageError("lane partition owns the complete unfiltered marker union")

    class Inventory:
        def pytest_collectreport(self, report):
            if not collecting:
                return
            evidence = {"nodeid": report.nodeid, "outcome": report.outcome}
            # These are actual collector reports, not an echo of argv. Empty
            # modules still have one successful module report. Class/package
            # skips and failures cannot silently shrink the raw node union.
            if report.nodeid.endswith(".py") or report.nodeid in requested_modules:
                module_reports.append(evidence)
            if report.outcome != "passed":
                collection_anomalies.append(dict(evidence, longrepr=report.longreprtext))

        @pytest.hookimpl(optionalhook=True)
        def pytest_configure_node(self, node):
            # xdist workers deliberately run local -n0/dist=no. The scheduling
            # owner is the controller; transmit its checked policy explicitly.
            node.workerinput["pcc_validation_schedule"] = schedule

        @pytest.hookimpl(wrapper=True, tryfirst=True)
        def pytest_collection_modifyitems(self, items):
            # Run before ordinary hooks, including stock xdist's loadgroup
            # suffixing. The raw witness and xdist therefore see the same key
            # in single-process collection and all six execution workers.
            source_groups = apply_source_groups(items)
            before = []
            for item in items:
                path = item.path.relative_to(config.rootpath).as_posix()
                function = getattr(item, "originalname", None) or item.name
                entry = registry.get(path, {}).get(function)
                before.append((item, {
                    "canonical_nodeid": item.nodeid, "file": path, "function": function,
                    "lane": classify(path, function, bool(item.get_closest_marker("integration")), registry),
                    "reference_activity": entry or "reference-classification-unknown; retained in original marker lane",
                    "groups": sorted(str(mark.kwargs.get("name", mark.args[0] if mark.args else ""))
                                     for mark in item.iter_markers("xdist_group")),
                    "gates": [serial(mark.kwargs) for mark in item.iter_markers("pcc_gate")],
                }))
            result = yield
            selected_ids = {id(item) for item in items}
            rows = []
            for item, row in before:
                if id(item) in source_groups:
                    name = source_groups[id(item)]
                    groups = list(item.iter_markers("xdist_group"))
                    if len(groups) != 1 or groups[0].args or groups[0].kwargs != {"name": name}:
                        raise pytest.UsageError("source group changed after its raw witness")
                    canonical = row["canonical_nodeid"]
                    scheduled = canonical + "@" + name
                    expected = {canonical} if collecting or controller_execution else {scheduled}
                    if id(item) not in selected_ids:
                        expected.add(canonical)  # A prior gate may precede xdist.
                    if item.nodeid not in expected:
                        raise pytest.UsageError("source group differs from xdist scheduling identity")
                row["nodeid"] = item.nodeid  # final xdist @group spelling
                row["selected_by_repository"] = id(item) in selected_ids
                rows.append(row)
            if allowed is not None:
                selected = {row["canonical_nodeid"] for row in rows if row["selected_by_repository"]}
                missing = allowed - selected
                if missing:
                    raise pytest.UsageError("planned nodes disappeared or prerequisites changed: " + repr(sorted(missing)))
                moved = [item for item, row in before if id(item) in selected_ids and row["canonical_nodeid"] not in allowed]
                config.hook.pytest_deselected(items=moved)
                retained = {id(item) for item, row in before if row["canonical_nodeid"] in allowed}
                items[:] = [item for item in items if id(item) in retained]
            if controller_execution:
                selected = [row for row in rows if row["canonical_nodeid"] in allowed]
                if (len(selected) != 1 or selected[0]["groups"] or selected[0]["lane"] != "integration" or
                        selected[0]["selected_by_repository"] is not True or
                        [item.nodeid for item in items] != requested_selection or
                        any(row["nodeid"] != row["canonical_nodeid"] for row in rows)):
                    raise pytest.UsageError("controller execution requires one ungrouped selected integration node")
            worker = getattr(config, "workerinput", {}).get("workerid", "controller")
            value = {"rows": rows, "raw_nodeids": [row["canonical_nodeid"] for _item, row in before],
                     "selected": [item.nodeid for item in items],
                     "collect_only": collecting, **schedule,
                     "local_schedule": local_schedule, "marker": config.getoption("markexpr"),
                     "requested_modules": requested_modules, "module_reports": module_reports,
                     "collection_anomalies": collection_anomalies}
            (out / (worker + ".json")).write_text(json.dumps(value, indent=2, sort_keys=True) + "\n")
            return result

    config.pluginmanager.register(Inventory(), "pcc-unified-validation-inventory")
