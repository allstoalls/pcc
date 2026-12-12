"""Private single-path use obligations; all new execution is CI-only and UNRUN.

Rust Reference items.use (including all namespaces and 2015 path roots),
names.preludes.extern and visibility-and-privacy. Imported names retain their
actual supplied declaration identity. No use item fabricates core/std sources,
registers a lang item, bypasses rustc checking or qualifies a real project.
https://doc.rust-lang.org/reference/items/use-declarations.html
https://doc.rust-lang.org/reference/names/preludes.html
"""
from pathlib import Path
import hashlib
import platform
import shutil
import subprocess
import sys

import pytest

from pcc.frontends.rust import RustError, compile_rust
from pcc.frontends.rust.crate_context import parse_crate_sources
from pcc.frontends.rust.generics import PRIMITIVES
from pcc.frontends.rust.module_resolution import (
    ModuleNamespaces, ModuleResolution, analyze_crate_syntax,
)
from pcc.frontends.rust.syntax import CallableSignature, Parser
from pcc.frontends.rust.types import SharedReference
from tests.rust.certification_support import actual_check_prerequisite, certify_source


PROGRAMS = ('use_function_alias', 'use_module_alias', 'use_type_alias',
            'use_forward_alias', 'use_parent_scope', 'use_crate_self_alias',
            'use_value_primitive_alias', 'use_grouped_tree', 'use_public_reexport',
            'use_reference_alias')
PROJECT = 'projects/fallible-streaming-iterator-0.1.9/src/lib.rs'
PROJECT_SHA256 = '7fb7428997bdd89c3ee0818ecee642f8d93882c9c66171c9c6194b732f337089'


def source(name):
    return Path(__file__).with_name('programs').joinpath(name + '.rs').read_text()


def graph(text, edition=2021):
    return parse_crate_sources('src/lib.rs', {'src/lib.rs': text},
                               crate_name='use_test', edition=edition)


def compile_source(text, **options):
    return compile_rust(text, experimental_rustc_checked=True, **options)


def parse_retaining_associated_types(parser, monkeypatch, gap=None):
    """Parse with the real parser, retaining every associated type it returns.

    ``gap`` is ``(line, column, message, token)`` for the next unsupported
    parser boundary; without it the whole source must parse. ``token`` is the
    current token's text at that location, or ``(text, line, column)`` when
    the boundary is reported at an earlier token of the same item.
    """
    associated_types = []
    parse_associated_type = parser.associated_type

    def retain_associated_type(**options):
        item = parse_associated_type(**options)
        associated_types.append(item)
        return item

    monkeypatch.setattr(parser, 'associated_type', retain_associated_type)
    if gap is None:
        parser.parse()
    else:
        line, column, message, token = gap
        with pytest.raises(RustError, match=rf'^{line}:{column}: {message}$'):
            parser.parse()
        expected = token if isinstance(token, tuple) else (token, line, column)
        assert (parser.token.text, parser.token.line, parser.token.column) == expected
    return [(item.token.text, item.token.line, item.token.column, item.value,
             [(bound.path, bound.relaxed) for bound in item.bounds])
            for item in associated_types]


def test_use_syntax_retains_tokens_docs_and_original_codepoint_span():
    text = 'mod target{pub fn value(){}}\n/// original import\nuse self::target::value as read;'
    parser = Parser(text, source_path='src/lib.rs')
    parser.parse()
    item, = parser.uses
    assert tuple(token.text for token in item.path) == ('self', 'target', 'value')
    assert item.binding is item.alias and item.alias.text == 'read'
    assert item.documentation[0].text == ' original import'
    assert (item.token.line, item.token.column, item.token.source_path) == (3, 1, 'src/lib.rs')
    assert text[slice(*item.source_span)] == 'use self::target::value as read;'
    assert parser.modules[0].body.uses == []


def test_grouped_use_tree_declares_one_simple_use_per_leaf():
    # Former gap row ('group', 'use a::{value};') is now this positive form.
    text = ('mod a{pub fn value(){} pub mod b{pub fn v(){} pub fn w(){}}}\n'
            '/// grouped\nuse self::a::{value, b::{v as read, w,},};\nuse {a::b::v};')
    parser = Parser(text, source_path='src/lib.rs')
    parser.parse()
    assert [('::'.join(token.text for token in item.path), item.binding.text)
            for item in parser.uses] == [
        ('self::a::value', 'value'), ('self::a::b::v', 'read'),
        ('self::a::b::w', 'w'), ('a::b::v', 'v')]
    last = parser.uses[-1]
    assert {(item.token.line, item.token.column) for item in parser.uses[:3]} == {(3, 1)}
    assert all(item.documentation[0].text == ' grouped' for item in parser.uses[:3])
    assert {text[slice(*item.source_span)] for item in parser.uses[:3]} == {
        'use self::a::{value, b::{v as read, w,},};'}
    assert text[slice(*last.source_span)] == 'use {a::b::v};'


def test_public_use_marks_every_leaf_as_a_reexport():
    # Former gap row ('reexport', 'pub use a::value;') is now this positive form.
    text = 'mod a{pub fn value(){} pub fn other(){}} pub use a::{value, other as o}; use a::value as v;'
    parser = Parser(text)
    parser.parse()
    assert [(item.binding.text, item.public) for item in parser.uses] == [
        ('value', True), ('o', True), ('v', False)]
    resolver = ModuleNamespaces(graph('mod a{mod inner{pub fn v(){}} pub use self::inner::v;}'))
    owner = next(module for module in resolver.modules.values() if module.identity.components == ('a',))
    declaration = resolver.resolve('a::v', 'value', resolver.root, owner.body.uses[0].token)
    assert declaration.identity.module.components == ('a', 'inner')


def test_use_tree_nesting_has_an_explicit_bound():
    text = 'mod a{pub fn value(){}} use ' + 'a::{' * 33 + 'value' + '}' * 33 + ';'
    with pytest.raises(RustError, match='use tree nesting exceeds implementation limit'):
        Parser(text).parse()


def test_use_parser_advances_associated_types_but_keeps_fn_bounds_explicit(monkeypatch):
    # Independent parser controls, not a rewritten or certified upstream crate.
    prefix = ('mod owner{pub fn value(){}}\nuse owner::value;\n'
              'trait Iter{type Item:?Sized;type Error;')
    parser = Parser(prefix + '}')
    parser.parse()
    trait, = parser.traits
    assert trait.token.text == 'Iter'
    assert [(item.token.text, item.value,
             [(bound.path, bound.relaxed) for bound in item.bounds])
            for item in trait.associated_types] == [
        ('Item', None, [('Sized', True)]), ('Error', None, []),
    ]
    assert ['::'.join(token.text for token in item.path) for item in parser.uses] == [
        'owner::value']
    text = prefix + '\nfn all<F>(&mut self,f:F) where F:FnMut(&Self::Item)->bool;}'
    parser = Parser(text)
    assert parse_retaining_associated_types(parser, monkeypatch) == [
        ('Item', 3, 17, None, [('Sized', True)]),
        ('Error', 3, 34, None, []),
    ]
    # The parser retains the Fn-family signature; its closure-trait meaning
    # remains an explicit semantic gap (tests/rust/test_rust_closure_syntax.py).
    predicate, = parser.traits[0].methods[0].where_predicates
    bound, = predicate.bounds
    assert (predicate.parameter.text, bound.path, bound.token.line, bound.token.column) == ('F', 'FnMut', 4, 34)
    assert bound.callable == CallableSignature((SharedReference('Self::Item', False, None),), 'bool')


def test_single_use_binds_both_modeled_namespaces_to_the_canonical_owner():
    text = ('mod provider{pub struct Name{pub value:u64} pub fn Name()->u64{42}}'
            'use crate::provider::Name as Imported;')
    crate = graph(text)
    resolver = ModuleNamespaces(crate)
    token = crate.root.body.uses[0].token
    for namespace in ('type', 'value'):
        target = resolver.resolve('crate::provider::Name', namespace, resolver.root, token)
        alias = resolver.resolve('Imported', namespace, resolver.root, token)
        assert alias is target
        assert alias.identity.module.components == ('provider',)
        assert alias.identity.name == 'Name'
    assert ('type', 'Imported') not in crate.root.items
    assert ('value', 'Imported') not in crate.root.items


def test_imported_module_uses_target_identity_instead_of_inventing_an_alias_child():
    crate = graph('mod original{pub fn value(){}} use crate::original as alias;')
    resolver = ModuleNamespaces(crate)
    token = crate.root.body.uses[0].token
    assert resolver.resolve('alias::value', 'value', resolver.root, token) is resolver.resolve(
        'crate::original::value', 'value', resolver.root, token)


def test_outlined_use_resolution_preserves_logical_files_and_declaration_scope():
    sources = {'src/lib.rs': 'mod provider; mod reader; fn answer()->u64{reader::read()}',
               'src/provider.rs': 'pub fn value()->u64{42}',
               'src/reader.rs': 'use crate::provider::value as obtain; pub fn read()->u64{obtain()}'}
    crate = parse_crate_sources('src/lib.rs', sources, crate_name='outlined', edition=2021)
    checker = analyze_crate_syntax(crate)
    resolver = checker.module_resolution
    reader = next(module for module in resolver.modules.values() if module.identity.components == ('reader',))
    item, = reader.body.uses
    target = resolver.resolve('obtain', 'value', reader.identity, item.token)
    assert target.identity.module.components == ('provider',)
    assert reader.source.text == sources['src/reader.rs']
    assert item.token.source_path == 'src/reader.rs'


EDITION_ORIGINAL = ('mod values{pub fn read()->u64{42}}'
    'mod inner{mod values{pub fn read()->u64{7}} use values::read; pub fn result()->u64{read()}}')


@pytest.mark.parametrize('edition,owner', [(2015, ('values',)), (2018, ('inner', 'values')),
                                         (2021, ('inner', 'values')), (2024, ('inner', 'values'))])
def test_use_roots_follow_the_explicit_edition_without_changing_privacy_requester(edition, owner):
    crate = graph(EDITION_ORIGINAL, edition)
    resolver = ModuleNamespaces(crate)
    inner = next(module for module in resolver.modules.values() if module.identity.components == ('inner',))
    token = inner.body.uses[0].token
    assert resolver.resolve('read', 'value', inner.identity, token).identity.module.components == owner


