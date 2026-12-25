"""Opt-in durable pytest reports: -p scripts.pytest_live_report --pcc-live-report PATH.

The controller records each report as it arrives, including xdist reports.
Failure tracebacks survive a later outer watchdog or interrupted session.
"""

from __future__ import annotations

import json
import math
import os
from pathlib import Path
import platform
import sys
import time

import pytest
from _pytest._io.saferepr import saferepr
from _pytest.subtests import SubtestReport

from scripts.ci_validation_inventory import serial


def pytest_addoption(parser):
    parser.addoption("--pcc-live-report", default=None, help="New JSONL report path")
    parser.addoption("--pcc-live-subtests", action="store_true", default=False,
                     help="Separate explicit subtest events for subtest-aware consumers")
    parser.addoption("--pcc-live-collection-witness", action="store_true", default=False,
                     help="Record each worker's before/after repository collection inventory")


def pytest_configure(config):
    path = config.getoption("--pcc-live-report")
    if config.getoption("--pcc-live-collection-witness"):
        if not path:
            raise pytest.UsageError("collection witnesses require --pcc-live-report")
        config.pluginmanager.register(CollectionWitness(config), "pcc-live-collection-witness")
    if path and not hasattr(config, "workerinput"):
        config.pluginmanager.register(LiveReport(Path(path), config), "pcc-live-report")


class CollectionWitness:
    """Observe the original hooks, without changing selection or evaluating gates."""

    def __init__(self, config):
        self.config = config
        self.value = None

    @pytest.hookimpl(wrapper=True, tryfirst=True)
    def pytest_collection_modifyitems(self, items):
        # Same before/after shape as ci_validation_inventory. Retain actual
        # objects until all selection and xdist group spelling hooks finish.
        before = [(item, {
            "canonical_nodeid": item.nodeid,
            "integration": bool(item.get_closest_marker("integration")),
            "gates": [{"args": serial(mark.args), "kwargs": serial(mark.kwargs)}
                      for mark in item.iter_markers("pcc_gate")],
        }) for item in items]
        result = yield
        selected_ids = {id(item) for item in items}
        rows = [dict(row, nodeid=item.nodeid, selected=id(item) in selected_ids)
                for item, row in before]
        self.value = {
            "version": 1, "platform": sys.platform, "machine": platform.machine().lower(),
            "marker": self.config.getoption("markexpr"),
            "keyword": self.config.getoption("keyword"),
            "rows": rows, "selected": [item.nodeid for item in items],
        }
        return result

    @pytest.hookimpl(tryfirst=True)
    def pytest_sessionfinish(self, session, exitstatus):
        if hasattr(self.config, "workeroutput"):
            self.config.workeroutput["pcc_collection_witness"] = self.value
        else:
            reporter = self.config.pluginmanager.getplugin("pcc-live-report")
            if self.value is not None:
                reporter.write("collection_witness", worker="controller", witness=self.value)


