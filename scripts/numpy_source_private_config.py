"""Bounded host-PCC private NumPy configuration proof, never Meson/native acceptance.

The independent source lane has no runtime admission. A caller may opt in
only with a source/config/target-matched archive; no build or replacement
archive is provisioned here. Optional accepted syntax is not a capability
claim. The original scalar/no-external-LAPACK options are explicit.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time
from unittest.mock import patch

from scripts.numpy_private_config_plan import fallback_witness, macro_header, plan
from scripts.numpy_source_config import host_supported, render_command

PRIVATE_TEMPLATE = "numpy/_core/config.h.in"
CPU_TEMPLATE = "meson_cpu/main_config.h.in"
# 134 programs are compiled, linked and run one after another.
PROOF_SECONDS = 300
TARGET = "x86_64-unknown-linux-gnu"


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def source_sha(source):
    return hashlib.sha256(source.encode()).hexdigest()


def _name(index, probe):
    return f"{index:03d}-" + re.sub(r"[^A-Za-z0-9_]", "_", probe["name"])


def admission(archive):
    from pcc.tools.runtime_archive_provenance import codegen_checksum
    from pcc.driver.bootstrap_cache_identity import bootstrap_source_sha256
    from tests.owned_runtime_c_fixture import admitted_runtime

    # The explicit path is passed to the ordinary strict verifier, never
    # interpreted as a caller-authored admission or used to provision pcc1.
    verified = admitted_runtime(archive)
    return {"archive_sha256": sha(verified), "archive": str(verified),
            "manifest_sha256": sha(str(verified) + ".provenance.json"),
            "codegen_sha256": codegen_checksum(),
            "bootstrap_source_sha256": bootstrap_source_sha256()}


def _has_external_relocation(obj, name):
    matches = [i for i, s in enumerate(obj.symbols)
               if s.name == name and s.section_index == 0]
    return len(matches) == 1 and any(
        reloc.symbol_index == matches[0] for sec in obj.sections for reloc in sec.relocations)


def _forbidden(*args, **kwargs):
    raise AssertionError("stock private config attempted an external build process")


def _compile_probe(source, path, probe, includes, archive_bytes, start):
    from pcc.backend.elf_x86_64 import link_static_executable, parse_relocatable, parse_static_executable
    from pcc.backend.owned_object_emit import emit_owned_object
    from pcc.driver.project import TranslationUnit
    from pcc.frontends.c.evaluator.c_evaluator import CEvaluator

    path.with_suffix('.c').write_text(source)
    row = {"source_sha256": source_sha(source), "basename": path.name}
    try:
        with patch("subprocess.Popen", _forbidden):
            evaluator = CEvaluator(backend="self", target_triple=TARGET)
            units = evaluator.compile_translation_units(
                [TranslationUnit(path.name + '.c', str(path.with_suffix('.c')), source)],
                use_system_cpp=False, use_compile_cache=False, frontend_opt_level=0,
                include_dirs=includes)
            payload = emit_owned_object(units[0][1], TARGET)
            obj = parse_relocatable(payload)
            path.with_suffix('.o').write_bytes(payload)
            row["object_sha256"] = hashlib.sha256(payload).hexdigest()
            if probe["kind"] in ("function", "builtin"):
                # A successful address probe must actually refer to the target
                # symbol; compiling a constant or an inert declaration is not proof.
                row["external_relocation"] = _has_external_relocation(obj, probe["name"])
                if probe["kind"] == "function" and not row["external_relocation"]:
                    raise ValueError("stock function probe has no exact external relocation")
                image = link_static_executable([start, obj], archives=[archive_bytes])
                parse_static_executable(image)
                path.with_suffix('.elf').write_bytes(image)
                row["image_sha256"] = hashlib.sha256(image).hexdigest()
            row["ok"] = True
    except Exception as error:
        row.update(ok=False, error=str(error), error_type=type(error).__name__)
    return row


def _run_longdouble(source, path, archive, includes):
    from pcc.backend.elf_x86_64 import parse_static_executable
    from tests.owned_runtime_c_fixture import link_c_harness

    text = path.with_suffix('.c')
    text.write_text(source)
    row = {"source_sha256": source_sha(source), "basename": path.name}
    try:
        image = path.with_suffix('.elf')
        link_c_harness(text, image, runtime_archive=archive, extra_include_dirs=includes)
        parse_static_executable(image.read_bytes())
        row["image_sha256"] = sha(image)
        result = subprocess.run([str(image)], capture_output=True, timeout=20)
        row.update(returncode=result.returncode, stdout=result.stdout.decode(), stderr=result.stderr.decode())
        row["ok"] = (result.returncode, result.stdout, result.stderr) == (
            0, b'INTEL_EXTENDED_16_BYTES_LE', b'')
    except Exception as error:
        row.update(ok=False, error=str(error), error_type=type(error).__name__)
    return row


def worker(source, manifest, out, archive, includes):
    """One guarded process performs the entire stock inventory, no external CC."""
    from pcc.backend.elf_x86_64 import emit_relocatable, parse_relocatable
    from pcc.backend.x86_64_asm_driver import assemble_file

    if not host_supported():
        raise ValueError("private config proof requires Linux x86-64")
    proof = plan(source, manifest)
    admitted = admission(archive)
    archive_bytes = Path(admitted['archive']).read_bytes()
    if hashlib.sha256(archive_bytes).hexdigest() != admitted['archive_sha256']:
        raise ValueError("archive changed during admission")
    out.mkdir()
    start = parse_relocatable(emit_relocatable(assemble_file(
        '.intel_syntax noprefix\n.text\n.globl _start\n_start:\n'
        ' call main\n mov edi,eax\n mov eax,60\n syscall\n')))
    rows = []
    for index, probe in enumerate(proof['probes']):
        path = out / _name(index, probe)
        row = {key: value for key, value in probe.items() if key not in ('source', 'fallback', 'macro_symbol')}
        if probe['kind'] == 'run':
            row['first'] = _run_longdouble(probe['source'], path, Path(admitted['archive']), includes)
        else:
            row['first'] = _compile_probe(probe['source'], path, probe, includes, archive_bytes, start)
            if not row['first']['ok'] and 'fallback' in probe:
                row['fallback'] = _compile_probe(probe['fallback'], path.with_name(path.name + '-fallback'),
                                                  fallback_witness(probe), includes, archive_bytes, start)
            if 'macro_symbol' in probe and (row['first']['ok'] or row.get('fallback', {}).get('ok')):
                header = macro_header(probe)
                row['header'] = _compile_probe(header['source'], path.with_name(path.name + '-header'),
                                               header, includes, archive_bytes, start)
        rows.append(row)
        # Keep partial raw evidence even on a mandatory failure, but never
        # emit a qualification receipt until all rows reached a terminal state.
        with (out / 'rows.jsonl').open('a') as stream:
            stream.write(json.dumps(row, sort_keys=True) + '\n')
        if probe['mandatory'] and not (row['first']['ok'] or row.get('fallback', {}).get('ok', False)):
            raise ValueError('required stock private config probe failed: ' + probe['name'])
    if len(rows) != 134 or admission(archive) != admitted or plan(source, manifest) != proof:
        raise ValueError("private config proof inputs changed")
    (out / 'receipt.json').write_text(json.dumps({"admission": admitted, "source_sha256": proof['source_sha256'],
       "rows_sha256": sha(out / 'rows.jsonl')}, sort_keys=True))


def _verified_result(raw, source, work, basename):
    if raw.get('basename') != basename or raw.get('source_sha256') != source_sha(source):
        raise ValueError("stock probe source identity changed")
    stem = work / basename
    if sha(stem.with_suffix('.c')) != raw['source_sha256']:
        raise ValueError("stock probe source bytes changed")
    from pcc.backend.elf_x86_64 import parse_relocatable, parse_static_executable
    obj = None
    if 'object_sha256' in raw:
        payload = stem.with_suffix('.o').read_bytes()
        if hashlib.sha256(payload).hexdigest() != raw['object_sha256']:
            raise ValueError("stock probe object bytes changed")
        obj = parse_relocatable(payload)
    if 'image_sha256' in raw:
        image = stem.with_suffix('.elf')
        if sha(image) != raw['image_sha256']:
            raise ValueError("stock probe image bytes changed")
        parse_static_executable(image.read_bytes())
    if type(raw.get('ok')) is not bool:
        raise ValueError("stock probe lacks a terminal result")
    return obj


def validated_values(proof, rows, work, runtime_include):
    """Re-check the actual raw files; optional raw syntax is kept unqualified."""
    from pcc.backend.elf_x86_64 import STT_TLS, SHF_TLS
    if len(rows) != 134 or len(rows) != len(proof['probes']):
        raise ValueError("incomplete stock private config proof")
    values, facts = {}, []
    for index, (row, probe) in enumerate(zip(rows, proof['probes'])):
        if {k: v for k, v in row.items() if k not in ('first', 'fallback', 'header')} != {
                k: v for k, v in probe.items() if k not in ('source', 'fallback', 'macro_symbol')}:
            raise ValueError("stock probe row differs from plan")
        first = row['first']
        obj = _verified_result(first, probe['source'], work, _name(index, probe))
        successful = first
        if 'fallback' in row:
            if 'fallback' not in probe or first['ok']:
                raise ValueError("unexpected stock fallback result")
            fallback = row['fallback']
            other = _verified_result(fallback, probe['fallback'], work, _name(index, probe) + '-fallback')
            if fallback['ok']:
                successful, obj = fallback, other
        ok = successful['ok']
        if probe['mandatory'] and not ok:
            raise ValueError("mandatory stock private config proof failed")
        fact = {"name": probe['name'], "kind": probe['kind'], "raw_pass": ok, "define": probe.get('define')}
        if ('header' in row) != (ok and 'macro_symbol' in probe):
            raise ValueError("stock macro header inventory differs")
        if 'header' in row:
            header = row['header']
            header_obj = _verified_result(header, probe['macro_symbol'], work, _name(index, probe) + '-header')
            if header['ok'] != (header_obj is not None):
                raise ValueError("stock macro header result lacks matching object evidence")
            fact['python_header_declared'] = header['ok']
        classification = 'stock-probe-failed' if not ok else 'unqualified-raw-acceptance-without-semantic-witness'
        if ok and probe['kind'] == 'run':
            if (successful.get('returncode'), successful.get('stdout'), successful.get('stderr')) != (
                    0, 'INTEL_EXTENDED_16_BYTES_LE', '') or 'image_sha256' not in successful:
                raise ValueError("unqualified stock longdouble result")
            fact['define'] = 'HAVE_LDOUBLE_INTEL_EXTENDED_16_BYTES_LE'
            classification = 'qualified-exact-stock-runtime'
        elif ok and 'macro_symbol' in probe and successful is not first:
            if obj is None or 'image_sha256' not in successful:
                raise ValueError("stock macro query lacks linked executable")
            classification = 'stock-macro-query'
        elif ok and probe['kind'] == 'function':
            if obj is None or not _has_external_relocation(obj, probe['name']) or 'image_sha256' not in successful:
                raise ValueError("stock function proof lacks exact linked external relocation")
            classification = 'qualified-stock-owned-link' if probe.get('define') else 'mandatory-stock-owned-link'
        elif ok and probe['kind'] == 'tls' and obj is not None:
            matches = [s for s in obj.symbols if s.name == 'foo']
            if (len(matches) == 1 and matches[0].type == STT_TLS and matches[0].section_index > 0
                    and obj.sections[matches[0].section_index - 1].flags & SHF_TLS):
                classification = 'qualified-stock-ELF-STT_TLS-SHF_TLS'
        elif ok and probe['kind'] == 'header' and probe['name'] in ('dlfcn.h', 'sys/mman.h'):
            if obj is not None and (runtime_include / probe['name']).is_file():
                classification = 'qualified-stock-real-header'
        fact['classification'] = classification
        if classification.startswith('qualified-') and fact['define']:
            if fact['define'] not in proof['private_template_fields']:
                raise ValueError("proved field absent from stock template")
            values[fact['define']] = 1
        facts.append(fact)
    if sum(r['mandatory'] for r in rows) != 47:
        raise ValueError("mandatory stock proof inventory changed")
    return values, facts


def _validate_headers(private, cpu, proof, values):
    text = private.read_text()
    fields = set(proof['private_template_fields'])
    defined = re.findall(r'^#define ([A-Za-z0-9_]+) ([^\n]+)$', text, re.M)
    undef = re.findall(r'^/\* #undef ([A-Za-z0-9_]+) \*/$', text, re.M)
    if (len(defined) != len(dict(defined)) or dict(defined) != {k: str(v) for k, v in values.items()}
            or set(undef) != fields - set(values) | {'inline'} or '#mesondefine' in text):
        raise ValueError("stock private render differs from proved fields")
    text = cpu.read_text()
    if re.search(r'@[A-Za-z0-9_]+@', text) or re.search(r'^\s*#define NPY_HAVE_', text, re.M):
        raise ValueError("stock scalar CPU render has unexplained features")
    for line in ('#define NPY_WITH_CPU_BASELINE ""', '#define NPY_WITH_CPU_BASELINE_N 0',
                 '#define NPY_WITH_CPU_DISPATCH ""', '#define NPY_WITH_CPU_DISPATCH_N 0'):
        if text.splitlines().count(line) != 1:
            raise ValueError("stock scalar CPU render differs from explicit options")


def produce(source, manifest, out, includes, *, runtime_archive, run, env, cwd,
            timeout, rss_limit, report, interpreter):
    report.update(status='BLOCKED', production_qualified=False, mode='host-PCC/private-config/stock-probe')
    if runtime_archive is None:
        report['reason'] = 'explicit source-matched owned runtime not available in independent source lane'
        return None
    if not host_supported():
        report['reason'] = 'private config proof requires Linux x86-64'
        return None
    work, cfg = out / 'private-config-proofs', out / 'private-config'
    work.mkdir()
    deadline = time.monotonic() + min(timeout, PROOF_SECONDS)
    def remaining():
        seconds = deadline - time.monotonic()
        if seconds <= 0:
            raise TimeoutError('private configuration proof deadline elapsed')
        return seconds
    try:
        proof = plan(source, manifest)
        admitted = admission(runtime_archive)
        report.update(admission=admitted, options=proof['options'], source_sha256=proof['source_sha256'])
        manifest_copy = work / 'source-manifest.json'
        manifest_copy.write_text(json.dumps(manifest, sort_keys=True))
        paths = [str(Path(p).resolve()) for p in includes]
        command = [str(interpreter), '-B', '-m', 'scripts.numpy_source_private_config',
                   '--worker', str(source), str(manifest_copy), str(work / 'probes'), admitted['archive'], *paths]
        report['probes_process'] = run(command, cwd=cwd, env=env, log_path=work / 'probes.log',
                                       timeout=remaining(), rss_limit=rss_limit, native=False)
        probes = work / 'probes'
        receipt = json.loads((probes / 'receipt.json').read_text())
        if receipt != {'admission': admitted, 'source_sha256': proof['source_sha256'],
                       'rows_sha256': sha(probes / 'rows.jsonl')}:
            raise ValueError('private config raw proof receipt mismatch')
        rows = [json.loads(line) for line in (probes / 'rows.jsonl').read_text().splitlines()]
        values, facts = validated_values(proof, rows, probes, cwd / 'pcc/runtime/include')
        report['classifications'] = facts
        rendered = {}
        for template, name, vals in ((PRIVATE_TEMPLATE, 'config.h', values),
                                     (CPU_TEMPLATE, 'npy_cpu_dispatch_config.h', proof['cpu_values'])):
            data = work / (name + '.values.json')
            data.write_text(json.dumps(vals, sort_keys=True))
            original = sha(data)
            output = work / name
            cmd = render_command(source, source / template, output, data, interpreter=interpreter)
            rendered[name] = run(cmd, cwd=cwd, env=env, log_path=work / (name + '.log'),
                                 timeout=remaining(), rss_limit=rss_limit, native=False)
            if sha(data) != original:
                raise ValueError('stock renderer changed configuration data')
        _validate_headers(work / 'config.h', work / 'npy_cpu_dispatch_config.h', proof, values)
        if plan(source, manifest) != proof or admission(runtime_archive) != admitted:
            raise ValueError('private config source or archive changed')
        # One directory rename is the only publication point. A partial
        # candidate stays under the proof work tree, never on include paths.
        published = work / 'validated-include'
        published.mkdir()
        headers = {}
        for name in rendered:
            generated = work / name
            headers[name] = sha(generated)
            generated.rename(published / name)
        if cfg.exists():
            raise ValueError('private include output already exists')
        published.rename(cfg)
        report.update(status='PRIVATE_HEADERS_EMITTED', generated_sha256=headers,
                      values=values, renderers=rendered, receipt_sha256=sha(probes / 'receipt.json'))
        return cfg
    except (OSError, RuntimeError, ValueError, AssertionError, KeyError, TypeError,
            subprocess.CalledProcessError, TimeoutError) as exc:
        report.update(status='BLOCKED', reason=str(exc))
        return None


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--worker', action='store_true', required=True)
    parser.add_argument('source', type=Path)
    parser.add_argument('manifest', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('archive', type=Path)
    parser.add_argument('includes', nargs='+')
    args = parser.parse_args(argv)
    worker(args.source, json.loads(args.manifest.read_text()), args.output, args.archive, args.includes)


if __name__ == '__main__':
    main()
