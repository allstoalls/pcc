"""Source/IR controls and one bounded strict host-IR check; no native execution."""

import ast
import hashlib
import json
from pathlib import Path
import re
import textwrap

import pytest

from tests import tar_attribute_strict_oracle as oracle
from tests.integration.test_worker_size_prior_closed_world import require_definition


class _Pool:
    def __init__(self):
        self.declarations = ''
        self.names = {}

    def name(self, value):
        if value not in self.names:
            name = f'@".literal.{len(self.names)}"'
            data = ''.join('\\' + format(byte, '02X') for byte in value.encode()) + '\\00'
            self.declarations += f'{name} = internal constant [{len(value.encode()) + 1} x i8] c"{data}"\n'
            self.names[value] = name
        return self.names[value]


def _function(symbol, body, *, method=False, adapter=False):
    result, args = ('ptr', 'ptr %self, ptr %intrinsic, ptr %expr') if method else ('void', '')
    if adapter:
        result, args = 'ptr', 'ptr %captures, ptr %args'
    return f'define external {result} @{symbol}({args}) {{\n{body}  ret {result}' + (
        ' null\n}\n' if result == 'ptr' else '\n}\n'
    )


def _source():
    diagnostics = oracle._MUTATION_DIAGNOSTICS
    body = ''.join(f'if intrinsic == {name!r}:\n    raise NotImplementedError({message!r})\n'
                   for name, message in zip(('open_file', 'rename_file', 'chmod_file'), diagnostics[:3]))
    body += textwrap.dedent(oracle._UTIME_BRANCH).strip() + '\n'
    body += ''.join(f'if intrinsic == {name!r}:\n    raise NotImplementedError({message!r})\n'
                    for name, message in zip(('symlink_file', 'utimens_file', 'sync_file'), diagnostics[4:7]))
    body += f'raise NotImplementedError({diagnostics[7]!r})\n'
    dispatch = textwrap.dedent(oracle._WINDOWS_BRANCH).strip() + '\n'
    dispatch += 'raise NotImplementedError(f"unknown pcc.unsafe intrinsic {intrinsic!r}")\n'
    return ('class UnsafeIntrinsicMixin:\n'
            '    _UNSAFE_INTRINSICS = UNSAFE_INTRINSICS\n'
            '    def _is_unsafe_intrinsic(self, name: str) -> bool:\n'
            '        return name in self._UNSAFE_INTRINSICS\n'
            '    def _emit_unsafe_file_mutation(self, intrinsic: str, expr: Call) -> ir.Value:\n'
            + textwrap.indent(body, '        ')
            + '    def _emit_unsafe_intrinsic_call(self, intrinsic: str, expr: Call) -> ir.Value:\n'
            + textwrap.indent(dispatch, '        '))


def _method_ir(pool):
    body = '  br i1 true, label %work, label %bad\nwork:\n'
    callees = ('user_pcc_ir_ir_IRBuilder_call2', 'user_pcc_ir_ir_IRBuilder_sext',
               oracle._METHOD_PREFIX + '_unsafe_expect_arity', oracle._ADDRESS_ARGUMENT_METHOD,
               oracle._METHOD_PREFIX + '_target_sys_platform_text',
               'user_pcc_frontends_python_codegen_ir_decl_helpers_IrDeclHelperMixin__declare_external_function')
    body += ''.join(f'  call ptr @{callee}()\n' for callee in callees)
    for literal in ('utime_file', 'utime', 'unsafe.utime_file.i32', 'unsafe.utime_file'):
        body += f'  call void @literal_use(ptr {pool.name(literal)})\n'
    for literal in oracle._MUTATION_DIAGNOSTICS:
        body += f'  call ptr @py_exc_new(i64 11, ptr {pool.name(literal)})\n'
    mutation = _function(oracle.MUTATION_METHOD, body, method=True)
    body = '  br i1 true, label %work, label %bad\nwork:\n'
    body += '  call ptr @py_exc_new_with_value(i64 11, ptr null)\n'
    for callee in (oracle.MUTATION_METHOD,
                   'user_pcc_frontends_python_codegen_windows_platform_handles',
                   'user_pcc_frontends_python_codegen_windows_platform_emit'):
        body += f'  call ptr @{callee}()\n'
    for literal in ('win32', 'unknown pcc.unsafe intrinsic '):
        body += f'  call void @literal_use(ptr {pool.name(literal)})\n'
    dispatch = _function(oracle.DISPATCH_METHOD, body, method=True)
    adapters = []
    class_global = '.class.' + oracle._UNSAFE.replace('.', '_') + '.UnsafeIntrinsicMixin'
    pool.declarations += f'@"{class_global}" = global ptr null\n'
    class_name = pool.name('UnsafeIntrinsicMixin')
    bindings = (f'  %class = call ptr @py_class_new(ptr {class_name}, ptr null, i32 0, ptr null, i32 0)\n'
                f'  store ptr %class, ptr @"{class_global}"\n'
                '  %capture_tuple = call ptr @py_tuple_new(i64 0)\n'
                '  store ptr %capture_tuple, ptr %captures\n'
                '  %signature_tuple = call ptr @py_tuple_new(i64 5)\n'
                '  store ptr %signature_tuple, ptr %signature\n'
                f'  call void @py_tuple_set_item(ptr %signature_tuple, i64 0, ptr {pool.name("__pcc_func_signature_v1__")})\n')
    for index, symbol in enumerate((oracle.MUTATION_METHOD, oracle.DISPATCH_METHOD)):
        adapter = symbol + '_method_native_adapter'
        adapters.append(_function(adapter, f'  call ptr @{symbol}()\n', adapter=True))
        name = pool.name(symbol[len(oracle._METHOD_PREFIX):])
        bindings += f'  %status{index} = call i64 @py_func_new_signature_slots(ptr %captures, ptr %signature, ptr @{adapter}, ptr {name}, ptr %output{index})\n'
        bindings += f'  %callable{index} = call ptr @pcc_gc_take_pinned_slot(ptr %output{index}, i64 0)\n'
        bindings += f'  store ptr %callable{index}, ptr %publication{index}\n'
        bindings += f'  %published_method{index} = load ptr, ptr %publication{index}\n'
        bindings += f'  call void @py_class_add_method(ptr %class, ptr {name}, ptr %published_method{index})\n'
        bindings += f'  call i64 @py_class_setattr_raw(ptr %class, ptr {name}, ptr %published_method{index})\n'
    return mutation + dispatch + ''.join(adapters), bindings


def _dynamic(pool, attribute, *, method=False, slots=False, suffix=''):
    name = pool.name(attribute)
    body = f'  %attribute{suffix} = getelementptr inbounds [1 x i8], ptr {name}, i32 0, i32 0\n'
    if method:
        body += f'  %callable{suffix} = call ptr @py_obj_load_method(ptr %owner, ptr %attribute{suffix}, ptr %self_slot)\n'
        body += f'  call ptr @py_obj_call_method(ptr %callable{suffix}, ptr %self, ptr %args)\n'
    else:
        body += f'  %callable{suffix} = call ptr @py_obj_getattr(ptr %owner, ptr %attribute{suffix})\n'
        if slots:
            body += f'  store ptr %callable{suffix}, ptr %root{suffix}\n'
            body += f'  call i64 @pcc_gc_root_copy_lease(ptr %copy{suffix}, ptr %root{suffix})\n'
            body += f'  call i64 @py_obj_call_slots(ptr %copy{suffix}, ptr %args, ptr %kwargs, ptr %out)\n'
        else:
            body += f'  call ptr @py_obj_call(ptr %callable{suffix}, ptr %args, ptr %kwargs)\n'
    return body


def _import(pool, module, table, index):
    module_name, table_name = pool.name(module), pool.name(table)
    return (f'  %module{index} = call ptr @py_compiled_module_import_by_name(ptr {module_name})\n'
            f'  store ptr %module{index}, ptr %module_root{index}\n'
            f'  %receiver{index} = call ptr @pcc_gc_load_ptr(ptr null, ptr %module_root{index})\n'
            f'  %member{index} = call ptr @py_obj_getattr(ptr %receiver{index}, ptr {table_name})\n'
            f'  store ptr %member{index}, ptr %member_root{index}\n'
            f'  call i64 @pcc_gc_root_copy_borrowed_lease(ptr %local{index}, ptr %member_root{index})\n'
            f'  %table{index} = load ptr, ptr %local{index}\n'
            f'  call void @py_dict_update(ptr %destination, ptr %table{index})\n')


def _fixture(name):
    pool = _Pool()
    tables = {
        oracle.TAR_COMPILER_MODULES[0]: (('_KERNEL32', 'py_frozenset_from_iterable'),),
        oracle.CONSTANT_ONLY_MODULE: (('PLATFORM_MACHINE_ABIS', 'py_static_aggregate_build'),),
        oracle._UNSAFE: (('UNSAFE_INTRINSICS', 'py_frozenset_new'), ('_UNSAFE_INTRINSIC_FAMILIES', 'py_static_aggregate_build')),
        oracle._WINDOWS: (('_SIGNATURES', 'py_static_aggregate_build'),),
        oracle.TAR_COMPILER_MODULES[5]: (('_UNSAFE_INTRINSIC_RETURN_TYPES', 'py_dict_new_presized'),),
    }
    declarations, initialization = '', ''
    for index, (table, constructor) in enumerate(tables.get(name, ())):
        slot = '.modvar.' + name.replace('.', '_') + '.' + table
        declarations += f'@"{slot}" = global ptr null\n'
        if name == oracle._UNSAFE and table == 'UNSAFE_INTRINSICS':
            initialization += ('  %registry_left = call ptr @py_frozenset_new()\n'
                               '  %registry_right = call ptr @py_frozenset_from_iterable(ptr %metadata)\n'
                               '  %table0 = call ptr @py_obj_or(ptr %registry_left, ptr %registry_right)\n')
        else:
            initialization += f'  %table{index} = call ptr @{constructor}()\n'
        initialization += f'  call void @pcc_gc_store_root(ptr @"{slot}", ptr %table{index})\n'
        initialization += f'  %published{index} = load ptr, ptr @"{slot}"\n'
        initialization += f'  call void @py_module_attr_set(ptr {pool.name(name)}, ptr {pool.name(table)}, ptr %published{index})\n'
    section = ''
    if name == oracle._UNSAFE:
        methods, bindings = _method_ir(pool)
        section += methods
        initialization += bindings
        registry = pool.name('_UNSAFE_INTRINSICS')
        slot = '.modvar.' + name.replace('.', '_') + '.UNSAFE_INTRINSICS'
        initialization += f'  %registry = load ptr, ptr @"{slot}"\n'
        initialization += f'  call i64 @py_class_setattr_raw(ptr %class, ptr {registry}, ptr %registry)\n'
        body = (f'  %registry = call ptr @py_obj_getattr(ptr %self, ptr {registry})\n'
                '  call i64 @py_obj_contains(ptr %registry, ptr %name)\n')
        section += _function(oracle._METHOD_PREFIX + '_is_unsafe_intrinsic', body)
    if tables.get(name):
        section += _function('_pcc_py_module_top_' + name.replace('.', '_'), initialization)
    consumers = {
        oracle.TAR_COMPILER_MODULES[0]: (('system_dll', '_KERNEL32'),),
        oracle._UNSAFE: (('_unsafe_intrinsic_family', '_UNSAFE_INTRINSIC_FAMILIES'),),
        oracle._WINDOWS: (('handles', '_SIGNATURES'), ('emit', '_SIGNATURES')),
        oracle.TAR_COMPILER_MODULES[5]: (('_unsafe_intrinsic_return_type', '_UNSAFE_INTRINSIC_RETURN_TYPES'),),
    }
    for function, table in consumers.get(name, ()):
        slot = '.modvar.' + name.replace('.', '_') + '.' + table
        body = f'  %value = load ptr, ptr @"{slot}"\n  call i64 @py_obj_contains(ptr %value, ptr %key)\n'
        if name == oracle._WINDOWS and function == 'emit':
            for literal in ('pcc_win_', 'builder'):
                body += f'  call void @literal_use(ptr {pool.name(literal)})\n'
            body += _dynamic(pool, '_declare_external_function', method=True, suffix='declare')
            body += f'  %builder = call ptr @py_obj_getattr(ptr %owner, ptr {pool.name("builder")})\n'
            body += _dynamic(pool, 'call', slots=True, suffix='call').replace('ptr %owner,', 'ptr %builder,')
        emitted = _function('user_' + name.replace('.', '_') + '_' + function, body,
                            method=name == oracle._WINDOWS and function == 'emit')
        if name == oracle._WINDOWS and function == 'emit':
            emitted = emitted.replace('ptr %self, ptr %intrinsic, ptr %expr', 'ptr %owner, ptr %intrinsic, ptr %expr')
        section += emitted
    remaining = {}
    if name in (oracle.CONSTANT_ONLY_MODULE, oracle._FREESTANDING):
        consumer_pool = _Pool()
        body = _import(consumer_pool, oracle.CONSTANT_ONLY_MODULE, 'PLATFORM_MACHINE_ABIS', 0)
        body += _import(consumer_pool, oracle._WINDOWS, '_SIGNATURES', 1)
        for literal in ('utime_file', 'utime'):
            body += f'  call void @literal_use(ptr {consumer_pool.name(literal)})\n'
        consumer = consumer_pool.declarations + _function('user_' + oracle._FREESTANDING.replace('.', '_')
                                                         + '_freestanding_allowed_external_symbols', body)
        if name == oracle._FREESTANDING:
            section = consumer
        else:
            remaining[oracle._FREESTANDING] = consumer
    return declarations + pool.declarations + section, remaining


