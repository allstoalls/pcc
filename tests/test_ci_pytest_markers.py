"""Unified CI contracts; miniature pytest bodies are real, not native PCC proof."""

from contextlib import nullcontext
from copy import deepcopy
import base64
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import textwrap

import pytest

from scripts import ci_pytest_markers as gate


def _workflow_job(workflow, name):
    bodies = re.findall(r'(?ms)^  ' + re.escape(name)
                        + r':\n(.*?)(?=^  [A-Za-z0-9_-]+:|\Z)', workflow)
    assert len(bodies) == 1, name
    return bodies[0]


def _workflow_step(job, name):
    # Stop at the next step (named or unnamed), not at some later gate.
    bodies = re.findall(r'(?ms)^      - name: ' + re.escape(name)
                        + r'\n(.*?)(?=^      - |\Z)', job)
    assert len(bodies) == 1, name
    return bodies[0]


def _stage1_handoff_contract(job, *, mac):
    platform = 'macos-arm64' if mac else '${{ matrix.platform }}'
    source = ("steps.mac_stage1.outcome == 'success'" if mac else
              "steps.platform_qualification.outcome == 'success' && steps.platform_runtime.outputs.ready == 'true'")
    legacy = "needs.validation-plan.outputs.legacy == 'true' && "
    selection = ("(inputs.full_chain || inputs.pytest_selection != 'not integration')" if mac else
                 "!inputs.full_chain && inputs.pytest_selection != 'not integration'")
    revision = '-${{ github.sha }}-${{ github.run_attempt }}'

    def step(name, condition, *, identity=None):
        body = _workflow_step(job, name)
        # Exactly one top-level condition at the owning step. A different
        # platform restriction (not just a Linux equality), a failure-only
        # branch or an unrelated companion's outcome must not gate it.
        assert re.findall(r'^        if: (.+)$', body, re.M) == ["${{ !cancelled() && " + condition + " }}"], name
        if identity is not None:
            assert re.findall(r'^        id: (.+)$', body, re.M) == [identity], name
        return body

    def field(body, key, value, indent=8):
        assert re.findall('^' + ' ' * indent + key + r': (.+)$', body, re.M) == [value], key

    export = step('Export the admitted native Stage1 identity', source, identity='stage1_export')
    field(export, 'run', 'uv run --frozen --no-sync python scripts/ci_stage1_artifact_export.py --platform ' + platform)
    if not mac:
        field(export, 'PCC_RUNTIME_ARCHIVE', '${{ steps.platform_runtime.outputs.archive }}', 10)
        field(export, 'PCC_STAGE1_EXPORT_SOURCE_SHA256', '${{ steps.platform_runtime.outputs.source_sha256 }}', 10)
    bundle = step('Preserve the existing native Stage1 bundle',
                  "steps.stage1_export.outcome == 'success'", identity='stage1_bundle')
    owner = step('Stage2 to Stage3 / single collector bootstrap owner',
                 legacy + "steps.stage1_export.outcome == 'success' && " + selection, identity='bootstrap_owner')
    field(owner, 'run', 'uv run --frozen --no-sync python scripts/ci_pytest_markers.py --marker integration '
          '--partition bootstrap --in-place --platform ' + platform + ' --bundle build/stage1-native-export '
          '--out build/bootstrap-owner')
    report = step('Preserve platform-local bootstrap owner and consumed budget', legacy
                  + "(steps.bootstrap_owner.outcome == 'success' || steps.bootstrap_owner.outcome == 'failure')")
    for item, prefix in ((bundle, 'stage1-native-'), (report, 'bootstrap-owner-')):
        field(item, 'uses', 'actions/upload-artifact@v6')
        field(item, 'name', prefix + platform + revision, 10)
        field(item, 'if-no-files-found', 'error', 10)
    assert ('          path: |\n            build/stage1-native-export/stage1-native.tar.gz\n'
            '            build/stage1-native-export/manifest.json\n') in bundle
    field(report, 'path', 'build/bootstrap-owner', 10)
    assert job.index(export) < job.index(bundle) < job.index(owner) < job.index(report)

    if not mac:
        java = step('Produce the separately bound Java GC0 ABI object',
                    "matrix.platform == 'linux-x86_64' && steps.stage1_bundle.outcome == 'success' && "
                    "(contains(fromJSON(needs.validation-plan.outputs.matrix_native).include.*.domain, 'shared') || "
                    "(needs.validation-plan.outputs.legacy == 'true' && inputs.pytest_selection != 'not integration' && !inputs.full_chain))",
                    identity='java_managed_product')
        java_upload = step('Preserve the optional Java GC0 object and its binding',
                           "steps.java_managed_product.outcome == 'success'")
        field(java_upload, 'name', 'java-managed-gc0-linux-x86_64' + revision, 10)
        assert job.index(bundle) < job.index(java) < job.index(java_upload) < job.index(owner)


def _frozen_baseline_checkout_contract():
    workflow = (gate.ROOT / '.github/workflows/pcc1-package-parity.yml').read_text()
    job = _workflow_job(workflow, 'pytest-markers')
    frozen = job.split('      # Immutable comparison source, never an executable baseline compiler.\n', 1)[1]
    guard, following = frozen.split('      - uses: actions/checkout@v5\n', 1)
    assert guard.startswith('      - name: Refuse inherited Git runtime configuration before frozen checkout\n')
    assert '        shell: bash\n' in guard
    script = textwrap.dedent(guard.split('        run: |\n', 1)[1])
    checkout = '      - uses: actions/checkout@v5\n' + following.split('\n      - ', 1)[0]
    pairs = re.findall(r'^          (GIT_CONFIG_[A-Z_0-9]+): "([^"\n]*)"$', checkout, re.M)
    assert len(pairs) == 5 and len(dict(pairs)) == 5
    return script, dict(pairs), checkout


def _isolated_checkout_environment(tmp_path, autocrlf='true'):
    # Only fixture children see these files; never read/write the user's Git config.
    env = {name: value for name, value in os.environ.items() if not name.startswith('GIT_')}
    home = tmp_path / 'home'
    home.mkdir()
    global_config = home / 'global.gitconfig'
    system_config = home / 'system.gitconfig'
    global_config.write_text(
        '[core]\n\tautocrlf = ' + autocrlf + '\n\teol = crlf\n'
        '[fixture]\n\tglobal = preserved-global\n', encoding='utf-8')
    system_config.write_text('[fixture]\n\tsystem = preserved-system\n', encoding='utf-8')
    env.update(HOME=str(home), USERPROFILE=str(home), XDG_CONFIG_HOME=str(home / 'xdg'),
               GIT_CONFIG_GLOBAL=str(global_config), GIT_CONFIG_SYSTEM=str(system_config))
    return env, (global_config, system_config)


def _fixture_git(directory, env, *args):
    return subprocess.run(['git', '-C', str(directory), *args], env=env,
                          capture_output=True, check=True, timeout=30).stdout


@pytest.mark.parametrize('autocrlf', ['true', 'false'])
def test_frozen_baseline_checkout_preserves_exact_bytes_with_runner_conversion(tmp_path, autocrlf):
    """Real Git checkouts, not a mocked digest or a native compiler diagnostic."""
    assert shutil.which('git') and shutil.which('bash'), 'Git and Bash are required by the workflow'
    script, overrides, _ = _frozen_baseline_checkout_contract()
    fixture = gate.ROOT / 'tests/fixtures/ci_pytest_markers/integer_fold_contract.85b0.b64'
    original = base64.b64decode(b''.join(fixture.read_bytes().split()), validate=True)
    assert len(original) == 6576
    assert hashlib.sha256(original).hexdigest() == gate.FROZEN_SHA256
    assert b'\r' not in original and original.count(b'\n') == 217
    env, config_files = _isolated_checkout_environment(tmp_path, autocrlf)
    config_bytes = {path: path.read_bytes() for path in config_files}
    seed = tmp_path / 'seed'
    seed.mkdir()
    _fixture_git(seed, env, 'init', '--quiet')
    frozen = seed / gate.FROZEN_SOURCE
    frozen.parent.mkdir(parents=True)
    frozen.write_bytes(original)
    _fixture_git(seed, env, '-c', 'core.autocrlf=false', 'add', '--', gate.FROZEN_SOURCE)
    _fixture_git(seed, env, '-c', 'user.name=Fixture', '-c', 'user.email=fixture@example.invalid',
                 'commit', '--quiet', '-m', 'Frozen byte fixture')
    head = _fixture_git(seed, env, 'rev-parse', 'HEAD').strip()
    assert _fixture_git(seed, env, 'show', 'HEAD:' + gate.FROZEN_SOURCE) == original
    guard = subprocess.run(['bash', '-c', script], cwd=tmp_path, env=env,
                           capture_output=True, text=True, timeout=10)
    assert guard.returncode == 0 and not guard.stdout and not guard.stderr
    for label, checkout_env in [('ordinary', env), ('guarded', dict(env, **overrides))]:
        checkout = tmp_path / label
        # Local filesystem source only; no network, force/reset, or user checkout.
        _fixture_git(tmp_path, env, 'clone', '--quiet', '--no-checkout', str(seed), str(checkout))
        local_config = checkout / '.git/config'
        before_local = local_config.read_bytes()
        _fixture_git(checkout, checkout_env, 'checkout', '--quiet', '--detach', head.decode('ascii'))
        actual = (checkout / gate.FROZEN_SOURCE).read_bytes()
        if label == 'ordinary' and autocrlf == 'true':
            assert actual == original.replace(b'\n', b'\r\n')
            assert gate.digest(checkout / gate.FROZEN_SOURCE) != gate.FROZEN_SHA256
        else:
            assert actual == original
            assert gate.digest(checkout / gate.FROZEN_SOURCE) == gate.FROZEN_SHA256
        assert _fixture_git(checkout, checkout_env, 'rev-parse', 'HEAD').strip() == head
        assert _fixture_git(checkout, checkout_env, 'config', '--get', 'fixture.global').strip() == b'preserved-global'
        assert _fixture_git(checkout, checkout_env, 'config', '--get', 'fixture.system').strip() == b'preserved-system'
        assert _fixture_git(checkout, env, 'config', '--get', 'core.autocrlf').strip() == autocrlf.encode('ascii')
        assert local_config.read_bytes() == before_local
        assert all(path.read_bytes() == data for path, data in config_bytes.items())


