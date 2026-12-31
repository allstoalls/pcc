"""Source/IR-text oracles for the six tar-attribute compiler dependencies.

No compiler or runtime imports. Existing strict symbol checks remain unchanged;
only the two named compiler methods below admit their intended diagnostics.
Consumer IR and real Windows execution stay in test_windows_tar_attributes.
"""

import ast
from collections import Counter
import re


TAR_COMPILER_MODULES = (
    "pcc.backend.pe_x86_64",
    "pcc.frontends.python.codegen.platform_machine_abis",
    "pcc.frontends.python.codegen.unsafe_lowering",
    "pcc.frontends.python.codegen.windows_platform",
    "pcc.frontends.python.pipeline_freestanding",
    "pcc.frontends.python.type_infer",
)
CONSTANT_ONLY_MODULE = TAR_COMPILER_MODULES[1]
_UNSAFE = TAR_COMPILER_MODULES[2]
_WINDOWS = TAR_COMPILER_MODULES[3]
_FREESTANDING = TAR_COMPILER_MODULES[4]
_METHOD_PREFIX = "user_" + _UNSAFE.replace(".", "_") + "_UnsafeIntrinsicMixin_"
MUTATION_METHOD = _METHOD_PREFIX + "_emit_unsafe_file_mutation"
DISPATCH_METHOD = _METHOD_PREFIX + "_emit_unsafe_intrinsic_call"
_POINTER_ARGUMENT_METHOD = _METHOD_PREFIX + "_unsafe_ptr_arg"
# The file operations take their operands through this one, which converts a
# tagged address and leaves everything else to _unsafe_ptr_arg.
_ADDRESS_ARGUMENT = "_unsafe_address_arg"
_ADDRESS_ARGUMENT_METHOD = _METHOD_PREFIX + _ADDRESS_ARGUMENT
_PLATFORM_TEXT_METHOD = _METHOD_PREFIX + "_target_sys_platform_text"

# The approved source branch is deliberately frozen rather than reconstructed
# from the candidate. This check alone is not emitted-code evidence.
_UTIME_BRANCH = '''
if intrinsic == "utime_file":
    self._unsafe_expect_arity(intrinsic, expr, 2)
    if self._target_sys_platform_text() not in ("darwin", "linux"):
        raise NotImplementedError(
            "pcc.unsafe.utime_file supports owned Windows/Linux and Darwin libSystem"
        )
    path = self._unsafe_address_arg(expr.args[0])
    times = self._unsafe_address_arg(expr.args[1])
    function = self._declare_external_function("utime", _I32, [_CSTR, _CSTR])
    raw = self.builder.call(function, [path, times], name=self._fresh("unsafe.utime_file.i32"))
    return self.builder.sext(raw, _I64, name=self._fresh("unsafe.utime_file"))
'''
_WINDOWS_BRANCH = '''
if self._target_sys_platform_text() == "win32":
    from pcc.frontends.python.codegen.windows_platform import handles, emit
    if handles(intrinsic):
        return emit(self, intrinsic, expr)
'''
_MUTATION_DIAGNOSTICS = (
    "pcc.unsafe.open_file supports Darwin libSystem and Linux x86_64 raw syscalls",
    "pcc.unsafe.rename_file supports Darwin libSystem and Linux x86_64 raw syscalls",
    "pcc.unsafe.chmod_file supports Darwin libSystem and Linux x86_64 raw syscalls",
    "pcc.unsafe.utime_file supports owned Windows/Linux and Darwin libSystem",
    "pcc.unsafe.symlink_file supports Darwin libSystem and Linux raw syscalls",
    "pcc.unsafe.utimens_file supports Darwin libSystem and Linux raw syscalls",
    "pcc.unsafe.sync_file supports Darwin libSystem and Linux x86_64 raw syscalls",
    "pcc.unsafe internal intrinsic family mismatch",
)
_DEFINITION = re.compile(
    r'^define(?P<header>[^\n]*)@"?(?P<symbol>[A-Za-z_][\w.$]*)"?'
    r'\((?P<args>[^\n]*)\)[^\n]*\{\n(?P<body>.*?)^\}', re.M | re.S,
)
_GLOBAL = re.compile(r'^@(?P<symbol>"[^"]+"|[\w.$]+)\s*=\s*(?P<value>[^\n]+)', re.M)


def _reference(symbol):
    return r'@"?' + re.escape(symbol) + r'"?(?![\w.$])'


def _definition(section, symbol):
    matches = [match for match in _DEFINITION.finditer(section) if match.group("symbol") == symbol]
    assert len(matches) == 1, (symbol, "missing/duplicate definition")
    match = matches[0]
    assert "@" not in match.group("header"), (symbol, "ambiguous header")
    assert not re.search(r'^define\b', match.group("body"), re.M)
    assert "strict.nolib" not in match.group("body")
    assert not re.search(r'@"?py_cpy_', match.group("body"))
    return match


def _call(body, symbol):
    assert re.search(r'\bcall\b[^\n]*' + _reference(symbol) + r'\(', body), symbol


def _literal_symbols(section, value):
    encoded = ''.join('\\' + format(byte, '02X') for byte in value.encode()) + '\\00'
    symbols = {'@' + match.group('symbol').strip('"') for match in _GLOBAL.finditer(section)
               if 'c"' + encoded + '"' in match.group('value')}
    assert symbols, value
    return symbols


def _literal(section, body, value):
    symbols = _literal_symbols(section, value)
    # Static item arrays (constant tuple/aggregate tables the body builds
    # from) may hold the literal object. Only immutable constants qualify.
    constants = [('@' + match.group('symbol').strip('"'), match.group('value'))
                 for match in _GLOBAL.finditer(section)
                 if re.match(r'(?:\w+\s+)*constant\b', match.group('value'))]
    holders, pending = set(symbols), set(symbols)
    while pending:
        found = {symbol for symbol, value_text in constants if symbol not in holders
                 and any(re.search(_reference(held[1:]), value_text) for held in pending)}
        holders |= found
        pending = found
    assert any(re.search(_reference(symbol[1:]), body) for symbol in holders), value
    return symbols


_TOKEN = re.compile(r'[@%](?:"[^"]+"|[A-Za-z_.$][\w.$]*|\d+)')


def _tokens(text):
    return {token[0] + token[1:].strip('"') for token in _TOKEN.findall(text)}


def _arguments(text):
    # LLVM arguments can contain constant GEP expressions and aggregate types.
    depth, quoted, start, parts = 0, False, 0, []
    for index, char in enumerate(text):
        if char == '"':
            quoted = not quoted
        elif not quoted:
            if char in '([{<':
                depth += 1
            elif char in ')]}>':
                depth -= 1
            elif char == ',' and depth == 0:
                parts.append(text[start:index].strip())
                start = index + 1
    parts.append(text[start:].strip())
    return parts if parts != [''] else []


def _zero_gep_source(instruction):
    match = re.fullmatch(r'getelementptr\s+(?:inbounds\s+)?(.*)', instruction)
    if match is None:
        return None
    text = match[1].strip()
    if text.startswith('(') and text.endswith(')'):
        text = text[1:-1]
    parts = _arguments(text)
    if (len(parts) < 3 or not re.fullmatch(r'ptr\s+[@%](?:"[^"]+"|[\w.$]+)', parts[1])
            or not all(re.fullmatch(r'i(?:32|64)\s+0', part) for part in parts[2:])):
        return None
    return _tokens(parts[1])


def _fused_local_root_reads(section, body):
    """Recognize only the fused_protocol_pass null-safe local root read.

    This is a value read from a proven local pointer slot, not a general
    select/phi identity or an address alias for stores. The null arm is the
    immutable null word supplied by that pass, never another object's root.
    """
    definitions = [match.group('value') for match in _GLOBAL.finditer(section)
                   if match.group('symbol').strip('"') == '.pcc.gc.null.slot']
    if definitions != ['internal constant ptr null']:
        return {}
    local = r'%[A-Za-z0-9_.$]+'
    pattern = re.compile(
        r'^ *' + r'(?P<value>' + local + r')\.pcc\.null = icmp eq ptr (?P<slot>' + local + r'), null\n'
        r' *' + r'(?P=value)\.pcc\.slot = select i1 (?P=value)\.pcc\.null, ptr @\.pcc\.gc\.null\.slot, ptr (?P=slot)\n'
        r' *' + r'(?P=value) = load ptr, ptr (?P=value)\.pcc\.slot$', re.M,
    )
    assignments = Counter(re.findall(r'^ *(' + local + r') = ', body, re.M))
    allocas = Counter(re.findall(r'^ *(' + local + r') = alloca ptr$', body, re.M))
    reads = {}
    for match in pattern.finditer(body):
        value, slot = match.group('value'), match.group('slot')
        if allocas[slot] != 1:
            continue
        if any(assignments[name] != 1 for name in (slot, value, value + '.pcc.null', value + '.pcc.slot')):
            continue
        reads[value] = slot
    return reads


class _Flow:
    """Small fail-closed identity-flow oracle, not a general LLVM verifier.

    Only pointer copies and the exact owned root operations below propagate
    identities. Calls never inherit arbitrary operand identities. Whole IR is
    still checked by the pre-existing verifier; these edges establish binding.
    """
    def __init__(self, body, *, exact_addresses=False, fused_root_reads=None):
        self.calls, self.edges = [], {}
        casts = []
        for line in body.splitlines():
            assigned = re.match(r'\s*(%[^=]+?)\s*=\s*(.*)', line)
            result = next(iter(_tokens(assigned[1])), None) if assigned else None
            instruction = assigned[2] if assigned else line.strip()
            # The callee may follow an explicit function type: call ptr (ptr) @f(...).
            call = re.search(
                r'\bcall\s+(?:\w+\s+)*(?:\([^()]*\)\s*)?(@(?:"[^"]+"|[\w.$]+))\((.*)\)', instruction,
            )
            if call:
                callee = call[1][1:].strip('"')
                args = _arguments(call[2])
                self.calls.append((result, callee, args, instruction))
            if result and re.match(r'(?:getelementptr|bitcast)\b', instruction):
                sources = _tokens(instruction)
                if exact_addresses and instruction.startswith('getelementptr '):
                    sources = _zero_gep_source(instruction) or set()
                elif exact_addresses:
                    cast = re.fullmatch(r'bitcast\s+ptr\s+([@%](?:"[^"]+"|[\w.$]+))\s+to\s+ptr', instruction)
                    sources = _tokens(cast[1]) if cast else set()
                self._edge(result, sources)
                if instruction.startswith('bitcast ') or (exact_addresses and sources):
                    casts.append((result, sources))
            if result and instruction.startswith('load ptr, ptr '):
                self._edge(result, {'*' + token for token in _tokens(instruction)})
            store = re.match(r'store ptr (.*), ptr (.*)', instruction)
            if store:
                for destination in _tokens(store[2]):
                    self._edge('*' + destination, _tokens(store[1]))
        for result, callee, args, _line in self.calls:
            if callee in ('pcc_gc_store_root', 'pcc_gc_store_root_take') and len(args) == 2:
                for destination in _tokens(args[0]):
                    self._edge('*' + destination, _tokens(args[1]))
            elif callee in ('pcc_gc_root_copy_lease', 'pcc_gc_root_copy_borrowed_lease',
                            'pcc_gc_root_move') and len(args) == 2:
                for destination in _tokens(args[0]):
                    self._edge('*' + destination, {'*' + token for token in _tokens(args[1])})
            elif (callee == 'pcc_gc_root_copy_local' and len(args) == 3
                  and args[2] in ('i64 0', 'i64 1')):
                # The private-root copy retains the exact source value.
                for destination in _tokens(args[0]):
                    self._edge('*' + destination, {'*' + token for token in _tokens(args[1])})
            elif callee in ('pcc_gc_load_ptr', 'pcc_gc_load_borrowed_ptr') and len(args) == 2 and result:
                self._edge(result, {'*' + token for token in _tokens(args[1])})
            elif ((callee == 'pcc_gc_take_pinned_slot' and len(args) == 2)
                  or (callee == 'pcc_gc_take_slot' and len(args) == 1)) and result:
                # Compiled code takes through pcc_gc_take_slot; runtime
                # modules still use pcc_gc_take_pinned_slot (item 2 (d)).
                self._edge(result, {'*' + token for token in _tokens(args[0])})
            elif callee in ('pcc_gc_retain', 'pcc_gc_resolve_owned_ptr') and len(args) == 1 and result:
                # Retain/resolution of an owned value preserves object identity.
                self._edge(result, _tokens(args[0]))
        if fused_root_reads:
            for value, slot in fused_root_reads.items():
                self._edge(value, {'*' + slot})
        # Address aliases also name the same root contents.
        for destination, sources in tuple(self.edges.items()):
            if not destination.startswith('*'):
                for source in sources:
                    if not source.startswith('*'):
                        self._edge('*' + destination, {'*' + source})
        # A bitcast is the same address, so a root stored through it is the
        # source's content as well. Offsetting GEPs stay one-directional.
        for destination, sources in casts:
            for source in sources:
                self._edge('*' + source, {'*' + destination})

    def _edge(self, destination, sources):
        self.edges.setdefault(destination, set()).update(sources)

    def ancestors(self, argument, *, rooted=False):
        pending = list(_tokens(argument))
        if rooted:
            pending = ['*' + token for token in pending]
        seen = set()
        while pending:
            token = pending.pop()
            if token not in seen:
                seen.add(token)
                pending.extend(self.edges.get(token, ()))
        return seen

    def reaches(self, argument, identities, *, rooted=False):
        return bool(self.ancestors(argument, rooted=rooted) & identities)


def _single_assignments(body):
    assigned = {}
    for line in body.splitlines():
        match = re.match(r'\s*(%[^=]+?)\s*=\s*(.*)', line)
        if match:
            tokens = _tokens(match[1])
            if len(tokens) == 1:
                assigned[next(iter(tokens))] = match[2]
    return assigned


def _loaded_method_self_flag(body, flow, argument, slot):
    """Require the exact null-test of this load_method's out_self slot."""
    assigned = _single_assignments(body)
    flag = _tokens(argument)
    if len(flag) != 1:
        return False
    extension = re.fullmatch(r'zext i1 (.+) to i64', assigned.get(next(iter(flag)), ''))
    if extension is None:
        return False
    condition = _tokens(extension[1])
    if len(condition) != 1:
        return False
    comparison = re.fullmatch(r'icmp ne ptr (.+), null', assigned.get(next(iter(condition)), ''))
    if comparison is None:
        return False
    return flow.reaches(comparison[1], {'*' + token for token in _tokens(slot)})


def _loaded_method_receiver_slot(body, flow, argument, receiver, slot):
    """Require the receiver's own root, or null when out_self stayed empty."""
    assigned = _single_assignments(body)
    selected = _tokens(argument)
    if len(selected) != 1:
        return False
    choice = re.fullmatch(r'select i1 (.+), ptr (.+), ptr null', assigned.get(next(iter(selected)), ''))
    if choice is None:
        return False
    condition = _tokens(choice[1])
    if len(condition) != 1:
        return False
    test = re.fullmatch(r'icmp ne i64 (.+), 0', assigned.get(next(iter(condition)), ''))
    return (test is not None and _loaded_method_self_flag(body, flow, test[1], slot)
            and flow.reaches(receiver, {'*' + token for token in _tokens(choice[2])}))


def _dynamic_attribute_call(section, body, attribute, *, receiver=None):
    flow = _Flow(body)
    names = _literal_symbols(section, attribute)
    for result, callee, args, _line in flow.calls:
        if (result and callee in ('py_obj_getattr', 'py_obj_load_method') and len(args) >= 2
                and flow.reaches(args[1], names)
                and (receiver is None or flow.reaches(args[0], receiver))):
            for _output, sink, operands, _ in flow.calls:
                if (callee == 'py_obj_load_method' and len(args) == 3
                        and sink == 'py_obj_call_loaded_method' and len(operands) == 4
                        and flow.reaches(operands[0], {result})
                        and flow.reaches(operands[1], flow.ancestors(args[0]))
                        and _loaded_method_self_flag(body, flow, operands[3], args[2])):
                    return result
                if (callee == 'py_obj_load_method' and len(args) == 3
                        and sink == 'py_obj_call_loaded_method_owned_roots' and len(operands) == 5
                        and flow.reaches(operands[0], {result}, rooted=True)
                        and _loaded_method_receiver_slot(body, flow, operands[1], args[0], args[2])):
                    return result
                if (sink in ('py_obj_call', 'py_obj_call_method', 'py_obj_call_method_kwargs',
                             'py_obj_call_slots', 'py_obj_call_slots_sync') and operands
                        and flow.reaches(operands[0], {result}, rooted='_slots' in sink)):
                    return result
    raise AssertionError((attribute, 'no bound owned attribute call'))


