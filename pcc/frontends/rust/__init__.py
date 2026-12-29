"""Experimental Rust scalar/aggregate frontend; not a safe primary compiler.

No complete borrow checker is implemented. An actual explicit external check
mints a source-bound token enabling reference address/read-write lowering without
the legacy partial loan/move admission pass. The owned compiler never invokes
rustc or consumes MIR; the separately named transition adapter invokes rustc.
"""
from __future__ import annotations

from dataclasses import dataclass, replace

from .certification import ExternalRustcCheck
from .editions import require_edition
from .external_check import (
    CheckedRustSource, ExternalRustcLints, RustcToolchain, RustExternalCheckError,
    check_rust_source, compile_rust_checked,
)
from .builtin_macros import CompileEnvironment
from .configuration import CfgOptions, OwnedRustConfiguration, TargetPlatformFacts
from .moves import MoveChecker
from .semantics import Checker
from .source_dependencies import RustSourceDependency
from .syntax import Parser, RustError
from .targets import DEFAULT_TARGET, LINUX_LAYOUT, resolve_target


@dataclass(frozen=True)
class RustCompilation:
    module: object
    symbols: dict[str, str]
    experimental: bool = True
    borrow_checked_by_pcc: bool = False
    overflow_checks: bool = False
    externally_checked: bool = False
    target_triple: str = DEFAULT_TARGET
    data_layout: str = LINUX_LAYOUT
    standard_marker_contract: object = None
    edition: int = 2021
    external_rustc_lints: ExternalRustcLints | None = None
    crate_cfg_attributes: tuple = ()
    conditional_items: tuple = ()
    # Advisory source metadata only; owned codegen currently applies no hint.
    function_inline_hints: tuple = ()
    # Per-module syntax, not a warning stream and not a checked-source token.
    module_lint_attributes: tuple = ()
    # Present for compile_rust_crate. Each explicit dependency owns its own IR
    # and object; emit_object() always emits this crate, not a concatenation.
    source_crate_id: object = None
    source_dependencies: tuple = ()
    # Trait implementation method tool lints; not a lint execution receipt.
    function_tool_lint_attributes: tuple = ()

    @property
    def ir_text(self) -> str:
        return str(self.module)

    def emit_object(self) -> bytes:
        """Emit a real owned ELF or arm64 Mach-O object, not a header rewrite.

        Cross-emission does not execute or link a program on the target machine.
        Manually retargeting the mutable IR module is rejected: select the target
        at compile_rust's public entry so layout and emitter share one contract.
        """
        target = resolve_target(self.target_triple)
        if (self.module.triple != target.triple
                or self.module.data_layout != target.data_layout
                or self.data_layout != target.data_layout):
            raise RustError("Rust module target/layout changed after compilation; recompile with target_triple")
        from pcc.backend.owned_object_emit import emit_owned_object

        return emit_owned_object(self.ir_text, target.triple)


