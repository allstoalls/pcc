"""One explicit Stage2 class_gen ASM sample owned by the native resource pool.

No worker is scheduled or retried here. The original scheduler's observed
process exit and final resource report are the authority for terminal success.
The host stage owner must independently bind this evidence to image/source/map.
"""
import hashlib
import json
import os

from pcc.frontends.python.pipeline_frontend_workers import read_worker_manifest

_PREFIX = 'PCC_STAGE2_WORKER_CPU_ASM'
_SAMPLE = 'PCC_PROFILE_WORKER_CPU_PC'
_MODULE = 'pcc.frontends.python.codegen.class_gen'
MAX_CAPTURE_BYTES = 128 * 1024 * 1024


def _hex(text, size):
    return len(text) == size and all(ch in '0123456789abcdef' for ch in text)


def _path(path):
    return (bool(path) and os.path.isabs(path) and os.path.normpath(path) == path
            and os.path.realpath(path) == path
            and not any(ch in path for ch in ('\0', '\n', '\r', '\t')))


def _exists(path):
    return os.path.exists(path) or os.path.islink(path)


def _settings(vector):
    result = {}
    for item in vector:
        pair = item.split('=', 1)
        if len(pair) == 2:
            result[pair[0]] = pair[1]
    return result


def prepare(tasks, specs, *, native):
    """Cold opt-in only; no source/image hash or file copy at normal entry."""
    try:
        directory = os.environ.get(_PREFIX + '_DIR', '')
        if not native or not directory or not _path(directory) or _exists(directory):
            return None
        phase = os.environ.get(_PREFIX + '_PHASE', 'frontend_generate')
        if phase not in ('frontend_generate', 'backend_call'):
            return None
        image = os.environ.get(_PREFIX + '_IMAGE', '')
        image_sha = os.environ.get(_PREFIX + '_IMAGE_SHA256', '')
        commit = os.environ.get(_PREFIX + '_SOURCE_COMMIT', '')
        source_sha = os.environ.get(_PREFIX + '_SOURCE_SHA256', '')
        if (not _path(image) or not _hex(image_sha, 64)
                or not _hex(commit, 40) or not _hex(source_sha, 64)):
            return None
        selected = -1
        state = None
        for position in range(len(tasks)):
            task = tasks[position]
            if task.get('diagnostic_phase') != 'codegen' or task.get('diagnostic_modules') != [_MODULE]:
                continue
            if selected != -1:
                return None
            selected = position
            argv, vector = specs[position]
            env = _settings(vector)
            if (len(argv) != 3 or argv[:2] != [image, '--pcc-python-multi-codegen-worker']
                    or env.get('PCC_DIRECT_INDEXED_NATIVE_OBJECT') != '0'
                    or env.get('PCC_DIRECT_INDEXED_KERNEL_EMIT') != '1'
                    or env.get('PCC_PY_FRONTEND_WORKER_TIMING') != '1'
                    or env.get(_SAMPLE, '') not in ('', '0')
                    or not _path(argv[2])):
                return None
            manifest_path = argv[2]
            with open(manifest_path, 'r', encoding='utf-8') as stream:
                if stream.readline() != 'pcc.frontends.python.codegen_worker.v4\n':
                    return None
            manifest = read_worker_manifest(manifest_path)
            assigned = manifest['assigned_indices']
            if (manifest['job_kind'] != 'codegen' or len(assigned) != 1
                    or assigned != task.get('diagnostic_indices')
                    or manifest['ir_scaffold_mode'] != 'on'
                    or manifest.get('checkpoint_root')
                    or manifest.get('closed_young_proof') is not None):
                return None
            index = assigned[0]
            if index < 0 or index >= len(manifest['module_names']) or manifest['module_names'][index] != _MODULE:
                return None
            paths = [manifest_path, manifest['src_paths'][index],
                     os.path.join(manifest['ast_dir'], 'module_' + str(index) + '.json'),
                     manifest['exports_path']]
            hashes = str(task.get('source_identity', '')).split('|')
            if len(hashes) != 4 or not all(_hex(h, 64) for h in hashes) or not all(_path(p) for p in paths):
                return None
            ir_dir = manifest['ir_dir']
            result = manifest['result_path']
            if not _path(ir_dir) or not _path(result):
                return None
            state = {'directory': directory, 'image': image, 'image_sha256': image_sha,
                     'source_commit': commit, 'source_sha256': source_sha, 'phase': phase,
                     'position': position, 'index': index, 'argv': list(argv),
                     'paths': paths, 'hashes': hashes, 'ir_dir': ir_dir, 'result': result,
                     'token': '', 'pid': 0, 'attempted': False, 'refused': False}
        return state
    except Exception:
        return None


