import hashlib
import json

import pytest

from scripts.research.attribute_worker_pc_entry import _admitted_inputs, _entry_counts


def test_entry_prefix_counts_only_actual_instruction_boundaries():
    rows = {0: 'push %rbp', 1: 'mov %rsp,%rbp', 4: 'movq $0x0,-0x8(%rbp)',
            12: 'cmp $0x0,%rdi', 16: 'jne 20', 18: 'movq $0x0,-0x10(%rbp)'}
    assert _entry_counts(rows, 0, 23, [0, 4, 4, 12, 16, 18]) == {
        'samples': 6, 'entry_linear_samples': 4, 'entry_zero_store_samples': 2}
    with pytest.raises(ValueError, match='instruction boundary'):
        _entry_counts(rows, 0, 23, [3])


def fixture():
    h = hashlib.sha256
    archive = b'archive'; compiler='c'*64; source='s'*64; commit='a'*40; worker='b'*64
    header = dict(schema='pcc.worker-cpu-pc.v1', status='ok', dropped=0, count=3,
                  compiler_image_sha256=compiler, source_commit=commit, source_sha256=source,
                  module='unit', phase='backend_call', pid=7, index=2, period_ns=40000000,
                  capacity=8192, phase_complete=True, manifest_sha256=worker)
    raw = (json.dumps(header)+'\n100\n104\n200\n').encode()
    producer = {'sha':commit}; identity={'commit':commit,'source_sha256':source}
    report = dict(schema='pcc.worker-cpu-pc-asm-report.v2', status='ok', capture_censored=False,
                  ambiguous_pcs=[], unknown_pcs=[], sample_sha256=h(raw).hexdigest(),
                  counts={'stored':3,'unique':3,'ambiguous':0,'unmapped_rx':0,'outside_rx':0,'dropped':0},
                  compiler_sha256=compiler, source=identity, producer=producer, module='unit', phase='backend_call',
                  pid=7,index=2,period_ns=40000000,capacity=8192,input_sha256={'manifest':worker},
                  unique_functions=[{'function':{'start':100,'end':110},'samples':2},
                                    {'function':{'start':200,'end':210},'samples':1}])
    manifest = dict(schema='pcc.ci-stage1-bundle.v2', source=identity, producer=producer,
                    paths={'compiler':'pcc1','runtime':'runtime.a'},
                    files={'pcc1':{'sha256':compiler}, 'runtime.a':{'sha256':h(archive).hexdigest(),'size':len(archive)}})
    return report,raw,manifest,archive


def test_entry_attribution_binds_admitted_sample_and_archive():
    report,raw,manifest,archive=fixture()
    rows,groups=_admitted_inputs(report,raw,manifest,archive)
    assert dict(groups)=={0:[0,4],1:[0]}
    with pytest.raises(ValueError,match='archive bytes differ'):
        _admitted_inputs(report,raw,manifest,archive+b'x')
    with pytest.raises(ValueError,match='sample digest differs'):
        _admitted_inputs(report,raw+b'100\n',manifest,archive)
    report['unique_functions'][0]['samples']=1
    with pytest.raises(ValueError,match='admitted counts differ'):
        _admitted_inputs(report,raw,manifest,archive)


def test_entry_attribution_rejects_overlapping_or_censored_report():
    report,raw,manifest,archive=fixture()
    report['unique_functions'][0]['function']['end']=201
    with pytest.raises(ValueError,match='unique ranges overlap'):
        _admitted_inputs(report,raw,manifest,archive)
    report['capture_censored']=True
    with pytest.raises(ValueError,match='complete unique'):
        _admitted_inputs(report,raw,manifest,archive)