@pytest.mark.parametrize(('name', 'value'), [
    ('GIT_CONFIG_COUNT', ''),
    ('GIT_CONFIG_COUNT', '0'),
    ('GIT_CONFIG_COUNT', '1'),
    ('GIT_CONFIG_KEY_0', 'fixture.runtime'),
    ('GIT_CONFIG_VALUE_17', 'SENTINEL_RUNTIME_SECRET'),
    ('GIT_CONFIG_KEY_malformed', 'SENTINEL_RUNTIME_SECRET'),
    ('GIT_CONFIG_VALUE_malformed', 'SENTINEL_RUNTIME_SECRET'),
    ('GIT_CONFIG_PARAMETERS', "'fixture.runtime'='SENTINEL_RUNTIME_SECRET'"),
], ids=['empty-count', 'zero-count', 'nonzero-count', 'orphan-key', 'orphan-value',
        'malformed-key', 'malformed-value', 'legacy-parameters'])
def test_frozen_baseline_guard_refuses_inherited_runtime_config_without_values(tmp_path, name, value):
    assert shutil.which('bash'), 'Bash is required by the workflow'
    script, _, _ = _frozen_baseline_checkout_contract()
    env, config_files = _isolated_checkout_environment(tmp_path)
    config_bytes = {path: path.read_bytes() for path in config_files}
    env[name] = value
    result = subprocess.run(['bash', '-c', script], cwd=tmp_path, env=env,
                            capture_output=True, text=True, timeout=10)
    assert result.returncode == 1
    assert result.stdout == ('::error::Inherited Git runtime configuration is present; '
                             'refusing frozen-source checkout override.\n')
    assert result.stderr == ''
    assert name not in result.stdout and 'SENTINEL_RUNTIME_SECRET' not in result.stdout
    assert all(path.read_bytes() == data for path, data in config_bytes.items())


def test_inventory_streaming_preserves_canonical_bytes_and_atomic_failure(tmp_path, monkeypatch):
    # The complete inventory writer must use the original canonical bytes and
    # never expose partial output if serialization fails.
    stream_dir = tmp_path / "stream"
    expected_path = stream_dir / "old.json"
    actual_path = stream_dir / "new.json"
    payload = {"marker": "not integration", "expected": ["a@group", "λ", "\n"],
               "selected": ["λ", "a@group"], "gated_out": ["\n"], "unexpected": []}
    gate.save(expected_path, payload)
    expected_bytes = expected_path.read_bytes()
    gate._save_inventory(actual_path, payload)
    assert actual_path.read_bytes() == expected_bytes
    # Preserve successful replacement and both existing/absent failure cases.
    second = dict(payload, selected=[])
    gate.save(expected_path, second)
    gate._save_inventory(actual_path, second)
    assert actual_path.read_bytes() == expected_path.read_bytes()
    complete = actual_path.read_bytes()
    missing = stream_dir / "missing.json"

    def broken_dump(value, stream, **kwargs):
        assert kwargs == {"indent": 2, "sort_keys": True}
        stream.write('{"partial":')
        raise OSError("inventory write interrupted")

    with monkeypatch.context() as patch:
        patch.setattr(gate.json, "dump", broken_dump)
        for target in (actual_path, missing):
            with pytest.raises(OSError, match="inventory write interrupted"):
                gate._save_inventory(target, payload)
    assert actual_path.read_bytes() == complete and not missing.exists()
    assert set(stream_dir.iterdir()) == {expected_path, actual_path}


@pytest.mark.parametrize("worker", ("../outside", "/absolute", "gw0/../gw1", "", None, "controller"))
def test_marker_go_reference_cache_rejects_invalid_worker_id(tmp_path, worker):
    with pytest.raises(ValueError, match="invalid marker worker ID"):
        gate._marker_go_reference_cache(tmp_path, worker)
    assert not (tmp_path / "go-reference-cache").exists()


def test_marker_go_reference_cache_is_fresh_absolute_and_worker_local(tmp_path, monkeypatch):
    first = gate._marker_go_reference_cache(tmp_path, "gw0")
    second = gate._marker_go_reference_cache(tmp_path, "gw1")
    assert first == tmp_path / "go-reference-cache/gw0"
    assert second == tmp_path / "go-reference-cache/gw1"
    assert first.is_absolute() and second.is_absolute()
    assert not (tmp_path / "go-reference-cache").exists()
    from tests.go.reference_build_cache import reference_build_slot
    with reference_build_slot(str(first)):
        assert first.is_dir() and (first / ".pcc-reference-build.lock").is_file()
        assert not second.exists()
    with reference_build_slot(str(first)):
        assert first.is_dir()  # Repeated oracle work by the same owner is valid.
    with pytest.raises(FileExistsError):
        gate._marker_go_reference_cache(tmp_path, "gw0")
    with reference_build_slot(str(second)):
        assert second.is_dir() and (second / ".pcc-reference-build.lock").is_file()
    invalid = tmp_path / "invalid"
    invalid.mkdir()
    (invalid / "go-reference-cache").write_text("not a directory")
    with pytest.raises(ValueError, match="invalid Go reference cache root"):
        gate._marker_go_reference_cache(invalid, "gw0")
    if os.name != "nt":  # Symlink creation may require Windows runner privileges.
        base = invalid / "go-reference-cache"
        base.unlink()
        base.symlink_to(invalid / "missing", target_is_directory=True)
        with pytest.raises(ValueError, match="invalid Go reference cache root"):
            gate._marker_go_reference_cache(invalid, "gw0")
        base.unlink()
        base.mkdir()
        (base / "gw0").symlink_to(invalid / "missing", target_is_directory=True)
        with pytest.raises(FileExistsError):
            gate._marker_go_reference_cache(invalid, "gw0")
    monkeypatch.chdir(tmp_path)
    with pytest.raises(ValueError, match="absolute marker report directory"):
        gate._marker_go_reference_cache(".", "gw2")


@pytest.mark.xdist_group(name="ci_marker_pytest_fixtures")
def test_complete_marker_entry_real_six_worker_execution(tmp_path, monkeypatch):
    # Real pytest processes: default six workers, actual test bodies, and both
    # explicit markers. Never invoke a PCC compiler, runtime builder or probe.
    corpus = tmp_path / "corpus"
    (corpus / "tests").mkdir(parents=True)
    (corpus / "pyproject.toml").write_text(
        '[tool.pytest.ini_options]\naddopts = "-n 6 --dist=loadgroup -m \'not integration\'"\n'
        'markers = ["integration: native group"]\n')
    (corpus / "conftest.py").write_text(
        'import os\nfrom pathlib import Path\n'
        'from tests.go.reference_build_cache import reference_build_slot\n'
        'def pytest_collection_modifyitems(config, items):\n'
        '    worker = config.workerinput["workerid"]\n'
        '    report = Path(os.environ["PCC_MARKER_REPORT_DIR"])\n'
        '    cache = Path(os.environ["PCC_GO_REFERENCE_CACHE"])\n'
        '    assert cache == report / "go-reference-cache" / worker\n'
        '    assert cache.is_absolute() and not cache.exists()\n'
        '    with reference_build_slot(str(cache)):\n'
        '        assert cache.is_dir() and (cache / ".pcc-reference-build.lock").is_file()\n'
        '    (report / ("go-cache-" + worker)).write_text(str(cache))\n'
        '    dropped = [item for item in items if item.name == "test_unavailable"]\n'
        '    if dropped:\n'
        '        config.hook.pytest_deselected(items=dropped)\n'
        '        items[:] = [item for item in items if item not in dropped]\n')
    (corpus / "tests/test_selection.py").write_text(
        'from pathlib import Path\nimport pytest\n'
        '@pytest.mark.xdist_group("host_group")\n'
        'def test_host(): Path("host-ran").write_text("actual body")\n'
        'def test_unavailable(): raise AssertionError("gate did not deselect")\n'
        '@pytest.mark.integration\n'
        '@pytest.mark.xdist_group("native_group")\n'
        'def test_native_marker(): Path("integration-ran").write_text("actual body")\n'
        '@pytest.mark.integration\n@pytest.mark.skip(reason="hardware fixture control")\n'
        'def test_skipped(): raise AssertionError("skip control")\n')
    for marker, sentinel, count in (("not integration", "host-ran", 1), ("integration", "integration-ran", 2)):
        out = corpus / marker.replace(" ", "-")
        out.mkdir()
        workers = gate.worker_count("linux-x86_64", marker=marker)
        command = gate.execution_command(out, marker, platform_id="linux-x86_64")
        watchdog = gate.watchdog_command(out, marker, "linux-x86_64")
        assert watchdog[watchdog.index("--") + 1:] == command
        assert "--no-performance-lock" in watchdog and "--performance-lock" not in watchdog
        assert watchdog[watchdog.index("--max-tree-rss-bytes") + 1] == "17179869184"
        assert watchdog[watchdog.index("--timeout") + 1] == str(gate.TIMEOUTS[marker])
        assert command[-3:] == ["-m", marker, "tests"]
        assert not any(option in command for option in ("-n0", "-o", "--collect-only", "--noconftest", "-k", "--ignore"))
        if marker == "not integration":
            assert command[command.index("-n") + 1] == str(workers) == "2"
        else:
            assert "-n" not in command and workers == 6
        env = dict(os.environ, PYTHONPATH=str(gate.ROOT), PCC_MARKER_REPORT_DIR=str(out))
        env.pop("PYTEST_ADDOPTS", None)
        inherited = tmp_path / "external-go-cache"
        env["PCC_GO_REFERENCE_CACHE"] = str(inherited)
        result = subprocess.run(command, cwd=corpus, env=env, capture_output=True, text=True, timeout=60)
        assert result.returncode == 0, result.stdout + result.stderr
        assert f"created: {workers}/{workers} workers" in result.stdout
        assert "LoadGroupScheduling" in result.stdout
        expected = {out / "go-reference-cache" / f"gw{i}" for i in range(workers)}
        assert {Path(path.read_text()) for path in out.glob("go-cache-gw*")} == expected
        assert set((out / "go-reference-cache").iterdir()) == expected
        assert not inherited.exists()
        assert (corpus / sentinel).read_text() == "actual body"
        summary = gate.summarize(out, marker, workers=workers)
        rows = json.loads((out / "inventory-gw0.json").read_text())
        assert any("@" in name for name in rows["selected"]), "exercise actual loadgroup nodeid rewriting"
        assert not rows["unexpected"]
        assert summary["status"] == "PASS_WITH_GAPS" and summary["selected_count"] == count
        assert bool(summary["gated_out"]) == (marker == "not integration")
        assert bool(summary["skipped_or_xfailed"]) == (marker == "integration")
        if marker == "not integration":
            assert not (corpus / "integration-ran").exists()
        inventory = out / "inventory-gw0.json"
        old = inventory.read_text()
        assert old == json.dumps(rows, indent=2, sort_keys=True) + "\n"
        inventory.write_text("{}")
        with pytest.raises(ValueError, match="worker selection differs"):
            gate.summarize(out, marker, workers=workers)
        inventory.write_text(old)
        config = out / "configuration.json"
        config.write_text(json.dumps({"marker": marker, "workers": 0, "dist": "loadgroup"}))
        with pytest.raises(ValueError, match="marker/default scheduling"):
            gate.summarize(out, marker, workers=workers)


