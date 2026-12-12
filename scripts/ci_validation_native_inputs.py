"""Admit this run's existing Stage1 inputs for native-dependent source lanes; never build."""
from __future__ import annotations

import hashlib
import os
from pathlib import Path

try:
    from . import ci_stage1_bundle as bundle
    from .ci_validation_plan import requires_native_inputs
except ImportError:
    import ci_stage1_bundle as bundle
    from ci_validation_plan import requires_native_inputs


def source_identity():
    try:
        from .bootstrap_platform import source_identity as current
    except ImportError:
        from bootstrap_platform import source_identity as current
    return current()


def verify_runtime(archive):
    from tests.runtime_fixture_provenance import _verified_test_runtime_archive
    return _verified_test_runtime_archive(archive, threads=True)


def digest(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def admit(root, directory, *, domain, lane, platform="linux-x86_64", environ=None):
    """Reuse strict transport admission, then expose only explicit fixture inputs.

    PCC_TEST_COMPILER is deliberately not set: the host-PCC source lane and its
    explicit module/pcc1 parameters must retain their distinct execution owners.
    """
    env = os.environ if environ is None else environ
    if not requires_native_inputs(domain, lane, platform=platform) or directory is None:
        raise ValueError('native-dependent source validation requires an explicit same-run Stage1 bundle')
    return _admit(root, directory, domain=domain, platform=platform, env=env)


def admit_numpy_private_config(root, directory, *, environ=None):
    """Admit this run's Linux Stage1 for the NumPy source frontier.

    Host config probes receive the runtime path. The explicit native object
    check takes the compiler path directly, without setting fixture variables.
    """
    env = os.environ if environ is None else environ
    if directory is None:
        raise ValueError('NumPy private config requires an explicit same-run Stage1 bundle')
    state, _updates = _admit(root, directory, domain='numpy-private-config',
                             platform='linux-x86_64', env=env)
    return state


def _admit(root, directory, *, domain, platform, env):
    if bundle.host_platform() != platform:
        raise ValueError('source native inputs require Linux x86-64' if platform == 'linux-x86_64'
                         else 'source native inputs require macOS arm64')
    if any(env.get(name) for name in (
            'PCC_CURRENT_PCC1', 'PCC_TEST_COMPILER', 'PCC_PLATFORM_TEST_COMPILER', 'PCC_RUNTIME_ARCHIVE',
            'PCC_THREADED_RUNTIME_ARCHIVE', 'PCC_CI_STAGE1_MANIFEST',
            'PCC_CI_STAGE1_MANIFEST_SHA256')):
        raise ValueError('refuse inherited native source-test input overrides')
    if domain in ('rust', 'numpy-private-config') and env.get('PCC_REQUIRE_CURRENT_PCC1'):
        raise ValueError('refuse inherited native source-test input overrides')
    root, directory = Path(root).resolve(strict=True), Path(directory).resolve(strict=True)
    source = source_identity()
    lease = bundle.workflow_lease(env)
    if source.get('commit') != lease['sha'] or source.get('clean_commit') is not True:
        raise ValueError('source native inputs require this clean event revision')
    manifest_path = directory / 'manifest.json'
    manifest_sha = digest(manifest_path)
    manifest = bundle.import_bundle(root, directory, source['commit'], platform, lease)
    if source['source_sha256'] != manifest['source']['source_sha256']:
        raise ValueError('native input compiler/runtime source digest differs')
    runtime = root / manifest['paths']['runtime']
    compiler = root / manifest['paths']['compiler']
    checked_runtime, _provenance = verify_runtime(runtime)
    if checked_runtime != runtime:
        raise ValueError('native input runtime verification selected another archive')
    state = {'source': source, 'lease': lease, 'bundle': str(directory),
             'manifest_sha256': manifest_sha, 'compiler': str(compiler),
             'runtime': str(runtime), 'owner': 'same_workflow_stage1_producer'}
    if platform != 'linux-x86_64':
        state['platform'] = platform
    # Rust integration needs the archive for the real yyjson C ABI, not a
    # substitute executable for the Rust compiler or reference observers.
    # Transport still authenticates the entire producer and rechecks all bytes.
    updates = {'PCC_RUNTIME_ARCHIVE': str(runtime),
               'PCC_NO_AUTO_PCC1': '1', 'PCC_TEST_NO_NATIVE_PROVISIONING': '1',
               'PCC_CI_STAGE1_MANIFEST': str(manifest_path),
               'PCC_CI_STAGE1_MANIFEST_SHA256': manifest_sha}
    if domain not in ('rust', 'numpy-private-config'):
        updates.update(PCC_THREADED_RUNTIME_ARCHIVE=str(runtime),
                       PCC_CURRENT_PCC1=str(compiler), PCC_PLATFORM_TEST_COMPILER=str(compiler),
                       PCC_REQUIRE_CURRENT_PCC1='1')
    return state, updates


def verify_after(root, state):
    """Recheck all transported bytes, receipts and runtime provenance after use."""
    root = Path(root).resolve(strict=True)
    directory = Path(state['bundle']).resolve(strict=True)
    if digest(directory / 'manifest.json') != state['manifest_sha256']:
        raise ValueError('source native input manifest changed during campaign')
    if source_identity() != state['source']:
        raise ValueError('source native input checkout changed during campaign')
    platform = state.get('platform', 'linux-x86_64')
    if bundle.host_platform() != platform:
        raise ValueError('source native input platform changed during campaign')
    manifest = bundle.admit_in_place(root, directory, state['source']['commit'],
                                     platform, state['lease'])
    if manifest['source']['source_sha256'] != state['source']['source_sha256']:
        raise ValueError('source native input digest changed during campaign')
    runtime = root / manifest['paths']['runtime']
    checked_runtime, _provenance = verify_runtime(runtime)
    if str(checked_runtime) != state['runtime']:
        raise ValueError('source native input runtime changed during campaign')
    return state
