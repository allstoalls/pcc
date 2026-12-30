"""Standalone certificate closure/partition controls for the roster proof.

This is deliberately test orchestration, not a proof checker or a trusted
import rule. The existing kernel checks the full source, the existing Writer
serializes unchanged whole accepted groups, and the independent checker checks
every standalone certificate from scratch in a fresh process. A partition
checks the *whole* accepted signature, including all prior imported proof
modules; a target suite checks precisely named new obligations and their full
transitive dependencies, with a deliberate missing-dependency refusal.
"""
from __future__ import annotations

import ast
import hashlib
import json
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace

PROOF = Path(__file__).resolve().parents[2] / 'pcc' / 'proof'
EDITIONS = Path(__file__).resolve().parent / 'editions'
NEW_MODULES = ('scheduler_roster_source', 'scheduler_roster', 'scheduler_roster_bridge')
MARKS = 'pcc.proof.collector_roots.marks_handles'
REGISTER = 'pcc.proof.scheduler_roster.register_result'


def digest(data):
    return hashlib.sha256(data).hexdigest()


def write_json(path, value):
    path.write_text(json.dumps(value, indent=2) + '\n', encoding='utf-8')


def read_json(path):
    return json.loads(path.read_text(encoding='utf-8'))


def references_in_terms(roots):
    from pcc.proof.terms import App, Const, Field, Lam, NatLit, Pi, Sort, Var

    found, seen, stack = set(), set(), list(roots)
    while stack:
        term = stack.pop()
        if id(term) in seen:
            continue
        seen.add(id(term))
        if isinstance(term, Const):
            found.add(term.name)
        elif isinstance(term, Field):
            found.add(term.constructor)
        elif isinstance(term, App):
            stack.extend((term.fn, term.arg))
        elif isinstance(term, Lam):
            stack.extend((term.domain, term.body))
        elif isinstance(term, Pi):
            stack.extend((term.domain, term.codomain))
        elif isinstance(term, NatLit):
            found.update(('Nat', 'zero', 'suc'))
        elif not isinstance(term, (Sort, Var)):
            raise TypeError(type(term).__name__)
    return found


def references_in_tree(root):
    from pcc.proof.terms import Leaf, Split, With

    names, terms, stack = set(), [], [root]
    while stack:
        tree = stack.pop()
        if isinstance(tree, Leaf):
            terms.append(tree.body)
        elif isinstance(tree, Split):
            for constructor, sub in tree.branches:
                names.add(constructor)
                stack.append(sub)
        elif isinstance(tree, With):
            terms.extend((tree.scrutinee, tree.motive))
            terms.extend(term for _, term in tree.rebinds)
            stack.append(tree.body)
        else:
            raise TypeError(type(tree).__name__)
    return names | references_in_terms(terms)