def _global_root(body, module, table):
    symbol = '.modvar.' + module.replace('.', '_') + '.' + table
    assert re.search(_reference(symbol), body), symbol
    return {'*@' + symbol}


def _table_use(body, identities, *, imported_section=None):
    fused = _fused_local_root_reads(imported_section, body) if imported_section is not None else None
    flow = _Flow(body, fused_root_reads=fused)
    consumers = ('py_set_contains', 'py_obj_contains', 'py_dict_contains', 'py_dict_getitem',
                 'py_obj_getitem', 'py_obj_getitem_i64', 'py_obj_subscript', 'py_obj_subscript_i64',
                 'py_tuple_getitem', 'py_obj_len',
                 'py_tuple_len', 'py_dict_keys', 'py_dict_get', 'py_dict_get_default', 'py_dict_get_default_slots', 'py_obj_iter', 'py_dict_loop_source',
                 'py_dict_update', 'py_dict_update_slots')
    assert any(callee in consumers and any(flow.reaches(arg, identities, rooted=callee.endswith('_slots'))
               for arg in args) for _result, callee, args, _line in flow.calls), 'no bound table operation'


def _imported_table(section, body, module, member):
    flow = _Flow(body)
    modules, members = _literal_symbols(section, module), _literal_symbols(section, member)
    for imported, callee, args, _line in flow.calls:
        if (imported and callee == 'py_compiled_module_import_by_name' and len(args) == 1
                and flow.reaches(args[0], modules)):
            for value, getter, operands, _ in flow.calls:
                if (value and getter in ('py_obj_getattr', 'py_import_member') and len(operands) == 2
                        and flow.reaches(operands[0], {imported}) and flow.reaches(operands[1], members)):
                    _table_use(body, {value}, imported_section=section)
                    return
    raise AssertionError((module, member, 'missing owned import/member consumer'))


def _owned_set_union_results(flow):
    """Prove a fresh set result without making union an identity edge.

    The owned py_obj_or dispatch calls py_set_union only when both actual
    operands are native sets. Every registry constructor must produce a frozen set;
    a generic object OR, one missing operand or an unrelated call cannot do so.
    An owned union is itself a frozen set, so ``a | b | c`` nests. Only the
    outermost union is returned: an inner one lacks the remaining operands.
    """
    constructors = {result for result, callee, args, instruction in flow.calls
                    if result and instruction.startswith('call ptr ')
                    and ((callee == 'py_frozenset_new' and not args)
                         or (callee == 'py_frozenset_from_iterable' and len(args) == 1
                             and args[0].startswith('ptr ')))}

    unions, joined = {}, set()

    def frozen_set_origin(argument):
        pending, seen, origins = list(_tokens(argument)), set(), set()
        while pending:
            value = pending.pop()
            if value in seen:
                continue
            seen.add(value)
            if value in constructors or value in unions:
                origins.add(value)
            elif flow.edges.get(value):
                pending.extend(flow.edges[value])
            else:
                # A constructor somewhere upstream is insufficient if the
                # same root also carries an unknown value or call result.
                return None
        return next(iter(origins)) if len(origins) == 1 else None

    for result, callee, args, instruction in flow.calls:
        if (not result or callee != 'py_obj_or' or len(args) != 2
                or not instruction.startswith('call ptr ')
                or not all(arg.startswith('ptr ') for arg in args)):
            continue
        left = frozen_set_origin(args[0])
        right = frozen_set_origin(args[1])
        if left is None or right is None:
            continue
        # Each operand must bring its own constructors.
        left_sets, right_sets = unions.get(left, {left}), unions.get(right, {right})
        if left_sets.isdisjoint(right_sets):
            unions[result] = left_sets | right_sets
            joined.update((left, right))
    return set(unions) - joined


def _initializer(section, module, tables, require_definition, bodies):
    initializer = '_pcc_py_module_top_' + module.replace('.', '_')
    require_definition(section, initializer, bodies=bodies)
    body = _definition(section, initializer).group('body')
    flow = _Flow(body)
    module_names = _literal_symbols(section, module)
    for table, constructors in tables:
        symbol = '.modvar.' + module.replace('.', '_') + '.' + table
        assert re.search(r'^' + _reference(symbol) + r'\s*=\s*[^\n]*\bglobal ptr\b', section, re.M)
        values = {result for result, callee, _args, _ in flow.calls if result and callee in constructors}
        if module == _UNSAFE and table == 'UNSAFE_INTRINSICS':
            # This registry combines its ordinary names with shared intrinsic
            # metadata. Require the fresh union itself to reach the global: one
            # operand, a partial union or a dormant unrelated one is not enough.
            values = _owned_set_union_results(flow)
        assert values and flow.reaches('@"' + symbol + '"', values, rooted=True), (table, 'unbound construction')
        names = _literal_symbols(section, table)
        assert any(callee == 'py_module_attr_set' and len(args) == 3
                   and flow.reaches(args[0], module_names) and flow.reaches(args[1], names)
                   and flow.reaches(args[2], {'*@' + symbol})
                   for _result, callee, args, _ in flow.calls), (table, 'unbound named publication')
    return initializer, body


def _method_source(source):
    tree = ast.parse(source)
    owner = next(node for node in tree.body if isinstance(node, ast.ClassDef)
                 and node.name == "UnsafeIntrinsicMixin")
    methods = {node.name: node for node in owner.body if isinstance(node, ast.FunctionDef)}
    mutation, dispatch = methods["_emit_unsafe_file_mutation"], methods["_emit_unsafe_intrinsic_call"]
    for method in (mutation, dispatch):
        assert [arg.arg for arg in method.args.args] == ["self", "intrinsic", "expr"]
        assert ast.unparse(method.returns) == "ir.Value"
    expected = ast.dump(ast.parse(_UTIME_BRANCH).body[0], include_attributes=False)
    assert sum(ast.dump(node, include_attributes=False) == expected for node in mutation.body) == 1
    expected = ast.dump(ast.parse(_WINDOWS_BRANCH).body[0], include_attributes=False)
    assert sum(ast.dump(node, include_attributes=False) == expected for node in dispatch.body) == 1
    raises = [node for node in ast.walk(mutation) if isinstance(node, ast.Raise)]
    assert len(raises) == 8
    diagnostics = [node.exc.args[0].value for node in sorted(ast.walk(mutation), key=lambda node: getattr(node, "lineno", 0))
                   if isinstance(node, ast.Raise) and isinstance(node.exc, ast.Call)
                   and isinstance(node.exc.func, ast.Name) and node.exc.func.id == "NotImplementedError"
                   and len(node.exc.args) == 1 and isinstance(node.exc.args[0], ast.Constant)]
    assert tuple(diagnostics) == _MUTATION_DIAGNOSTICS
    expected = ast.dump(ast.parse('raise NotImplementedError(f"unknown pcc.unsafe intrinsic {intrinsic!r}")').body[0],
                        include_attributes=False)
    raises = [node for node in ast.walk(dispatch) if isinstance(node, ast.Raise)]
    assert len(raises) == 1 and ast.dump(raises[0], include_attributes=False) == expected
    return mutation, dispatch


def _exact_address(argument, assignments, symbols, gep_type, pending=()):
    """Resolve static addresses without granting offset GEPs object identity."""
    text = argument.strip()
    if text.startswith('ptr '):
        text = text[4:].strip()
    if re.fullmatch(r'[@%](?:"[^"]+"|[\w.$]+)', text):
        token = next(iter(_tokens(text)))
        if token.startswith('@'):
            return token if token in symbols else None
        if token in pending or token not in assignments:
            return None
        return _exact_address(assignments[token], assignments, symbols, gep_type, (*pending, token))
    cast = (re.fullmatch(r'bitcast\s+(ptr\s+[@%](?:"[^"]+"|[\w.$]+))\s+to\s+ptr', text)
            or re.fullmatch(r'bitcast\s*\(\s*(ptr\s+[@%](?:"[^"]+"|[\w.$]+))\s+to\s+ptr\s*\)', text))
    if cast:
        return _exact_address(cast[1], assignments, symbols, gep_type, pending)
    match = re.fullmatch(r'getelementptr\s+inbounds\s+(.*)', text)
    if match is None:
        return None
    payload = match[1].strip()
    if payload.startswith('(') and payload.endswith(')'):
        payload = payload[1:-1]
    parts = _arguments(payload)
    if (len(parts) != 4 or parts[0] != gep_type
            or not all(re.fullmatch(r'i(?:32|64)\s+0', part) for part in parts[2:])):
        return None
    return _exact_address(parts[1], assignments, symbols, gep_type, pending)


def _binding_origin(flow, argument, origins, *, rooted=False):
    """Require a single known origin, rejecting mixed non-null root contents."""
    pending = list(_tokens(argument))
    if len(pending) != 1:
        return None
    if rooted:
        pending = ['*' + pending[0]]
    seen, found = set(), set()
    while pending:
        token = pending.pop()
        if token in seen:
            continue
        seen.add(token)
        if token in origins:
            found.add(token)
        sources = flow.edges.get(token, ())
        if sources:
            pending.extend(sources)
        elif token not in origins:
            return None
    return next(iter(found)) if len(found) == 1 else None


def _signature_string_objects(globals_by_name, value):
    """Recognize pooled str objects, never equal-text C-string addresses."""
    data = value.encode()
    count = len(data) + 1
    encoded = ''.join('\\' + format(byte, '02X') for byte in data) + '\\00'
    array = r'\[' + str(count) + r'\s+x\s+i8\]'
    layout = r'\{\s*i64,\s*i32,\s*i32,\s*i64,\s*i64,\s*i64,\s*' + array + r'\s*\}'
    payload = (r'\{\s*i64\s+1,\s*i32\s+4,\s*i32\s+1,\s*i64\s+' + str(len(data))
               + r',\s*i64\s+-1,\s*i64\s+-1,\s*' + array + r'\s+c"' + re.escape(encoded) + r'"\s*\}')
    return {name for name, definitions in globals_by_name.items() if len(definitions) == 1
            and re.fullmatch(r'internal\s+(?:global|constant)\s+' + layout + r'\s+' + payload, definitions[0])}


def _static_text_objects(section, value):
    """The immortal str objects that hold exactly this ASCII text."""
    data = value.encode('ascii')
    size = str(len(data))
    encoded = ''.join('\\' + format(byte, '02X') for byte in data) + '\\00'
    pattern = (r'internal\s+global\s+\{ i64, i32, i32, i64, i64, i64, \[(\d+) x i8\] \} \{ i64 1, i32 4, i32 1, i64 '
               + size + r', i64 -1, i64 -1, \[\1 x i8\] c"' + re.escape(encoded) + r'" \}')
    definitions = {}
    for match in _GLOBAL.finditer(section):
        definitions.setdefault('@' + match['symbol'].strip('"'), []).append(match['value'])
    return {name for name, values in definitions.items()
            if len(values) == 1 and re.fullmatch(pattern, values[0].strip())}


def _binding_cstrings(section, value):
    data = value.encode()
    encoded = ''.join('\\' + format(byte, '02X') for byte in data) + '\\00'
    definitions = {}
    for match in _GLOBAL.finditer(section):
        name = '@' + match['symbol'].strip('"')
        definitions.setdefault(name, []).append(match['value'])
    pattern = (r'internal\s+constant\s+\[' + str(len(data) + 1)
               + r'\s+x\s+i8\]\s+c"' + re.escape(encoded) + r'"')
    return {name for name, values in definitions.items()
            if len(values) == 1 and re.fullmatch(pattern, values[0])}


def _static_method_signature_descriptors(section, argument_names=('self', 'intrinsic', 'expr'), *, projected=False,
                                         captures=False):
    """Exact no-default signatures of the admitted unsafe methods.

    The runtime makes the object of such a descriptor once: the marker 8 and
    an empty cell of its own come first. With ``captures`` the object is the
    pair of an empty captures tuple and the signature."""
    globals_by_name = {}
    for match in _GLOBAL.finditer(section):
        name = '@' + match['symbol'].strip('"')
        globals_by_name.setdefault(name, []).append(match['value'])
    assert argument_names in (('self', 'intrinsic', 'expr'), ('self', 'expr'), ('self',))
    count = len(argument_names)
    tag = count * 2 + 1
    words = (4, 11, '__pcc_func_signature_v1__', 4, tag, *argument_names,
             4, tag, *((1,) * count), 4, tag, *((12,) * count), 4, tag, *((10,) * count))
    legacy_words = words
    if projected:
        tail_count = count - 1
        tail_tag = tail_count * 2 + 1
        words = (4, 13, *words[2:], 4, 11, '__pcc_func_signature_v1__',
                 4, tail_tag, *argument_names[1:], 4, tail_tag, *((1,) * tail_count),
                 4, tail_tag, *((12,) * tail_count), 4, tail_tag, *((10,) * tail_count))
    literals = {value: _signature_string_objects(globals_by_name, value)
                for value in words if isinstance(value, str)}
    before = 6 if captures else 2
    words = (8, None, *((4, 5, 4, 1) if captures else ()), *words)
    empty_cells = {name for name, values in globals_by_name.items()
                   if len(values) == 1 and re.fullmatch(r'internal\s+global\s+ptr\s+null', values[0])}
    descriptors = set()
    for name, definitions in globals_by_name.items():
        if len(definitions) != 1:
            continue
        match = re.fullmatch(r'internal\s+constant\s+\[' + str(len(words)) + r' x ptr\]\s+\[(.*)\]', definitions[0])
        if match is None:
            continue
        cells = _arguments(match[1])
        if len(cells) != len(words):
            continue
        valid = True
        for cell, expected in zip(cells, words):
            if expected is None:
                cell_name = re.fullmatch(r'ptr\s+bitcast\s*\(ptr\s+(@(?:"[^"]+"|[\w.$]+))\s+to\s+ptr\)', cell)
                valid = bool(cell_name and next(iter(_tokens(cell_name[1]))) in empty_cells)
            elif isinstance(expected, int):
                valid = bool(re.fullmatch(r'ptr\s+inttoptr\s*\(i64\s+' + str(expected) + r'\s+to\s+ptr\)', cell))
            else:
                # Object leaves point at the object header, not its byte data.
                leaf = (re.fullmatch(r'ptr\s+(@(?:"[^"]+"|[\w.$]+))', cell)
                        or re.fullmatch(r'ptr\s+bitcast\s*\(ptr\s+(@(?:"[^"]+"|[\w.$]+))\s+to\s+ptr\)', cell))
                valid = bool(leaf and next(iter(_tokens(leaf[1]))) in literals[expected])
            if not valid:
                break
        if valid and projected:
            # Projection must share the exact object leaves of the original,
            # not merely equal strings. Every vector drops only its receiver.
            start = before + len(legacy_words)
            valid = cells[start + 2] == cells[before + 2]
            for part in range(4):
                original = before + 3 + part * (count + 2)
                tail = start + 3 + part * (count + 1)
                valid = valid and cells[tail + 2:tail + count + 1] == cells[original + 3:original + count + 2]
        if valid:
            descriptors.add(name)
    return descriptors


def _static_method_signatures(section, flow, assignments):
    descriptors = _static_method_signature_descriptors(section)
    return {result for result, callee, args, line in flow.calls
            if result and callee == 'py_static_aggregate_build' and line.startswith('call ptr ')
            and len(args) == 1 and args[0].startswith('ptr ')
            and _exact_address(args[0], assignments, descriptors, '[25 x ptr]') is not None}