def test_unified_workflow_covers_both_groups_on_four_native_platforms(tmp_path, monkeypatch):
    workflow = (gate.ROOT / '.github/workflows/pcc1-package-parity.yml').read_text()
    assert not (gate.ROOT / '.github/workflows/pytest-markers.yml').exists()
    assert 'workflow_run:' not in workflow and 'pull_request_target:' not in workflow
    marker_fields = {
        'needs': '[ci-plan, other-platform-native-wheel, pcc1-package-parity, pytest-stage1-prerequisites]',
        'if': "${{ !cancelled() && needs.ci-plan.result == 'success' && !(needs.pytest-stage1-prerequisites.result == 'success' && needs.pytest-stage1-prerequisites.outputs.jobs == '[]') }}",
    }

    def marker_job(text):
        body = _workflow_job(text, 'pytest-markers')
        for field, value in marker_fields.items():
            assert re.findall(r'^    ' + field + r': (.+)$', body, re.M) == [value]
        return body

    job = marker_job(workflow)
    for field, value in marker_fields.items():
        line = '    ' + field + ': ' + value + '\n'
        misplaced = workflow.replace(line, '', 1).replace(
            '\n  pcc-compile-ab:\n', '\n  pcc-compile-ab:\n' + line, 1)
        with pytest.raises(AssertionError):
            marker_job(misplaced)
    assert 'run-id:' not in job and 'github-token:' not in job  # current run only
    assert 'ref: ${{ github.sha }}' in job and 'persist-credentials: false' in job
    guard, checkout_env, baseline_checkout = _frozen_baseline_checkout_contract()
    assert 'ref: ad326384e5950d5f6d2a7374d36b94097fc7cef7' in baseline_checkout
    assert 'path: build/pytest-marker-baseline' in baseline_checkout
    assert 'sparse-checkout: ' + gate.FROZEN_SOURCE in baseline_checkout
    assert 'sparse-checkout-cone-mode: false' in baseline_checkout
    assert 'persist-credentials: false' in baseline_checkout
    # Only the C program whose sources tests/ds4 pins by hash also keeps its bytes.
    before, other_checkout = workflow.replace(baseline_checkout, '').split('GIT_CONFIG_COUNT:')
    assert before.rsplit('\n      - ', 1)[1].startswith('uses: actions/checkout@v5\n')
    assert 'repository: antirez/ds4' in other_checkout.split('\n      - ', 1)[0]
    assert 'git config' not in guard
    assert checkout_env == {
        'GIT_CONFIG_COUNT': '2',
        'GIT_CONFIG_KEY_0': 'core.autocrlf',
        'GIT_CONFIG_VALUE_0': 'false',
        'GIT_CONFIG_KEY_1': 'core.eol',
        'GIT_CONFIG_VALUE_1': 'lf',
    }
    assert 'contents: read' in job and 'actions: read' in job
    assert "include: ${{ fromJSON(needs.pytest-stage1-prerequisites.result == 'success' && needs.pytest-stage1-prerequisites.outputs.jobs || needs.ci-plan.outputs.jobs) }}" in job
    assert 'runs-on: ${{ matrix.runner }}' in job
    # ``uv run pcc`` in a test needs the installed command, not the checkout's directory.
    assert '        run: uv sync --frozen --dev\n' in job and '--collect-only' not in job
    assert job.count('            build/pytest-markers/**/pcc1-routing.jsonl\n') == 1
    assert '--platform ${{ matrix.platform }}' in job
    assert 'stage1-native-${{ matrix.platform }}-${{ github.sha }}-${{ github.run_attempt }}' in job
    assert 'cancel-in-progress: false' in workflow and 'queue: max' in workflow
    assert gate.TIMEOUTS == {'not integration': 5400, 'integration': 3600}
    assert 'timeout-minutes: 150' in job
    assert gate.marker_timeout('integration', 'remainder') == 7200
    assert gate.marker_timeout('integration', 'bootstrap') == 9000
    assert gate.marker_timeout('integration', 'pressure') == 3600
    assert "--phase stage1${{ inputs.full_chain && ' --full-chain' || '' }}" in workflow
    assert 'PCC_BOOTSTRAP_STAGE_TIMEOUT: "7200"' in workflow
    assert 'timeout-minutes: 360' in workflow and 'timeout-minutes: 200' in workflow
    # Preserve existing independent Stage1/preflight graph, including invalid
    # manual configuration rejection before any existing heavy job can start.
    existing = workflow.split('\n  macos-pcc0-regressions:\n', 1)[1].split('\n  pytest-markers:\n', 1)[0]
    aggregate_needs = "[validation-plan, macos-pcc0-regressions-core, macos-pcc0-root-joins]"
    aggregate_predicate = "    if: ${{ always() && !cancelled() && needs.validation-plan.result == 'success' && needs.validation-plan.outputs.legacy == 'true' && (!inputs.full_chain || inputs.pytest_selection == 'not integration') }}"
    assert re.findall(r'^    needs: (.+)$', existing, re.M) == [aggregate_needs, *(['validation-plan'] * 8)]
    assert existing.count("if: ${{ needs.validation-plan.outputs.legacy == 'true' && (!inputs.full_chain || inputs.pytest_selection == 'not integration') }}") == 6
    expected_jobs = {
        'macos-pcc0-regressions', 'macos-pcc0-regressions-core', 'macos-pcc0-root-joins', 'macos-pcc0-float-doc-regressions',
        'macos-pcc0-indexed-split', 'worker-prior-preflight',
        'windows-rss-publication', 'other-platform-native-wheel', 'pcc1-package-parity',
    }
    original_jobs = expected_jobs | {
        'ci-plan', 'pytest-markers', 'pytest-coverage', 'validation-plan', 'source-validation',
        'shared-source-validation', 'numpy-source-frontier', 'orjson-source-frontier', 'cpp17',
        'source-platform-validation', 'source-platform-native-validation', 'source-platform-coverage',
    }
    report_jobs = {'numpy-private-config-frontier', 'pytest-stage1-prerequisites'}

    def assert_job_inventory(text):
        job_ids = re.findall(r'^  ([a-z][a-z0-9-]*):$', text.split('jobs:\n', 1)[1], re.M)
        ab_jobs = {'pcc-ab-qualification', 'pcc-compile-ab'}
        assert len(job_ids) == len(set(job_ids))
        assert set(job_ids) == original_jobs | ab_jobs | report_jobs
        aggregate = _workflow_job(text, 'macos-pcc0-regressions')
        assert re.findall(r'^    needs: (.+)$', aggregate, re.M) == [aggregate_needs]
        assert re.findall(r'^    if: (.+)$', aggregate, re.M) == [aggregate_predicate.removeprefix("    if: ")]
        assert "PCC_MACOS_CORE_RESULT: ${{ needs.macos-pcc0-regressions-core.result }}" in aggregate
        assert "PCC_MACOS_ROOT_JOINS_RESULT: ${{ needs.macos-pcc0-root-joins.result }}" in aggregate
        assert "--out-dir build/macos-regressions-aggregate --aggregate" in aggregate
        assert "continue-on-error" not in aggregate and "actions/download-artifact" not in aggregate
        dispatch = _workflow_job(text.split('\nconcurrency:\n', 1)[0], 'workflow_dispatch')
        options = re.findall(r'(?ms)^      performance_ab:\n(.*?)(?=^      [A-Za-z0-9_-]+:|\Z)', dispatch)
        assert len(options) == 1
        for field, value in (('type', 'boolean'), ('default', 'false')):
            assert re.findall(r'^        ' + field + r': (.+)$', options[0], re.M) == [value]
        predicates = {
            'pcc-ab-qualification': "${{ always() && !cancelled() && github.event_name == 'workflow_dispatch' && inputs.performance_ab }}",
            'pcc-compile-ab': "${{ !cancelled() && github.event_name == 'workflow_dispatch' && inputs.performance_ab && needs.pcc-ab-qualification.result == 'success' }}",
        }
        for name, predicate in predicates.items():
            body = _workflow_job(text, name)
            needs = re.findall(r'^    needs: \[([^\]\n]*)\]$', body, re.M)
            assert len(needs) == 1
            dependencies = needs[0].split(', ')
            required = original_jobs | ({'pcc-ab-qualification'} if name == 'pcc-compile-ab' else set())
            assert len(dependencies) == len(set(dependencies))
            assert set(dependencies) == required
            assert re.findall(r'^    if: (.+)$', body, re.M) == [predicate]

    assert_job_inventory(workflow)
    aggregate = _workflow_job(workflow, 'macos-pcc0-regressions')
    for before, after in (
        (", macos-pcc0-root-joins]", "]"),
        ("needs.macos-pcc0-root-joins.result", "needs.macos-pcc0-regressions-core.result"),
        ("needs.validation-plan.result == 'success' && ", ""),
        ("--aggregate", ""),
    ):
        assert before in aggregate
        with pytest.raises(AssertionError):
            assert_job_inventory(workflow.replace(aggregate, aggregate.replace(before, after, 1), 1))
    option = workflow.split('      performance_ab:\n', 1)[1].split('      ab_baseline_sha:\n', 1)[0]
    for before, after in (('type: boolean', 'type: string'), ('default: false', 'default: true')):
        assert before in option
        with pytest.raises(AssertionError):
            assert_job_inventory(workflow.replace(option, option.replace(before, after), 1))
    for name in ('pcc-ab-qualification', 'pcc-compile-ab'):
        body = _workflow_job(workflow, name)
        for before, after in (
            ('needs: [validation-plan, ', 'needs: ['),
            (', macos-pcc0-root-joins', ''),
            ("github.event_name == 'workflow_dispatch'", "github.event_name == 'push'"),
            (' && inputs.performance_ab', ''),
            ('!cancelled() && ', ''),
        ):
            assert before in body
            with pytest.raises(AssertionError):
                assert_job_inventory(workflow.replace(body, body.replace(before, after, 1), 1))
    body = _workflow_job(workflow, 'pcc-compile-ab')
    condition = " && needs.pcc-ab-qualification.result == 'success'"
    assert condition in body
    with pytest.raises(AssertionError):
        assert_job_inventory(workflow.replace(body, body.replace(condition, '', 1), 1))
    predicate = "    if: ${{ needs.validation-plan.outputs.legacy == 'true' && (!inputs.full_chain || inputs.pytest_selection == 'not integration') }}"
    for name in expected_jobs:
        # Job-level if is independent of ci-plan status and precedes all steps.
        block = workflow.split('\n  ' + name + ':\n', 1)[1]
        expected_predicate = predicate
        if name == 'macos-pcc0-regressions':
            assert block.splitlines()[:2] == ["    needs: " + aggregate_needs, aggregate_predicate]
            assert "--aggregate" in block.split("\n  macos-pcc0-regressions-core:", 1)[0]
            continue
        if name == 'other-platform-native-wheel':
            expected_predicate = predicate.replace("outputs.legacy", "outputs.native_stage1")
        elif name == 'pcc1-package-parity':
            expected_predicate = predicate.replace("needs.validation-plan.outputs.legacy == 'true'", "(needs.validation-plan.outputs.legacy == 'true' || needs.validation-plan.outputs.source_platform_native == 'true')")
        assert block.splitlines()[:2] == ["    needs: validation-plan", expected_predicate]
    for selection in ('both', 'integration'):
        assert not (not True or selection == 'not integration')
    nonmac = workflow.split('\n  other-platform-native-wheel:', 1)[1].split('\n  pcc1-package-parity:', 1)[0]
    mac = workflow.split('\n  pcc1-package-parity:', 1)[1].split('\n  pytest-markers:', 1)[0]
    for body, is_mac in ((nonmac, False), (mac, True)):
        _stage1_handoff_contract(body, mac=is_mac)
        for name in ('Export the admitted native Stage1 identity', 'Preserve the existing native Stage1 bundle',
                     'Stage2 to Stage3 / single collector bootstrap owner',
                     'Preserve platform-local bootstrap owner and consumed budget'):
            original = _workflow_step(body, name)
            condition = "if: ${{ !cancelled() && "
            assert original.count(condition) == 1
            # Even a platform exclusion the former literal check never saw
            # must fail. A valid, independently Linux-only Java step cannot
            # mask a restriction on any of these four real steps.
            exclusion = "runner.os != 'macOS' && " if is_mac else "runner.os != 'Windows' && "
            changed = original.replace(condition, condition + exclusion, 1)
            with pytest.raises(AssertionError):
                _stage1_handoff_contract(body.replace(original, changed, 1), mac=is_mac)
    assert mac.index('Preserve the existing native Stage1 bundle') < mac.index('Verify the new pcc1 on native prior worker shapes')
    assert '--platform macos-arm64' in mac
    ci_plan = re.search(r"(?ms)^  ci-plan:\n(.*?)(?=^  [A-Za-z0-9_-]+:|\Z)", workflow)
    assert ci_plan is not None and ci_plan.group(1).count('        run: |\n') == 1
    plan = textwrap.dedent(ci_plan.group(1).split('        run: |\n', 1)[1])
    output = tmp_path / 'github-output'
    monkeypatch.setenv('GITHUB_OUTPUT', str(output))
    for full_chain, selection, expected in (
        ('false', 'both', ['not integration', 'integration']),
        ('false', 'integration', ['integration']),
        ('false', 'not integration', ['not integration']),
        ('true', 'not integration', ['not integration']),
    ):
        output.unlink(missing_ok=True)
        monkeypatch.setenv('FULL_CHAIN', full_chain)
        monkeypatch.setenv('PYTEST_SELECTION', selection)
        exec(compile(plan, '<workflow plan>', 'exec'), {})
        values = dict(line.split('=', 1) for line in output.read_text().splitlines())
        assert json.loads(values['markers']) == expected
        rows = json.loads(values['jobs'])
        assert {(row['platform'], row['runner']) for row in rows} == {
            ('macos-arm64', 'macos-15'), ('linux-x86_64', 'ubuntu-24.04'),
            ('linux-aarch64', 'ubuntu-24.04-arm'), ('windows-x86_64', 'windows-2022')}
        groups = {(row['platform'], row['marker']) for row in rows}
        wanted = {(row['platform'], marker) for row in rows for marker in expected}
        # The macOS producer never owns the full chain.
        assert groups == wanted | ({('macos-arm64', 'integration')} if full_chain == 'true' else set())
    for selection in ('both', 'integration'):
        output.unlink(missing_ok=True)
        monkeypatch.setenv('FULL_CHAIN', 'true')
        monkeypatch.setenv('PYTEST_SELECTION', selection)
        with pytest.raises(SystemExit, match='requires pytest_selection'):
            exec(compile(plan, '<workflow plan>', 'exec'), {})
        assert not output.exists()


