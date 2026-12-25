"""Actual ordinary FUNC allocation with its selected full numeric header.

Reuse the exact previously checked allocator source validation. The one
selected header flag argument and store are numeric in this independent
view; the rest of the translated source is structurally identical to the
prior projected allocation. No general header word or collector semantics.
"""
from __future__ import annotations

import ast
import copy
import hashlib
from pathlib import Path
import re
import sys

from pcc.proof import extract, extract_counted, extract_fixed_func_alloc as alloc
from pcc.proof.extract_root_transfer import normalized, expression

OBJECTS = alloc.OBJECTS
FUNC = alloc.FUNC
ALLOCATOR = alloc.ALLOCATOR
ABI = alloc.ABI
CODEGEN_ABI = alloc.CODEGEN_ABI
ROSTER_SOURCE = alloc.ROSTER_SOURCE
PRIOR = Path(extract.__file__).with_name("fixed_func_alloc_source.py")
HEADER_MAP_SOURCE = Path(extract_counted.__file__)
PRIOR_SHA256 = "926b2fb9aa4e10376728e44d823605ccbcb500885b5d68c30b6deb95b5b17414"
MASK_MAP = {"PY_FLAG_IMMORTAL":0,"PY_FLAG_GC_TRACKED":1,"PY_FLAG_GC_DEALLOCATING":2}
MASK_FUNCTIONS = (("PY_FLAG_IMMORTAL","full_immortal_mask"), ("PY_FLAG_GC_TRACKED","full_tracked_mask"),
                  ("PY_FLAG_GC_DEALLOCATING","full_deallocating_mask"))
ALLOC_NAME = "pcc_gc_alloc_full_numeric"


def require(ok,message):
    if not ok:
        raise ValueError("unsupported ordinary full FUNC header allocation: " + message)


def actual_header_map(path):
    tree=ast.parse(Path(path).read_text())
    rows=[n.value for n in tree.body if isinstance(n,ast.Assign) and len(n.targets)==1 and
          isinstance(n.targets[0],ast.Name) and n.targets[0].id=="HEADER_FLAGS"]
    require(len(rows)==1 and ast.literal_eval(rows[0])==MASK_MAP==extract_counted.HEADER_FLAGS,
            "existing semantic object-header map")
    return MASK_MAP


def exact_full_word_source(allocator,ctor,values):
    size,tag,flags=alloc.fixed_call(ctor,values)
    require((size,tag,flags)==(96,values["PY_TYPE_FUNC"],0),"actual ordinary literal flag argument")
    positions=alloc.source_order(allocator)
    value_stores=[n for n in ast.walk(allocator) if isinstance(n,ast.Name) and n.id=="stored_flags" and
                  isinstance(n.ctx,ast.Store)]
    assignments=[s for s in allocator.body if normalized(s)==alloc.statement("stored_flags: int = flags")]
    require(len(value_stores)==len(assignments)==1 and normalized(allocator.body[positions[5]])==
            alloc.statement("store_i32(obj, PYOBJECTHEADER_FLAGS_OFFSET, stored_flags)"),
            "actual initialized full flag dataflow/store")
    return positions


class OrdinaryFull(alloc.Ordinary):
    def parameter(self,argument):
        if argument.arg=="flags":
            return "Int"
        return super().parameter(argument)


def translated_projection(previous,numeric,flag_offset):
    """Prove by exact source AST comparison which projection was refined.

    Normalizing only the numeric selected parameter/store back to the
    prior semantic header representation must produce its actual checked
    allocator definition, including any duplicated source continuations.
    This is a source-generation correspondence check, not kernel proof.
    """
    old=next(n for n in ast.parse(previous).body if isinstance(n,ast.FunctionDef) and n.name=="pcc_gc_alloc")
    numeric_node=copy.deepcopy(numeric)
    require(numeric_node.name==ALLOC_NAME,"actual numeric allocator name")
    numeric_node.name=old.name
    args=[a for a in numeric_node.args.args if a.arg=="flags"]
    require(len(args)==1 and normalized(args[0].annotation)==expression("Int"),"one actual numeric flag argument")
    args[0].annotation=ast.Name(id="Flags",ctx=ast.Load())
    old_store=expression(f"store(m, obj, {flag_offset}, State(stored_flags))")
    full_store=expression(f"store(m, obj, {flag_offset}, Count(stored_flags))")
    expected=sum(isinstance(s,ast.Call) and normalized(s)==old_store for s in ast.walk(old))
    class Reproject(ast.NodeTransformer):
        replaced=0
        def visit_Call(self,node):
            if normalized(node)==full_store:
                self.replaced+=1
                return ast.parse(f"store(m, obj, {flag_offset}, State(stored_flags))",mode="eval").body
            return self.generic_visit(node)
    reproject=Reproject()
    require(expected>0,"actual prior projected header store")
    projected=reproject.visit(numeric_node)
    require(expected==reproject.replaced and normalized(projected)==normalized(old),
            "exact prior allocator projection except selected full-word representation")
    return expected