def _method_code_descriptors(section, method_name, argument_names):
    """Recognize this method's initial code descriptor, not just its label.

    The actual static constructor takes this sixteen-word runtime object
    rather than independent module/qualname arguments. The first twelve
    words are compiler metadata; the final four runtime words start null.
    """
    definitions = {}
    for match in _GLOBAL.finditer(section):
        name = '@' + match['symbol'].strip('"')
        definitions.setdefault(name, []).append(match['value'])
    public_module = (_UNSAFE, '__main__')
    words = {
        0: (_UNSAFE,),
        1: (method_name,),
        2: ('UnsafeIntrinsicMixin.' + method_name,),
        6: public_module,
    }
    literals = {value: _binding_cstrings(section, value)
                for values in words.values() for value in values}
    filenames, variables = {}, {}
    for name, values in definitions.items():
        if len(values) != 1:
            continue
        match = re.fullmatch(r'internal\s+constant\s+\[(\d+) x i8\]\s+c"((?:\\[0-9A-Fa-f]{2})+)"', values[0])
        if match is not None and int(match[1]) > 1 and len(match[2]) == 3 * int(match[1]) and match[2].endswith('\\00'):
            filenames[name] = '[' + match[1] + ' x i8]'
            # co_varnames: the arguments, then the other local names.
            text = bytes.fromhex(match[2].replace('\\', ''))[:-1].split(b' ')
            if text[:len(argument_names)] == [argument.encode() for argument in argument_names]:
                variables[name] = filenames[name]
    descriptors = set()
    for name, values in definitions.items():
        if len(values) != 1:
            continue
        match = re.fullmatch(r'internal\s+global\s+\[16 x ptr\]\s+\[(.*)\]', values[0])
        if match is None:
            continue
        cells = _arguments(match[1])
        if len(cells) != 16:
            continue
        if not all(any(_exact_address(cells[index], {}, literals[value],
                                     '[' + str(len(value.encode()) + 1) + ' x i8]') is not None
                       for value in allowed) for index, allowed in words.items()):
            continue
        if not any(_exact_address(cells[3], {}, {filename}, ty) is not None
                   for filename, ty in filenames.items()):
            continue
        if not any(_exact_address(cells[9], {}, {names}, ty) is not None for names, ty in variables.items()):
            continue
        # These four real methods have ordinary positional arguments, no
        # captures or docs, and no async/generator role. The source uses
        # future annotations; the minimal actual witness need not.
        if (not re.fullmatch(r'ptr inttoptr \(i64 [1-9]\d* to ptr\)', cells[4])
                or cells[5] != 'ptr inttoptr (i64 0 to ptr)'
                or cells[7] not in ('ptr inttoptr (i64 134217731 to ptr)',
                                    'ptr inttoptr (i64 150994947 to ptr)')
                or cells[8] != f'ptr inttoptr (i64 {len(argument_names)} to ptr)'
                or any(cell != 'ptr null' for cell in cells[10:])):
            continue
        descriptors.add(name)
    return descriptors


def _require_method_class_binding(section, initializer_body, symbol, *, require_metadata=False):
    """Prove this real unsafe method's callable, signature and class owner."""
    argument_methods = (_POINTER_ARGUMENT_METHOD, _ADDRESS_ARGUMENT_METHOD)
    assert symbol in (MUTATION_METHOD, DISPATCH_METHOD, _PLATFORM_TEXT_METHOD, *argument_methods)
    short_signature = symbol in (_PLATFORM_TEXT_METHOD, *argument_methods)
    argument_names = (('self', 'expr') if symbol in argument_methods else
                      ('self',) if symbol == _PLATFORM_TEXT_METHOD else ('self', 'intrinsic', 'expr'))
    count = len(argument_names)
    descriptor_type = f'[{17 + 4 * count} x ptr]'
    projected_type = f'[{24 + 8 * count} x ptr]'
    flow = _Flow(initializer_body, exact_addresses=True)
    assignments = {}
    for line in initializer_body.splitlines():
        match = re.fullmatch(r'\s*(%[^=]+?)\s*=\s*(.*)', line)
        if match:
            token = next(iter(_tokens(match[1])))
            assert token not in assignments, (token, 'duplicate SSA definition')
            assignments[token] = match[2]
    method_name = symbol[len(_METHOD_PREFIX):]
    names = _binding_cstrings(section, method_name)
    class_names = _binding_cstrings(section, 'UnsafeIntrinsicMixin')
    classes = {result for result, callee, args, line in flow.calls
               if result and callee == 'py_class_new' and line.startswith('call ptr ') and len(args) == 5
               and all(arg.startswith(kind) for arg, kind in zip(args, ('ptr ', 'ptr ', 'i32 ', 'ptr ', 'i32 ')))
               and _exact_address(args[0], assignments, class_names, '[21 x i8]') is not None}
    assert len(classes) == 1, (symbol, 'missing/ambiguous class construction')
    class_global = '.class.' + _UNSAFE.replace('.', '_') + '.UnsafeIntrinsicMixin'
    declarations = [match for match in _GLOBAL.finditer(section) if match['symbol'].strip('"') == class_global]
    assert len(declarations) == 1 and re.fullmatch(r'(?:internal\s+)?global\s+ptr\s+null', declarations[0]['value'])
    assert _binding_origin(flow, '@"' + class_global + '"', classes, rooted=True), (symbol, 'unpublished class')
    captures = {result for result, constructor, operands, line in flow.calls
                if result and constructor == 'py_tuple_new' and operands == ['i64 0'] and line.startswith('call ptr ')}
    signatures = {result for result, constructor, operands, line in flow.calls
                  if result and constructor == 'py_tuple_new' and operands == ['i64 5'] and line.startswith('call ptr ')}
    magic = _literal_symbols(section, '__pcc_func_signature_v1__')
    signatures = {signature for signature in signatures
                  if any(setter == 'py_tuple_set_item' and len(operands) == 3
                         and _binding_origin(flow, operands[0], {signature})
                         and operands[1] == 'i64 0' and flow.reaches(operands[2], magic)
                         for _value, setter, operands, _ in flow.calls)}
    signatures |= _static_method_signatures(section, flow, assignments)
    descriptors = _static_method_signature_descriptors(section, argument_names, captures=True)
    projected = _static_method_signature_descriptors(section, argument_names, projected=True, captures=True)
    codes = _method_code_descriptors(section, method_name, argument_names)
    for constructor_index, (_status, callee, args, line) in enumerate(flow.calls):
        if not line.startswith('call i64 '):
            continue
        if callee == 'py_func_new_signature_slots':
            if (short_signature or len(args) != 5 or not all(arg.startswith('ptr ') for arg in args)
                    or not _binding_origin(flow, args[0], captures, rooted=True)
                    or not _binding_origin(flow, args[1], signatures, rooted=True)):
                continue
            entry, name, output = args[2], args[3], args[4]
        elif callee == 'py_func_new_static_def':
            # The current eight-argument ABI owns captures, signature and
            # code metadata under its roots. Argument 7 is the caller's
            # owning output, not status, code definition or cache.
            if (len(args) != 8
                    or not all(args[index].startswith('ptr ') for index in (0, 1, 2, 3, 4, 6, 7))
                    or args[4] != 'ptr null' or args[6] != 'ptr null'
                    or args[5] != 'i64 0'
                    or not re.fullmatch(r'ptr\s+[@%](?:"[^"]+"|[\w.$]+)', args[7])
                    or (_exact_address(args[2], assignments, descriptors, descriptor_type) is None
                        and _exact_address(args[2], assignments, projected, projected_type) is None)
                    or len(codes) != 1
                    or _exact_address(args[3], assignments, codes, '[16 x ptr]') is None):
                continue
            entry, name, output = args[0], args[1], args[7]
        else:
            continue
        if (_exact_address(entry, assignments, {'@' + symbol + '_method_native_adapter'}, '') is None
                or _exact_address(name, assignments, names, '[' + str(len(method_name) + 1) + ' x i8]') is None):
            continue
        callable_roots = {'*' + token for token in _tokens(output)}
        after = constructor_index
        if require_metadata and callee == 'py_func_new_signature_slots':
            # The real non-static route initializes metadata on this same
            # result slot before handing its value to the class. Keep the
            # older small signature-only model witnesses separate.
            metadata = [index for index, (_result, operation, operands, instruction) in enumerate(flow.calls)
                        if index > constructor_index and operation == 'py_func_init_metadata_slots'
                        and instruction.startswith('call i64 ') and len(operands) == 2
                        and all(arg.startswith('ptr ') for arg in operands)
                        and _binding_origin(flow, operands[0], _tokens(output))
                        and len(codes) == 1
                        and _exact_address(operands[1], assignments, codes, '[16 x ptr]') is not None]
            if len(metadata) != 1:
                continue
            after = metadata[0]
        setters = {}
        for index, (_result, setter, operands, _) in enumerate(flow.calls):
            if (index > after and setter in ('py_class_add_method', 'py_class_setattr_raw') and len(operands) == 3
                    and _exact_address(operands[1], assignments, names, '[' + str(len(method_name) + 1) + ' x i8]') is not None
                    and _binding_origin(flow, operands[2], callable_roots)
                    and _binding_origin(flow, operands[0], classes)):
                setters[setter] = operands[0]
        if (set(setters) == {'py_class_add_method', 'py_class_setattr_raw'}
                and flow.ancestors(setters['py_class_add_method']) & flow.ancestors(setters['py_class_setattr_raw'])):
            return
    raise AssertionError((symbol, 'not bound to real class'))


def _require_bound_unsafe_ptr_arguments(source, section, body):
    """Prove the observed owned bound-call ABI of the file-mutation helper.

    This is deliberately not a general dynamic-call exemption. The source
    has thirteen exact self._unsafe_address_arg(expr.args[index]) calls, including
    the pointer pairs in symlink_file and utimens_file. Each emitted
    call must consume its own rooted argument tuple and produce a distinct
    owned result; the utime_file pair (positions 6/7) feeds the same call2.
    """
    mutation, _dispatch = _method_source(source)
    source_calls = [node for node in ast.walk(mutation) if isinstance(node, ast.Call)
                    and isinstance(node.func, ast.Attribute)
                    and node.func.attr == _ADDRESS_ARGUMENT]
    source_calls.sort(key=lambda node: (node.lineno, node.col_offset))
    indices = (0, 0, 0, 0, 1, 0, 0, 1, 0, 1, 0, 1, 0)
    assert len(source_calls) == len(indices)
    for node, index in zip(source_calls, indices):
        expected = ast.parse(f'self.{_ADDRESS_ARGUMENT}(expr.args[{index}])', mode='eval').body
        assert ast.dump(node, include_attributes=False) == ast.dump(expected, include_attributes=False)
    assignments = {}
    lines = body.splitlines()
    for line in lines:
        match = re.fullmatch(r'\s*(%[^=]+?)\s*=\s*(.*)', line)
        if match:
            token = next(iter(_tokens(match[1])))
            assert token not in assignments, (token, 'duplicate SSA definition')
            assignments[token] = match[2]
    names = _binding_cstrings(section, _ADDRESS_ARGUMENT)
    name_size = len(_ADDRESS_ARGUMENT) + 1
    arg_names = _binding_cstrings(section, 'args')
    assert names
    whole = _Flow(body, exact_addresses=True)

    def unique(rows):
        assert len(rows) == 1, 'missing or ambiguous bound pointer argument operation'
        return rows[0]

    def local_slot(argument, allocated='alloca ptr'):
        assert re.fullmatch(r'ptr %[\w.$]+', argument), argument
        slot = argument[4:]
        assert assignments.get(slot) == allocated, (slot, 'not an exact local root')
        return slot

    def has_address(argument, symbols, size):
        return _exact_address(argument, assignments, symbols, f'[{size} x i8]') is not None

    getters = [(result, args, instruction) for result, callee, args, instruction in whole.calls
               if callee == 'py_obj_getattr' and result and len(args) == 2
               and has_address(args[1], names, name_size)]
    loaders = [(result, args, line) for result, callee, args, line in whole.calls
               if result and callee == 'py_obj_load_method_snapshot' and len(args) >= 2
               and has_address(args[1], names, name_size)]
    if loaders:
        assert not getters and len(loaders) == len(indices)
        # Check both sides of the bound-self branch, including the shared
        # result, before proving the one-item source tuples below.
        sites = _exact_loaded_bound_method_sites(
            section, body, _ADDRESS_ARGUMENT, len(indices), assignments, whole, loaders)
        getters = loaders
    else:
        assert arg_names
    assert len(getters) == len(indices), 'missing or duplicate bound pointer argument lookup'
    starts = [unique([i for i, line in enumerate(lines) if line.strip().endswith(instruction)
                      and line.strip().startswith(result + ' = ')])
              for result, _args, instruction in getters]
    assert starts == sorted(set(starts))
    result_roots = []
    result_values = []
    for pos, ((getter, arguments, _instruction), index) in enumerate(zip(getters, indices)):
        assert _binding_origin(whole, arguments[0], {'%self'}) == '%self'
        if loaders:
            _, part, flow, checked_take, _ = next(sites)
        else:
            start = starts[pos]
            end = starts[pos + 1] if pos + 1 < len(starts) else len(lines)
            part = '\n'.join(lines[start:end])
            flow = _Flow(part, exact_addresses=True)
        _invoke, operands = unique([(result, args) for result, callee, args, line in flow.calls
            if result and callee == 'py_obj_call_slots' and line.startswith('call i64 ')
            and len(args) == 4 and _binding_origin(flow, args[0], {getter}, rooted=True) == getter])
        invoke_position = unique([i for i, row in enumerate(flow.calls) if row[0] == _invoke])
        earlier = flow.calls[:invoke_position]
        # The typed Call layout is (span, ty, func, args, ...).
        argv_get, argv_operands = unique([(result, args) for result, callee, args, _ in earlier
            if result and len(args) == 2 and (
                (loaders and callee == 'py_instance_get_field' and args[1] == 'i32 3')
                or (callee == 'py_obj_getattr' and has_address(args[1], arg_names, 5)))])
        assert _binding_origin(whole, argv_operands[0], {'%expr'}) == '%expr'
        item, item_operands = unique([(result, args) for result, callee, args, _ in earlier
            if result and callee == 'py_obj_subscript' and len(args) == 2
            and _binding_origin(flow, args[0], {argv_get}) == argv_get])
        index_token = unique(list(_tokens(item_operands[1])))
        assert assignments.get(index_token) == f'inttoptr i64 {index * 2 + 1} to ptr'
        callable_slot, argument_slot, kwargs_slot, result_slot = map(local_slot, operands)
        assert len({callable_slot, argument_slot, kwargs_slot, result_slot}) == 4
        # These outputs belong exclusively to their explicit owned ABI calls;
        # a separate non-null store would make their provenance ambiguous.
        assert not flow.edges.get('*' + argument_slot)
        if not loaders:
            assert not flow.edges.get('*' + result_slot)
        assert _binding_origin(flow, operands[2], {'*@py_None'}, rooted=True) == '*@py_None'
        transfer, transfer_args = unique([(result, args) for result, callee, args, line in earlier
            if result and callee == 'py_tuple_from_owned_roots' and line.startswith('call i64 ')
            and len(args) == 3 and args[1:] == ['i64 1', operands[1]]])
        array = local_slot(transfer_args[0], 'alloca [1 x ptr]')
        source_address = unique([token for token, rhs in assignments.items()
            if rhs == f'getelementptr [1 x ptr], ptr {array}, i32 0, i32 0'])
        item_slot = unique([match[1] for line in part.splitlines()
            if (match := re.fullmatch(r'\s*store ptr (%[\w.$]+), ptr ' + re.escape(source_address), line))])
        local_slot('ptr ' + item_slot)
        assert _binding_origin(flow, item_slot, {item}, rooted=True) == item
        take = unique([result for result, callee, args, _ in flow.calls
            if result and callee == 'pcc_gc_take_slot' and args == [operands[3]]])
        if loaders:
            assert take == checked_take
        resolve = unique([result for result, callee, args, _ in flow.calls
            if result and callee == 'pcc_gc_resolve_owned_ptr' and args == ['ptr ' + take]])
        ordered = [unique([i for i, row in enumerate(flow.calls) if row[0] == value])
                   for value in (getter, argv_get, item, transfer, _invoke, take, resolve)]
        assert ordered == sorted(set(ordered)), 'reordered bound pointer argument operations'
        destination = unique([match[1] for line in part.splitlines()
            if (match := re.fullmatch(r'\s*store ptr ' + re.escape(resolve) + r', ptr (%[\w.$]+)', line))])
        assert local_slot('ptr ' + destination) not in {callable_slot, argument_slot, kwargs_slot, result_slot}
        assert result_slot not in result_roots
        result_roots.append(result_slot)
        result_values.append(resolve)
    # Restrict lineage to the exact utime branch. Earlier and later
    # branches reuse path's local; neither may supply either utime operand.
    pair = _Flow('\n'.join(lines[starts[6]:starts[8]]), exact_addresses=True)
    consumes = [args for _result, callee, args, _ in pair.calls
                if callee == 'user_pcc_ir_ir_IRBuilder_call2' and len(args) == 5]
    args = unique(consumes)
    for result in result_values[6:8]:
        # These resolved outputs are already proved origins, not arbitrary
        # input aliases; stop the identity traversal at their boundaries.
        pair.edges.pop(result, None)
    assert _binding_origin(pair, args[2], set(result_values[6:8])) == result_values[6]
    assert _binding_origin(pair, args[3], set(result_values[6:8])) == result_values[7]