class _MarkerProgress:
    """Optional complete-marker checkpoint using the controller's existing roster."""
    LIMIT = 65536
    REPORT_LIMIT = 4 * LIMIT
    PERIOD_MS = 5000
    PHASE = {"setup": 1, "call": 2, "teardown": 4}

    @classmethod
    def create(cls, live_path, config):
        directory = os.environ.get("PCC_MARKER_REPORT_DIR")
        shard = os.environ.get("PCC_MARKER_SHARD")
        partition = os.environ.get("PCC_MARKER_PARTITION", "all")
        manifest = os.environ.get("PCC_CI_STAGE1_MANIFEST_SHA256", "")
        if (not directory or not shard or not manifest or partition not in ("all", "remainder")
                or live_path != Path(directory) / "live.jsonl"):
            return None
        marker = config.getoption("markexpr")
        workers = config.getoption("numprocesses", default=0)
        if (marker not in ("integration", "not integration") or type(workers) is not int
                or not 1 <= workers <= 16 or config.getoption("dist") != "loadgroup"):
            return None
        from scripts.ci_stage1_bundle import valid_digest, workflow_lease
        from scripts.ci_pytest_shards import parse_shard
        if not valid_digest(manifest):
            return None
        parse_shard(shard, marker)
        lease = workflow_lease()
        path = live_path.with_name("numeric-progress.json")
        if path.exists() or path.is_symlink():
            return None
        return cls(path, dict(source_commit=lease["sha"], run_id=lease["run_id"], run_attempt=lease["run_attempt"],
                              manifest_sha256=manifest, marker=marker, partition=partition, shard=shard, workers=workers))

    def __init__(self, path, binding):
        self.path, self.binding = path, binding
        self.start, self.last_snapshot, self.snapshots = time.monotonic(), -self.PERIOD_MS, 0
        self.ready, self.collected, self.states = {}, {}, None
        self.roster_ambiguous = self.roster_truncated = self.ambiguous = self.truncated = self.observer_error = False
        self.reports = self.duplicates = self.unexpected = self.order_errors = self.subtests = self.xfails = 0
        self.teardown = self.complete = 0
        self.first_report = self.last_report = None
        self.outcomes = {p: dict.fromkeys(("passed", "failed", "skipped"), 0) for p in self.PHASE}
        self.duration_ns = dict.fromkeys(self.PHASE, 0)
        self.exitstatus = None
        self.snapshot(True)

    def ms(self):
        return int((time.monotonic() - self.start) * 1000)

    def worker(self, node, ids=None, same=True):
        worker = node.gateway.id  # private controller key, never serialized
        times = self.ready if ids is None else self.collected
        if (type(worker) is not str or len(worker) > 32 or worker in times
                or len(times) >= self.binding["workers"] or (ids is not None and worker not in self.ready)):
            self.roster_ambiguous = True
        else:
            times[worker] = self.ms()
            if ids is not None:
                if len(ids) > self.LIMIT:
                    self.roster_truncated = True
                elif self.states is None:
                    self.states = dict.fromkeys(ids, 0)  # existing collected identities, not a second collection
                    self.roster_ambiguous |= len(self.states) != len(ids)
                self.roster_ambiguous |= not same
        self.snapshot(True)

    def report(self, report):
        if self.reports >= self.REPORT_LIMIT:
            self.truncated = True
        else:
            self.reports += 1
            self.last_report = self.ms()
            if self.first_report is None:
                self.first_report = self.last_report
            if isinstance(report, SubtestReport):
                self.subtests += 1
            elif (self.states is None or report.nodeid not in self.states
                    or report.when not in self.PHASE or report.outcome not in self.outcomes[report.when]
                    or not math.isfinite(report.duration) or not 0 <= report.duration <= 86400):
                self.unexpected += 1
                self.ambiguous = True
            else:
                bit, mask = self.PHASE[report.when], self.states[report.nodeid]
                if mask & bit:
                    self.duplicates += 1
                    self.ambiguous = True
                elif (bit == 1 and mask != 0) or (bit == 2 and mask != 1) or (bit == 4 and mask not in (1, 3)):
                    self.order_errors += 1
                    self.ambiguous = True
                else:
                    self.states[report.nodeid] = mask | bit
                    self.outcomes[report.when][report.outcome] += 1
                    self.duration_ns[report.when] += round(report.duration * 1_000_000_000)
                    self.teardown += int(bit == 4)
                    self.complete += int((mask | bit) == 7)
                    self.xfails += int(hasattr(report, "wasxfail"))
        self.snapshot(self.reports == 1)

    def finish(self, exitstatus):
        self.exitstatus = int(exitstatus)
        self.snapshot(True)

    def snapshot(self, force=False):
        # Reuse the marker's atomic inventory writer. No extra thread; killed
        # controllers leave the last observed prefix, not a verdict.
        now = self.ms()
        if self.snapshots >= 1024 or not force and now - self.last_snapshot < self.PERIOD_MS:
            return
        self.snapshots += 1
        self.last_snapshot = now
        from scripts.ci_pytest_markers import _save_inventory
        exact = (len(self.ready) == len(self.collected) == self.binding["workers"]
                 and self.ready.keys() == self.collected.keys() and self.states is not None
                 and not self.roster_ambiguous and not self.roster_truncated and not self.observer_error)
        spans = [self.collected[k] - self.ready[k] for k in self.collected.keys() & self.ready.keys()]
        _save_inventory(self.path, {
            "schema": "pcc.ci.marker-observed-progress.v1", **self.binding,
            "qualification": "NOT_EVALUATED", "observed_prefix_only": True,
            "snapshot_elapsed_ms": now, "snapshot_attempts": self.snapshots, "snapshot_limit": self.snapshots == 1024,
            "session_exitstatus": self.exitstatus,
            "roster": {"ready_observed": len(self.ready), "collection_observed": len(self.collected),
                       "complete_equal_roster_observed": exact, "ambiguous": self.roster_ambiguous,
                       "truncated": self.roster_truncated, "selected_count_first_observed": len(self.states) if self.states is not None else None,
                       "first_ready_ms": min(self.ready.values(), default=None), "last_ready_ms": max(self.ready.values(), default=None),
                       "first_collection_ms": min(self.collected.values(), default=None), "last_collection_ms": max(self.collected.values(), default=None),
                       "ready_to_collection_min_ms": min(spans, default=None), "ready_to_collection_max_ms": max(spans, default=None)},
            "reports": {"observed": self.reports, "duplicate_phase_events": self.duplicates, "unexpected_events": self.unexpected,
                        "out_of_order_phase_events": self.order_errors, "subtest_events": self.subtests, "xfail_events": self.xfails,
                        "distinct_nodes_teardown_observed": self.teardown, "distinct_nodes_all_three_phases_observed": self.complete,
                        "first_report_ms": self.first_report, "last_report_ms": self.last_report,
                        "unique_first_phase_outcomes": self.outcomes, "sum_unique_first_report_duration_ns_by_phase": self.duration_ns},
            "ambiguous": self.ambiguous or self.roster_ambiguous, "truncated": self.truncated or self.roster_truncated,
            "observer_error": self.observer_error,
            "timing_scope": "controller hook wall offsets; report duration sums are not elapsed wall",
        })


