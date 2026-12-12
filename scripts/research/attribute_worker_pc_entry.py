"""Exact runtime instruction attribution for an already-admitted worker PC report.

This read-only host research tool consumes a report created by the existing
worker CPU-PC admission path, its original sample, and the source-matched
Stage1 bundle manifest/runtime archive. GNU ar/nm/objdump are external
*diagnostic readers*, never compiler or execution owners. Counts are sampled
PCs, not instruction frequencies, cycles or proven eliminable work.
"""
from __future__ import annotations

import argparse
from bisect import bisect_right
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path
import re
import subprocess
import tempfile


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def _require(ok, message):
    if not ok:
        raise ValueError(message)


def _entry_counts(instructions, start, size, offsets):
    """Require every sample on an actual boundary; classify only a prefix."""
    _require(all(0 <= x < size and start+x in instructions for x in offsets),
             'sample is not an exact instruction boundary')
    prefix = set()
    zero = set()
    for address in sorted(x for x in instructions if start <= x < start+size):
        op = instructions[address]
        if op.split()[0].startswith(('j', 'call', 'ret', 'loop')):
            break
        prefix.add(address-start)
        if re.search(r'^mov\w*\s+\$0x0,.*\(%r(?:bp|sp)\)', op):
            zero.add(address-start)
    return {'samples': len(offsets), 'entry_linear_samples': sum(x in prefix for x in offsets),
            'entry_zero_store_samples': sum(x in zero for x in offsets)}


def _admitted_inputs(report, raw_sample, manifest, archive):
    _require(report.get('schema') in ('pcc.worker-cpu-pc-asm-report.v2', 'pcc.worker-cpu-pc-report.v1')
             and report.get('status') == 'ok' and not report.get('capture_censored')
             and not report.get('ambiguous_pcs') and not report.get('unknown_pcs'),
             'report is not a complete unique admitted sample')
    _require(_sha(raw_sample) == report['sample_sha256'], 'sample digest differs')
    lines = raw_sample.splitlines(); header = json.loads(lines[0]); pcs = [int(x) for x in lines[1:]]
    _require(header.get('schema') == 'pcc.worker-cpu-pc.v1' and header.get('status') == 'ok'
             and header.get('dropped') == 0 and header.get('count') == len(pcs) == report['counts']['stored']
             and report['counts']['unique'] == len(pcs)
             and all(report['counts'].get(k, 0) == 0 for k in ('ambiguous', 'unmapped_rx', 'outside_rx', 'dropped'))
             and header.get('phase_complete') is True, 'sample count/status differs')
    _require(header['compiler_image_sha256'] == report['compiler_sha256']
             and header['source_commit'] == report['source']['commit']
             and header['source_sha256'] == report['source']['source_sha256']
             and header['module'] == report['module'] and header['phase'] == report['phase']
             and header['pid'] == report['pid'] and header['index'] == report['index']
             and header['period_ns'] == report['period_ns'] and header['capacity'] == report['capacity']
             and header['manifest_sha256'] == (report.get('manifest_sha256') or report['input_sha256']['manifest']),
             'sample owner differs')
    _require(manifest.get('schema') == 'pcc.ci-stage1-bundle.v2'
             and manifest['producer'] == report['producer']
             and manifest['source']['commit'] == report['source']['commit']
             and manifest['source']['source_sha256'] == report['source']['source_sha256']
             and manifest['files'][manifest['paths']['compiler']]['sha256'] == report['compiler_sha256'],
             'Stage1 bundle identity differs')
    runtime = manifest['files'][manifest['paths']['runtime']]
    _require(len(archive) == runtime['size'] and _sha(archive) == runtime['sha256'],
             'runtime archive bytes differ from Stage1 bundle')
    rows = sorted(report['unique_functions'], key=lambda x: x['function']['start'])
    starts = [r['function']['start'] for r in rows]
    _require(all(r['function']['start'] < r['function']['end'] and
                 (i == 0 or rows[i-1]['function']['end'] <= r['function']['start'])
                 for i, r in enumerate(rows)), 'admitted unique ranges overlap')
    groups = defaultdict(list)
    for pc in pcs:
        i = bisect_right(starts, pc)-1
        _require(i >= 0 and pc < rows[i]['function']['end'], 'sample does not match admitted function')
        groups[i].append(pc-rows[i]['function']['start'])
    _require(all(len(groups[i]) == row['samples'] for i,row in enumerate(rows)), 'admitted counts differ')
    return rows, groups