@pytest.mark.parametrize('name', oracle.TAR_COMPILER_MODULES)
def test_six_strict_compiler_modules_require_real_tables_and_consumers(name, record_property):
    section, remaining = _fixture(name)
    required = oracle.require_tar_attribute_module(name, _source(), section, remaining, require_definition)
    assert bool(required) == (name != oracle._FREESTANDING)
    if name == oracle._FREESTANDING:
        # Exact fused_protocol_pass lowering of a local root read. Only the
        # identity of the loaded contents matters, not a writable alias.
        null_word = "@.pcc.gc.null.slot = internal constant ptr null"
        fused = section + null_word + "\n"
        for index in (0, 1):
            slot = f"%local{index}"
            value = f"%table{index}"
            old = f"  {value} = load ptr, ptr {slot}\n"
            new = (
                f"  {value}.pcc.null = icmp eq ptr {slot}, null\n"
                f"  {value}.pcc.slot = select i1 {value}.pcc.null, ptr @.pcc.gc.null.slot, ptr {slot}\n"
                f"  {value} = load ptr, ptr {value}.pcc.slot\n"
            )
            assert fused.count(old) == 1
            fused = fused.replace(
                f"  call i64 @pcc_gc_root_copy_borrowed_lease(ptr {slot},",
                f"  {slot} = alloca ptr\n  call i64 @pcc_gc_root_copy_borrowed_lease(ptr {slot},",
                1,
            ).replace(old, new, 1)
        oracle.require_tar_attribute_module(name, _source(), fused, remaining, require_definition)
        damages = [
            (null_word, null_word.replace("constant", "global")),
            (null_word, null_word.replace("ptr null", "ptr @unrelated")),
            (null_word, ""),
            (null_word, null_word + "\n" + null_word),
        ]
        for index in (0, 1):
            slot = f"%local{index}"
            value = f"%table{index}"
            guard = f"{value}.pcc.null = icmp eq ptr {slot}, null"
            choice = f"{value}.pcc.slot = select i1 {value}.pcc.null, ptr @.pcc.gc.null.slot, ptr {slot}"
            load = f"{value} = load ptr, ptr {value}.pcc.slot"
            damages.extend((
                (guard, guard.replace("icmp eq", "icmp ne")),
                (guard, guard.replace(slot, "%unrelated")),
                (choice, choice.replace(f"i1 {value}.pcc.null", "i1 true")),
                (choice, choice.replace(f"ptr @.pcc.gc.null.slot, ptr {slot}",
                                        f"ptr {slot}, ptr @.pcc.gc.null.slot")),
                (choice, choice.replace("ptr @.pcc.gc.null.slot", "ptr @unrelated")),
                (choice, choice.replace(f"ptr {slot}", "ptr %unrelated")),
                (load, load.replace(f"{value}.pcc.slot", "%unrelated")),
                (f"{slot} = alloca ptr", f"{slot} = alloca i64"),
                (f"{slot} = alloca ptr", ""),
                (choice + "\n", choice + "\n  call void @unrelated()\n"),
            ))
        for old, damaged in damages:
            assert fused.count(old) == 1, old
            with pytest.raises(AssertionError, match="no bound table operation"):
                oracle.require_tar_attribute_module(name, _source(), fused.replace(old, damaged, 1),
                                                    remaining, require_definition)
    if name == oracle.TAR_COMPILER_MODULES[5]:
        record_property("type_infer_owned_dict_get_controls", _check_type_infer_owned_dict_get())
    if name == oracle._WINDOWS:
        record_property("windows_owned_signature_subscript_controls", _check_windows_owned_signature_subscript())
        _check_windows_builder_snapshot()
    if name == oracle._UNSAFE:
        assert oracle.MUTATION_METHOD in required and oracle.DISPATCH_METHOD in required
        assert len(required) == 6
        _check_static_unsafe_method_signatures_keep_real_class_binding()
        record_property("bound_pointer_argument_controls", _check_owned_pointer_argument_calls())
        record_property("bound_platform_dispatch_controls", _check_bound_platform_and_dispatch_calls())
        record_property("pointer_helper_error_controls", _check_pointer_helper_intentional_errors())
        record_property("registry_root_copy_controls", _check_owned_registry_root_copy())
        checked = ["static-signature"]
        for alias in ("bitcast", "zero_gep"):
            _check_method_binding_preserves_exact_class_root_address_aliases(alias)
            checked.append("class-root-" + alias)
        for damage in _STATIC_METHOD_BINDING_DAMAGES:
            _check_static_unsafe_method_binding_rejects_malformed_or_detached_values(damage)
            checked.append("reject-" + damage)
        assert len(checked) == 3 + len(_STATIC_METHOD_BINDING_DAMAGES)
        record_property("static_method_binding_controls", json.dumps(checked))
        section, body = _static_constructor_binding_fixture()
        oracle.require_tar_unsafe_methods(_source(), section, body, require_definition)
        constructor_checks = ["static-constructor"]
        for alias in ("bitcast", "zero_gep"):
            _check_method_binding_preserves_exact_class_root_address_aliases(alias, constructor=True)
            constructor_checks.append("class-root-" + alias)
        for damage in _STATIC_CONSTRUCTOR_SHARED_DAMAGES:
            _check_static_unsafe_method_binding_rejects_malformed_or_detached_values(damage, constructor=True)
            constructor_checks.append("reject-" + damage)
        for damage in _STATIC_CONSTRUCTOR_DAMAGES:
            _check_static_constructor_binding_rejects_damage(damage)
            constructor_checks.append("reject-" + damage)
        assert len(constructor_checks) == 3 + len(_STATIC_CONSTRUCTOR_SHARED_DAMAGES) + len(_STATIC_CONSTRUCTOR_DAMAGES)
        record_property("static_constructor_binding_controls", json.dumps(constructor_checks))


@pytest.mark.parametrize('name', (
    oracle.TAR_COMPILER_MODULES[0], oracle.CONSTANT_ONLY_MODULE, oracle._UNSAFE,
    oracle._WINDOWS, oracle.TAR_COMPILER_MODULES[5],
))
@pytest.mark.parametrize('damage', ('constructor', 'publication', 'consumer', 'initializer', 'detached_value'))
def test_table_oracle_rejects_dormant_or_unbound_tables(name, damage):
    section, remaining = _fixture(name)
    if damage == 'constructor':
        for call in ('py_dict_new_presized', 'py_frozenset_from_iterable', 'py_frozenset_new', 'py_static_aggregate_build'):
            section = section.replace('@' + call + '(', '@unowned_constructor(')
    elif damage == 'publication':
        section = section.replace('@py_module_attr_set(', '@not_a_publication(')
    elif damage == 'initializer':
        section = section.replace('define external void @_pcc_py_module_top_', 'define external void @unrelated_initializer_')
    elif damage == 'detached_value':
        section = section.replace(', ptr %table0)', ', ptr %unrelated)')
    elif name == oracle.CONSTANT_ONLY_MODULE:
        remaining[oracle._FREESTANDING] = remaining[oracle._FREESTANDING].replace('ptr %receiver0,', 'ptr %unrelated,')
    else:
        section = section.replace('ptr %value, ptr %key', 'ptr %unrelated, ptr %key')
    with pytest.raises(AssertionError):
        oracle.require_tar_attribute_module(name, _source(), section, remaining, require_definition)


@pytest.mark.parametrize('damage', (
    'left_constructor', 'right_constructor', 'missing_left', 'missing_right',
    'constructor_arity', 'constructor_return_type', 'constructor_argument_type',
    'left_operand', 'right_operand', 'ambiguous_operand', 'unknown_root_value',
    'same_constructor', 'wrong_operator', 'wrong_callee', 'wrong_arity',
    'wrong_return_type', 'wrong_argument_type', 'detached_result', 'ignored_union',
    'substituted_global', 'publication', 'class_binding', 'consumer',
))
def test_unsafe_registry_requires_its_fresh_owned_set_union(damage):
    section, remaining = _fixture(oracle._UNSAFE)
    replacements = {
        'left_constructor': ('%registry_left = call ptr @py_frozenset_new()',
                             '%registry_left = call ptr @py_dict_new()'),
        'right_constructor': ('%registry_right = call ptr @py_frozenset_from_iterable(ptr %metadata)',
                              '%registry_right = call ptr @py_dict_new()'),
        'missing_left': ('%registry_left = call ptr @py_frozenset_new()', ''),
        'missing_right': ('%registry_right = call ptr @py_frozenset_from_iterable(ptr %metadata)', ''),
        'constructor_arity': ('@py_frozenset_from_iterable(ptr %metadata)', '@py_frozenset_from_iterable()'),
        'constructor_return_type': ('%registry_right = call ptr @py_frozenset_from_iterable(',
                                    '%registry_right = call i64 @py_frozenset_from_iterable('),
        'constructor_argument_type': ('@py_frozenset_from_iterable(ptr %metadata)',
                                      '@py_frozenset_from_iterable(i64 %metadata)'),
        'left_operand': ('@py_obj_or(ptr %registry_left,', '@py_obj_or(ptr %unrelated,'),
        'right_operand': ('@py_obj_or(ptr %registry_left, ptr %registry_right)',
                          '@py_obj_or(ptr %registry_left, ptr %unrelated)'),
        'ambiguous_operand': ('%table0 = call ptr @py_obj_or(ptr %registry_left, ptr %registry_right)',
                              'store ptr %registry_left, ptr %mixed\n'
                              '  store ptr %registry_right, ptr %mixed\n'
                              '  %ambiguous = load ptr, ptr %mixed\n'
                              '  %table0 = call ptr @py_obj_or(ptr %ambiguous, ptr %registry_right)'),
        'unknown_root_value': ('%table0 = call ptr @py_obj_or(ptr %registry_left, ptr %registry_right)',
                               'store ptr %registry_left, ptr %mixed\n'
                               '  store ptr %unrelated, ptr %mixed\n'
                               '  %ambiguous = load ptr, ptr %mixed\n'
                               '  %table0 = call ptr @py_obj_or(ptr %ambiguous, ptr %registry_right)'),
        'same_constructor': ('@py_obj_or(ptr %registry_left, ptr %registry_right)',
                             '@py_obj_or(ptr %registry_left, ptr %registry_left)'),
        'wrong_operator': ('@py_obj_or(', '@py_obj_xor('),
        'wrong_callee': ('@py_obj_or(', '@unrelated('),
        'wrong_arity': ('@py_obj_or(ptr %registry_left, ptr %registry_right)',
                        '@py_obj_or(ptr %registry_left)'),
        'wrong_return_type': ('%table0 = call ptr @py_obj_or(', '%table0 = call i64 @py_obj_or('),
        'wrong_argument_type': ('@py_obj_or(ptr %registry_left,', '@py_obj_or(i64 %registry_left,'),
        'detached_result': (', ptr %table0)', ', ptr %unrelated)'),
        'ignored_union': (', ptr %table0)', ', ptr %registry_left)'),
        'substituted_global': ('ptr @".modvar.' + oracle._UNSAFE.replace('.', '_') + '.UNSAFE_INTRINSICS", ptr %table0)',
                               'ptr %unrelated_global, ptr %table0)'),
        'publication': (', ptr %published0)', ', ptr %unrelated)'),
        'class_binding': (', ptr %registry)', ', ptr %unrelated)'),
        'consumer': ('@py_obj_contains(ptr %registry,', '@py_obj_contains(ptr %unrelated,'),
    }
    old, new = replacements[damage]
    assert old in section
    section = section.replace(old, new)
    with pytest.raises(AssertionError):
        oracle.require_tar_attribute_module(oracle._UNSAFE, _source(), section, remaining, require_definition)


def test_union_result_does_not_inherit_operand_identity():
    flow = oracle._Flow('  %result = call ptr @py_obj_or(ptr %left, ptr %right)\n')
    assert not flow.reaches('%result', {'%left', '%right'})
    _check_nested_unions_return_only_the_outermost_result()


def _check_nested_unions_return_only_the_outermost_result():
    sets = ''.join(f'  %{name} = call ptr @py_frozenset_new()\n' for name in ('a', 'b', 'c'))
    inner = '  %inner = call ptr @py_obj_or(ptr %a, ptr %b)\n'

    def results(text):
        return oracle._owned_set_union_results(oracle._Flow(sets + text))

    assert results(inner) == {'%inner'}
    assert results(inner + '  %outer = call ptr @py_obj_or(ptr %inner, ptr %c)\n') == {'%outer'}
    assert results(inner + '  store ptr %inner, ptr %slot\n  %loaded = load ptr, ptr %slot\n'
                   '  %outer = call ptr @py_obj_or(ptr %loaded, ptr %c)\n') == {'%outer'}
    # A repeated constructor, an unknown operand or another operator adds no set.
    for damaged in ('@py_obj_or(ptr %inner, ptr %a)', '@py_obj_or(ptr %inner, ptr %unknown)',
                    '@py_obj_or(ptr %inner, ptr %inner)', '@py_obj_xor(ptr %inner, ptr %c)'):
        assert results(inner + '  %outer = call ptr ' + damaged + '\n') == {'%inner'}


def test_other_table_initializers_do_not_admit_set_union_results():
    name = oracle.TAR_COMPILER_MODULES[0]
    section, remaining = _fixture(name)
    section = section.replace(
        '%table0 = call ptr @py_frozenset_from_iterable()',
        '%left = call ptr @py_frozenset_new()\n'
        '  %right = call ptr @py_frozenset_new()\n'
        '  %table0 = call ptr @py_obj_or(ptr %left, ptr %right)',
    )
    with pytest.raises(AssertionError):
        oracle.require_tar_attribute_module(name, _source(), section, remaining, require_definition)


@pytest.mark.parametrize('old,new', (
    ('("darwin", "linux")', '("darwin", "win32")'),
    ('self._unsafe_expect_arity(intrinsic, expr, 2)', 'self._unsafe_expect_arity(intrinsic, expr, 1)'),
    ('[_CSTR, _CSTR]', '[_CSTR]'),
    ('self.builder.sext(raw, _I64', 'self.builder.zext(raw, _I64'),
    ('== "win32"', '== "linux"'),
    ('return emit(self, intrinsic, expr)', 'return None'),
    ('unknown pcc.unsafe intrinsic', 'silently unsupported'),
    (oracle._MUTATION_DIAGNOSTICS[4], 'unproved symlink diagnostic'),
    (oracle._MUTATION_DIAGNOSTICS[5], 'unproved utimens diagnostic'),
    ('if intrinsic == "utime_file":', 'raise NotImplementedError(intrinsic)\n        if intrinsic == "utime_file":'),
))
def test_method_source_oracle_rejects_changed_supported_or_diagnostic_contract(old, new):
    with pytest.raises(AssertionError):
        oracle._method_source(_source().replace(old, new))


@pytest.mark.parametrize('damage', (
    'call2', 'sext', 'windows_emit', 'signature', 'literal', 'binding', 'diagnostic_count', 'adapter',
    'py_cpy', 'strict_stub', 'extra_dynamic_diagnostic', 'adapter_signature', 'factory_argument',
    'class_setter', 'class_value', 'callable_value', 'signature_value', 'capture_value',
))
def test_method_ir_oracle_rejects_stub_signature_binding_and_callee_replacements(damage):
    pool = _Pool()
    section, binding = _method_ir(pool)
    section = pool.declarations + section
    replacements = {
        'call2': ('@user_pcc_ir_ir_IRBuilder_call2(', '@unrelated('),
        'sext': ('@user_pcc_ir_ir_IRBuilder_sext(', '@unrelated('),
        'windows_emit': ('@user_pcc_frontends_python_codegen_windows_platform_emit(', '@unrelated('),
        'signature': ('ptr %self, ptr %intrinsic, ptr %expr', 'i64 %self, ptr %intrinsic, ptr %expr'),
        'literal': ('call void @literal_use(ptr ' + pool.name('utime_file') + ')', 'call void @unrelated()'),
        'diagnostic_count': ('@py_exc_new(i64 11,', '@py_exc_new(i64 3,'),
        'adapter': ('call ptr @' + oracle.MUTATION_METHOD + '()', 'call ptr @unrelated()'),
        'py_cpy': ('@user_pcc_ir_ir_IRBuilder_call2(', '@py_cpy_call('),
        'strict_stub': ('@user_pcc_ir_ir_IRBuilder_call2(', '@strict.nolib.stub('),
        'extra_dynamic_diagnostic': ('work:\n', 'work:\n  call ptr @py_exc_new_with_value(i64 11, ptr null)\n'),
        'adapter_signature': ('ptr %captures, ptr %args', 'ptr %captures'),
    }
    if damage == 'binding':
        binding = binding.replace('@py_func_new_signature_slots(', '@unrelated(')
    elif damage == 'factory_argument':
        binding = binding.replace('ptr %signature, ptr @', 'ptr %signature, ptr %wrong, ptr @')
    elif damage == 'signature_value':
        binding = binding.replace('store ptr %signature_tuple,', 'store ptr %wrong,')
    elif damage == 'capture_value':
        binding = binding.replace('store ptr %capture_tuple,', 'store ptr %wrong,')
    elif damage == 'class_setter':
        binding = binding.replace('@py_class_add_method(', '@unrelated(')
    elif damage == 'class_value':
        binding = binding.replace('@py_class_add_method(ptr %class,', '@py_class_add_method(ptr %other_class,')
    elif damage == 'callable_value':
        binding = binding.replace(', ptr %published_method0)', ', ptr %unrelated)')
    else:
        old, new = replacements[damage]
        section = section.replace(old, new, 1)
    with pytest.raises(AssertionError):
        oracle.require_tar_unsafe_methods(_source(), section, binding, require_definition)


@pytest.mark.parametrize('route', ('direct', 'method', 'slots'))
@pytest.mark.parametrize('damage', ('none', 'wrong_attribute', 'detached_callable', 'detached_receiver'))
def test_dynamic_calls_require_the_named_attribute_callable_and_receiver(route, damage):
    pool = _Pool()
    body = _dynamic(pool, 'call', method=route == 'method', slots=route == 'slots')
    pool.name('other')
    if damage == 'wrong_attribute':
        body = body.replace(pool.name('call'), pool.name('other'))
    elif damage == 'detached_callable':
        body = body.replace('ptr %callable,', 'ptr %unrelated,')
        body = body.replace('store ptr %callable,', 'store ptr %unrelated,')
    elif damage == 'detached_receiver':
        body = body.replace('ptr %owner,', 'ptr %unrelated,')
    if damage == 'none':
        oracle._dynamic_attribute_call(pool.declarations, body, 'call', receiver={'%owner'})
    else:
        with pytest.raises(AssertionError):
            oracle._dynamic_attribute_call(pool.declarations, body, 'call', receiver={'%owner'})


def test_new_oracle_does_not_change_previous_module_requirements():
    assert oracle.require_tar_attribute_module('pcc.backend.elf_x86_64', '', '', {}, require_definition) == []


