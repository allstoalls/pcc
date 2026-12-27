"""Reconstructed source-only stock NumPy configuration inventory, no probe claims."""
import ast,hashlib,re
from pathlib import Path

if not __debug__:
    raise RuntimeError("stock private configuration plan requires structural guards")
PINS={'numpy/_core/meson.build':'439a84eedc976de03dcaf5902d85bfa202a5f0238565ac44fc577435631a87bc','numpy/_core/config.h.in':'d94e33715823f7d3ab94f2c884b0358a6fe188ca4e2168f0f624e2049e69a983','numpy/meson.build':'9365ce53fa629ce9552d60f27e844ae8d586d00dcf16448f7287cc27aa4c4bce','meson.options':'0d9c9027b3dfacea6b446b04cf99031165f0716a87d9bee249349ea83d7c5783','vendored-meson/meson/mesonbuild/compilers/mixins/clike.py':'98edd10882878b80fc1ee2430be5d7dcac014771de2cf86e1cdfcf2d87164748','vendored-meson/meson/mesonbuild/build.py':'ba35b5fc2736642d391014fbdd32a117564e449c3244f979d1559dfc73942460','vendored-meson/meson/mesonbuild/utils/universal.py':'4c0672a7c4ea270bd4393d1a361b526a730a2c0a65789c2fcac67430b23c267a','numpy/_core/feature_detection_stdio.h':'70b19e346335f7dbd77939da90501f42e42ad7be109e9a2d07c8a550ebb21316','numpy/_core/feature_detection_misc.h':'4f521f59f9bb09d754e077970ffa9ed08695f84f49028273b0bf454795b8466b','meson_cpu/meson.build':'910959ed10e37c34ebcdaa9ba458cac4f3f588962d99e062a2e4150bb2d83174','meson_cpu/main_config.h.in':'9488074a59db580cc9ad965be4f6cdcd4e2368f6ce86f95eb22f5a3707f8d5ae'}
OPTIONS={'allow-noblas':True,'blas':'none','lapack':'none','disable-svml':True,'disable-threading':False,'enable-openmp':False,'disable-optimization':False,'cpu-baseline':'none','cpu-dispatch':'none','cpu-baseline-detect':'disabled'}
def read_pinned(source, manifest, name):
    if name not in PINS or manifest['sha256'].get(name) != PINS[name]:
        raise ValueError('private config source pin missing or mismatched: ' + name)
    path = source / name
    if path.is_symlink() or not path.is_file() or not path.resolve().is_relative_to(source.resolve()):
        raise ValueError('private config input must be an original regular file: ' + name)
    payload = path.read_bytes()
    if hashlib.sha256(payload).hexdigest() != PINS[name]:
        raise ValueError('private config source pin mismatch: ' + name)
    return payload

def literal(text,name):
    start=text.index(name+' = [')+len(name+' = ');end=text.index(']',start)+1
    if '\n' in text[start:end]:end=text.index('\n]',start)+2
    return ast.literal_eval(text[start:end])

def fragments(raw):
    tree=ast.parse(raw('vendored-meson/meson/mesonbuild/compilers/mixins/clike.py'))
    def assigned(name,var):
        f=[n for n in ast.walk(tree) if isinstance(n,ast.FunctionDef) and n.name==name];assert len(f)==1
        vals=[n.value for n in f[0].body if isinstance(n,ast.Assign) and len(n.targets)==1 and isinstance(n.targets[0],ast.Name) and n.targets[0].id==var];assert len(vals)==1;return vals[0]
    def c(name,var):v=assigned(name,var);assert isinstance(v,ast.Constant) and isinstance(v.value,str);return v.value
    def joined(v,ctx):
        assert isinstance(v,ast.JoinedStr);o=[]
        for p in v.values:
            if isinstance(p,ast.Constant):o.append(p.value)
            else:assert isinstance(p,ast.FormattedValue) and isinstance(p.value,ast.Name) and p.conversion==-1 and p.format_spec is None;o.append(ctx[p.value.id])
        return ''.join(o)
    return (c('_have_prototype_templ','head')+c('has_function','stubs_fail')+c('_have_prototype_templ','main'),c('has_function','t'),lambda h:joined(assigned('has_header','code'),{'prefix':'','hname':h}),lambda h,s:joined(assigned('has_header_symbol','t'),{'prefix':'','hname':h,'symbol':s}))