def compile_rust(source: str, *, experimental_rustc_checked: bool = False,
                 overflow_checks: bool = False,
                 rustc_check: CheckedRustSource | None = None,
                 module_name: str = "rust",
                 target_triple: str = DEFAULT_TARGET,
                 edition: int = 2021,
                 cfg: CfgOptions | TargetPlatformFacts | None = None,
                 env: CompileEnvironment | dict | None = None) -> RustCompilation:
    """Lower a rustc-checked, nonheap scalar/aggregate crate into PCC's public IR.

    `cfg` is an explicit owned cfg configuration (rustc's --cfg/--test/-C
    debug-assertions/-C panic) evaluated against PCC's record of the target's
    built-in cfg. TargetPlatformFacts admits arch/OS/byte-order values and,
    when explicitly provided, the feature set of a single package unit. An
    unprovided package feature set or other cfg option is never assumed absent.
    Without cfg, configuration still needs an actual CheckedRustSource command.
    `env` is the explicit compile-time environment env!/option_env! read
    (a CompileEnvironment or a str->str mapping); the host environment is
    never consulted.

    Input is admitted by PCC's owned checks alone (types, mutability, moves
    through branches, loops, while let, if let and array for, shared and
    mutable loans with non-lexical liveness, implicit and two-phase reborrows
    for references in bodies, parameters and `&self`/`&mut self` receivers,
    match-guard borrows, exhaustiveness and the arithmetic_overflow lint);
    `experimental_rustc_checked` is accepted for compatibility and has no
    effect. Explicit lifetimes and receiver types, reference returns,
    references in aggregates and the other features listed in README
    "Replacing the rustc admission gate" still need an actual CheckedRustSource
    during that transition. The rustc_check path
    accepts only an adapter-minted CheckedRustSource after the explicit external
    check_rust_source phase. Ordinary provenance records do not authorize this
    path. This owned phase invokes no rustc process and never consumes MIR.
    Edition is an explicit source/options identity (default 2021 for existing
    callers), not proof of complete edition semantics or project dependencies.
    Arithmetic uses Rust's overflow-checks-off wrapping semantics;
    foldable literal/operator overflow is rejected; panic-capable division fails
    closed. This does not claim rustc lint or variable-state constprop parity.
    """
    edition = require_edition(edition)
    if rustc_check is not None and type(rustc_check) is not CheckedRustSource:
        raise RustError("a caller-constructed external record is not proof of checking; use check_rust_source or compile_rust_checked")
    if type(experimental_rustc_checked) is not bool:
        raise RustError("experimental_rustc_checked is a legacy boolean and has no effect")
    if overflow_checks is not False:
        raise RustError("Rust overflow checks require owned panic support, which is not implemented; only overflow_checks=False is supported")
    if type(module_name) is not str:
        raise RustError("invalid Rust module_name: expected a string label")
    target = resolve_target(target_triple)
    if rustc_check is not None:
        rustc_check.validate(source, target_triple=target.triple,
                             overflow_checks=overflow_checks, edition=edition)
    configuration = None
    if cfg is not None:
        if type(cfg) not in (CfgOptions, TargetPlatformFacts):
            raise RustError('compile_rust cfg must be CfgOptions or TargetPlatformFacts')
        configuration = OwnedRustConfiguration(target.triple, edition, cfg)
    environment = env
    if env is not None and type(env) is not CompileEnvironment:
        environment = CompileEnvironment.of(env)
    parser = Parser(source, edition=edition, rustc_check=rustc_check, configuration=configuration,
                    environment=environment)
    functions = parser.parse()
    resolution = None
    records, enums, consts = parser.records, parser.enums, parser.consts + parser.statics
    implementations, traits = parser.implementations, parser.traits
    if parser.modules or parser.crate_aliases or parser.uses or _module_relative_paths(parser.tokens):
        from .module_resolution import ModuleResolution, inline_crate
        resolution = ModuleResolution(inline_crate(parser, functions))
        functions, records, enums = resolution.functions, resolution.records, resolution.enums
        consts = resolution.consts + resolution.statics
        implementations, traits = resolution.implementations, resolution.traits
    from .missing_docs import check_missing_docs, scoped_module_lints
    if rustc_check is None and (parser.crate_lint_attributes or
                                resolution is not None and scoped_module_lints(resolution.crate)):
        from .module_resolution import inline_crate
        check_missing_docs(resolution.crate if resolution is not None else inline_crate(parser, functions),
                           parser.crate_lint_attributes)
    parsed = _ParsedCrate(functions, records, enums, consts, implementations, traits,
                          resolution, parser.crate_policy, tuple(parser.macro_expansions),
                          parser.crate_lint_attributes, parser.crate_cfg_attributes, parser.conditional_items)
    return _check_and_lower(parsed, rustc_check=rustc_check, source=source, target=target,
                            overflow_checks=overflow_checks, module_name=module_name, edition=edition)


def _module_relative_paths(tokens):
    """Whether the (expanded) source writes a `crate::`, `self::` or `super::`
    path, or a path starting at a supported implicit standard-library name,
    which only module resolution can resolve, even with no `mod`."""
    return (any(token.text in {'crate', 'self', 'super'} and following.text == '::'
                for token, following in zip(tokens, tokens[1:])) or
            any(first.text == 'core' and separator.text == '::' and member.text == 'cmp'
                for first, separator, member in zip(tokens, tokens[1:], tokens[2:])) or
            any(first.text in {'core', 'std'} and separator.text == '::' and member.text in {'option','result'}
                for first, separator, member in zip(tokens, tokens[1:], tokens[2:])) or
            any(first.text == 'core' and sep1.text == '::' and module.text == 'marker'
                and sep2.text == '::' and member.text == 'PhantomData'
                for first, sep1, module, sep2, member in zip(tokens, tokens[1:], tokens[2:], tokens[3:], tokens[4:])))