def test_original_symbol_oracle_still_rejects_notimplemented_stub():
    with pytest.raises(AssertionError):
        require_definition(_function('old_symbol', '  call ptr @py_exc_new(i64 11, ptr null)\n'), 'old_symbol')


def _current_printer(section, *, holder='constant', alias='bitcast', retained='%value'):
    """Rewrite a fixture into the shapes the current IR printer emits.

    Calls carry their function type, module roots are stored through a
    bitcast slot, consumers retain the loaded table before using it and
    literal objects reach their users through constant static item arrays.
    """
    count = iter(range(1_000_000))

    def store(match):
        index = next(count)
        cast = (f'bitcast ptr {match[1]} to ptr' if alias == 'bitcast'
                else f'getelementptr inbounds ptr, ptr {match[1]}, i64 1')
        return (f'%root.slot{index} = {cast}\n'
                f'  call void @pcc_gc_store_root(ptr %root.slot{index}, ptr {match[2]})')

    section = re.sub(r'call void @pcc_gc_store_root\(ptr (@"[^"]+"), ptr (%\w+)\)', store, section)
    section = section.replace(
        'call i64 @py_obj_contains(ptr %value, ptr %key)',
        f'%retained = call ptr @pcc_gc_retain(ptr {retained})\n'
        '  call i64 @py_obj_contains(ptr %retained, ptr %key)')
    items = []

    def literal(match):
        index = next(count)
        items.append(f'@".static.items.{index}" = internal {holder} [1 x ptr] [ptr bitcast (ptr {match[1]} to ptr)]\n')
        return f'%items{index} = getelementptr inbounds [1 x ptr], ptr @".static.items.{index}", i32 0, i32 0'

    section = re.sub(r'call void @literal_use\(ptr (@"\.literal\.\d+")\)', literal, section)
    section = re.sub(r'\bcall (\w+) @', r'call \1 (ptr) @', section)
    return ''.join(items) + section


def _current_fixture(name, **shape):
    section, remaining = _fixture(name)
    return (_current_printer(section, **shape),
            {key: _current_printer(value, **shape) for key, value in remaining.items()})


@pytest.mark.parametrize('name', oracle.TAR_COMPILER_MODULES)
def test_strict_modules_accept_the_current_printer_shapes(name):
    section, remaining = _current_fixture(name)
    assert '@pcc_gc_retain(' in section or name in (oracle.CONSTANT_ONLY_MODULE, oracle._FREESTANDING)
    required = oracle.require_tar_attribute_module(name, _source(), section, remaining, require_definition)
    assert bool(required) == (name != oracle._FREESTANDING)


@pytest.mark.parametrize('name,damage', (
    (oracle._FREESTANDING, 'mutable_holder'),
    (oracle._UNSAFE, 'mutable_holder'),
    (oracle.CONSTANT_ONLY_MODULE, 'offset_alias'),
    (oracle.TAR_COMPILER_MODULES[5], 'offset_alias'),
    (oracle.TAR_COMPILER_MODULES[0], 'retained_other'),
    (oracle._WINDOWS, 'retained_other'),
))
def test_current_printer_shapes_still_reject_unbound_tables_and_literals(name, damage):
    shape = {'mutable_holder': {'holder': 'global'}, 'offset_alias': {'alias': 'offset'},
             'retained_other': {'retained': '%unrelated'}}[damage]
    section, remaining = _current_fixture(name, **shape)
    with pytest.raises(AssertionError):
        oracle.require_tar_attribute_module(name, _source(), section, remaining, require_definition)


def test_production_unsafe_registry_union_has_owned_strict_ir(tmp_path, monkeypatch, record_property):
    """Use the exact initializer and real exports, without the full closure."""
    from pcc.frontends.python.codegen.layer1 import L1CodeGen
    from pcc.frontends.python.pipeline_context import build_closed_world_context
    from pcc.frontends.python.type_infer import infer_module
    from tests.owned_ir_validation import verify_ir_text

    root = Path(__file__).resolve().parents[1]
    source = (root / 'pcc/frontends/python/codegen/unsafe_lowering.py').read_text()
    tree = ast.parse(source)
    registry = next(node for node in tree.body
                    if isinstance(node, ast.Assign) and len(node.targets) == 1
                    and isinstance(node.targets[0], ast.Name)
                    and node.targets[0].id == 'UNSAFE_INTRINSICS')
    names = {node.id for node in ast.walk(registry.value) if isinstance(node, ast.Name)}
    imported = [node for node in tree.body if isinstance(node, ast.ImportFrom)
                and names & {alias.asname or alias.name for alias in node.names}]
    owners = [node.module for node in imported]
    assert {alias.asname or alias.name for node in imported for alias in node.names} == names - {'frozenset'}
    # The production expression is deliberately extracted, not restated as a
    # smaller fixture that could drift away from the self-hosted initializer.
    probe = tmp_path / 'registry.py'
    probe.write_text(''.join(ast.get_source_segment(source, node) + '\n' for node in (*imported, registry)))
    paths = [str(probe), *(str(root / (owner.replace('.', '/') + '.py')) for owner in owners)]
    modules, exports, _ = build_closed_world_context(paths, [oracle._UNSAFE, *owners])
    sections = {}
    for module in modules:
        typed = infer_module(module, external_exports=exports)
        codegen = L1CodeGen(typed, ir_scaffold_mode='on')
        codegen._prefer_native_callable_values = True
        codegen._native_module_exports = exports
        codegen._skip_program_main = True
        section = str(codegen.generate(typed))
        (tmp_path / (module.name + '.ll')).write_text(section)
        verify_ir_text(section)
        assert 'strict.nolib.stub' not in section
        assert not re.search(r'\b(?:call|invoke)\b[^\n]*@"?py_cpy_', section)
        sections[module.name] = section

    section = sections[oracle._UNSAFE]
    tables = (('UNSAFE_INTRINSICS', ('py_frozenset_new', 'py_frozenset_from_iterable')),)
    _, body = oracle._initializer(section, oracle._UNSAFE, tables, require_definition, None)
    flow = oracle._Flow(body)
    constructors = {result for result, callee, _args, _line in flow.calls
                    if result and callee in tables[0][1]}
    values = oracle._owned_set_union_results(flow)
    assert len(values) == 1
    # The new set is not either operand: this was the old oracle's false
    # failure. Identity-flow must not acquire a generic call-operand shortcut.
    slot = '@.modvar.' + oracle._UNSAFE.replace('.', '_') + '.UNSAFE_INTRINSICS'
    assert not flow.reaches(slot, constructors, rooted=True)
    assert flow.reaches(slot, values, rooted=True)
    with pytest.raises(AssertionError, match='unbound construction'):
        oracle._initializer(section.replace('@py_frozenset_from_iterable(', '@py_set_from_iterable('),
                            oracle._UNSAFE, tables, require_definition, None)
    with pytest.raises(AssertionError, match='unbound construction'):
        oracle._initializer(section.replace('@py_obj_or(', '@py_obj_xor('),
                            oracle._UNSAFE, tables, require_definition, None)
    routes = []
    for static in (True, False):
        directory = tmp_path / ("static-method-signature" if static else "dynamic-method-signature")
        directory.mkdir()
        routes.append(_check_real_three_argument_method_bindings_use_both_signature_representations(
            directory, monkeypatch, static,
        ))
    assert [route["static"] for route in routes] == [True, False]
    record_property("real_method_signature_ir", json.dumps(routes, sort_keys=True))


def _check_type_infer_owned_dict_get():
    source = (Path(__file__).resolve().parents[1] / 'pcc/frontends/python/type_infer.py').read_text()
    owner = oracle.TAR_COMPILER_MODULES[5]
    table = '@.modvar.' + owner.replace('.', '_') + '._UNSAFE_INTRINSIC_RETURN_TYPES'
    section = table + ' = global ptr null\n@.pyattr.get = internal constant [4 x i8] c"\\67\\65\\74\\00"\n'
    slots = ('receiver', 'result', 'key', 'default', 'callable', 'item', 'args', 'kwargs', 'ret')
    body = 'entry:\n'
    for s in slots:
        body += f'  %{s} = alloca ptr\n  store ptr null, ptr %{s}\n'
    body += f"""
  %array = alloca [1 x ptr]
  %name_root = alloca ptr
  store ptr %name, ptr %name_root
  call void @pcc_gc_frame_enter_lifo_local(ptr %map, ptr %result)
  call void @pcc_gc_frame_enter_lifo_local(ptr %map, ptr %receiver)
  %copy = call i64 @pcc_gc_root_copy(ptr %receiver, ptr {table})
  %copybad = icmp slt i64 %copy, 0
  br i1 %copybad, label %copyerr, label %tag
tag:
  %table = load ptr, ptr %receiver
  %tag = call i64 @py_obj_type_tag(ptr %table)
  %pending0 = call i64 @py_err_occurred()
  %pending0bad = icmp ne i64 %pending0, 0
  br i1 %pending0bad, label %copyerr, label %tag2
tag2:
  %pending1 = call i64 @py_err_occurred()
  %pending1bad = icmp ne i64 %pending1, 0
  br i1 %pending1bad, label %copyerr, label %tagcheck
tagcheck:
  %isdict = icmp eq i64 %tag, 6
  br i1 %isdict, label %native, label %generic
native:
  call void @pcc_gc_frame_enter_lifo_local(ptr %map, ptr %key)
  %copykey = call i64 @pcc_gc_root_copy_local(ptr %key, ptr %name_root, i64 1)
  %copykeybad = icmp slt i64 %copykey, 0
  br i1 %copykeybad, label %keyerr, label %nativeinvoke
nativeinvoke:
  call void @pcc_gc_frame_enter_lifo_local(ptr %map, ptr %default)
  %none = load ptr, ptr @py_None
  store ptr %none, ptr %default
  %lookup = call i64 @py_dict_get_default_slots(ptr %receiver, ptr %key, ptr %default, ptr %result)
  %lookupbad = icmp slt i64 %lookup, 0
  br i1 %lookupbad, label %lookupfail, label %nativecheck
nativecheck:
  %pending2 = call i64 @py_err_occurred()
  %pending2bad = icmp ne i64 %pending2, 0
  br i1 %pending2bad, label %lookupfail, label %nativeok
nativeok:
  call void @pcc_gc_store_root(ptr %default, ptr null)
  call void @pcc_gc_frame_leave_lifo_local(ptr %default)
  call void @pcc_gc_store_root(ptr %key, ptr null)
  call void @pcc_gc_frame_leave_lifo_local(ptr %key)
  br label %join
generic:
  call void @pcc_gc_frame_enter_lifo_local(ptr %map, ptr %callable)
  %receiver_get = load ptr, ptr %receiver
  %attribute = call ptr @py_obj_getattr(ptr %receiver_get, ptr getelementptr inbounds ([4 x i8], ptr @.pyattr.get, i32 0, i32 0))
  store ptr %attribute, ptr %callable
  %pending3 = call i64 @py_err_occurred()
  %pending3bad = icmp ne i64 %pending3, 0
  br i1 %pending3bad, label %attrfail, label %attrcheck
attrcheck:
  %current = load ptr, ptr %callable
  %missing = icmp eq ptr %current, null
  br i1 %missing, label %attrfail, label %attrgood
attrgood:
  call void @pcc_gc_frame_enter_lifo_local(ptr %map, ptr %args)
  call void @pcc_gc_frame_enter_lifo_local(ptr %map, ptr %item)
  %copyitem = call i64 @pcc_gc_root_copy_local(ptr %item, ptr %name_root, i64 1)
  %copyitembad = icmp slt i64 %copyitem, 0
  br i1 %copyitembad, label %itemfail, label %pack
pack:
  %gep = getelementptr [1 x ptr], ptr %array, i32 0, i32 0
  store ptr %item, ptr %gep
  %packstatus = call i64 @py_tuple_from_owned_roots(ptr %array, i64 1, ptr %args)
  %packbad = icmp slt i64 %packstatus, 0
  br i1 %packbad, label %packfail, label %packcheck
packcheck:
  %pending4 = call i64 @py_err_occurred()
  %pending4bad = icmp ne i64 %pending4, 0
  br i1 %pending4bad, label %packfail, label %genericinvoke
genericinvoke:
  call void @pcc_gc_frame_enter_lifo_local(ptr %map, ptr %kwargs)
  %kw_none = load ptr, ptr @py_None
  store ptr %kw_none, ptr %kwargs
  %invoke = call i64 @py_obj_call_slots(ptr %callable, ptr %args, ptr %kwargs, ptr %result)
  %invokebad = icmp slt i64 %invoke, 0
  br i1 %invokebad, label %invokefail, label %genericcheck
genericcheck:
  %pending5 = call i64 @py_err_occurred()
  %pending5bad = icmp ne i64 %pending5, 0
  br i1 %pending5bad, label %invokefail, label %genericok
genericok:
  call void @pcc_gc_store_root(ptr %kwargs, ptr null)
  call void @pcc_gc_frame_leave_lifo_local(ptr %kwargs)
  call void @pcc_gc_store_root(ptr %args, ptr null)
  call void @pcc_gc_frame_leave_lifo_local(ptr %args)
  call void @pcc_gc_store_root(ptr %callable, ptr null)
  call void @pcc_gc_frame_leave_lifo_local(ptr %callable)
  br label %join
join:
  call void @pcc_gc_store_root(ptr %receiver, ptr null)
  call void @pcc_gc_frame_leave_lifo_local(ptr %receiver)
  call void @pcc_gc_frame_leave_lifo_local(ptr %result)
  %taken = call ptr @pcc_gc_take_slot(ptr %result)
  br label %retbind
retbind:
  %resolved = call ptr (ptr) @pcc_gc_resolve_owned_ptr(ptr %taken)
  store ptr %resolved, ptr %ret
  %value = call ptr (ptr, ptr) @pcc_gc_load_ptr(ptr null, ptr %ret)
  %absent = load ptr, ptr @py_None
  %isnone = icmp eq ptr %value, %absent
  br i1 %isnone, label %none, label %present
none:
  ret ptr %absent
present:
  ret ptr %value
err.exit:
  ret ptr null
"""
    errors = {
        'copyerr': ('receiver', 'result'),
        'keyerr': ('receiver', 'result', 'key'),
        'lookupfail': ('receiver', 'result', 'key', 'default'),
        'attrfail': ('receiver', 'result', 'callable'),
        'itemfail': ('receiver', 'result', 'callable', 'item'),
        'packfail': ('receiver', 'result', 'callable', 'item', 'args'),
        'invokefail': ('receiver', 'result', 'callable', 'args', 'kwargs'),
    }
    for label, roots in errors.items():
        body += label + ':\n'
        for root in roots:
            body += f'  call void @py_cleanup_one_root_preserving_exception(ptr %{root})\n'
            body += f'  call void @pcc_gc_frame_leave_lifo_local(ptr %{root})\n'
        body += '  br label %err.exit\n'
    oracle._require_type_infer_owned_dict_get(source, section, body)
    fused_section = section + '@.pcc.gc.null.slot = internal constant ptr null\n'
    fused = body.replace('call ptr (ptr) @pcc_gc_resolve_owned_ptr(ptr %taken)',
                         'select i1 1, ptr %taken, ptr %taken').replace(
        '%value = call ptr (ptr, ptr) @pcc_gc_load_ptr(ptr null, ptr %ret)',
        '%value.pcc.null = icmp eq ptr %ret, null\n  %value.pcc.slot = select i1 %value.pcc.null, ptr @.pcc.gc.null.slot, ptr %ret\n  %value = load ptr, ptr %value.pcc.slot')
    oracle._require_type_infer_owned_dict_get(source, fused_section, fused)
    # The current lowering tests the tag error once, then calls a loaded
    # method with its bound-self flag instead of materializing kwargs.
    loaded = fused.replace('%kwargs = alloca ptr', '%scratch = alloca ptr').replace(
        'store ptr null, ptr %kwargs', 'store ptr null, ptr %scratch')
    loaded = loaded[:loaded.index('tag2:\n')].replace('label %tag2', 'label %tagcheck') + loaded[loaded.index('tagcheck:\n'):]
    loaded = loaded.replace('@py_obj_getattr(', '@py_obj_load_method(').replace(
        'ptr @.pyattr.get, i32 0, i32 0))', 'ptr @.pyattr.get, i32 0, i32 0), ptr %scratch)')
    loaded = loaded.replace('attrcheck:\n', """attrcheck:
  %self_value = load ptr, ptr %scratch
  %bound = icmp ne ptr %self_value, null
  %flag = zext i1 %bound to i64
""")
    loaded = loaded[:loaded.index('genericinvoke:\n')] + """genericinvoke:
  %method = load ptr, ptr %callable
  %owner = load ptr, ptr %receiver
  %tuple = load ptr, ptr %args
  %invoke = call ptr @py_obj_call_loaded_method(ptr %method, ptr %owner, ptr %tuple, i64 %flag)
  store ptr %invoke, ptr %result
""" + loaded[loaded.index('  %pending5 ='):]
    loaded = '\n'.join(line for line in loaded.splitlines() if '%kwargs' not in line)
    loaded = loaded.replace('_lifo_local(', '_lifo_local_mapped(')
    oracle._require_type_infer_owned_dict_get(source, fused_section, loaded)
    for old, new in (
        ('label %copyerr, label %tagcheck', 'label %tagcheck, label %copyerr'),
        ('i32 0), ptr %scratch)', 'i32 0), ptr %args)'),
        ('load ptr, ptr %scratch', 'load ptr, ptr %receiver'),
        ('icmp ne ptr %self_value', 'icmp eq ptr %self_value'),
        ('ptr %owner, ptr %tuple', 'ptr %tuple, ptr %owner'),
        ('i64 %flag)', 'i64 1)'),
        ('store ptr %invoke, ptr %result', 'store ptr %invoke, ptr %args'),
        ('%pending5bad, label %invokefail', '%pending5bad, label %genericok'),
        ('@pcc_gc_frame_leave_lifo_local_mapped(ptr %args)', '@pcc_gc_frame_leave_lifo_local(ptr %args)'),
        ('%current = load', 'call void @escape(ptr %scratch)\n  %current = load'),
    ):
        assert old in loaded
        with pytest.raises(AssertionError):
            oracle._require_type_infer_owned_dict_get(source, fused_section, loaded.replace(old, new, 1))
    # The newest lowering passes the item's root to the loaded method itself:
    # no tuple is made. The roots are registered before the global is read.
    direct = loaded.replace('  %array = alloca', '  %sources = alloca')
    direct = direct[:direct.index('  %gep = ')] + """  %gep = getelementptr [1 x ptr], ptr %sources, i32 0, i32 0
  store ptr %item, ptr %gep
  %with_self = icmp ne i64 %flag, 0
  %self_root = select i1 %with_self, ptr %receiver, ptr null
  %invoke = call i64 @py_obj_call_loaded_method_owned_roots(ptr %callable, ptr %self_root, ptr %sources, i64 1, ptr %result)
  %invokebad = icmp slt i64 %invoke, 0
  br i1 %invokebad, label %invokefail, label %genericcheck
genericcheck:
""" + direct[direct.index('  %pending5 ='):]
    direct = direct.replace('store ptr null, ptr %args\n', '').replace('%args = alloca ptr\n', '')
    direct = '\n'.join(line for line in direct.splitlines() if 'enter_lifo_local_mapped(ptr %map, ptr %args)' not in line)
    direct = direct.replace('ptr %args', 'ptr %item')
    packfail = direct.index('packfail:\n')
    direct = direct[:packfail] + direct[direct.index('invokefail:\n'):]
    direct = direct.replace('  %copy = call i64 @pcc_gc_root_copy(', """  %is_bound = load i1, ptr %initialized
  br i1 %is_bound, label %bound_global, label %copyerr
bound_global:
  %copy = call i64 @pcc_gc_root_copy(""")
    oracle._require_type_infer_owned_dict_get(source, fused_section, direct)
    for old, new in (
        ('ptr %sources, i64 1,', 'ptr %sources, i64 0,'),
        ('_owned_roots(ptr %callable,', '_owned_roots(ptr %item,'),
        ('ptr %self_root, ptr %sources', 'ptr %receiver, ptr %sources'),
        ('ptr %self_root, ptr %sources', 'ptr null, ptr %sources'),
        ('i64 1, ptr %result)', 'i64 1, ptr %default)'),
        ('icmp ne i64 %flag, 0', 'icmp ne i64 1, 0'),
        ('select i1 %with_self, ptr %receiver', 'select i1 %with_self, ptr %default'),
        ('store ptr %item, ptr %gep', 'store ptr %receiver, ptr %gep'),
        ('label %invokefail, label %genericcheck', 'label %genericcheck, label %invokefail'),
        ('call void @pcc_gc_store_root(ptr %item, ptr null)', ''),
        ('br i1 %is_bound, label %bound_global, label %copyerr', 'br i1 %is_bound, label %bound_global, label %tag'),
    ):
        assert old in direct
        with pytest.raises(AssertionError):
            oracle._require_type_infer_owned_dict_get(source, fused_section, direct.replace(old, new, 1))
    mutations = (
        ('ptr ' + table + ')', 'ptr @wrong)'),
        ('icmp slt i64 %copy, 0', 'icmp sgt i64 %copy, 0'),
        ('label %copyerr, label %tag', 'label %tag, label %copyerr'),
        ('icmp eq i64 %tag, 6', 'icmp eq i64 %tag, 7'),
        ('label %native, label %generic', 'label %generic, label %native'),
        ('ptr %key, ptr %name_root, i64 1', 'ptr %key, ptr %name_root, i64 0'),
        ('ptr %item, ptr %name_root, i64 1', 'ptr %item, ptr %ctx_root, i64 1'),
        ('store ptr %none, ptr %default', 'store ptr %name, ptr %default'),
        ('ptr %receiver, ptr %key, ptr %default, ptr %result', 'ptr %key, ptr %receiver, ptr %default, ptr %result'),
        ('ptr %receiver_get, ptr getelementptr', 'ptr %name, ptr getelementptr'),
        ('store ptr %attribute, ptr %callable', 'store ptr %attribute, ptr %args'),
        ('store ptr %item, ptr %gep', 'store ptr %receiver, ptr %gep'),
        ('ptr %array, i64 1, ptr %args', 'ptr %array, i64 2, ptr %args'),
        ('ptr %callable, ptr %args, ptr %kwargs, ptr %result', 'ptr %callable, ptr %args, ptr %kwargs, ptr %key'),
        ('icmp slt i64 %invoke, 0', 'icmp ne i64 %invoke, 0'),
        ('call void @pcc_gc_store_root(ptr %kwargs, ptr null)', ''),
        ('call void @pcc_gc_frame_leave_lifo_local(ptr %result)', ''),
        ('@pcc_gc_take_slot(ptr %result)', '@pcc_gc_take_slot(ptr %receiver)'),
        ('store ptr %resolved, ptr %ret', 'store ptr %taken, ptr %ret'),
        ('icmp eq ptr %value, %absent', 'icmp eq ptr %name, %absent'),
    )
    for text in (body, fused):
        for old,new in mutations:
            assert old in text
            with pytest.raises(AssertionError):
                oracle._require_type_infer_owned_dict_get(source, fused_section, text.replace(old,new,1))
    for old,new in (('global ptr null','global ptr @wrong'),
                    ('\\67\\65\\74\\00','\\73\\65\\74\\00')):
        with pytest.raises(AssertionError):
            oracle._require_type_infer_owned_dict_get(source, section.replace(old,new), body)
    return 2 + 2 * len(mutations) + 2