def _plan(raw):
    for p in PINS:raw(p)
    text=raw('numpy/_core/meson.build').decode();opt=raw('meson.options').decode();assert all("option('"+k+"'" in opt for k in OPTIONS)
    first,fallback,header,symbol=fragments(raw);probes=[]
    def function(name,prefix,mandatory=False,define=None):
        a={'prefix':prefix,'func':name,'no_includes':'#include' not in prefix,'is_builtin':name.startswith('__builtin_'),'__builtin_':'' if name.startswith('__builtin_') else '__builtin_'}
        probes.append(dict(kind='function',name=name,mandatory=mandatory,define=define,source=first.format(**a),fallback=fallback.format(**a)))
    for name in literal(text,'mandatory_math_funcs'):function(name,'#include <math.h>',True)
    for name in literal(text,'mandatory_complex_math_funcs'):function(name,'#include <complex.h>',True)
    assert "foreach func: ['strtoll', 'strtoull']" in text
    for name in ('strtoll','strtoull'):function(name,'#include <stdlib.h>',True)
    assert len(probes)==46
    for name in literal(text,'c99_complex_funcs'):
        for suffix in ('','f','l'):n=name+suffix;function(n,'#include <complex.h>',False,'HAVE_'+n.upper())
    assert "cc.has_header_symbol('Python.h', macro, dependencies: py_dep)" in text
    for name in literal(text, 'c99_macros'):
        function(name, '#include <math.h>')
        # A successful check triggers another compile in NumPy's build.
        # Neither HAVE_DECL_* nor NPY_HAVE_DECL_* occurs in this template.
        probes[-1]['macro_symbol'] = symbol('Python.h', name)
    for name in literal(text,'optional_file_funcs'):
        if name!='fallocate':probes.append(dict(kind='header-symbol',name='HAVE_'+name.upper(),source=symbol('Python.h','HAVE_'+name.upper()),mandatory=False))
        function(name,'#include "feature_detection_stdio.h"',False,'HAVE_'+name.upper())
    for name in literal(text,'optional_misc_funcs'):function(name,'#include "feature_detection_misc.h"',False,'HAVE_'+name.upper())
    for name in literal(text,'optional_headers'):probes.append(dict(kind='header',name=name,source=header(name),mandatory=False,define='HAVE_'+name.upper().replace('.','_').replace('/','_')))
    prefix=text.split("_strtold_prefix = '''",1)[1].split("'''",1)[0];function('strtold_l',prefix,False,'HAVE_STRTOLD_L')
    tls=text.split('foreach optional_attr: optional_variable_attributes',1)[1];tls1=tls.split("code = f'''",1)[1].split("'''",1)[0];tls2=tls.split("code += '''",1)[1].split("'''",1)[0]
    for attr,name in literal(text,'optional_variable_attributes'):probes.append(dict(kind='tls',name=attr,source=tls1.replace('@attr@',attr)+tls2,mandatory=False,define=name))
    attrs=text.split('foreach attr: optional_function_attributes',1)[1].split("test_code = '''",1)[1].split("'''.format",1)[0]
    for attr,name in literal(text,'optional_function_attributes'):probes.append(dict(kind='attribute',name=attr,source=attrs.replace('@0@',attr),mandatory=False,define='HAVE_ATTRIBUTE_'+name,semantic_required=True))
    intrinsics=text.split('foreach intrin: optional_intrinsics',1)[1].split("code += f'''",1)[1].split("'''",1)[0]
    for name,args,headers,defines in literal(text,'optional_intrinsics'):
        assert not headers and not defines;probes.append(dict(kind='builtin',name=name,source=intrinsics.replace('@func@',name).replace('@func_args@',args),define='HAVE_'+name.upper(),mandatory=False,semantic_required=True))
    start=text.index("longdouble_format = meson.get_compiler('c').run(");end=text.index("''').stdout()",start);source=text[text.index("'''",start)+3:end]
    assert hashlib.sha256(source.encode()).hexdigest()=='584bd910805e07445f35966eda00d91d74cf3a71dc67433acb9a22aa6ecac182';probes.append(dict(kind='run',name='longdouble',source=source,mandatory=True))
    fields=set(re.findall(r'^#mesondefine ([A-Za-z0-9_]+)$',raw('numpy/_core/config.h.in').decode(),re.M));assert len(probes)==134
    for probe in probes:
        if 'macro_symbol' in probe:
            assert all(prefix + probe['name'].upper() not in fields
                       for prefix in ('HAVE_DECL_', 'NPY_HAVE_DECL_'))
    return probes,fields


def macro_header(probe):
    return dict(kind='header-symbol', name=probe['name'], mandatory=False, source=probe['macro_symbol'])


def fallback_witness(probe):
    """Only a stock macro recheck can succeed without a function address."""
    if 'macro_symbol' in probe:
        return dict(probe, kind='builtin')
    return probe

def _cpu_plan(raw):
    stock=raw('meson_cpu/meson.build').decode()
    for token in ("CPU_CONF_PREFIX = 'NPY_'","CPU_CONF_CONFIG = 'npy_cpu_dispatch_config.h'","baseline_detect = get_option('cpu-baseline-detect').enabled()","elif tok == 'NONE'\n      continue","if result.length() > 0\n    parse_result += {opt_name: mod_features.implicit_c(result)}\n  endif","else\n    baseline = {}\nendif","CPU_BASELINE_NAMES = baseline.get('features', [])","CPU_DISPATCH_NAMES = []\nforeach fet_obj : parse_result['cpu-dispatch']","'WITH_CPU_BASELINE': ' '.join(CPU_BASELINE_NAMES)","'WITH_CPU_DISPATCH': ' '.join(CPU_DISPATCH_NAMES)","main_config += {'WITH_CPU_BASELINE_CALL': '\\n'.join(clines)}","main_config += {'WITH_CPU_DISPATCH_CALL': '\\n'.join(clines)}"):assert token in stock,token
    # NONE tokens cause no feature test or implicit closure. Explicit disabled
    # detection prevents auto-appending native/detect. No global CPU flags.
    return {'P':'NPY_','WITH_CPU_BASELINE':'','WITH_CPU_BASELINE_N':0,'WITH_CPU_DISPATCH':'','WITH_CPU_DISPATCH_N':0,'WITH_CPU_BASELINE_CALL':'','WITH_CPU_DISPATCH_CALL':''}


def plan(source: Path, manifest: dict) -> dict:
    """Return authenticated stock probe source plan; no capability claims."""
    inputs = {name: read_pinned(source, manifest, name) for name in PINS}
    try:
        probes, fields = _plan(inputs.__getitem__)
        cpu_values = _cpu_plan(inputs.__getitem__)
    except (AssertionError, KeyError, IndexError, TypeError, ValueError) as error:
        raise ValueError('pinned stock private configuration shape changed') from error
    return dict(mode='SOURCE_ONLY_UNRUN', options=dict(OPTIONS), probes=probes,
                private_template_fields=sorted(fields), cpu_values=cpu_values,
                source_sha256=dict(PINS), production_qualified=False)