INVALID = (
    # Exact independent-review counterexample. Rust's imported Number type
    # shadows the language-prelude u64; it is not the primitive return type.
    ('primitive-shadow-return', 'mod provider{pub struct Number{pub x:u64}} use provider::Number as u64; fn answer()->u64{42}', 'primitive-shadowing type use', 'E0308'),
    ('record-shadows-Copy', 'mod provider{pub struct Number{pub x:u64}} use provider::Number as Copy; fn id<T:Copy>(value:T)->T{value}', r'expected trait, found `Copy` \(rustc E0404\)', 'E0404'),
    ('record-shadows-Sized', 'mod provider{pub struct Number{pub x:u64}} use provider::Number as Sized; fn id<T:Sized>(value:T)->T{value}', r'expected trait, found `Sized` \(rustc E0404\)', 'E0404'),
    ('module-shadows-core-marker', 'mod provider{pub mod marker{pub struct Copy{pub x:u64}}} use provider as core; fn id<T:core::marker::Copy>(value:T)->T{value}', 'local/user trait bounds', 'E0404'),
    ('unresolved-import', 'mod a{} use a::missing; fn answer()->u64{42}', 'unknown use target', 'E0432'),
    ('unused-private-target', 'mod a{fn hidden(){}} use a::hidden; fn answer()->u64{42}', 'private item', 'E0603'),
    ('private-alias', 'mod a{pub fn value(){}} mod b{use crate::a::value as hidden;} fn answer(){b::hidden();}', 'private use binding', 'E0603'),
    ('binding-conflict', 'mod a{pub fn value(){}} use a::value; fn value(){}', 'duplicate imported value-namespace', 'E0255'),
    ('cycle', 'use self::b as a; use self::a as b;', 'cyclic use bindings', 'E0432'),
    # Every leaf of a grouped use tree is resolved and checked like a simple use.
    ('group-unresolved', 'mod a{} use a::{missing}; fn answer()->u64{42}', 'unknown use target', 'E0432'),
    ('group-private', 'mod a{fn hidden(){}} use a::{hidden}; fn answer()->u64{42}', 'private item', 'E0603'),
    # A `pub use` cannot widen the re-exported binding's visibility, even unused.
    ('reexport-private-item', 'mod a{fn hidden(){} pub use self::hidden as h;} fn answer()->u64{42}',
     'is private, and cannot be re-exported', 'E0364'),
    ('reexport-private-import', 'mod a{pub fn v(){}} mod b{use crate::a::v; pub use self::v as w;} fn answer()->u64{42}',
     'is private, and cannot be re-exported', 'E0364'),
    ('reexport-private-module', 'mod a{mod inner{} pub use self::inner as i;} fn answer()->u64{42}',
     'is private, and cannot be re-exported', 'E0365'),
    ('reexport-crate-private', 'fn top()->u64{1} mod a{pub use crate::top;} fn answer()->u64{42}',
     'only public within the crate, and cannot be re-exported outside', 'E0364'),
    # The re-export does not make its private source path nameable.
    ('reexport-source-path-private', 'mod a{mod inner{pub fn v()->u64{42}} pub use self::inner::v;} pub fn answer()->u64{a::inner::v()}',
     'private item', 'E0603'),
)


@pytest.mark.parametrize('name,text,message,code', INVALID)
def test_invalid_imports_are_checked_even_when_unused_and_never_enter_ir(name, text, message, code, monkeypatch):
    from pcc.frontends.rust.lowering import Lowerer
    monkeypatch.setattr(Lowerer, 'lower', lambda *args: pytest.fail('invalid import reached IR'))
    with pytest.raises(RustError, match=message):
        compile_source(text)


# The exact former E0573 negative is accepted by pinned rustc 1.91.1.
# Module names fall back to primitives in bare type positions; nominal types do
# not. See rustc_resolve::late::resolve_qpath_anywhere's primitive fallback:
# https://doc.rust-lang.org/nightly/nightly-rustc/src/rustc_resolve/late.rs.html
PRIMITIVE_MODULE_IMPORTS = (
    ('primitive-module-return', 'mod provider{pub fn value()->u64{42}} use provider as u64; fn answer()->u64{42}'),
    ('module', 'mod provider{pub fn value()->u64{42}} use provider as u64; fn answer(){u64::value();}'),
    ('crate-self-alias', 'extern crate self as original; use original as u64; fn answer(){}'),
    ('crate-self-member', 'extern crate self as original; use original as u64; fn value()->u64{42} fn answer()->u64{u64::value()}'),
)


PRIMITIVE_TYPE_IMPORTS = (
    ('well-typed-record', 'mod provider{pub struct Number{pub x:u64}} use provider::Number as u64; fn answer()->u64{u64{x:42}}'),
    ('enum', 'mod provider{pub enum Number{Value}} use provider::Number as u64; fn answer()->u64{u64::Value}'),
    ('both-namespaces', 'mod provider{pub struct Number{pub x:u64} pub fn Number()->u64{42}} use provider::Number as u64; fn answer(){u64();}'),
    ('forward-chain', 'use self::Intermediate as u64; use provider::Number as Intermediate; mod provider{pub struct Number{pub x:u64}} fn answer(){}'),
)
PRIMITIVE_TARGET_IMPORTS = (
    ('bare-language-type', 'use u64 as Word; fn answer()->Word{42}'),
    ('both-prelude-and-value', 'fn u64()->u64{42} use u64 as i64; fn answer()->bool{let value:i64=!0;value>0}'),
    ('unlowered-primitive-target', 'fn i128()->u64{42} use i128 as u64; fn answer()->u64{42}'),
)


@pytest.mark.parametrize('name,text', PRIMITIVE_TYPE_IMPORTS)
def test_every_primitive_shadowing_type_target_stays_an_explicit_gap(name, text, monkeypatch):
    from pcc.frontends.rust.lowering import Lowerer
    monkeypatch.setattr(Lowerer, 'lower', lambda *args: pytest.fail('primitive-shadowing import reached IR'))
    with pytest.raises(RustError, match='primitive-shadowing type use'):
        compile_source(text)


@pytest.mark.parametrize('name,text', PRIMITIVE_TARGET_IMPORTS)
def test_bare_primitive_targets_never_drop_the_language_prelude_namespace(name, text, monkeypatch):
    from pcc.frontends.rust.lowering import Lowerer
    monkeypatch.setattr(Lowerer, 'lower', lambda *args: pytest.fail('unresolved language-prelude import reached IR'))
    with pytest.raises(RustError, match='unqualified primitive use targets'):
        compile_source(text)


@pytest.mark.parametrize('name', sorted(PRIMITIVES - {'()'}))
def test_primitive_guard_checks_type_bindings_but_allows_value_only_names(name, monkeypatch):
    record = 'mod provider{pub struct Number{pub x:u64}} use provider::Number as ' + name + ';'
    with pytest.raises(RustError, match='primitive-shadowing type use'):
        ModuleNamespaces(graph(record))
    value = ('mod provider{pub fn value()->u64{42}} use provider::value as ' + name +
             '; pub fn answer()->u64{' + name + '()}')
    resolver = ModuleNamespaces(graph(value))
    alias = resolver.resolve(name, 'value', resolver.root, resolver.crate.root.body.uses[0].token)
    assert alias.identity.name == 'value' and alias.identity.module.components == ('provider',)
    with monkeypatch.context() as denied:
        denied.setattr(subprocess, 'Popen', lambda *args, **kwargs: pytest.fail('owned compile invoked tool'))
        assert compile_source(value).emit_object().startswith(b'\x7fELF')


@pytest.mark.parametrize('name', ('Copy', 'Sized', 'core'))
def test_marker_shadow_query_counts_imported_types_but_not_value_only_names(name):
    types = ModuleNamespaces(graph('mod provider{pub struct Number{pub x:u64}} use provider::Number as ' + name + ';'))
    values = ModuleNamespaces(graph('mod provider{pub fn value(){}} use provider::value as ' + name + ';'))
    assert types.has_local_type_binding(name, types.root)
    assert not values.has_local_type_binding(name, values.root)


@pytest.mark.parametrize('source', ('mod a{pub fn value(){}} use a::*;',
                                    'mod a{pub fn value(){}} use a::{*};'))
def test_original_module_glob_sources_now_bind_and_emit(source):
    resolver = ModuleNamespaces(graph(source))
    item, = resolver.crate.root.body.uses
    decl = resolver.resolve('value', 'value', resolver.root, item.glob)
    assert (decl.identity.module.components, decl.identity.name) == (('a',), 'value')
    assert compile_source(source).emit_object().startswith(b'\x7fELF')


GAPS = (
    ('enum-glob', 'enum E{A,B} use E::*;', 'non-module or enum variants'),
    ('group-private-glob', 'mod a{mod hidden{}} use a::hidden::{*};', 'private item'),
    ('group-self', 'mod a{pub fn value(){}} use a::{self};', 'duplicate imported type-namespace item'),
    ('empty-group', 'mod a{pub fn value(){}} use a::{};', 'empty use groups'),
    ('anonymous', 'mod a{pub fn value(){}} use a::value as _;', 'anonymous use'),
    ('absolute', 'mod a{pub fn value(){}} use ::a::value;', 'absolute use paths'),
    ('trailing-self', 'mod a{} use a::self as alias;', 'nonleading self/crate/super'),
    ('duplicate-spelling', 'mod a{pub fn value(){}} use a::value as first; use a::value as first;', 'namespace-merge resolution'),
    ('no-owned-core', '#![no_std] use core::collections;', 'implicit library/prelude source dependency is unavailable'),
    ('no-owned-marker', '#![no_std] use core::marker::Unpin;', 'implicit library/prelude source dependency is unavailable'),
    ('block-use', 'fn value(){} fn answer(){use self::value;}', 'block-scoped use'),
)


@pytest.mark.parametrize('name,text,message', GAPS)
def test_unowned_use_forms_and_library_dependencies_remain_explicit(name, text, message, monkeypatch):
    from pcc.frontends.rust.lowering import Lowerer
    monkeypatch.setattr(Lowerer, 'lower', lambda *args: pytest.fail('unowned import reached IR'))
    with pytest.raises(RustError, match=message):
        compile_source(text)


