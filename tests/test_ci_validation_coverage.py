"""Authored receipt models, not evidence of real pytest/compiler execution.

Only checkout identity/module discovery are modeled. Collection, ownership,
phase summaries, batching and the aggregate are the actual source functions.
"""
from __future__ import annotations

import copy
import base64
import hashlib
import json
from pathlib import Path
import tomllib

import pytest

from scripts import ci_validation_coverage as coverage
from scripts import ci_validation_owners as owners
from scripts import ci_validation_plan as planner
from scripts import ci_validation_run as runner


def put(path, value):
    runner.save(path, value)


def events(path, value):
    path.write_text(''.join(json.dumps(row) + '\n' for row in value))


def mutate(path, change):
    value = json.loads(path.read_text())
    change(value)
    put(path, value)


def model(tmp_path, monkeypatch, *, owner_deselected=False, owned_lane='reference', go_source=False, shared_handoff=False,
          compile_batch=False, cpp_policy=False, cpp_darwin=False, elsewhere=None, shared_serial=False):
    assert not cpp_darwin or cpp_policy
    root = tmp_path / 'checkout'
    root.mkdir()
    domain = 'cpp' if cpp_policy else ('shared' if shared_handoff or shared_serial else 'go')
    module = ('tests/cpp/test_cpp_algorithm_copy.py' if cpp_policy else
              'tests/python/test_serial_model.py' if shared_serial else 'tests/go/test_model.py')
    policy = '[tool.pcc-ci.group_policy]\n'
    if compile_batch:
        # The declared compile-worker module runs in its own batches with two
        # pytest workers and two exact worker inventories.
        policy += '[tool.pcc-ci.compile_worker_batches]\nworkers = 2\nfiles = ["%s"]\n' % module
    if shared_serial:
        policy += ('[tool.pcc-ci.compile_worker_batches]\nworkers = 2\nfiles = ["%s"]\n'
                   % runner.SHARED_SERIAL_INTEGRATION_NODES[0].split('::', 1)[0])
    if cpp_policy:
        policy += ('[tool.pcc-ci.compile_worker_batches]\nworkers = 2\n'
                   'files = ["tests/cpp/test_cpp_class_template_enums.py"]\n'
                   '[tool.pcc-ci.cpp_integration_worker_batches]\n'
                   'files = ["%s"]\n') % module
    (root / 'pyproject.toml').write_text(policy)
    config = tomllib.loads(policy)
    node = module + '::test_reference'
    manifest = {'schema': 1, 'default_platform': 'linux-x86_64', 'overrides': [
        {'domain': 'go', 'lane': 'reference', 'nodeid': node,
         'platforms': ['linux-x86_64', 'macos-arm64'],
         'tools': {'linux-x86_64': [], 'macos-arm64': ['clang']}}]}
    manifest['overrides'].append({'domain': 'go', 'lane': owned_lane, 'nodeid': module + '::test_darwin',
        'platforms': ['macos-arm64'], 'tools': {'macos-arm64': ['clang']}})
    if elsewhere == 'owned':
        manifest['overrides'].append({'domain': 'go', 'lane': 'ordinary', 'nodeid': module + '::test_elsewhere',
            'platforms': ['linux-aarch64'], 'tools': {'linux-aarch64': []}})
    if cpp_policy:
        manifest['overrides'] = []
        if cpp_darwin:
            # The ordinary Darwin lane owns two modeled source nodes: one
            # ordinary batch and one independently constrained compile batch.
            compile_file = 'tests/cpp/test_cpp_class_template_enums.py'
            manifest['overrides'] = [
                {'domain': 'cpp', 'lane': 'ordinary', 'nodeid': path + '::test_darwin',
                 'platforms': ['macos-arm64'], 'tools': {'macos-arm64': ['clang']}}
                for path in (module, compile_file)
            ]
    if go_source:
        from tests.test_ci_validation_owners import ROOT, go_darwin_rows
        manifest, _ = owners.read_manifest(ROOT)
        manifest = dict(manifest, overrides=[rule for rule in manifest['overrides'] if rule['domain'] == 'go'])
        source_rows = go_darwin_rows()
    if shared_handoff:
        # This observed-source fixture deliberately selects only the handoff
        # owner; other actual shared compiler owners are outside its model.
        # Their exact singleton guards are independently tested in the runner.
        monkeypatch.setattr(runner, 'SHARED_SINGLETON_NODES', {})
        from tests.test_ci_validation_owners import ROOT, HANDOFF_NODE, handoff_darwin_rows
        manifest, _ = owners.read_manifest(ROOT)
        rules = [rule for rule in manifest['overrides'] if rule['nodeid'] == HANDOFF_NODE]
        assert rules == [dict(domain='shared', lane='ordinary', nodeid=HANDOFF_NODE,
                              platforms=['macos-arm64'], tools={'macos-arm64': []})]
        manifest = dict(manifest, overrides=rules)
        source_rows = handoff_darwin_rows()
    if shared_serial:
        # Authored miniature inventory with precisely the three actual node
        # identities. Other shared singleton owners are outside this scoped
        # model and retain their separate real-planner validation.
        monkeypatch.setattr(runner, 'SHARED_SINGLETON_NODES',
                            {'integration': runner.SHARED_SERIAL_INTEGRATION_NODES})
        manifest = dict(manifest, overrides=[])
        source_rows = []
        for node in runner.SHARED_SERIAL_INTEGRATION_NODES:
            file, func = node.split('::', 1)
            source_rows.append(dict(file=file, function=func.split('[', 1)[0], nodeid=node,
                canonical_nodeid=node, lane='integration', groups=[], gates=[],
                reference_activity='model', selected_by_repository=True))
        for lane in ('ordinary', 'reference'):
            node = module + '::test_' + lane
            source_rows.append(dict(file=module, function='test_' + lane, nodeid=node,
                canonical_nodeid=node, lane=lane, groups=[], gates=[],
                reference_activity='model', selected_by_repository=True))
        source_rows.sort(key=lambda row: row['file'])
    real_source = go_source or shared_handoff or shared_serial
    files = sorted({row['file'] for row in source_rows}) if real_source else [module]
    if cpp_policy:
        files = sorted([module, *[file for _label, file, _function, _nodes
                                 in runner.CPP_REFERENCE_EXACT_OWNERS]])
        if cpp_darwin:
            files = sorted(set(files) | {compile_file})
    put(root / owners.MANIFEST, manifest)
    _, sha = owners.read_manifest(root)
    current = dict(repository='example/pcc', sha='a' * 40, run_id='17', run_attempt='2')
    environ = {'GITHUB_' + key.upper(): value for key, value in current.items()}
    source = dict(sha=current['sha'], files={'test.py': 'b' * 64}, sparse_omissions=[],
                  ownership_manifest=manifest, ownership_manifest_sha256=sha)
    if shared_handoff:
        provider = 'pcc/frontends/python/pipeline_indexed_handoff.py'
        source['files'] = {path: hashlib.sha256((ROOT / path).read_bytes()).hexdigest()
                           for path in (*files, provider)}
    monkeypatch.setattr(runner, 'identity', lambda: copy.deepcopy(source))
    monkeypatch.setattr(runner, 'modules', lambda domain, root=root: files)
    matrix = [dict(domain=domain, lane=lane) for lane in runner.LANES]
    extra = owners.additional_campaigns([domain], manifest)
    independent = [entry for entry in matrix if not coverage.requires_native_inputs(**entry)]
    native = [entry for entry in matrix if coverage.requires_native_inputs(**entry)]
    plan = dict(schema=1, context=current, after=current['sha'], domains=[domain], source=True,
                ownership_manifest_sha256=sha, matrix={'include': matrix}, source_independent=bool(independent),
                matrix_independent={'include': independent}, source_native=bool(native), matrix_native={'include': native},
                source_platform=bool(extra), matrix_platform={'include': extra},
                source_platform_host=bool([row for row in extra if not coverage.requires_native_inputs(
                    row['domain'], row['lane'], platform=row['platform'])]),
                matrix_platform_host={'include': [row for row in extra if not coverage.requires_native_inputs(
                    row['domain'], row['lane'], platform=row['platform'])]},
                source_platform_native=bool([row for row in extra if coverage.requires_native_inputs(
                    row['domain'], row['lane'], platform=row['platform'])]),
                matrix_platform_native={'include': [row for row in extra if coverage.requires_native_inputs(
                    row['domain'], row['lane'], platform=row['platform'])]})
    plan_path = tmp_path / 'validation-plan.json'
    put(plan_path, plan)
    artifacts = tmp_path / 'artifacts'
    artifacts.mkdir()
    raw = [dict(file=module, function='test_' + lane, nodeid=module + '::test_' + lane,
                canonical_nodeid=module + '::test_' + lane, lane=lane, groups=[], gates=[],
                reference_activity='model', selected_by_repository=True) for lane in runner.LANES]
    raw.append(dict(raw[-1], lane=owned_lane, function='test_darwin', nodeid=module + '::test_darwin',
                    canonical_nodeid=module + '::test_darwin'))
    if elsewhere:
        # Gated away on both source platforms, with or without an owner row.
        raw.append(dict(raw[0], lane='ordinary', function='test_elsewhere', nodeid=module + '::test_elsewhere',
                        canonical_nodeid=module + '::test_elsewhere', selected_by_repository=False,
                        gates=[{'unavailable': 'needs Linux arm64'}]))
    base_rows = source_rows if real_source else raw
    if cpp_policy:
        # Exact reference owner node identities and one integration-only
        # module reproduce the producer scheduling paths, not compiler output.
        base_rows = [entry for entry in raw if entry['function'] in {'test_ordinary', 'test_integration'}]
        assert len(base_rows) == 2
        if cpp_darwin:
            for path in (module, compile_file):
                nodeid = path + '::test_darwin'
                base_rows.append(dict(raw[0], file=path, lane='ordinary',
                                      function='test_darwin', nodeid=nodeid, canonical_nodeid=nodeid))
        for _label, file, function, exact_nodes in runner.CPP_REFERENCE_EXACT_OWNERS:
            base_rows.extend(dict(file=file, function=function, nodeid=node,
                canonical_nodeid=node, lane='reference', groups=[], gates=[],
                reference_activity='model', selected_by_repository=True) for node in exact_nodes)
    native_ids = ({rule['nodeid'] for rule in manifest['overrides']} if real_source or cpp_policy else
                  {module + '::test_darwin'})
    directories = {}
    for item in [dict(row, platform='linux-x86_64') for row in matrix] + extra:
        lane, platform = item['lane'], item['platform']
        compile_workers, compile_files = runner.campaign_compile_worker_policy(config, domain, lane)
        compile_files = list(compile_files)
        local_files = (files if platform == 'linux-x86_64' else
                       owners.owner_modules(manifest, domain, lane, platform))
        raw = copy.deepcopy([row for row in base_rows if row['file'] in local_files])
        for row in raw:
            if row['canonical_nodeid'] not in native_ids:
                continue
            if go_source and not row['groups']:
                # The standalone Apple shift node has a host skipif, not a
                # pcc_gate; the owner manifest, not collection, transfers it.
                row['selected_by_repository'] = True
                if not (owner_deselected and platform == 'macos-arm64'):
                    continue
            if not shared_handoff:
                row['gates'] = [{'unavailable': ('Darwin required' if go_source else 'Darwin SDK only')
                                  if platform == 'linux-x86_64' else None}]
            row['selected_by_repository'] = platform == 'macos-arm64'
            if owner_deselected and platform == 'macos-arm64':
                row['selected_by_repository'] = False
                row['gates'] = [{'unavailable': 'required owner prerequisite absent'}]
        directory = artifacts / f"coverage-{domain}-{lane}-{platform}-{current['sha']}-{current['run_attempt']}"
        directory.mkdir()
        directories[(lane, platform)] = directory
        partition = owners.partition(raw, manifest, domain, lane, platform, complete=platform == 'linux-x86_64')
        receipt = dict(domain=domain, lane=lane, workers=6, dist='loadgroup', timeout_s=runner.TIMEOUT, rss_bytes=runner.RSS,
                       group_policy={}, compile_worker_batches={'workers': compile_workers, 'files': compile_files},
                       unattempted=[], unrun=[], collection_pending_modules=[],
                       raw_union_count=len(raw), lane_count=len(partition['local_nodeids']), batches=[])
        receipt['coverage'] = dict(schema=1, context=current, host=coverage.HOSTS[platform],
                                   manifest_sha256=sha, scope='domain' if platform == 'linux-x86_64' else 'owned-modules',
                                   **partition)
        receipt['transfers'] = owners.transfer_records(partition['transfers'])
        receipt['unrun'] = [dict(row, status='UNRUN_PREREQUISITE') for row in raw
                            if row['canonical_nodeid'] in partition['local_nodeids']
                            and not row['selected_by_repository']]
        for filename, value in [('source-before', source), ('source-after', source),
                ('ownership-manifest', manifest), ('modules', local_files), ('collection-plan', [local_files]),
                ('raw-inventory', {'modules': local_files, 'rows': raw}), ('tools-setup-receipt', {}),
                ('tools-before', {'verified': [], 'claim': 'declared tool bytes only; execution results are separate'}),
                ('tools-after', {'verified': [], 'claim': 'declared tool bytes only; execution results are separate'}),
                ('required-tools-before', {'platform': platform, 'bindings': []}),
                ('required-tools-after', {'platform': platform, 'bindings': []})]:
            put(directory / (filename + '.json'), value)
        if ((shared_handoff or shared_serial) and platform == 'linux-x86_64' or
                cpp_policy and coverage.requires_native_inputs(domain, lane, platform=platform)):
            # Authored same-run native-input lease shape only; never a real
            # Stage1 artifact claim. The aggregate's actual verifier runs.
            state = dict(
                lease=dict(current, run_id=int(current['run_id']), run_attempt=int(current['run_attempt']),
                           workflow='.github/workflows/pcc1-package-parity.yml'),
                owner='same_workflow_stage1_producer',
                source=dict(commit=current['sha'], clean_commit=True, source_sha256='f' * 64),
                manifest_sha256='e' * 64, bundle='/model/bundle', compiler='/model/pcc1', runtime='/model/runtime',
            )
            receipt['native_inputs'] = state
            for phase in ('before', 'after'):
                put(directory / ('native-inputs-' + phase + '.json'), state)
        if platform == 'macos-arm64' and not real_source:
            invocation = '/model/bin/clang'
            tool = dict(status='AVAILABLE', invocation=invocation, resolved=invocation, sha256='d' * 64,
                        version_observation=dict(status='COMPLETE', exit_code=0, command=[invocation, '--version'],
                            stdout='model clang', stderr='', stdout_sha256=hashlib.sha256(b'model clang').hexdigest(),
                            stdout_base64=base64.b64encode(b'model clang').decode('ascii'), stderr_base64='',
                            stderr_sha256=hashlib.sha256(b'').hexdigest()))
            cpp_tool = copy.deepcopy(tool)
            cpp_tool.update(invocation='/model/bin/g++', resolved='/model/bin/g++')
            cpp_tool['version_observation']['command'][0] = '/model/bin/g++'
            put(directory / 'tools-setup-receipt.json', {'g++': cpp_tool, 'clang': tool})
            for phase in ('before', 'after'):
                put(directory / ('tools-' + phase + '.json'), {'verified': [
                    {'tool': 'g++', 'path': '/model/bin/g++', 'sha256': tool['sha256']},
                    {'tool': 'clang', 'path': invocation, 'sha256': tool['sha256']}],
                    'claim': 'declared tool bytes only; execution results are separate'})
                put(directory / ('required-tools-' + phase + '.json'), {'platform': platform, 'bindings': [
                    dict(tool='clang', invocation=invocation, resolved=invocation, sha256=tool['sha256'])]})
        collect = directory / 'collection-000'
        collect.mkdir()
        put(collect / 'modules.json', local_files)
        raw_nodes = [row['nodeid'] for row in raw]
        selected = [row['nodeid'] for row in raw if row['selected_by_repository']]
        witness = dict(collect_only=True, workers=0, dist='no', marker='', local_schedule={'workers': 0, 'dist': 'no'},
                       requested_modules=local_files, module_reports=[{'nodeid': name, 'outcome': 'passed'} for name in local_files],
                       collection_anomalies=[], rows=raw, raw_nodeids=raw_nodes, selected=selected)
        put(collect / 'inventory/controller.json', witness)
        collection_events = [dict(event='start', collect_only=True, maxfail=0,
            platform='linux' if platform == 'linux-x86_64' else 'darwin', machine=coverage.HOSTS[platform]['machine'])]
        deselected = [node for node in raw_nodes if node not in selected]
        if deselected:
            collection_events.append(dict(event='deselected', nodeids=deselected))
        collection_events += [dict(event='collected', nodeids=selected),
            dict(event='finish', exitstatus=0, testsfailed=0, testscollected=len(selected))]
        events(collect / 'live.jsonl', collection_events)
        guarded = dict(status='COMPLETE', timeout_s=runner.TIMEOUT, max_tree_rss_bytes=runner.RSS,
                       peak_tree_rss_bytes=1000, returncode=0)
        put(collect / 'result.json', guarded)
        part = runner.summarize_collection(collect, local_files, 0)
        receipt['collections'] = [dict(directory=collect.name, modules=local_files, status=part['status'],
                                       returncode=0, raw_count=len(raw), selected_count=len(selected))]
        local = set(partition['local_nodeids'])
        selected_rows = [dict(row, selected_by_repository=row['selected_by_repository'] and row['canonical_nodeid'] in local) for row in raw]
        batches = runner.campaign_batches(selected_rows, domain, lane,
            compile_files=tuple(compile_files), platform=platform)
        put(directory / 'batch-plan.json', [[row['canonical_nodeid'] for row in batch] for batch in batches])
        for index, batch in enumerate(batches):
            path = directory / f'batch-{index:03}'
            path.mkdir()
            selection = [row['canonical_nodeid'] for row in batch]
            put(path / 'selection.json', selection)
            batch_files = {row['file'] for row in batch}
            batch_rows = [copy.deepcopy(row) for row in raw if row['file'] in batch_files]
            scheduled = selection
            if go_source:
                for row in batch_rows:
                    row['nodeid'] = row['canonical_nodeid'] + ('@' + row['groups'][0] if row['groups'] else '')
                scheduled = [row['nodeid'] for row in batch_rows if row['canonical_nodeid'] in selection]
            workers = runner.campaign_batch_workers(batch, domain, lane, compile_files,
                compile_workers, platform=platform)
            execution = dict(collect_only=False, workers=workers, dist='loadgroup' if workers else 'no', rows=batch_rows,
                             raw_nodeids=[row['canonical_nodeid'] for row in batch_rows], selected=scheduled)
            if workers == 0:
                execution.update(local_schedule={'workers': 0, 'dist': 'no'}, marker='',
                                 requested_modules=[], module_reports=[], collection_anomalies=[])
            for inventory in runner.execution_inventory_names(workers):
                put(path / 'inventory' / inventory, execution)
            reports = [dict(event='start', maxfail=0, platform='linux' if platform == 'linux-x86_64' else 'darwin', machine=coverage.HOSTS[platform]['machine'])]
            if workers == 0:
                reports[0].update(collect_only=False, workers=0, dist='no', markexpr='', keyword='',
                                  argv=['-n0', '--dist=no'])
                reports.append(dict(event='collected', nodeids=scheduled))
            for ident in scheduled:
                reports += [dict(event='report', nodeid=ident, when=phase, outcome='passed')
                            for phase in ('setup', 'call', 'teardown')]
            reports.append(dict(event='finish', exitstatus=0, testsfailed=0, **({'testscollected': 1} if workers == 0 else {})))
            events(path / 'live.jsonl', reports)
            put(path / 'result.json', guarded)
            summary = runner.summarize_batch(path, selection, [row for row in raw if row['file'] in batch_files],
                                             workers=workers)
            put(path / 'outcomes.json', summary)
            result = dict(directory=path.name, returncode=0, guard_error=None, workers=workers, **summary)
            proceed, reason = runner.batch_continuation(result)
            result.update(continue_independent_batches=proceed, continuation_reason=reason)
            receipt['batches'].append(result)
        receipt['status'] = runner.campaign_status(receipt)
        put(directory / 'receipt.json', receipt)
    return dict(root=root, environ=environ, plan=plan_path, artifacts=artifacts, directories=directories)