def bind_start(state, position, argv, vector, token, retries):
    """Attach sample selection only to one first, already-admitted attempt."""
    # No capture env may flow into any child pool.
    clean = [entry for entry in vector if not entry.startswith(_PREFIX + '_')]
    if state is None or state['position'] != position:
        return clean
    if state['attempted'] or retries != 0 or argv != state['argv'] or not _hex(token, 64):
        state['refused'] = True
        return clean
    state['attempted'] = True
    state['token'] = token
    # The parent already owns source identities from production admission.
    values = {'': '1', '_MODULE': _MODULE, '_INDEX': str(state['index']),
              '_MANIFEST': state['paths'][0], '_IMAGE_SHA256': state['image_sha256'],
              '_SOURCE_COMMIT': state['source_commit'], '_SOURCE_SHA256': state['source_sha256'],
              '_MANIFEST_SHA256': state['hashes'][0], '_OUTPUT_KIND': 'ASM'}
    if state['phase'] == 'backend_call':
        values['_PHASE'] = state['phase']
    clean = [entry for entry in clean if not entry.startswith(_SAMPLE + '_') and not entry.startswith(_SAMPLE + '=')]
    for suffix in values:
        clean.append(_SAMPLE + suffix + '=' + values[suffix])
    return clean


def note_started(state, position, pid, token):
    if state is None or state['position'] != position:
        return
    if state['refused'] or not state['attempted'] or token != state['token'] or pid <= 0 or state['pid'] != 0:
        state['refused'] = True
        return
    state['pid'] = pid


def _copy(path, directory, name, remaining):
    if not _path(path) or not os.path.isfile(path):
        raise ValueError('missing or aliased original capture input')
    expected = os.path.getsize(path)
    if expected <= 0 or expected > remaining:
        raise ValueError('capture byte cap exceeded')
    digest = hashlib.sha256()
    count = 0
    with open(path, 'rb') as reader, open(os.path.join(directory, name), 'xb') as writer:
        while True:
            data = reader.read(1024 * 1024)
            if not data:
                break
            count += len(data)
            if count > expected or count > remaining or writer.write(data) != len(data):
                raise ValueError('capture bytes changed')
            digest.update(data)
    if count != expected or os.path.getsize(path) != expected:
        raise ValueError('capture size changed')
    return {'path': path, 'name': name, 'sha256': digest.hexdigest(), 'bytes': count}