def _require_windows_builder_call(section, body, builders):
    """Bind the call to owner.builder, including the snapshot keyword ABI."""
    assignments = dict(re.findall(r'^\s*(%[\w.$]+) = (.*)$', body, re.M))
    whole = _Flow(body, exact_addresses=True)
    names = _binding_cstrings(section, 'call')
    loaders = [(r,a,row) for r,c,a,row in whole.calls
               if r and c == 'py_obj_load_method_snapshot' and len(a) >= 2
               and _exact_address(a[1], assignments, names, '[5 x i8]')]
    if not loaders:
        _dynamic_attribute_call(section, body, 'call', receiver=builders)
        return
    assert len(loaders) == 1
    sites = _exact_loaded_bound_method_sites(
        section, body, 'call', 1, assignments, whole, loaders, owners=builders)
    assert len(list(sites)) == 1


def _exact_loaded_bound_method_sites(section, body, method, count, assignments, whole, loaders, *, owners=None):
    """Prove the complete dual invocation ABI, never a loose getter alias."""
    if owners is None:
        owners = {'%self'}
    lines = body.splitlines()
    blocks, result_blocks = {}, {}
    block = None
    for line in lines:
        if re.fullmatch(r'[\w.$]+:', line):
            block = '%' + line[:-1]
            assert block not in blocks
            blocks[block] = []
        elif block is not None and line.strip():
            blocks[block].append(line.strip())
            match = re.match(r'\s*(%[\w.$]+)\s*=', line)
            if match:
                assert match[1] not in result_blocks
                result_blocks[match[1]] = block

    def unique(rows):
        assert len(rows) == 1, 'missing or ambiguous loaded bound method operation'
        return rows[0]

    def slot(argument, shape='alloca ptr'):
        assert re.fullmatch(r'ptr %[\w.$]+', argument)
        result = argument[4:]
        assert assignments.get(result) == shape
        return result

    def load_slot(argument):
        assert re.fullmatch(r'ptr %[\w.$]+', argument)
        match = re.fullmatch(r'load ptr, ptr (%[\w.$]+)', assignments.get(argument[4:], ''))
        assert match
        return slot('ptr ' + match[1])

    def contains(block, instruction):
        assert blocks[block].count(instruction) == 1
        return blocks[block].index(instruction)

    def branch(block, condition):
        match = re.fullmatch(r'br i1 ' + re.escape(condition) + r', label (%[\w.$]+), label (%[\w.$]+)', blocks[block][-1])
        assert match and all(label in blocks for label in match.groups())
        return match.groups()

    def unconditional(block, target):
        assert blocks[block] == ['br label ' + target]

    def reachable(start, finish, *, stop=None):
        pending, seen = [start], set()
        while pending:
            current = pending.pop()
            if current == finish:
                return True
            if current in seen or current == stop:
                continue
            seen.add(current)
            assert current in blocks
            pending.extend(label for row in blocks[current]
                           for label in re.findall(r'\blabel (%[\w.$]+)', row))
        return False

    def null_test(part, root):
        value = unique([t for t, rhs in assignments.items()
                        if rhs == 'load ptr, ptr ' + root
                        and 'icmp ne ptr ' + t + ', null' in part])
        condition = unique([t for t, rhs in assignments.items()
                            if rhs == 'icmp ne ptr ' + value + ', null'])
        assert result_blocks[value] == result_blocks[condition]
        owner = result_blocks[condition]
        assert contains(owner, value + ' = ' + assignments[value]) < contains(owner, condition + ' = ' + assignments[condition])
        return owner, condition, branch(owner, condition)

    def err_checked_success(block, target):
        flags = [m[1] for row in blocks[block]
                 if (m := re.fullmatch(r'(%[\w.$]+) = call i64 (?:\(\) )?@"?py_err_occurred"?\(\)', row))]
        flag = unique(flags)
        condition = unique([t for t, rhs in assignments.items() if rhs == 'icmp ne i64 ' + flag + ', 0'])
        assert result_blocks[flag] == result_blocks[condition] == block
        failure, success = branch(block, condition)
        unconditional(success, target)
        assert not reachable(failure, target)
        return flag

    starts = [unique([i for i, line in enumerate(lines)
                      if line.strip().startswith(result + ' = ') and line.strip().endswith(instruction)])
              for result, _args, instruction in loaders]
    assert starts == sorted(set(starts))
    seen = set()
    snapshot = method in (_ADDRESS_ARGUMENT, 'call')
    invocation = 'py_obj_call_method_snapshot' if snapshot else 'py_obj_call_method'
    registration = 'pcc_gc_frame_enter_lifo_local'
    registrations = [(c, a) for _r, c, a, _ in whole.calls
                     if c in (registration, registration + '_mapped')]
    for pos, (getter, args, getter_instruction) in enumerate(loaders):
        assert len(args) == (4 if snapshot else 3) and getter_instruction.startswith('call ptr ')
        origin = _binding_origin(whole, args[0], owners)
        assert origin is not None
        receiver = load_slot(args[0])
        scratch = slot(args[2])
        part = '\n'.join(lines[starts[pos]:starts[pos + 1] if pos + 1 < count else len(lines)])
        flow = _Flow(part, exact_addresses=True)
        borrowed = [(r, a) for r, c, a, line in flow.calls
                    if r and c == 'py_obj_call_keywords_borrowed_roots' and len(a) == 6
                    and line.startswith('call i64 ')
                    and _binding_origin(flow, a[0], {getter}, rooted=True) == getter]
        assert not borrowed or method == 'call'
        if borrowed:
            # One call takes the roots of the method, its self, the values
            # and the result, whether or not the lookup bound a self.
            invoke, operands = unique(borrowed)
            method_root, bound_self, out_slot = map(slot, (operands[0], operands[1], operands[4]))
        else:
            invoke, operands = unique([(r, a) for r, c, a, line in flow.calls
                if r and c == 'py_obj_call_slots' and len(a) == 4 and line.startswith('call i64 ')
                and _binding_origin(flow, a[0], {getter}, rooted=True) == getter])
            method_root, arg_slot, kwargs_slot, out_slot = map(slot, operands)
            loaded, loaded_args = unique([(r, a) for r, c, a, line in flow.calls
                if r and c == invocation and len(a) == (5 if snapshot else 3) and line.startswith('call ptr ')
                and _binding_origin(flow, a[0], {getter}) == getter])
            loaded_method, bound_self, loaded_args_slot = map(load_slot, loaded_args[:3])
            assert (loaded_method, loaded_args_slot) == (method_root, arg_slot)
        assert _binding_origin(whole, 'ptr ' + receiver, owners, rooted=True) == origin
        assert _binding_origin(whole, 'ptr ' + bound_self, owners, rooted=True) == origin
        roots = ((receiver, method_root, bound_self, out_slot) if borrowed else
                 (receiver, method_root, bound_self, arg_slot, kwargs_slot, out_slot))
        if snapshot:
            signature = slot(args[3])
            if borrowed:
                assert slot(operands[5]) == signature
            else:
                assert tuple(map(load_slot, loaded_args[3:])) == (kwargs_slot, signature)
            assert not flow.edges.get('*' + signature)
            roots += (signature,)
        assert len(set((*roots, scratch))) == len(roots) + 1 and not seen.intersection((*roots, scratch))
        seen.update((*roots, scratch))
        maps = [unique([(c, a[0]) for c, a in registrations if len(a) == 2 and a[1] == 'ptr ' + root]) for root in roots]
        assert len(set(maps)) == 1
        leave = maps[0][0].replace('enter', 'leave')
        assert not any(a[-1] == 'ptr ' + scratch for _, a in registrations)
        assert re.search(r'^\s*store ptr null, ptr ' + re.escape(scratch) + '$', '\n'.join(lines[:starts[pos]]), re.M)
        getter_block = result_blocks[getter]
        lookup_store = 'store ptr ' + getter + ', ptr ' + method_root
        assert contains(getter_block, getter + ' = ' + getter_instruction) < contains(getter_block, lookup_store)
        lookup_owner, lookup_condition, (move, ready) = null_test(part, scratch)
        assert contains(lookup_owner, lookup_condition + ' = ' + assignments[lookup_condition]) < contains(lookup_owner, 'store ptr null, ptr ' + scratch)
        assert reachable(getter_block, lookup_owner)
        root_move = unique([r for r, c, a, line in flow.calls if r and c == 'pcc_gc_root_move'
                            and line.startswith('call i64 ') and a == ['ptr ' + bound_self, 'ptr ' + receiver]])
        scalar = unique([m[1] for line in part.splitlines()
                         if (m := re.fullmatch(r'\s*store ptr (%[\w.$]+), ptr ' + re.escape(bound_self), line))])
        assert load_slot('ptr ' + scalar) == receiver
        scalar_block = unique([label for label, rows in blocks.items()
                               if 'store ptr ' + scalar + ', ptr ' + bound_self in rows])
        assert contains(scalar_block, 'store ptr ' + scalar + ', ptr ' + bound_self) < contains(scalar_block, 'store ptr null, ptr ' + receiver)
        for owner in (result_blocks[root_move], scalar_block):
            assert reachable(move, owner, stop=ready) and reachable(owner, ready)
        assert move != ready
        receiver_clear = unique([i for i, row in enumerate(blocks[ready]) if re.fullmatch(
            r'call void (?:\(ptr, ptr\) )?@"?pcc_gc_store_root"?\(ptr ' + re.escape(receiver) + r', ptr null\)', row)])
        receiver_leave = unique([i for i, row in enumerate(blocks[ready]) if re.fullmatch(
            r'call void (?:\(ptr\) )?@"?' + leave + r'"?\(ptr ' + re.escape(receiver) + r'\)', row)])
        assert receiver_clear < receiver_leave
        if borrowed:
            # Two positional values, the value of `name`, then its name.
            assert operands[3] == 'i64 ' + str(1 << 8 | 2)
            array = slot(operands[2], 'alloca [4 x ptr]')
            invoked = result_blocks[invoke]
            sources = []
            for index in range(4):
                address = unique([token for token, rhs in assignments.items()
                                  if rhs == f'getelementptr [4 x ptr], ptr {array}, i32 0, i32 {index}'])
                source = unique([m[1] for line in lines
                                 if (m := re.fullmatch(r'\s*store ptr (.+), ptr ' + re.escape(address), line))])
                assert contains(invoked, f'store ptr {source}, ptr {address}') < contains(
                    invoked, invoke + ' = ' + assignments[invoke])
                sources.append(source)
            values = [slot('ptr ' + source) for source in sources[:3]]
            assert len(set(values)) == 3 and not set(values).intersection((*roots, scratch))
            name = re.fullmatch(r'bitcast \(ptr (@[\w.$]+) to ptr\)', sources[3])
            assert name and name[1] in _static_text_objects(section, 'name')
            assert reachable(ready, invoked) and not flow.edges.get('*' + out_slot)
            take = unique([r for r, c, a, _ in flow.calls
                           if r and c == 'pcc_gc_take_slot' and a == [operands[4]]])
            join = result_blocks[take]
            status = unique([t for t, rhs in assignments.items() if rhs == 'icmp slt i64 ' + invoke + ', 0'])
            assert result_blocks[status] == invoked
            failure, success = branch(invoked, status)
            assert not reachable(failure, join)
            flag = unique([m[1] for row in blocks[success]
                           if (m := re.fullmatch(r'(%[\w.$]+) = call i64 (?:\(\) )?@"?py_err_occurred"?\(\)', row))])
            pending = unique([t for t, rhs in assignments.items() if rhs == 'icmp ne i64 ' + flag + ', 0'])
            failed, passed = branch(success, pending)
            assert not reachable(failed, join) and reachable(passed, join)
            yield whole, part, flow, take, assignments
            continue
        # Exact original argument owners, tuple arity and fallback kwargs.
        if method == 'call':
            dictionaries = {r for r,c,a,_ in flow.calls if r and c == 'py_dict_new' and not a}
            kwargs = _binding_origin(flow, operands[2], dictionaries, rooted=True)
            assert kwargs is not None
            unique([a for _,c,a,_ in flow.calls if c == 'py_dict_set' and len(a) == 3
                    and _binding_origin(flow, a[0], dictionaries) == kwargs])
            unique([a for r,c,a,_ in flow.calls if r and c == 'py_tuple_from_owned_roots'
                    and len(a) == 3 and a[1:] == ['i64 2', operands[1]]])
            assert not flow.edges.get('*' + arg_slot)
        else:
            assert _binding_origin(flow, operands[2], {'*@py_None'}, rooted=True) == '*@py_None'
        if method == '_target_sys_platform_text':
            unique([r for r, c, a, line in flow.calls if r and c == 'py_tuple_new'
                    and a == ['i64 0'] and line.startswith('call ptr ')
                    and _binding_origin(flow, operands[1], {r}, rooted=True) == r])
        elif not snapshot:
            assert not flow.edges.get('*' + arg_slot)
            transfer, transfer_args = unique([(r, a) for r, c, a, line in flow.calls
                if r and c == 'py_tuple_from_owned_roots' and len(a) == 3
                and a[1:] == ['i64 2', operands[1]] and line.startswith('call i64 ')])
            array = slot(transfer_args[0], 'alloca [2 x ptr]')
            item_slots = []
            for index, origin in enumerate(('%intrinsic', '%expr')):
                address = unique([token for token, rhs in assignments.items()
                    if rhs == f'getelementptr [2 x ptr], ptr {array}, i32 0, i32 {index}'])
                item = unique([m[1] for line in part.splitlines()
                    if (m := re.fullmatch(r'\s*store ptr (%[\w.$]+), ptr ' + re.escape(address), line))])
                item_slots.append(slot('ptr ' + item))
                assert _binding_origin(whole, item, {origin}, rooted=True) == origin
            assert len(set(item_slots)) == 2 and not set(item_slots).intersection((*roots, scratch))
        # The same owned self null-test chooses the two distinct call blocks.
        decision, _flag, (loaded_block, ordinary_block) = null_test(part, bound_self)
        assert loaded_block == result_blocks[loaded] and ordinary_block == result_blocks[invoke]
        assert reachable(ready, decision)
        assert flow.edges.get('*' + out_slot) == {loaded}
        assert contains(loaded_block, loaded + ' = ' + assignments[loaded]) < contains(
            loaded_block, 'store ptr ' + loaded + ', ptr ' + out_slot)
        take = unique([r for r, c, a, _ in flow.calls if r and c == 'pcc_gc_take_slot' and a == [operands[3]]])
        join = result_blocks[take]
        raw_flag = err_checked_success(loaded_block, join)
        assert contains(loaded_block, 'store ptr ' + loaded + ', ptr ' + out_slot) < contains(
            loaded_block, raw_flag + ' = ' + assignments[raw_flag])
        status = unique([t for t, rhs in assignments.items() if rhs == 'icmp slt i64 ' + invoke + ', 0'])
        assert result_blocks[status] == ordinary_block
        failure, success = branch(ordinary_block, status)
        assert not reachable(failure, join)
        err_checked_success(success, join)
        assert len({loaded_block, ordinary_block, join}) == 3
        yield whole, part, flow, take, assignments