@pytest.mark.parametrize('name', PROGRAMS[:-1])
def test_value_use_originals_have_owned_source_ir_obligations(name, monkeypatch):
    monkeypatch.setattr(subprocess, 'Popen', lambda *args, **kwargs: pytest.fail('owned compile invoked tool'))
    assert compile_source(source(name)).emit_object().startswith(b'\x7fELF')


def test_import_reference_alias_compiles_with_owned_shared_loans(monkeypatch):
    from pcc.frontends.rust.lowering import Lowerer
    # Its shared references are owned loans now (stage 4).
    assert 'define' in compile_source(source('use_reference_alias')).ir_text


def test_long_forward_import_chain_has_an_explicit_bound_before_ir(monkeypatch):
    from pcc.frontends.rust.lowering import Lowerer
    monkeypatch.setattr(Lowerer, 'lower', lambda *args: pytest.fail('oversized use chain reached IR'))
    text = ''.join('use self::a' + str(index + 1) + ' as a' + str(index) + ';'
                   for index in range(129)) + 'fn a129(){}'
    with pytest.raises(RustError, match='use binding dependency chain exceeds implementation limit'):
        compile_source(text)


@pytest.mark.xdist_group(name='rust-native-reference')
@pytest.mark.pcc_gate(unavailable=actual_check_prerequisite())
@pytest.mark.parametrize('name', PROGRAMS)
def test_actual_same_input_check_precedes_owned_import_lowering(name, tmp_path, monkeypatch):
    original = source(name)
    checked = certify_source(original, tmp_path / 'actual-check')
    with monkeypatch.context() as denied:
        denied.setattr(subprocess, 'Popen', lambda *args, **kwargs: pytest.fail('owned compile invoked tool'))
        result = compile_source(original, rustc_check=checked)
        assert result.emit_object().startswith(b'\x7fELF') and result.externally_checked
    assert (tmp_path / 'actual-check/original.rs').read_bytes() == original.encode('utf-8')
    assert checked.provenance.source_sha256 == hashlib.sha256(original.encode()).hexdigest()


@pytest.mark.xdist_group(name='rust-native-reference')
@pytest.mark.pcc_gate(unavailable=actual_check_prerequisite())
@pytest.mark.parametrize('name,text', PRIMITIVE_TYPE_IMPORTS + PRIMITIVE_TARGET_IMPORTS)
def test_actual_valid_primitive_type_shadows_retain_the_owned_scope_gap(name, text, tmp_path, monkeypatch):
    from pcc.frontends.rust.lowering import Lowerer
    checked = certify_source(text, tmp_path / 'actual-check')
    monkeypatch.setattr(Lowerer, 'lower', lambda *args: pytest.fail('primitive-shadowing type import reached IR'))
    with monkeypatch.context() as denied:
        denied.setattr(subprocess, 'Popen', lambda *args, **kwargs: pytest.fail('owned compile invoked tool'))
        with pytest.raises(RustError, match='primitive-shadowing type use|unqualified primitive use targets'):
            compile_source(text, rustc_check=checked)
    assert checked.provenance.source_sha256 == hashlib.sha256(text.encode()).hexdigest()
    assert (tmp_path / 'actual-check/original.rs').read_bytes() == text.encode('utf-8')


@pytest.mark.xdist_group(name='rust-native-reference')
@pytest.mark.pcc_gate(unavailable=actual_check_prerequisite())
@pytest.mark.parametrize('alias,bound', [('Copy', 'Copy'), ('Sized', 'Sized'), ('core', 'core::marker::Copy')])
def test_actual_value_alias_keeps_the_canonical_marker_type_namespace(alias, bound, tmp_path, monkeypatch):
    text = ('mod provider{pub fn value()->u64{42}} use provider::value as ' + alias +
            '; fn id<T:' + bound + '>(value:T)->T{value} pub fn answer()->u64{id(' + alias + '())}')
    checked = certify_source(text, tmp_path / 'actual-check')
    with monkeypatch.context() as denied:
        denied.setattr(subprocess, 'Popen', lambda *args, **kwargs: pytest.fail('owned compile invoked tool'))
        result = compile_source(text, rustc_check=checked)
        assert result.externally_checked and result.standard_marker_contract is not None
        assert result.emit_object().startswith(b'\x7fELF')
    assert (tmp_path / 'actual-check/original.rs').read_bytes() == text.encode('utf-8')


@pytest.mark.xdist_group(name='rust-native-reference')
@pytest.mark.pcc_gate(unavailable=actual_check_prerequisite())
@pytest.mark.parametrize('edition', (2015, 2018, 2021, 2024))
def test_actual_same_input_edition_check_is_not_replaced_by_a_resolution_guess(edition, tmp_path, monkeypatch):
    from pcc.frontends.rust import check_rust_source
    from tests.rust.test_rust_certified_references import toolchain
    checked = check_rust_source(EDITION_ORIGINAL, toolchain=toolchain(),
        evidence_directory=tmp_path / 'actual-check', edition=edition)
    with monkeypatch.context() as denied:
        denied.setattr(subprocess, 'Popen', lambda *args, **kwargs: pytest.fail('owned compile invoked tool'))
        result = compile_source(EDITION_ORIGINAL, rustc_check=checked, edition=edition)
        assert result.emit_object().startswith(b'\x7fELF') and result.externally_checked
    assert (tmp_path / 'actual-check/original.rs').read_bytes() == EDITION_ORIGINAL.encode('utf-8')
    assert checked.provenance.edition == str(edition)


@pytest.mark.xdist_group(name='rust-native-reference')
@pytest.mark.pcc_gate(unavailable=actual_check_prerequisite())
def test_original_project_keeps_both_use_items_before_the_next_parser_gap(tmp_path, monkeypatch):
    from pcc.frontends.rust import check_rust_source
    from tests.rust.test_rust_certified_references import toolchain
    project = Path(__file__).resolve().parents[2].joinpath(PROJECT)
    original = project.read_bytes()
    assert hashlib.sha256(original).hexdigest() == PROJECT_SHA256
    assert len(original) == 21146
    source = original.decode('utf-8')
    checked = check_rust_source(source, toolchain=toolchain(),
        evidence_directory=tmp_path / 'actual-check', edition=2015)
    parser = Parser(source, edition=2015, rustc_check=checked)
    # Parse the whole authenticated source to EOF. All 28 associated
    # declarations remain observed, including the two in the parsed-then-
    # disabled Box<I> impl. The checked library command disables cfg(test);
    # no source prefix, guessed next error, or discarded declaration is used.
    assert parse_retaining_associated_types(parser, monkeypatch) == [
        ('Item', 28, 10, None, [('Sized', True)]),
        ('Error', 31, 10, None, []),
        ('Item', 310, 10, 'I::Item', []),
        ('Error', 311, 10, 'I::Error', []),
        ('Item', 339, 10, 'I::Item', []),
        ('Error', 340, 10, 'I::Error', []),
        ('Item', 382, 10, 'T', []),
        ('Error', 383, 10, 'E', []),
        ('Item', 430, 10, 'T', []),
        ('Error', 431, 10, 'E', []),
        ('Item', 467, 10, 'I::Item', []),
        ('Error', 468, 10, 'I::Error', []),
        ('Item', 508, 10, 'I::Item', []),
        ('Error', 509, 10, 'I::Error', []),
        ('Item', 595, 10, 'B', []),
        ('Error', 596, 10, 'I::Error', []),
        ('Item', 638, 10, 'B', []),
        ('Error', 639, 10, 'I::Error', []),
        ('Item', 679, 10, 'I::Item', []),
        ('Error', 680, 10, 'B', []),
        ('Item', 729, 10, 'I::Item', []),
        ('Error', 730, 10, 'I::Error', []),
        ('Item', 770, 10, 'I::Item', []),
        ('Error', 771, 10, 'I::Error', []),
        ('Item', 811, 10, 'I::Item', []),
        ('Error', 812, 10, 'I::Error', []),
        ('Item', 861, 10, 'I::Item', []),
        ('Error', 862, 10, 'I::Error', []),
    ]
    assert ['::'.join(token.text for token in item.path) for item in parser.uses] == [
        'core::cmp', 'core::marker::PhantomData']
    assert [(item.token.line, item.token.column, item.source_span) for item in parser.uses] == [
        (22, 1, (659, 673)), (23, 1, (674, 704))]
    assert [source[slice(*item.source_span)] for item in parser.uses] == [
        'use core::cmp;', 'use core::marker::PhantomData;']
    assert parser.token.kind == 'eof' and not parser.modules
    conditional, boxed, test_module = parser.conditional_items
    assert not conditional.enabled and not boxed.enabled and not test_module.enabled
    assert test_module.item == () and test_module.source_span == (20923, 21145)
    assert source[slice(*test_module.source_span)] == '\n'.join(source.splitlines()[892:899])
    attribute, = test_module.attributes
    assert attribute.syntax is parser.item_cfg_syntax[-1]
    assert (attribute.syntax.predicate.name, attribute.syntax.predicate.form) == ('test', 'word')
    assert attribute.configuration.test_harness is False
    assert attribute.configuration.source_sha256 == PROJECT_SHA256
    assert attribute.configuration.edition == 2015
    assert attribute.configuration.target_triple == checked.provenance.target_triple
    assert (test_module.tokens[0].line, test_module.tokens[-1].line) == (893, 899)
    assert checked.provenance.source_sha256 == PROJECT_SHA256
    assert checked.provenance.edition == '2015'
    assert checked.provenance.cfg == checked.provenance.dependencies == ()
    assert (tmp_path / 'actual-check/original.rs').read_bytes() == original
    assert project.read_bytes() == original
    # This bounded parser observation is not the independent strict project
    # gate, an owned core dependency or permission to lower unresolved imports.


@pytest.mark.integration
@pytest.mark.xdist_group(name='rust-native-reference')
@pytest.mark.pcc_gate(unavailable=actual_check_prerequisite() or (
    None if sys.platform.startswith('linux') and platform.machine() in {'x86_64', 'AMD64'}
    and shutil.which('rustc') and shutil.which('cc') else 'requires Linux native rustc/system-linker reference'))
