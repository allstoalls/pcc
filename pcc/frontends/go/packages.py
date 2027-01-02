"""Explicit source-package graph: no network, go tool, or stdlib substitution.

The caller supplies selected, unmodified source files for each import path.
Imports are file-scoped, checked for export visibility, and lowered together
through the same public IR. Init functions run in program initialization
order before main.main. Module download/build-tag selection and dynamic
package-variable initializers remain separate, unsupported boundaries.

Runtime-coupled packages need owned implementations, never the host's
(docs/multilanguage-roadmap.md). When the caller supplies no source for one,
OWNED_PACKAGES holds the part that is implemented, as original PCC source;
every other exported name of that package is go.unsupported.owned-runtime-surface.
"""

from dataclasses import dataclass, field

from pcc.frontends.go.diagnostics import UnsupportedGo
from pcc.frontends.go.generics import GenericSession
from pcc.frontends.go.lowering import GO_MAIN_SYMBOL, Lowerer
from pcc.frontends.go.records import NativeFunctionBinding
from pcc.frontends.go.sema import Analyzer, PREDECLARED, validate_value_types
from pcc.frontends.go.standard_library import package as library_package
from pcc.frontends.go.syntax import GoDiagnostic, GoParser, Program
from pcc.frontends.go.types import supported_target
from pcc.frontends.go.unsafe_ops import UNSAFE


# Package runtime's Error interface (the contract of Go's runtime/error.go):
# the type of run-time panic values such as integer division by zero.
OWNED_RUNTIME = """// Owned by PCC: the implemented part of package runtime.
package runtime

// Error identifies a run time error.
type Error interface {
\terror
\t// RuntimeError is a no-op function that distinguishes run time errors
\t// from ordinary errors.
\tRuntimeError()
}
"""
OWNED_PACKAGES = {"runtime": (("runtime.go", OWNED_RUNTIME),)}


@dataclass
class ImportBinding:
    token: object
    alias: str
    analyzer: object
    used: bool = False


@dataclass(frozen=True)
class SourceInstance:
    """One selected source package; import spellings resolve to exact instances."""
    logical: str
    units: tuple
    imports: dict
    native_functions: dict = field(default_factory=dict)
    static_option_catalogs: tuple = ()
    bounded_byte_callers: tuple = ()
    prove_scalar_slice_owners: bool = False
    native_assembly: bytes = b""
    native_count_assembly: bytes = b""


def parse_package(units, *, require_main):
    units = tuple(units)
    if not units:
        raise ValueError("Go package has no source files")
    if len({filename for filename, _ in units}) != len(units):
        raise ValueError("duplicate Go source filename")
    programs = [GoParser().parse(source, filename, require_main=require_main) for filename, source in units]
    name = programs[0].token.text
    for program in programs[1:]:
        if program.token.text != name:
            raise GoDiagnostic(program.token, "source files declare different packages")
    program = Program(programs[0].token,
                      [function for item in programs for function in item.functions],
                      [constant for item in programs for constant in item.constants],
                      [imported for item in programs for imported in item.imports],
                      [variable for item in programs for variable in item.variables],
                      [dtype for item in programs for dtype in item.types],
                      [linkname for item in programs for linkname in item.linknames])
    return program