def _exact_bound_method_sites(section, body, method, count):
    """Only the two additional observed unsafe-owner bound-call ABIs."""
    assert (method, count) in (('_target_sys_platform_text', 10), ('_emit_unsafe_file_mutation', 1))
    lines = body.splitlines()
    assignments = {}
    for line in lines:
        match = re.fullmatch(r'\s*(%[^=]+?)\s*=\s*(.*)', line)
        if match:
            token = next(iter(_tokens(match[1])))
            assert token not in assignments
            assignments[token] = match[2]
    whole = _Flow(body, exact_addresses=True)
    names = _binding_cstrings(section, method)

    def unique(rows):
        assert len(rows) == 1, 'missing or ambiguous exact bound method operation'
        return rows[0]

    def slot(argument, shape='alloca ptr'):
        assert re.fullmatch(r'ptr %[\w.$]+', argument)
        result = argument[4:]
        assert assignments.get(result) == shape
        return result

    getters = [(result, args, line) for result, callee, args, line in whole.calls
               if result and callee == 'py_obj_getattr' and len(args) == 2
               and _exact_address(args[1], assignments, names, '[' + str(len(method) + 1) + ' x i8]')]
    loaders = [(result, args, line) for result, callee, args, line in whole.calls
               if result and callee == 'py_obj_load_method' and len(args) >= 2
               and _exact_address(args[1], assignments, names, '[' + str(len(method) + 1) + ' x i8]')]
    if loaders:
        assert not getters and len(loaders) == count
        yield from _exact_loaded_bound_method_sites(section, body, method, count, assignments, whole, loaders)
        return
    assert len(getters) == count
    starts = [unique([i for i, line in enumerate(lines)
                      if line.strip().startswith(result + ' = ') and line.strip().endswith(instruction)])
              for result, _args, instruction in getters]
    assert starts == sorted(set(starts))
    seen = set()
    for pos, (getter, args, _line) in enumerate(getters):
        assert _binding_origin(whole, args[0], {'%self'}) == '%self'
        part = '\n'.join(lines[starts[pos]:starts[pos + 1] if pos + 1 < count else len(lines)])
        flow = _Flow(part, exact_addresses=True)
        invoke, operands = unique([(r, a) for r, c, a, line in flow.calls
            if r and c == 'py_obj_call_slots' and len(a) == 4 and line.startswith('call i64 ')
            and _binding_origin(flow, a[0], {getter}, rooted=True) == getter])
        callable_slot, arg_slot, kwargs_slot, out_slot = map(slot, operands)
        assert len({callable_slot, arg_slot, kwargs_slot, out_slot}) == 4
        assert not seen.intersection((callable_slot, arg_slot, kwargs_slot, out_slot))
        seen.update((callable_slot, arg_slot, kwargs_slot, out_slot))
        assert not flow.edges.get('*' + out_slot)
        assert _binding_origin(flow, operands[2], {'*@py_None'}, rooted=True) == '*@py_None'
        invocation = unique([i for i, row in enumerate(flow.calls) if row[0] == invoke])
        earlier = flow.calls[:invocation]
        if method == '_target_sys_platform_text':
            empty = unique([r for r, c, a, line in earlier
                if r and c == 'py_tuple_new' and a == ['i64 0'] and line.startswith('call ptr ')
                and _binding_origin(flow, operands[1], {r}, rooted=True) == r])
            assert empty
        else:
            assert not flow.edges.get('*' + arg_slot)
            transfer, transfer_args = unique([(r, a) for r, c, a, line in earlier
                if r and c == 'py_tuple_from_owned_roots' and len(a) == 3
                and a[1:] == ['i64 2', operands[1]] and line.startswith('call i64 ')])
            array = slot(transfer_args[0], 'alloca [2 x ptr]')
            item_slots = []
            for index, origin in enumerate(('%intrinsic', '%expr')):
                address = unique([token for token, rhs in assignments.items()
                    if rhs == f'getelementptr [2 x ptr], ptr {array}, i32 0, i32 {index}'])
                item = unique([m[1] for line in part.splitlines()
                    if (m := re.fullmatch(r'\s*store ptr (%[\w.$]+), ptr ' + re.escape(address), line))])
                item_slots.append(slot('ptr ' + item))
                assert _binding_origin(whole, item, {origin}, rooted=True) == origin
            assert len(set(item_slots)) == 2
        take = unique([r for r, c, a, _ in flow.calls[invocation + 1:]
            if r and c == 'pcc_gc_take_slot' and a == [operands[3]]])
        yield whole, part, flow, take, assignments


def _require_bound_platform_text(source, section, body):
    mutation, _dispatch = _method_source(source)
    calls = [n for n in ast.walk(mutation) if isinstance(n, ast.Call)
             and isinstance(n.func, ast.Attribute) and n.func.attr == '_target_sys_platform_text']
    calls.sort(key=lambda n: (n.lineno, n.col_offset))
    expected = ast.dump(ast.parse('self._target_sys_platform_text()', mode='eval').body, include_attributes=False)
    assert len(calls) == 10 and all(ast.dump(n, include_attributes=False) == expected for n in calls)
    globals_by_name = {}
    for match in _GLOBAL.finditer(section):
        globals_by_name.setdefault('@' + match['symbol'].strip('"'), []).append(match['value'])
    darwin = _signature_string_objects(globals_by_name, 'darwin')
    linux = _signature_string_objects(globals_by_name, 'linux')
    assert darwin and linux

    def unique(rows):
        assert len(rows) == 1, 'missing or ambiguous platform result consumer'
        return rows[0]

    for number, (_whole, part, flow, take, assignments) in enumerate(
            _exact_bound_method_sites(section, body, '_target_sys_platform_text', 10)):
        # The utime membership expression consumes the exact result directly,
        # whereas the other nine branches store it to platform_name.
        if number == 5:
            comparisons = []
            for literal in (darwin, linux):
                compared = unique([r for r, c, a, _ in flow.calls if r and c == 'py_obj_eq'
                                   and len(a) == 2 and a[0] == 'ptr ' + take
                                   and len(_tokens(a[1])) == 1 and _tokens(a[1]) <= literal])
                condition = unique([t for t, rhs in assignments.items() if rhs == f'icmp ne i64 {compared}, 0'])
                branch = unique([m.groups() for line in part.splitlines()
                    if (m := re.fullmatch(r'\s*br i1 ' + re.escape(condition) + r', label (%[\w.$]+), label (%[\w.$]+)', line))])
                comparisons.append((condition, *branch))
            assert comparisons[0][1] == comparisons[1][1] and comparisons[0][2] != comparisons[1][2]
            found, miss = comparisons[1][1:]
            membership = unique([token for token, rhs in assignments.items()
                if rhs == f'phi i1 [1, {found}], [0, {miss}]'])
            negated = unique([token for token, rhs in assignments.items() if rhs == f'xor i1 {membership}, 1'])
            assert re.search(r'^\s*br i1 ' + re.escape(negated) + r', label %[^,]+, label %[^\n]+$', part, re.M)
        else:
            resolve = unique([r for r, c, a, _ in flow.calls
                if r and c == 'pcc_gc_resolve_owned_ptr' and a == ['ptr ' + take]])
            slot = unique([m[1] for line in part.splitlines()
                if (m := re.fullmatch(r'\s*store ptr ' + re.escape(resolve) + r', ptr (%[\w.$]+)', line))])
            assert assignments.get(slot) == 'alloca ptr'
            # Only this site's resolved owner may feed its Darwin comparison.
            flow.edges.pop(resolve, None)
            exact = [r for r, c, a, _ in flow.calls if r and c == 'py_str_eq'
                     and len(a) == 2 and len(_tokens(a[1])) == 1 and _tokens(a[1]) <= darwin
                     and _binding_origin(flow, a[0], {resolve}) == resolve]
            generic = [r for r, c, a, _ in flow.calls if r and c == 'py_obj_eq_value'
                       and len(a) == 2 and len(_tokens(a[1])) == 1 and _tokens(a[1]) <= darwin
                       and _binding_origin(flow, a[0], {resolve}) == resolve]
            exact, generic = unique(exact), unique(generic)
            def boolean_dependencies(token, pending=()):
                if token in pending:
                    return set()
                rhs = assignments.get(token, '')
                compare = re.fullmatch(r'icmp ne i64 (%[\w.$]+), 0', rhs)
                if compare:
                    return {compare[1]}
                if rhs.startswith('phi i1 '):
                    values = re.findall(r'\[(%[\w.$]+), %[^\]]+\]', rhs)
                    return set().union(*(boolean_dependencies(v, (*pending, token)) for v in values))
                return set()
            condition = [m[1] for line in part.splitlines()
                if (m := re.fullmatch(r'\s*br i1 (%[\w.$]+), label %[^,]+, label %[^\n]+', line))
                and {exact, generic} <= boolean_dependencies(m[1])]
            unique(condition)


def _require_bound_file_mutation_dispatch(source, section, body):
    _mutation, dispatch = _method_source(source)
    expected = ast.dump(ast.parse('if family == 4:\n    return self._emit_unsafe_file_mutation(intrinsic, expr)').body[0],
                        include_attributes=False)
    assert sum(ast.dump(node, include_attributes=False) == expected for node in dispatch.body) == 1
    assert sum(isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
               and node.func.attr == '_emit_unsafe_file_mutation' for node in ast.walk(dispatch)) == 1
    sites = list(_exact_bound_method_sites(section, body, '_emit_unsafe_file_mutation', 1))
    assert len(sites) == 1
    whole, part, flow, take, assignments = sites[0]
    stores = [a for _r, c, a, _ in flow.calls if c == 'pcc_gc_store_return_root'
              and len(a) == 2 and a[1] == 'ptr ' + take]
    assert len(stores) == 1
    root = stores[0][0]
    assert root.startswith('ptr %') and assignments.get(root[4:]) == 'alloca ptr'
    returns = [r for r, c, a, _ in whole.calls if r and c == 'pcc_gc_load_ptr'
               and a == ['ptr null', root]
               and re.search(r'^\s*ret ptr ' + re.escape(r) + '$', body, re.M)]
    assert len(returns) == 1
    # The selected result must travel through the actual normal shared-return
    # branch, not merely inhabit a storage address also used somewhere else.
    store_line = next(line for line in part.splitlines() if 'pcc_gc_store_return_root(' in line
                      and line.strip().endswith('ptr ' + take + ')'))
    blocks = {}
    label = None
    for line in body.splitlines():
        if re.fullmatch(r'[\w.$]+:', line):
            label = '%' + line[:-1]
            blocks[label] = []
        elif label is not None:
            blocks[label].append(line)
    start = [label for label, rows in blocks.items() if store_line in rows]
    end = [label for label, rows in blocks.items() if any(line.strip() == 'ret ptr ' + returns[0] for line in rows)]
    assert len(start) == len(end) == 1
    pending, seen = start[:], set()
    while pending:
        block = pending.pop()
        if block == end[0]:
            break
        if block in seen:
            continue
        seen.add(block)
        rows = blocks[block]
        # Do not cross an alternative return-value overwrite.
        if any('pcc_gc_store_return_root(' in row and root in row and row != store_line for row in rows):
            continue
        pending.extend(label for row in rows for label in re.findall(r'\blabel (%[\w.$]+)', row) if label in blocks)
    else:
        raise AssertionError('bound mutation result does not reach its shared return')


_POINTER_ARGUMENT_SOURCE = """
def _unsafe_ptr_arg(self, expr: Expr) -> ir.Value:
    ptr = self._emit_expr(expr)
    if isinstance(ptr.type, ir.PointerType):
        if isinstance(getattr(expr, "ty", None), IntType) and self._raw_addresses_are_ints():
            return self.builder.inttoptr(
                self._unsafe_checked_i64_value(ptr, expr), _CSTR,
                name=self._fresh("unsafe.int.addr"),
            )
        if not self._ir_type_matches(ptr.type, _CSTR):
            ptr = self.builder.bitcast(ptr, _CSTR, name=self._fresh("unsafe.ptr.cast"))
        return ptr
    if isinstance(ptr.type, ir.IntType):
        expr_ty = getattr(expr, "ty", None)
        if isinstance(expr_ty, (FloatType, BoolType)):
            raise NotImplementedError("pcc.unsafe pointer argument must be a pointer or address value")
        if ptr.type.width == 64:
            return self.builder.inttoptr(ptr, _CSTR)
        if ptr.type.width < 64:
            return self.builder.inttoptr(self.builder.zext(ptr, _I64), _CSTR)
        return self.builder.inttoptr(self.builder.trunc(ptr, _I64), _CSTR)
    raise NotImplementedError("pcc.unsafe pointer argument must be a pointer-typed value")
"""


def _require_pointer_argument_helper(source, section, definition):
    """The new required helper itself has two intentional invalid-type errors."""
    owner = next(node for node in ast.parse(source).body
                 if isinstance(node, ast.ClassDef) and node.name == 'UnsafeIntrinsicMixin')
    methods = [node for node in owner.body if isinstance(node, ast.FunctionDef)
               and node.name == '_unsafe_ptr_arg']
    assert len(methods) == 1
    assert ast.dump(methods[0], include_attributes=False) == ast.dump(
        ast.parse(_POINTER_ARGUMENT_SOURCE).body[0], include_attributes=False)
    body = definition.group('body')
    flow = _Flow(body, exact_addresses=True)
    errors = [args for _r, callee, args, _ in flow.calls
              if callee in ('py_exc_new', 'py_exc_new_with_value') and args and args[0] == 'i64 11']
    assert len(errors) == 2
    for message in ('pcc.unsafe pointer argument must be a pointer or address value',
                    'pcc.unsafe pointer argument must be a pointer-typed value'):
        names = _binding_cstrings(section, message)
        assert sum(len(args) == 2 and len(_tokens(args[1])) == 1
                   and _tokens(args[1]) <= names for args in errors) == 1
    assert not re.search(r'@"?py_exc_new_with_value"?\(\s*i64\s+11\s*,', body)
    assert re.search(r'\bbr i1\b', body)
    conversions = {}
    for operation, count in (('inttoptr', 4), ('bitcast', 1), ('zext', 1), ('trunc', 1)):
        callee = 'user_pcc_ir_ir_IRBuilder_' + operation
        values = [(result, args) for result, target, args, _ in flow.calls
                  if result and target == callee and len(args) == 4]
        assert len(values) == count, operation
        conversions[operation] = values
    stores = [args for _r, callee, args, _ in flow.calls
              if callee == 'pcc_gc_store_return_root' and len(args) == 2 and args[1] != 'ptr null']
    assert len(stores) == 5 and len({args[0] for args in stores}) == 1
    root = stores[0][0]
    assert any(callee == 'pcc_gc_load_ptr' and args == ['ptr null', root]
               and result and re.search(r'^\s*ret ptr ' + re.escape(result) + '$', body, re.M)
               for result, callee, args, _ in flow.calls)
    # All supported conversion values, not merely calls in dead scaffolding,
    # supply the normal return root. Narrow/wide integer casts feed inttoptr.
    for result, _args in conversions['inttoptr']:
        assert sum(flow.reaches(args[1], {result}) for args in stores) == 1
    # The pointer-return branch joins the same local value with its retained
    # borrowed arm; admit only that exact two-arm identity, not general PHIs.
    bitcast = conversions['bitcast'][0][0]
    phi_returns = []
    for args in stores:
        token = next(iter(_tokens(args[1])), '')
        phi = re.search(r'^\s*' + re.escape(token) +
                        r' = phi ptr \[(%[\w.$]+), %[^\]]+\], \[(%[\w.$]+), %[^\]]+\]$',
                        body, re.M)
        if (phi and any(result == phi[2] and callee == 'pcc_gc_retain'
                        and operands == ['ptr ' + phi[1]] for result, callee, operands, _ in flow.calls)
                and flow.reaches(phi[1], {bitcast})):
            phi_returns.append(phi[1])
    assert len(phi_returns) == 1
    _dynamic_attribute_call(section, body, '_emit_expr', receiver={'%self'})
    for operation in ('zext', 'trunc'):
        result = conversions[operation][0][0]
        assert sum(flow.reaches(args[1], {result}) for _r, args in conversions['inttoptr']) == 1
    _literal(section, body, 'unsafe.int.addr')
    _literal(section, body, 'unsafe.ptr.cast')


_ADDRESS_ARGUMENT_SOURCE = """
ptr = self._unsafe_ptr_arg(expr)
expr_ty = getattr(expr, "ty", None)
if not (isinstance(expr_ty, DynType) and self._raw_addresses_are_ints()):
    return ptr
"""


def _require_address_argument_helper(source, section, definition):
    """An operand is what _unsafe_ptr_arg gives, or its untagged address."""
    owner = next(node for node in ast.parse(source).body
                 if isinstance(node, ast.ClassDef) and node.name == 'UnsafeIntrinsicMixin')
    method, = (node for node in owner.body if isinstance(node, ast.FunctionDef) and node.name == _ADDRESS_ARGUMENT)
    expected = ast.parse(_ADDRESS_ARGUMENT_SOURCE).body
    assert ast.get_docstring(method) is not None
    assert [ast.dump(node, include_attributes=False) for node in method.body[1:1 + len(expected)]] == [
        ast.dump(node, include_attributes=False) for node in expected]
    body = definition.group('body')
    if re.search(r'\bcall\b[^\n]*' + _reference(_POINTER_ARGUMENT_METHOD) + r'\(', body) is None:
        _dynamic_attribute_call(section, body, '_unsafe_ptr_arg', receiver={'%self'})
    for operation in ('ptrtoint', 'and_', 'icmp_unsigned', 'inttoptr'):
        _call(body, 'user_pcc_ir_ir_IRBuilder_' + operation)
    assert not re.search(r'@"?py_exc_new', body)