def join(data):
    return coverage.reconcile(data['plan'], data['artifacts'], root=data['root'], environ=data['environ'])


def test_modeled_two_owner_pass_uses_real_summary_functions(tmp_path, monkeypatch):
    for lane in ('reference', 'ordinary'):
        directory = tmp_path / lane
        directory.mkdir()
        data = model(directory, monkeypatch, owned_lane=lane)
        result = join(data)
        assert result['status'] == 'PASS', result
        reference = [row for row in result['obligations'] if row['lane'] == 'reference']
        assert {row['platform'] for row in reference} == {'linux-x86_64', 'macos-arm64'}
        assert all(row['evidence']['full_phase'] for row in reference)
        owned = [row for row in result['obligations'] if row['nodeid'].endswith('::test_darwin')]
        assert len(owned) == 1 and owned[0]['lane'] == lane
        assert owned[0]['platform'] == 'macos-arm64' and owned[0]['evidence']['full_phase']
        # A local transfer or green sibling cannot replace the owner's receipt.
        receipt = data['directories'][(lane, 'macos-arm64')] / 'receipt.json'
        saved = receipt.read_bytes()
        receipt.unlink()
        missing = join(data)
        assert missing['status'] == 'FAIL'
        assert any(row.get('platform') == 'macos-arm64' for row in missing['unresolved'])
        receipt.write_bytes(saved)
        mutate(receipt, lambda row: row['coverage'].update(host=coverage.HOSTS['linux-x86_64']))
        assert join(data)['status'] == 'FAIL'


    # The real six-node manifest also joins through production campaign and
    # aggregate functions without a Go/clang/compiler prerequisite on Mac.
    directory = tmp_path / 'go-source'
    directory.mkdir()
    data = model(directory, monkeypatch, go_source=True)
    result = join(data)
    assert result['status'] == 'PASS', result
    owned = [row for row in result['obligations'] if row['platform'] == 'macos-arm64']
    assert len(owned) == 6 and all(row['lane'] == 'ordinary' and row['tools'] == [] for row in owned)
    assert all(row['evidence']['full_phase'] for row in owned)
    linux = [row for row in result['obligations'] if row['platform'] == 'linux-x86_64']
    assert len(linux) == 11 and sum(row['lane'] == 'ordinary' for row in linux) == 9
    receipt = data['directories'][('ordinary', 'macos-arm64')] / 'receipt.json'
    saved = receipt.read_bytes()
    receipt.unlink()
    assert join(data)['status'] == 'FAIL'
    receipt.write_bytes(saved)
    mutate(receipt, lambda row: row['coverage'].update(host=coverage.HOSTS['linux-x86_64']))
    assert join(data)['status'] == 'FAIL'