class WholeGroups:
    def __init__(self, kernel):
        self.signature = kernel.sig
        self.groups = [tuple(g) for g in kernel.accepted]
        self.owners = {name: i for i, g in enumerate(self.groups) for name in g}
        assert len(self.owners) == sum(map(len, self.groups))
        for name, info in self.signature.constructors.items():
            assert name not in self.owners and info.data in self.owners
            self.owners[name] = self.owners[info.data]
        self.dependencies = []
        self.raw = []
        self.inventory = []
        for i, group in enumerate(self.groups):
            refs, constructors = set(), {}
            if group[0] in self.signature.datas:
                for name in group:
                    data = self.signature.datas[name]
                    constructors[name] = list(data.constructors)
                    refs |= references_in_terms([data.type] + [
                        self.signature.constructors[c].type for c in data.constructors])
                kind = 'families'
            else:
                for name in group:
                    fn = self.signature.functions[name]
                    refs |= references_in_terms([fn.type]) | references_in_tree(fn.tree)
                kind = 'functions'
            assert not refs - self.owners.keys(), (group, refs - self.owners.keys())
            deps = {self.owners[r] for r in refs}
            assert all(d <= i for d in deps), (group, deps)
            self.dependencies.append(deps)
            mask = 1 << i
            for d in deps - {i}:
                mask |= self.raw[d]
            self.raw.append(mask)
            self.inventory.append({'index': i, 'names': list(group), 'kind': kind,
                                   'constructors': constructors, 'dependencies': sorted(deps),
                                   'canonical_group_sha256': digest(self.certificate([i]))})
        self.foundation = 0
        for i, group in enumerate(self.groups):
            if any('.' not in n or n.startswith('pcc.proof.prelude.') for n in group):
                self.foundation |= self.raw[i]
        self.closed = [raw | self.foundation for raw in self.raw]
        self.extra = [(1 << i, len(g)-1) for i,g in enumerate(self.groups) if len(g)>1]
        self.all = (1 << len(self.groups)) - 1

    def certificate(self, indices):
        from pcc.proof.certificate import certificate_lines

        view = SimpleNamespace(sig=self.signature, accepted=[self.groups[i] for i in indices])
        return ('\n'.join(certificate_lines(view))+'\n').encode()

    def indices(self, mask):
        return [i for i in range(len(self.groups)) if mask & (1 << i)]

    def size(self, mask):
        return mask.bit_count() + sum(extra for bit,extra in self.extra if mask & bit)

    def closure(self, indices):
        out = self.foundation
        for i in indices:
            out |= self.closed[i]
        return out

    def checked_indices(self, mask):
        indices = self.indices(mask)
        assert all(all(mask & (1 << dep) for dep in self.dependencies[i]) for i in indices)
        return indices

    def partition(self, target_size=544):
        """Cover every accepted group; the heuristic is only a packing hint.

        A closure larger than the hint is checked whole (and may fail any
        genuine resource guard). It is never dropped or treated as accepted.
        """
        remaining = self.all
        sizes = [self.size(mask) for mask in self.closed]
        ordered = sorted(range(len(self.groups)), key=lambda i: (-sizes[i],i))
        while remaining:
            first = next(i for i in ordered if remaining & (1 << i))
            mask = self.closed[first]
            if self.size(mask) <= target_size:
                for i in ordered:
                    if remaining & (1 << i) and not mask & (1 << i):
                        joined = mask | self.closed[i]
                        if self.size(joined) <= target_size:
                            mask = joined
            assert mask & remaining
            yield self.checked_indices(mask)
            remaining &= ~mask

    def emit(self, directory, name, indices, targets):
        indices = list(indices)
        payload = self.certificate(indices)
        path = directory / (name + '.certificate')
        path.write_bytes(payload)
        assert set(targets) <= set(indices)
        return {'name':name,'indices':indices,'target_indices':sorted(targets),
                'target_names':[n for i in sorted(targets) for n in self.groups[i]],
                'declarations':sum(len(self.groups[i]) for i in indices),
                'certificate_sha256':digest(payload)}


def expected_new_names():
    families, functions, constructors = set(), set(), set()
    for mod in NEW_MODULES:
        prefix = 'pcc.proof.' + mod + '.'
        for node in ast.parse((PROOF / (mod+'.py')).read_text(encoding='utf-8')).body:
            if isinstance(node, ast.FunctionDef):
                functions.add(prefix+node.name)
            elif isinstance(node, ast.ClassDef):
                if any(isinstance(base,ast.Name) and base.id=='Data' for base in node.bases):
                    families.add(prefix+node.name)
                else:
                    constructors.add(prefix+node.name)
    return {'families':sorted(families),'functions':sorted(functions),'constructors':sorted(constructors)}


def export_source(path, directory, mode):
    from pcc.proof.session import Session

    session = Session(roots=[str(EDITIONS)])
    session.check_file(str(path))
    graph = WholeGroups(session.kernel)
    entries = []
    negative = None
    if mode=='all':
        for part, indices in enumerate(graph.partition()):
            entries.append(graph.emit(directory, f'part-{part}', indices, indices))
        assert {i for e in entries for i in e['indices']} == set(range(len(graph.groups)))
    elif mode=='roster':
        direct={i for i,g in enumerate(graph.groups) if any(n.startswith((
            'pcc.proof.scheduler_roster_source.','pcc.proof.scheduler_roster.')) for n in g)}
        bridge={i for i,g in enumerate(graph.groups) if any(n.startswith('pcc.proof.scheduler_roster_bridge.') for n in g)}
        assert direct and bridge and not direct & bridge
        for name,targets in [('direct',direct),('bridge',bridge),('marks',{graph.owners[MARKS]})]:
            entries.append(graph.emit(directory, name, graph.checked_indices(graph.closure(targets)), targets))
        expected=expected_new_names()
        assert {n for e in entries[:2] for n in e['target_names']} == set(expected['families'])|set(expected['functions'])
        omitted=graph.owners[REGISTER]
        assert omitted in entries[1]['indices']
        negative_bytes=graph.certificate([i for i in entries[1]['indices'] if i!=omitted])
        (directory/'missing-dependency.certificate').write_bytes(negative_bytes)
        negative={'omitted_group':omitted,'names':list(graph.groups[omitted]),'sha256':digest(negative_bytes)}
    else:
        raise ValueError(mode)
    sig=graph.signature
    manifest={'mode':mode,'groups':graph.inventory,'entries':entries,
              'full_declarations':sum(map(len,graph.groups)),'full_certificate_sha256':digest(graph.certificate(range(len(graph.groups)))),
              'families':sorted(sig.datas),'functions':sorted(sig.functions),'constructors':sorted(sig.constructors),
              'negative':negative}
    write_json(directory/'manifest.json',manifest)