def require_tar_unsafe_methods(source, section, initializer_body, require_definition):
    """Only these two real compiler methods may contain their own NI branches."""
    _method_source(source)
    mutation = _definition(section, MUTATION_METHOD)
    dispatch = _definition(section, DISPATCH_METHOD)
    adapters = []
    for symbol, match in ((MUTATION_METHOD, mutation), (DISPATCH_METHOD, dispatch)):
        assert re.fullmatch(r'\s+(?:external\s+)?ptr\s+', match.group("header")), symbol
        args = match.group("args").split(',')
        assert len(args) == 3 and all(re.match(r'\s*ptr\s+%', arg) for arg in args), symbol
        adapter = symbol + "_method_native_adapter"
        require_definition(section, adapter)
        adapter_definition = _definition(section, adapter)
        assert re.fullmatch(r'\s+(?:external\s+)?ptr\s+', adapter_definition.group('header'))
        adapter_args = adapter_definition.group('args').split(',')
        assert len(adapter_args) == 2 and all(re.match(r'\s*ptr\s+%', arg) for arg in adapter_args)
        _call(adapter_definition.group('body'), symbol)
        _require_method_class_binding(section, initializer_body, symbol)
        adapters.append(adapter)
        assert re.search(r'\bbr i1\b', match.group("body")), (symbol, "no supported branch")
    body = mutation.group("body")
    assert len(re.findall(r'\bcall\b[^\n]*@"?py_exc_new"?\(\s*i64\s+11\s*,', body)) == 8
    assert not re.search(r'@"?py_exc_new_with_value"?\(\s*i64\s+11\s*,', body)
    for callee in ("user_pcc_ir_ir_IRBuilder_call2", "user_pcc_ir_ir_IRBuilder_sext",
                   _METHOD_PREFIX + "_unsafe_expect_arity"):
        _call(body, callee)
    pointer_symbols = []
    if re.search(r'\bcall\b[^\n]*' + _reference(_ADDRESS_ARGUMENT_METHOD) + r'\(', body) is None:
        _require_bound_unsafe_ptr_arguments(source, section, body)
        for symbol in (_ADDRESS_ARGUMENT_METHOD, _POINTER_ARGUMENT_METHOD):
            helper = _definition(section, symbol)
            assert re.fullmatch(r'\s+(?:external\s+)?ptr\s+', helper.group('header'))
            assert helper.group('args') == 'ptr %self, ptr %expr'
            if symbol == _POINTER_ARGUMENT_METHOD:
                # Its exact two invalid-type branches are intentional and
                # locally proved, so the generic strict oracle leaves it out.
                _require_pointer_argument_helper(source, section, helper)
            else:
                _require_address_argument_helper(source, section, helper)
                require_definition(section, symbol)
            adapter = symbol + '_method_native_adapter'
            adapter_definition = _definition(section, adapter)
            assert re.fullmatch(r'\s+(?:external\s+)?ptr\s+', adapter_definition.group('header'))
            adapter_args = adapter_definition.group('args').split(',')
            assert len(adapter_args) == 2 and all(re.match(r'\s*ptr\s+%', arg) for arg in adapter_args)
            _call(adapter_definition.group('body'), symbol)
            _require_method_class_binding(section, initializer_body, symbol)
            require_definition(section, adapter)
            pointer_symbols.extend((symbol, adapter))
    else:
        _call(body, _ADDRESS_ARGUMENT_METHOD)
    if re.search(r'\bcall\b[^\n]*' + _reference(_PLATFORM_TEXT_METHOD) + r'\(', body) is None:
        _require_bound_platform_text(source, section, body)
        helper = _definition(section, _PLATFORM_TEXT_METHOD)
        assert re.fullmatch(r'\s+(?:external\s+)?ptr\s+', helper.group('header'))
        assert helper.group('args') == 'ptr %self'
        adapter = _PLATFORM_TEXT_METHOD + '_method_native_adapter'
        adapter_definition = _definition(section, adapter)
        assert re.fullmatch(r'\s+(?:external\s+)?ptr\s+', adapter_definition.group('header'))
        adapter_args = adapter_definition.group('args').split(',')
        assert len(adapter_args) == 2 and all(re.match(r'\s*ptr\s+%', arg) for arg in adapter_args)
        _call(adapter_definition.group('body'), _PLATFORM_TEXT_METHOD)
        _require_method_class_binding(section, initializer_body, _PLATFORM_TEXT_METHOD)
        for symbol in (_PLATFORM_TEXT_METHOD, adapter):
            require_definition(section, symbol)
            pointer_symbols.append(symbol)
    else:
        _call(body, _PLATFORM_TEXT_METHOD)
    for literal in ("utime_file", "utime", "unsafe.utime_file.i32", "unsafe.utime_file",
                    *_MUTATION_DIAGNOSTICS):
        _literal(section, body, literal)
    direct = "user_pcc_frontends_python_codegen_ir_decl_helpers_IrDeclHelperMixin__declare_external_function"
    if re.search(r'\bcall\b[^\n]*' + _reference(direct) + r'\(', body) is None:
        _dynamic_attribute_call(section, body, "_declare_external_function")
    body = dispatch.group("body")
    assert len(re.findall(r'\bcall\b[^\n]*@"?py_exc_new_with_value"?\(\s*i64\s+11\s*,', body)) == 1
    assert not re.search(r'@"?py_exc_new"?\(\s*i64\s+11\s*,', body)
    if re.search(r'\bcall\b[^\n]*' + _reference(MUTATION_METHOD) + r'\(', body) is None:
        _require_bound_file_mutation_dispatch(source, section, body)
    else:
        _call(body, MUTATION_METHOD)
    for callee in ("user_" + _WINDOWS.replace(".", "_") + "_handles",
                   "user_" + _WINDOWS.replace(".", "_") + "_emit"):
        _call(body, callee)
    _literal(section, body, "win32")
    _literal(section, body, "unknown pcc.unsafe intrinsic ")
    return [MUTATION_METHOD, DISPATCH_METHOD, *adapters, *pointer_symbols]


def _canonical_local_frames(body):
    """Prove mapped local-frame pairs before using the same slot-flow checks."""
    if '_lifo_local_mapped(' not in body:
        return body
    enters, leaves, maps = {}, {}, {}
    for raw in body.splitlines():
        if not re.search(r'@pcc_gc_frame_(enter|leave)_lifo_local(?:_mapped)?\(', raw):
            continue
        enter = re.fullmatch(
            r'\s*call void (?:\(ptr, ptr\) )?@pcc_gc_frame_enter_lifo_local(_mapped)?'
            r'\(ptr ([@%][\w.$]+), ptr (%[\w.$]+)\)', raw)
        if enter:
            if enter[3] in enters:
                assert enter[3].startswith('%ret.shared.')
                assert (maps[enter[3]], enters[enter[3]]) == (enter[2], bool(enter[1]))
            maps[enter[3]] = enter[2]
            enters[enter[3]] = bool(enter[1])
        else:
            leave = re.fullmatch(
                r'\s*call void (?:\(ptr\) )?@pcc_gc_frame_leave_lifo_local(_mapped)?'
                r'\(ptr (%[\w.$]+)\)', raw)
            assert leave
            if leave[2] in leaves:
                assert leaves[leave[2]] == bool(leave[1])
            leaves[leave[2]] = bool(leave[1])
    assert enters and enters == leaves, 'mismatched local frame registration and cleanup'
    return re.sub(r'(@pcc_gc_frame_(?:enter|leave)_lifo_local)_mapped\(', r'\1(', body)


def _require_owned_registry_copy(section, body):
    """Only the class registry's exact authoritative-global root-copy seam."""
    body = _canonical_local_frames(body)
    lines = body.splitlines()
    assignments, blocks = {}, {}
    block = None
    for line in lines:
        if re.fullmatch(r'[\w.$]+:', line):
            block = '%' + line[:-1]
            blocks[block] = []
        elif block is not None:
            blocks[block].append(line.strip())
        match = re.fullmatch(r'\s*(%[^=]+?)\s*=\s*(.*)', line)
        if match:
            token = next(iter(_tokens(match[1])))
            assert token not in assignments
            assignments[token] = match[2]
    flow = _Flow(body, exact_addresses=True)

    def unique(rows):
        assert len(rows) == 1, 'missing or ambiguous owned registry copy'
        return rows[0]

    def global_pointer(name):
        definitions = [m['value'] for m in _GLOBAL.finditer(section) if m['symbol'].strip('"') == name]
        assert len(definitions) == 1 and re.fullmatch(r'(?:internal\s+)?global\s+ptr\s+null', definitions[0])
        return '@' + name

    registry = global_pointer('.modvar.' + _UNSAFE.replace('.', '_') + '.UNSAFE_INTRINSICS')
    status, args, instruction = unique([(r, a, line) for r, c, a, line in flow.calls
        if r and c == 'pcc_gc_root_copy' and len(a) == 2 and a[1] == 'ptr ' + registry
        and line.startswith('call i64 ')])
    assert re.fullmatch(r'ptr %[\w.$]+', args[0])
    slot = args[0][4:]
    assert assignments.get(slot) == 'alloca ptr'
    assert lines.count('  store ptr null, ptr ' + slot) == 1
    assert not flow.edges.get('*' + slot), 'foreign owning-root write'
    # No aliasing of this exact local or use by another ABI operation.
    allowed = {'pcc_gc_frame_enter_lifo_local', 'pcc_gc_root_copy',
               'py_cleanup_one_root_preserving_exception', 'pcc_gc_frame_leave_lifo_local',
               'pcc_gc_store_root'}
    for result, callee, operands, _line in flow.calls:
        if not any(slot in _tokens(operand) for operand in operands):
            continue
        assert callee in allowed
        if callee == 'pcc_gc_root_copy':
            assert result == status and operands == args
        elif callee == 'pcc_gc_store_root':
            assert operands == ['ptr ' + slot, 'ptr null']
        elif callee in ('pcc_gc_frame_leave_lifo_local', 'py_cleanup_one_root_preserving_exception'):
            assert operands == ['ptr ' + slot]
        else:
            assert len(operands) == 2 and operands[1] == 'ptr ' + slot
    for result, rhs in assignments.items():
        if slot in _tokens(rhs) and not rhs.startswith('call '):
            assert rhs == 'load ptr, ptr ' + slot

    def status_edges(value, containing=None):
        test = unique([t for t, rhs in assignments.items() if rhs == f'icmp slt i64 {value}, 0'])
        rows = containing if containing is not None else [row for block_rows in blocks.values() for row in block_rows]
        return unique([m.groups() for row in rows
                       if (m := re.fullmatch(r'br i1 ' + re.escape(test) + r', label (%[\w.$]+), label (%[\w.$]+)', row))])

    copy_block = unique([label for label, rows in blocks.items()
                         if status + ' = ' + instruction in rows])
    registration = unique([line for line in blocks[copy_block]
                           if 'call void' in line and 'pcc_gc_frame_enter_lifo_local(' in line
                           and line.endswith('ptr ' + slot + ')')])
    assert blocks[copy_block].index(registration) < blocks[copy_block].index(status + ' = ' + instruction)
    failure, success = status_edges(status, blocks[copy_block])
    assert failure != success and failure in blocks and success in blocks
    cleanup = unique([m[1] for row in blocks[failure]
                      if (m := re.fullmatch(r'br label (%[\w.$]+)', row))])
    assert cleanup in blocks
    assert any('py_cleanup_one_root_preserving_exception(ptr ' + slot + ')' in row for row in blocks[cleanup])
    assert any('pcc_gc_frame_leave_lifo_local(ptr ' + slot + ')' in row for row in blocks[cleanup])

    names = _binding_cstrings(section, '_UNSAFE_INTRINSICS')
    class_names = _binding_cstrings(section, 'UnsafeIntrinsicMixin')
    classes = {r for r, c, a, line in flow.calls if r and c == 'py_class_new'
               and line.startswith('call ptr ') and len(a) == 5
               and all(arg.startswith(kind) for arg, kind in zip(a, ('ptr ', 'ptr ', 'i32 ', 'ptr ', 'i32 ')))
               and _exact_address(a[0], assignments, class_names, '[21 x i8]')}
    assert len(classes) == 1
    class_global = global_pointer('.class.' + _UNSAFE.replace('.', '_') + '.UnsafeIntrinsicMixin')
    assert _binding_origin(flow, class_global, classes, rooted=True)
    setter, binder, operands, setter_line = unique([(r, c, a, line) for r, c, a, line in flow.calls
        if r and c in ('py_class_setattr_raw', 'py_class_bind_body_attr')
        and len(a) == 3 and line.startswith('call i64 ')
        and _exact_address(a[1], assignments, names, '[19 x i8]')])
    assert _binding_origin(flow, operands[0], classes)
    loaded = unique(list(_tokens(operands[2])))
    assert assignments.get(loaded) == 'load ptr, ptr ' + slot
    load_line = loaded + ' = ' + assignments[loaded]
    publication = setter + ' = ' + setter_line
    assert load_line in blocks[success] and publication in blocks[success]
    assert blocks[success].index(load_line) < blocks[success].index(publication)
    status_block = success
    if binder == 'py_class_bind_body_attr':
        # Live class-body binding also syncs method aliases. The pending
        # exception path must clean this exact slot before status handling.
        after = blocks[success][blocks[success].index(publication) + 1:]
        flag = unique([m[1] for row in after if (m := re.fullmatch(
            r'(%[\w.$]+) = call i64 (?:\(\) )?@"?py_err_occurred"?\(\)', row))])
        condition = unique([m[1] for row in after if (m := re.fullmatch(
            r'(%[\w.$]+) = icmp ne i64 ' + re.escape(flag) + r', 0', row))])
        raised, status_block = unique([m.groups() for row in after if (m := re.fullmatch(
            r'br i1 ' + re.escape(condition) + r', label (%[\w.$]+), label (%[\w.$]+)', row))])
        assert raised != status_block and raised in blocks and status_block in blocks
        assert [row for row in blocks[raised] if row][-1:] == ['br label ' + cleanup]
    setter_failure, setter_success = status_edges(setter, blocks[status_block])
    assert setter_failure != setter_success and setter_failure in blocks and setter_success in blocks
    assert 'br label ' + cleanup in blocks[setter_failure]
    clear = unique([i for i, line in enumerate(blocks[setter_success])
                    if 'pcc_gc_store_root(ptr ' + slot + ', ptr null)' in line])
    leave = unique([i for i, line in enumerate(blocks[setter_success])
                    if 'pcc_gc_frame_leave_lifo_local(ptr ' + slot + ')' in line])
    assert clear < leave