def test_unchanged_use_originals_match_actual_native_rustc(tmp_path, monkeypatch):
    from tests.rust import test_rust_method_reference as reference
    monkeypatch.setattr(reference, 'PROGRAMS', PROGRAMS)
    reference.test_unchanged_inherent_programs_match_actual_rustc_native_execution(tmp_path, monkeypatch)


@pytest.mark.integration
@pytest.mark.xdist_group(name='rust-native-reference')
@pytest.mark.pcc_gate(unavailable=actual_check_prerequisite())
def test_actual_rustc_rejects_the_exact_invalid_use_originals(tmp_path, monkeypatch):
    from pcc.frontends.rust import RustExternalCheckError, compile_rust_checked
    from pcc.frontends.rust.lowering import Lowerer
    from tests.rust.test_rust_certified_references import toolchain
    monkeypatch.setattr(Lowerer, 'lower', lambda *args: pytest.fail('rustc-invalid import reached IR'))
    for name, text, message, code in INVALID:
        with pytest.raises(RustExternalCheckError, match=code):
            compile_rust_checked(text, toolchain=toolchain(), evidence_directory=tmp_path / name)
        assert (tmp_path / name / 'original.rs').read_bytes() == text.encode('utf-8')


@pytest.mark.parametrize('name,text', PRIMITIVE_MODULE_IMPORTS)
def test_primitive_module_alias_originals_emit_owned_objects(name, text, monkeypatch):
    monkeypatch.setattr(subprocess, 'Popen', lambda *args, **kwargs: pytest.fail('owned compile invoked tool'))
    assert compile_source(text).emit_object().startswith(b'\x7fELF')


@pytest.mark.xdist_group(name='rust-native-reference')
@pytest.mark.pcc_gate(unavailable=actual_check_prerequisite())
@pytest.mark.parametrize('name,text', PRIMITIVE_MODULE_IMPORTS)
def test_actual_valid_primitive_module_originals_certify_then_emit_owned(name, text, tmp_path, monkeypatch):
    checked = certify_source(text, tmp_path / 'actual-check')
    with monkeypatch.context() as denied:
        denied.setattr(subprocess, 'Popen', lambda *args, **kwargs: pytest.fail('owned compile invoked tool'))
        result = compile_source(text, rustc_check=checked)
        assert result.externally_checked and result.emit_object().startswith(b'\x7fELF')
    assert (tmp_path / 'actual-check/original.rs').read_bytes() == text.encode('utf-8')
    assert checked.provenance.source_sha256 == hashlib.sha256(text.encode()).hexdigest()


@pytest.mark.parametrize('name', sorted(PRIMITIVES - {'()'}))
def test_primitive_module_members_precede_associated_fallback(name):
    text = ('mod provider{pub fn member()->u64{42}} use provider as ' + name +
            '; fn answer(){}')
    resolver = ModuleResolution(graph(text))
    token = resolver.crate.root.body.uses[0].token
    assert resolver.associated_function(name, 'member', resolver.root, token).token.text == 'member'
    assert resolver.associated_function(name, 'max_value', resolver.root, token) is None
    # Returning None defers to the existing primitive method owner; it is not a
    # claim that primitive associated functions have been implemented.
    absent = ModuleResolution(graph('fn answer(){}'))
    assert absent.associated_function(name, 'max_value', absent.root, token) is None


@pytest.mark.parametrize('text,message', [
    ('mod provider{fn hidden()->u64{42}} use provider as u64; fn answer()->u64{u64::hidden()}', 'private item'),
    ('mod provider{} mod u64{} use provider as u64; fn answer(){}', 'duplicate imported type-namespace'),
])
def test_primitive_module_fallback_preserves_privacy_and_conflicts(text, message, monkeypatch):
    from pcc.frontends.rust.lowering import Lowerer
    monkeypatch.setattr(Lowerer, 'lower', lambda *args: pytest.fail('invalid module lookup reached IR'))
    with pytest.raises(RustError, match=message):
        compile_source(text)


@pytest.mark.xdist_group(name='rust-native-reference')
@pytest.mark.pcc_gate(unavailable=actual_check_prerequisite())
@pytest.mark.parametrize('text,code', [
    ('mod provider{fn hidden()->u64{42}} use provider as u64; fn answer()->u64{u64::hidden()}', 'E0603'),
    ('mod provider{} mod u64{} use provider as u64; fn answer(){}', 'E0255'),
])
def test_actual_primitive_module_privacy_and_conflicts_reject_originals(text, code, tmp_path, monkeypatch):
    from pcc.frontends.rust import RustExternalCheckError, compile_rust_checked
    from pcc.frontends.rust.lowering import Lowerer
    from tests.rust.test_rust_certified_references import toolchain
    monkeypatch.setattr(Lowerer, 'lower', lambda *args: pytest.fail('rustc-invalid module reached IR'))
    directory = tmp_path / 'actual-check'
    with pytest.raises(RustExternalCheckError, match=code):
        compile_rust_checked(text, toolchain=toolchain(), evidence_directory=directory)
    assert (directory / 'original.rs').read_bytes() == text.encode('utf-8')



def test_owned_core_min_canonical_identity_and_aliases():
    from pcc.frontends.rust.module_resolution import CORE_CMP_CONTRACT
    resolver = ModuleNamespaces(graph("use core::cmp as c; use c::min as smaller;"))
    item = resolver.crate.root.body.uses[-1]
    resolved = resolver.resolve('smaller', 'value', resolver.root, item.token)
    direct = resolver.resolve('core::cmp::min', 'value', resolver.root, item.token)
    assert resolved is direct
    assert direct.identity.module.crate.root_path == CORE_CMP_CONTRACT
    assert resolver.source_calls == {}


@pytest.mark.parametrize("source,predicate", [
    ("#![no_std] use core::cmp; pub fn f(a: usize,b: usize)->usize{cmp::min(a,b)}", "icmp ule"),
    ("use core::cmp::min as smaller; pub fn f(a: i64,b: i64)->i64{smaller(a,b)}", "icmp sle"),
    ("pub fn f(a: u64,b: u64)->u64{core::cmp::min(a,b)}", "icmp ule"),
    ("pub fn f(a: bool,b: bool)->bool{core::cmp::min(a,b)}", "icmp ule"),
    ("pub fn f()->usize{core::cmp::min(7,9)}", "icmp ule"),
    ("use core::cmp::min; pub fn f()->i64{min::<i64>(7,9)}", "icmp sle"),
])
def test_owned_core_min_primitive_ir(source, predicate):
    # No checked-external gate or source library substitution.
    result = compile_source(source)
    assert predicate in result.ir_text
    assert "select" in result.ir_text
    assert result.emit_object().startswith(b'\x7fELF')


def test_owned_core_min_operands_once_in_source_order():
    result = compile_source("""
      fn left()->i64{7}
      fn right()->i64{3}
      pub fn f()->i64{core::cmp::min(left(), right())}
    """)
    calls = [line for line in result.ir_text.splitlines() if " call " in line]
    assert len(calls) == 2
    assert ("@" + result.symbols["left"]) in calls[0]
    assert ("@" + result.symbols["right"]) in calls[1]


def test_owned_core_min_preserves_local_shadowing():
    ir = compile_source("""
      mod core { pub mod cmp { pub fn min(a:i32,b:i32)->i32{a+b} } }
      use core::cmp;
      pub fn f(a:i32,b:i32)->i32{cmp::min(a,b)}
    """).ir_text
    assert ' add ' in ir and ' call ' in ir and 'select' not in ir


@pytest.mark.parametrize("source,diagnostic", [
    ("use core::cmp::max;", "supports only the primitive min"),
    ("use core::cmp::*;", "glob target using a possibly shadowed core path"),
    ("use core::marker::Unpin;", "implicit library/prelude source dependency is unavailable"),
    ("pub fn f()->i64{core::cmp::min(1i64,2u64)}", "type mismatch"),
    ("pub fn f()->i64{core::cmp::min(1i64)}", "expects two arguments"),
    ("pub fn f(a:(i32,i32),b:(i32,i32))->(i32,i32){core::cmp::min(a,b)}", "requires a supported primitive integer or bool"),
    ("const A:i32=core::cmp::min(1,2);", "const initializers support literals"),
])
def test_owned_core_min_unsupported_boundaries(source, diagnostic):
    with pytest.raises(RustError, match=diagnostic):
        compile_source(source)



def test_owned_core_min_edition_and_no_core_boundaries():
    assert 'icmp ule' in compile_source(
        '#![no_std] use core::cmp; pub fn f(a:usize,b:usize)->usize{cmp::min(a,b)}',
        edition=2015).ir_text
    with pytest.raises(RustError, match="implicit library/prelude source dependency is unavailable"):
        compile_source('use core::cmp;', edition=2015)
    with pytest.raises(RustError):
        compile_source('#![no_core] use core::cmp;')


def test_owned_core_min_generic_ord_not_fabricated():
    with pytest.raises(RustError):
        compile_source('use core::cmp::min; pub fn f<T:Copy>(a:T,b:T)->T{min(a,b)}')
    # A monomorphized generic body can still contain a concrete primitive min.
    ir = compile_source('use core::cmp::min; fn f<T:Copy>(a:T)->i32{min(1i32,2)} pub fn g()->i32{f(3)}').ir_text
    assert 'icmp sle' in ir and 'select' in ir



def test_owned_core_min_glob_import_does_not_guess():
    with pytest.raises(RustError, match="ambiguous between a glob import and an extern-prelude crate"):
        compile_source("""
          mod shadow {pub mod core {pub mod cmp {pub fn min(a:i32,b:i32)->i32{a+b}}}}
          use shadow::*;
          use core::cmp;
          pub fn f(a:i32,b:i32)->i32{cmp::min(a,b)}
        """)



def test_owned_phantom_data_canonical_type_and_value_identity():
    from pcc.frontends.rust.types import CORE_PHANTOM_DATA
    resolver = ModuleNamespaces(graph("use core::marker::PhantomData as Marker;"))
    item = resolver.crate.root.body.uses[0]
    for space in ("type", "value"):
        direct = resolver.resolve("core::marker::PhantomData", space, resolver.root, item.token)
        alias = resolver.resolve("Marker", space, resolver.root, item.token)
        assert direct is alias
        assert alias.identity.module.crate.root_path == CORE_PHANTOM_DATA
    assert resolver.source_calls == {}