def _analyze_packages(packages, *, main_package, target_triple, standard_library=None, instances=None,
                      prove_scalar_slice_owners=False, cmpstring_assembly=None, countstring_assembly=None,
                      source_loader=None, managed_main=None):
    from .source_plan import runtime_owner
    if cmpstring_assembly is not None:
        from .native_cmpstring import (BYTEALG_PACKAGE, COMPARE_SOURCE, STRINGS_COMPARE_SOURCE,
                                       STRINGS_COMPARE_SHA256, locked_cmpstring_declarations)
        from hashlib import sha256
        if (instances is not None or standard_library is not None or main_package != "main"
                or set(packages) != {"main", BYTEALG_PACKAGE, "strings"}
                or len(packages[BYTEALG_PACKAGE]) != 1 or packages[BYTEALG_PACKAGE][0][0] != COMPARE_SOURCE
                or len(packages["strings"]) != 1 or packages["strings"][0][0] != STRINGS_COMPARE_SOURCE
                or sha256(packages["strings"][0][1].encode()).hexdigest() != STRINGS_COMPARE_SHA256):
            raise ValueError("runtime.cmpstring requires its exact finite ordinary wrapper component")
        locked_cmpstring_declarations(packages[BYTEALG_PACKAGE][0][1].encode(),
                                      cmpstring_assembly,target=target_triple)

    if countstring_assembly is not None:
        from .native_byte_count import BYTEALG_PACKAGE, COUNT_SOURCE, locked_count_declarations
        if (instances is not None or standard_library is not None or cmpstring_assembly is not None
                or main_package != "main" or set(packages) != {"main", BYTEALG_PACKAGE}
                or len(packages[BYTEALG_PACKAGE]) != 1 or packages[BYTEALG_PACKAGE][0][0] != COUNT_SOURCE):
            raise ValueError("Go CountString requires its exact finite ordinary component")
        locked_count_declarations(packages[BYTEALG_PACKAGE][0][1].encode(),
                                  countstring_assembly, target=target_triple)
    standard_used=set()
    if standard_library is not None:
        from .source_plan import GoSourcePlanError, LockedGoSourcePlan
        if type(standard_library) is not LockedGoSourcePlan:
            raise GoSourcePlanError("expected a checked original Go source plan")
        standard_library.check_target(target_triple)
        conflicts=set(packages).intersection(standard_library.packages)
        if conflicts:
            raise GoSourcePlanError("project input replaces locked standard package: "+min(conflicts))
    providers = packages if instances is None else instances
    if main_package not in providers:
        raise ValueError("Go main package source is missing")
    analyzed, active, order = {}, set(), []
    generics = GenericSession()

    def visit(path, import_token=None):
        if path in active:
            raise GoDiagnostic(import_token, "import cycle involving " + path)
        if path in analyzed:
            return analyzed[path]
        locked = standard_library is not None and path in standard_library.packages
        if locked:
            standard_used.add(path)
        owned = path not in packages and path in OWNED_PACKAGES
        # The managed owner proof refers to nodes of this exact parse.
        program = managed_main if path == main_package else None
        if instances is not None:
            instance = instances.get(path)
            if instance is None:
                raise GoDiagnostic(import_token, "exact test source instance is missing: " + path)
            if runtime_owner(instance.logical):
                raise UnsupportedGo(import_token, "go.unsupported.owned-runtime-surface",
                                    "original source is supplied but PCC runtime/intrinsic owner is unavailable: "
                                    + instance.logical)
            if any(type(owner) is not NativeFunctionBinding or owner.target != target_triple
                   for owner in instance.native_functions.values()):
                raise ValueError("owned Go native source binding is invalid for the target: " + path)
            units = instance.units
            owned = False
        elif owned:
            # Never substitute the host runtime, an assembly implementation or
            # a package's same-named original Go file for PCC's source owner.
            units=OWNED_PACKAGES[path]
        elif locked:
            if runtime_owner(path):
                raise UnsupportedGo(import_token, "go.unsupported.owned-runtime-surface",
                                    "original source is supplied but PCC runtime/intrinsic owner is unavailable: "+path)
            units=standard_library.units(path)
        elif path not in packages and standard_library is None and (program := library_package(path)) is not None:
            owned = True
            units = ()
        else:
            units = packages.get(path)
            if units is None and source_loader is not None:
                units = source_loader(path)
            if units is None:
                raise GoDiagnostic(import_token, "import source unavailable: " + path + "; provide original package sources")
        if program is None:
            program = parse_package(units, require_main=path == main_package)
        component_native = {}
        component_cmpstring = None
        component_count = {}
        if cmpstring_assembly is not None and path == "internal/bytealg":
            from .native_cmpstring import (CMPSTRING_DECLARATION, locked_cmpstring_package,
                                           source_cmpstring_binding)
            original = units[0][1].encode()
            program = locked_cmpstring_package(program, original, cmpstring_assembly,target=target_triple)
            component_cmpstring, _ = source_cmpstring_binding(original,cmpstring_assembly,target=target_triple)
            component_native[CMPSTRING_DECLARATION] = component_cmpstring
        if countstring_assembly is not None and path == "internal/bytealg":
            from .native_byte_count import locked_count_declarations, source_count_binding
            original = units[0][1].encode()
            checked, _, countstring = locked_count_declarations(original, countstring_assembly, target=target_triple)
            program = Program(checked.token, [countstring], [])
            component_count["CountString"], _ = source_count_binding(
                original, countstring_assembly, target=target_triple, name="CountString")
            component_native.update(component_count)
        if locked and not owned:
            standard_library.check_imports(path, (item.path for item in program.imports))
        if path != main_package and program.token.text == "main":
            raise GoDiagnostic(program.token, "cannot import a main package")
        active.add(path)
        imports = {}
        # Every source import, blank ones included, orders initialization.
        # Compiler-owned unsafe has no package to initialize.
        dependency_paths = []
        for imported in program.imports:
            destination = imported.path
            if instances is not None:
                destination = instance.imports.get(imported.path)
                dependency_source = instances.get(destination)
                if dependency_source is None or dependency_source.logical != imported.path:
                    raise GoDiagnostic(imported.token, "exact test import binding is missing for "
                                       + path + ": " + imported.path)
            if imported.path == "unsafe":
                if standard_library is not None and "unsafe" in standard_library.packages:
                    standard_used.add("unsafe")
                # A compiler-owned pseudo-package, never supplied source.
                if imported.alias == "_":
                    continue
                alias = imported.alias or "unsafe"
                if alias == ".":
                    raise UnsupportedGo(imported.token, "go.unsupported.unsafe-operations",
                                        "dot imports of package unsafe are not implemented")
                if alias in PREDECLARED:
                    raise UnsupportedGo(imported.token, "go.unsupported.predeclared-shadowing",
                                        "import alias shadows predeclared name " + alias)
                if not supported_target(target_triple):
                    raise GoDiagnostic(imported.token, "Go scalar frontend requires a supported 64-bit target")
                file_imports = imports.setdefault(imported.token.filename, {})
                if alias in file_imports:
                    raise GoDiagnostic(imported.token, "duplicate import name " + alias)
                # The compiler owns the whole package (unsafe_ops.py). It has
                # no source, storage, initialization or symbol of its own.
                file_imports[alias] = ImportBinding(imported.token, alias, UNSAFE)
                continue
            dependency = visit(destination, imported.token)
            dependency_paths.append(destination)
            if imported.alias == "_":
                # Blank imports still visit/check the entire dependency graph,
                # but introduce no file-scope name or unused-import obligation.
                # The package is still initialized (its init functions run)
                # and its dynamic-initializer frontier stays; nothing is skipped.
                continue
            alias = imported.alias or dependency.program.token.text
            if alias in PREDECLARED:
                raise UnsupportedGo(imported.token, "go.unsupported.predeclared-shadowing", "import alias shadows predeclared name " + alias)
            file_imports = imports.setdefault(imported.token.filename, {})
            # Dot imports introduce exported declarations, not a package-name
            # binding. Distinct packages may contribute disjoint file scopes.
            key = (".", imported.path) if alias == "." else alias
            if key in file_imports:
                raise GoDiagnostic(imported.token, "duplicate import name " + alias)
            file_imports[key] = ImportBinding(imported.token, alias, dependency)
        managed_byte_binding = None
        if instances is not None and any(binding.result_carrier for binding in instance.native_functions.values()):
            from pcc.frontends.go.native_bytealg import verify_bytealg_source_binding
            if path != instance.logical:
                raise ValueError("managed byte owner requires its original normal package instance")
            managed_byte_binding = verify_bytealg_source_binding(
                units, instance.logical, instance.native_functions, target_triple)
        managed_compare_binding = None
        managed_byte_equal = None
        native_cmpstring_binding = component_cmpstring
        native_count_bindings = component_count
        managed_count_fallback = None
        if instances is not None and (instance.native_count_assembly or
                                     instance.logical == "internal/bytealg" and {"Count", "CountString"}.intersection(instance.native_functions)):
            from pcc.frontends.go.native_byte_count import COUNT_SOURCE, checked_count_fallback, verify_count_source_bindings
            if path != instance.logical:
                raise ValueError("Go Count requires its exact original normal instance")
            native_count_bindings = verify_count_source_bindings(
                units, instance.logical, instance.native_functions, target_triple,
                instance.native_count_assembly, names=("Count", "CountString"))
            originals = [source.encode() for name, source in units if name == COUNT_SOURCE]
            managed_count_fallback = checked_count_fallback(
                program, originals[0], instance.native_count_assembly, target=target_triple)
        compare_owners = ({} if instances is None else {name: binding for name, binding
                          in instance.native_functions.items() if name not in native_count_bindings})
        if any(binding.parameter_carrier for binding in compare_owners.values()):
            from pcc.frontends.go.native_byte_compare import verify_compare_source_binding
            if path != instance.logical:
                raise ValueError("managed byte compare requires its exact original normal instance")
            managed_compare_binding = verify_compare_source_binding(
                units, instance.logical, compare_owners, target_triple, instance.native_assembly)
        if managed_compare_binding is not None:
            from pcc.frontends.go.byte_equal import EQUAL_SOURCE, COMPARE_SOURCE, checked_byte_equal
            equal_units = [source.encode() for name, source in units if name == EQUAL_SOURCE]
            if equal_units:
                compare_units = [source.encode() for name, source in units if name == COMPARE_SOURCE]
                if len(equal_units) != 1 or len(compare_units) != 1:
                    raise ValueError("Equal requires exact original selected source pair")
                managed_byte_equal = checked_byte_equal(program, equal_units[0], compare_units[0],
                    instance.native_assembly, target=target_triple, compare=managed_compare_binding)
        if instances is not None and "abigen_runtime_cmpstring" in instance.native_functions:
            from pcc.frontends.go.native_cmpstring import verify_cmpstring_source_binding
            if path != instance.logical:
                raise ValueError("runtime.cmpstring requires its exact original normal instance")
            native_cmpstring_binding = verify_cmpstring_source_binding(
                units, instance.logical, instance.native_functions, target_triple, instance.native_assembly)
        if (instances is not None and instance.native_assembly and managed_compare_binding is None
                and native_cmpstring_binding is None):
            raise ValueError("native assembly has no checked original bytealg owner")
        analyzer = Analyzer(program, imports=imports, require_main=path == main_package,
                            package_path=None if path == main_package else path, generics=generics,
                            source_only=instances is not None,
                            managed_scalar_execution=program is managed_main,
                            prove_scalar_slice_owners=(prove_scalar_slice_owners or
                                (instances is not None and instance.prove_scalar_slice_owners)),
                            native_functions=instance.native_functions if instances is not None else component_native,
                            static_option_catalogs=instance.static_option_catalogs if instances is not None else (),
                            bounded_byte_callers=instance.bounded_byte_callers if instances is not None else (),
                            managed_byte_binding=managed_byte_binding,
                            managed_compare_binding=managed_compare_binding,
                            native_cmpstring_binding=native_cmpstring_binding,
                            native_count_bindings=native_count_bindings,
                            managed_count_fallback=managed_count_fallback,
                            managed_byte_equal=managed_byte_equal)
        if owned:
            analyzer.owned_surface = frozenset(
                [dtype.token.text for dtype in program.types] + [function.token.text for function in program.functions]
                + [item.token.text for item in program.constants + program.variables])
        analyzer.dependency_paths = tuple(dependency_paths)
        analyzer.analyze()
        active.remove(path)
        analyzed[path] = analyzer
        order.append(program)
        return analyzer

    main = visit(main_package).program
    if not supported_target(target_triple):
        raise GoDiagnostic(main.token, "Go scalar frontend requires a supported 64-bit target")
    generics.materialize()
    link_object_symbols(order, analyzed)
    for program in order:
        validate_value_types(program, source_only=instances is not None,
                             managed_scalar_execution=program is managed_main)
    # One closed check includes every concrete function plus all independently
    # typed generic declarations/signature selections, including unused ones.
    # Filtering non-emitted declarations afterward does not weaken the proof.
    generics.validate_abstract(order, source_only=instances is not None)
    return main, analyzed, order, standard_used