def test_a_test_of_the_complete_pytest_is_listed_as_pending_and_never_passed(tmp_path, monkeypatch):
    data = model(tmp_path, monkeypatch, elsewhere='owned')
    node = 'tests/go/test_model.py::test_elsewhere'
    receipt = data['directories'][('ordinary', 'linux-x86_64')] / 'receipt.json'
    # A run without the complete pytest jobs has nobody to run the test.
    result = join(data)
    assert result['status'] == 'FAIL' and result['errors'] == [] and result['complete_pytest'] == []
    assert [(row['nodeid'], row['reason']) for row in result['unresolved']] == [
        (node, 'this run plans no complete pytest')]
    # The model has all three lanes; with the complete pytest only some of them run.
    monkeypatch.setitem(planner.REFERENCE_LANES, 'go', planner.LANES)
    mutate(data['plan'], lambda plan: plan.update(legacy=True))
    result = join(data)
    pending = dict(domain='go', lane='ordinary', nodeid=node, platform='linux-aarch64', tools=[],
                   owner='complete pytest on linux-aarch64', status='OWNED_BY_COMPLETE_PYTEST')
    assert result['status'] == 'COMPLETE_PYTEST_PENDING' and result['errors'] == result['unresolved'] == []
    assert result['complete_pytest'] == [pending] and pending in result['obligations']
    assert all(row['status'] == 'PASS' for row in result['obligations'] if row['nodeid'] != node)
    # The command accepts it only because scripts/ci_pytest_coverage.py requires
    # that test's pass on the named platform.
    with monkeypatch.context() as patch:
        patch.setattr(coverage, 'reconcile', lambda *args: result)
        assert coverage.main(['--plan', 'unused', '--artifacts', 'unused', '--out', str(tmp_path / 'out.json')]) == 0
    assert json.loads((tmp_path / 'out.json').read_text())['complete_pytest'] == [pending]
    # The lane cannot report a result for it, nor drop its owner.
    saved = receipt.read_bytes()
    for change in (lambda row: row['transfers'][-1].update(status='PASS'),
                   lambda row: row['transfers'][-1].pop('owner'),
                   lambda row: row['transfers'].pop()):
        mutate(receipt, change)
        forged = join(data)
        assert forged['status'] == 'FAIL' and 'transfer declarations differ' in str(forged['errors'])
        receipt.write_bytes(saved)
    assert join(data)['status'] == 'COMPLETE_PYTEST_PENDING'


