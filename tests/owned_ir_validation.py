"""Validate test IR through the same owned parser and verifier as emission."""

import re
from collections import Counter

from pcc.backend.self_backend_parse import parse_self_backend_module
from pcc.backend.self_backend_verify import verify_parsed_module


def verify_ir_text(text, *, progress=None):
    """Keep the public parse/verify route; optionally report phase boundaries."""
    text = str(text)
    if not re.search(r'^\s*target\s+triple\s*=', text, re.MULTILINE):
        from pcc.frontends.python.pipeline_targets import host_target_triple

        text = 'target triple = "' + host_target_triple() + '"\n' + text
    if progress is not None:
        progress("parse", "started")
    module = parse_self_backend_module(text)
    if progress is not None:
        progress("parse", "complete")
        progress("verify", "started")
    verify_parsed_module(module)
    if progress is not None:
        progress("verify", "complete")
    return module


_BUNDLE_SECTION = re.compile(r"^; ---- module: ([A-Za-z_][\w.]*) ----$", re.M)
_BUNDLE_DEFINITION = re.compile(r'^define[^\n]*@"?([A-Za-z_][\w.$]*)"?\(', re.M)


def verify_ir_bundle(text, *, target, progress=None):
    """Verify every module in a compiler emit-llvm bundle in its own namespace.

    The producer concatenates independent LLVM modules with explicit section
    markers; it does not merge their local globals or type contexts. Flattening
    them into one parser input would either reject legitimate local names or
    bind a later function to another module's constant. Use the same strict
    owned parser/verifier for every original section and keep the full function
    census. External definitions still share one linker namespace.
    """
    text = str(text)
    markers = list(_BUNDLE_SECTION.finditer(text))
    assert markers and not text[:markers[0].start()].strip(), "invalid IR bundle prefix"
    names = tuple(match.group(1) for match in markers)
    assert len(names) == len(set(names)), "duplicate IR bundle module"
    definitions = Counter()
    public = {}
    for index, match in enumerate(markers):
        end = markers[index + 1].start() if index + 1 < len(markers) else len(text)
        section = text[match.end():end]
        triples = re.findall(r'^\s*target\s+triple\s*=\s*"([^"]+)"', section, re.M)
        assert triples == [target], (names[index], "invalid module target declaration", triples)
        callback = None if progress is None else (
            lambda phase, state: progress(names[index], phase, state))
        module = verify_ir_text(section, progress=callback)
        assert module.triple == target, (names[index], module.triple, target)
        observed = Counter(function.name for function in module.functions)
        assert observed == Counter(_BUNDLE_DEFINITION.findall(section)), (
            names[index], "owned parser omitted or duplicated a definition")
        definitions.update(observed)
        exported = [function.name for function in module.functions if function.is_global]
        exported.extend(global_.name for global_ in module.globals_
                        if not global_.is_internal and global_.initializer)
        for symbol in exported:
            assert symbol not in public, ("duplicate public IR definition", symbol,
                                          public.get(symbol), names[index])
            public[symbol] = names[index]
        del module
    assert definitions == Counter(_BUNDLE_DEFINITION.findall(text)), "incomplete IR bundle census"
    return names, definitions


# The last is a COFF header: the x86-64 machine, then a section count.
_OBJECT_MAGICS = (b"\x7fELF", b"\xcf\xfa\xed\xfe", b"\x64\x86")


def emits_declared_target_object(text):
    """Emit TEXT for the target triple it declares; True for a native object.

    Standalone code generation declares the host triple, so a module built on
    macOS cannot be emitted for x86_64 Linux. The emission check is the same
    on every host.
    """
    from pcc.backend.owned_object_emit import emit_owned_object

    declared = re.search(r'^\s*target\s+triple\s*=\s*"([^"]+)"', str(text), re.MULTILINE)
    assert declared is not None, "module declares no target triple"
    return emit_owned_object(text, declared.group(1)).startswith(_OBJECT_MAGICS)