@pytest.mark.parametrize("source", [
    "use core::marker::PhantomData; pub fn f()->PhantomData<i32>{PhantomData}",
    "use core::marker::PhantomData as P; pub fn f()->P<i64>{P::<i64>}",
    "pub fn f()->core::marker::PhantomData<i32>{core::marker::PhantomData}",
    "use core::marker as m; pub fn f()->m::PhantomData<u64>{m::PhantomData}",
    "#![no_std] use core::marker::PhantomData; pub fn f()->PhantomData<(i32,usize)>{PhantomData}",
    "use core::marker::PhantomData; struct Empty<T,E>(PhantomData<(T,E)>); fn empty<T,E>()->Empty<T,E>{Empty(PhantomData)} pub fn f()->i32{let x=empty::<i32,u64>();42}",
])
def test_owned_phantom_data_zero_sized_ir(source):
    result = compile_source(source)
    assert "{}" in result.ir_text.replace(" ", "")
    assert result.emit_object().startswith(b'\x7fELF')


def test_owned_phantom_data_copy_independent_of_payload():
    result = compile_source("""
      use core::marker::PhantomData;
      struct NonCopy {x:i64}
      fn duplicate<T>(p:PhantomData<T>)->(PhantomData<T>,PhantomData<T>){(p,p)}
      pub fn f()->i32{let p=PhantomData::<NonCopy>; let a=p; let b=p; let c=duplicate::<NonCopy>(p);42}
    """)
    assert result.emit_object().startswith(b'\x7fELF')


def test_owned_phantom_data_relaxed_sized_header():
    result = compile_source("use core::marker::PhantomData; fn marker<T:?Sized>()->PhantomData<T>{PhantomData} pub fn f()->i32{42}")
    assert result.emit_object().startswith(b'\x7fELF')


def test_owned_phantom_data_local_shadowing():
    result = compile_source("""
      mod core {pub mod marker {pub struct PhantomData<T>{pub value:T}}}
      use core::marker::PhantomData;
      pub fn f()->i32{let p=PhantomData::<i32>{value:42};p.value}
    """)
    assert "ret i32" in result.ir_text


@pytest.mark.parametrize("source,diagnostic", [
    ("use core::marker::PhantomData; fn f(){let x=PhantomData;}", "cannot infer PhantomData"),
    ("use core::marker::PhantomData; fn f()->PhantomData<i32>{PhantomData::<u64>}", "type mismatch"),
    ("use core::marker::PhantomData; fn f()->PhantomData<i32,u64>{PhantomData}", "exactly one"),
    ("use core::marker::PhantomData; fn f()->PhantomData<i32>{PhantomData()}", "not a callable constructor"),
    ("use core::marker::PhantomData; fn f()->PhantomData<&'static i32>{PhantomData}", "drop-check and variance"),
    ("use core::marker::PhantomData; struct R<'a>{r:&'a i32} fn f<T>(){let p:PhantomData<R<'static>>=PhantomData;}", "drop-check and variance"),
    ("use core::marker::PhantomData; struct R<T>{r:PhantomData<R<T>>}", "recursive aggregate"),
    ("use core::marker::PhantomData; fn f(){let PhantomData=42;}", "patterns and shadowing"),
    ("use core::marker::Unpin;", "implicit library/prelude source dependency is unavailable"),
])
def test_owned_phantom_data_keeps_unowned_boundaries(source, diagnostic):
    with pytest.raises(RustError, match=diagnostic):
        compile_source(source)



def test_owned_phantom_data_copy_and_clone_derive():
    result = compile_source("""
      use core::marker::PhantomData;
      struct NonCopy { value: i64 }
      #[derive(Copy,Clone)] struct Wrapper { marker:PhantomData<NonCopy> }
      pub fn f()->i32{let original=Wrapper{marker:PhantomData};let a=original;let b=original.clone();42}
    """)
    assert result.emit_object().startswith(b'\x7fELF')


def test_owned_phantom_data_is_not_a_payload():
    with pytest.raises(RustError, match="PhantomData has no fields"):
        compile_source("use core::marker::PhantomData; fn f()->i32{let p=PhantomData::<i32>;p.0}")
    with pytest.raises(RustError):
        compile_source("use core::marker::PhantomData; impl PhantomData<i32>{fn fake(){}}")
    with pytest.raises(RustError):
        compile_source("use core::marker::PhantomData; pub extern \"C\" fn f()->PhantomData<i32>{PhantomData}")



def test_owned_phantom_data_edition_2015_and_arm64_object():
    source = "#![no_std] use core::marker::PhantomData; pub fn f()->PhantomData<(i32,u64)>{PhantomData}"
    assert compile_source(source, edition=2015).emit_object().startswith(b'\x7fELF')
    arm = compile_source(source, edition=2015, target_triple='aarch64-apple-darwin')
    assert arm.emit_object().startswith(b'\xcf\xfa\xed\xfe')


def test_owned_phantom_data_array_and_borrow_of_marker_value():
    result = compile_source("""
      use core::marker::PhantomData;
      pub fn f()->i32{let a=[PhantomData::<i32>;3];let p=a[0];let r=&p;let copied=*r;let c=copied.clone();42}
    """)
    assert result.emit_object().startswith(b'\x7fELF')



def test_owned_phantom_data_exact_size_alignment_and_distinct_identity():
    from pcc.backend.self_backend_parse import parse_ir_type
    result = compile_source("""
      use core::marker::PhantomData;
      struct NonCopy{x:u64}
      struct Tagged {marker:PhantomData<NonCopy>, tag:u8}
      fn one()->PhantomData<NonCopy>{PhantomData}
      fn two()->PhantomData<(u32,u64)>{PhantomData}
      fn tagged()->Tagged{Tagged{marker:PhantomData,tag:7u8}}
    """)
    for name, expected in [('one',(0,1)),('two',(0,1)),('tagged',(1,1))]:
        return_type = result.module.globals[result.symbols[name]].function_type.return_type
        layout = parse_ir_type(str(return_type))
        assert (layout.slot_size,layout.align) == expected
    with pytest.raises(RustError,match="type mismatch"):
        compile_source("use core::marker::PhantomData; fn f(p:PhantomData<u32>)->PhantomData<u64>{p}")



@pytest.mark.parametrize("source", [
    "fn f(a:i64)->Option<i64>{Some(a)} fn g()->i64{match f(42){Some(x)=>x,None=>0}}",
    "fn f()->Option<i64>{None} fn g()->i64{match f(){None=>42,Some(x)=>x}}",
    "fn f(a:i64)->Result<i64,u8>{Ok(a)} fn g()->i64{match f(42){Ok(x)=>x,Err(_)=>0}}",
    "fn f()->Result<i64,u8>{Err(7u8)} fn g()->i64{match f(){Ok(x)=>x,Err(_)=>42}}",
    "fn f()->Option<i64>{Option::Some(42)} fn g()->i64{match f(){Option::Some(x)=>x,Option::None=>0}}",
    "fn f()->Result<i64,u8>{Result::<i64,u8>::Ok(42)} fn g()->i64{match f(){Result::Ok(x)=>x,Result::Err(_)=>0}}",
    "fn f()->Option<i64>{Some::<i64>(42)} fn g()->i64{match f(){Some(x)=>x,None=>0}}",
    "fn f()->Option<i64>{None::<i64>} fn g()->i64{match f(){None=>42,Some(_)=>0}}",
    "#![no_std] use core::option::Option as O; use core::option::Option::{Some as S,None as N}; fn f()->O<i64>{S(42)} fn g()->i64{match f(){S(x)=>x,N=>0}}",
    "use std::result::Result as R; use std::result::Result::{Ok as Yes,Err as No}; fn f()->R<i64,u8>{Yes(42)} fn g()->i64{match f(){Yes(x)=>x,No(_)=>0}}",
    "fn f()->core::option::Option<i64>{core::option::Option::Some(42)} fn g()->i64{match f(){Some(x)=>x,None=>0}}",
    "use core::option as o; fn f()->o::Option<i64>{o::Option::Some(42)} fn g()->i64{match f(){Some(x)=>x,None=>0}}",
    "fn f(x:Option<Result<i64,u8>>)->i64{match x{Some(Ok(v))=>v,Some(Err(_))|None=>0}}",
    "fn f(x:Option<i64>)->i64{if let Some(v)=x{v}else{0}}",
    "fn f(x:Option<i64>)->i64{if let None=x{42}else{0}}",
    "use core::option::Option::None as Some; fn f()->i64{match Some::<i64>{Some=>42,_=>0}}",
    "fn f(mut x:Option<i64>)->i64{let mut total=0;while let Some(v)=x{total=total+v;x=None;}total}",
    "fn f()->Result<(),i32>{Ok(())} fn g()->i32{match f(){Ok(())=>42,Err(e)=>e}}",
    "fn f()->i32{match Some(42){Some(v)=>v,None=>0}}",
])
def test_owned_standard_enum_construction_and_pattern(source):
    result=compile_source(source)
    assert result.emit_object().startswith(b'\x7fELF')


def test_owned_standard_enum_copy_and_noncopy_moves():
    result=compile_source("""
      struct Data{x:i64}
      fn duplicate<T:Copy>(p:Option<T>)->(Option<T>,Option<T>){(p,p)}
      fn f()->i64{let x=Some(42i64);let a=x;let b=x;let c=duplicate(x);match b{Some(v)=>v,None=>0}}
      fn g()->Option<Data>{Some(Data{x:42})}
    """)
    assert result.emit_object().startswith(b'\x7fELF')
    with pytest.raises(RustError,match="moved"):
        compile_source("struct Data{x:i64} fn f(){let a=Some(Data{x:1});let b=a;let c=a;}")


def test_owned_standard_enum_aliases_share_core_not_std_identity():
    from pcc.frontends.rust.standard_enums import OPTION
    resolver = ModuleNamespaces(graph("use core::option::Option as A; use std::option::Option as B;"))
    token=resolver.crate.root.body.uses[0].token
    a=resolver.resolve("A","type",resolver.root,token)
    b=resolver.resolve("B","type",resolver.root,token)
    assert a is b and a.syntax.identity==OPTION.identity