def test_a_test_gated_away_without_an_owner_keeps_the_lane_incomplete(tmp_path, monkeypatch):
    data = model(tmp_path, monkeypatch, elsewhere='unowned')
    monkeypatch.setitem(planner.REFERENCE_LANES, 'go', planner.LANES)
    mutate(data['plan'], lambda plan: plan.update(legacy=True))
    receipt = json.loads((data['directories'][('ordinary', 'linux-x86_64')] / 'receipt.json').read_text())
    assert receipt['status'] == 'INCOMPLETE_UNRUN'
    assert [row['canonical_nodeid'] for row in receipt['unrun']] == ['tests/go/test_model.py::test_elsewhere']
    result = join(data)
    assert result['status'] == 'FAIL' and result['complete_pytest'] == []


def test_compile_worker_batches_replay_their_declared_worker_count(tmp_path, monkeypatch):
    data = model(tmp_path, monkeypatch, compile_batch=True)
    result = join(data)
    assert result['status'] == 'PASS', result
    directory = data['directories'][('reference', 'macos-arm64')]
    receipt = json.loads((directory / 'receipt.json').read_text())
    assert receipt['compile_worker_batches'] == {'workers': 2, 'files': ['tests/go/test_model.py']}
    assert receipt['batches'] and all(batch['workers'] == 2 for batch in receipt['batches'])
    inventory = directory / 'batch-000' / 'inventory'
    assert sorted(path.name for path in inventory.glob('*.json')) == ['gw0.json', 'gw1.json']
    # Six inventories for a two-worker batch, or a receipt that drops the
    # policy, are not the declared schedule.
    for worker in range(2, 6):
        (inventory / f'gw{worker}.json').write_bytes((inventory / 'gw0.json').read_bytes())
    assert join(data)['status'] == 'FAIL'
    for worker in range(2, 6):
        (inventory / f'gw{worker}.json').unlink()
    assert join(data)['status'] == 'PASS'
    mutate(directory / 'receipt.json', lambda row: row.update(compile_worker_batches={'workers': 6, 'files': []}))
    assert join(data)['status'] == 'FAIL'