def _inspect_member(path, section):
    symbols = defaultdict(list)
    for line in subprocess.check_output(['objdump','-t',str(path)],text=True).splitlines():
        m = re.match(r'^([0-9a-f]+)\s+.*?\bF\s+(\S+)\s+([0-9a-f]+)\s+(.+)$',line)
        if m and m[2] == section:
            symbols[m[4]].append((int(m[1],16),int(m[3],16)))
    instructions = {}
    for line in subprocess.check_output(['objdump','-dw','-j',section,str(path)],text=True).splitlines():
        m = re.match(r'\s*([0-9a-f]+):\s+(?:[0-9a-f]{2}\s+)+\s*(\S.*)$',line)
        if m: instructions[int(m[1],16)] = m[2]
    return symbols,instructions


def attribute(report, raw_sample, manifest, archive_path):
    archive_path = Path(archive_path)
    _require(archive_path.stat().st_size <= 512*1024*1024, 'runtime archive exceeds diagnostic bound')
    rows, groups = _admitted_inputs(report,raw_sample,manifest,archive_path.read_bytes())
    names = subprocess.check_output(['ar','t',str(archive_path)],text=True).splitlines()
    _require(len(names)==len(set(names)), 'runtime archive has duplicate member names')
    results=[]; nonruntime=0; members={}; parsed={}
    with tempfile.TemporaryDirectory(prefix='pcc-entry-pc-') as directory:
        for i,row in enumerate(rows):
            f=row['function']; offsets=groups[i]
            match=re.search(r'\.a\(([^()]+)\)$',f['origin_label'])
            if not match:
                nonruntime+=len(offsets);continue
            name=match[1];_require(name in names and Path(name).name==name, 'invalid runtime origin member')
            if name not in members:
                data=subprocess.check_output(['ar','p',str(archive_path),name]);p=Path(directory)/name;p.write_bytes(data)
                members[name]=(_sha(data),p)
            digest,p=members[name]
            _require(digest==f['origin_sha256'], 'runtime origin bytes differ: '+name)
            section=f['section_name']; key=(name,section)
            if key not in parsed:parsed[key]=_inspect_member(p,section)
            symbols,instructions=parsed[key];size=f['end']-f['start'];candidates=[x for x in symbols[f['name']] if x[1]==size]
            _require(len(candidates)==1,'ambiguous/missing exact runtime symbol: '+f['name'])
            counts=_entry_counts(instructions,candidates[0][0],size,offsets)
            results.append({'function':f['name'],'member':name,'origin_sha256':digest,**counts})
    totals={k:sum(r[k] for r in results) for k in ('samples','entry_linear_samples','entry_zero_store_samples')}
    _require(totals['samples']+nonruntime==report['counts']['stored'],'runtime/nonruntime totals differ')
    return {'schema':'pcc.worker-entry-pc.v1','scope':'Exact origin bytes and sampled instruction boundaries; straight-line prefix is not necessarily removable prologue. No speed or cycle claim.',
            'source':report['source'],'sample_sha256':report['sample_sha256'],'runtime_sha256':manifest['files'][manifest['paths']['runtime']]['sha256'],
            'total_samples':report['counts']['stored'],'nonruntime_samples':nonruntime,'runtime':totals,
            'functions':sorted(results,key=lambda r:(-r['entry_linear_samples'],r['function']))}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--report',required=True,type=Path);p.add_argument('--sample',required=True,type=Path)
    p.add_argument('--stage1-manifest',required=True,type=Path);p.add_argument('--runtime-archive',required=True,type=Path)
    args=p.parse_args(); print(json.dumps(attribute(json.loads(args.report.read_text()),args.sample.read_bytes(),json.loads(args.stage1_manifest.read_text()),args.runtime_archive),indent=2))


if __name__=='__main__': main()
