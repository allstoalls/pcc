"""Explicit, selected singleton native worker CPU-PC diagnostic.

The independently verified launcher owns executable/source/input identity and
terminal success. This producer only validates the local selection and shape,
keeps the raw buffer alive through native restoration, and publishes completed
frontend-generation samples. It is never imported by an ordinary OFF worker.
"""
import json
import os
import sys

from pcc.extern import c_int64, extern
from pcc.unsafe import load_i64, process_exit, stack_alloc

_start = extern('pcc_worker_cpu_sampler_start', (c_int64, c_int64, c_int64), c_int64)
_stop = extern('pcc_worker_cpu_sampler_stop', (), c_int64)
_dropped = extern('pcc_worker_cpu_sampler_dropped', (), c_int64)
_PREFIX = 'PCC_PROFILE_WORKER_CPU_PC'
_CAPACITY = 8192
_PERIOD_NS = 2000000
_ASM_PERIOD_NS = 20000000
_ASM_BACKEND_PERIOD_NS = 40000000


def _canonical_path(path):
    return (isinstance(path, str) and bool(path) and os.path.isabs(path)
            and os.path.normpath(path) == path and not os.path.islink(path)
            and not any(ch in path for ch in ('\x00', '\r', '\n', '\t')))


def _hex(value, size):
    return len(value) == size and all(ch in '0123456789abcdef' for ch in value)


def _exists(path):
    return os.path.exists(path) or os.path.islink(path)


def prepare_request(manifest_path, manifest, *, native, ordinary, timing, handoff, target):
    """Only the private ordinary V4 singleton worker may opt in."""
    if os.environ.get(_PREFIX, '') != '1':
        return None
    if (not native or not ordinary or not timing or handoff
            or target not in ('x86_64-unknown-linux-gnu', 'amd64-linux-gnu')
            or manifest.get('job_kind') != 'codegen'
            or manifest.get('checkpoint_root')
            or manifest.get('closed_young_proof') is not None
            or manifest.get('ir_scaffold_mode') != 'on'):
        return None
    indices = manifest['assigned_indices']
    modules = manifest['module_names']
    if len(indices) != 1:
        return None
    index = indices[0]
    if index < 0 or index >= len(modules):
        return None
    module = modules[index]
    if (not module or any(ch in module for ch in ('\x00', '\r', '\n', '\t'))
            or module != os.environ.get(_PREFIX + '_MODULE', '')
            or str(index) != os.environ.get(_PREFIX + '_INDEX', '')
            or manifest_path != os.environ.get(_PREFIX + '_MANIFEST', '')
            or not _canonical_path(manifest_path)):
        return None
    kind = os.environ.get(_PREFIX + '_OUTPUT_KIND', 'PCO')
    if kind not in ('PCO', 'ASM'):
        return None
    phase = os.environ.get(_PREFIX + '_PHASE', 'frontend_generate')
    if phase != 'frontend_generate' and not (phase == 'backend_call' and kind == 'ASM'):
        return None
    if kind == 'ASM' and (module != 'pcc.frontends.python.codegen.class_gen'
                          or os.environ.get('PCC_DIRECT_INDEXED_NATIVE_OBJECT', '') != '0'):
        return None
    ir_dir = manifest['ir_dir']
    if not _canonical_path(ir_dir) or not os.path.isdir(ir_dir):
        return None
    image = os.environ.get(_PREFIX + '_IMAGE_SHA256', '')
    commit = os.environ.get(_PREFIX + '_SOURCE_COMMIT', '')
    source = os.environ.get(_PREFIX + '_SOURCE_SHA256', '')
    manifest_digest = os.environ.get(_PREFIX + '_MANIFEST_SHA256', '')
    if not (_hex(image, 64) and _hex(commit, 40) and _hex(source, 64) and _hex(manifest_digest, 64)):
        return None
    # read_manifest strips the schema from its result. Check only this bounded
    # local prefix; independent launch admission hashes the complete V4 wire.
    try:
        with open(manifest_path, 'r', encoding='utf-8') as stream:
            prefix = stream.read(128)
        if not prefix.startswith('pcc.frontends.python.codegen_worker.v4\n'):
            return None
    except Exception:
        return None
    pid = os.getpid()
    return {'schema': 'pcc.worker-cpu-pc.v1', 'module': module, 'index': index,
            'pid': pid, 'phase': phase,
            'period_ns': (_ASM_BACKEND_PERIOD_NS if phase == 'backend_call' else
                          (_ASM_PERIOD_NS if kind == 'ASM' else _PERIOD_NS)),
            'capacity': _CAPACITY, 'count': 0, 'dropped': 0,
            'compiler_image_sha256': image, 'source_commit': commit,
            'source_sha256': source, 'manifest_sha256': manifest_digest,
            'status': 'ok', 'phase_complete': True, 'ir_dir': ir_dir, 'asm': kind == 'ASM'}