def _check_windows_owned_signature_subscript():
    source = (Path(__file__).resolve().parents[1]
              / "pcc/frontends/python/codegen/windows_platform.py").read_text()
    signature = '@.modvar.' + oracle._WINDOWS.replace('.', '_') + '._SIGNATURES'
    section = f'{signature} = global ptr null\n'
    body = f"""entry:
  %receiver = alloca ptr
  store ptr null, ptr %receiver
  %key = alloca ptr
  store ptr null, ptr %key
  %source = alloca ptr
  store ptr null, ptr %source
  %item0 = alloca ptr
  %item1 = alloca ptr
  %result = alloca ptr
  %arguments = alloca ptr
  %intrinsic_root = alloca ptr
  store ptr %intrinsic, ptr %intrinsic_root
  call void @pcc_gc_frame_enter_lifo_local(ptr %map, ptr %source)
  call void @pcc_gc_frame_enter_lifo_local(ptr %map, ptr %receiver)
  %copy = call i64 @pcc_gc_root_copy(ptr %receiver, ptr {signature})
  %copy_failed = icmp slt i64 %copy, 0
  br i1 %copy_failed, label %copy_error, label %copied
copy_error:
  br label %copy_cleanup
copy_cleanup:
  call void @py_cleanup_one_root_preserving_exception(ptr %receiver)
  call void @pcc_gc_frame_leave_lifo_local(ptr %receiver)
  ret ptr null
copied:
  call void @pcc_gc_frame_enter_lifo_local(ptr %map, ptr %key)
  %key_copy = call i64 @pcc_gc_root_copy_local(ptr %key, ptr %intrinsic_root, i64 0)
  %key_failed = icmp slt i64 %key_copy, 0
  br i1 %key_failed, label %key_error, label %lookup
key_error:
  br label %key_cleanup
key_cleanup:
  call void @py_cleanup_one_root_preserving_exception(ptr %key)
  call void @pcc_gc_frame_leave_lifo_local(ptr %key)
  ret ptr null
lookup:
  %table = load ptr, ptr %receiver
  %index = load ptr, ptr %key
  %selected = call ptr @py_obj_subscript(ptr %table, ptr %index)
  store ptr %selected, ptr %source
  %error = call i64 @py_err_occurred()
  %failed = icmp ne i64 %error, 0
  br i1 %failed, label %lookup_error, label %lookup_ok
lookup_error:
  br label %lookup_cleanup
lookup_cleanup:
  call void @py_cleanup_three_roots_preserving_exception(ptr %source, ptr %receiver, ptr %key)
  call void @pcc_gc_frame_leave_lifo_local(ptr %receiver)
  call void @pcc_gc_frame_leave_lifo_local(ptr %key)
  ret ptr null
lookup_ok:
  call void @pcc_gc_store_root(ptr %key, ptr null)
  call void @pcc_gc_frame_leave_lifo_local(ptr %key)
  call void @pcc_gc_store_root(ptr %receiver, ptr null)
  call void @pcc_gc_frame_leave_lifo_local(ptr %receiver)
  %tuple = load ptr, ptr %source
  %length = call i64 @py_tuple_len(ptr %tuple)
  %length_ok = icmp eq i64 %length, 2
  br i1 %length_ok, label %tuple_items, label %generic
tuple_items:
  %first = call ptr @py_obj_getitem_i64(ptr %tuple, i64 0)
  store ptr %first, ptr %item0
  %second = call ptr @py_obj_getitem_i64(ptr %tuple, i64 1)
  store ptr %second, ptr %item1
  br label %move_items
generic:
  %generic_length = call i64 @py_obj_len(ptr %tuple)
  %generic_ok = icmp eq i64 %generic_length, 2
  br i1 %generic_ok, label %generic_items, label %lookup_cleanup
generic_items:
  %generic_first = call ptr @py_obj_getitem_i64(ptr %tuple, i64 0)
  store ptr %generic_first, ptr %item0
  %generic_second = call ptr @py_obj_getitem_i64(ptr %tuple, i64 1)
  store ptr %generic_second, ptr %item1
  br label %move_items
move_items:
  %move0 = call i64 @pcc_gc_root_move(ptr %result, ptr %item0)
  %move0_failed = icmp slt i64 %move0, 0
  br i1 %move0_failed, label %lookup_cleanup, label %move1_block
move1_block:
  %move1 = call i64 @pcc_gc_root_move(ptr %arguments, ptr %item1)
  %move1_failed = icmp slt i64 %move1, 0
  br i1 %move1_failed, label %lookup_cleanup, label %done
done:
  %code = call ptr @pcc_gc_load_ptr(ptr null, ptr %result)
  %kind = call ptr @py_dict_getitem(ptr %types, ptr %code)
  %args = call ptr @pcc_gc_load_ptr(ptr null, ptr %arguments)
  %arity = call i64 @py_str_len(ptr %args)
  ret ptr %kind
"""
    oracle._require_windows_signature_subscript(source, section, body)
    damages = (
        (f'ptr %receiver, ptr {signature}', 'ptr %receiver, ptr %foreign'),
        (f'ptr %receiver, ptr {signature}', f'ptr %key, ptr {signature}'),
        ('ptr %key, ptr %intrinsic_root, i64 0', 'ptr %key, ptr %foreign, i64 0'),
        ('store ptr %intrinsic, ptr %intrinsic_root', 'store ptr %owner, ptr %intrinsic_root'),
        ('icmp slt i64 %copy, 0', 'icmp sgt i64 %copy, 0'),
        ('label %copy_error, label %copied', 'label %copied, label %copy_error'),
        ('icmp slt i64 %key_copy, 0', 'icmp sgt i64 %key_copy, 0'),
        ('label %key_error, label %lookup', 'label %lookup, label %key_error'),
        ('@py_obj_subscript(ptr %table, ptr %index)', '@py_obj_subscript(ptr %index, ptr %table)'),
        ('store ptr %selected, ptr %source', 'store ptr %owner, ptr %source'),
        ('icmp eq i64 %length, 2', 'icmp eq i64 %length, 3'),
        ('label %tuple_items, label %generic', 'label %generic, label %tuple_items'),
        ('%first = call ptr @py_obj_getitem_i64(ptr %tuple, i64 0)', '%first = call ptr @py_obj_getitem_i64(ptr %tuple, i64 1)'),
        ('store ptr %generic_first, ptr %item0', 'store ptr %generic_first, ptr %item1'),
        ('ptr %result, ptr %item0', 'ptr %arguments, ptr %item0'),
        ('%code = call ptr @pcc_gc_load_ptr(ptr null, ptr %result)', '%code = call ptr @pcc_gc_load_ptr(ptr null, ptr %arguments)'),
        ('call void @py_cleanup_one_root_preserving_exception(ptr %receiver)', ''),
        ('call void @pcc_gc_store_root(ptr %key, ptr null)', ''),
        ('call void @pcc_gc_store_root(ptr %receiver, ptr null)', ''),
    )
    for old, new in damages:
        assert old in body
        with pytest.raises(AssertionError):
            oracle._require_windows_signature_subscript(source, section, body.replace(old, new, 1))
    with pytest.raises(AssertionError):
        oracle._require_windows_signature_subscript(
            source.replace('_SIGNATURES[intrinsic]', '_SIGNATURES[owner]', 1), section, body)
    return 2 + len(damages)