def test_shared_serial_aggregate_replays_exact_controller_policy(tmp_path, monkeypatch):
    # Modeled artifact evidence exercises the complete aggregate, independently
    # of the host-only real synthetic pytest controller witness.
    data = model(tmp_path, monkeypatch, shared_serial=True)
    result = join(data)
    assert result['status'] == 'PASS', result
    directory = data['directories'][('integration', 'linux-x86_64')]
    receipt_path = directory / 'receipt.json'
    receipt = coverage.read(receipt_path)
    assert {tuple(row['nodeid'] for row in batch['outcomes']) for batch in receipt['batches']} == {
        (node,) for node in runner.SHARED_SERIAL_INTEGRATION_NODES}
    assert all(batch['workers'] == 0 for batch in receipt['batches'])
    for batch in receipt['batches']:
        inventory = directory / batch['directory'] / 'inventory'
        assert sorted(p.name for p in inventory.glob('*.json')) == ['controller.json']
    batch = directory / 'batch-000'
    inventory = batch / 'inventory'
    controller = inventory / 'controller.json'
    original = controller.read_bytes()
    controller.unlink()
    assert any('exact worker inventories required' in e for e in join(data)['errors'])
    controller.write_bytes(original)
    (inventory / 'gw0.json').write_bytes(original)
    assert any('exact worker inventories required' in e for e in join(data)['errors'])
    (inventory / 'gw0.json').unlink()
    assert join(data)['status'] == 'PASS'
    old_receipt = receipt_path.read_bytes()
    mutate(receipt_path, lambda row: row['batches'][0].update(workers=1))
    assert join(data)['status'] == 'FAIL'
    receipt_path.write_bytes(old_receipt)
    live = batch / 'live.jsonl'
    saved = live.read_bytes()
    events(live, [json.loads(line) for line in saved.splitlines()][:-1])
    assert join(data)['status'] == 'FAIL'
    live.write_bytes(saved)
    assert join(data)['status'] == 'PASS'