def _publish(state, pid):
    index = state['index']
    ir_dir = state['ir_dir']
    artifact = os.path.join(ir_dir, 'module_' + str(index) + '.direct.s')
    basename = 'worker-cpu-pc-' + str(index) + '-' + str(pid) + '.samples'
    sample = os.path.join(ir_dir, basename)
    zero = sample + '.asm-zero'
    result = state['result']
    with open(result, 'r', encoding='utf-8') as stream:
        row = stream.read(8192)
        if stream.read(1):
            return
    fields = row.rstrip('\n').split('\t')
    if (not row.endswith('\n') or '\n' in row[:-1] or len(fields) != 12
            or fields[:5] != ['OK', str(index), _MODULE, '0', '0']
            or fields[6] != os.path.join(ir_dir, 'module_' + str(index) + '.ll')
            or fields[-2:] != ['ASM', artifact]):
        return
    with open(zero, 'r', encoding='utf-8') as stream:
        if stream.read(4) != '0\n':
            return
    with open(sample, 'r', encoding='utf-8') as stream:
        raw = stream.read(1024 * 1024 + 1)
    if len(raw) > 1024 * 1024 or not raw.endswith('\n') or '\r' in raw:
        return
    sample_rows = raw.splitlines()
    if not sample_rows or len(sample_rows[0]) > 4096:
        return
    header = json.loads(sample_rows[0])
    if (header.get('schema') != 'pcc.worker-cpu-pc.v1' or header.get('pid') != pid
            or header.get('module') != _MODULE or header.get('index') != index
            or header.get('manifest_sha256') != state['hashes'][0]
            or header.get('compiler_image_sha256') != state['image_sha256']
            or header.get('source_commit') != state['source_commit']
            or header.get('source_sha256') != state['source_sha256']
            or header.get('status') != 'ok' or header.get('phase_complete') is not True
            or header.get('phase') != state['phase']
            or header.get('period_ns') != (40000000 if state['phase'] == 'backend_call' else 20000000)
            or header.get('capacity') != 8192):
        return
    count = header.get('count')
    dropped = header.get('dropped')
    if (type(count) is not int or type(dropped) is not int
            or count < 0 or count > 8192 or dropped < 0
            or (dropped > 0 and count != 8192) or len(sample_rows) != count + 1):
        return
    for value in sample_rows[1:]:
        if not value or len(value) > 19 or value[0] == '0' or not all(ch in '0123456789' for ch in value):
            return
        if int(value) > 9223372036854775807:
            return
    if os.path.getsize(sample) > 1024 * 1024:
        return
    directory = state['directory']
    os.makedirs(directory, exist_ok=False)
    names = ['worker.manifest', 'source.py', 'ast.json', 'exports.json', 'result.tsv', 'module.direct.s', basename, basename+'.asm-zero']
    paths = state['paths'] + [result, artifact, sample, zero]
    keys = ['manifest', 'source', 'ast', 'exports', 'result', 'artifact', 'sample', 'fallback']
    remaining = MAX_CAPTURE_BYTES
    files = {}
    for i in range(len(paths)):
        record = _copy(paths[i], directory, names[i], remaining)
        remaining -= record['bytes']
        if i < 4 and record['sha256'] != state['hashes'][i]:
            return
        files[keys[i]] = record
    terminal = {'schema': 'pcc.worker-cpu-pc-asm-terminal.v1', 'status': 'ok',
                'module': _MODULE, 'index': index, 'pid': pid, 'coordinator_pid': os.getpid(),
                'attempt_token': state['token'], 'argv': state['argv'], 'returncode': 0,
                'artifact_kind': 'ASM', 'compiler_image_sha256': state['image_sha256'],
                'source_commit': state['source_commit'], 'source_sha256': state['source_sha256'],
                'files': files}
    if state['phase'] == 'backend_call':
        terminal['schema'] = 'pcc.worker-cpu-pc-asm-terminal.v2'
        terminal['phase'] = state['phase']
    partial = os.path.join(directory, 'terminal.json.partial')
    final = os.path.join(directory, 'terminal.json')
    with open(partial, 'x', encoding='utf-8') as stream:
        stream.write(json.dumps(terminal) + '\n')
    if not _exists(final):
        os.replace(partial, final)


def retire(state, position, pid, token):
    """Call only after owned poll(0) and verified final resource-token report."""
    if (state is None or state['position'] != position or state['refused']
            or not state['attempted'] or state['pid'] != pid or state['token'] != token):
        return
    state['refused'] = True
    try:
        _publish(state, pid)
    except Exception:
        # Diagnostic refusal/IO cannot replace the ordinary result.
        pass