def _loaded_site(suffix, names, target_name, arguments, tail, *, snapshot=False):
    f, a, k, out, receiver, bound, scratch = names
    roots = (f, a, k, out, receiver, bound)
    load_extra = call_extra = extra_reads = variant = mapped = ""
    if snapshot:
        variant = "_snapshot"
        mapped = "_mapped"
        signature = f"%signature{suffix}"
        roots += (signature,)
        load_extra = f", ptr {signature}"
        call_extra = f", ptr %loaded_k{suffix}, ptr %loaded_sig{suffix}"
        extra_reads = (f"  %loaded_k{suffix} = load ptr, ptr {k}\n"
                       f"  %loaded_sig{suffix} = load ptr, ptr {signature}\n")
    registrations = ''.join(
        f'  call void @pcc_gc_frame_enter_lifo_local{mapped}(ptr @frame, ptr {root})\n'
        for root in roots)
    return f"""start{suffix}:
{registrations}  store ptr %self, ptr {receiver}
  %receiver_value{suffix} = load ptr, ptr {receiver}
  %getter{suffix} = call ptr @py_obj_load_method{variant}(ptr %receiver_value{suffix}, ptr {target_name}, ptr {scratch}{load_extra})
  store ptr %getter{suffix}, ptr {f}
  %scratch_value{suffix} = load ptr, ptr {scratch}
  %lookup_bound{suffix} = icmp ne ptr %scratch_value{suffix}, null
  store ptr null, ptr {scratch}
  br i1 %lookup_bound{suffix}, label %move{suffix}, label %ready{suffix}
move{suffix}:
  %move_value{suffix} = load ptr, ptr {receiver}
  br i1 %scalar{suffix}, label %move_scalar{suffix}, label %move_heap{suffix}
move_scalar{suffix}:
  store ptr %move_value{suffix}, ptr {bound}
  store ptr null, ptr {receiver}
  br label %ready{suffix}
move_heap{suffix}:
  %move_status{suffix} = call i64 @pcc_gc_root_move(ptr {bound}, ptr {receiver})
  br label %ready{suffix}
ready{suffix}:
  call void @pcc_gc_store_root(ptr {receiver}, ptr null)
  call void @pcc_gc_frame_leave_lifo_local{mapped}(ptr {receiver})
{arguments}  %bound_value{suffix} = load ptr, ptr {bound}
  %has_bound{suffix} = icmp ne ptr %bound_value{suffix}, null
  br i1 %has_bound{suffix}, label %loaded{suffix}, label %fallback{suffix}
loaded{suffix}:
  %loaded_f{suffix} = load ptr, ptr {f}
  %loaded_self{suffix} = load ptr, ptr {bound}
  %loaded_args{suffix} = load ptr, ptr {a}
{extra_reads}  %raw{suffix} = call ptr @py_obj_call_method{variant}(ptr %loaded_f{suffix}, ptr %loaded_self{suffix}, ptr %loaded_args{suffix}{call_extra})
  store ptr %raw{suffix}, ptr {out}
  %raw_error{suffix} = call i64 @py_err_occurred()
  %raw_failed{suffix} = icmp ne i64 %raw_error{suffix}, 0
  br i1 %raw_failed{suffix}, label %failure{suffix}, label %loaded_done{suffix}
loaded_done{suffix}:
  br label %invoke_join{suffix}
fallback{suffix}:
  %invoke{suffix} = call i64 @py_obj_call_slots(ptr {f}, ptr {a}, ptr {k}, ptr {out})
  %fallback_failed{suffix} = icmp slt i64 %invoke{suffix}, 0
  br i1 %fallback_failed{suffix}, label %failure{suffix}, label %fallback_check{suffix}
fallback_check{suffix}:
  %fallback_error{suffix} = call i64 @py_err_occurred()
  %fallback_pending{suffix} = icmp ne i64 %fallback_error{suffix}, 0
  br i1 %fallback_pending{suffix}, label %failure{suffix}, label %fallback_done{suffix}
fallback_done{suffix}:
  br label %invoke_join{suffix}
failure{suffix}:
  ret ptr null
invoke_join{suffix}:
{tail}"""


def _check_windows_builder_snapshot():
    pool = _Pool()
    slots = ('%fn', '%args', '%kwargs', '%out', '%receiver', '%bound', '%scratch')
    body = 'entry:\n' + ''.join(f'  {s} = alloca ptr\n' for s in (*slots, '%signature0'))
    body += '  store ptr null, ptr %scratch\n  br label %start0\n'
    body += _loaded_site('0', slots, pool.name('call'), """  %pack = call i64 @py_tuple_from_owned_roots(ptr %array, i64 2, ptr %args)
  %dict = call ptr @py_dict_new()
  store ptr %dict, ptr %kwargs
  %kw = load ptr, ptr %kwargs
  call void @py_dict_set(ptr %kw, ptr %name, ptr %value)
""", '  %result = call ptr @pcc_gc_take_slot(ptr %out)\n  ret ptr %result\n',
        snapshot=True).replace('store ptr %self,', 'store ptr %builder,')
    oracle._require_windows_builder_call(pool.declarations, body, {'%builder'})
    for old, new in (
        ('store ptr %builder,', 'store ptr %owner,'),
        ('ptr %array, i64 2', 'ptr %array, i64 1'),
        ('@py_dict_set(ptr %kw,', '@py_dict_set(ptr %other,'),
        ('load ptr, ptr %signature0', 'load ptr, ptr %kwargs'),
        ('ptr %loaded_self0,', 'ptr %loaded_args0,'),
        ('store ptr %raw0, ptr %out', 'store ptr %raw0, ptr %args'),
        ('label %loaded0, label %fallback0', 'label %fallback0, label %loaded0'),
    ):
        assert old in body
        with pytest.raises(AssertionError):
            oracle._require_windows_builder_call(pool.declarations, body.replace(old, new, 1), {'%builder'})
    # The newest lowering passes the roots of the values themselves and the
    # keyword's name: neither a tuple nor a mapping is made.
    texts = ''
    for text in ('name', 'mode'):
        data = ''.join('\\' + format(byte, '02X') for byte in text.encode()) + '\\00'
        texts += (f'@.str.{text} = internal global {{ i64, i32, i32, i64, i64, i64, [5 x i8] }} '
                  f'{{ i64 1, i32 4, i32 1, i64 4, i64 -1, i64 -1, [5 x i8] c"{data}" }}\n')
    section = pool.declarations + texts
    values = ('%item0', '%item1', '%item2')
    direct = body.replace('  %signature0 = alloca ptr\n', '  %signature0 = alloca ptr\n'
                          + ''.join(f'  {value} = alloca ptr\n' for value in values)
                          + '  %sources = alloca [4 x ptr]\n')
    direct = direct[:direct.index('  %pack = ')]
    for index, source in enumerate((*values, 'bitcast (ptr @.str.name to ptr)')):
        direct += (f'  %source{index} = getelementptr [4 x ptr], ptr %sources, i32 0, i32 {index}\n'
                   f'  store ptr {source}, ptr %source{index}\n')
    direct += """  %invoke = call i64 @py_obj_call_keywords_borrowed_roots(ptr %fn, ptr %bound, ptr %sources, i64 258, ptr %out, ptr %signature0)
  %bad = icmp slt i64 %invoke, 0
  br i1 %bad, label %failure, label %checked
checked:
  %error = call i64 @py_err_occurred()
  %pending = icmp ne i64 %error, 0
  br i1 %pending, label %failure, label %done
failure:
  ret ptr null
done:
  %result = call ptr @pcc_gc_take_slot(ptr %out)
  ret ptr %result
"""
    direct = '\n'.join(line for line in direct.splitlines()
                       if not line.endswith(('ptr @frame, ptr %args)', 'ptr @frame, ptr %kwargs)')))
    oracle._require_windows_builder_call(section, direct, {'%builder'})
    for old, new in (
        ('store ptr %builder,', 'store ptr %owner,'),
        ('_borrowed_roots(ptr %fn,', '_borrowed_roots(ptr %item0,'),
        ('ptr %fn, ptr %bound', 'ptr %fn, ptr null'),
        ('ptr %fn, ptr %bound', 'ptr %fn, ptr %item0'),
        ('i64 258', 'i64 3'),
        ('ptr %out, ptr %signature0)', 'ptr %out, ptr null)'),
        ('ptr %out, ptr %signature0)', 'ptr %item0, ptr %signature0)'),
        ('@.str.name to ptr', '@.str.mode to ptr'),
        ('store ptr %item1, ptr %source1', 'store ptr %item0, ptr %source1'),
        ('label %failure, label %checked', 'label %checked, label %failure'),
        ('label %failure, label %done', 'label %done, label %failure'),
    ):
        assert old in direct
        with pytest.raises(AssertionError):
            oracle._require_windows_builder_call(section, direct.replace(old, new, 1), {'%builder'})


def _check_owned_pointer_argument_calls():
    source = (Path(__file__).resolve().parents[1]
              / "pcc/frontends/python/codegen/unsafe_lowering.py").read_text()
    pool = _Pool()
    method, args_name = pool.name(oracle._ADDRESS_ARGUMENT), pool.name('args')
    other = pool.name('unrelated')
    setup, calls = [], []
    for number, index in enumerate((0, 0, 0, 0, 1, 0, 0, 1, 0, 1, 0, 1, 0)):
        setup.extend(f'  %{slot}{number} = alloca ptr'
                     for slot in ('fn', 'items', 'item', 'kwargs', 'out', 'destination'))
        setup.append(f'  %array{number} = alloca [1 x ptr]')
        calls.append(f"""  %getter{number} = call ptr @py_obj_getattr(ptr %self, ptr {method})
  store ptr %getter{number}, ptr %fn{number}
  %args{number} = call ptr @py_obj_getattr(ptr %expr, ptr {args_name})
  %index{number} = inttoptr i64 {index * 2 + 1} to ptr
  %value{number} = call ptr @py_obj_subscript(ptr %args{number}, ptr %index{number})
  store ptr %value{number}, ptr %item{number}
  %address{number} = getelementptr [1 x ptr], ptr %array{number}, i32 0, i32 0
  store ptr %item{number}, ptr %address{number}
  %tuple{number} = call i64 @py_tuple_from_owned_roots(ptr %array{number}, i64 1, ptr %items{number})
  %none{number} = load ptr, ptr @py_None
  store ptr %none{number}, ptr %kwargs{number}
  %invoke{number} = call i64 @py_obj_call_slots(ptr %fn{number}, ptr %items{number}, ptr %kwargs{number}, ptr %out{number})
  %take{number} = call ptr @pcc_gc_take_slot(ptr %out{number})
  %resolved{number} = call ptr @pcc_gc_resolve_owned_ptr(ptr %take{number})
  store ptr %resolved{number}, ptr %destination{number}
""")
    pair = ("  %path = load ptr, ptr %destination6\n"
            "  %times = load ptr, ptr %destination7\n"
            "  %builder_result = call ptr @user_pcc_ir_ir_IRBuilder_call2(ptr %builder, ptr %function, ptr %path, ptr %times, ptr %name)\n")
    body = '\n'.join(setup) + '\n' + ''.join(calls[:8]) + pair + ''.join(calls[8:])
    oracle._require_bound_unsafe_ptr_arguments(source, pool.declarations, body)
    damages = [
        (f'ptr %self, ptr {method}', f'ptr %self, ptr {other}'),
        (f'ptr %self, ptr {method}', f'ptr %foreign, ptr {method}'),
        (f'ptr %expr, ptr {args_name}', f'ptr %foreign, ptr {args_name}'),
        ('%index7 = inttoptr i64 3 to ptr', '%index7 = inttoptr i64 1 to ptr'),
        ('store ptr %item7, ptr %address7', 'store ptr %item6, ptr %address7'),
        ('ptr %fn7, ptr %items7, ptr %kwargs7, ptr %out7', 'ptr %fn7, ptr %items6, ptr %kwargs7, ptr %out7'),
        ('ptr %fn7, ptr %items7, ptr %kwargs7, ptr %out7', 'ptr %fn7, ptr %items7, ptr %kwargs7, ptr %out6'),
        ('%take7 = call ptr @pcc_gc_take_slot(ptr %out7)', '%take7 = call ptr @pcc_gc_take_slot(ptr %out6)'),
        ('%take7 = call ptr @pcc_gc_take_slot(ptr %out7)', 'store ptr %foreign, ptr %out7\n  %take7 = call ptr @pcc_gc_take_slot(ptr %out7)'),
        ('store ptr %resolved7, ptr %destination7', 'store ptr %foreign, ptr %destination7'),
        ('@user_pcc_ir_ir_IRBuilder_call2(', '@unrelated('),
        ('ptr %path, ptr %times, ptr %name', 'ptr %times, ptr %path, ptr %name'),
        (calls[0], ''),
        (calls[0], calls[0] + calls[0]),
        (calls[11], ''),
        ('%index11 = inttoptr i64 3 to ptr', '%index11 = inttoptr i64 1 to ptr'),
        ('store ptr %item11, ptr %address11', 'store ptr %item10, ptr %address11'),
        (pair, pair + pair),
    ]
    for old, new in damages:
        assert old in body
        with pytest.raises(AssertionError):
            oracle._require_bound_unsafe_ptr_arguments(source, pool.declarations, body.replace(old, new, 1))
    start = source.index('    def _emit_unsafe_file_mutation(')
    changed = source[:start] + source[start:].replace(
        'self._unsafe_address_arg(expr.args[0])', 'self._unsafe_address_arg(expr.args[1])', 1)
    with pytest.raises(AssertionError):
        oracle._require_bound_unsafe_ptr_arguments(changed, pool.declarations, body)

    snapshots = []
    for n, original in enumerate(calls):
        names = tuple(f'%{part}{n}' for part in (
            'fn', 'items', 'kwargs', 'out', 'receiver', 'bound', 'scratch'))
        setup.extend(f'  {root} = alloca ptr' for root in (*names[-3:], f'%signature{n}'))
        setup.append(f'  store ptr null, ptr %scratch{n}')
        arguments = (f'  %args{n} = call ptr @py_instance_get_field(ptr %expr, i32 3)\n'
                     + original[original.index(f'  %index{n} ='):original.index(f'  %invoke{n} =')])
        tail = original[original.index(f'  %take{n} ='):]
        snapshots.append(_loaded_site(n, names, method, arguments, tail, snapshot=True))
    typed = ('entry:\n' + '\n'.join(setup) + '\n'
             + ''.join(snapshots[:8]) + pair + ''.join(snapshots[8:]))
    oracle._require_bound_unsafe_ptr_arguments(source, pool.declarations, typed)
    snapshot_damages = [
        ('ptr %expr, i32 3', 'ptr %expr, i32 2'),
        ('ptr %expr, i32 3', 'ptr %self, i32 3'),
        ('ptr %scratch7, ptr %signature7', 'ptr %scratch7, ptr %signature6'),
        ('ptr %loaded_k7, ptr %loaded_sig7', 'ptr %loaded_sig7, ptr %loaded_k7'),
        ('ptr @frame, ptr %signature7', 'ptr @foreign, ptr %signature7'),
        ('store ptr %raw7, ptr %out7', 'store ptr %foreign, ptr %out7'),
        ('ptr %path, ptr %times, ptr %name', 'ptr %times, ptr %path, ptr %name'),
        ('br i1 %has_bound7, label %loaded7, label %fallback7',
         'br i1 %has_bound7, label %fallback7, label %loaded7'),
    ]
    for old, new in snapshot_damages:
        assert old in typed
        with pytest.raises(AssertionError):
            oracle._require_bound_unsafe_ptr_arguments(source, pool.declarations, typed.replace(old, new, 1))
    return 3 + len(damages) + len(snapshot_damages)


