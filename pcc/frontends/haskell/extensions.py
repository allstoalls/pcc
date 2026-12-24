"""Language names, extension names, the default sets and the implications."""
from ..source_tree import SourceError

_COMMON = (
    "ImplicitPrelude", "StarIsType", "MonomorphismRestriction", "TraditionalRecordSyntax", "FieldSelectors",
    "ListTuplePuns", "ImplicitStagePersistence")
_HASKELL2010 = _COMMON + (
    "CUSKs", "DatatypeContexts", "EmptyDataDecls", "ForeignFunctionInterface", "PatternGuards", "DoAndIfThenElse",
    "RelaxedPolyRec", "DeepSubsumption")
_GHC2021 = _COMMON + (
    "EmptyDataDecls", "ForeignFunctionInterface", "PatternGuards", "DoAndIfThenElse", "RelaxedPolyRec",
    "BangPatterns", "BinaryLiterals", "ConstrainedClassMethods", "ConstraintKinds", "DeriveDataTypeable",
    "DeriveFoldable", "DeriveFunctor", "DeriveGeneric", "DeriveLift", "DeriveTraversable", "EmptyCase",
    "EmptyDataDeriving", "ExistentialQuantification", "ExplicitForAll", "FlexibleContexts", "FlexibleInstances",
    "GADTSyntax", "GeneralizedNewtypeDeriving", "HexFloatLiterals", "ImportQualifiedPost", "InstanceSigs",
    "KindSignatures", "MultiParamTypeClasses", "NamedFieldPuns", "NamedWildCards", "NumericUnderscores", "PolyKinds",
    "PostfixOperators", "RankNTypes", "ScopedTypeVariables", "StandaloneDeriving", "StandaloneKindSignatures",
    "TupleSections", "TypeApplications", "TypeOperators", "TypeSynonymInstances", "ExplicitNamespaces")

# language: the extensions it starts with.
LANGUAGES = {
    "Haskell98": _COMMON + ("CUSKs", "NPlusKPatterns", "DatatypeContexts", "NondecreasingIndentation",
                            "DeepSubsumption"),
    "Haskell2010": _HASKELL2010,
    "GHC2021": _GHC2021,
    "GHC2024": _GHC2021 + ("DataKinds", "DerivingStrategies", "DisambiguateRecordFields", "GADTs", "MonoLocalBinds",
                           "LambdaCase", "RoleAnnotations"),
}
DEFAULT_LANGUAGE = "GHC2021"

# extension: the ones it switches on, or off with a leading "No". Only names this frontend looks at.
_IMPLIED = {
    "RankNTypes": ("ExplicitForAll",),
    "FunctionalDependencies": ("MultiParamTypeClasses",),
    "QuantifiedConstraints": ("ExplicitForAll",),
    "ScopedTypeVariables": ("ExplicitForAll",),
    "LiberalTypeSynonyms": ("ExplicitForAll",),
    "ExistentialQuantification": ("ExplicitForAll",),
    "ImpredicativeTypes": ("RankNTypes",),
    "TypeFamilyDependencies": ("TypeFamilies",),
    "TypeFamilies": ("ExplicitNamespaces", "KindSignatures", "MonoLocalBinds"),
    "TypeOperators": ("ExplicitNamespaces",),
    "TypeInType": ("DataKinds", "PolyKinds", "KindSignatures"),
    "PolyKinds": ("KindSignatures",),
    "GADTs": ("GADTSyntax", "MonoLocalBinds"),
    "DerivingVia": ("DerivingStrategies",),
    "RecordWildCards": ("DisambiguateRecordFields",),
    "DuplicateRecordFields": ("DisambiguateRecordFields",),
    "ParallelArrays": ("ParallelListComp",),
    "MonadComprehensions": ("ParallelListComp",),
    "JavaScriptFFI": ("InterruptibleFFI",),
    "TemplateHaskell": ("TemplateHaskellQuotes",),
    "Strict": ("StrictData",),
    "UnboxedTuples": ("UnboxedSums",),
    "UnliftedDatatypes": ("DataKinds", "StandaloneKindSignatures"),
    "LinearTypes": ("MonoLocalBinds",),
    "RebindableSyntax": ("NoImplicitPrelude",),
    "StandaloneKindSignatures": ("NoCUSKs",),
    "ExplicitLevelImports": ("NoImplicitStagePersistence",),
}