class LiveReport:
    def __init__(self, path, config):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.stream = path.open("x", encoding="utf-8")
        self.collections = set()
        self.subtest_counts = {}
        self.separate_subtests = config.getoption("--pcc-live-subtests")
        self.collection_witness = config.getoption("--pcc-live-collection-witness")
        self.write(
            "start",
            argv=list(config.invocation_params.args),
            root=str(config.rootpath),
            markexpr=config.getoption("markexpr"),
            keyword=config.getoption("keyword"),
            ignore=config.getoption("ignore") or [],
            ignore_glob=config.getoption("ignore_glob") or [],
            deselect=config.getoption("deselect") or [],
            collect_only=config.getoption("collectonly"),
            maxfail=config.getoption("maxfail"),
            separate_subtests=self.separate_subtests,
            collection_witness=self.collection_witness,
            workers=config.getoption("numprocesses", default=0),
            dist=config.getoption("dist", default="no"),
            platform=sys.platform,
            machine=platform.machine().lower(),
            lf=bool(config.getoption("lf", default=False)),
            stepwise=bool(config.getoption("stepwise", default=False)),
            stepwise_skip=bool(config.getoption("stepwise_skip", default=False)),
            inifile=str(config.inipath or ""),
            override_ini=config.getoption("override_ini") or [],
            pyargs=bool(config.getoption("pyargs", default=False)),
            noconftest=bool(config.getoption("noconftest", default=False)),
            confcutdir=str(config.getoption("confcutdir") or ""),
            source_manifest=os.environ.get("PCC_VALIDATION_SOURCE_MANIFEST", ""),
            validation_environment={
                name: os.environ.get(name, "")
                for name in (
                    "PCC_VALIDATION_SOURCE_MANIFEST",
                    "PCC_VALIDATION_INSTALLATION_SHA256",
                    "PCC1_BINARY",
                    "PCC_SOURCE_ROOT",
                    "PCC_REPO_ROOT",
                    "PCC_RUNTIME_ARCHIVE",
                )
            },
        )
        self.progress = None
        try:
            self.progress = _MarkerProgress.create(path, config)
        except Exception:
            pass

    def _progress(self, method, *args):
        progress = getattr(self, "progress", None)
        if progress is not None:
            try:
                getattr(progress, method)(*args)
            except Exception:
                progress.observer_error = True

    def write(self, event, **fields):
        self.stream.write(json.dumps({"event": event, "time": time.time(), **fields}) + "\n")
        self.stream.flush()
        if fields.get("outcome") == "failed" or event in {"finish", "internalerror", "interrupt", "worker_crash"}:
            os.fsync(self.stream.fileno())

    def pytest_runtest_logreport(self, report):
        fields = dict(
            nodeid=report.nodeid,
            when=report.when,
            outcome=report.outcome,
            duration=report.duration,
        )
        if report.failed or report.skipped:
            fields["longrepr"] = report.longreprtext
        if hasattr(report, "wasxfail"):
            fields["wasxfail"] = report.wasxfail
        if self.separate_subtests and isinstance(report, SubtestReport):
            # uv.lock pins pytest 9's real SubtestReport, also reconstructed by
            # xdist from its "SubTestReport" transport discriminator. Never
            # reinterpret duplicate ordinary call phases as passing subtests.
            index = self.subtest_counts.get(report.nodeid, 0) + 1
            self.subtest_counts[report.nodeid] = index
            fields.update(subtest_index=index, report_type="_pytest.subtests.SubtestReport",
                          subtest_context={"msg": report.context.msg,
                                           "kwargs": {key: saferepr(value) for key, value in report.context.kwargs.items()}})
            self.write("subtest", **fields)
        else:
            # Existing strict consumers count all raw reports and reject extra
            # phases. Do not hide subtests from a consumer that did not opt in.
            self.write("report", **fields)
        self._progress("report", report)

    def pytest_collectreport(self, report):
        if report.failed:
            self.write(
                "collection",
                nodeid=report.nodeid,
                outcome=report.outcome,
                longrepr=report.longreprtext,
            )

    def record_collection(self, nodeids):
        identity = tuple(nodeids)
        if identity not in self.collections:
            self.collections.add(identity)
            self.write("collected", nodeids=list(identity))

    def pytest_collection_finish(self, session):
        if not session.config.getoption("numprocesses", default=0):
            self.record_collection([item.nodeid for item in session.items])

    @pytest.hookimpl(optionalhook=True)
    def pytest_testnodeready(self, node):
        self._progress("worker", node)

    @pytest.hookimpl(optionalhook=True)
    def pytest_xdist_node_collection_finished(self, node, ids):
        self.record_collection(ids)
        self._progress("worker", node, ids, len(self.collections) == 1)

    def pytest_deselected(self, items):
        self.write("deselected", nodeids=[item.nodeid for item in items])

    def pytest_internalerror(self, excrepr, excinfo):
        self.write("internalerror", exception_type=excinfo.typename, longrepr=str(excrepr))

    def pytest_keyboard_interrupt(self, excinfo):
        self.write("interrupt", exception_type=excinfo.typename, longrepr=str(excinfo.value))

    @pytest.hookimpl(optionalhook=True)
    def pytest_testnodedown(self, node, error):
        if error is not None:
            self.write("worker_crash", worker=node.gateway.id, error=str(error))
        if getattr(self, "collection_witness", False):
            self.write("collection_witness", worker=node.gateway.id,
                       witness=getattr(node, "workeroutput", {}).get("pcc_collection_witness"))

    def pytest_sessionfinish(self, session, exitstatus):
        self.write(
            "finish",
            exitstatus=int(exitstatus),
            testscollected=session.testscollected,
            testsfailed=session.testsfailed,
            shouldstop=str(session.shouldstop) if session.shouldstop else "",
            shouldfail=str(session.shouldfail) if session.shouldfail else "",
        )

        self._progress("finish", exitstatus)

    def pytest_unconfigure(self, config):
        self.stream.close()