def translate(objects=OBJECTS,func=FUNC,allocator=ALLOCATOR,abi=ABI,codegen=CODEGEN_ABI,
              roster=ROSTER_SOURCE,prior=PRIOR,header_map=HEADER_MAP_SOURCE):
    expected_map=actual_header_map(header_map)
    ot,ft,bt=(ast.parse(Path(p).read_text()) for p in (objects,func,abi))
    values=alloc.constants(bt)
    real=alloc.functions(ot)["pcc_gc_alloc"]
    ctor=alloc.functions(ft)["_func_new"]
    exact_full_word_source(real,ctor,values)
    require(all(values[k]>0 and values[k]&(values[k]-1)==0 for k in expected_map),
            "actual semantic masks are positive single bits")
    source=Path(prior).read_bytes()
    require(hashlib.sha256(source).hexdigest()==PRIOR_SHA256 and
            alloc.translate(objects=objects,func=func,allocator=allocator,abi=abi,codegen=codegen,roster=roster)==source.decode("utf-8"),
            "unchanged previously checked allocator source projection")
    fingerprints={n.name:hashlib.sha256(normalized(n).encode()).hexdigest() for n in (real,ctor)}
    doc=ast.get_docstring(ast.parse(source.decode("utf-8"))) or ""
    mapped=re.findall(r"^Global\((\d+)\) is ([A-Za-z_][A-Za-z0-9_]*)\.$",doc,re.M)
    require([int(i) for i,_ in mapped]==list(range(20)) and len({name for _,name in mapped})==20,
            "existing allocator source symbol map")
    module=extract.Module();module.constants=values;module.header={k:values[k] for k in expected_map}
    for _,name in mapped: module.symbol(name)
    # Same actual adjacent preallocation source gate as the prior extractor.
    selected=copy.deepcopy(real)
    selected.body=selected.body[:1]+ast.parse("ordinary_preallocation_gate(size)").body+selected.body[3:]
    selected.name=ALLOC_NAME
    OrdinaryFull(module,selected).write()
    require(len(module.lines)==1 and len(module.globals)==20,"exact full numeric allocator definition and symbols")
    numeric=ast.parse(module.lines[0]).body[0]
    stores=translated_projection(source.decode("utf-8"),numeric,values["PYOBJECTHEADER_FLAGS_OFFSET"])
    header='''"""Actual ordinary FUNC allocation, selected full numeric flag word.

Generated by extract_full_func_header_alloc; the prior source projection
and semantic object-header map are checked, not replaced. Only the selected
full numeric flag representation changes. The ordinary caller provides
zero; fresh cell, preallocation gate and payload-preserving publication
premises are those of the already checked allocation. No other full-word
or tracking path is admitted by the selected theorem.
Actual source AST fingerprints:
''' + "\n".join(f"{name}: {digest}" for name,digest in fingerprints.items()) + '\n' + '\n'.join(
        f"Global({i}) is {name}." for name,i in module.globals.items()) + '\n' + '\n'.join(
        f"Semantic object-header b{expected_map[name]}: {name} = {values[name]}" for name,_ in MASK_FUNCTIONS) + '''
"""
from __future__ import annotations

from pcc.proof.collector_counted_memory import Host, gate, zero
from pcc.proof.fixed_func_alloc_source import func_initial_flags, func_requested_size, func_type_tag
from pcc.proof.memory import Count, Done, Fault, Global, Memory, Null, Out, Ptr, World, bind, is_null, load_number, load_ptr, malloc, store
from pcc.proof.prelude import Tt, Unit
from pcc.proof.runtime import Int, Nat, nonneg


'''
    constants=[(name,values[mask]) for mask,name in MASK_FUNCTIONS]+[("full_flags_offset",values["PYOBJECTHEADER_FLAGS_OFFSET"]),("corresponding_header_store_count",stores)]
    header+="\n\n".join(f"def {name}() -> Nat:\n    return {value}" for name,value in constants)+"\n\n\n"+module.lines[0]
    header+='''

def ordinary_full_func_alloc(w: World,h: Host,m: Memory) -> Out[Ptr]:
    return pcc_gc_alloc_full_numeric(w,h,m,nonneg(func_requested_size()),nonneg(func_type_tag()),nonneg(func_initial_flags()))
'''
    return header.rstrip()+'\n'


if __name__=="__main__":
    sys.stdout.write(translate())
