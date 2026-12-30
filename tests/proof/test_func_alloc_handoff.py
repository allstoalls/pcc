"""The actual fresh FUNC allocation and counted-root handoff composition."""
from __future__ import annotations

import ast
from pathlib import Path
import subprocess
import sys

from pcc.proof import extract_fixed_func_alloc, extract_root_handoff

PROOF=Path(extract_fixed_func_alloc.__file__).parent


def test_exact_allocation_and_handoff_projections():
    assert (PROOF/'fixed_func_alloc_source.py').read_text()==extract_fixed_func_alloc.translate()
    assert (PROOF/'root_handoff_source.py').read_text()==extract_root_handoff.translate()


def test_a_caller_token_cannot_also_be_counted_after_handoff(tmp_path):
    # A benign false proof postcondition only. One incoming owned token
    # cannot remain in both the caller and the new registered root.
    path=PROOF/'func_alloc_handoff.py'
    text=path.read_text()
    declaration=next(node for node in ast.parse(text).body
                     if isinstance(node,ast.FunctionDef) and node.name=='owner_location_after')
    lines=text.splitlines(keepends=True)
    body=''.join(lines[declaration.lineno-1:declaration.end_lineno])
    old='slot_count(Link(Null()),cell(committed(n,b,o),At(b,o),0),x)'
    assert body.count(old)==1
    body=body.replace(old,'slot_count(Link(At(n.next,0)),cell(committed(n,b,o),At(b,o),0),x)')
    changed=tmp_path/'false-caller-owner.py'
    changed.write_text(''.join(lines[:declaration.lineno-1])+body+''.join(lines[declaration.end_lineno:]))
    # The unchanged project kernel must reject the exact changed theorem,
    # not fail on imports, time out or hit its resource guard.
    checker="""import sys
from pathlib import Path
from pcc.proof.session import CheckError, Session
try:
    Session()._check_source('<false caller token>', 'pcc.proof.func_alloc_handoff',
                            Path(sys.argv[1]).read_text())
except CheckError as error:
    assert error.path == '<false caller token>'
    assert int(sys.argv[2]) <= error.line <= int(sys.argv[3])
    print('rejected the changed theorem')
else:
    raise AssertionError('false caller-token theorem accepted')
"""
    result=subprocess.run([sys.executable,'-c',checker,str(changed),str(declaration.lineno),
                           str(declaration.end_lineno)],cwd=PROOF.parents[1],
                          capture_output=True,text=True,timeout=600)
    assert (result.returncode,result.stdout,result.stderr)==(0,'rejected the changed theorem\n',''),(
        result.returncode,result.stdout,result.stderr)


def check_missing_owner_dependency(directory):
    """Refuse a whole-group omission in the already checked full signature."""
    from tests.proof.closure_support import read_json,digest

    manifest=read_json(directory/'manifest.json')
    missing='pcc.proof.func_alloc_handoff.new_owner_token'
    dependent='pcc.proof.func_alloc_handoff.owner_location_after'
    missing_index=next(g['index'] for g in manifest['groups'] if missing in g['names'])
    dependent_index=next(g['index'] for g in manifest['groups'] if dependent in g['names'])
    assert manifest['groups'][missing_index]['names']==[missing]
    assert missing_index in manifest['groups'][dependent_index]['dependencies']
    entry=next(e for e in manifest['entries'] if dependent_index in e['indices'])
    assert missing_index in entry['indices']
    source=directory/(entry['name']+'.certificate')
    assert digest(source.read_bytes())==entry['certificate_sha256']
    lines=source.read_text().splitlines(keepends=True)
    indices=[i for i,line in enumerate(lines) if line.startswith('functions ') and
             missing in line.split()[2::4]]
    assert len(indices)==1 and lines[indices[0]].split()[2::4]==[missing]
    assert lines[-1].strip()==f'end {entry["declarations"]}'
    lines.pop(indices[0])
    lines[-1]=f'end {entry["declarations"]-1}\n'
    changed=directory/'missing-new-owner-token.certificate'
    changed.write_text(''.join(lines))
    rejected=subprocess.run([sys.executable,'-m','pcc.proof.recheck',str(changed)],
                            capture_output=True,text=True,timeout=600)
    assert rejected.returncode==1 and f'{dependent}: {missing} is not declared' in rejected.stderr,(
        rejected.returncode,rejected.stderr)