def _require_windows_signature_subscript(source, section, body):
    """Exact owned-global copy and tuple-unpack seam in windows_platform.emit."""
    body = _canonical_local_frames(body)
    tree = ast.parse(source)
    emit = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == 'emit']
    assert len(emit) == 1 and [a.arg for a in emit[0].args.args] == ['owner', 'intrinsic', 'expr']
    expected = ast.parse('result, arguments = _SIGNATURES[intrinsic]').body[0]
    assert ast.dump(emit[0].body[0], include_attributes=False) == ast.dump(expected, include_attributes=False)
    lines, assignments, blocks = body.splitlines(), {}, {}
    block = None
    for line in lines:
        if re.fullmatch(r'[\w.$]+:', line):
            block = '%' + line[:-1]
            blocks[block] = []
        elif block is not None:
            blocks[block].append(line.strip())
        if match := re.fullmatch(r'\s*(%[^=]+?)\s*=\s*(.*)', line):
            token = next(iter(_tokens(match[1])))
            assert token not in assignments
            assignments[token] = match[2]
    flow = _Flow(body, exact_addresses=True)

    def unique(rows):
        assert len(rows) == 1, 'missing or ambiguous Windows signature lookup operation'
        return rows[0]

    def slot(argument):
        assert re.fullmatch(r'ptr %[\w.$]+', argument)
        s = argument[4:]
        assert assignments.get(s) == 'alloca ptr'
        return s

    def block_for(instruction):
        return unique([label for label, rows in blocks.items() if instruction in rows])

    def status_edges(value, where):
        test = unique([t for t, rhs in assignments.items() if rhs == f'icmp slt i64 {value}, 0'])
        failure, success = unique([m.groups() for row in blocks[where]
            if (m := re.fullmatch(r'br i1 ' + re.escape(test) + r', label (%[\w.$]+), label (%[\w.$]+)', row))])
        assert failure != success and failure in blocks and success in blocks
        return failure, success

    def check_copy(value, arguments, instruction, where):
        destination = slot(arguments[0])
        assert lines.count('  store ptr null, ptr ' + destination) == 1
        registration = unique([row for row in blocks[where]
            if 'pcc_gc_frame_enter_lifo_local(' in row and row.endswith('ptr ' + destination + ')')])
        assert blocks[where].index(registration) < blocks[where].index(value + ' = ' + instruction)
        for result, rhs in assignments.items():
            if destination in _tokens(rhs) and not rhs.startswith('call '):
                assert rhs == 'load ptr, ptr ' + destination
        for _r, callee, a, _line in flow.calls:
            if not any(destination in _tokens(x) for x in a):
                continue
            if callee in ('pcc_gc_root_copy', 'pcc_gc_root_copy_local'):
                assert _r == value and a == arguments
            else:
                assert callee in ('pcc_gc_frame_enter_lifo_local', 'pcc_gc_frame_leave_lifo_local',
                    'py_cleanup_one_root_preserving_exception', 'py_cleanup_two_roots_preserving_exception',
                    'py_cleanup_three_roots_preserving_exception', 'pcc_gc_store_root')
                if callee == 'pcc_gc_store_root':
                    assert a == ['ptr ' + destination, 'ptr null']
        assert not any(re.match(r'\s*store ptr (?!null\b).*, ptr ' + re.escape(destination) + '$', line)
                       for line in lines)
        failure, success = status_edges(value, where)
        cleanup = unique([m[1] for row in blocks[failure]
                          if (m := re.fullmatch(r'br label (%[\w.$]+)', row))])
        assert cleanup in blocks
        assert any('py_cleanup_one_root_preserving_exception(ptr ' + destination + ')' in row
                   for row in blocks[cleanup])
        assert any('pcc_gc_frame_leave_lifo_local(ptr ' + destination + ')' in row
                   for row in blocks[cleanup])
        return destination, success

    global_name = '.modvar.' + _WINDOWS.replace('.', '_') + '._SIGNATURES'
    definitions = [m['value'] for m in _GLOBAL.finditer(section) if m['symbol'].strip('"') == global_name]
    assert len(definitions) == 1 and re.fullmatch(r'(?:internal\s+)?global\s+ptr\s+null', definitions[0])
    value, arguments, instruction = unique([(r, a, line) for r,c,a,line in flow.calls
        if r and c == 'pcc_gc_root_copy' and len(a) == 2
        and a[1] == 'ptr @' + global_name and line.startswith('call i64 ')])
    copy_block = block_for(value + ' = ' + instruction)
    receiver, key_block = check_copy(value, arguments, instruction, copy_block)
    key_status, key_args, key_instruction = unique([(r,a,line) for r,c,a,line in flow.calls
        if r and c == 'pcc_gc_root_copy_local' and len(a) == 3 and a[2] == 'i64 0'
        and r + ' = ' + line in blocks[key_block] and line.startswith('call i64 ')])
    key, lookup_block = check_copy(key_status, key_args, key_instruction, key_block)
    assert receiver != key
    # Later source statements can rebind intrinsic. Only its original entry
    # ownership before this exact key copy may supply the first lookup.
    key_line = unique([i for i,line in enumerate(lines)
                       if line.strip() == key_status + ' = ' + key_instruction])
    entry = _Flow('\n'.join(lines[:key_line]), exact_addresses=True)
    assert _binding_origin(entry, key_args[1], {'%intrinsic'}, rooted=True) == '%intrinsic'
    # The table is a dict display, so either read returns an owned value or
    # raises KeyError.
    lookup, operands, lookup_instruction = unique([(r,a,line) for r,c,a,line in flow.calls
        if r and c in ('py_obj_subscript', 'py_dict_getitem') and len(a) == 2
        and r + ' = ' + line in blocks[lookup_block]])
    for operand, copied in zip(operands, (receiver, key)):
        loaded = unique(list(_tokens(operand)))
        assert assignments.get(loaded) == 'load ptr, ptr ' + copied
        assert loaded + ' = ' + assignments[loaded] in blocks[lookup_block]
    unpack_slot = unique([m[1] for row in blocks[lookup_block]
        if (m := re.fullmatch(r'store ptr ' + re.escape(lookup) + r', ptr (%[\w.$]+)', row))])
    assert slot('ptr ' + unpack_slot) not in (receiver, key)
    assert lines.count('  store ptr null, ptr ' + unpack_slot) == 1
    assert any('pcc_gc_frame_enter_lifo_local(' in row and row.endswith('ptr ' + unpack_slot + ')')
               for row in blocks[copy_block])
    assert _binding_origin(flow, unpack_slot, {lookup}, rooted=True) == lookup
    err = unique([r for r,c,a,line in flow.calls if r and c == 'py_err_occurred'
                  and not a and r + ' = ' + line in blocks[lookup_block]])
    test = unique([t for t,rhs in assignments.items() if rhs == f'icmp ne i64 {err}, 0'])
    failure, success = unique([m.groups() for row in blocks[lookup_block]
        if (m := re.fullmatch(r'br i1 ' + re.escape(test) + r', label (%[\w.$]+), label (%[\w.$]+)', row))])
    assert failure in blocks and success in blocks and failure != success
    cleanup = unique([m[1] for row in blocks[failure] if (m := re.fullmatch(r'br label (%[\w.$]+)', row))])
    assert cleanup in blocks
    assert any('py_cleanup_three_roots_preserving_exception(ptr ' + unpack_slot + ', ptr ' + receiver
               + ', ptr ' + key + ')' in row for row in blocks[cleanup])
    for copied in (receiver, key):
        assert any('pcc_gc_frame_leave_lifo_local(ptr ' + copied + ')' in row for row in blocks[cleanup])
        clear = unique([i for i,row in enumerate(blocks[success])
                        if 'pcc_gc_store_root(ptr ' + copied + ', ptr null)' in row])
        leave = unique([i for i,row in enumerate(blocks[success])
                        if 'pcc_gc_frame_leave_lifo_local(ptr ' + copied + ')' in row])
        assert clear < leave

    def lookup_value(operand):
        return _binding_origin(flow, operand, {lookup}) == lookup

    # The owned table supplies a real two-item tuple, not an unrelated read.
    length = unique([r for r,c,a,_ in flow.calls
                     if r and c == 'py_tuple_len' and len(a) == 1 and lookup_value(a[0])])
    destinations = []
    index_zero_blocks = []
    for index in (0, 1):
        items = [r for r,c,a,_ in flow.calls if r and c == 'py_obj_getitem_i64'
                 and len(a) == 2 and a[1] == f'i64 {index}' and lookup_value(a[0])]
        # Exact tuple and generic indexed alternatives both publish to the
        # same owned item cell. Neither may change the index or destination.
        assert len(items) == 2
        if index == 0:
            index_zero_blocks = [unique([label for label, rows in blocks.items()
                if any(row.startswith(item + ' = ') for row in rows)]) for item in items]
        item_slots = [unique([m[1] for line in lines
            if (m := re.fullmatch(r'\s*store ptr ' + re.escape(item) + r', ptr (%[\w.$]+)', line))])
            for item in items]
        assert len(set(item_slots)) == 1
        item_slot = item_slots[0]
        slot('ptr ' + item_slot)
        move, move_args, move_line = unique([(r,a,line) for r,c,a,line in flow.calls
            if r and c == 'pcc_gc_root_move' and len(a) == 2 and a[1] == 'ptr ' + item_slot])
        destination = slot(move_args[0])
        status_edges(move, block_for(move + ' = ' + move_line))
        destinations.append(destination)
    assert len(set(destinations)) == 2
    generic_length = unique([r for r,c,a,_ in flow.calls
                     if r and c == 'py_obj_len' and len(a) == 1 and lookup_value(a[0])])
    # Both actual branches check two items before their respective index-zero read.
    checked_blocks = []
    for count in (length, generic_length):
        condition = unique([t for t,rhs in assignments.items() if rhs == f'icmp eq i64 {count}, 2'])
        target = unique([m[1] for line in lines
            if (m := re.fullmatch(r'\s*br i1 ' + re.escape(condition) + r', label (%[\w.$]+), label (%[\w.$]+)', line))])
        checked_blocks.append(target)
    assert set(checked_blocks) == set(index_zero_blocks)
    # The first unpacked code selects a type; the second supplies arity.
    result, arguments = destinations
    def loaded_from(operand, destination):
        return any(r and operand == 'ptr ' + r and c == 'pcc_gc_load_ptr'
                   and a == ['ptr null', 'ptr ' + destination] for r,c,a,_ in flow.calls)
    assert any(c == 'py_dict_getitem' and len(a) == 2 and loaded_from(a[1], result)
               for _r,c,a,_ in flow.calls)
    assert any(c == 'py_str_len' and len(a) == 1 and loaded_from(a[0], arguments)
               for _r,c,a,_ in flow.calls)


