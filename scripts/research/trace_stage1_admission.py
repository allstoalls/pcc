"""Observe the host Stage1 scheduler without altering PCC's native compiler.

Requires CPython 3.12+ sys.monitoring. Use only for attribution, not timing A/B.
The source fingerprint and exact unique observation sites are recorded; an
unknown source layout fails closed rather than inferring a scheduler event.
"""
from __future__ import annotations

import argparse
import hashlib
import inspect
import json
import os
from pathlib import Path
import runpy
import sys
import time


_SITES = {
    '    validate_handoff_slots(tasks)': 'pool_begin',
    '                if result == _WORKER_RUNNING:': 'poll_result',
    '                if tasks[index].get("handoff_request", ""):': 'seal_begin',
    '                observations.append(completed_task_observation(tasks[index], observed_peak))': 'seal_end',
    '                del attempt_tokens[pid]': 'retire_end',
    '            if len(active) == 1 and active[0][4] > 0:': 'snapshot',
    '                _stop_resource_worker(pid)': 'cancel_begin',
    '                active.pop()': 'cancel_end',
    '                        prepare_handoff_task(tasks[item], completed_tokens[dependency])': 'prepare_begin',
    '                    input_path = str(tasks[item].get("input_path", "") or "")': 'prepare_end',
    # The single common boundary after the repeated-decision skip and
    # before either covered or ordinary scheduling chooses a task.
    '                covered_choice = None': 'decision_begin',
    '                if index < 0:': 'decision',
    '                pid = _start_resource_worker(specs, index)': 'launch_begin',
    '                argv, vector = [], []': 'launch_end',
    '            _stop_resource_workers(active)': 'cleanup_begin',
}