def _check_bound_platform_and_dispatch_calls():
    source = (Path(__file__).resolve().parents[1]
              / "pcc/frontends/python/codegen/unsafe_lowering.py").read_text()
    pool = _Pool()
    target = pool.name('_target_sys_platform_text')
    mutation = pool.name('_emit_unsafe_file_mutation')
    other = pool.name('unrelated')
    def object_string(value):
        name = pool.name(value).replace('.literal.', '.object.')
        size = len(value.encode()) + 1
        data = ''.join('\\' + format(byte, '02X') for byte in value.encode()) + '\\00'
        pool.declarations += (
            f'{name} = internal global {{ i64, i32, i32, i64, i64, i64, [{size} x i8] }} '
            f'{{ i64 1, i32 4, i32 1, i64 {size - 1}, i64 -1, i64 -1, [{size} x i8] c"{data}" }}\n')
        return name
    darwin, linux = object_string('darwin'), object_string('linux')
    platform_setup, platform_calls = [], []
    for n in range(10):
        platform_setup.extend(f'  %{slot}{n} = alloca ptr' for slot in
                              ('f', 'a', 'k', 'out', 'platform'))
        site = f"""  %getter{n} = call ptr @py_obj_getattr(ptr %self, ptr {target})
  store ptr %getter{n}, ptr %f{n}
  %empty{n} = call ptr @py_tuple_new(i64 0)
  store ptr %empty{n}, ptr %a{n}
  %none{n} = load ptr, ptr @py_None
  store ptr %none{n}, ptr %k{n}
  %invoke{n} = call i64 @py_obj_call_slots(ptr %f{n}, ptr %a{n}, ptr %k{n}, ptr %out{n})
  %take{n} = call ptr @pcc_gc_take_slot(ptr %out{n})
"""
        if n == 5:
            site += f"""  %darwin = call i64 @py_obj_eq(ptr %take5, ptr {darwin})
  %darwin_bool = icmp ne i64 %darwin, 0
  br i1 %darwin_bool, label %found, label %next
next:
  %linux = call i64 @py_obj_eq(ptr %take5, ptr {linux})
  %linux_bool = icmp ne i64 %linux, 0
  br i1 %linux_bool, label %found, label %miss
found:
  br label %join
miss:
  br label %join
join:
  %members = phi i1 [1, %found], [0, %miss]
  %not_in = xor i1 %members, 1
  br i1 %not_in, label %reject5, label %allow5
"""
        else:
            site += f"""  %resolved{n} = call ptr @pcc_gc_resolve_owned_ptr(ptr %take{n})
  store ptr %resolved{n}, ptr %platform{n}
  %p{n} = load ptr, ptr %platform{n}
  %exact{n} = call i64 @py_str_eq(ptr %p{n}, ptr {darwin})
  %exact_bool{n} = icmp ne i64 %exact{n}, 0
  %generic{n} = call i64 @py_obj_eq_value(ptr %p{n}, ptr {darwin})
  %generic_bool{n} = icmp ne i64 %generic{n}, 0
  %cond{n} = phi i1 [%exact_bool{n}, %exact_label{n}], [%generic_bool{n}, %generic_label{n}]
  br i1 %cond{n}, label %yes{n}, label %no{n}
"""
        platform_calls.append(site)
    platform = '\n'.join(platform_setup) + '\n' + ''.join(platform_calls)
    oracle._require_bound_platform_text(source, pool.declarations, platform)
    platform_damages = [
        (f'ptr %self, ptr {target}', f'ptr %self, ptr {other}'),
        (f'ptr %self, ptr {target}', f'ptr %foreign, ptr {target}'),
        ('%empty0 = call ptr @py_tuple_new(i64 0)', '%empty0 = call ptr @py_tuple_new(i64 1)'),
        ('ptr %f0, ptr %a0, ptr %k0, ptr %out0', 'ptr %f0, ptr %a0, ptr %k0, ptr %out1'),
        ('%take0 = call ptr @pcc_gc_take_slot(ptr %out0)', '%take0 = call ptr @pcc_gc_take_slot(ptr %out1)'),
        (f'@py_str_eq(ptr %p0, ptr {darwin})', f'@py_str_eq(ptr %foreign, ptr {darwin})'),
        (f'@py_obj_eq_value(ptr %p0, ptr {darwin})', '@py_obj_eq_value(ptr %p0, ptr null)'),
        ('br i1 %cond0,', 'br i1 %foreign,'),
        (f'@py_obj_eq(ptr %take5, ptr {linux})', f'@py_obj_eq(ptr %take5, ptr {darwin})'),
        ('br i1 %not_in,', 'br i1 %foreign,'),
        ('%members = phi i1 [1, %found], [0, %miss]', '%members = phi i1 [0, %found], [1, %miss]'),
        (platform_calls[0], ''),
        (platform_calls[0], platform_calls[0] + platform_calls[0]),
        (platform_calls[8], ''),
        (f'@py_str_eq(ptr %p7, ptr {darwin})', f'@py_str_eq(ptr %p6, ptr {darwin})'),
    ]
    for old, new in platform_damages:
        assert old in platform
        with pytest.raises(AssertionError):
            oracle._require_bound_platform_text(source, pool.declarations, platform.replace(old, new, 1))

    dispatch = f"""entry:
  %fn = alloca ptr
  %args = alloca ptr
  %arg0 = alloca ptr
  %arg1 = alloca ptr
  %array = alloca [2 x ptr]
  %kwargs = alloca ptr
  %result = alloca ptr
  %return = alloca ptr
  %getter = call ptr @py_obj_getattr(ptr %self, ptr {mutation})
  store ptr %getter, ptr %fn
  store ptr %intrinsic, ptr %arg0
  store ptr %expr, ptr %arg1
  %source0 = getelementptr [2 x ptr], ptr %array, i32 0, i32 0
  %source1 = getelementptr [2 x ptr], ptr %array, i32 0, i32 1
  store ptr %arg0, ptr %source0
  store ptr %arg1, ptr %source1
  %transfer = call i64 @py_tuple_from_owned_roots(ptr %array, i64 2, ptr %args)
  %none = load ptr, ptr @py_None
  store ptr %none, ptr %kwargs
  %invoke = call i64 @py_obj_call_slots(ptr %fn, ptr %args, ptr %kwargs, ptr %result)
  %take = call ptr @pcc_gc_take_slot(ptr %result)
  call void @pcc_gc_store_return_root(ptr %return, ptr %take)
  br label %tail
tail:
  %ret = call ptr @pcc_gc_load_ptr(ptr null, ptr %return)
  ret ptr %ret
"""
    oracle._require_bound_file_mutation_dispatch(source, pool.declarations, dispatch)
    dispatch_damages = [
        (f'ptr %self, ptr {mutation}', f'ptr %self, ptr {other}'),
        (f'ptr %self, ptr {mutation}', f'ptr %expr, ptr {mutation}'),
        ('ptr %array, i64 2, ptr %args', 'ptr %array, i64 1, ptr %args'),
        ('store ptr %intrinsic, ptr %arg0', 'store ptr %expr, ptr %arg0'),
        ('store ptr %arg1, ptr %source1', 'store ptr %arg0, ptr %source1'),
        ('ptr %kwargs, ptr %result)', 'ptr %kwargs, ptr %return)'),
        ('ptr %return, ptr %take)', 'ptr %return, ptr %expr)'),
        ('ptr null, ptr %return)', 'ptr null, ptr %result)'),
        ('ret ptr %ret', 'ret ptr null'),
        ('br label %tail', 'br label %entry'),
        ('%getter = call ptr', '%duplicate = call ptr @py_obj_getattr(ptr %self, ptr ' + mutation + ')\n  %getter = call ptr'),
    ]
    for old, new in dispatch_damages:
        assert old in dispatch
        with pytest.raises(AssertionError):
            oracle._require_bound_file_mutation_dispatch(source, pool.declarations, dispatch.replace(old, new, 1))
    # The nonescaping route must prove both loaded and descriptor fallback
    # paths. Preserve every original getter control above; add these controls
    # inside the same existing test node and keep exact hosted inventory.
    loaded_setup = list(platform_setup)
    loaded_sites = []
    for n, old_site in enumerate(platform_calls):
        names = tuple(f'%{part}{n}' for part in ('f', 'a', 'k', 'out', 'receiver', 'bound', 'scratch'))
        loaded_setup.extend(f'  {root} = alloca ptr' for root in names[-3:])
        loaded_setup.append(f'  store ptr null, ptr {names[-1]}')
        start = old_site.index(f'  %empty{n} =')
        end = old_site.index(f'  %invoke{n} =')
        tail = old_site[old_site.index(f'  %take{n} ='):]
        loaded_sites.append(_loaded_site(n, names, target, old_site[start:end], tail))
    loaded_platform = 'entry:\n' + '\n'.join(loaded_setup) + '\n' + ''.join(loaded_sites)
    oracle._require_bound_platform_text(source, pool.declarations, loaded_platform)
    loaded_platform_damages = [
        (f'ptr %receiver_value0, ptr {target}', f'ptr %receiver_value0, ptr {other}'),
        ('store ptr %self, ptr %receiver0', 'store ptr %foreign, ptr %receiver0'),
        ('ptr %scratch0)', 'ptr %bound0)'),
        ('  store ptr null, ptr %scratch0\n  br i1 %lookup_bound0', '  br i1 %lookup_bound0'),
        ('br i1 %lookup_bound0, label %move0, label %ready0', 'br i1 %lookup_bound0, label %ready0, label %move0'),
        ('ptr %bound0, ptr %receiver0)', 'ptr %bound0, ptr %receiver1)'),
        ('store ptr %move_value0, ptr %bound0', 'store ptr %foreign, ptr %bound0'),
        ('call void @pcc_gc_frame_enter_lifo_local(ptr @frame, ptr %bound0)', 'call void @pcc_gc_frame_enter_lifo_local(ptr @frame, ptr %scratch0)'),
        ('br i1 %has_bound0, label %loaded0, label %fallback0', 'br i1 %has_bound0, label %fallback0, label %loaded0'),
        ('ptr %loaded_f0, ptr %loaded_self0, ptr %loaded_args0', 'ptr %loaded_f0, ptr %loaded_args0, ptr %loaded_self0'),
        ('store ptr %raw0, ptr %out0', 'store ptr %raw0, ptr %out1'),
        ('ptr %f0, ptr %a0, ptr %k0, ptr %out0', 'ptr %f0, ptr %a0, ptr %k0, ptr %out1'),
        ('%none0 = load ptr, ptr @py_None', '%none0 = load ptr, ptr @foreign'),
        ('br i1 %raw_failed0, label %failure0, label %loaded_done0', 'br i1 %raw_failed0, label %loaded_done0, label %failure0'),
        ('br i1 %fallback_failed0, label %failure0, label %fallback_check0', 'br i1 %fallback_failed0, label %fallback_check0, label %failure0'),
        ('%take0 = call ptr @pcc_gc_take_slot(ptr %out0)', '%take0 = call ptr @pcc_gc_take_slot(ptr %out1)'),
        ('%empty0 = call ptr @py_tuple_new(i64 0)', '%empty0 = call ptr @py_tuple_new(i64 1)'),
        (f'@py_str_eq(ptr %p0, ptr {darwin})', f'@py_str_eq(ptr %foreign, ptr {darwin})'),
        (f'@py_obj_eq(ptr %take5, ptr {linux})', f'@py_obj_eq(ptr %take5, ptr {darwin})'),
        (loaded_sites[0], ''),
        (loaded_sites[0], loaded_sites[0] + loaded_sites[0]),
        (loaded_sites[0], platform_calls[0]),
    ]
    for old, new in loaded_platform_damages:
        assert old in loaded_platform
        with pytest.raises(AssertionError):
            oracle._require_bound_platform_text(source, pool.declarations, loaded_platform.replace(old, new, 1))

    loaded_names = ('%fn', '%args', '%kwargs', '%result', '%receiver', '%bound', '%scratch')
    loaded_dispatch = (dispatch[:dispatch.index('  %getter =')]
                       + ''.join(f'  {root} = alloca ptr\n' for root in loaded_names[-3:])
                       + '  store ptr null, ptr %scratch\n'
                       + _loaded_site('D', loaded_names, mutation,
                                     dispatch[dispatch.index('  store ptr %intrinsic,'):dispatch.index('  %invoke =')],
                                     dispatch[dispatch.index('  %take ='):]))
    oracle._require_bound_file_mutation_dispatch(source, pool.declarations, loaded_dispatch)
    loaded_dispatch_damages = [
        ('ptr %array, i64 2, ptr %args', 'ptr %array, i64 1, ptr %args'),
        ('store ptr %intrinsic, ptr %arg0', 'store ptr %expr, ptr %arg0'),
        ('store ptr %arg1, ptr %source1', 'store ptr %arg0, ptr %source1'),
        ('ptr %loaded_fD, ptr %loaded_selfD, ptr %loaded_argsD', 'ptr %loaded_fD, ptr %loaded_selfD, ptr %receiver_valueD'),
        ('ptr %kwargs, ptr %result)', 'ptr %kwargs, ptr %return)'),
        ('store ptr %rawD, ptr %result', 'store ptr %rawD, ptr %return'),
        ('ptr %return, ptr %take)', 'ptr %return, ptr %expr)'),
        ('ret ptr %ret', 'ret ptr null'),
        ('br label %tail', 'br label %entry'),
    ]
    for old, new in loaded_dispatch_damages:
        assert old in loaded_dispatch
        with pytest.raises(AssertionError):
            oracle._require_bound_file_mutation_dispatch(source, pool.declarations, loaded_dispatch.replace(old, new, 1))
    return (4 + len(platform_damages) + len(dispatch_damages)
            + len(loaded_platform_damages) + len(loaded_dispatch_damages))


def _check_pointer_helper_intentional_errors():
    source = (Path(__file__).resolve().parents[1]
              / "pcc/frontends/python/codegen/unsafe_lowering.py").read_text()
    pool = _Pool()
    unsupported = pool.name('pcc.unsafe pointer argument must be a pointer or address value')
    invalid = pool.name('pcc.unsafe pointer argument must be a pointer-typed value')
    emit = pool.name('_emit_expr')
    addr = pool.name('unsafe.int.addr')
    cast = pool.name('unsafe.ptr.cast')
    body = f"""  %method = call ptr @py_obj_getattr(ptr %self, ptr {emit})
  %original = call ptr @py_obj_call(ptr %method, ptr %expr)
  br i1 %condition, label %supported, label %error
supported:
  %int0 = call ptr @user_pcc_ir_ir_IRBuilder_inttoptr(ptr %builder, ptr %original, ptr %type, ptr {addr})
  %narrow = call ptr @user_pcc_ir_ir_IRBuilder_zext(ptr %builder, ptr %original, ptr %type, ptr null)
  %wide = call ptr @user_pcc_ir_ir_IRBuilder_trunc(ptr %builder, ptr %original, ptr %type, ptr null)
  %int1 = call ptr @user_pcc_ir_ir_IRBuilder_inttoptr(ptr %builder, ptr %original, ptr %type, ptr null)
  %int2 = call ptr @user_pcc_ir_ir_IRBuilder_inttoptr(ptr %builder, ptr %narrow, ptr %type, ptr null)
  %int3 = call ptr @user_pcc_ir_ir_IRBuilder_inttoptr(ptr %builder, ptr %wide, ptr %type, ptr null)
  %cast = call ptr @user_pcc_ir_ir_IRBuilder_bitcast(ptr %builder, ptr %original, ptr %type, ptr {cast})
  %retained = call ptr @pcc_gc_retain(ptr %cast)
  %pointer = phi ptr [%cast, %owned], [%retained, %borrowed]
  call void @pcc_gc_store_return_root(ptr %return, ptr %int0)
  call void @pcc_gc_store_return_root(ptr %return, ptr %int1)
  call void @pcc_gc_store_return_root(ptr %return, ptr %int2)
  call void @pcc_gc_store_return_root(ptr %return, ptr %int3)
  call void @pcc_gc_store_return_root(ptr %return, ptr %pointer)
  %result = call ptr @pcc_gc_load_ptr(ptr null, ptr %return)
  ret ptr %result
error:
  %unsupported = call ptr @py_exc_new(i64 11, ptr {unsupported})
  %invalid = call ptr @py_exc_new(i64 11, ptr {invalid})
  ret ptr null
"""
    def check(text, src=source):
        section = pool.declarations + f'define external ptr @{oracle._POINTER_ARGUMENT_METHOD}(ptr %self, ptr %expr) {{\n{text}}}\n'
        oracle._require_pointer_argument_helper(src, section, oracle._definition(section, oracle._POINTER_ARGUMENT_METHOD))
    check(body)
    damages = (
        ('@user_pcc_ir_ir_IRBuilder_bitcast(', '@unrelated('),
        ('ptr %return, ptr %int0)', 'ptr %return, ptr %original)'),
        ('ptr %builder, ptr %narrow,', 'ptr %builder, ptr %original,'),
        ('[%retained, %borrowed]', '[%expr, %borrowed]'),
        (f'@py_exc_new(i64 11, ptr {invalid})', f'@py_exc_new(i64 11, ptr {unsupported})'),
        (f'  %invalid = call ptr @py_exc_new(i64 11, ptr {invalid})',
         f'  %extra = call ptr @py_exc_new(i64 11, ptr {invalid})\n  %invalid = call ptr @py_exc_new(i64 11, ptr {invalid})'),
    )
    for old, new in damages:
        assert old in body
        with pytest.raises(AssertionError):
            check(body.replace(old, new, 1))
    start = source.index('    def _unsafe_ptr_arg(')
    with pytest.raises(AssertionError):
        check(body, source[:start] + source[start:].replace('return ptr', 'return None', 1))
    return 2 + len(damages)