def link_object_symbols(programs, analyzed):
    """cmd/link over the supplied package graph: one definition per symbol.

    A //go:linkname declaration takes its definition's object symbol, so its
    calls and storage need no second function or global. Observed with
    go1.26.2: an unreferenced undefined pull is dropped, a referenced one is
    "relocation target X not defined", and a second definition (a function
    body, or an initialized variable) is "duplicated definition of symbol X".
    cmd/link does not compare declarations; PCC's owned ABI requires the
    same lowered signature or storage type. A target outside the graph has
    no owned definition.
    """
    from pcc.frontends.go.lowering import ir_type
    from pcc.frontends.go.sema import linkname_object
    from pcc.frontends.go.types import PointerType

    packages = {analyzer.package_path or "main" for analyzer in analyzed.values()}

    def require_supplied(owner):
        directive = owner.link_directive
        if directive is not None and directive.target is not None:
            binding = getattr(owner, "native_cmpstring_binding", None)
            if (binding is not None and directive.target == "runtime.cmpstring"
                    and directive.local == "abigen_runtime_cmpstring" and owner.abi_symbol == binding.symbol):
                return  # Exact original, separately source/assembly/object checked owner.
            if linkname_object(directive.target)[0] not in packages:
                raise UnsupportedGo(directive.token, "go.unsupported.linkname-directives",
                                    "linkname target " + directive.target + " is not defined by a supplied package")

    def lowered(function):
        return ([str(ir_type(dtype)) for _, dtype in function.params], str(ir_type(function.result)),
                function.variadic)

    definitions = {}
    for program in programs:
        for function in program.functions:
            if function.link_pending:
                continue
            if function.abi_symbol in definitions:
                raise GoDiagnostic(function.token, "duplicated definition of symbol " + function.object_name)
            definitions[function.abi_symbol] = function
    for program in programs:
        kept = []
        for function in program.functions:
            if not function.link_pending:
                require_supplied(function)
                kept.append(function)
                continue
            definition = definitions.get(function.abi_symbol)
            if (definition is not None and definition.receiver is not None
                    and isinstance(definition.receiver[1], PointerType)):
                definition = None  # cmd/compile names it importpath.(*T).name
            if definition is None:
                if not function.references:
                    continue
                require_supplied(function)
                raise GoDiagnostic(function.token, "relocation target " + function.object_name + " not defined")
            from pcc.frontends.go.slice_proof import NativeByteSliceOwnerProof
            if (isinstance(definition.scalar_slice_owner_proof, NativeByteSliceOwnerProof)
                    or definition.native_byte_compare_binding is not None
                    or definition.native_cmpstring_binding is not None
                    or definition.native_count_binding is not None
                    or definition.managed_count_fallback is not None
                    or definition.managed_byte_equal is not None
                    or lowered(function) != lowered(definition)):
                raise UnsupportedGo(function.link_directive.token, "go.unsupported.linkname-directives",
                                    "linkname declaration " + function.token.text
                                    + " differs from the signature of " + function.object_name)
            for expr in function.references:
                expr.symbol = definition
        program.functions[:] = kept

    storage = {}
    for program in programs:
        for declaration in program.variables:
            for symbol in declaration.symbols:
                if symbol.linkname is None and symbol.abi_symbol:
                    storage.setdefault(symbol.abi_symbol, []).append(symbol)
    for symbols in storage.values():
        for symbol in symbols:
            require_supplied(symbol)
        if len(symbols) == 1:
            continue
        defined = [symbol for symbol in symbols if symbol.declaration is not None]
        if len(defined) > 1:
            raise GoDiagnostic(defined[1].token, "duplicated definition of symbol " + defined[1].object_name)
        owner = defined[0] if defined else symbols[0]
        for symbol in symbols:
            if str(ir_type(symbol.type)) != str(ir_type(owner.type)):
                directive = symbol.link_directive or owner.link_directive
                raise UnsupportedGo(directive.token, "go.unsupported.linkname-directives",
                                    "linkname variable " + symbol.token.text
                                    + " differs from the storage type of " + owner.object_name)
            if symbol is not owner:
                symbol.link_storage = owner