_ALIASES = {
    "Rank2Types": "RankNTypes", "PolymorphicComponents": "RankNTypes", "DoRec": "RecursiveDo",
    "RecordPuns": "NamedFieldPuns", "GeneralisedNewtypeDeriving": "GeneralizedNewtypeDeriving",
    "PatternSignatures": "ScopedTypeVariables", "NullaryTypeClasses": "MultiParamTypeClasses",
}

# Names that are valid in a LANGUAGE pragma and switch nothing in the scanner or the parser.
_OTHER_NAMES = (
    "AllowAmbiguousTypes", "AlternativeLayoutRule", "AlternativeLayoutRuleTransitional", "ApplicativeDo", "Arrows",
    "AutoDeriveTypeable", "BlockArguments", "CApiFFI", "CPP", "DefaultSignatures", "DeriveAnyClass",
    "ExtendedDefaultRules", "ExtendedLiterals", "FunctionalDependencies", "GHCForeignImportPrim", "ImplicitParams",
    "IncoherentInstances", "InterruptibleFFI", "LexicalNegation", "MagicHash", "MultiWayIf", "MultilineStrings",
    "NamedDefaults", "NegativeLiterals", "NumDecimals", "OrPatterns", "OverlappingInstances", "OverloadedLabels",
    "OverloadedLists", "OverloadedRecordDot", "OverloadedRecordUpdate", "OverloadedStrings", "PackageImports",
    "PartialTypeSignatures", "PatternSynonyms", "QualifiedDo", "QuasiQuotes", "RecursiveDo", "RelaxedLayout",
    "RequiredTypeArguments", "StaticPointers", "TransformListComp", "TypeAbstractions", "TypeData", "UnboxedSums",
    "UndecidableInstances", "UndecidableSuperClasses", "UnicodeSyntax", "UnliftedFFITypes", "UnliftedNewtypes",
    "ViewPatterns", "ParallelListComp", "StrictData")
_SAFETY = ("Safe", "Trustworthy", "Unsafe")


def _known_names():
    names = set(_OTHER_NAMES)
    for enabled in LANGUAGES.values():
        names.update(enabled)
    for name, implied in _IMPLIED.items():
        names.add(name)
        names.update(item for item in implied if not item.startswith("No"))
    return frozenset(names)


KNOWN = _known_names()


def check_name(name, position):
    """Reject a LANGUAGE pragma entry that names no language and no extension."""
    if name in LANGUAGES or name in _SAFETY or name in _ALIASES or name in KNOWN:
        return
    if name.startswith("No") and (name[2:] in KNOWN or name[2:] in _ALIASES):
        return
    raise SourceError(position, f"unknown language extension {name}")


def enabled_extensions(language, switches):
    """The extensions in force for a default language and switches such as MagicHash or NoStarIsType, in order.

    A language name among the switches replaces the default language wherever it
    stands. The other switches then apply in their written order.
    """
    for name in switches:
        if name in LANGUAGES:
            language = name
    if language not in LANGUAGES:
        raise ValueError(f"unknown default language {language}")
    enabled = set()
    work = list(reversed(LANGUAGES[language]))
    for name in work:
        _switch(enabled, name)
    for name in switches:
        if name not in LANGUAGES and name not in _SAFETY:
            _switch(enabled, name)
    return frozenset(enabled)


def _switch(enabled, name):
    pending = [name]
    while pending:
        name = pending.pop()
        name = _ALIASES.get(name, name)
        if name.startswith("No") and name not in KNOWN:
            name = name[2:]
            enabled.discard(_ALIASES.get(name, name))
        elif name not in enabled:
            enabled.add(name)
            pending.extend(_IMPLIED.get(name, ()))