def _check_owned_registry_root_copy():
    pool = _Pool()
    name = pool.name('_UNSAFE_INTRINSICS')
    class_name = pool.name('UnsafeIntrinsicMixin')
    wrong = pool.name('unrelated')
    registry = '@.modvar.' + oracle._UNSAFE.replace('.', '_') + '.UNSAFE_INTRINSICS'
    owner = '@.class.' + oracle._UNSAFE.replace('.', '_') + '.UnsafeIntrinsicMixin'
    section = pool.declarations + f'{registry} = global ptr null\n{owner} = global ptr null\n'
    body = f"""entry:
  %slot = alloca ptr
  store ptr null, ptr %slot
  %class = call ptr @py_class_new(ptr {class_name}, ptr null, i32 0, ptr null, i32 0)
  store ptr %class, ptr {owner}
  call void @pcc_gc_frame_enter_lifo_local(ptr %map, ptr %slot)
  %copy = call i64 @pcc_gc_root_copy(ptr %slot, ptr {registry})
  %copy_failed = icmp slt i64 %copy, 0
  br i1 %copy_failed, label %copy_error, label %copied
copy_error:
  br label %cleanup
cleanup:
  call void @py_cleanup_one_root_preserving_exception(ptr %slot)
  call void @pcc_gc_frame_leave_lifo_local(ptr %slot)
  ret void
copied:
  %value = load ptr, ptr %slot
  %set = call i64 @py_class_setattr_raw(ptr %class, ptr {name}, ptr %value)
  %set_failed = icmp slt i64 %set, 0
  br i1 %set_failed, label %set_error, label %published
set_error:
  br label %cleanup
published:
  call void @pcc_gc_store_root(ptr %slot, ptr null)
  call void @pcc_gc_frame_leave_lifo_local(ptr %slot)
  ret void
"""
    oracle._require_owned_registry_copy(section, body)
    mapped = body.replace('_lifo_local(', '_lifo_local_mapped(')
    oracle._require_owned_registry_copy(section, mapped)
    with pytest.raises(AssertionError):
        oracle._require_owned_registry_copy(section, mapped.replace('leave_lifo_local_mapped(', 'leave_lifo_local(', 1))
    live = mapped.replace('@py_class_setattr_raw(', '@py_class_bind_body_attr(').replace(
        '  %set_failed =', '''  %pending = call i64 () @py_err_occurred()
  %raised = icmp ne i64 %pending, 0
  br i1 %raised, label %frame, label %check_status
frame:
  br label %cleanup
check_status:
  %set_failed =''')
    oracle._require_owned_registry_copy(section, live)
    live_damages = (
        ('@py_class_bind_body_attr(', '@py_class_setattr('),
        ('@py_err_occurred()', '@unrelated()'),
        ('icmp ne i64 %pending, 0', 'icmp eq i64 %pending, 0'),
        ('label %frame, label %check_status', 'label %check_status, label %frame'),
        ('frame:\n  br label %cleanup', 'frame:\n  br label %published'),
        ('label %set_error, label %published', 'label %published, label %set_error'),
        ('ptr %class, ptr ' + name, 'ptr %foreign, ptr ' + name),
        ('ptr ' + name + ', ptr %value', 'ptr ' + name + ', ptr %foreign'),
    )
    for old, new in live_damages:
        assert live.count(old) == 1
        with pytest.raises(AssertionError):
            oracle._require_owned_registry_copy(section, live.replace(old, new))
    damages = (
        (f'@pcc_gc_root_copy(ptr %slot, ptr {registry})', '@pcc_gc_root_copy(ptr %slot, ptr %foreign)'),
        (f'@pcc_gc_root_copy(ptr %slot, ptr {registry})', f'@pcc_gc_root_copy(ptr %foreign, ptr {registry})'),
        ('icmp slt i64 %copy, 0', 'icmp sgt i64 %copy, 0'),
        ('label %copy_error, label %copied', 'label %copied, label %copy_error'),
        (f'ptr %class, ptr {name}', f'ptr %foreign, ptr {name}'),
        (f'ptr %class, ptr {name}', f'ptr %class, ptr {wrong}'),
        (f'ptr {name}, ptr %value', f'ptr {name}, ptr %foreign'),
        ('%value = load ptr, ptr %slot', '%value = load ptr, ptr %foreign'),
        ('store ptr null, ptr %slot', 'store ptr %foreign, ptr %slot'),
        ('call void @pcc_gc_store_root(ptr %slot, ptr null)', ''),
        ('call void @py_cleanup_one_root_preserving_exception(ptr %slot)', ''),
        ('call void @pcc_gc_frame_enter_lifo_local(ptr %map, ptr %slot)', ''),
        ('icmp slt i64 %set, 0', 'icmp sgt i64 %set, 0'),
    )
    for old, new in damages:
        assert old in body
        with pytest.raises(AssertionError):
            oracle._require_owned_registry_copy(section, body.replace(old, new, 1))
    return 2 + len(damages) + len(live_damages)


def _static_binding_fixture(captures=False):
    pool = _Pool()
    section, body = _method_ir(pool)
    size = '29' if captures else '25'
    cells = ['ptr inttoptr (i64 8 to ptr)', 'ptr bitcast (ptr @signature_cell to ptr)']
    if captures:
        cells += [f'ptr inttoptr (i64 {word} to ptr)' for word in (4, 5, 4, 1)]
    words = (4, 11, '__pcc_func_signature_v1__', 4, 7, 'self', 'intrinsic', 'expr',
             4, 7, 1, 1, 1, 4, 7, 12, 12, 12, 4, 7, 10, 10, 10)
    for word in words:
        if isinstance(word, int):
            cells.append(f'ptr inttoptr (i64 {word} to ptr)')
        else:
            name = pool.name(word)
            length = len(word.encode()) + 1
            data = ''.join('\\' + format(byte, '02X') for byte in word.encode()) + '\\00'
            obj = name.replace('.literal.', '.object.')
            pool.declarations += (
                f'{obj} = internal global {{ i64, i32, i32, i64, i64, i64, [{length} x i8] }} '
                f'{{ i64 1, i32 4, i32 1, i64 {length - 1}, i64 -1, i64 -1, [{length} x i8] c"{data}" }}\n'
            )
            cells.append(f'ptr bitcast (ptr {obj} to ptr)')
    descriptor = ('@signature_cell = internal global ptr null\n'
                  '@".signature.descriptor" = internal constant [' + size + ' x ptr] [' + ', '.join(cells) + ']\n')
    body = body.replace(
        '%signature_tuple = call ptr @py_tuple_new(i64 5)',
        '%descriptor = getelementptr inbounds [' + size + ' x ptr], ptr @".signature.descriptor", i32 0, i32 0\n'
        '  %signature_tuple = call ptr @py_static_aggregate_build(ptr %descriptor)',
    )
    body = re.sub(r'^  call void @py_tuple_set_item\(ptr %signature_tuple, i64 0,.*\n', '', body, flags=re.M)
    return pool.declarations + descriptor + section, body


def _check_static_unsafe_method_signatures_keep_real_class_binding():
    section, body = _static_binding_fixture()
    oracle.require_tar_unsafe_methods(_source(), section, body, require_definition)


def _static_constructor_binding_fixture():
    section, body = _static_binding_fixture(captures=True)
    # The current runtime constructor owns these two allocations internally.
    body = re.sub(r'^  (?:%capture_tuple = |store ptr %capture_tuple, |%signature_tuple = |store ptr %signature_tuple, ).*\n',
                  '', body, flags=re.M)

    def cstring(name, value):
        data = ''.join('\\' + format(byte, '02X') for byte in value.encode()) + '\\00'
        return f'{name} = internal constant [{len(value.encode()) + 1} x i8] c"{data}"\n'

    section += cstring('@static_module', oracle._UNSAFE)
    section += cstring('@static_public_module', '__main__')
    section += cstring('@static_file', 'methods.py')
    section += cstring('@static_varnames', 'self intrinsic expr path result')
    calls = [call for call in oracle._Flow(body).calls if call[1] == 'py_func_new_signature_slots']
    assert len(calls) == 2
    for index, (_status, _callee, args, line) in enumerate(calls):
        method = (oracle.MUTATION_METHOD, oracle.DISPATCH_METHOD)[index][len(oracle._METHOD_PREFIX):]
        section += cstring(f'@static_code_name{index}', method)
        section += cstring(f'@static_qualname{index}', 'UnsafeIntrinsicMixin.' + method)
        section += (f'@static_code{index} = internal global [16 x ptr] [ptr @static_module, '
                    f'ptr @static_code_name{index}, ptr @static_qualname{index}, ptr @static_file, '
                    'ptr inttoptr (i64 1 to ptr), ptr inttoptr (i64 0 to ptr), ptr @static_public_module, '
                    'ptr inttoptr (i64 134217731 to ptr), ptr inttoptr (i64 3 to ptr), ptr @static_varnames, '
                    'ptr null, ptr null, ptr null, ptr null, ptr null, ptr null]\n')
        replacement = (f'call i64 @py_func_new_static_def({args[2]}, {args[3]}, ptr %descriptor, '
                       f'ptr @static_code{index}, ptr null, i64 0, ptr null, {args[4]})')
        assert line in body
        body = body.replace(line, replacement, 1)
    return section, body


def _check_method_binding_preserves_exact_class_root_address_aliases(alias, *, constructor=False):
    section, body = _static_constructor_binding_fixture() if constructor else _static_binding_fixture()
    address = ('bitcast ptr %class_root to ptr' if alias == 'bitcast'
               else 'getelementptr [1 x ptr], ptr %class_root, i64 0, i64 0')
    body += (f'  %class_alias = {address}\n'
             '  store ptr %class, ptr %class_alias\n'
             '  %rooted_class = load ptr, ptr %class_root\n')
    body = body.replace('@py_class_add_method(ptr %class,', '@py_class_add_method(ptr %rooted_class,')
    body = body.replace('@py_class_setattr_raw(ptr %class,', '@py_class_setattr_raw(ptr %rooted_class,')
    oracle.require_tar_unsafe_methods(_source(), section, body, require_definition)


_STATIC_METHOD_BINDING_DAMAGES = (
    'mutable', 'filled_cell', 'constant_cell', 'made_each_time', 'short', 'long', 'tuple_kind', 'outer_count', 'inner_count', 'magic', 'name',
    'kind', 'flag', 'default', 'raw_string', 'object_tag', 'object_length', 'duplicate_descriptor',
    'offset', 'unknown_address', 'cyclic_address', 'loaded_address', 'build_arity', 'build_type',
    'build_argument_type', 'unused_build', 'wrong_class', 'both_wrong_class', 'unpublished_class',
    'class_offset', 'mixed_class_root', 'mixed_signature_root', 'mixed_callable_root',
    'class_constructor_type', 'class_constructor_arity', 'shared_frame_classes', 'object_class_name',
)


def _check_static_unsafe_method_binding_rejects_malformed_or_detached_values(damage, *, constructor=False):
    section, body = _static_constructor_binding_fixture() if constructor else _static_binding_fixture()
    original = (section, body)
    descriptor = next(line for line in section.splitlines() if line.startswith('@".signature.descriptor"'))
    words = 29 if constructor else 25
    replacements = {
        'mutable': (f'internal constant [{words} x ptr]', f'internal global [{words} x ptr]'),
        'filled_cell': ('@signature_cell = internal global ptr null', '@signature_cell = internal global ptr @static_module'),
        'constant_cell': ('@signature_cell = internal global ptr null', '@signature_cell = internal constant ptr null'),
        'made_each_time': ('ptr inttoptr (i64 8 to ptr)', 'ptr inttoptr (i64 4 to ptr)'),
        'short': (f'[{words} x ptr]', f'[{words - 1} x ptr]'),
        'long': (f'[{words} x ptr]', f'[{words + 1} x ptr]'),
        'tuple_kind': ('ptr inttoptr (i64 4 to ptr)', 'ptr inttoptr (i64 6 to ptr)'),
        'outer_count': ('ptr inttoptr (i64 11 to ptr)', 'ptr inttoptr (i64 9 to ptr)'),
        'inner_count': ('ptr inttoptr (i64 7 to ptr)', 'ptr inttoptr (i64 5 to ptr)'),
        'kind': ('ptr inttoptr (i64 1 to ptr)', 'ptr inttoptr (i64 3 to ptr)'),
        'flag': ('ptr inttoptr (i64 12 to ptr)', 'ptr inttoptr (i64 14 to ptr)'),
        'default': ('ptr inttoptr (i64 10 to ptr)', 'ptr null'),
        'object_tag': ('i64 1, i32 4, i32 1', 'i64 1, i32 6, i32 1'),
        'object_length': ('i64 25, i64 -1', 'i64 24, i64 -1'),
    }
    if damage in replacements:
        old, new = replacements[damage]
        assert old in section
        section = section.replace(old, new, 1)
    elif damage in ('magic', 'name', 'raw_string'):
        objects = re.findall(r'ptr bitcast \(ptr (@"\.object\.\d+") to ptr\)', descriptor)
        target = objects[0 if damage != 'name' else 1]
        replacement = (objects[2] if damage == 'name' else objects[1]) if damage != 'raw_string' else target.replace('.object.', '.literal.')
        changed = section.replace('ptr ' + target + ' to ptr', 'ptr ' + replacement + ' to ptr', 1)
        assert changed != section
        section = changed
    elif damage == 'duplicate_descriptor':
        section += descriptor + '\n'
    elif damage in ('offset', 'unknown_address', 'cyclic_address', 'loaded_address'):
        old = f'%descriptor = getelementptr inbounds [{words} x ptr], ptr @".signature.descriptor", i32 0, i32 0'
        new = {
            'offset': old[:-1] + '1',
            'unknown_address': '%descriptor = inttoptr i64 16 to ptr',
            'cyclic_address': '%descriptor = bitcast ptr %cycle to ptr\n  %cycle = bitcast ptr %descriptor to ptr',
            'loaded_address': '%descriptor = load ptr, ptr @".signature.descriptor"',
        }[damage]
        body = body.replace(old, new)
    elif damage == 'build_arity':
        body = body.replace('@py_static_aggregate_build(ptr %descriptor)', '@py_static_aggregate_build(ptr %descriptor, ptr null)')
    elif damage == 'build_type':
        body = body.replace('call ptr @py_static_aggregate_build', 'call i64 @py_static_aggregate_build')
    elif damage == 'build_argument_type':
        body = body.replace('@py_static_aggregate_build(ptr %descriptor)', '@py_static_aggregate_build(i64 %descriptor)')
    elif damage == 'unused_build':
        body = body.replace('store ptr %signature_tuple,', 'store ptr %unrelated,')
    elif damage in ('wrong_class', 'both_wrong_class'):
        body = body.replace('@py_class_add_method(ptr %class,', '@py_class_add_method(ptr %other_class,')
        if damage == 'both_wrong_class':
            body = body.replace('@py_class_setattr_raw(ptr %class,', '@py_class_setattr_raw(ptr %other_class,')
    elif damage == 'unpublished_class':
        body = re.sub(r'^  store ptr %class, ptr @"\.class\.[^"]+"\n', '', body, flags=re.M)
    elif damage == 'class_offset':
        body += '  %offset_class = getelementptr i8, ptr %class, i64 8\n'
        body = body.replace('@py_class_add_method(ptr %class,', '@py_class_add_method(ptr %offset_class,')
        body = body.replace('@py_class_setattr_raw(ptr %class,', '@py_class_setattr_raw(ptr %offset_class,')
    elif damage == 'mixed_class_root':
        body += '  store ptr %class, ptr %mixed\n  store ptr %other_class, ptr %mixed\n  %mixed_class = load ptr, ptr %mixed\n'
        body = body.replace('@py_class_add_method(ptr %class,', '@py_class_add_method(ptr %mixed_class,')
        body = body.replace('@py_class_setattr_raw(ptr %class,', '@py_class_setattr_raw(ptr %mixed_class,')
    elif damage == 'mixed_signature_root':
        body += '  store ptr %unrelated, ptr %signature\n'
    elif damage == 'mixed_callable_root':
        body += '  store ptr %unrelated, ptr %output0\n'
    elif damage == 'class_constructor_type':
        body = body.replace('%class = call ptr @py_class_new', '%class = call i64 @py_class_new')
    elif damage == 'class_constructor_arity':
        body = body.replace(', ptr null, i32 0, ptr null, i32 0)', ', ptr null, i32 0)')
    elif damage == 'object_class_name':
        value = 'UnsafeIntrinsicMixin'
        data = ''.join('\\' + format(byte, '02X') for byte in value.encode()) + '\\00'
        section += ('@same_class_name = internal global { i64, i32, i32, i64, i64, i64, [21 x i8] } '
                    '{ i64 1, i32 4, i32 1, i64 20, i64 -1, i64 -1, [21 x i8] c"' + data + '" }\n')
        body = re.sub(r'@py_class_new\(ptr @"[^\"]+",', '@py_class_new(ptr @same_class_name,', body)
    else:
        # These two cells have the same frame base, but distinct object owners.
        body += ('  %first = getelementptr [2 x ptr], ptr %frame, i64 0, i64 0\n'
                 '  %second = getelementptr [2 x ptr], ptr %frame, i64 0, i64 1\n'
                 '  store ptr %class, ptr %first\n  store ptr %other_class, ptr %second\n'
                 '  %first_class = load ptr, ptr %first\n  %second_class = load ptr, ptr %second\n')
        body = body.replace('@py_class_add_method(ptr %class,', '@py_class_add_method(ptr %first_class,')
        body = body.replace('@py_class_setattr_raw(ptr %class,', '@py_class_setattr_raw(ptr %second_class,')
    assert (section, body) != original, (damage, "ineffective mutation")
    try:
        oracle.require_tar_unsafe_methods(_source(), section, body, require_definition)
    except AssertionError:
        return
    pytest.fail("static method binding accepted damage: " + damage)