def test_cpp_replay_uses_actual_campaign_reference_and_integration_policy(tmp_path, monkeypatch):
    data = model(tmp_path, monkeypatch, cpp_policy=True)
    result = join(data)
    assert result['status'] == 'PASS', result
    directories = data['directories']
    ordinary = coverage.read(directories[('ordinary', 'linux-x86_64')] / 'receipt.json')
    integration = coverage.read(directories[('integration', 'linux-x86_64')] / 'receipt.json')
    reference = coverage.read(directories[('reference', 'linux-x86_64')] / 'receipt.json')
    assert [batch['workers'] for batch in ordinary['batches']] == [4]
    assert [batch['workers'] for batch in integration['batches']] == [2]
    assert [batch['workers'] for batch in reference['batches']] == [2, 2]
    assert [sorted(row['nodeid'] for row in batch['outcomes']) for batch in reference['batches']] == [
        sorted(nodes) for _, _, _, nodes in runner.CPP_REFERENCE_EXACT_OWNERS]
    # The producer and aggregate must agree on the exact ordinary Linux
    # width. Never accept the old six-worker evidence, partial inventories,
    # or a larger process-tree budget to hide the documented pressure.
    ordinary_dir = directories[('ordinary', 'linux-x86_64')]
    ordinary_batch = ordinary_dir / 'batch-000'
    ordinary_inventory = ordinary_batch / 'inventory/gw3.json'
    original_inventory = ordinary_inventory.read_bytes()
    extra = ordinary_inventory.with_name('gw4.json')
    extra.write_bytes(original_inventory)
    assert any('exact worker inventories required' in e for e in join(data)['errors'])
    extra.unlink()
    ordinary_inventory.unlink()
    assert any('exact worker inventories required' in e for e in join(data)['errors'])
    ordinary_inventory.write_bytes(original_inventory)
    original_receipt = (ordinary_dir / 'receipt.json').read_bytes()
    mutate(ordinary_dir / 'receipt.json', lambda row: row['batches'][0].update(workers=6))
    assert any('campaign summary differs' in e for e in join(data)['errors'])
    (ordinary_dir / 'receipt.json').write_bytes(original_receipt)
    result_path = ordinary_batch / 'result.json'
    original_result = result_path.read_bytes()
    mutate(result_path, lambda row: row.update(max_tree_rss_bytes=2 * runner.RSS))
    assert any('incomplete/resource/cleanup guard' in e for e in join(data)['errors'])
    result_path.write_bytes(original_result)
    assert join(data)['status'] == 'PASS'
    # Neither an extra inventory in a narrow reference batch nor an absent
    # inventory in an integration-only compile batch may become a PASS.
    reference_inventory = directories[('reference', 'linux-x86_64')] / 'batch-000/inventory/gw2.json'
    reference_inventory.write_bytes(reference_inventory.with_name('gw0.json').read_bytes())
    assert any('exact worker inventories required' in e for e in join(data)['errors'])
    reference_inventory.unlink()
    assert join(data)['status'] == 'PASS'
    integration_inventory = directories[('integration', 'linux-x86_64')] / 'batch-000/inventory/gw1.json'
    integration_inventory.unlink()
    assert any('exact worker inventories required' in e for e in join(data)['errors'])


def test_cpp_darwin_ordinary_replay_preserves_exact_workers_and_obligations(tmp_path, monkeypatch):
    # Authored receipts exercise the actual aggregate owner/replay rules;
    # their successful status is NOT a Darwin compiler execution receipt.
    data = model(tmp_path, monkeypatch, cpp_policy=True, cpp_darwin=True)
    result = join(data)
    assert result['status'] == 'PASS', result
    directory = data['directories'][('ordinary', 'macos-arm64')]
    receipt_path = directory / 'receipt.json'
    receipt = coverage.read(receipt_path)
    assert [batch['workers'] for batch in receipt['batches']] == [4, 2]
    expected = [
        'tests/cpp/test_cpp_algorithm_copy.py::test_darwin',
        'tests/cpp/test_cpp_class_template_enums.py::test_darwin',
    ]
    assert [row['nodeid'] for batch in receipt['batches'] for row in batch['outcomes']] == expected
    observed = [row for row in result['obligations'] if row['platform'] == 'macos-arm64']
    assert sorted(row['nodeid'] for row in observed) == expected
    assert all(row['status'] == 'PASS' for row in observed)
    batch = directory / 'batch-000'
    inventory = batch / 'inventory/gw3.json'
    original = inventory.read_bytes()
    extra = inventory.with_name('gw4.json')
    extra.write_bytes(original)
    assert any('exact worker inventories required' in e for e in join(data)['errors'])
    extra.unlink()
    inventory.unlink()
    assert any('exact worker inventories required' in e for e in join(data)['errors'])
    inventory.write_bytes(original)

    original_receipt = receipt_path.read_bytes()
    mutate(receipt_path, lambda row: row['batches'][0].update(workers=6))
    assert any('campaign summary differs' in e for e in join(data)['errors'])
    receipt_path.write_bytes(original_receipt)

    plan_path = directory / 'batch-plan.json'
    original_plan = plan_path.read_bytes()
    put(plan_path, [[], [expected[1]]])
    assert any('batch plan differs' in e for e in join(data)['errors'])
    plan_path.write_bytes(original_plan)

    result_path = batch / 'result.json'
    original_result = result_path.read_bytes()
    mutate(result_path, lambda row: row.update(max_tree_rss_bytes=2 * runner.RSS))
    assert any('incomplete/resource/cleanup guard' in e for e in join(data)['errors'])
    result_path.write_bytes(original_result)
    assert join(data)['status'] == 'PASS'