def _require_type_infer_owned_dict_get(source, section, body):
    """Prove the exact type-inference dict.get guarded native and generic arms."""
    body = _canonical_local_frames(body)
    owner = TAR_COMPILER_MODULES[5]
    function = [n for n in ast.parse(source).body if isinstance(n, ast.FunctionDef)
                and n.name == '_unsafe_intrinsic_return_type']
    assert len(function) == 1
    function = function[0]
    assert [a.arg for a in function.args.args] == ['ctx', 'name']
    statements = function.body[1:] if ast.get_docstring(function) else function.body
    assert ast.dump(statements[0]) == ast.dump(ast.parse(
        'ret_ty = _UNSAFE_INTRINSIC_RETURN_TYPES.get(name)').body[0])
    assert ast.dump(statements[1].test) == ast.dump(ast.parse('ret_ty is None', mode='eval').body)
    lines = [row.strip() for row in body.splitlines()]
    blocks, assignments = {}, {}
    block = None
    for row in lines:
        if re.fullmatch(r'[\w.$]+:', row):
            block = '%' + row[:-1]
            assert block not in blocks
            blocks[block] = []
        elif block is not None:
            if row:
                blocks[block].append(row)
        if match := re.fullmatch(r'(%[\w.$]+) = (.*)', row):
            assert match[1] not in assignments
            assignments[match[1]] = match[2]
    flow = _Flow(body, exact_addresses=True)

    def one(items):
        assert len(items) == 1, 'missing or ambiguous type-inference dict.get operation'
        return items[0]

    def call(name, predicate=lambda r, a: True):
        r, a, row = one([(r, a, row) for r, c, a, row in flow.calls
                         if c == name and predicate(r, a)])
        return r, a, row

    def where(row):
        return one([b for b, rows in blocks.items() if row in rows])

    def assigned(rhs):
        return one([r for r, value in assignments.items() if value == rhs])

    # Restrict these witnesses to the actual reachable CFG, not dead calls.
    successors = {b: set(re.findall(r'label (%[\w.$]+)', rows[-1]))
                  for b, rows in blocks.items() if rows}
    entry = next(iter(blocks))

    def reachable(start, blocked=()):
        seen, todo = set(), [start]
        while todo:
            block = todo.pop()
            if block in seen or block in blocked:
                continue
            assert block in successors
            seen.add(block)
            todo.extend(successors[block] - seen)
        return seen

    def dominates(a, b):
        assert b in reachable(entry) and b not in reachable(entry, (a,))

    def branch(condition, block):
        return one([m.groups() for row in blocks[block]
                    if (m := re.fullmatch(r'br i1 ' + re.escape(condition) +
                                          r', label (%[\w.$]+), label (%[\w.$]+)', row))])

    def edge(block):
        return one([m[1] for row in blocks[block]
                    if (m := re.fullmatch(r'br label (%[\w.$]+)', row))])

    def status(r, row):
        block = where(r + ' = ' + row)
        fail, ok = branch(assigned('icmp slt i64 ' + r + ', 0'), block)
        assert fail != ok and ok not in reachable(fail)
        return block, fail, ok

    def cleanup(block, slots):
        # Follow actual unconditional error edges, requiring every listed
        # root to be cleaned and left before the error return.
        seen, cleaned, left = set(), set(), set()
        while block not in seen:
            seen.add(block)
            for row in blocks[block]:
                if re.search(r'@py_cleanup_\w+_roots?_preserving_exception\(', row):
                    cleaned.update(_tokens(row))
                if '@pcc_gc_frame_leave_lifo_local(' in row:
                    left.update(_tokens(row))
            if block == '%err.exit':
                break
            block = edge(block)
        assert block == '%err.exit' and set(slots) <= cleaned and set(slots) <= left

    def slot(arg):
        assert re.fullmatch(r'ptr %[\w.$]+', arg)
        s = arg[4:]
        assert assignments.get(s) == 'alloca ptr'
        assert lines.count('store ptr null, ptr ' + s) == 1
        return s

    def enters(s, b):
        row = one([row for row in lines if '@pcc_gc_frame_enter_lifo_local(' in row
                   and row.endswith('ptr ' + s + ')')])
        assert row in blocks[b]

    def enters_before(s, b):
        # The check that the global is bound may stand between them.
        row = one([row for row in lines if '@pcc_gc_frame_enter_lifo_local(' in row
                   and row.endswith('ptr ' + s + ')')])
        if where(row) != b:
            dominates(where(row), b)

    def clear(s, b):
        rows = blocks[b]
        a = one([i for i,row in enumerate(rows) if '@pcc_gc_store_root(ptr ' + s + ', ptr null)' in row])
        z = one([i for i,row in enumerate(rows) if '@pcc_gc_frame_leave_lifo_local(ptr ' + s + ')' in row])
        assert a < z

    def loaded(arg, s):
        assert arg.startswith('ptr ') and assignments.get(arg[4:]) == 'load ptr, ptr ' + s

    def pending_success(b):
        err, _, row = call('py_err_occurred', lambda r,a: r is not None and
            r + ' = ' + assignments[r] in blocks[b])
        fail, ok = branch(assigned('icmp ne i64 ' + err + ', 0'), b)
        assert fail != ok
        return fail, ok

    def no_other_stores(s, values):
        stores = [row for row in lines if re.fullmatch(r'store ptr .+, ptr ' + re.escape(s), row)]
        assert Counter(stores) == Counter('store ptr ' + v + ', ptr ' + s for v in values)

    global_name = '.modvar.' + owner.replace('.', '_') + '._UNSAFE_INTRINSIC_RETURN_TYPES'
    definitions = [m['value'] for m in _GLOBAL.finditer(section)
                   if m['symbol'].strip('"') == global_name]
    assert len(definitions) == 1 and re.fullmatch(r'(?:internal )?global ptr null', definitions[0])
    r,a,row = call('pcc_gc_root_copy', lambda r,a: len(a)==2 and a[1]=='ptr @'+global_name)
    receiver = slot(a[0])
    b, fail, ready = status(r,row)
    enters_before(receiver,b)
    copy_block=b
    copy_status=r
    no_other_stores(receiver,['null'])
    cleanup(fail,[receiver])
    tag, a, row = call('py_obj_type_tag', lambda r,a: r is not None and len(a)==1
        and assignments.get(a[0][4:]) == 'load ptr, ptr '+receiver)
    assert where(tag+' = '+row)==ready
    fail, tagcheck = pending_success(ready)
    cleanup(fail,[receiver])
    # The fused route checks the tag call's pending error once. The
    # original route also checked it on the next continuation.
    is_dict = assigned('icmp eq i64 '+tag+', 6')
    compare_block = where(is_dict + ' = ' + assignments[is_dict])
    if tagcheck != compare_block:
        fail, tagcheck = pending_success(tagcheck)
        cleanup(fail,[receiver])
    assert tagcheck == compare_block
    native, generic = branch(is_dict,tagcheck)
    assert native != generic

    name_root = one([m[1] for row in lines if (m:=re.fullmatch(r'store ptr %name, ptr (%[\w.$]+)',row))])
    no_other_stores(name_root,['%name'])

    def key_copy(b):
        r,a,row = call('pcc_gc_root_copy_local',lambda r,a: r is not None
            and r+' = '+assignments[r] in blocks[b] and len(a)==3)
        assert a[1:]==['ptr '+name_root,'i64 1']
        s=slot(a[0]); enters(s,b); no_other_stores(s,['null'])
        _,fail,ok=status(r,row)
        cleanup(fail,[s,receiver])
        return s,ok,r

    key,lookup,key_status=key_copy(native)
    r,a,row=call('py_dict_get_default_slots')
    assert len(a)==4 and a[:2]==['ptr '+receiver,'ptr '+key]
    default,result=slot(a[2]),slot(a[3])
    join_result_registration = copy_block
    assert len({receiver,key,default,result})==4
    b,fail,ok=status(r,row); assert b==lookup
    enters(default,b); enters_before(result,join_result_registration)
    dominates(native,b); dominates(ready,b)
    none=one([m[1] for row in blocks[b] if (m:=re.fullmatch(r'store ptr (%[\w.$]+), ptr '+re.escape(default),row))])
    assert assignments[none]=='load ptr, ptr @py_None'
    no_other_stores(default,['null',none])
    cleanup(fail,[receiver,key,default,result])
    fail,ok=pending_success(ok); cleanup(fail,[receiver,key,default,result])
    for s in (default,key): clear(s,ok)
    native_success=ok
    join=edge(ok)

    attr,kind,a,row=one([(r,c,a,row) for r,c,a,row in flow.calls
        if r is not None and (c,len(a)) in (('py_obj_getattr',2),('py_obj_load_method',3))
        and assignments.get(a[0][4:])=='load ptr, ptr '+receiver])
    assert where(attr+' = '+row)==generic
    assert _exact_address(a[1], assignments, _binding_cstrings(section,'get'), '[4 x i8]')
    scratch=slot(a[2]) if kind=='py_obj_load_method' else None
    callable_slot=one([m[1] for row in blocks[generic] if
        (m:=re.fullmatch(r'store ptr '+re.escape(attr)+r', ptr (%[\w.$]+)',row))])
    slot('ptr '+callable_slot); enters(callable_slot,generic)
    no_other_stores(callable_slot,['null',attr])
    fail,attrcheck=pending_success(generic); cleanup(fail,[receiver,result,callable_slot])
    if scratch:
        # out_self is an unrooted scratch pointer, used only to decide whether
        # the original, still-rooted receiver must supply the implicit self.
        self_value = assigned('load ptr, ptr ' + scratch)
        bound = assigned('icmp ne ptr ' + self_value + ', null')
        flag = assigned('zext i1 ' + bound + ' to i64')
        assert [line for line in lines if scratch in _tokens(line)] == [
            scratch + ' = alloca ptr', 'store ptr null, ptr ' + scratch, attr + ' = ' + row,
            self_value + ' = ' + assignments[self_value]]
        expected = [v + ' = ' + assignments[v] for v in (self_value, bound, flag)]
        assert [line for line in blocks[attrcheck] if line in expected] == expected
    current=one([r for r,rhs in assignments.items() if rhs=='load ptr, ptr '+callable_slot
                 and r+' = '+rhs in blocks[attrcheck]])
    bad,good=branch(assigned('icmp eq ptr '+current+', null'),attrcheck)
    assert good not in reachable(bad)
    dominates(generic,good)
    item,pack,item_status=key_copy(good)
    owned_roots = 'py_obj_call_loaded_method_owned_roots'
    direct = scratch is not None and any(c==owned_roots and r+' = '+assignments[r] in blocks[pack]
                                         for r,c,a,_ in flow.calls if r)
    r,a,row=call(owned_roots if direct else 'py_tuple_from_owned_roots',lambda r,a: r is not None and
        r+' = '+assignments[r] in blocks[pack])
    if direct:
        # The resolved method borrows its one argument from the item's own
        # root, and the receiver only when out_self was filled.
        assert len(a)==5 and a[0]=='ptr '+callable_slot and a[3:]==['i64 1','ptr '+result]
        chosen = assigned('select i1 '+assigned('icmp ne i64 '+flag+', 0')+', ptr '+receiver+', ptr null')
        assert a[1]=='ptr '+chosen
        array=a[2][4:]
    else:
        assert len(a)==3 and a[1]=='i64 1'; array=a[0][4:]; args_slot=slot(a[2])
    assert assignments[array]=='alloca [1 x ptr]'
    gep=assigned('getelementptr [1 x ptr], ptr '+array+', i32 0, i32 0')
    assert 'store ptr '+item+', ptr '+gep in blocks[pack]
    assert sum(row=='store ptr '+item+', ptr '+gep for row in lines)==1
    assert not any(row.startswith('store ptr ') and row.endswith(', ptr '+gep) and row!='store ptr '+item+', ptr '+gep for row in lines)
    if direct:
        no_other_stores(result,['null'])
        invoke_block,fail,ok=status(r,row)
        assert invoke_block==pack
        release=[item,callable_slot]
        cleanup(fail,[receiver,result,*release])
    else:
        enters(args_slot,good)
        no_other_stores(args_slot,['null'])
        _,fail,ok=status(r,row); cleanup(fail,[item,args_slot,callable_slot,receiver,result])
        fail,ok=pending_success(ok); cleanup(fail,[item,args_slot,callable_slot,receiver,result])
        release=[args_slot,callable_slot]
    if direct:
        pass
    elif scratch:
        r,a,row=call('py_obj_call_loaded_method',lambda r,a: r is not None and len(a)==4
            and assignments.get(a[0][4:])=='load ptr, ptr '+callable_slot)
        invoke_block=where(r+' = '+row)
        assert invoke_block==ok and row.startswith('call ptr ')
        rows=blocks[ok]
        invoke_index=rows.index(r+' = '+row)
        for arg,s in zip(a[:3],(callable_slot,receiver,args_slot)):
            loaded(arg,s)
            assert arg[4:]+' = '+assignments[arg[4:]] in rows[:invoke_index]
        assert a[3]=='i64 '+flag
        no_other_stores(result,['null',r])
        assert invoke_index + 1 < len(rows) and rows[invoke_index+1]=='store ptr '+r+', ptr '+result
        assert any('@py_err_occurred(' in line for line in rows[invoke_index+2:])
    else:
        no_other_stores(result,['null'])
        r,a,row=call('py_obj_call_slots',lambda r,a: len(a)==4 and a[0]=='ptr '+callable_slot)
        assert a[1]=='ptr '+args_slot and a[3]=='ptr '+result
        kwargs=slot(a[2]); enters(kwargs,ok)
        none=one([m[1] for row in blocks[ok] if (m:=re.fullmatch(r'store ptr (%[\w.$]+), ptr '+re.escape(kwargs),row))])
        assert assignments[none]=='load ptr, ptr @py_None'; no_other_stores(kwargs,['null',none])
        invoke_block,fail,ok=status(r,row)
        release.insert(0,kwargs)
        cleanup(fail,[receiver,result,*release])
    assert invoke_block in reachable(good) and invoke_block not in reachable(native, (join,))
    dominates(good,invoke_block)
    fail,ok=pending_success(ok); cleanup(fail,[receiver,result,*release])
    for s in release: clear(s,ok)
    assert edge(ok)==join
    assert {b for b, targets in successors.items() if join in targets} == {ok, native_success}
    dominates(copy_block,join)
    owned = {receiver,key,default,result,item,*release}
    assert len(owned) == 4+len({item,*release}) and scratch not in owned
    # Each slot may participate only in the exact local protocol operations
    # witnessed above, and may never be overwritten by another call.
    allowed = {'pcc_gc_frame_enter_lifo_local', 'pcc_gc_frame_leave_lifo_local',
               'pcc_gc_root_copy', 'pcc_gc_root_copy_local',
               'py_dict_get_default_slots',
               'py_tuple_from_owned_roots', 'pcc_gc_take_slot', 'pcc_gc_store_root'}
    if direct:
        allowed.add(owned_roots)
    elif not scratch:
        allowed.add('py_obj_call_slots')
    for _r, callee, args, row in flow.calls:
        involved = set().union(*(_tokens(arg) for arg in args)) & owned
        if involved:
            assert callee in allowed or re.fullmatch(
                r'py_cleanup_(?:one|two|three|four|five)_roots?_preserving_exception', callee)
            if callee == 'pcc_gc_store_root':
                assert len(args) == 2 and args[1] == 'ptr null'
            if callee in ('pcc_gc_root_copy','pcc_gc_root_copy_local'):
                assert _r in (copy_status,key_status,item_status)
            if callee == 'pcc_gc_take_slot':
                assert args == ['ptr '+result]
    clear(receiver,join)
    taken,a,row=call('pcc_gc_take_slot',lambda r,a: a==['ptr '+result])
    assert where(taken+' = '+row)==join
    assert blocks[join].index(taken+' = '+row) > one([i for i,row in enumerate(blocks[join]) if '@pcc_gc_frame_leave_lifo_local(ptr '+result+')' in row])
    assert any('@pcc_gc_frame_leave_lifo_local(ptr '+result+')' in row for row in blocks[join])
    # Sole joined result becomes ret_ty, tested against None. Accept only
    # the exact fused identity and null-safe read shape as an alternative.
    resolved=one([r for r,rhs in assignments.items() if rhs in (
        'call ptr (ptr) @pcc_gc_resolve_owned_ptr(ptr '+taken+')',
        'select i1 1, ptr '+taken+', ptr '+taken)])
    ret=one([m[1] for row in lines if (m:=re.fullmatch(r'store ptr '+re.escape(resolved)+r', ptr (%[\w.$]+)',row))])
    slot('ptr '+ret); no_other_stores(ret,['null',resolved])
    assert ret not in owned
    assert where('store ptr '+resolved+', ptr '+ret) in reachable(join)
    fused=_fused_local_root_reads(section,body)
    value=one([r for r,rhs in assignments.items() if rhs==
        'call ptr (ptr, ptr) @pcc_gc_load_ptr(ptr null, ptr '+ret+')'
        and where(r+' = '+rhs)==where('store ptr '+resolved+', ptr '+ret)
        or fused.get(r)==ret and where(r+' = '+rhs)==where('store ptr '+resolved+', ptr '+ret)])
    compare=one([r for r,rhs in assignments.items() if rhs.startswith('icmp eq ptr '+value+', ')
        and assignments.get(rhs.split(', ')[1])=='load ptr, ptr @py_None'])
    compare_block=where(compare+' = '+assignments[compare])
    dominates(join,compare_block)
    branch(compare,compare_block)


def require_tar_attribute_module(name, source, section, remaining_sections, require_definition, *, bodies=None):
    """Return extra real code symbols for the unchanged PIDX/object checks."""
    if name not in TAR_COMPILER_MODULES:
        return []
    dictionaries = ("py_dict_new", "py_dict_new_presized", "py_dict_from_static_pairs", "py_static_aggregate_build")
    sets = ("py_frozenset_new", "py_frozenset_from_iterable")
    tuples = ("py_tuple_new", "py_tuple_from_static_items", "py_static_aggregate_build")
    tables = {
        TAR_COMPILER_MODULES[0]: (("_KERNEL32", sets),),
        CONSTANT_ONLY_MODULE: (("PLATFORM_MACHINE_ABIS", dictionaries),),
        _UNSAFE: (("UNSAFE_INTRINSICS", sets), ("_UNSAFE_INTRINSIC_FAMILIES", tuples)),
        _WINDOWS: (("_SIGNATURES", dictionaries),),
        TAR_COMPILER_MODULES[5]: (("_UNSAFE_INTRINSIC_RETURN_TYPES", dictionaries),),
    }
    required = []
    if name in tables:
        initializer, initializer_body = _initializer(section, name, tables[name], require_definition, bodies)
        required.append(initializer)
        if name == _UNSAFE:
            required.extend(require_tar_unsafe_methods(source, section, initializer_body, require_definition))
    consumers = {
        TAR_COMPILER_MODULES[0]: (("system_dll", "_KERNEL32"),),
        _UNSAFE: (("_unsafe_intrinsic_family", "_UNSAFE_INTRINSIC_FAMILIES"),),
        _WINDOWS: (("handles", "_SIGNATURES"), ("emit", "_SIGNATURES")),
        TAR_COMPILER_MODULES[5]: (("_unsafe_intrinsic_return_type", "_UNSAFE_INTRINSIC_RETURN_TYPES"),),
    }
    for function, table in consumers.get(name, ()):
        symbol = "user_" + name.replace(".", "_") + "_" + function
        require_definition(section, symbol, bodies=bodies)
        body = _definition(section, symbol).group("body")
        if name == _WINDOWS and function == 'emit':
            try:
                _table_use(body, _global_root(body, name, table))
            except AssertionError:
                _require_windows_signature_subscript(source, section, body)
        elif name == TAR_COMPILER_MODULES[5] and function == '_unsafe_intrinsic_return_type':
            try:
                _table_use(body, _global_root(body, name, table))
            except AssertionError:
                _require_type_infer_owned_dict_get(source, section, body)
        else:
            _table_use(body, _global_root(body, name, table))
    if name == CONSTANT_ONLY_MODULE:
        # This module is deliberately before its real consumer in MODULES.
        consumer_section = remaining_sections[_FREESTANDING]
        symbol = "user_" + _FREESTANDING.replace(".", "_") + "_freestanding_allowed_external_symbols"
        require_definition(consumer_section, symbol)
        _imported_table(consumer_section, _definition(consumer_section, symbol).group("body"), name, "PLATFORM_MACHINE_ABIS")
    if name == _FREESTANDING:
        symbol = "user_" + name.replace(".", "_") + "_freestanding_allowed_external_symbols"
        body = _definition(section, symbol).group("body")
        _imported_table(section, body, CONSTANT_ONLY_MODULE, "PLATFORM_MACHINE_ABIS")
        _imported_table(section, body, _WINDOWS, "_SIGNATURES")
        _literal(section, body, "utime_file")
        _literal(section, body, "utime")
    if name == _WINDOWS:
        definition = _definition(section, "user_" + name.replace(".", "_") + "_emit")
        body = definition.group("body")
        args = _arguments(definition.group('args'))
        assert len(args) == 3 and all(arg.startswith('ptr ') for arg in args)
        owner = _tokens(args[0])
        _literal(section, body, "pcc_win_")
        _dynamic_attribute_call(section, body, "_declare_external_function", receiver=owner)
        flow = _Flow(body)
        builder_names = _literal_symbols(section, 'builder')
        builders = {result for result, callee, operands, _ in flow.calls
                    if result and callee == 'py_obj_getattr' and len(operands) == 2
                    and flow.reaches(operands[0], owner) and flow.reaches(operands[1], builder_names)}
        assert builders, 'missing owner.builder lookup'
        _require_windows_builder_call(section, body, builders)
    if name == _UNSAFE:
        tree = ast.parse(source)
        owner = next(node for node in tree.body if isinstance(node, ast.ClassDef) and node.name == 'UnsafeIntrinsicMixin')
        assert any(isinstance(node, ast.Assign) and len(node.targets) == 1
                   and isinstance(node.targets[0], ast.Name) and node.targets[0].id == '_UNSAFE_INTRINSICS'
                   and isinstance(node.value, ast.Name) and node.value.id == 'UNSAFE_INTRINSICS' for node in owner.body)
        method = next(node for node in owner.body if isinstance(node, ast.FunctionDef) and node.name == '_is_unsafe_intrinsic')
        expected = ast.parse('return name in self._UNSAFE_INTRINSICS').body[0]
        assert len(method.body) == 1 and ast.dump(method.body[0], include_attributes=False) == ast.dump(expected, include_attributes=False)
        symbol = _METHOD_PREFIX + '_is_unsafe_intrinsic'
        require_definition(section, symbol)
        body = _definition(section, symbol).group('body')
        names = _literal_symbols(section, '_UNSAFE_INTRINSICS')
        flow = _Flow(body)
        getters = {result for result, callee, args, _ in flow.calls if result and callee == 'py_obj_getattr'
                   and len(args) == 2 and flow.reaches(args[1], names)}
        assert getters, 'missing class registry lookup'
        _table_use(body, getters)
        flow = _Flow(initializer_body)
        registry = _global_root(initializer_body, name, 'UNSAFE_INTRINSICS')
        if not any(callee == 'py_class_setattr_raw' and len(args) == 3 and flow.reaches(args[1], names)
                   and flow.reaches(args[2], registry) for _result, callee, args, _ in flow.calls):
            _require_owned_registry_copy(section, initializer_body)
        required.append(symbol)
    return required