class Stage1AdmissionObserver:
    def __init__(self, path, *, phase='indexed-backend', max_bytes=64*1024*1024, task_priors=False, advisory=False):
        self.path = Path(path)
        self.phase = phase
        self.task_priors = task_priors
        self.advisory = advisory
        self.max_bytes = max_bytes
        self.bytes = 0
        self.seq = 0
        self.pool = 0
        self.frames = {}
        self.last_snapshot = {}
        self.prepare_pending = {}
        self.decision_pending = set()
        self.failure = None
        self.truncated = False

    def __enter__(self):
        from pcc.frontends.python.worker_process_pool import run_resource_worker_processes
        if sys.implementation.name != 'cpython' or not hasattr(sys, 'monitoring'):
            raise RuntimeError('Stage1 observer requires CPython sys.monitoring')
        self.monitor = sys.monitoring
        self.code = run_resource_worker_processes.__code__
        lines, start = inspect.getsourcelines(run_resource_worker_processes)
        self.sites = {}
        for source, event in _SITES.items():
            matches = [start+i for i, line in enumerate(lines) if line.rstrip() == source]
            # The handoff condition occurs both at seal retirement and spawn.
            # Select the one whose next import names the retirement owner.
            if event == 'seal_begin':
                matches = [line for line in matches if 'retire_handoff_task' in ''.join(lines[line-start+1:line-start+4])]
            if len(matches) != 1:
                raise RuntimeError(f'unknown scheduler source site: {event}')
            self.sites[matches[0]] = event
        self.tool = next((i for i in range(6) if self.monitor.get_tool(i) is None), None)
        if self.tool is None:
            raise RuntimeError('no free sys.monitoring tool ID')
        self.stream = self.path.open('x', encoding='utf-8', newline='\n')
        try:
            self.source_sha256 = hashlib.sha256(Path(self.code.co_filename).read_bytes()).hexdigest()
            self.monitor.use_tool_id(self.tool, 'pcc-stage1-admission')
            self.monitor.register_callback(self.tool, self.monitor.events.LINE, self._line)
            self.monitor.register_callback(self.tool, self.monitor.events.PY_RETURN, self._return)
            self.monitor.set_local_events(self.tool, self.code, self.monitor.events.LINE | self.monitor.events.PY_RETURN)
        except BaseException:
            self.stream.close()
            if self.monitor.get_tool(self.tool) == 'pcc-stage1-admission':
                self.monitor.free_tool_id(self.tool)
            raise
        return self

    def __exit__(self, kind, value, traceback):
        self.monitor.set_local_events(self.tool, self.code, 0)
        self.monitor.register_callback(self.tool, self.monitor.events.LINE, None)
        self.monitor.register_callback(self.tool, self.monitor.events.PY_RETURN, None)
        self.monitor.free_tool_id(self.tool)
        successful = kind is None or (kind is SystemExit and value.code in (None, 0))
        incomplete = bool(self.failure is not None or self.frames or self.truncated or not self.pool)
        if self.advisory and self.pool and not self.truncated:
            # The original test outcome remains primary. A failed diagnostic
            # receipt is not evidence of a failed compiler or vice versa.
            try:
                status = "incomplete" if incomplete else ("complete" if successful else "aborted")
                self._record(self.pool, "observer_status", (status,))
            except Exception:
                pass
        self.stream.close()
        if successful and incomplete and not self.advisory:
            raise RuntimeError('Stage1 admission observation incomplete') from self.failure

    def _record(self, pool, event, data):
        if self.truncated:
            return
        row = {'schema': 'pcc.stage1.admission_observation.v1', 'source_sha256': self.source_sha256,
               'owner_pid': os.getpid(), 'pool': pool, 'seq': self.seq,
               'monotonic_ns': time.monotonic_ns(), 'event': event, 'data': data}
        encoded = json.dumps(row, separators=(',', ':')) + '\n'
        if self.bytes + len(encoded.encode()) > self.max_bytes:
            row['event'], row['data'] = 'trace_truncated', []
            encoded = json.dumps(row, separators=(',', ':')) + '\n'
            self.truncated = True
        self.stream.write(encoded)
        self.stream.flush()
        self.bytes += len(encoded.encode())
        self.seq += 1

    def _task_prior(self, pool, index, task):
        # Opt-in bounded numeric attribution only; never copy task objects,
        # source bytes, paths, environment, class text, command or token.
        inputs = task.get("inputs", [])
        model = task.get("startup_prior_model", "")
        estimate = task.get("estimate_bytes", 0)
        if (type(inputs) is not list or len(inputs) > 47
                or any(type(value) is not int or value < 0 for value in inputs)
                or type(model) is not str or len(model) > 64
                or type(estimate) is not int or estimate < 0):
            raise RuntimeError("invalid bounded scheduler prior observation")
        self._record(pool, "task_prior", (index, model, inputs, estimate))

    def _line(self, code, lineno):
        if self.advisory and self.truncated:
            return self.monitor.DISABLE
        event = self.sites.get(lineno)
        if event is None:
            return self.monitor.DISABLE
        if self.failure is not None:
            return None
        try:
            frame = sys._getframe(1)
            loc = frame.f_locals
            key = id(frame)
            if event == 'pool_begin':
                if key in self.frames:
                    raise RuntimeError('unretired prior observed pool frame')
                tasks = loc['tasks']
                if not self.phase or any(t.get('diagnostic_phase') == self.phase for t in tasks):
                    self.pool += 1
                    self.frames[key] = self.pool
                    self._record(self.pool, event, (len(tasks), loc['width'], loc['tree_budget']))
                    for i, t in enumerate(tasks):
                        self._record(self.pool, 'task', (i, t.get('diagnostic_phase', ''),
                                     t.get('diagnostic_indices', []), t.get('depends_on', -1),
                                     t.get('handoff_slot', -1)))
                        if self.task_priors:
                            self._task_prior(self.pool, i, t)
                return None
            pool = self.frames.get(key)
            if pool is None:
                return None
            if event == 'poll_result':
                from pcc.frontends.python.worker_process_pool import _WORKER_RUNNING
                if loc['result'] == _WORKER_RUNNING:
                    return None
                event = 'poll_exit'
                data = tuple(loc[k] for k in ('index', 'pid', 'result', 'reservation', 'observed_peak'))
            elif event == 'snapshot':
                state = loc['state']
                rss = state[1] if state is not None else {}
                active = tuple((*row, rss.get(row[1], -1)) for row in loc['active'])
                data = (loc['owner_rss'], rss.get(loc['owner_pid'], -1), loc['outside'], loc['available'], active)
                if self.last_snapshot.get(pool) == data:
                    return None
                self.last_snapshot[pool] = data
            elif event == 'prepare_begin':
                self.prepare_pending[pool] = loc['item']
                data = (loc['item'], loc['dependency'])
            elif event == 'prepare_end':
                if self.prepare_pending.get(pool) != loc['item']:
                    return None
                self.prepare_pending.pop(pool, None)
                if self.task_priors:
                    self._task_prior(pool, loc['item'], loc['tasks'][loc['item']])
                data = (loc['item'],)
            elif event == 'decision_begin':
                if pool in self.decision_pending:
                    return None  # Multi-line call resumes at its opening line.
                self.decision_pending.add(pool)
                data = (loc['ready'], loc['reservations'], loc['available'], len(loc['observations']), loc['state'] is not None)
            elif event == 'decision':
                if pool not in self.decision_pending:
                    raise RuntimeError('decision result without observed call')
                self.decision_pending.remove(pool)
                data = tuple(loc[k] for k in ('ready', 'reservations', 'available', 'index', 'demand', 'exclusive')) + (len(loc['observations']), loc['state'] is not None)
            elif event == 'launch_begin':
                data = (loc['index'], loc['retries'][loc['index']], loc['demand'], loc['exclusive'])
            elif event == 'launch_end':
                data = (loc['index'], loc['pid'], loc['retries'][loc['index']], loc['demand'], loc['exclusive'])
            elif event in ('seal_begin', 'seal_end'):
                data = (loc['index'], loc['pid'], loc['observed_peak'], bool(loc['tasks'][loc['index']].get('handoff_request', '')))
            elif event == 'cleanup_begin':
                data = tuple(loc['active'])
            elif event == 'cancel_begin':
                data = tuple(loc[k] for k in ('index', 'pid', 'reservation', 'available', 'observed_peak'))
            else:
                data = tuple(loc[k] for k in ('index', 'pid', 'observed_peak'))
            self._record(pool, event, data)
        except Exception as exc:
            self.failure = exc
        return None

    def _return(self, code, offset, retval):
        try:
            frame = sys._getframe(1)
            key = id(frame)
            pool = self.frames.pop(key, None)
            if pool is not None:
                self._record(pool, 'pool_return', (len(frame.f_locals['completed']),))
                self.last_snapshot.pop(pool, None)
                if pool in self.decision_pending or pool in self.prepare_pending:
                    raise RuntimeError('unfinished scheduler observation edge')
        except Exception as exc:
            self.failure = exc


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', required=True, type=Path)
    parser.add_argument('--phase', default='indexed-backend')
    parser.add_argument('pcc_args', nargs=argparse.REMAINDER)
    args = parser.parse_args()
    forwarded = args.pcc_args[1:] if args.pcc_args[:1] == ['--'] else args.pcc_args
    sys.argv = ['pcc', *forwarded]
    with Stage1AdmissionObserver(args.output, phase=args.phase):
        runpy.run_module('pcc', run_name='__main__')


if __name__ == '__main__':
    main()