def test_owned_standard_enum_local_names_win_separately():
    assert compile_source("""
      struct Option<T>{value:T}
      fn Some(x:i64)->i64{x+1}
      fn f()->i64{let x=Option::<i64>{value:Some(41)};x.value}
    """).emit_object().startswith(b'\x7fELF')
    assert compile_source("""
      mod shadow{pub fn Some(x:i64)->i64{x+1}}
      use shadow::Some;
      fn f()->i64{Some(41)}
    """).emit_object().startswith(b'\x7fELF')


@pytest.mark.parametrize("source,message", [
    ("fn f()->Option<i64>{Some(42u64)}","type mismatch"),
    ("fn f()->Result<i64,u8>{None}","type mismatch"),
    ("fn f()->Option<i64>{None()}","unit enum variant"),
    ("fn f()->Option<i64>{Some()}","argument count"),
    ("fn f(){let p=None;}","cannot infer"),
    ("fn f(x:Option<i64>)->i64{match x{Some(v)=>v}}","non-exhaustive"),
    ("fn f(x:i64)->i64{match x{Some(v)=>v,_=>0}}","does not match the scrutinee"),
    ("fn f(x:i64)->i64{match x{None=>0,_=>1}}","does not match the scrutinee"),
    ("fn f(x:Option<i64>){let None=x;}","refutable"),
    ("fn f(x:Option<i64>){let mut None=x;}","refutable"),
    ("fn f(x:Option<&mut i64>){}","single shared success region"),
    ("fn f<T:?Sized>(x:Option<T>){}","Sized"),
    ("struct Option<T>{x:T} fn f()->Option<i64>{Some(42)}","type mismatch"),
    ("fn f()->i32{None::<i32> as i32}","enum with payload fields"),
    ("#![no_implicit_prelude] fn f()->Option<i64>{None}","unsupported semantic crate attribute"),
    ("#![no_std] use std::option::Option;","unknown"),
    ("use core::option::IntoIter;","unsupported owned core enum module member"),
    ("impl<T> Option<T>{fn fake(){}}","local nominal"),
])
def test_owned_standard_enum_fail_closed(source,message):
    with pytest.raises(RustError,match=message):
        compile_source(source)


def test_owned_standard_enum_edition_and_private_layout():
    for edition in (2015,2018,2021,2024):
        result=compile_source("fn f()->Option<i64>{Some(42)}",edition=edition)
        assert result.emit_object().startswith(b'\x7fELF')
    arm=compile_source("#![no_std] use core::result::Result; fn f()->Result<i64,u8>{Ok(42)}",
                       edition=2015,target_triple="aarch64-apple-darwin")
    assert arm.emit_object().startswith(b'\xcf\xfa\xed\xfe')
    # Internal typed tag/payload storage; do not claim rustc niche or foreign ABI.
    assert "store i64 0" in arm.ir_text



def test_owned_standard_enum_conditional_clone_and_nested_phantom():
    result=compile_source("""
      use core::marker::PhantomData;
      #[derive(Clone)] struct Data{x:i64}
      #[derive(Copy,Clone)] struct Wrapper{marker:Option<PhantomData<Data>>}
      fn f()->i64{let a=Some(Data{x:42});let b=a.clone();match b{Some(v)=>v.x,None=>0}}
      fn g()->Wrapper{let a=Wrapper{marker:Some(PhantomData)};let b=a;a}
    """)
    assert result.emit_object().startswith(b'\x7fELF')



def test_owned_standard_enum_exact_canonical_variant_tags():
    def emitted(source, tag):
        ir=compile_source(source).ir_text
        assert ("store i64 "+str(tag)+", ptr") in ir
    emitted("fn f()->Option<i64>{None}",0)
    emitted("fn f()->Option<i64>{Some(42)}",1)
    emitted("fn f()->Result<i64,u8>{Ok(42)}",0)
    emitted("fn f()->Result<i64,u8>{Err(7u8)}",1)



@pytest.mark.parametrize("source", [
    "fn get(x:&i64)->Option<&i64>{Some(x)} fn f()->i64{let x=42;match get(&x){Some(r)=>*r,None=>0}}",
    "fn f<'a>(x:&'a i64)->Result<Option<&'a i64>,u8>{Ok(Some(x))}",
    "fn f<'a>(x:&'a i64)->Option<&'a i64>{let y=Some(x);y}",
    "fn pick<'a>(x:&'a i64,y:&'a i64,c:bool)->Option<&'a i64>{if c{Some(x)}else{Some(y)}}",
    "fn f(x:&i64)->Option<&i64>{Some(x).clone()}",
    "fn f(x:&i64)->Option<&i64>{let y=Some(x);Some(y?)}",
    "fn f(x:&i64)->Result<Option<&i64>,u8>{let y=Ok::<Option<&i64>,u8>(Some(x));Ok(y?)}",
    "fn g(x:&i64)->Result<Option<&i64>,u8>{Ok(Some(x))} fn f(x:&i64)->Result<i64,u8>{match g(x)?{Some(r)=>Ok(*r),None=>Ok(0)}}",
    "fn step()->Result<(),u8>{Ok(())} fn f(x:&i64)->Result<Option<&i64>,u8>{step()?;Ok(Some(x))}",
    "fn f(x:&i64)->Option<&i64>{None}",
    "fn f()->Option<&'static i64>{None}",
    "fn f<'a>(x:&'a i64)->Option<&'a i64>{Some(x)} fn g<'b>(x:&'b i64)->Option<&'b i64>{Some(x)}",
    "fn f()->i64{let mut x=1;let r=Some(&x);let _=r;x=42;x}",
    "fn f(x:Option<&i64>)->i64{match x{Some(r)=>*r,None=>0}}",
    "fn f(x:Result<Option<&i64>,u8>)->i64{match x{Ok(Some(r))=>*r,_=>0}}",
    "fn f<'a>(x:Option<&'a i64>)->Option<&'a i64>{match x{Some(r)=>Some(r),None=>None}}",
    "fn g(x:Option<&i64>)->Option<&i64>{x} fn f(x:&i64)->Option<&i64>{g(Some(x))}",
    "fn f(x:&str)->Option<&str>{Some(x)}",
    "fn f()->Option<i64>{let mut x=1;let r=Some(&x)?;let y=*r;x=2;Some(y)}",
    "fn f(x:&i64)->Option<&i64>{let mut y=None;y=Some(x);y}",
])
def test_owned_borrowed_sum_single_shared_success_region(source):
    result=compile_source(source)
    assert result.emit_object().startswith(b'\x7fELF')


@pytest.mark.parametrize("source,message", [
    ("fn bad()->Option<&'static i64>{let x=1;Some(&x)}","cannot return a reference"),
    ("fn bad<'a>(x:&'a i64)->Option<&'a i64>{let y=2;Some(&y).clone()}","cannot return a reference"),
    ("fn bad<'a,'b>(x:&'a i64,y:&'b i64)->Option<&'a i64>{Some(y)}","lifetime"),
    ("fn bad(x:&i64,y:&i64)->Option<&i64>{Some(x)}","missing lifetime specifier"),
    ("fn bad(){let mut x=1;let o=Some(&x);x=2;match o{Some(r)=>*r,_=>0};}","borrow"),
    ("fn bad()->Option<&'static i64>{let x=1;let r=Some(&x)?;Some(r)}","cannot return a reference"),
    ("fn f(x:Result<i64,&i64>){}","single shared success region"),
    ("fn f(x:Option<&mut i64>){}","single shared success region"),
    ("fn f(x:Result<&i64,&i64>){}","single shared success region"),
    ("struct W<'a>{x:&'a i64} fn f(x:Option<&W>){}","single shared success region"),
    ("struct W<'a>{x:Option<&'a i64>}","single shared success region"),
    ("fn f(x:&i64){let a=[Some(x)];}","single shared success region"),
    ("fn f(x:&i64){let a=(Some(x),42); }","aggregate reference storage"),
    ("fn f(x:Option<(i64,&i64)>){}","single shared success region"),
    ("fn f(x:&Option<&i64>){}","single shared success region"),
    ("fn bad(x:&i64)->Option<&'missing i64>{Some(x)}","undeclared lifetime"),
    ("fn bad(x:Option<&i64>)->Option<&i64>{let y:Option<&'static i64>=x;y}","explicit borrowed enum payload lifetimes"),
    ("fn bad<'a>(x:&'a i64){let y=Some::<&'a i64>(x);}","explicit borrowed enum payload lifetimes"),
    ("fn bad<'a>(x:Option<&'a i64>)->i64{match x{Option::<&'a i64>::Some(r)=>*r,_=>0}}","explicit borrowed enum payload lifetimes"),
    ("fn bad(x:&i64)->Option<&'static i64>{Some(x)}","lifetime"),
    ("fn get(x:&i64)->Option<&i64>{Some(x)} fn bad()->Option<&'static i64>{let x=1;get(&x)}","cannot return a reference"),
    ("fn bad()->Option<&'static i64>{let x=1;let a=Some(&x);match a{Some(r)=>Some(r),None=>None}}","cannot return a reference"),
    ("fn bad()->Option<i64>{let mut x=1;let r=Some(&x)?;x=2;Some(*r)}","borrow"),
    ("fn bad(){let mut x=1;let o=Some(&x).clone();x=2;match o{Some(r)=>*r,_=>0};}","borrow"),
])
def test_owned_borrowed_sum_keeps_escape_and_multiple_slot_gates(source,message):
    with pytest.raises(RustError,match=message):
        compile_source(source)


def test_owned_borrowed_sum_associated_projection_default():
    source="""
      trait It {
        type Item: ?Sized;
        type Error;
        fn advance(&mut self)->Result<(),Self::Error>;
        fn get(&self)->Option<&Self::Item>;
        fn next(&mut self)->Result<Option<&Self::Item>,Self::Error>{
          self.advance()?;
          Ok((*self).get())
        }
      }
      struct Counter{value:i64}
      impl It for Counter {
        type Item=i64;
        type Error=u8;
        fn advance(&mut self)->Result<(),Self::Error>{self.value+=1;Ok(())}
        fn get(&self)->Option<&Self::Item>{Some(&self.value)}
      }
      fn f()->i64{let mut c=Counter{value:41};match c.next(){Ok(Some(r))=>*r,_=>0}}
    """
    result=compile_source(source)
    assert result.emit_object().startswith(b'\x7fELF')
    arm=compile_source(source,target_triple='aarch64-apple-darwin')
    assert arm.emit_object().startswith(b'\xcf\xfa\xed\xfe')