def test_consistent_owner_deselection_remains_unresolved(tmp_path, monkeypatch):
    for lane in ('reference', 'ordinary'):
        directory = tmp_path / lane
        directory.mkdir()
        data = model(directory, monkeypatch, owner_deselected=True, owned_lane=lane)
        result = join(data)
        assert result['status'] == 'FAIL'
        assert any('INCOMPLETE_UNRUN' in error for error in result['errors'])
        assert any(row.get('platform') == 'macos-arm64' for row in result['unresolved'])


    directory = tmp_path / 'go-source'
    directory.mkdir()
    data = model(directory, monkeypatch, owner_deselected=True, go_source=True)
    result = join(data)
    assert result['status'] == 'FAIL'
    assert any('INCOMPLETE_UNRUN' in error for error in result['errors'])
    receipt = json.loads((data['directories'][('ordinary', 'macos-arm64')] / 'receipt.json').read_text())
    assert receipt['status'] == 'INCOMPLETE_UNRUN' and len(receipt['unrun']) == 6


@pytest.mark.parametrize('fault', ['missing-owner', 'duplicate', 'unknown', 'sha', 'run_id', 'run_attempt',
    'host', 'static-function', 'static-groups', 'manifest-missing', 'manifest-wrong', 'stale-override', 'inventory', 'batch-plan', 'source',
    'tool', 'tool-binding', 'tool-unavailable', 'version-text', 'version-hash', 'version-bytes', 'version-encoding',
    'live-host', 'no-finish', 'guard-missing', 'timeout', 'rss', 'cleanup', 'phase', 'skip', 'xfail', 'xpass', 'subtest',
    'fake-pass', 'forged-summary', 'wheel-only', 'native-missing', 'native-unexpected', 'plan-omit-owner', 'plan-omit-lane'])
def test_incomplete_or_forged_models_never_green(tmp_path, monkeypatch, fault):
    data = model(tmp_path, monkeypatch)
    directory = data['directories'][('reference', 'macos-arm64')]
    batch = directory / 'batch-000'
    if fault in {'missing-owner', 'wheel-only'}:
        directory.rename(data['artifacts'] / 'wheel-PASS')
    elif fault in {'duplicate', 'unknown'}:
        import shutil
        shutil.copytree(directory, data['artifacts'] / ('coverage-' + fault))
    elif fault in {'sha', 'run_id', 'run_attempt'}:
        mutate(directory / 'receipt.json', lambda row: row['coverage']['context'].update({fault: '9' * 40 if fault == 'sha' else '99'}))
    elif fault == 'host':
        mutate(directory / 'receipt.json', lambda row: row['coverage'].update(host=coverage.HOSTS['linux-x86_64']))
    elif fault in {'static-function', 'static-groups'}:
        # Keep every local frozen/execution copy consistent. The full Linux
        # authority must still reject a changed nondefault static inventory.
        for path in [directory / 'raw-inventory.json', *directory.glob('*/inventory/*.json')]:
            def change(value):
                for row in value['rows']:
                    if row['function'] == 'test_reference':
                        row.update(function='test_changed') if fault == 'static-function' else row.update(groups=['changed'])
            mutate(path, change)
    elif fault == 'manifest-missing':
        (directory / 'ownership-manifest.json').unlink()
    elif fault == 'manifest-wrong':
        mutate(directory / 'receipt.json', lambda row: row['coverage'].update(manifest_sha256='0' * 64))
    elif fault == 'stale-override':
        mutate(data['root'] / owners.MANIFEST, lambda row: row['overrides'][0].update(nodeid='tests/go/test_model.py::test_absent'))
    elif fault == 'inventory':
        mutate(directory / 'raw-inventory.json', lambda row: row['rows'].pop())
    elif fault == 'batch-plan':
        put(directory / 'batch-plan.json', [])
    elif fault == 'source':
        mutate(directory / 'source-after.json', lambda row: row['files'].update({'test.py': 'c' * 64}))
    elif fault == 'tool':
        mutate(directory / 'tools-after.json', lambda row: row.update(verified=[{'tool': 'fake'}]))
    elif fault == 'tool-binding':
        mutate(directory / 'required-tools-after.json', lambda row: row['bindings'][0].update(sha256='e' * 64))
    elif fault == 'tool-unavailable':
        mutate(directory / 'tools-setup-receipt.json', lambda row: row['clang'].update(status='UNRUN_PREREQUISITE'))
    elif fault.startswith('version-'):
        change = {'version-text': {'stdout': 'different clang'},
                  'version-hash': {'stdout_sha256': 'e' * 64},
                  'version-bytes': {'stdout_base64': base64.b64encode(b'different clang').decode('ascii')},
                  'version-encoding': {'stdout_base64': 'invalid!'}}[fault]
        mutate(directory / 'tools-setup-receipt.json', lambda row: row['clang']['version_observation'].update(change))
    elif fault in {'live-host', 'no-finish'}:
        reports = [json.loads(line) for line in (batch / 'live.jsonl').read_text().splitlines()]
        if fault == 'live-host':
            reports[0].update(platform='linux', machine='x86_64')
        else:
            reports.pop()
        events(batch / 'live.jsonl', reports)
    elif fault == 'guard-missing':
        (batch / 'result.json').unlink()
    elif fault in {'timeout', 'rss', 'cleanup'}:
        change = {'timeout': {'timeout_s': 601}, 'rss': {'peak_tree_rss_bytes': runner.RSS + 1},
                  'cleanup': {'post_exit_cleanup_pids': [99]}}[fault]
        mutate(batch / 'result.json', lambda row: row.update(change))
    elif fault in {'phase', 'skip', 'xfail', 'xpass', 'subtest'}:
        reports = [json.loads(line) for line in (batch / 'live.jsonl').read_text().splitlines()]
        if fault == 'phase':
            reports.pop(-2)
        elif fault == 'skip':
            reports[2]['outcome'] = 'skipped'
        elif fault in {'xfail', 'xpass'}:
            reports[2].update(wasxfail='expected', outcome='skipped' if fault == 'xfail' else 'passed')
        else:
            reports.insert(-1, dict(event='subtest', nodeid=reports[2]['nodeid'], when='call', outcome='failed',
                subtest_index=1, report_type='_pytest.subtests.SubtestReport', subtest_context={'kwargs': {}, 'msg': None}))
        events(batch / 'live.jsonl', reports)
    elif fault == 'fake-pass':
        mutate(directory / 'receipt.json', lambda row: row.update(status='PASS', batches=[]))
    elif fault == 'forged-summary':
        mutate(batch / 'outcomes.json', lambda row: row['outcomes'][0].update(status='FORGED'))
    elif fault == 'native-missing':
        monkeypatch.setattr(coverage, 'requires_native_inputs', lambda domain, lane, platform=None: lane == 'integration')
        mutate(data['plan'], lambda row: row.update(matrix_independent={'include': [x for x in row['matrix']['include'] if x['lane'] != 'integration']},
            matrix_native={'include': [{'domain': 'go', 'lane': 'integration'}]}, source_native=True))
    elif fault == 'native-unexpected':
        put(directory / 'native-inputs-before.json', {'status': 'PASS'})
    elif fault == 'plan-omit-owner':
        mutate(data['plan'], lambda row: row.update(matrix_platform={'include': []}, source_platform=False))
    else:
        mutate(data['plan'], lambda row: row['matrix']['include'].pop())
    result = join(data)
    assert result['status'] == 'FAIL', (fault, result)
    assert result['errors'] or result['unresolved']