def _fatal(status):
    # The sampler's restoration could not be established. Returning to the
    # ordinary worker (even unwinding a Python exception) would be unsafe.
    while True:
        process_exit(status)


def _publish(request, buffer, count, dropped):
    if dropped < 0 or (dropped != 0 and count != _CAPACITY):
        return
    filename = ('worker-cpu-pc-' + str(request['index']) + '-'
                + str(request['pid']) + '.samples')
    final = os.path.join(request['ir_dir'], filename)
    partial = final + '.partial'
    if _exists(final) or _exists(partial):
        return
    # Validate before publication. The raw signed word must represent a
    # positive canonical native PC, and there are at most 8192 entries.
    lines = []
    index = 0
    while index < count:
        pc = load_i64(buffer, index * 8)
        if pc <= 0:
            return
        lines.append(str(pc) + '\n')
        index = index + 1
    header = dict(request)
    header.pop('ir_dir')
    header.pop('asm')
    header['count'] = count
    header['dropped'] = dropped
    try:
        with open(partial, 'x', encoding='utf-8') as stream:
            stream.write(json.dumps(header) + '\n')
            stream.write(''.join(lines))
        # Exclusive private output directory belongs to the launch owner.
        # Do not replace another publication even on an unexpected collision.
        if not _exists(final):
            os.replace(partial, final)
    except Exception:
        # A partial never qualifies. Preserve prior artifacts and the normal
        # compilation result; there is no second sample attempt.
        return


def generate_sampled(codegen, request):
    """Hold the original raw stack buffer across start/generate/stop."""
    buffer = stack_alloc(65536)
    period_ns = _ASM_PERIOD_NS if request['asm'] else _PERIOD_NS
    started = _start(buffer, _CAPACITY, period_ns)
    if started < -15 or started > 0:
        _fatal(71)
    if started != 0:
        return codegen._generate_initial_module()
    completed = False
    count = -1
    try:
        generated = codegen._generate_initial_module()
        completed = True
    finally:
        count = _stop()
        if count != -3 and (count < 0 or count > _CAPACITY):
            _fatal(71)
    if completed and count >= 0:
        try:
            dropped = _dropped()
            _publish(request, buffer, count, dropped)
        except Exception:
            # The interval is already restored; a diagnostic allocation or
            # output failure must not turn a successful generation into ERR.
            pass
    return generated


def generate_asm_sampled(codegen, request):
    return generate_sampled(codegen, request)


def backend_asm_sampled(module, stack_map_plans_out, phase_timing, request):
    """Sample only the original indexed ASM emitter, never a second pass."""
    from pcc.backend.target_objects import emit_indexed_assembly

    buffer = stack_alloc(65536)
    started = _start(buffer, _CAPACITY, _ASM_BACKEND_PERIOD_NS)
    if started < -15 or started > 0:
        _fatal(71)
    if started != 0:
        return emit_indexed_assembly(
            module, optimize=True, stack_map_plans_out=stack_map_plans_out,
            phase_timing=phase_timing,
        )
    completed = False
    count = -1
    try:
        generated = emit_indexed_assembly(
            module, optimize=True, stack_map_plans_out=stack_map_plans_out,
            phase_timing=phase_timing,
        )
        completed = True
    finally:
        count = _stop()
        if count != -3 and (count < 0 or count > _CAPACITY):
            _fatal(71)
    if completed and count >= 0:
        try:
            dropped = _dropped()
            _publish(request, buffer, count, dropped)
        except Exception:
            pass
    return generated


def mark_asm_zero(request):
    """Only the original direct capture's exact zero-fallback result qualifies."""
    try:
        basename = ('worker-cpu-pc-' + str(request['index']) + '-'
                    + str(request['pid']) + '.samples')
        sample = os.path.join(request['ir_dir'], basename)
        if not os.path.isfile(sample):
            return
        with open(sample + '.asm-zero', 'x', encoding='utf-8') as stream:
            stream.write('0\n')
    except Exception:
        pass