@pytest.mark.parametrize("source", [
    "struct S;fn f()->S{S}",
    "struct S;fn f()->S{S{}}",
    "struct S;fn f(x:S)->S{x}",
    "struct S;impl S{fn value(&self)->i64{42}}fn f()->i64{let s=S;s.value()}",
    "struct StdEnvGetter;trait EnvGetter{fn get(&self)->i64;}impl EnvGetter for StdEnvGetter{fn get(&self)->i64{42}}fn f()->i64{let s=StdEnvGetter;s.get()}",
    "mod foo{pub struct S;}use foo::S as X;fn f()->X{X}",
    "mod foo{pub struct S;}fn f()->foo::S{foo::S}",
    "mod foo{pub struct S;}fn f()->i64{let S=42;S}",
    "struct None;fn f()->None{None}",
    "#[derive(Clone,Copy)]struct S;fn f()->S{let s=S;let t=s;s.clone()}",
    "struct S;struct Wrap{val:S,other:i64}fn f()->i64{let w=Wrap{val:S,other:42};w.other}",
    "struct S;fn take(x:S)->i64{42}fn f()->i64{take(S)}",
])
def test_owned_unit_struct_values(source):
    result = compile_source(source)
    assert result.emit_object().startswith(b'\x7fELF')


@pytest.mark.parametrize("source,message", [
    ("struct S;fn f()->S{S()}", "expected function, tuple struct"),
    ("struct S;fn f()->S{()}", "type mismatch"),
    ("struct S;struct T;fn f()->T{S}", "type mismatch"),
    ("struct S;fn f(){let s=S;let t=s;let u=s;}", "use of moved"),
    ("struct S;fn f(){let S=S;}", "unit-struct patterns"),
    ("struct S<T>;fn f(){}", "unused generic parameter"),
    ("struct S<'a>;fn f(){}", "lifetime parameter"),
    ("mod foo{struct S;}fn f(){let s=foo::S;}", "private item"),
    ("struct S{} fn f(){}", "zero-field structs"),
    ("struct S();fn f(){}", "zero-field structs"),
    ("struct S;fn f()->S{S{x:1}}", "unknown struct field"),
    ("struct S;fn S(){}", "multiple times in the value namespace"),
    ("struct S;const S:i64=1;fn f(){}", "multiple times in the value namespace"),
    ('struct S;extern "C" {fn f(x:S);}', "aggregate ABI"),
])
def test_owned_unit_struct_nominality_and_admission(source,message):
    with pytest.raises(RustError, match=message):
        compile_source(source)


def test_owned_unit_struct_arm64_and_reference_abi():
    source = "struct S;trait T{fn f(&self)->i64;}impl T for S{fn f(&self)->i64{42}}fn f()->i64{let s=S;s.f()}"
    result = compile_source(source,target_triple='aarch64-apple-darwin')
    assert "{}" in result.ir_text.replace(" ", "")
    assert result.emit_object().startswith(b'\xcf\xfa\xed\xfe')



@pytest.mark.parametrize("attributes,expected", [
    ("#[allow(clippy::disallowed_methods)]", (("allow", ("clippy::disallowed_methods",)),)),
    ("#[deny(clippy::foo)] #[forbid(rustdoc::bar)] #[warn(miri::foo,rustfmt::bar)]",
     (("deny", ("clippy::foo",)), ("forbid", ("rustdoc::bar",)), ("warn", ("miri::foo","rustfmt::bar")))),
    ("#[inline] #[allow(clippy::x)] /// doc\n #[allow(rustdoc::x)]",
     (("allow", ("clippy::x",)), ("allow", ("rustdoc::x",)))),
])
def test_owned_trait_impl_tool_lints_preserve_metadata(attributes,expected):
    template = "struct S;trait T{fn f(&self)->i64;}impl T for S{ATTR fn f(&self)->i64{42}}fn f()->i64{let s=S;s.f()}"
    source = template.replace("ATTR",attributes)
    result = compile_source(source)
    baseline = compile_source(template.replace("ATTR",""))
    assert result.ir_text == baseline.ir_text
    assert result.emit_object() == baseline.emit_object()
    assert len(result.function_tool_lint_attributes) == 1
    declaration, lints = result.function_tool_lint_attributes[0]
    assert declaration == "<S as T>::f"
    assert tuple((lint.level,tuple(item.name for item in lint.lints)) for lint in lints) == expected
    for lint in lints:
        start,end = lint.source_span
        assert source[start:end].startswith("#["+lint.level+"(")
        assert source[end-1] == "]"
        for item in lint.lints:
            start,end = item.source_span
            assert source[start:end] == item.name
    assert not baseline.function_tool_lint_attributes


@pytest.mark.parametrize("attributes,message", [
    ("#[allow(dead_code)]", "only tool::lint words"),
    ("#[allow(clippy::a,missing_docs)]", "only tool::lint words"),
    ("#[allow(unknown::a)]", "unknown tool name"),
    ('#[allow(clippy::x="yes")]', "only tool::lint words"),
    ("#[allow(clippy::x::y)]", "only tool::lint words"),
    ("#[allow()]", "requires at least one scoped lint"),
    ("#[custom(clippy::x)]", "trait associated constants are not implemented"),
    ('#[allow(clippy::x,reason="a")]', "only tool::lint words"),
    ("#[allow(clippy::x(unknown))]", "only tool::lint words"),
])
def test_owned_trait_impl_tool_lints_do_not_admit_unowned_metadata(attributes,message):
    source = "struct S;trait T{fn f(&self)->i64;}impl T for S{ATTR fn f(&self)->i64{42}}".replace("ATTR",attributes)
    with pytest.raises(RustError,match=message):
        compile_source(source)


@pytest.mark.parametrize("source", [
    "struct S;trait T{type Item;}impl T for S{#[allow(clippy::a)]type Item=i64;}",
    "struct S;trait T{const N:usize;}impl T for S{#[allow(clippy::a)]const N:usize=42;}",
])
def test_owned_trait_impl_tool_lints_keep_associated_item_gates(source):
    with pytest.raises(RustError,match="require a trait implementation method"):
        compile_source(source)


DYN_PREFIX = "struct A{v:i64} trait T{fn get(&self)->i64;} impl T for A{fn get(&self)->i64{self.v}} "


def test_owned_dyn_trait_two_distinct_vtables_and_indirect_call():
    source = (
        "struct A{v:i64} struct B; trait T{fn step(&self,x:i64)->i64;} "
        "impl T for A{fn step(&self,x:i64)->i64{self.v+x}} "
        "impl T for B{fn step(&self,x:i64)->i64{x+2}} "
        "fn apply(t:&dyn T,x:i64)->i64{t.step(x)} "
        "fn entry()->i64{let a=A{v:40};let b=B;apply(&a,1)+apply(&b,0)}")
    for target, magic in [('x86_64-unknown-linux-gnu',b'\x7fELF'),
                          ('aarch64-apple-darwin',b'\xcf\xfa\xed\xfe')]:
        result = compile_source(source,target_triple=target)
        ir = result.ir_text
        assert '@__pcc_rust_dyn_table_0 = private constant { ptr } { ptr @__pcc_rust_dyn_thunk_0_0 }' in ir
        assert '@__pcc_rust_dyn_table_1 = private constant { ptr } { ptr @__pcc_rust_dyn_thunk_1_0 }' in ir
        assert 'call i64 (ptr, i64) %' in ir  # real indirect dispatch, no tag switch
        assert 'call i64 ({ ptr, ptr }, i64) @__pcc_rust_apply' in ir
        assert result.emit_object().startswith(magic)


@pytest.mark.parametrize("source", [
    DYN_PREFIX+"fn f()->i64{let a=A{v:42};let t:&dyn T=&a;let u=t;u.get()+t.get()}",
    DYN_PREFIX+"fn pass<'a>(x:&'a dyn T)->&'a dyn T{x}fn f()->i64{let a=A{v:42};pass(&a).get()}",
    DYN_PREFIX+"fn f()->i64{let mut a=A{v:1};let t:&dyn T=&a;let x=t.get();a.v=41;x+a.v}",
    "struct A;trait T{fn get(&self,name:&'static str)->Option<i64>;}impl T for A{fn get(&self,name:&'static str)->Option<i64>{Some(42)}}fn f()->Option<i64>{let a=A;let x:&dyn T=&a;x.get(\"v\")}",
    "struct A;trait T{fn first(&self)->i64;fn second(&self,x:i64)->bool;}impl T for A{fn first(&self)->i64{42}fn second(&self,x:i64)->bool{x==42}}fn f()->bool{let a=A;let d:&dyn T=&a;d.second(d.first())}",
    "struct A;trait T{fn get(&self)->i64;fn step(&self)->i64{self.get()+1}}impl T for A{fn get(&self)->i64{41}}fn f()->i64{let a=A;let t:&dyn T=&a;t.step()}",
    "struct A;trait T{fn run(&self,x:());}impl T for A{fn run(&self,x:()) {}}fn f(){let a=A;let x:&dyn T=&a;x.run(())}",
    "mod m{pub struct A;pub trait T{fn get(&self)->i64;}impl T for A{fn get(&self)->i64{42}}}use m::T as X;fn f()->i64{let a=m::A;let d:&dyn X=&a;d.get()}",
])
def test_owned_dyn_trait_shared_reference_and_method_abi(source):
    assert compile_source(source).emit_object().startswith(b'\x7fELF')