@pytest.mark.parametrize("platform_id,ordinary,integration", [
    ("linux-x86_64", 2, 6), ("linux-aarch64", 6, 6),
    ("macos-arm64", 3, 3), ("windows-x86_64", 6, 6),
])
def test_platform_shards_use_exact_outer_width(tmp_path, platform_id, ordinary, integration):
    for marker, partition, workers in (("not integration", "all", ordinary),
                                       ("integration", "remainder", integration)):
        command = gate.execution_command(tmp_path, marker, partition, platform_id)
        start = command.index("--tb=short") + 1
        assert command[start:command.index("-p")] == (["-n", str(workers)] if workers != 6 else [])
        assert gate.worker_count(platform_id, partition, marker) == workers
        assert command[-3:] == ["-m", marker, "tests"]
    for owner in gate.OWNERS:
        assert gate.worker_count(platform_id, owner, "integration") == 6
        assert "-n" not in gate.execution_command(tmp_path, "integration", owner, platform_id)


@pytest.mark.parametrize("marker,partition,seconds", [
    ("not integration", "all", 5400),
    ("integration", "remainder", 7200),
    ("integration", "bootstrap", 9000),
    ("integration", "pressure", 3600),
])
def test_partition_watchdogs_use_exact_time_budget(tmp_path, monkeypatch, marker, partition, seconds):
    for platform in ("linux-x86_64", "linux-aarch64", "macos-arm64"):
        command = gate.watchdog_command(tmp_path, marker, platform, partition=partition)
        assert command[command.index("--timeout") + 1] == str(seconds)
        assert "--no-performance-lock" in command
    from scripts import platform_process_watchdog, ci_windows_test_temp
    monkeypatch.setattr(ci_windows_test_temp, "owner", lambda directory, policy, command: nullcontext(command))
    def windows_guard(command, **options):
        assert options["timeout"] == seconds
        assert options["rss_limit"] == 17179869184
        return {"command": command, "peak_tree_rss": 123, "seconds": 0.1}
    monkeypatch.setattr(platform_process_watchdog, "run", windows_guard)
    gate.run_guarded(tmp_path, marker, {}, "windows-x86_64", partition=partition)
    result = json.loads((tmp_path / "result.json").read_text())
    assert result["requested_timeout"] == seconds and result["status"] == "COMPLETE"