def test_darwin_native_evidence_requires_explicit_platform_and_exact_lease(tmp_path):
    current = dict(repository='example/pcc', sha='a' * 40, run_id='17', run_attempt='2')
    state = dict(platform='macos-arm64', lease=dict(current, run_id=17, run_attempt=2,
                 workflow='.github/workflows/pcc1-package-parity.yml'),
                 owner='same_workflow_stage1_producer', source=dict(commit=current['sha'],
                 clean_commit=True, source_sha256='f' * 64), manifest_sha256='e' * 64,
                 bundle='/model/bundle', compiler='/model/pcc1',runtime='/model/runtime')
    receipt = {'native_inputs': state}
    for phase in ('before','after'):
        put(tmp_path / ('native-inputs-' + phase + '.json'), state)
    coverage.native_evidence(tmp_path, receipt, 'shared','integration','macos-arm64',current)
    state['platform'] = 'linux-x86_64'
    for phase in ('before','after'):
        put(tmp_path / ('native-inputs-' + phase + '.json'), state)
    with pytest.raises(ValueError, match='platform differs'):
        coverage.native_evidence(tmp_path, receipt, 'shared','integration','macos-arm64',current)


def test_missing_plan_and_artifacts_returns_diagnostic(tmp_path):
    result = coverage.reconcile(tmp_path / 'missing.json', tmp_path / 'absent', environ={})
    assert result['status'] == 'FAIL' and result['errors']


@pytest.mark.parametrize("fault", [
    "none", "missing-owner-with-dedicated-green", "stale-source", "stale-provider", "stale-sha",
    "stale-run", "stale-attempt", "wrong-host", "missing-call", "owner-deselected",
])
def test_exact_handoff_source_transfer_requires_same_run_mac_execution(tmp_path, monkeypatch, fault):
    from tests.test_ci_validation_owners import HANDOFF_NODE, HANDOFF_MODULE

    data = model(tmp_path, monkeypatch, shared_handoff=True,
                 owner_deselected=fault == "owner-deselected")
    linux = data["directories"][("ordinary", "linux-x86_64")]
    mac = data["directories"][("ordinary", "macos-arm64")]
    receipt = json.loads((linux / "receipt.json").read_text())
    assert receipt["status"] == "PLATFORM_COVERAGE_PENDING"
    assert receipt["transfers"] == [dict(domain="shared", lane="ordinary",
        nodeid=HANDOFF_NODE, platform="macos-arm64", tools=[], status="TRANSFER_PENDING")]
    linux_raw = json.loads((linux / "raw-inventory.json").read_text())["rows"]
    assert not next(row for row in linux_raw if row["nodeid"] == HANDOFF_NODE)["selected_by_repository"]
    if fault == "missing-owner-with-dedicated-green":
        # A different dedicated gate's receipt is not a source campaign
        # producer, even if it describes the exact node and says PASS.
        mac.rename(data["artifacts"] / "another-receipts")
        put(data["artifacts"] / "another-receipts/qualification.json",
            dict(status="PASS", source_commit="a" * 40,
                 gates={"indexed-handoff-closure": dict(status="PASS", executed_nodes=[HANDOFF_NODE])}))
    elif fault in ("stale-source", "stale-provider"):
        changed = HANDOFF_MODULE if fault == "stale-source" else "pcc/frontends/python/pipeline_indexed_handoff.py"
        mutate(mac / "source-after.json", lambda row: row["files"].update({changed: "0" * 64}))
    elif fault in ("stale-sha", "stale-run", "stale-attempt"):
        key, value = {"stale-sha": ("sha", "9" * 40), "stale-run": ("run_id", "99"),
                      "stale-attempt": ("run_attempt", "99")}[fault]
        mutate(mac / "receipt.json", lambda row: row["coverage"]["context"].update({key: value}))
    elif fault == "wrong-host":
        mutate(mac / "receipt.json", lambda row: row["coverage"].update(host=coverage.HOSTS["linux-x86_64"]))
    elif fault == "missing-call":
        live = mac / "batch-000/live.jsonl"
        rows = [json.loads(line) for line in live.read_text().splitlines()]
        events(live, [row for row in rows if not (row.get("nodeid") == HANDOFF_NODE and row.get("when") == "call")])
    result = join(data)
    if fault == "none":
        assert result["status"] == "PASS", result
        owned = [row for row in result["obligations"] if row["nodeid"] == HANDOFF_NODE]
        assert len(owned) == 1 and owned[0]["platform"] == "macos-arm64"
        assert owned[0]["evidence"]["full_phase"] and owned[0]["artifact"].startswith("coverage-shared-ordinary-macos-arm64-")
    else:
        assert result["status"] == "FAIL", (fault, result)
        assert any(row.get("platform") == "macos-arm64" for row in result["unresolved"])