@dataclass(frozen=True)
class _ParsedCrate:
    """What checking and lowering take from a parsed single-file or multi-file crate."""
    functions: list
    records: list
    enums: list
    consts: list
    implementations: list
    traits: list
    resolution: object
    crate_policy: object
    macro_expansions: tuple
    crate_lint_attributes: tuple
    crate_cfg_attributes: tuple
    conditional_items: tuple


def _check_and_lower(parsed, *, rustc_check, source, target, overflow_checks, module_name, edition):
    functions, records, enums = parsed.functions, parsed.records, parsed.enums
    implementations, traits = parsed.implementations, parsed.traits
    from .inline_attributes import collect_inline_hints
    inline_hints = collect_inline_hints(functions, traits)
    tool_lints = tuple((fn.declaration_name, fn.tool_lint_attributes) for fn in functions
                       if fn.tool_lint_attributes)
    if rustc_check is None:
        # References are owned (stages 4-5): sema rejects explicit lifetimes
        # and receiver types, reference returns and references in aggregates,
        # and the move checker owns shared and mutable loans. Slices have no
        # owned layout yet.
        from .reference_admission import reject_slices
        reject_slices(functions, records, enums, implementations, traits)
    checker = Checker(functions, records, enums, implementations, traits, consts=parsed.consts,
                      externally_checked=rustc_check is not None, pointer_bits=target.pointer_bits,
                      module_resolution=parsed.resolution, crate_policy=parsed.crate_policy)
    checker.traits.require_checked_context(rustc_check, source, target.triple, overflow_checks)
    checker.check()
    # println!/eprintln! lower through the owned std output writer
    # (std_output.py): integer, bool and &str Display arguments only.
    if rustc_check is None:
        from .reference_admission import reject_unowned_reference_shapes
        reject_unowned_reference_shapes(checker)
    # rustc's build-time arithmetic_overflow lint, owned in every admission
    # mode (a metadata check never runs it).
    from .known_panics import KnownPanics
    KnownPanics(checker).check(functions)
    marker_context = checker.standard_markers.checked_context(rustc_check, source, target.triple, overflow_checks)
    from .reference_admission import contains_references
    if rustc_check is None or not contains_references(functions, records, enums, implementations, traits):
        # Owned moves decide every reference-free program, checked or not;
        # reference-bearing checked input awaits owned loans (stage 4).
        MoveChecker(checker).check()
    from .lowering import Lowerer

    lowerer = Lowerer(functions, checker, module_name, target)
    module = lowerer.lower()
    from .missing_docs import scoped_module_lints
    scoped_lints = scoped_module_lints(parsed.resolution.crate) if parsed.resolution is not None else ()
    return RustCompilation(module, dict(lowerer.symbols), externally_checked=rustc_check is not None,
                           target_triple=target.triple, data_layout=target.data_layout,
                           standard_marker_contract=marker_context, edition=edition,
                           external_rustc_lints=(ExternalRustcLints(
                               parsed.crate_lint_attributes, rustc_check.stderr,
                               rustc_check.provenance) if rustc_check is not None else None),
                           crate_cfg_attributes=parsed.crate_cfg_attributes,
                           conditional_items=parsed.conditional_items,
                           function_inline_hints=inline_hints, module_lint_attributes=scoped_lints,
                           function_tool_lint_attributes=tool_lints)