def test_platform_watchdogs_keep_original_limits_and_propagate_failure(tmp_path, monkeypatch):
    for platform_id in ('linux-x86_64', 'linux-aarch64', 'macos-arm64'):
        command = gate.watchdog_command(tmp_path, 'integration', platform_id)
        assert command[command.index('--timeout') + 1] == '3600'
        assert '--no-performance-lock' in command
        if platform_id == 'macos-arm64':
            assert command[command.index('--auto-tree-rss-ceiling-bytes') + 1] == '4294967296'
            assert command[command.index('--min-tree-rss-bytes') + 1] == '2147483648'
            assert command[command.index('--darwin-preflight-reserve-bytes') + 1] == '536870912'
            assert '--max-tree-rss-bytes' not in command
        else:
            assert command[command.index('--max-tree-rss-bytes') + 1] == '17179869184'
    with pytest.raises(ValueError, match='Job Object'):
        gate.watchdog_command(tmp_path, 'integration', 'windows-x86_64')
    from scripts import platform_process_watchdog, ci_windows_test_temp
    # This test isolates the existing watchdog contract. The independent
    # owner test below checks the guarded capability wrapper and retention.
    monkeypatch.setattr(ci_windows_test_temp, "owner", lambda directory, policy, command: nullcontext(["guarded-owner", *command]))
    calls = []
    def windows_guard(command, **options):
        calls.append((command, options))
        assert options['timeout'] == 3600 and options['rss_limit'] == 17179869184
        assert options['env']['PCC_WORKER_TREE_BUDGET_BYTES'] == '17179869184'
        return {'command': command, 'peak_tree_rss': 123, 'seconds': 0.2}
    monkeypatch.setattr(platform_process_watchdog, 'run', windows_guard)
    gate.run_guarded(tmp_path, 'integration', {}, 'windows-x86_64')
    assert len(calls) == 1
    result = json.loads((tmp_path / 'result.json').read_text())
    original = gate.execution_command(tmp_path, 'integration')
    command = json.loads((tmp_path / 'command.json').read_text())
    assert command == {'argv': original, 'original_argv': original, 'guarded_argv': ['guarded-owner', *original],
                       'timeout': 3600, 'outer_performance_lock': False}
    assert result['status'] == 'COMPLETE' and result['command'] == command['guarded_argv']
    def timeout(*args, **kwargs):
        raise TimeoutError('native Job timeout')
    monkeypatch.setattr(platform_process_watchdog, 'run', timeout)
    with pytest.raises(TimeoutError):
        gate.run_guarded(tmp_path, 'integration', {}, 'windows-x86_64')
    assert json.loads((tmp_path / 'result.json').read_text())['status'] == 'FAIL'
    assert json.loads((tmp_path / 'command.json').read_text()) == command


@pytest.mark.xdist_group(name="ci_marker_pytest_fixtures")
def test_current_host_watchdog_executes_real_pytest_body(tmp_path, monkeypatch):
    """Each CI OS exercises its real watchdog, not just a mocked OS branch."""
    corpus = tmp_path / 'corpus'
    (corpus / 'tests').mkdir(parents=True)
    # Run the original sampler and its real support closure, with only the
    # working directory changed to this miniature project.
    original_root = gate.ROOT
    original_watchdog = gate.watchdog_command
    def watchdog(*args, **kwargs):
        command = original_watchdog(*args, **kwargs)
        command[1] = str(original_root / 'scripts/run_process_tree_sample.py')
        return command
    monkeypatch.setattr(gate, 'watchdog_command', watchdog)
    (corpus / 'pyproject.toml').write_text('[tool.pytest.ini_options]\naddopts="-n 6 --dist=loadgroup"\n')
    (corpus / 'tests/test_actual.py').write_text(
        'from pathlib import Path\ndef test_actual(): Path("executed").write_text("real body")\n')
    monkeypatch.setattr(gate, 'ROOT', corpus)
    out = tmp_path / 'guard'
    out.mkdir()
    env = dict(os.environ, PYTHONPATH=str(original_root), PCC_MARKER_REPORT_DIR=str(out))
    env.pop('PYTEST_ADDOPTS', None)
    gate.run_guarded(out, 'not integration', env, gate.host_platform())
    assert (corpus / 'executed').read_text() == 'real body'
    workers = gate.worker_count(gate.host_platform())
    assert gate.summarize(out, 'not integration', workers=workers)['status'] == 'PASS'


def test_shared_input_copies_original_receipt_without_symlink_or_build(tmp_path):
    relative = 'build/platform-qualification/shared/receipt.json'
    source = tmp_path / relative
    source.parent.mkdir(parents=True)
    raw = b'{"original":"preserved"}\n'
    source.write_bytes(raw)
    manifest = {'paths': {'shared_receipt': relative},
                'files': {relative: {'sha256': hashlib.sha256(raw).hexdigest()}}}
    gate.prepare_shared_input(tmp_path, manifest)
    copy = tmp_path / 'build/platform-bootstrap/shared/receipt.json'
    assert copy.read_bytes() == raw and not copy.parent.is_symlink()
    with pytest.raises(ValueError, match='existing bootstrap'):
        gate.prepare_shared_input(tmp_path, manifest)


def test_nonmac_full_gc_refuses_hidden_stage1_rebuild(tmp_path, monkeypatch):
    from scripts import bootstrap_platform
    from pcc.frontends.python import pipeline_targets
    monkeypatch.setattr(bootstrap_platform, '_same_run_admission', lambda *a, **kw: nullcontext())
    monkeypatch.setattr(bootstrap_platform, 'performance_lock', nullcontext)
    monkeypatch.setenv('PCC_TEST_NO_NATIVE_PROVISIONING', '1')
    def forbidden(*args, **kwargs):
        raise AssertionError('must not rebuild Stage1')
    monkeypatch.setattr(bootstrap_platform, 'run_chain', forbidden)
    with pytest.raises(RuntimeError, match='automatic rebuild is disabled'):
        bootstrap_platform.run_from_shared('0', tmp_path / 'gc0')


def test_macos_full_gc_fixture_uses_explicit_admitted_input(tmp_path, monkeypatch):
    from tests.python import test_pcc_bootstrap_full as full
    compiler, runtime, manifest = (tmp_path / name for name in ('pcc1', 'runtime.a', 'manifest.json'))
    compiler.write_bytes(b'fixture only, never executed')
    compiler.chmod(0o755)
    linkage_checks = []
    monkeypatch.setattr(full, '_links_libpython', lambda path: linkage_checks.append(path) or False)
    monkeypatch.setattr(full, '_is_macos_arm64', lambda: True)
    monkeypatch.setenv('PCC_TEST_NO_NATIVE_PROVISIONING', '1')
    monkeypatch.setenv('PCC_CI_STAGE1_MANIFEST', str(manifest))
    calls = []
    def admitted(root, path, archive):
        calls.append((root, path, archive))
        return compiler
    monkeypatch.setattr(gate, 'admitted_stage1', admitted)
    def forbidden(*args):
        raise AssertionError('must not rebuild Stage1')
    monkeypatch.setattr(full, '_build_shared_stage1', forbidden)
    assert full.shared_stage1_pcc1.__wrapped__(runtime) == compiler
    assert calls == [(full._REPO_ROOT, manifest, runtime)]
    assert linkage_checks == [compiler]
    monkeypatch.setattr(full, '_links_libpython', lambda path: True)
    with pytest.raises(AssertionError, match='unexpectedly links libpython'):
        full.shared_stage1_pcc1.__wrapped__(runtime)
    monkeypatch.delenv('PCC_CI_STAGE1_MANIFEST')
    with pytest.raises(pytest.fail.Exception, match='automatic rebuild is disabled'):
        full.shared_stage1_pcc1.__wrapped__(runtime)