def initialization_order(analyzed):
    """Go specification, Program initialization.

    Given the packages sorted by import path, each step initializes the first
    uninitialized package all of whose imports are already initialized. Every
    package is a transitive import of main, so main is initialized last.
    """
    pending, done, order = sorted(analyzed), set(), []
    while pending:
        ready = next(index for index, path in enumerate(pending)
                     if all(dependency in done for dependency in analyzed[path].dependency_paths))
        path = pending.pop(ready)
        done.add(path)
        order.append(path)
    return order


def analyze_source_instances(instances, *, main_instance, target_triple, prove_scalar_slice_owners=False):
    """Owned semantic probe for an exact graph. Never emit IR or a binary."""
    if (not instances or type(prove_scalar_slice_owners) is not bool or
            any(type(instance) is not SourceInstance or type(instance.prove_scalar_slice_owners) is not bool
                for instance in instances.values())):
        raise ValueError("exact Go source instances and scalar-slice proof requests are required")
    _, analyzed, _, _ = _analyze_packages({}, main_package=main_instance, target_triple=target_triple,
                                         instances=instances,
                                         prove_scalar_slice_owners=prove_scalar_slice_owners)
    return analyzed


def linked_program(main, order):
    """Retain a library adapter only if an expression references it."""
    functions = [fn for program in order for fn in program.functions
                 if not fn.type_parameters and (fn.library_binding is None or fn.references)]
    return Program(main.token, functions, [],
                   variables=[variable for program in order for variable in program.variables])


def compile_packages(packages, *, main_package, target_triple, standard_library=None, cmpstring_assembly=None,
                     countstring_assembly=None, source_loader=None):
    main, analyzed, order, standard_used = _analyze_packages(packages, main_package=main_package,
                                                            target_triple=target_triple,
                                                            standard_library=standard_library,
                                                            cmpstring_assembly=cmpstring_assembly,
                                                            countstring_assembly=countstring_assembly,
                                                            source_loader=source_loader)
    init_functions = [function for path in initialization_order(analyzed)
                      for function in analyzed[path].init_functions]
    main_function = analyzed[main_package].functions["main"]
    if init_functions:
        # The startup calls GO_MAIN_SYMBOL; it becomes the program entry
        # that runs every init function first. A recursive call to main
        # targets main's own body and does not initialize again.
        main_function.abi_symbol = GO_MAIN_SYMBOL + "_body"
    # Declarations and signature-only abstract selections never reach IR.
    linked = linked_program(main, order)
    if standard_library is not None:
        standard_library.check_completion(standard_used, main_package)
    return Lowerer(linked, target_triple, main.token.filename,
                   init_functions=init_functions, main_function=main_function).lower()