_STATIC_CONSTRUCTOR_SHARED_DAMAGES = tuple(
    damage for damage in _STATIC_METHOD_BINDING_DAMAGES
    if damage not in ('build_arity', 'build_type', 'build_argument_type', 'unused_build', 'mixed_signature_root')
)
_STATIC_CONSTRUCTOR_DAMAGES = (
    'arity', 'return_type', *(f'argument_type_{index}' for index in range(8)),
    'entry', 'name', 'descriptor', 'definition', 'offset_definition',
    'module', 'qualname', 'code_name', 'public_module', 'code_counts', 'code_flags',
    'code_is_module', 'code_varnames', 'duplicate_code_descriptor', 'bad_code_layout',
    'doc', 'role', 'auto_park_role', 'continuation_role', 'cache',
    'null_output', 'offset_output', 'detached_output', 'status_value', 'dormant_constructor',
)


def _check_static_constructor_binding_rejects_damage(damage):
    section, body = _static_constructor_binding_fixture()
    original = (section, body)
    _status, _callee, args, line = next(call for call in oracle._Flow(body).calls
                                      if call[1] == 'py_func_new_static_def')
    damaged = list(args)
    if damage == 'arity':
        damaged.append('ptr null')
    elif damage.startswith('argument_type_'):
        index = int(damage.rsplit('_', 1)[1])
        damaged[index] = ('ptr ' if index == 5 else 'i64 ') + args[index].split(' ', 1)[1]
    elif damage == 'return_type':
        body = body.replace(line, line.replace('call i64 ', 'call ptr '), 1)
    elif damage == 'status_value':
        body = body.replace('store ptr %callable0,', 'store ptr %status0,', 1)
    elif damage == 'dormant_constructor':
        body = body.replace(line, line.replace('@py_func_new_static_def(', '@unrelated('), 1)
        body += '  %unused_status = ' + line.replace(args[7], 'ptr %unused_output') + '\n'
    elif damage in ('module', 'qualname', 'code_name', 'public_module', 'code_counts',
                    'code_flags', 'code_is_module', 'code_varnames', 'duplicate_code_descriptor', 'bad_code_layout'):
        definition = next(line for line in section.splitlines() if line.startswith('@static_code0 ='))
        if damage == 'duplicate_code_descriptor':
            section += definition + '\n'
        else:
            old, new = {
                'module': ('ptr @static_module', 'ptr @static_qualname0'),
                'qualname': ('ptr @static_qualname0', 'ptr @static_qualname1'),
                'code_name': ('ptr @static_code_name0', 'ptr @static_code_name1'),
                'public_module': ('ptr @static_public_module', 'ptr @static_qualname0'),
                'code_counts': ('ptr inttoptr (i64 3 to ptr)', 'ptr inttoptr (i64 2 to ptr)'),
                'code_flags': ('ptr inttoptr (i64 134217731 to ptr)', 'ptr inttoptr (i64 3 to ptr)'),
                'code_is_module': ('ptr inttoptr (i64 0 to ptr)', 'ptr inttoptr (i64 1 to ptr)'),
                'code_varnames': ('ptr @static_varnames', 'ptr @static_file'),
                'bad_code_layout': ('[16 x ptr]', '[15 x ptr]'),
            }[damage]
            assert definition.count(old) == 1
            section = section.replace(definition, definition.replace(old, new, 1), 1)
    else:
        index, value = {
            'entry': (0, 'ptr @wrong_adapter'), 'name': (1, 'ptr @static_module'),
            'descriptor': (2, 'ptr %unrelated'), 'definition': (3, 'ptr @static_code1'),
            'offset_definition': (3, 'ptr getelementptr inbounds ([16 x ptr], ptr @static_code0, i32 0, i32 1)'),
            'doc': (4, 'ptr %unrelated'), 'role': (5, 'i64 1'),
            'auto_park_role': (5, 'i64 8388608'), 'continuation_role': (5, 'i64 67108864'),
            'cache': (6, 'ptr %publication0'),
            'null_output': (7, 'ptr null'), 'offset_output': (7, 'ptr getelementptr ([2 x ptr], ptr %output0, i64 0, i64 1)'),
            'detached_output': (7, 'ptr %unrelated'),
        }[damage]
        damaged[index] = value
    if damaged != args:
        body = body.replace(line, 'call i64 @py_func_new_static_def(' + ', '.join(damaged) + ')', 1)
    assert (section, body) != original, (damage, 'ineffective mutation')
    with pytest.raises(AssertionError, match='not bound to real class'):
        oracle.require_tar_unsafe_methods(_source(), section, body, require_definition)


def _check_real_three_argument_method_bindings_use_both_signature_representations(tmp_path, monkeypatch, static):
    """Actual one-module host IR, without compiling the full PCC closure."""
    from pcc.frontends.python.pipeline import compile_python_multi
    from pcc.frontends.python.pipeline_targets import host_target_triple
    from tests.owned_ir_validation import verify_ir_text

    monkeypatch.setenv('PCC_STATIC_AGGREGATE', '1' if static else '0')
    monkeypatch.setenv('PCC_PY_FRONTEND_JOBS', '1')
    monkeypatch.setenv('PCC_PYTHON_IR_PASS_JOBS', '1')
    for name in ('PCC_DIRECT_INDEXED_KERNEL_CAPTURE', 'PCC_DIRECT_INDEXED_KERNEL_EMIT', 'PCC_HOST_INDEXED_PROCESS_SPLIT'):
        monkeypatch.setenv(name, '0')
    monkeypatch.delenv('PCC_PYTHON_IR_PASSES', raising=False)
    monkeypatch.delenv('PCC_PYTHON_IR_PASS_SKIP_MODULE_PREFIXES', raising=False)
    probe = tmp_path / 'methods.py'
    probe.write_text('UNSAFE_INTRINSICS = None\n'
                     'class UnsafeIntrinsicMixin:\n'
                     '    _UNSAFE_INTRINSICS = UNSAFE_INTRINSICS\n'
                     '    def _emit_unsafe_file_mutation(self, intrinsic, expr):\n'
                     '        return expr\n'
                     '    def _emit_unsafe_intrinsic_call(self, intrinsic, expr):\n'
                     '        return expr\n')
    output = tmp_path / 'methods.ll'
    compile_python_multi([str(probe)], str(output), module_names=[oracle._UNSAFE],
                         entry_module=oracle._UNSAFE, emit_llvm_only=True, target_triple=host_target_triple(),
                         ir_scaffold_mode='on', backend='self', recursive_stdlib=False)
    assert 0 < output.stat().st_size < 2 * 1024 * 1024
    section = output.read_text()
    verify_ir_text(section)
    assert 'strict.nolib.stub' not in section and not re.search(r'\b(?:call|invoke)\b[^\n]*@"?py_cpy_', section)
    # A single entry module lowers its class body in main, where the class
    # statement runs; closure dependencies run it in module-top instead.
    initializer = 'main'
    body = oracle._definition(section, initializer).group('body')
    assert bool(re.search(r'@"?\.pcc\.static\.agg\.func\.sig\.\d+"? = internal constant \[48 x ptr\]', section)) == static
    if static:
        # Independently reject a well-formed but incorrect receiver-elided
        # projection, even when the original five fields remain intact.
        descriptors = oracle._static_method_signature_descriptors(section, projected=True, captures=True)
        assert descriptors
        for name in descriptors:
            match = next(m for m in oracle._GLOBAL.finditer(section)
                         if '@' + m['symbol'].strip('"') == name)
            cells = oracle._arguments(re.fullmatch(r'internal\s+constant\s+\[48 x ptr\]\s+\[(.*)\]', match['value'])[1])
            for index, replacement in ((30, 'ptr inttoptr (i64 9 to ptr)'),
                                       (34, cells[11]), (40, 'ptr inttoptr (i64 3 to ptr)'),
                                       (47, 'ptr null')):
                damaged = cells.copy()
                damaged[index] = replacement
                assert damaged != cells
                corrupt = section.replace(match[0], match[0].replace(match['value'],
                    'internal constant [48 x ptr] [' + ', '.join(damaged) + ']'), 1)
                assert name not in oracle._static_method_signature_descriptors(corrupt, projected=True, captures=True)
    flow = oracle._Flow(body)
    constructors = [callee for _, callee, _, _ in flow.calls
                    if callee in ('py_func_new_static_def', 'py_func_new_signature_slots')]
    constructor = 'py_func_new_static_def' if static else 'py_func_new_signature_slots'
    assert constructors == [constructor, constructor]
    # The static constructor now builds captures/signature under runtime roots;
    # the original inline static-builder path remains covered above.
    assert not any(callee == 'py_static_aggregate_build' for _, callee, _, _ in flow.calls)
    assert any(callee == 'py_tuple_new' and args == ['i64 5'] for _, callee, args, _ in flow.calls) != static
    helper = getattr(oracle, '_require_method_class_binding', None)
    real_binding_mutations = 0
    if helper is None:
        # Running this same probe against the exact preimage must fail at the
        # old class-binding assertion, before the deliberately small bodies'
        # unrelated production diagnostic checks.
        oracle.require_tar_unsafe_methods(_source(), section, body, require_definition)
    else:
        methods = (oracle.MUTATION_METHOD, oracle.DISPATCH_METHOD)
        calls = [call for call in flow.calls if call[1] == constructor]
        for symbol in methods:
            helper(section, body, symbol, require_metadata=True)
        # Mutate the actual emitted SSA, not a replacement construction
        # model. Both callable owners are real but they are not interchangeable.
        output_index = 7 if static else 4
        outputs = [call[2][output_index] for call in calls]
        assert outputs[0] != outputs[1]
        roots = [{'*' + token for token in oracle._tokens(value)} for value in outputs]
        publications = [[call for call in flow.calls
                         if call[1] in ('py_class_add_method', 'py_class_setattr_raw')
                         and len(call[2]) == 3 and oracle._binding_origin(flow, call[2][2], root)]
                        for root in roots]
        assert all({call[1] for call in rows} == {'py_class_add_method', 'py_class_setattr_raw'}
                   for rows in publications)
        code_calls = calls if static else [
            next(call for call in flow.calls if call[1] == 'py_func_init_metadata_slots'
                 and call[2][0] == value) for value in outputs
        ]
        code_index = 3 if static else 1
        first, other = code_calls
        first_code, other_code = first[2][code_index], other[2][code_index]
        assert first_code != other_code
        damages = [
            (first[3], first[3].replace(first_code, other_code, 1)),
        ]
        if not static:
            # The code descriptor belongs to the constructor output, not
            # just some successful metadata call for a different method.
            damages.append((first[3], first[3].replace(outputs[0], outputs[1], 1)))
        setter = next(call for call in publications[0] if call[1] == 'py_class_setattr_raw')
        other_setter = next(call for call in publications[1] if call[1] == 'py_class_setattr_raw')
        damages.extend((
            (setter[3], setter[3].replace(setter[2][2], other_setter[2][2], 1)),
            (setter[3], setter[3].replace(setter[2][0], 'ptr null', 1)),
        ))
        for original, damaged in damages:
            assert original != damaged and body.count(original) == 1
            with pytest.raises(AssertionError, match='not bound to real class'):
                helper(section, body.replace(original, damaged, 1), methods[0], require_metadata=True)
            real_binding_mutations += 1
        assert real_binding_mutations == (3 if static else 4)
    return {"static": static, "constructor": constructor, "ir_bytes": output.stat().st_size,
            "ir_sha256": hashlib.sha256(section.encode()).hexdigest(),
            "rejected_real_binding_mutations": real_binding_mutations, "native_execution": False}


@pytest.mark.parametrize('damage', ('none', 'wrong_attribute', 'detached_callable',
                                    'detached_receiver', 'detached_flag', 'copy_wrong_source'))
def test_loaded_method_local_root_protocol_preserves_real_binding(damage):
    pool = _Pool()
    name = pool.name('call')
    pool.name('other')
    body = f"""
  store ptr %owner, ptr %owner_root
  %status = call i64 @pcc_gc_root_copy_local(ptr %receiver_root, ptr %owner_root, i64 1)
  %receiver = load ptr, ptr %receiver_root
  %method = call ptr (ptr, ptr, ptr) @py_obj_load_method(ptr %receiver, ptr {name}, ptr %out_self)
  store ptr %method, ptr %method_root
  %bound = load ptr, ptr %out_self
  %has_self = icmp ne ptr %bound, null
  %flag = zext i1 %has_self to i64
  %callee = load ptr, ptr %method_root
  %receiver2 = load ptr, ptr %receiver_root
  call ptr (ptr, ptr, ptr, i64) @py_obj_call_loaded_method(ptr %callee, ptr %receiver2, ptr %args, i64 %flag)
"""
    replacements = {
        'wrong_attribute': (name, pool.name('other')),
        'detached_callable': ('ptr %callee, ptr %receiver2', 'ptr %foreign, ptr %receiver2'),
        'detached_receiver': ('ptr %callee, ptr %receiver2', 'ptr %callee, ptr %foreign'),
        'detached_flag': ('i64 %flag)', 'i64 1)'),
        'copy_wrong_source': ('ptr %owner_root, i64 1', 'ptr %other_root, i64 1'),
    }
    if damage != 'none':
        old, new = replacements[damage]
        body = body.replace(old, new)
        with pytest.raises(AssertionError):
            oracle._dynamic_attribute_call(pool.declarations, body, 'call', receiver={'%owner'})
    else:
        oracle._dynamic_attribute_call(pool.declarations, body, 'call', receiver={'%owner'})


@pytest.mark.parametrize('damage', ('none', 'detached_callable', 'detached_receiver',
                                    'receiver_without_test', 'detached_flag'))
def test_loaded_method_called_from_owned_roots_keeps_its_binding(damage):
    pool = _Pool()
    name = pool.name('call')
    body = f"""
  store ptr %owner, ptr %receiver_root
  %receiver = load ptr, ptr %receiver_root
  %method = call ptr (ptr, ptr, ptr) @py_obj_load_method(ptr %receiver, ptr {name}, ptr %out_self)
  store ptr %method, ptr %method_root
  %bound = load ptr, ptr %out_self
  %has_self = icmp ne ptr %bound, null
  %flag = zext i1 %has_self to i64
  %test = icmp ne i64 %flag, 0
  %self_root = select i1 %test, ptr %receiver_root, ptr null
  %status = call i64 @py_obj_call_loaded_method_owned_roots(ptr %method_root, ptr %self_root, ptr %sources, i64 1, ptr %out)
"""
    replacements = {
        'detached_callable': ('(ptr %method_root,', '(ptr %foreign,'),
        'detached_receiver': ('ptr %receiver_root, ptr null', 'ptr %foreign, ptr null'),
        'receiver_without_test': ('ptr %self_root, ptr %sources', 'ptr %receiver_root, ptr %sources'),
        'detached_flag': ('icmp ne i64 %flag, 0', 'icmp ne i64 1, 0'),
    }
    if damage == 'none':
        oracle._dynamic_attribute_call(pool.declarations, body, 'call', receiver={'%owner'})
        return
    old, new = replacements[damage]
    assert old in body
    with pytest.raises(AssertionError):
        oracle._dynamic_attribute_call(pool.declarations, body.replace(old, new), 'call', receiver={'%owner'})