def test_self_host_oracle_uses_admitted_stage1(tmp_path, monkeypatch):
    from tests.python import test_self_host_oracle_diff as oracle

    compiler = tmp_path / oracle._stage_filename("pcc1")
    compiler.write_bytes(b"fixture compiler")
    compiler.chmod(0o755)
    runtime, manifest, report = (tmp_path / name for name in ("runtime.a", "manifest.json", "report"))
    for key in ("PCC1_BINARY", "PCC1_RECEIPT"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("PCC_CI_STAGE1_MANIFEST", str(manifest))
    monkeypatch.setenv("PCC_MARKER_REPORT_DIR", str(report))
    monkeypatch.setenv("PCC_RUNTIME_ARCHIVE", str(runtime))
    monkeypatch.setenv("PCC_TEST_COMPILER", str(compiler))
    monkeypatch.setattr(oracle, "self_host_source_key", lambda: "source")
    monkeypatch.setattr(oracle, "self_backend_object_cache_key", lambda: "emitter")
    monkeypatch.setattr(oracle, "_links_libpython", lambda path: path != compiler)
    monkeypatch.setattr(oracle, "cached_self_host_oracle_dir", lambda: pytest.fail("local stage cache"))
    calls = []

    def admit(root, path, archive):
        calls.append((root, path, archive))
        return compiler

    monkeypatch.setattr(gate, "admitted_stage1", admit)
    stage1 = oracle.pcc1_self_host_binary.__wrapped__(None, "gw0")
    assert stage1 == compiler
    receipt = oracle._selected_pcc1_receipt_path(stage1)
    assert receipt.is_relative_to(report) and not oracle.pcc1_receipt_path(compiler).exists()
    assert json.loads(receipt.read_text())["binary_sha256"] == gate.digest(compiler)
    assert calls == [(oracle.REPO_ROOT, manifest, runtime)]
    # The shard exports the admitted compiler under this name too.
    monkeypatch.setenv("PCC1_BINARY", str(compiler))
    assert oracle.pcc1_self_host_binary.__wrapped__(None, "gw0") == compiler
    other = tmp_path / "other"
    other.write_bytes(b"another compiler")
    monkeypatch.setenv("PCC1_BINARY", str(other))
    with pytest.raises(pytest.fail.Exception, match="refuse PCC1_BINARY"):
        oracle.pcc1_self_host_binary.__wrapped__(None, "gw0")
    monkeypatch.delenv("PCC1_BINARY")
    monkeypatch.setenv("PCC_TEST_COMPILER", str(other))
    with pytest.raises(AssertionError):
        oracle.pcc1_self_host_binary.__wrapped__(None, "gw0")
    monkeypatch.delenv("PCC_CI_STAGE1_MANIFEST")
    with pytest.raises(pytest.fail.Exception, match="requires a Stage1"):
        oracle.pcc1_self_host_binary.__wrapped__(None, "gw0")


def test_admitted_fixture_rechecks_lease_source_and_runtime_bytes(tmp_path, monkeypatch):
    from scripts import bootstrap_platform
    from tests import runtime_fixture_provenance
    manifest_source = {'commit': 'a' * 40, 'source_sha256': 'b' * 64, 'clean_commit': True}
    source = dict(manifest_source, source_file_count=1588,
                  source_scope='compiler-runtime-headers-build-harness-v1')
    lease = {'repository': 'allstoalls/pcc', 'run_id': 123, 'run_attempt': 1}
    compiler_rel, runtime_rel = 'build/bootstrap/pcc1', 'build/runtime.a'
    compiler, runtime = tmp_path / compiler_rel, tmp_path / runtime_rel
    compiler.parent.mkdir(parents=True)
    compiler.write_bytes(b'explicit compiler fixture, not executed')
    runtime.write_bytes(b'explicit runtime fixture, not executed')
    manifest = {'producer': lease, 'platform': 'macos-arm64', 'source': manifest_source,
                'paths': {'compiler': compiler_rel, 'runtime': runtime_rel},
                'files': {name: {'sha256': gate.digest(tmp_path / name)}
                          for name in (compiler_rel, runtime_rel)}}
    path = tmp_path / 'manifest.json'
    path.write_text(json.dumps(manifest))
    monkeypatch.setenv('PCC_CI_STAGE1_MANIFEST_SHA256', gate.digest(path))
    monkeypatch.setattr(gate, 'workflow_lease', lambda: lease)
    monkeypatch.setattr(gate, 'host_platform', lambda: 'macos-arm64')
    monkeypatch.setattr(bootstrap_platform, 'source_identity', lambda: source)
    admissions = []
    monkeypatch.setattr(runtime_fixture_provenance, '_verified_test_runtime_archive',
                        lambda archive, threads: admissions.append((archive, threads)))
    assert gate.admitted_stage1(tmp_path, path, runtime) == compiler
    assert admissions == [(runtime, True)]
    for key, value, error in (('producer', dict(lease, run_attempt=2), 'workflow lease differs'),
                              ('platform', 'linux-aarch64', 'host platform differs'),
                              ('source', dict(manifest_source, commit='c' * 40), 'source differs'),
                              ('source', dict(manifest_source, source_sha256='c' * 64), 'source differs'),
                              ('source', dict(manifest_source, clean_commit=False), 'source differs'),
                              ('source', {'commit': source['commit'], 'clean_commit': True}, 'source differs')):
        bad = deepcopy(manifest)
        bad[key] = value
        path.write_text(json.dumps(bad))
        monkeypatch.setenv('PCC_CI_STAGE1_MANIFEST_SHA256', gate.digest(path))
        with pytest.raises(ValueError, match=error):
            gate.admitted_stage1(tmp_path, path, runtime)
    path.write_text(json.dumps(manifest))
    monkeypatch.setenv('PCC_CI_STAGE1_MANIFEST_SHA256', gate.digest(path))
    compiler.write_bytes(b'tampered')
    with pytest.raises(ValueError, match='bytes differ'):
        gate.admitted_stage1(tmp_path, path, runtime)


def test_nonmac_shared_stage1_still_executes_requested_later_stages(tmp_path, monkeypatch):
    """A contract fixture checks dispatch only; never calls it fixed-point proof."""
    from scripts import bootstrap_platform
    source, configuration = {'commit': 'a' * 40}, {'target': 'native'}
    compiler = tmp_path / 'existing-pcc1'
    compiler.write_bytes(b'existing Stage1 contract fixture')
    shared = {'source': source, 'configuration': configuration, 'worker_jobs': 4,
              'compiler_path': str(compiler), 'stages': [{'sha256': gate.digest(compiler)}]}
    common = tmp_path / 'shared'
    common.mkdir()
    (common / 'receipt.json').write_text(json.dumps(shared))
    monkeypatch.setattr(bootstrap_platform, '_same_run_admission', lambda *a, **kw: nullcontext())
    monkeypatch.setattr(bootstrap_platform, 'performance_lock', nullcontext)
    monkeypatch.setattr(bootstrap_platform, 'source_identity', lambda *a: source)
    monkeypatch.setattr(bootstrap_platform, 'build_configuration', lambda *a: configuration)
    monkeypatch.setenv('PCC_TEST_NO_NATIVE_PROVISIONING', '1')
    calls = []
    def chain(gc, directory, **options):
        calls.append((gc, directory, options))
        return {'dispatch_only': True}
    monkeypatch.setattr(bootstrap_platform, 'run_chain', chain)
    result = bootstrap_platform.run_from_shared('0', tmp_path / 'gc0', stage_limit=3)
    assert result == {'dispatch_only': True} and len(calls) == 1
    assert calls[0][0] == '0' and calls[0][2]['stage_limit'] == 3
    assert calls[0][2]['shared'] == shared
    assert calls[0][2]['jobs'] == shared['worker_jobs'] == 4


def test_workflow_script_entrypoints_import_without_pythonpath(tmp_path):
    env = dict(os.environ)
    env.pop('PYTHONPATH', None)
    for name in ('ci_pytest_markers.py', 'ci_stage1_artifact_export.py'):
        result = subprocess.run([sys.executable, str(gate.ROOT / 'scripts' / name), '--help'],
                                cwd=tmp_path, env=env, capture_output=True, text=True, timeout=30)
        assert result.returncode == 0, result.stdout + result.stderr
        assert '--platform' in result.stdout


def test_manual_full_chain_keeps_shared_export_stage1_only(tmp_path, monkeypatch):
    """Exercise real matrix orchestration, not native/fixed-point execution."""
    from scripts import bootstrap_platform
    source = {'commit': 'a' * 40}
    shared = {'source': source, 'stages': [{'stage': 1}], 'qualified': False}
    calls = []
    def chain(gc, directory, **options):
        calls.append((gc, Path(directory), options))
        Path(directory).mkdir(parents=True, exist_ok=True)
        if Path(directory).name == 'shared':
            assert options['stage_limit'] == 1 and 'shared' not in options
            receipt = shared
        else:
            assert options['stage_limit'] == 3 and options['shared'] is shared
            receipt = {'gc': gc, 'stages': [{'stage': n} for n in (1, 2, 3)],
                       'qualified': True, 'contract_fixture_only': True}
        (Path(directory) / 'receipt.json').write_text(json.dumps(receipt))
        return receipt
    monkeypatch.setattr(bootstrap_platform, 'run_chain', chain)
    monkeypatch.setattr(bootstrap_platform, 'source_identity', lambda *a: source)
    result = bootstrap_platform.run_matrix(['0'], tmp_path,
                                           stage_limit=3, lock_held=True)
    assert len(calls) == 2
    assert sum(path.name == 'shared' for _, path, _ in calls) == 1
    assert {gc for gc, path, _ in calls if path.name != 'shared'} == {'0'}
    exported_shared = json.loads((tmp_path / 'shared/receipt.json').read_text())
    assert exported_shared == shared and exported_shared['stages'] == [{'stage': 1}]
    assert all([stage['stage'] for stage in chain['stages']] == [1, 2, 3]
               for chain in result['chains'])


@pytest.mark.parametrize('inherited,shard', [(False, None), (True, None), (False, '1/24')])
def test_marker_platform_compiler_uses_only_admitted_bundle(tmp_path, monkeypatch, inherited, shard):
    """Exercise routing with inert artifacts, not native compiler qualification."""
    from types import SimpleNamespace
    from scripts import bootstrap_platform, ci_worker_size_prior_gate
    from tests import runtime_fixture_provenance

    monkeypatch.setattr(os, 'environ', {'PCC_PLATFORM_TEST_COMPILER': 'unverified'} if inherited else {})
    monkeypatch.setattr(gate, 'ROOT', tmp_path)
    source = {'commit': 'a' * 40, 'source_sha256': 'b' * 64, 'clean_commit': True}
    bundle = tmp_path / 'bundle'
    bundle.mkdir()
    (bundle / 'manifest.json').write_text('{}')
    compiler, runtime = tmp_path / 'compiler', tmp_path / 'runtime'
    compiler.write_bytes(b'inert admitted compiler fixture')
    runtime.write_bytes(b'inert admitted runtime fixture')
    manifest = {'source': source, 'producer': {}, 'target': 'x86_64-unknown-linux-gnu',
                'paths': {'compiler': compiler.name, 'runtime': runtime.name},
                'files': {path.name: {'sha256': gate.digest(path)} for path in (compiler, runtime)}}
    monkeypatch.setattr(gate, 'host_platform', lambda: 'linux-x86_64')
    monkeypatch.setattr(bootstrap_platform, 'source_identity', lambda: source)
    admitted, executions = [], []
    def admit(*args):
        admitted.append(args)
        return manifest
    monkeypatch.setattr(gate, 'import_bundle' if shard else 'admit_in_place', admit)
    monkeypatch.setattr(gate, 'workflow_lease', lambda: {})
    settings = dict.fromkeys(gate.STAGE_GATE_SETTINGS, 'stage')
    monkeypatch.setattr(ci_worker_size_prior_gate, 'environment', lambda: dict(os.environ, **settings))
    research = tmp_path / 'research'
    (research / gate.FROZEN_SOURCE).parent.mkdir(parents=True)
    (research / gate.FROZEN_SOURCE).write_text('inert')
    monkeypatch.setattr(gate, 'FROZEN_SHA256', gate.digest(research / gate.FROZEN_SOURCE))
    monkeypatch.setattr(runtime_fixture_provenance, '_verified_test_runtime_archive', lambda *a, **kw: None)
    monkeypatch.setattr(gate, 'prepare_shared_input', lambda *a: None)
    def guarded(directory, marker, env, platform, **options):
        assert env['PCC_PLATFORM_TEST_COMPILER'] == env['PCC_TEST_COMPILER'] == str(compiler)
        assert env['PCC_CURRENT_PCC1'] == str(compiler)
        assert env['PCC_TEST_NO_NATIVE_PROVISIONING'] == env['PCC_NO_AUTO_PCC1'] == '1'
        # Tests check the default passes and caches; the Stage owner keeps its own.
        for seen in (env, os.environ):
            assert {name: seen[name] for name in settings if name in seen} == ({} if shard else settings)
            # The guard around a shard must not make each test compile the
            # library again. A Stage build under the guard keeps nothing.
            assert ('PCC_MODULE_OBJECT_CACHE_DIR' in seen) is bool(shard)
        executions.append(env)
    monkeypatch.setattr(gate, 'run_guarded', guarded)
    monkeypatch.setattr(gate, 'summarize', lambda *a, **kw: {'status': 'PASS'})
    args = SimpleNamespace(marker='not integration' if shard else 'integration', shard=shard,
                           partition='all' if shard else 'bootstrap', in_place=not shard,
                           platform='linux-x86_64', bundle=bundle, out=tmp_path / 'report',
                           research_source=research if shard else None)
    if inherited:
        with pytest.raises(ValueError, match='inherited platform compiler override'):
            gate.run(args)
        assert not admitted and not executions
    else:
        assert gate.run(args)['status'] == 'PASS'
        assert len(admitted) == len(executions) == 1
        if not shard:
            # The admitted compiler fixture is inert. Reporting must take place
            # after the existing guard timing and never on an existing cancellation.
            real_observer = gate.print_failed_tests
            for primary in (TimeoutError("original guard"), KeyboardInterrupt(), SystemExit(7)):
                os.environ.clear()
                clock = [10.0]
                calls = []
                args.out = tmp_path / type(primary).__name__

                def fail_guard(directory, *unused, **options):
                    clock[0] += 2.0
                    (directory / "result.json").write_text("{}")
                    (directory / "live.jsonl").write_text("null\n")
                    raise primary

                def observe(path):
                    calls.append(path)
                    clock[0] += 20.0
                    real_observer(path)

                monkeypatch.setattr(gate, "time", SimpleNamespace(monotonic=lambda: clock[0]))
                monkeypatch.setattr(gate, "run_guarded", fail_guard)
                monkeypatch.setattr(gate, "print_failed_tests", observe)
                with pytest.raises(type(primary)) as error:
                    gate.run(args)
                assert error.value is primary
                retained = json.loads((args.out / "receipt.json").read_text())
                assert retained["status"] == "FAIL" and retained["guard_elapsed_s"] == 2.0
                assert retained["guard_result_sha256"] == gate.digest(args.out / "pytest/result.json")
                assert len(calls) == (1 if isinstance(primary, Exception) else 0)


@pytest.mark.parametrize("policy", ("marker", "pressure", "prior"))
def test_windows_fixture_owner_wraps_original_command_and_retains_exact_reports(tmp_path, monkeypatch, policy):
    from scripts import ci_windows_test_temp as owner
    import tempfile
    work = tmp_path / "work"
    work.mkdir()
    system = tmp_path / "system-temp"
    system.mkdir()
    real = tempfile.TemporaryDirectory
    monkeypatch.setattr(owner.tempfile, "TemporaryDirectory", lambda **kwargs: real(dir=system, **kwargs))
    command = [sys.executable, "-m", "pytest", "--basetemp", str(work / "tmp"), "-m", "not integration"]
    if policy == "pressure":
        command = [sys.executable, "marker-controller.py", "--pressure-owner", str(work / "pressure")]
    with owner.owner(work, policy, command) as actual:
        assert actual[0] == sys.executable and actual[2] == policy and actual[5] == "--"
        root = Path(actual[3]); assert root.parent == system
        report = Path(actual[4]); report.parent.mkdir()
        report.write_text(json.dumps({"status": "PASS", "policy": policy, "scopes": list(owner.SCOPES[policy])}))
        for scope in owner.SCOPES[policy]:
            if policy == "pressure":
                (work / scope).mkdir()
            base = root / scope / "tmp" / "sub"
            base.mkdir(parents=True)
            (base / "result.json").write_text("retained proof")
            (base / "program.exe").write_bytes(b"not retained")
        if policy != "pressure":
            assert actual[6:][actual[6:].index("--basetemp") + 1] == str(root / "single/tmp")
        else:
            assert actual[6:] == command
    assert not root.exists()
    for scope in owner.SCOPES[policy]:
        target = work / ("tests" if policy == "prior" else "tmp" if policy == "marker" else scope + "/tmp")
        assert (target / "sub/result.json").read_text() == "retained proof"
        assert not (target / "sub/program.exe").exists()
    retained = json.loads((work / "windows-test-temp/result.json").read_text())
    assert retained["original_command"] == command and retained["guarded_command"] == actual


def test_windows_fixture_owner_missing_capability_proof_fails_closed(tmp_path):
    from scripts import ci_windows_test_temp as owner
    command = [sys.executable, "-m", "pytest", "--basetemp", str(tmp_path / "tmp")]
    with pytest.raises(FileNotFoundError):
        with owner.owner(tmp_path, "marker", command):
            pass


def test_windows_fixture_owner_guard_failure_is_not_replaced_by_retention(tmp_path, monkeypatch):
    from scripts import ci_windows_test_temp as owner
    command = [sys.executable, "-m", "pytest", "--basetemp", str(tmp_path / "tmp")]
    def fail(*args):
        raise ValueError("retention failed")
    monkeypatch.setattr(owner, "_copy_receipts", fail)
    with pytest.raises(TimeoutError, match="original guard") as error:
        with owner.owner(tmp_path, "marker", command):
            raise TimeoutError("original guard")
    assert "retention failed" in error.value.__notes__[0]


def test_test_programs_are_written_outside_the_checkout(tmp_path):
    """Inside it, ``import pcc`` compiles the checkout's package every time."""
    from scripts import ci_validation_run

    reports = gate.ROOT / "build/pytest-markers/not integration/pytest"
    for command in (gate.marker_command(reports, "not integration"),
                    ci_validation_run.pytest_command(reports, [])):
        fixtures = Path(command[command.index("--basetemp") + 1])
        assert fixtures.is_absolute() and not fixtures.is_relative_to(gate.ROOT)
        assert " " not in fixtures.name
        assert fixtures == gate.fixture_directory(reports)
        assert fixtures != gate.fixture_directory(reports.parent)


@pytest.mark.parametrize("external", (False, True))
def test_pressure_routing_binds_live_exact_fixture_root(tmp_path, monkeypatch, external):
    from scripts import ci_windows_test_temp as owner
    from tests.python.test_gc_pressure_native import PROGRAM
    reports = tmp_path / "report/pressure"
    reports.mkdir(parents=True)
    system = tmp_path / "system-owner"
    root = system / "pressure/tmp" if external else gate.fixture_directory(reports)
    fixture = root / "worker-fixture"
    fixture.mkdir(parents=True)
    if external:
        monkeypatch.setenv(owner.TEMP_ENV, str(system))
        monkeypatch.setattr(owner, "sys", type("Platform", (), {"platform": "win32"}))
        assert not (reports / "tmp").exists()
    else:
        monkeypatch.delenv(owner.TEMP_ENV, raising=False)
    command = gate.pressure_test_command(reports)
    assert gate.pressure_fixture_root(reports, command) == root
    wrong_command = list(command)
    wrong_command[wrong_command.index("--basetemp") + 1] = str(tmp_path / "wrong")
    with pytest.raises(ValueError, match="active owner"):
        gate.pressure_fixture_root(reports, wrong_command)
    compiler, runtime = reports / "compiler", reports / "runtime.a"
    source, helper, output = fixture / "pressure.py", fixture / "guards.o", fixture / "pressure"
    for item, value in ((compiler, b"compiler"), (runtime, b"runtime"),
                        (source, PROGRAM.encode()), (helper, b"guard object"), (output, b"output")):
        item.write_bytes(value)
    def identity(path):
        return {"path": str(path.resolve()), "sha256": gate.digest(path)}
    inputs = {"compiler": identity(compiler), "runtime": identity(runtime),
              "source": identity(source), "objects": [identity(helper)]}
    common = {"invocation": "one", "route": "native", "kind": "compile_python",
              "compiler": str(compiler), "runtime_archive": str(runtime),
              "test": gate.PRESSURE_MODULE + "::test_pressure_model", "inputs": inputs,
              "output_path": str(output.resolve())}
    log = reports / "pcc1-routing.jsonl"
    rows = [dict(common, event="attempt"), dict(common, event="complete", outcome="passed",
              returncode=0, inputs_after=inputs, output=identity(output))]
    log.write_text("".join(json.dumps(row) + "\n" for row in rows))
    assert gate.verify_pressure_routing(log, compiler, runtime, fixture_root=root) == {
        "status": "PASS", "log_sha256": gate.digest(log), "native_compiles": 1}
    if not external:
        assert gate.verify_pressure_routing(log, compiler, runtime)["status"] == "PASS"
    wrong = tmp_path / "wrong"
    wrong.mkdir()
    with pytest.raises(ValueError, match="escapes its fixture directory"):
        gate.verify_pressure_routing(log, compiler, runtime, fixture_root=wrong)
    helper.write_bytes(b"changed")
    with pytest.raises(ValueError, match="bytes changed"):
        gate.verify_pressure_routing(log, compiler, runtime, fixture_root=root)


def test_windows_capability_probe_preserves_original_publication_error(tmp_path, monkeypatch):
    from scripts import ci_windows_test_temp as owner
    from pcc.frontends.python import worker_resource_host_windows as production
    primary = OSError(50, "actual publisher error")
    monkeypatch.setattr(production, "open_worker_resource", lambda path: open(path, encoding="utf-8"))
    def failed_publish(*paths):
        raise primary
    monkeypatch.setattr(production, "replace_worker_resource", failed_publish)
    original = Path.unlink
    def cleanup(path, *args, **kwargs):
        if path.name == "positive-held-reader.json":
            raise PermissionError("probe cleanup failure")
        return original(path, *args, **kwargs)
    monkeypatch.setattr(Path, "unlink", cleanup)
    with pytest.raises(OSError) as caught:
        owner._probe(tmp_path)
    assert caught.value is primary
    assert any("probe cleanup failure" in note for note in primary.__notes__)
    assert not (tmp_path / "positive-held-reader.json.tmp").exists()


def test_windows_fixture_owner_temp_cleanup_preserves_guard_timeout(tmp_path, monkeypatch):
    from scripts import ci_windows_test_temp as owner
    system = tmp_path / "system"
    system.mkdir()
    class Temp:
        name = str(system)
        def cleanup(self):
            raise PermissionError("temp cleanup failed")
    monkeypatch.setattr(owner.tempfile, "TemporaryDirectory", lambda **kwargs: Temp())
    command = [sys.executable, "-m", "pytest", "--basetemp", str(tmp_path / "tmp")]
    primary = TimeoutError("first guard timeout")
    with pytest.raises(TimeoutError) as caught:
        with owner.owner(tmp_path, "marker", command):
            raise primary
    assert caught.value is primary
    assert any("temp cleanup failed" in note for note in primary.__notes__)


def test_windows_capability_partial_receipt_failure_preserves_first_error(tmp_path, monkeypatch):
    from scripts import ci_windows_test_temp as owner
    from types import SimpleNamespace
    root = tmp_path / "owner"
    root.mkdir()
    receipt = tmp_path / "receipt.json"
    primary = OSError("first capability receipt error")
    monkeypatch.setattr(owner, "sys", SimpleNamespace(platform="win32", executable=sys.executable))
    monkeypatch.delenv(owner.TEMP_ENV, raising=False)
    monkeypatch.setattr(owner, "_probe", lambda path: None)
    def broken_json(path, value):
        if value["status"] == "PASS":
            path.write_text("partial")
            raise primary
        raise FileExistsError("secondary receipt error")
    monkeypatch.setattr(owner, "_json", broken_json)
    def forbidden(*args, **kwargs):
        raise AssertionError("unproven fixture command ran")
    monkeypatch.setattr(owner.subprocess, "run", forbidden)
    command = ["marker", str(root), str(receipt), "--", sys.executable, "-m", "pytest",
               "--basetemp", str(root / "single/tmp")]
    with pytest.raises(OSError) as caught:
        owner.main(command)
    assert caught.value is primary and receipt.read_text() == "partial"
    assert any("secondary receipt error" in note for note in primary.__notes__)


def test_windows_fixture_receipt_allowlist_matches_declared_upload_contract():
    from scripts import ci_windows_test_temp as owner
    for name in ("a.json", "a.jsonl", "a.log", "a.stdout", "a.stderr", "a.tsv", "a.xml"):
        assert owner._retained(Path(name), "prior")
    assert not owner._retained(Path("unrelated.txt"), "prior")
    for name in ("target.stdout", "target.stderr", "worker.resources.jsonl", "worker.windows-job.json",
                 "inventory-gw0.json", "configuration.json", "weakset-owners/proof.txt"):
        assert owner._retained(Path(name), "marker")
    assert not owner._retained(Path("unrelated.txt"), "marker")
    assert not owner._retained(Path("unrelated.stdout"), "marker")


@pytest.mark.parametrize("ancestor", ("root", "scope"))
def test_windows_fixture_retention_refuses_reparse_ancestor_before_copy(tmp_path, monkeypatch, ancestor):
    from scripts import ci_windows_test_temp as owner
    from types import SimpleNamespace
    import stat
    root = tmp_path / "owner"
    scope = root / "single"
    source = scope / "tmp"
    source.mkdir(parents=True)
    (source / "result.json").write_text("declared report")
    target = tmp_path / "reported"
    modified = root if ancestor == "root" else scope
    original = Path.lstat
    def lstat(path, *args, **kwargs):
        if path == modified:
            # A directory reparse (e.g. junction) is not necessarily S_ISLNK.
            return SimpleNamespace(st_mode=stat.S_IFDIR, st_file_attributes=0x400)
        return original(path, *args, **kwargs)
    monkeypatch.setattr(Path, "lstat", lstat)
    with pytest.raises(ValueError, match="reparse"):
        owner._copy_receipts(source, target, "marker")
    assert not target.exists()


def test_a_guarded_shard_keeps_objects_where_every_test_looks_for_them(tmp_path, monkeypatch):
    from pcc.frontends.python import module_object_cache

    for name in list(os.environ):
        if name.startswith("PCC_"):
            monkeypatch.delenv(name)
    monkeypatch.setenv("PCC_DIRECT_INDEXED_KERNEL_EMIT", "1")
    monkeypatch.setenv("HOME", str(tmp_path))
    ordinary = module_object_cache.cache_directory()
    monkeypatch.setenv("PCC_WORKER_TREE_STATE_PATH", str(tmp_path / "guard.tsv"))
    assert ordinary and module_object_cache.cache_directory() == ""
    for name, value in gate.object_cache_settings(tmp_path).items():
        monkeypatch.setenv(name, value)
    assert module_object_cache.cache_directory() == ordinary


def test_each_platforms_library_is_compiled_once_and_reaches_its_shards():
    workflow = (gate.ROOT / ".github/workflows/pcc1-package-parity.yml").read_text()
    name = "library-objects-%s-${{ github.sha }}-${{ github.run_attempt }}"
    for job, platform, step in (
        ("other-platform-native-wheel", "${{ matrix.platform }}", "Compile the library once for the wheel and the tests"),
        ("pcc1-package-parity", "macos-arm64", "Compile the library once for the tests"),
    ):
        body = _workflow_job(workflow, job)
        made = _workflow_step(body, step)
        kept = _workflow_step(body, "Preserve the compiled library for this platform's tests")
        assert "scripts/ci_library_objects.py --out build/library-objects" in made
        assert "name: " + name % platform in kept and "path: build/library-objects/*.pcl" in kept
        assert body.index(made) < body.index(kept)
    job = _workflow_job(workflow, "pytest-markers")
    fetched = _workflow_step(job, "Download the library that this platform's build job compiled")
    assert "name: " + name % "${{ matrix.platform }}" in fetched and "path: build/pytest-marker-library" in fetched
    assert "continue-on-error: true" in fetched  # a slower run still tests everything
    assert "--library-objects build/pytest-marker-library" in _workflow_step(
        job, "Execute the complete marker selection with default six workers")


def test_a_shard_without_the_library_says_so(tmp_path):
    assert gate.admit_library(None, "target", tmp_path) == {"status": "ABSENT"}
    assert gate.admit_library(tmp_path / "missing", "target", tmp_path) == {"status": "ABSENT"}


def test_shared_managed_marker_handoff_is_scoped_and_same_attempt():
    workflow = (gate.ROOT / ".github/workflows/pcc1-package-parity.yml").read_text()
    job = _workflow_job(workflow, "pytest-markers")
    owner = _workflow_step(job, "Identify the shared managed marker owner")
    step = _workflow_step(job, "Download this attempt's shared managed companion")
    condition = "matrix.platform == 'linux-x86_64' && matrix.marker == 'integration' && matrix.partition == 'remainder'"
    assert "if: ${{ " + condition + " }}" in owner
    assert 'shared_managed_owner(ROOT, "linux-x86_64", "integration", "remainder", os.environ["MARKER_SHARD"])' in owner
    assert "if: ${{ steps.shared_managed_owner.outputs.needed == 'true' }}" in step
    assert "continue-on-error: true" in step  # transport only, not execution
    assert "name: java-managed-gc0-linux-x86_64-${{ github.sha }}-${{ github.run_attempt }}" in step
    assert "path: build/pytest-marker-managed-input" in step
    execution = _workflow_step(job, "Execute the complete marker selection with default six workers")
    assert "steps.shared_managed_owner.outputs.needed == 'true' && '--shared-managed-input build/pytest-marker-managed-input'" in execution
    assert "continue-on-error" not in execution
    from scripts.ci_pytest_shards import shard_names, shard_files
    selected = [shard for shard in shard_names("integration") if
                gate.shared_managed_owner(gate.ROOT, "linux-x86_64", "integration", "remainder", shard)]
    assert len(selected) == 1
    assert gate.SHARED_MANAGED_TEST in shard_files(gate.ROOT, selected[0], "integration")
    for platform, marker, partition in (
        ("linux-aarch64", "integration", "remainder"),
        ("linux-x86_64", "not integration", "all"),
        ("linux-x86_64", "integration", "pressure"),
        ("linux-x86_64", "integration", "bootstrap"),
    ):
        assert not gate.shared_managed_owner(gate.ROOT, platform, marker, partition, "")


def test_shared_managed_marker_admission_uses_existing_stage1_identity(tmp_path, monkeypatch):
    from scripts import ci_validation_java_managed as managed

    bundle = tmp_path / "bundle"
    bundle.mkdir()
    (bundle / "manifest.json").write_text("inert manifest fixture")
    source = {"commit": "a" * 40, "clean_commit": True, "source_sha256": "b" * 64}
    lease = {"sha": source["commit"], "run_attempt": 1}
    runtime = tmp_path / "archive"
    selected = tmp_path / "managed"
    # This checks wiring, not an actual native artifact or hosted lease.
    state = {"directory": str(selected), "manifest_sha256": "c" * 64, "binding": {}}
    called = []
    def admit(root, directory, native):
        assert directory == selected and root == gate.ROOT
        assert native == {"owner": "same_workflow_stage1_producer", "source": source,
                          "lease": lease, "manifest_sha256": gate.digest(bundle / "manifest.json"),
                          "runtime": str(runtime)}
        called.append(directory)
        return state
    monkeypatch.setattr(managed, "admit", admit)
    monkeypatch.setattr(managed, "prepare_object", lambda *a: pytest.fail("marker worker provisioned"))
    observed, native, updates = gate.admit_shared_managed(selected, source, lease, bundle, runtime)
    assert observed == state and called == [selected]
    assert updates == {"PCC_SHARED_MANAGED_OBJECT": str(selected / managed.OBJECT)}
    observed, _, updates = gate.admit_shared_managed(None, source, lease, bundle, runtime)
    assert observed is None and "PCC_SHARED_MANAGED_OBJECT" not in updates
    assert "missing explicit shared managed input" in updates["PCC_CI_SHARED_MANAGED_INPUT_ERROR"]
    monkeypatch.setattr(managed, "admit", lambda *a: (_ for _ in ()).throw(ValueError("wrong run attempt")))
    observed, _, updates = gate.admit_shared_managed(selected, source, lease, bundle, runtime)
    assert observed is None and "PCC_SHARED_MANAGED_OBJECT" not in updates
    assert updates["PCC_CI_SHARED_MANAGED_INPUT_ERROR"] == "ValueError: wrong run attempt"