def compile_rust_crate(crate_root: str, sources, *, crate_name: str, edition: int = 2021,
                       cfg: CfgOptions | TargetPlatformFacts | None = None,
                       env: CompileEnvironment | dict | None = None,
                       target_triple: str = DEFAULT_TARGET,
                       module_name: str = "rust", extern_sources=None) -> RustCompilation:
    """Compile a supplied original multi-file crate with owned admission only.

    `sources` maps normalized relative POSIX paths to decoded text and must
    contain every outlined module (crate_context.parse_crate_sources); no
    file system, Cargo or rustc is consulted. The module tree is resolved
    without flattening its scopes, then checked and lowered exactly as
    compile_rust checks and lowers a single source (owned admission, no
    attestation). `cfg` and `env` are as for compile_rust. An optional
    `extern_sources` dict binds extern-prelude aliases (Rust 2018+) or explicit
    extern crate bindings to closed RustSourceDependency source crates. Each is
    compiled (not merely parsed) for the same target with its own name, edition
    and source-closure digest. Only monomorphic
    scalar functions cross the boundary. This path does not supply a sysroot,
    an external-check token, or arbitrary build cfg/environment.
    """
    edition = require_edition(edition)
    if type(module_name) is not str:
        raise RustError("invalid Rust module_name: expected a string label")
    target = resolve_target(target_triple)
    from .source_dependencies import checked_inputs, link_context

    providers = {}
    context = None
    if extern_sources is not None:
        if cfg is not None or env is not None:
            raise RustError('source dependency builds do not yet bind cfg/environment in their link identity')
        inputs = checked_inputs(extern_sources, target)
        for alias, spec, files in inputs:
            provider = _compile_source_unit(
                spec.root_path, files, crate_name=spec.crate_name,
                edition=spec.edition, target=target, module_name=spec.crate_name,
                configuration=None, environment=None, providers={}, context=link_context(target, {}))
            if any(p.resolution.root == provider.resolution.root for p in providers.values()):
                raise RustError('binding the same source dependency under multiple aliases is not implemented')
            providers[alias] = provider
        context = link_context(target, providers)
    configuration = None
    if cfg is not None:
        if type(cfg) not in (CfgOptions, TargetPlatformFacts):
            raise RustError('compile_rust_crate cfg must be CfgOptions or TargetPlatformFacts')
        configuration = OwnedRustConfiguration(target.triple, edition, cfg)
    environment = env
    if env is not None and type(env) is not CompileEnvironment:
        environment = CompileEnvironment.of(env)
    return _compile_source_unit(crate_root, sources, crate_name=crate_name, edition=edition, target=target,
                                module_name=module_name, configuration=configuration, environment=environment,
                                providers=providers, context=context).compilation


def _compile_source_unit(crate_root, sources, *, crate_name, edition, target, module_name,
                         configuration, environment, providers, context):
    from .crate_context import _check_crate_missing_docs, _load_crate_sources
    from .module_resolution import ModuleResolution
    from .source_dependencies import CompiledSourceLibrary
    crate, parsers = _load_crate_sources(crate_root, sources, crate_name=crate_name, edition=edition,
                                        parser_type=Parser, configuration=configuration,
                                        environment=environment, link_context_sha256=context,
                                        external_crate_names=tuple(providers))
    root = parsers[0]
    if providers:
        # The consumer's lint pass must see exactly the imports, visibility
        # and definition identities that its checker and lowerer will use.
        resolution = ModuleResolution(crate, source_libraries=providers)
        _check_crate_missing_docs(crate, root, namespaces=resolution)
    else:
        # Preserve eager linting and diagnostic ordering for standalone units.
        _check_crate_missing_docs(crate, root)
        resolution = ModuleResolution(crate)
    parsed = _ParsedCrate(resolution.functions, resolution.records, resolution.enums,
                          resolution.consts + resolution.statics, resolution.implementations,
                          resolution.traits, resolution, root.crate_policy,
                          tuple(expansion for parser in parsers for expansion in parser.macro_expansions),
                          root.crate_lint_attributes, root.crate_cfg_attributes,
                          tuple(item for parser in parsers for item in parser.conditional_items))
    result = _check_and_lower(parsed, rustc_check=None, source=None, target=target, overflow_checks=False,
                              module_name=module_name, edition=edition)
    result = replace(result, source_crate_id=resolution.root.crate,
                     source_dependencies=tuple((alias, p.compilation) for alias, p in providers.items()))
    return CompiledSourceLibrary(resolution, result)


__all__ = ["ExternalRustcCheck", "CheckedRustSource", "RustcToolchain",
           "ExternalRustcLints",
           "RustExternalCheckError", "check_rust_source", "compile_rust_checked",
           "RustCompilation", "RustError", "compile_rust", "compile_rust_crate", "RustSourceDependency",
           "CfgOptions", "CompileEnvironment", "TargetPlatformFacts"]