@pytest.mark.parametrize("source,message", [
    (DYN_PREFIX+"fn f(x:dyn T){}", "by-value unsized storage"),
    (DYN_PREFIX+"fn f(x:&mut dyn T){}", "only standalone shared"),
    (DYN_PREFIX+"fn f(x:&dyn Unknown){}", "declared local principal"),
    (DYN_PREFIX+"fn f(x:&dyn T+'static){}", "additional bounds"),
    (DYN_PREFIX+"fn f()->&'static dyn T{let a=A{v:1};let t:&dyn T=&a;t}", "cannot return a reference"),
    (DYN_PREFIX+"fn f()->i64{let mut a=A{v:1};let t:&dyn T=&a;a.v=2;t.get()}", "because it is borrowed"),
    (DYN_PREFIX+"fn f()->i64{let a=A{v:1};let t:&dyn T=&a;let b=a;t.get()}", "because it is borrowed"),
    (DYN_PREFIX+"fn f(x:&dyn T){let v=*x;}", "explicit dereference"),
    (DYN_PREFIX+"struct B;fn f(){let b=B;let t:&dyn T=&b;}", "unsatisfied local trait bound"),
    (DYN_PREFIX+"struct W<'a>{p:&'a dyn T}", "only standalone shared"),
    (DYN_PREFIX+'extern "C" {fn f(x:&dyn T);}', "foreign shared references"),
    ("trait T{fn f(&self)->Self;}fn f(x:&dyn T){}", "cannot contain Self"),
    ("trait T{fn f(self)->i64;}fn f(x:&dyn T){}", "nongeneric shared self"),
    ("trait T{fn f<X>(&self,x:X)->X;}fn f(x:&dyn T){}", "nongeneric shared self"),
    ("trait A{fn f(&self)->i64;}trait T:A{fn g(&self)->i64;}fn f(x:&dyn T){}", "no associated items or supertraits"),
    ("trait T{type A;fn f(&self)->i64;}fn f(x:&dyn T){}", "no associated items or supertraits"),
    ("trait T{const N:usize;fn f(&self)->i64;}fn f(x:&dyn T){}", "no associated items or supertraits"),
    ("struct str{x:i64}trait T{fn f(&self,x:&'static str)->i64;}", "explicit trait method reference lifetimes"),
    ("trait T{fn f(&self)->i64;}trait U{fn f(&self,t:&dyn T)->i64;}", "trait objects in trait method signatures"),
])
def test_owned_dyn_trait_keeps_object_safety_and_loan_gates(source,message):
    with pytest.raises(RustError,match=message):
        compile_source(source)



@pytest.mark.parametrize("source", [
    "struct S;fn f()->&'static S{&S}",
    "struct S;fn f()->&'static S{&(S{})}",
    "struct S;impl S{fn get(&self)->i64{42}}fn f()->i64{(&S).get()}",
    "struct S;trait T{fn get(&self)->i64;}impl T for S{fn get(&self)->i64{42}}fn f()->&'static dyn T{let t:&dyn T=&S;t}",
])
def test_owned_unit_promotion_static_reference(source):
    result = compile_source(source)
    assert '@__pcc_rust_promoted_unit_0 = private constant i8 0' in result.ir_text
    assert result.emit_object().startswith(b'\x7fELF')


def test_owned_unit_promotion_distinct_sites_real_readonly_addresses():
    from pcc.backend.elf_x86_64 import parse_relocatable
    source = "struct S;fn f()->&'static S{&S}fn g()->&'static S{&S}"
    result = compile_source(source)
    image = parse_relocatable(result.emit_object())
    sites = [(index,symbol) for index,symbol in enumerate(image.symbols)
             if '__pcc_rust_promoted_unit_' in symbol.name]
    assert len(sites) == 2
    # Site-local real readonly storage, not null, stack, or fake reference bits.
    assert len({(sym.section_index,sym.value) for _,sym in sites}) == 2
    for _,sym in sites:
        assert sym.binding == 0 and sym.size == 1 and sym.section_index > 0
        section = image.sections[sym.section_index-1]
        assert section.name == '.rodata' and not section.flags & 1
        assert sym.value < len(section.data)
    references = {rel.symbol_index for section in image.sections for rel in section.relocations}
    assert all(index in references for index,_ in sites)


def test_owned_unit_promotion_real_envgetter_dyn_input_link():
    from pcc.driver.cli_rust_program import link_rust_program
    source = (
        "struct StdEnvGetter;trait EnvGetter{fn get(&self,name:&'static str)->i64;}"
        "impl EnvGetter for StdEnvGetter{fn get(&self,name:&'static str)->i64{42}}"
        "fn lookup(x:&dyn EnvGetter)->i64{x.get(\"PATH\")}"
        "fn main(){let answer=lookup(&StdEnvGetter);println!(\"{answer}\");}")
    x64 = compile_source(source)
    assert '@__pcc_rust_promoted_unit_0 = private constant i8 0' in x64.ir_text
    assert 'call i64 (ptr, { ptr, i64 }) %' in x64.ir_text
    assert link_rust_program(x64, 'x86_64-unknown-linux-gnu').startswith(b'\x7fELF')
    arm = compile_source(source,target_triple='arm64-apple-darwin')
    assert arm.emit_object().startswith(b'\xcf\xfa\xed\xfe')


@pytest.mark.parametrize("source,message", [
    ("struct S;fn f()->&'static S{let s=S;&s}", "cannot return a reference"),
    ("struct S;fn f()->&'static mut S{&mut S}", "borrowing of temporaries"),
    ("struct S;fn make()->S{S}fn f()->&'static S{&make()}", "borrowing of temporaries"),
    ("struct S{x:i64}fn f()->&'static S{&S{x:1}}", "borrowing of temporaries"),
    ("struct S;fn f()->&S{&S}", "missing lifetime specifier"),
    ("struct S;fn f(){let r=&S;let m=&mut *r;}", "cannot borrow an immutable place"),
])
def test_owned_unit_promotion_does_not_extend_local_or_mutable_temporaries(source,message):
    with pytest.raises(RustError,match=message):
        compile_source(source)


@pytest.mark.parametrize("source", [
    "struct S;fn id(x:&'static S)->&'static S{x}fn f()->&'static S{id(&S)}",
    "fn id(x:&'static i64)->&'static i64{x}fn f(x:&'static i64)->&'static i64{id(x)}",
    "struct S;fn id(x:&'static S)->&'static S{x}fn get()->&'static S{&S}fn f()->&'static S{id(get())}",
    "struct S;fn id(x:Option<&'static S>)->Option<&'static S>{x}fn f()->Option<&'static S>{id(Some(&S))}",
    "fn id(x:Option<&'static i64>)->Option<&'static i64>{x}fn f()->Option<&'static i64>{id(None)}",
    "struct S;trait T{fn get(&self)->i64;}impl T for S{fn get(&self)->i64{42}}fn id(x:&'static dyn T)->&'static dyn T{x}fn f()->&'static dyn T{id(&S)}",
])
def test_owned_static_argument_accepts_proven_static_origins(source):
    assert compile_source(source).emit_object().startswith(b'\x7fELF')


@pytest.mark.parametrize("source,message", [
    ("fn id(x:&'static i64)->&'static i64{x}fn bad()->&'static i64{let x=42;id(&x)}", "static call argument"),
    ("fn id(x:&'static i64)->&'static i64{x}fn bad()->i64{let x=42;*id(&x)}", "static call argument"),
    ("fn id(x:&'static i64)->&'static i64{x}fn bad<'a>(x:&'a i64)->&'static i64{id(x)}", "lifetime may not live long enough"),
    ("fn id(x:&'static i64)->&'static i64{x}fn bad()->&'static i64{let x=42;let p=&x;id(p)}", "static call argument"),
    ("fn id(x:Option<&'static i64>)->Option<&'static i64>{x}fn bad()->Option<&'static i64>{let x=42;id(Some(&x))}", "static call argument"),
    ("fn id(x:&'static i64)->&'static i64{x}fn bad(x:&'static mut i64){let p=id(&*x);*x=42;*p;}", "static call argument"),
    ("fn take(x:&'static mut i64){}fn bad(x:&'static mut i64){take(x);*x=42;}", "static call argument"),
])
def test_owned_static_argument_rejects_temporary_or_tracked_loans(source,message):
    with pytest.raises(RustError,match=message):
        compile_source(source)


@pytest.mark.parametrize("source", [
    "fn f(x:&'static i64)->i64{let y:&'static i64=x;*y}",
    "struct S;fn f()->&'static S{let r:&'static S=&S;r}",
    "struct S;fn f()->&'static S{let mut r:&'static S=&S;r=&S;r}",
    "struct S;fn f(x:&'static S){let _:&'static S=x;}",
    "struct S;fn f(){let _:&'static S=&S;}",
    "struct S;fn f(mut x:&'static S){x=&S;}",
    "struct S;fn f(){let x=S;let mut r=&S;r=&x;}",
    "struct S;struct W<'a>{r:&'a S}fn f()->W<'static>{let w:W<'static>=W{r:&S};w}",
])
def test_owned_static_annotation_accepts_proven_or_inferred_origins(source):
    assert compile_source(source).emit_object().startswith(b'\x7fELF')


@pytest.mark.parametrize("source,message", [
    ("fn bad<'a>(x:&'a mut i64){let y:&'static mut i64=x;*y=42;}", "static local annotation|lifetime may not live long enough"),
    ("fn bad(){let x=1;let r:&'static i64=&x;}", "static local annotation"),
    ("fn bad(){let x=1;let _:&'static i64=&x;}", "static local annotation"),
    ("fn bad(){let x=1;let p=&x;let _:&'static i64=p;}", "static local annotation"),
    ("fn bad(){let x=1;let &y:&'static i64=&x;}", "static local annotation"),
    ("struct S;fn bad(){let x=S;let mut r:&'static S=&S;r=&x;}", "static local assignment"),
    ("struct S;fn bad(mut r:&'static S){let x=S;r=&x;}", "static parameter assignment"),
    ("fn bad<'a>(x:&'a i64){let y:&'static i64=x;}", "lifetime may not live long enough"),
    ("struct S;struct W<'a>{r:&'a S}fn bad(){let x=S;let mut w:W<'static>=W{r:&S};w.r=&x;}", "static local assignment"),
    ("struct S;struct W<'a>{r:&'a S}fn bad(w:&mut W<'static>){let s=S;w.r=&s;}", "static reference slot assignment"),
])
def test_owned_static_annotation_rejects_shorter_or_reassigned_loans(source,message):
    with pytest.raises(RustError,match=message):
        compile_source(source)