def record_groups(path):
    """Syntax-only group roster, cross-checked against actual Reader verdict."""
    groups=[]
    for line in path.read_text(encoding='utf-8').splitlines():
        words=line.split();kind=words[0]
        if kind=='data':
            groups.append({'kind':'families','names':[words[1]],'constructors':{words[1]:words[5::2]}})
        elif kind=='families':
            rest=words[3:];names=[];constructors={}
            while rest:
                name,_,count=rest[:3];end=3+2*int(count)
                names.append(name);constructors[name]=rest[3:end:2];rest=rest[end:]
            groups.append({'kind':'families','names':names,'constructors':constructors})
        elif kind=='functions':
            groups.append({'kind':'functions','names':words[2::4],'constructors':{}})
    return groups


def check_entry(directory,name):
    from pcc.proof.recheck import recheck

    manifest=read_json(directory/'manifest.json')
    entry=next(e for e in manifest['entries'] if e['name']==name)
    path=directory/(name+'.certificate')
    assert digest(path.read_bytes())==entry['certificate_sha256']
    groups=[manifest['groups'][i] for i in entry['indices']]
    assert record_groups(path)==[{k:g[k] for k in ('kind','names','constructors')} for g in groups]
    chosen=set(entry['indices'])
    assert all(set(g['dependencies'])<=chosen for g in groups)
    assert set(entry['target_indices'])<=chosen
    families=set();functions=set();constructors=set();order=[]
    for g in groups:
        for n in g['names']:
            order.append(n)
            if g['kind']=='families':
                families.add(n);constructors.update(g['constructors'][n]);order.extend(g['constructors'][n])
            else:
                functions.add(n)
    with path.open(encoding='utf-8') as handle:
        reader=recheck(handle)
    checker=reader.checker
    assert set(checker.families)==families and set(checker.functions)==functions and set(checker.makers)==constructors
    assert checker.order==order and reader.declarations==entry['declarations']==len(families|functions)
    write_json(directory/(name+'.accepted.json'),{'families':sorted(families),'functions':sorted(functions),'constructors':sorted(constructors),'declarations':reader.declarations,'accepted_order':order,'target_names':entry['target_names']})


def run_checked(path,directory,mode):
    """The kernel and each independent check live in separate child processes."""
    directory.mkdir(parents=True,exist_ok=True)
    prefix=[sys.executable,'-m','tests.proof.closure_support']
    def run(args):
        result=subprocess.run(args,capture_output=True,text=True,timeout=600)
        assert result.returncode==0,(args,result.stdout,result.stderr)
    run(prefix+['export',str(path),str(directory),mode])
    manifest=read_json(directory/'manifest.json')
    for entry in manifest['entries']:
        run(prefix+['check',str(directory),entry['name']])
    union={k:set() for k in ('families','functions','constructors')}
    covered=set();targets=set()
    for entry in manifest['entries']:
        receipt=read_json(directory/(entry['name']+'.accepted.json'))
        for key in union:union[key].update(receipt[key])
        covered.update(entry['indices']);targets.update(receipt['target_names'])
    if mode=='all':
        assert covered==set(range(len(manifest['groups'])))
        assert all(union[key]==set(manifest[key]) for key in union)
        assert len(union['families']|union['functions'])==manifest['full_declarations']
    else:
        expected=expected_new_names()
        prefixes=tuple('pcc.proof.'+module+'.' for module in NEW_MODULES)
        assert all({n for n in union[key] if n.startswith(prefixes)}==set(expected[key]) for key in union)
        assert targets==set(expected['families'])|set(expected['functions'])|{MARKS}
        negative=directory/'missing-dependency.certificate'
        assert digest(negative.read_bytes())==manifest['negative']['sha256']
        rejected=subprocess.run([sys.executable,'-m','pcc.proof.recheck',str(negative)],capture_output=True,text=True,timeout=600)
        assert rejected.returncode==1 and f'{REGISTER} is not declared' in rejected.stderr,(rejected.returncode,rejected.stderr)
    write_json(directory/'verified-union.json',{'mode':mode,'families':sorted(union['families']),'functions':sorted(union['functions']),'constructors':sorted(union['constructors']),'covered_indices':sorted(covered),'target_names':sorted(targets),'distinct_declarations':len(union['families']|union['functions'])})


if __name__=='__main__':
    if sys.argv[1]=='export':
        export_source(Path(sys.argv[2]),Path(sys.argv[3]),sys.argv[4])
    elif sys.argv[1]=='check':
        check_entry(Path(sys.argv[2]),sys.argv[3])
    else:
        raise ValueError(sys.argv[1])
