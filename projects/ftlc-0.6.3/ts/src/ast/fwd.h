// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.
// Based on Microsoft TypeScript, Copyright (c) Microsoft Corporation, licensed under Apache-2.0.
// Translated to C++ and modified by Rysana, Inc. in 2026. See NOTICE.md.

namespace Ast {} namespace Core {} namespace Diagnostics {} namespace TsPath {}
namespace Ast { using namespace Core; using namespace Diagnostics; using namespace TsPath; }
namespace Binder { using namespace Ast; using namespace Core; using namespace Diagnostics; }
namespace Building { using namespace Ast; using namespace Core; using namespace Diagnostics; using namespace TsPath; }
namespace CachedVfs { using namespace TsPath; }
namespace Checker { using namespace Ast; using namespace Core; using namespace Diagnostics; using namespace TsPath; }
namespace Compiler { using namespace Ast; using namespace Core; using namespace Diagnostics; using namespace TsPath; }
namespace Core { using namespace TsPath; }
namespace Declarations { using namespace Ast; using namespace Core; using namespace Diagnostics; }
namespace DiagnosticWriter { using namespace Ast; using namespace Core; using namespace Diagnostics; using namespace TsPath; }
namespace Emit { using namespace Ast; using namespace Core; using namespace TsPath; }
namespace Evaluator { using namespace Ast; }
namespace Module { using namespace Ast; using namespace Core; using namespace Diagnostics; using namespace TsPath; }
namespace ModuleSpecifiers { using namespace Ast; using namespace Core; using namespace TsPath; }
namespace Nodebuilder { using namespace Ast; }
namespace OutputPaths { using namespace Ast; using namespace Core; using namespace TsPath; }
namespace PackageJson { using namespace Core; using namespace Diagnostics; using namespace TsPath; }
namespace Parser { using namespace Ast; using namespace Core; using namespace Diagnostics; using namespace TsPath; }
namespace Printer { using namespace Ast; }
namespace PseudoChecker { using namespace Ast; using namespace Core; }
namespace Saved { using namespace Ast; using namespace Core; using namespace Diagnostics; using namespace TsPath; }
namespace Scanner { using namespace Ast; using namespace Core; using namespace Diagnostics; }
namespace Semver { using namespace Core; }
namespace Snapshot { using namespace Ast; using namespace Core; using namespace TsPath; }
namespace Symlinks { using namespace TsPath; }
namespace TsOptions { using namespace Ast; using namespace Core; using namespace Diagnostics; using namespace TsPath; }
namespace Vfs { using namespace TsPath; }
namespace VfsMatch { using namespace Core; using namespace TsPath; }
namespace Watching { using namespace Core; using namespace Diagnostics; using namespace TsPath; }

namespace Collections {
template <class T> struct SyncSet; template <class K, class V> struct CopyOnWriteMap;
template <class K> struct CopyOnWriteSet; template <class K, class V> struct MultiMap;
template <class K, class V> struct OrderedMap; template <class T> struct OrderedSet;
template <class T> struct Set;

}
namespace StringUtil {}
namespace TsPath {
struct SourceMapLocation; struct FileSpec; struct PathPattern; struct ModuleSpecifier; struct PathKey;
struct RelativePath; struct RootedPath; struct RootedFilePath; struct FileNameStem; struct RootedDirectoryPath;

}
namespace Core {
enum LanguageVariant : i32 { LanguageVariantStandard, LanguageVariantJSX };
enum ModuleDetectionKind : i32 {
  ModuleDetectionKindNone, ModuleDetectionKindAuto, ModuleDetectionKindLegacy, ModuleDetectionKindForce,
};
enum ModuleKind : i32 {
  ResolutionModeNone, ResolutionModeCommonJS, ResolutionModeESM = 99, ModuleKindNone = 0, ModuleKindCommonJS,
  ModuleKindAMD, ModuleKindUMD, ModuleKindSystem, ModuleKindES2015, ModuleKindES2020, ModuleKindES2022,
  ModuleKindESNext = 99, ModuleKindNode16, ModuleKindNode18, ModuleKindNode20, ModuleKindNodeNext = 199,
  ModuleKindPreserve,
};
enum ModuleResolutionKind : i32 {
  ModuleResolutionKindUnknown, ModuleResolutionKindClassic, ModuleResolutionKindNode10, ModuleResolutionKindNode16,
  ModuleResolutionKindNodeNext = 99, ModuleResolutionKindBundler,
};
enum NewLineKind : i32 { NewLineKindNone, NewLineKindCRLF, NewLineKindLF };
enum ScriptTarget : i32 {
  ScriptTargetNone, ScriptTargetES5, ScriptTargetES2015, ScriptTargetES2016, ScriptTargetES2017, ScriptTargetES2018,
  ScriptTargetES2019, ScriptTargetES2020, ScriptTargetES2021, ScriptTargetES2022, ScriptTargetES2023,
  ScriptTargetES2024, ScriptTargetES2025, ScriptTargetES2026, ScriptTargetESNext = 99, ScriptTargetJSON,
  ScriptTargetLatest = ScriptTargetESNext, ScriptTargetLatestStandard = ScriptTargetES2026,
};
enum JsxEmit : i32 {
  JsxEmitNone, JsxEmitPreserve, JsxEmitReact, JsxEmitReactNative, JsxEmitReactJSX, JsxEmitReactJSXDev
};
enum ScriptKind : i32 {
  ScriptKindUnknown, ScriptKindJS, ScriptKindJSX, ScriptKindTS, ScriptKindTSX, ScriptKindJSON = 6
};
enum Tristate : u8 { TSUnknown, TSFalse, TSTrue };
struct WorkGroup; template <class T> struct Arena; struct ProjectReference; struct LevenshteinBuffers;
template <class K, class V> struct LinkStore; template <class V> struct PagedLinkStore; struct PluginImport;
struct CompilerOptions; struct Pattern; struct TextRange; template <class T> struct Stack;
using ResolutionMode = ModuleKind;
using TextPos = i32;
using ECMALineStarts = Slice<TextPos>;
using UTF16Offset = int;

}
namespace Diagnostics {
enum Category : i32 { CategoryWarning, CategoryError, CategorySuggestion, CategoryMessage };
struct Message;

}
namespace Ast {
enum Kind : i16 {
  KindUnknown, KindEndOfFile, KindSingleLineCommentTrivia, KindMultiLineCommentTrivia, KindNewLineTrivia,
  KindWhitespaceTrivia, KindConflictMarkerTrivia, KindNonTextFileMarkerTrivia, KindNumericLiteral, KindBigIntLiteral,
  KindStringLiteral, KindJsxText, KindJsxTextAllWhiteSpaces, KindRegularExpressionLiteral,
  KindNoSubstitutionTemplateLiteral, KindTemplateHead, KindTemplateMiddle, KindTemplateTail, KindOpenBraceToken,
  KindCloseBraceToken, KindOpenParenToken, KindCloseParenToken, KindOpenBracketToken, KindCloseBracketToken,
  KindDotToken, KindDotDotDotToken, KindSemicolonToken, KindCommaToken, KindQuestionDotToken, KindLessThanToken,
  KindLessThanSlashToken, KindGreaterThanToken, KindLessThanEqualsToken, KindGreaterThanEqualsToken,
  KindEqualsEqualsToken, KindExclamationEqualsToken, KindEqualsEqualsEqualsToken, KindExclamationEqualsEqualsToken,
  KindEqualsGreaterThanToken, KindPlusToken, KindMinusToken, KindAsteriskToken, KindAsteriskAsteriskToken,
  KindSlashToken, KindPercentToken, KindPlusPlusToken, KindMinusMinusToken, KindLessThanLessThanToken,
  KindGreaterThanGreaterThanToken, KindGreaterThanGreaterThanGreaterThanToken, KindAmpersandToken, KindBarToken,
  KindCaretToken, KindExclamationToken, KindTildeToken, KindAmpersandAmpersandToken, KindBarBarToken, KindQuestionToken,
  KindColonToken, KindAtToken, KindQuestionQuestionToken, KindBacktickToken, KindHashToken, KindEqualsToken,
  KindPlusEqualsToken, KindMinusEqualsToken, KindAsteriskEqualsToken, KindAsteriskAsteriskEqualsToken,
  KindSlashEqualsToken, KindPercentEqualsToken, KindLessThanLessThanEqualsToken, KindGreaterThanGreaterThanEqualsToken,
  KindGreaterThanGreaterThanGreaterThanEqualsToken, KindAmpersandEqualsToken, KindBarEqualsToken, KindBarBarEqualsToken,
  KindAmpersandAmpersandEqualsToken, KindQuestionQuestionEqualsToken, KindCaretEqualsToken, KindIdentifier,
  KindPrivateIdentifier, KindJSDocCommentTextToken, KindBreakKeyword, KindCaseKeyword, KindCatchKeyword,
  KindClassKeyword, KindConstKeyword, KindContinueKeyword, KindDebuggerKeyword, KindDefaultKeyword, KindDeleteKeyword,
  KindDoKeyword, KindElseKeyword, KindEnumKeyword, KindExportKeyword, KindExtendsKeyword, KindFalseKeyword,
  KindFinallyKeyword, KindForKeyword, KindFunctionKeyword, KindIfKeyword, KindImportKeyword, KindInKeyword,
  KindInstanceOfKeyword, KindNewKeyword, KindNullKeyword, KindReturnKeyword, KindSuperKeyword, KindSwitchKeyword,
  KindThisKeyword, KindThrowKeyword, KindTrueKeyword, KindTryKeyword, KindTypeOfKeyword, KindVarKeyword,
  KindVoidKeyword, KindWhileKeyword, KindWithKeyword, KindImplementsKeyword, KindInterfaceKeyword, KindLetKeyword,
  KindPackageKeyword, KindPrivateKeyword, KindProtectedKeyword, KindPublicKeyword, KindStaticKeyword, KindYieldKeyword,
  KindAbstractKeyword, KindAccessorKeyword, KindAsKeyword, KindAssertsKeyword, KindAssertKeyword, KindAnyKeyword,
  KindAsyncKeyword, KindAwaitKeyword, KindBooleanKeyword, KindConstructorKeyword, KindDeclareKeyword, KindGetKeyword,
  KindInferKeyword, KindIntrinsicKeyword, KindIsKeyword, KindKeyOfKeyword, KindModuleKeyword, KindNamespaceKeyword,
  KindNeverKeyword, KindOutKeyword, KindReadonlyKeyword, KindRequireKeyword, KindNumberKeyword, KindObjectKeyword,
  KindSatisfiesKeyword, KindSetKeyword, KindStringKeyword, KindSymbolKeyword, KindTypeKeyword, KindUndefinedKeyword,
  KindUniqueKeyword, KindUnknownKeyword, KindUsingKeyword, KindFromKeyword, KindGlobalKeyword, KindBigIntKeyword,
  KindOverrideKeyword, KindOfKeyword, KindDeferKeyword, KindSourceKeyword, KindQualifiedName, KindComputedPropertyName,
  KindTypeParameter, KindParameter, KindDecorator, KindPropertySignature, KindPropertyDeclaration, KindMethodSignature,
  KindMethodDeclaration, KindClassStaticBlockDeclaration, KindConstructor, KindGetAccessor, KindSetAccessor,
  KindCallSignature, KindConstructSignature, KindIndexSignature, KindTypePredicate, KindTypeReference, KindFunctionType,
  KindConstructorType, KindTypeQuery, KindTypeLiteral, KindArrayType, KindTupleType, KindOptionalType, KindRestType,
  KindUnionType, KindIntersectionType, KindConditionalType, KindInferType, KindParenthesizedType, KindThisType,
  KindTypeOperator, KindIndexedAccessType, KindMappedType, KindLiteralType, KindNamedTupleMember,
  KindTemplateLiteralType, KindTemplateLiteralTypeSpan, KindImportType, KindObjectBindingPattern,
  KindArrayBindingPattern, KindBindingElement, KindArrayLiteralExpression, KindObjectLiteralExpression,
  KindPropertyAccessExpression, KindElementAccessExpression, KindCallExpression, KindNewExpression,
  KindTaggedTemplateExpression, KindTypeAssertionExpression, KindParenthesizedExpression, KindFunctionExpression,
  KindArrowFunction, KindDeleteExpression, KindTypeOfExpression, KindVoidExpression, KindAwaitExpression,
  KindPrefixUnaryExpression, KindPostfixUnaryExpression, KindBinaryExpression, KindConditionalExpression,
  KindTemplateExpression, KindYieldExpression, KindSpreadElement, KindClassExpression, KindOmittedExpression,
  KindExpressionWithTypeArguments, KindAsExpression, KindNonNullExpression, KindMetaProperty, KindSyntheticExpression,
  KindSatisfiesExpression, KindTemplateSpan, KindSemicolonClassElement, KindBlock, KindEmptyStatement,
  KindVariableStatement, KindExpressionStatement, KindIfStatement, KindDoStatement, KindWhileStatement,
  KindForStatement, KindForInStatement, KindForOfStatement, KindContinueStatement, KindBreakStatement,
  KindReturnStatement, KindWithStatement, KindSwitchStatement, KindLabeledStatement, KindThrowStatement,
  KindTryStatement, KindDebuggerStatement, KindVariableDeclaration, KindVariableDeclarationList,
  KindFunctionDeclaration, KindClassDeclaration, KindInterfaceDeclaration, KindTypeAliasDeclaration,
  KindEnumDeclaration, KindModuleDeclaration, KindModuleBlock, KindCaseBlock, KindNamespaceExportDeclaration,
  KindImportEqualsDeclaration, KindImportDeclaration, KindImportClause, KindNamespaceImport, KindNamedImports,
  KindImportSpecifier, KindExportAssignment, KindExportDeclaration, KindNamedExports, KindNamespaceExport,
  KindExportSpecifier, KindMissingDeclaration, KindExternalModuleReference, KindJsxElement, KindJsxSelfClosingElement,
  KindJsxOpeningElement, KindJsxClosingElement, KindJsxFragment, KindJsxOpeningFragment, KindJsxClosingFragment,
  KindJsxAttribute, KindJsxAttributes, KindJsxSpreadAttribute, KindJsxExpression, KindJsxNamespacedName, KindCaseClause,
  KindDefaultClause, KindHeritageClause, KindCatchClause, KindImportAttributes, KindImportAttribute,
  KindPropertyAssignment, KindShorthandPropertyAssignment, KindSpreadAssignment, KindEnumMember, KindSourceFile,
  KindJSDocTypeExpression, KindJSDocNameReference, KindJSDocAllType, KindJSDocNullableType, KindJSDocNonNullableType,
  KindJSDocOptionalType, KindJSDocVariadicType, KindJSDoc, KindJSDocText, KindJSDocTypeLiteral, KindJSDocSignature,
  KindJSDocLink, KindJSDocLinkCode, KindJSDocLinkPlain, KindJSDocUnknownTag, KindJSDocAugmentsTag,
  KindJSDocImplementsTag, KindJSDocDeprecatedTag, KindJSDocPublicTag, KindJSDocPrivateTag, KindJSDocProtectedTag,
  KindJSDocReadonlyTag, KindJSDocOverrideTag, KindJSDocCallbackTag, KindJSDocOverloadTag, KindJSDocParameterTag,
  KindJSDocReturnTag, KindJSDocThisTag, KindJSDocTypeTag, KindJSDocTemplateTag, KindJSDocTypedefTag, KindJSDocSeeTag,
  KindJSDocPropertyTag, KindJSDocThrowsTag, KindJSDocSatisfiesTag, KindJSDocImportTag, KindSyntaxList,
  KindJSTypeAliasDeclaration, KindJSImportDeclaration, KindNotEmittedStatement, KindPartiallyEmittedExpression,
  KindSyntheticReferenceExpression, KindNotEmittedTypeElement, KindCount,
  KindFirstCompoundAssignment = KindPlusEqualsToken, KindLastCompoundAssignment = KindCaretEqualsToken,
  KindFirstReservedWord = KindBreakKeyword, KindLastReservedWord = KindWithKeyword, KindFirstKeyword = KindBreakKeyword,
  KindLastKeyword = KindSourceKeyword, KindFirstFutureReservedWord = KindImplementsKeyword,
  KindLastFutureReservedWord = KindYieldKeyword, KindFirstTypeNode = KindTypePredicate,
  KindLastTypeNode = KindImportType,
  KindFirstToken = KindUnknown, KindLastToken = KindLastKeyword,
  KindFirstLiteralToken = KindNumericLiteral, KindLastLiteralToken = KindNoSubstitutionTemplateLiteral,
  KindFirstTemplateToken = KindNoSubstitutionTemplateLiteral, KindLastTemplateToken = KindTemplateTail,
  KindFirstStatement = KindVariableStatement, KindLastStatement = KindDebuggerStatement,
  KindFirstNode = KindQualifiedName, KindFirstJSDocNode = KindJSDocTypeExpression,
  KindLastJSDocNode = KindJSDocImportTag, KindFirstContextualKeyword = KindAbstractKeyword,
  KindLastContextualKeyword = KindSourceKeyword, KindFlowSwitchClauseData = 352, KindFlowReduceLabelData,
};
enum ModifierFlags : u32 {
  ModifierFlagsNone, ModifierFlagsPublic, ModifierFlagsPrivate, ModifierFlagsProtected = 4, ModifierFlagsReadonly = 8,
  ModifierFlagsOverride = 16, ModifierFlagsExport = 32, ModifierFlagsAbstract = 64, ModifierFlagsAmbient = 128,
  ModifierFlagsStatic = 256, ModifierFlagsAccessor = 512, ModifierFlagsAsync = 1024, ModifierFlagsDefault = 2048,
  ModifierFlagsConst = 4096, ModifierFlagsIn = 8192, ModifierFlagsOut = 16384, ModifierFlagsDecorator = 32768,
  ModifierFlagsDeprecated = 65536,
  ModifierFlagsAccessibilityModifier = (ModifierFlagsPublic | ModifierFlagsPrivate) | ModifierFlagsProtected,
  ModifierFlagsParameterPropertyModifier = (ModifierFlagsAccessibilityModifier | ModifierFlagsReadonly) |
      ModifierFlagsOverride,
  ModifierFlagsNonPublicAccessibilityModifier = ModifierFlagsPrivate | ModifierFlagsProtected,
  ModifierFlagsExportDefault = ModifierFlagsExport | ModifierFlagsDefault,
  ModifierFlagsAll = (ModifierFlagsExport | ModifierFlagsAmbient) | ModifierFlagsPublic | ModifierFlagsPrivate |
      ModifierFlagsProtected | ModifierFlagsStatic | ModifierFlagsReadonly | ModifierFlagsAbstract |
      ModifierFlagsAccessor | ModifierFlagsAsync | ModifierFlagsDefault | ModifierFlagsConst | ModifierFlagsDeprecated |
      ModifierFlagsOverride | ModifierFlagsIn | ModifierFlagsOut | ModifierFlagsDecorator,
  ModifierFlagsModifier = ModifierFlagsAll & ~ModifierFlagsDecorator,
  ModifierFlagsJavaScript = (ModifierFlagsExport | ModifierFlagsStatic) | ModifierFlagsAccessor | ModifierFlagsAsync |
      ModifierFlagsDefault,
};
enum NodeFlags : u32 {
  NodeFlagsNone, NodeFlagsLet, NodeFlagsConst, NodeFlagsUsing = 4, NodeFlagsReparsed = 8, NodeFlagsSynthesized = 16,
  NodeFlagsOptionalChain = 32, NodeFlagsExportContext = 64, NodeFlagsContainsThis = 128,
  NodeFlagsHasImplicitReturn = 256, NodeFlagsHasExplicitReturn = 512, NodeFlagsDisallowInContext = 1024,
  NodeFlagsYieldContext = 2048, NodeFlagsDecoratorContext = 4096, NodeFlagsAwaitContext = 8192,
  NodeFlagsDisallowConditionalTypesContext = 16384, NodeFlagsThisNodeHasError = 32768, NodeFlagsJavaScriptFile = 65536,
  NodeFlagsThisNodeOrAnySubNodesHasError = 131072, NodeFlagsHasAsyncFunctions = 262144,
  NodeFlagsPossiblyContainsDynamicImport = 524288, NodeFlagsPossiblyContainsImportMeta = 1048576,
  NodeFlagsHasJSDoc = 2097152, NodeFlagsJSDoc = 4194304, NodeFlagsAmbient = 8388608,
  NodeFlagsInWithStatement = 16777216, NodeFlagsJsonFile = 33554432,
  NodeFlagsClaimed = 67108864,
  NodeFlagsUnreachable = 134217728, NodeFlagsReparserTransformedLiteral = 268435456, NodeFlagsPlainName = 1073741824,
   NodeFlagsLazy = 536870912,
   NodeFlagsInConditionalOrMapped = 2147483648,
   NodeFlagsBlockScoped = (NodeFlagsLet |
      NodeFlagsConst) | NodeFlagsUsing,
  NodeFlagsConstant = NodeFlagsConst | NodeFlagsUsing, NodeFlagsAwaitUsing = NodeFlagsConst | NodeFlagsUsing,
  NodeFlagsReachabilityCheckFlags = NodeFlagsHasImplicitReturn | NodeFlagsHasExplicitReturn,
  NodeFlagsReachabilityAndEmitFlags = NodeFlagsReachabilityCheckFlags | NodeFlagsHasAsyncFunctions,
  NodeFlagsContextFlags = (NodeFlagsDisallowInContext | NodeFlagsDisallowConditionalTypesContext) |
      NodeFlagsYieldContext | NodeFlagsDecoratorContext | NodeFlagsAwaitContext | NodeFlagsJavaScriptFile |
      NodeFlagsInWithStatement | NodeFlagsAmbient,
  NodeFlagsTypeExcludesFlags = NodeFlagsYieldContext | NodeFlagsAwaitContext,
  NodeFlagsIdentifierIsInJSDocNamespace = NodeFlagsHasAsyncFunctions, NodeFlagsNestedNamespace = NodeFlagsOptionalChain,
};
enum OperatorPrecedence : int {
  OperatorPrecedenceComma, OperatorPrecedenceSpread, OperatorPrecedenceYield, OperatorPrecedenceAssignment,
  OperatorPrecedenceConditional, OperatorPrecedenceLogicalOR, OperatorPrecedenceLogicalAND, OperatorPrecedenceBitwiseOR,
  OperatorPrecedenceBitwiseXOR, OperatorPrecedenceBitwiseAND, OperatorPrecedenceEquality, OperatorPrecedenceRelational,
  OperatorPrecedenceShift, OperatorPrecedenceAdditive, OperatorPrecedenceMultiplicative,
  OperatorPrecedenceExponentiation, OperatorPrecedenceUnary, OperatorPrecedenceUpdate, OperatorPrecedenceLeftHandSide,
  OperatorPrecedenceOptionalChain, OperatorPrecedenceMember, OperatorPrecedencePrimary, OperatorPrecedenceParentheses,
  OperatorPrecedenceLowest = OperatorPrecedenceComma, OperatorPrecedenceHighest = OperatorPrecedenceParentheses,
  OperatorPrecedenceCoalesce = OperatorPrecedenceLogicalOR, OperatorPrecedenceInvalid = -1,
};
enum TypePrecedence : i32 {
  TypePrecedenceConditional, TypePrecedenceJSDoc, TypePrecedenceFunction, TypePrecedenceUnion,
  TypePrecedenceIntersection, TypePrecedenceTypeOperator, TypePrecedencePostfix, TypePrecedenceNonArray,
  TypePrecedenceLowest = TypePrecedenceConditional, TypePrecedenceHighest = TypePrecedenceNonArray,
};
enum SymbolFlags : u32 {
  SymbolFlagsNone, SymbolFlagsFunctionScopedVariable, SymbolFlagsBlockScopedVariable, SymbolFlagsProperty = 4,
  SymbolFlagsEnumMember = 8, SymbolFlagsFunction = 16, SymbolFlagsClass = 32, SymbolFlagsInterface = 64,
  SymbolFlagsConstEnum = 128, SymbolFlagsRegularEnum = 256, SymbolFlagsValueModule = 512,
  SymbolFlagsNamespaceModule = 1024, SymbolFlagsTypeLiteral = 2048, SymbolFlagsObjectLiteral = 4096,
  SymbolFlagsMethod = 8192, SymbolFlagsConstructor = 16384, SymbolFlagsGetAccessor = 32768,
  SymbolFlagsSetAccessor = 65536, SymbolFlagsSignature = 131072, SymbolFlagsTypeParameter = 262144,
  SymbolFlagsTypeAlias = 524288, SymbolFlagsExportValue = 1048576, SymbolFlagsAlias = 2097152,
  SymbolFlagsPrototype = 4194304, SymbolFlagsExportStar = 8388608, SymbolFlagsOptional = 16777216,
  SymbolFlagsTransient = 33554432, SymbolFlagsAssignment = 67108864, SymbolFlagsModuleExports = 134217728,
  SymbolFlagsConstEnumOnlyModule = 268435456, SymbolFlagsReplaceableByMethod = 536870912,
  SymbolFlagsGlobalLookup = 1073741824, SymbolFlagsNameProxy = 1073741824, SymbolFlagsOwn = 2147483648,
   SymbolFlagsAll = SymbolFlags(1073741823),
  SymbolFlagsEnum = SymbolFlagsRegularEnum | SymbolFlagsConstEnum,
  SymbolFlagsVariable = SymbolFlagsFunctionScopedVariable | SymbolFlagsBlockScopedVariable,
  SymbolFlagsValue = (SymbolFlagsVariable | SymbolFlagsProperty) | SymbolFlagsEnumMember | SymbolFlagsObjectLiteral |
      SymbolFlagsFunction | SymbolFlagsClass | SymbolFlagsEnum | SymbolFlagsValueModule | SymbolFlagsMethod |
      SymbolFlagsGetAccessor | SymbolFlagsSetAccessor,
  SymbolFlagsType = (SymbolFlagsClass | SymbolFlagsInterface) | SymbolFlagsEnum | SymbolFlagsEnumMember |
      SymbolFlagsTypeLiteral | SymbolFlagsTypeParameter | SymbolFlagsTypeAlias,
  SymbolFlagsNamespace = (SymbolFlagsValueModule | SymbolFlagsNamespaceModule) | SymbolFlagsEnum,
  SymbolFlagsModule = SymbolFlagsValueModule | SymbolFlagsNamespaceModule,
  SymbolFlagsAccessor = SymbolFlagsGetAccessor | SymbolFlagsSetAccessor,
  SymbolFlagsFunctionScopedVariableExcludes = SymbolFlagsValue & ~SymbolFlagsFunctionScopedVariable,
  SymbolFlagsBlockScopedVariableExcludes, SymbolFlagsParameterExcludes = SymbolFlagsValue,
  SymbolFlagsPropertyExcludes = SymbolFlagsValue & ~(SymbolFlagsProperty | SymbolFlagsAccessor),
  SymbolFlagsEnumMemberExcludes = SymbolFlagsValue | SymbolFlagsType,
  SymbolFlagsFunctionExcludes = SymbolFlagsValue & ~((SymbolFlagsFunction | SymbolFlagsValueModule) | SymbolFlagsClass),
  SymbolFlagsClassExcludes = (SymbolFlagsValue | SymbolFlagsType) & ~((SymbolFlagsValueModule | SymbolFlagsInterface) |
      SymbolFlagsFunction),
  SymbolFlagsInterfaceExcludes = SymbolFlagsType & ~(SymbolFlagsInterface | SymbolFlagsClass),
  SymbolFlagsRegularEnumExcludes = (SymbolFlagsValue | SymbolFlagsType) & ~(SymbolFlagsRegularEnum |
      SymbolFlagsValueModule),
  SymbolFlagsConstEnumExcludes = (SymbolFlagsValue | SymbolFlagsType) & ~SymbolFlagsConstEnum,
  SymbolFlagsValueModuleExcludes = SymbolFlagsValue & ~((SymbolFlagsFunction | SymbolFlagsClass) |
      SymbolFlagsRegularEnum | SymbolFlagsValueModule),
  SymbolFlagsNamespaceModuleExcludes = SymbolFlagsNone,
  SymbolFlagsMethodExcludes = SymbolFlagsValue & ~SymbolFlagsMethod,
  SymbolFlagsGetAccessorExcludes = SymbolFlagsValue & ~(SymbolFlagsSetAccessor | SymbolFlagsProperty),
  SymbolFlagsSetAccessorExcludes = SymbolFlagsValue & ~(SymbolFlagsGetAccessor | SymbolFlagsProperty),
  SymbolFlagsAccessorExcludes = SymbolFlagsValue & ~SymbolFlagsProperty,
  SymbolFlagsTypeParameterExcludes = SymbolFlagsType & ~SymbolFlagsTypeParameter,
  SymbolFlagsTypeAliasExcludes = SymbolFlagsType, SymbolFlagsAliasExcludes = SymbolFlagsAlias,
  SymbolFlagsModuleMember = (SymbolFlagsVariable | SymbolFlagsFunction) | SymbolFlagsClass | SymbolFlagsInterface |
      SymbolFlagsEnum | SymbolFlagsModule | SymbolFlagsTypeAlias | SymbolFlagsAlias,
  SymbolFlagsBlockScoped = (SymbolFlagsBlockScopedVariable | SymbolFlagsClass) | SymbolFlagsEnum,
  SymbolFlagsPropertyOrAccessor = SymbolFlagsProperty | SymbolFlagsAccessor,
  SymbolFlagsClassMember = (SymbolFlagsMethod | SymbolFlagsAccessor) | SymbolFlagsProperty,
  SymbolFlagsLateBindingContainer = (SymbolFlagsClass | SymbolFlagsInterface) | SymbolFlagsTypeLiteral |
      SymbolFlagsObjectLiteral | SymbolFlagsFunction,
};
enum TokenFlags : i32 {
  TokenFlagsNone, TokenFlagsPrecedingLineBreak, TokenFlagsPrecedingJSDocComment, TokenFlagsUnterminated = 4,
  TokenFlagsExtendedUnicodeEscape = 8, TokenFlagsScientific = 16, TokenFlagsOctal = 32, TokenFlagsHexSpecifier = 64,
  TokenFlagsBinarySpecifier = 128, TokenFlagsOctalSpecifier = 256, TokenFlagsContainsSeparator = 512,
  TokenFlagsUnicodeEscape = 1024, TokenFlagsContainsInvalidEscape = 2048, TokenFlagsHexEscape = 4096,
  TokenFlagsContainsLeadingZero = 8192, TokenFlagsContainsInvalidSeparator = 16384,
  TokenFlagsPrecedingJSDocLeadingAsterisks = 32768, TokenFlagsSingleQuote = 65536,
  TokenFlagsPrecedingJSDocWithSeeOrLink = 262144,
  TokenFlagsBinaryOrOctalSpecifier = TokenFlagsBinarySpecifier | TokenFlagsOctalSpecifier,
  TokenFlagsWithSpecifier = TokenFlagsHexSpecifier | TokenFlagsBinaryOrOctalSpecifier,
  TokenFlagsStringLiteralFlags = (TokenFlagsUnterminated | TokenFlagsHexEscape) | TokenFlagsUnicodeEscape |
      TokenFlagsExtendedUnicodeEscape | TokenFlagsContainsInvalidEscape | TokenFlagsSingleQuote,
  TokenFlagsNumericLiteralFlags = (TokenFlagsScientific | TokenFlagsOctal) | TokenFlagsContainsLeadingZero |
      TokenFlagsWithSpecifier | TokenFlagsContainsSeparator | TokenFlagsContainsInvalidSeparator,
  TokenFlagsTemplateLiteralLikeFlags = (TokenFlagsUnterminated | TokenFlagsHexEscape) | TokenFlagsUnicodeEscape |
      TokenFlagsExtendedUnicodeEscape | TokenFlagsContainsInvalidEscape,
  TokenFlagsRegularExpressionLiteralFlags = TokenFlagsUnterminated,
  TokenFlagsIsInvalid = (TokenFlagsOctal | TokenFlagsContainsLeadingZero) | TokenFlagsContainsInvalidSeparator |
      TokenFlagsContainsInvalidEscape,
};
enum OuterExpressionKinds : u16 {
  OEKParentheses = 1, OEKTypeAssertions, OEKNonNullAssertions = 4, OEKPartiallyEmittedExpressions = 8,
  OEKExpressionsWithTypeArguments = 16, OEKSatisfies = 32, OEKExcludeJSDocTypeAssertion = 64, OEKAssignments = 128,
  OEKComma = 256, OEKAssertions = (OEKTypeAssertions | OEKNonNullAssertions) | OEKSatisfies,
  OEKAll = (OEKParentheses | OEKAssertions) | OEKPartiallyEmittedExpressions | OEKExpressionsWithTypeArguments,
  OEKExpressionTypePassthrough = (OEKParentheses | OEKAssignments) | OEKComma,
};
enum FindAncestorResult : i32 { FindAncestorFalse, FindAncestorTrue, FindAncestorQuit };
enum JSDeclarationKind : int {
  JSDeclarationKindNone, JSDeclarationKindModuleExports, JSDeclarationKindExportsProperty,
  JSDeclarationKindThisProperty, JSDeclarationKindProperty, JSDeclarationKindObjectDefinePropertyValue,
  JSDeclarationKindObjectDefinePropertyExports,
};
enum ModuleInstanceState : i32 {
  ModuleInstanceStateUnknown, ModuleInstanceStateNonInstantiated, ModuleInstanceStateInstantiated,
  ModuleInstanceStateConstEnumOnly,
};
enum AccessKind : i32 { AccessKindRead, AccessKindWrite, AccessKindReadWrite };
enum CommentDirectiveKind : i32 {
  CommentDirectiveKindUnknown, CommentDirectiveKindExpectError, CommentDirectiveKindIgnore
};
enum FlowFlags : u32 {
  FlowFlagsUnreachable = 1, FlowFlagsStart, FlowFlagsBranchLabel = 4, FlowFlagsLoopLabel = 8, FlowFlagsAssignment = 16,
  FlowFlagsTrueCondition = 32, FlowFlagsFalseCondition = 64, FlowFlagsSwitchClause = 128, FlowFlagsArrayMutation = 256,
  FlowFlagsCall = 512, FlowFlagsReduceLabel = 1024, FlowFlagsReferenced = 2048, FlowFlagsShared = 4096,
  FlowFlagsNonNullish = 8192, FlowFlagsCondition = FlowFlagsTrueCondition | FlowFlagsFalseCondition,
};
enum FunctionFlags : u32 {
  FunctionFlagsNormal, FunctionFlagsGenerator, FunctionFlagsAsync, FunctionFlagsInvalid = 4,
  FunctionFlagsAsyncGenerator = FunctionFlagsAsync | FunctionFlagsGenerator,
};
enum CheckFlags : u32 {
  CheckFlagsNone, CheckFlagsInstantiated, CheckFlagsSyntheticProperty, CheckFlagsSyntheticMethod = 4,
  CheckFlagsReadonly = 8, CheckFlagsReadPartial = 16, CheckFlagsWritePartial = 32, CheckFlagsHasNonUniformType = 64,
  CheckFlagsHasLiteralType = 128, CheckFlagsContainsPublic = 256, CheckFlagsContainsProtected = 512,
  CheckFlagsContainsPrivate = 1024, CheckFlagsContainsWritePublic = 2048, CheckFlagsContainsWriteProtected = 4096,
  CheckFlagsContainsWritePrivate = 8192, CheckFlagsContainsStatic = 16384, CheckFlagsLate = 32768,
  CheckFlagsReverseMapped = 65536, CheckFlagsOptionalParameter = 131072, CheckFlagsRestParameter = 262144,
  CheckFlagsDeferredType = 524288, CheckFlagsHasNeverType = 1048576, CheckFlagsMapped = 2097152,
  CheckFlagsStripOptional = 4194304, CheckFlagsUnresolved = 8388608, CheckFlagsIsDiscriminantComputed = 16777216,
  CheckFlagsIsDiscriminant = 33554432, CheckFlagsIndexSymbol = 67108864, CheckFlagsMerged = 134217728,
   CheckFlagsUsed = 1 << 28, CheckFlagsUsedAsVariable = 1 << 29,
  CheckFlagsUsedAsTypeParameter = 1 << 30,
  CheckFlagsPlain = 1u << 31,
  CheckFlagsSynthetic = CheckFlagsSyntheticProperty |
      CheckFlagsSyntheticMethod,
  CheckFlagsNonUniformAndLiteral = CheckFlagsHasNonUniformType | CheckFlagsHasLiteralType,
  CheckFlagsPartial = CheckFlagsReadPartial | CheckFlagsWritePartial,
};
struct NodeVisitor; struct NodeVisitorHooks; struct SourceFileParseOptions; struct ExternalModuleIndicatorOptions;
struct Symbol; struct SymbolData; struct SymbolExtra; struct SymbolExtraArena; struct SymbolWithData; struct SymbolMap;
struct NodeIdGenerator; struct SymbolIdGenerator; struct HasFileNameImpl; struct AllAccessorDeclarations;
struct NodeFactoryHooks; struct NodeList; struct ModifierList; struct Node; struct MutableNode; struct NodeDefault;
struct NodeBase; struct PatternAmbientModule; struct CommentDirective; struct SourceFileMetaData;
struct CheckJsDirective; struct HasFileName; struct SourceFile; struct CommentRange;
struct FileReference; struct PragmaArgument; struct Pragma; struct Diagnostic;
struct DiagnosticsCollection; struct DiagnosticLocationKey; struct NodeFactory; struct StatementBase;
struct IterationStatementBase; struct ExpressionBase; struct UnaryExpressionBase; struct UpdateExpressionBase;
struct LeftHandSideExpressionBase; struct MemberExpressionBase; struct PrimaryExpressionBase; struct TypeNodeBase;
struct NodeWithTypeArgumentsBase; struct JSDocTypeBase; struct DeclarationBase; struct ExportableBase;
struct ModifiersBase; struct LocalsContainerBase; struct FlowNodeBase; struct CompositeBase; struct TypeSyntaxBase;
struct FunctionLikeBase; struct BodyBase; struct FunctionLikeWithBodyBase; struct ClassLikeBase;
struct LiteralLikeNodeBase; struct LiteralExpressionBase; struct TemplateLiteralLikeNodeBase; struct TypeElementBase;
struct ClassElementBase; struct NamedMemberBase; struct ObjectLiteralElementBase; struct AccessorDeclarationBase;
struct FunctionOrConstructorTypeNodeBase; struct UnionOrIntersectionTypeNodeBase; struct JSDocTagBase;
struct CaseOrDefaultClauseBase; struct JSDocCommentBase; struct Token; struct Identifier; struct PrivateIdentifier;
struct QualifiedName; struct ComputedPropertyName; struct Decorator; struct EmptyStatement; struct IfStatement;
struct DoStatement; struct WhileStatement; struct ForStatement; struct ForInOrOfStatement; struct BreakStatement;
struct ContinueStatement; struct ReturnStatement; struct WithStatement; struct SwitchStatement; struct CaseBlock;
struct CaseClause; struct DefaultClause; struct ThrowStatement; struct TryStatement; struct CatchClause;
struct DebuggerStatement; struct LabeledStatement; struct ExpressionStatement; struct Block; struct VariableStatement;
struct VariableDeclaration; struct VariableDeclarationList; struct BindingPattern; struct ParameterDeclaration;
struct BindingElement; struct MissingDeclaration; struct FunctionDeclaration; struct ClassDeclaration;
struct ClassExpression; struct HeritageClause; struct InterfaceDeclaration; struct TypeAliasDeclaration;
struct EnumMember; struct EnumDeclaration; struct ModuleBlock; struct NotEmittedStatement; struct NotEmittedTypeElement;
struct ImportDeclaration; struct ExternalModuleReference; struct NamespaceImport; struct NamedImports;
struct ExportAssignment; struct NamespaceExportDeclaration; struct NamespaceExport; struct NamedExports;
struct ExportSpecifier; struct CallSignatureDeclaration; struct ConstructSignatureDeclaration;
struct ConstructorDeclaration; struct GetAccessorDeclaration; struct SetAccessorDeclaration;
struct IndexSignatureDeclaration; struct MethodSignatureDeclaration; struct MethodDeclaration;
struct PropertySignatureDeclaration; struct PropertyDeclaration; struct SemicolonClassElement;
struct ClassStaticBlockDeclaration; struct OmittedExpression; struct KeywordExpression; struct StringLiteral;
struct NumericLiteral; struct BigIntLiteral; struct RegularExpressionLiteral; struct NoSubstitutionTemplateLiteral;
struct BinaryExpression; struct PrefixUnaryExpression; struct PostfixUnaryExpression; struct YieldExpression;
struct ArrowFunction; struct FunctionExpression; struct AsExpression; struct SatisfiesExpression;
struct ConditionalExpression; struct PropertyAccessExpression; struct ElementAccessExpression; struct CallExpression;
struct NewExpression; struct MetaProperty; struct NonNullExpression; struct SpreadElement; struct TemplateExpression;
struct TemplateSpan; struct TaggedTemplateExpression; struct ParenthesizedExpression; struct ArrayLiteralExpression;
struct ObjectLiteralExpression; struct SpreadAssignment; struct PropertyAssignment; struct ShorthandPropertyAssignment;
struct DeleteExpression; struct TypeOfExpression; struct VoidExpression; struct AwaitExpression; struct TypeAssertion;
struct KeywordTypeNode; struct UnionTypeNode; struct IntersectionTypeNode; struct ConditionalTypeNode;
struct TypeOperatorNode; struct InferTypeNode; struct ArrayTypeNode; struct IndexedAccessTypeNode;
struct TypeReferenceNode; struct ExpressionWithTypeArguments; struct LiteralTypeNode; struct ThisTypeNode;
struct TypePredicateNode; struct ImportAttribute; struct ImportAttributes; struct TypeQueryNode; struct MappedTypeNode;
struct TypeLiteralNode; struct TupleTypeNode; struct NamedTupleMember; struct OptionalTypeNode; struct RestTypeNode;
struct ParenthesizedTypeNode; struct FunctionTypeNode; struct ConstructorTypeNode; struct TemplateHead;
struct TemplateMiddle; struct TemplateTail; struct TemplateLiteralTypeNode; struct TemplateLiteralTypeSpan;
struct SyntheticExpression; struct PartiallyEmittedExpression; struct JsxElement; struct JsxAttributes;
struct JsxNamespacedName; struct JsxOpeningElement; struct JsxSelfClosingElement; struct JsxFragment;
struct JsxOpeningFragment; struct JsxClosingFragment; struct JsxAttribute; struct JsxSpreadAttribute;
struct JsxClosingElement; struct JsxExpression; struct JsxText; struct JSDoc; struct JSDocTypeExpression;
struct JSDocNonNullableType; struct JSDocNullableType; struct JSDocAllType; struct JSDocVariadicType;
struct JSDocOptionalType; struct JSDocTypeTag; struct JSDocUnknownTag; struct JSDocTemplateTag; struct JSDocReturnTag;
struct JSDocPublicTag; struct JSDocPrivateTag; struct JSDocProtectedTag; struct JSDocReadonlyTag;
struct JSDocOverrideTag; struct JSDocDeprecatedTag; struct JSDocSeeTag; struct JSDocImplementsTag;
struct JSDocAugmentsTag; struct JSDocSatisfiesTag; struct JSDocThrowsTag; struct JSDocThisTag; struct JSDocImportTag;
struct JSDocCallbackTag; struct JSDocOverloadTag; struct JSDocTypedefTag; struct JSDocSignature;
struct JSDocNameReference; struct ModuleDeclaration; struct ImportEqualsDeclaration; struct ExportDeclaration;
struct ImportTypeNode; struct ImportClause; struct ImportSpecifier; struct JSDocText; struct JSDocLink;
struct JSDocLinkPlain; struct JSDocLinkCode; struct TypeParameterDeclaration; struct SyntheticReferenceExpression;
struct JSDocTypeLiteral; struct JSDocParameterOrPropertyTag; struct FlowNode; struct FlowList;
struct FlowSwitchClauseData; struct FlowReduceLabelData; struct Anon1;
using NodeId = u32;
using SymbolId = u32;
using Visitor = Func<bool(Node*)>;
using StringLiteralLike = Node;
using SourceFileDataKey = u64;
using StatementList = NodeList;
using TypeParameterList = NodeList;
using Expression = Node;
using Statement = Node;
using TypeNode = Node;
using PropertyName = Node;
using Declaration = Node;

}
namespace JsNum {
struct PseudoBigInt;
using Number = double;

}
namespace Scanner {
enum RegularExpressionFlags : i32 {
  RegularExpressionFlagsNone, RegularExpressionFlagsHasIndices, RegularExpressionFlagsGlobal,
  RegularExpressionFlagsIgnoreCase = 4, RegularExpressionFlagsMultiline = 8, RegularExpressionFlagsDotAll = 16,
  RegularExpressionFlagsUnicode = 32, RegularExpressionFlagsUnicodeSets = 64, RegularExpressionFlagsSticky = 128,
  RegularExpressionFlagsAnyUnicodeMode = RegularExpressionFlagsUnicode | RegularExpressionFlagsUnicodeSets,
  RegularExpressionFlagsModifiers = (RegularExpressionFlagsIgnoreCase | RegularExpressionFlagsMultiline) |
      RegularExpressionFlagsDotAll,
};
enum ClassSetExpressionType : int {
  ClassSetExpressionTypeUnknown, ClassSetExpressionTypeClassUnion, ClassSetExpressionTypeClassIntersection,
  ClassSetExpressionTypeClassSubtraction,
};
enum IdentifierVariant : i32 { IdentifierVariantStandard, IdentifierVariantJSX, IdentifierVariantRegExpGroupName };
enum EscapeSequenceScanningFlags : i32 {
  EscapeSequenceScanningFlagsString = 1, EscapeSequenceScanningFlagsReportErrors,
  EscapeSequenceScanningFlagsRegularExpression = 4, EscapeSequenceScanningFlagsAnnexB = 8,
  EscapeSequenceScanningFlagsAnyUnicodeMode = 16, EscapeSequenceScanningFlagsAtomEscape = 32,
  EscapeSequenceScanningFlagsReportInvalidEscapeErrors = EscapeSequenceScanningFlagsRegularExpression |
      EscapeSequenceScanningFlagsReportErrors,
  EscapeSequenceScanningFlagsAllowExtendedUnicodeEscape = EscapeSequenceScanningFlagsString |
      EscapeSequenceScanningFlagsAnyUnicodeMode,
};
struct GroupNameReference; struct DecimalEscapeValue; struct RegExpParser; struct KeywordEntry; struct ScannerState;
struct Scanner; struct SkipTriviaOptions;
using ErrorCallback = Func<void(Message*, int, int, Slice<Any>)>;

}
namespace Parser {
enum JsdocState : i32 {
  JsdocStateBeginningOfLine, JsdocStateSawAsterisk, JsdocStateSavingComments, JsdocStateSavingBackticks
};
enum PropertyLikeParse : i32 {
  PropertyLikeParseProperty = 1, PropertyLikeParseParameter, PropertyLikeParseCallbackParameter = 4
};
enum ParsingContext : int {
  PCSourceElements, PCBlockStatements, PCSwitchClauses, PCSwitchClauseStatements, PCTypeMembers, PCClassMembers,
  PCEnumMembers, PCHeritageClauseElement, PCVariableDeclarations, PCObjectBindingElements, PCArrayBindingElements,
  PCArgumentExpressions, PCObjectLiteralMembers, PCJsxAttributes, PCJsxChildren, PCArrayLiteralMembers, PCParameters,
  PCJSDocParameters, PCRestProperties, PCTypeParameters, PCTypeArguments, PCTupleElementTypes, PCHeritageClauses,
  PCImportOrExportSpecifiers, PCImportAttributes, PCJSDocComment, PCCount,
};
enum JsdocScannerInfo : u8 {
  JsdocScannerInfoHasJSDoc = 1, JsdocScannerInfoHasSeeOrLink = 4
};
enum ParseFlags : u32 {
  ParseFlagsNone, ParseFlagsYield, ParseFlagsAwait, ParseFlagsType = 4, ParseFlagsIgnoreMissingOpenBrace = 16,
};
struct JSDocInfo;
struct Parser;
struct ParserState;
using ParsingContexts = int;

}
namespace Vfs {
struct FS;
struct Entries;

}
namespace VfsMatch {
enum Usage : i8 { UsageFiles, UsageDirectories, UsageExclude };
enum ComponentKind : int { KindLiteral, KindWildcard, KindDoubleAsterisk };
enum SegmentKind : int { SegLiteral, SegStar, SegQuestion };
struct GlobPattern; struct Component; struct Segment; struct GlobMatcher; struct MatchedFile;
struct MatchedDirectory; struct Directory; struct DirectoryReader;

}
namespace Glob {
struct Element;

}
namespace Semver {
struct VersionRange; struct Version;

}
namespace PackageJson {
enum JSONValueType : i8 {
  JSONValueTypeNotPresent, JSONValueTypeNull, JSONValueTypeString, JSONValueTypeNumber, JSONValueTypeBoolean,
  JSONValueTypeArray, JSONValueTypeObject,
};
struct PackageJson; struct DiagnosticAndArgs; struct VersionPaths;
struct InfoCacheEntry; struct JSONValue;
struct HeaderFields; struct PathFields; struct DependencyFields; struct Fields;

}
namespace Module {
enum NodeResolutionFeatures : i32 {
  NodeResolutionFeaturesImports = 1, NodeResolutionFeaturesSelfName, NodeResolutionFeaturesExports = 4,
  NodeResolutionFeaturesExportsPatternTrailers = 8, NodeResolutionFeaturesImportsPatternRoot = 16,
  NodeResolutionFeaturesNone = 0,
  NodeResolutionFeaturesAll = (NodeResolutionFeaturesImports | NodeResolutionFeaturesSelfName) |
      NodeResolutionFeaturesExports | NodeResolutionFeaturesExportsPatternTrailers |
      NodeResolutionFeaturesImportsPatternRoot,
  NodeResolutionFeaturesNode16Default = (NodeResolutionFeaturesImports | NodeResolutionFeaturesSelfName) |
      NodeResolutionFeaturesExports | NodeResolutionFeaturesExportsPatternTrailers,
  NodeResolutionFeaturesNodeNextDefault = NodeResolutionFeaturesAll,
  NodeResolutionFeaturesBundlerDefault = (NodeResolutionFeaturesImports | NodeResolutionFeaturesSelfName) |
      NodeResolutionFeaturesExports | NodeResolutionFeaturesExportsPatternTrailers |
      NodeResolutionFeaturesImportsPatternRoot,
};
enum Extensions : i32 {
  ExtensionsTypeScript = 1, ExtensionsJavaScript, ExtensionsDeclaration = 4, ExtensionsJson = 8,
  ExtensionsImplementationFiles = ExtensionsTypeScript | ExtensionsJavaScript,
};
struct ModuleResolutionCacheKey; struct TypeRefDirectiveResolutionCacheKey; struct Resolved;
struct ResolutionCandidate; struct Tracer; struct DiagAndArgs; struct ResolutionState; struct DefaultResolver;
struct ParsedPatterns;
struct ModeAwareCacheKey; struct PackageId; struct ResolvedModule; struct ResolvedTypeReferenceDirective;
template <class T> using ModeAwareCache = HashMap<ModeAwareCacheKey, T>;

}
namespace OutputPaths {
struct OutputPathsHost;
struct OutputPaths;
struct ForceEmitPaths;

}
namespace TsOptions {
enum CommandLineOptionPathKind : u8 {
  CommandLineOptionPathKindNone, CommandLineOptionPathKindFile, CommandLineOptionPathKindDirectory,
  CommandLineOptionPathKindFileOrDirectory, CommandLineOptionPathKindSourceMapLocation,
  CommandLineOptionPathKindFileSpec, CommandLineOptionPathKindPathPattern, CommandLineOptionPathKindResolvedPathPattern,
  CommandLineOptionPathKindConfigLocator,
};
struct CommandLineOptionKind; struct CommandLineOption; struct CommandLineParser;
struct NameMap; struct ParsedCommandLine; struct SourceOutputAndProjectReference; struct ParsedOptions;
struct ExtendsResult; struct ConfigFileSpecs; struct ExtendedConfigCache; struct ExtendedConfigCacheEntry;
struct ParsedTsconfig; struct ParsedCompilerOptions; struct TsConfigSourceFile; struct JsonConversionNotifier;
struct CommandLineOptionNameMap;
using UnresolvedCompilerOptionPaths = HashMap<Str, Any>;

}
namespace Binder {
enum ContainerFlags : i32 {
  ContainerFlagsNone, ContainerFlagsIsContainer, ContainerFlagsIsBlockScopedContainer,
  ContainerFlagsIsControlFlowContainer = 4, ContainerFlagsIsFunctionLike = 8, ContainerFlagsIsFunctionExpression = 16,
  ContainerFlagsIsInterface = 64,
  ContainerFlagsIsObjectLiteralOrClassExpressionMethodOrAccessor = 128, ContainerFlagsIsThisContainer = 256,
  ContainerFlagsPropagatesThisKeyword = 512,
};
struct ExpandoAssignmentInfo;
struct Binder; struct ActiveLabel; struct NameResolver;

}
namespace Evaluator {
struct Result;
using Evaluator = Func<Result(Node*, Node*)>;

}
namespace Symlinks {
struct KnownSymlinks;

}
namespace ModuleSpecifiers {
enum NodeModulesPathParseState : u8 {
  NodeModulesPathParseStateBeforeNodeModules, NodeModulesPathParseStateNodeModules, NodeModulesPathParseStateScope,
  NodeModulesPathParseStatePackageContent,
};
enum ModuleSpecifierEnding : u8 {
  ModuleSpecifierEndingMinimal, ModuleSpecifierEndingIndex, ModuleSpecifierEndingJsExtension,
  ModuleSpecifierEndingTsExtension,
};
enum MatchingMode : u8 { MatchingModeExact, MatchingModeDirectory, MatchingModePattern };
struct NodeModulePathParts; struct AmbientModuleInfo;
struct Info; struct PkgJsonDirAttemptResult; struct SpecPair; struct ModuleSpecifiersResult; struct ModulePath;

}
namespace Nodebuilder {
enum Flags : u32 {
  FlagsNone, FlagsNoTruncation, FlagsWriteArrayAsGenericType, FlagsGenerateNamesForShadowedTypeParams = 4,
  FlagsUseStructuralFallback = 8, FlagsForbidIndexedAccessSymbolReferences = 16, FlagsUseFullyQualifiedType = 64,
  FlagsWriteTypeParametersInQualifiedName = 512, FlagsMultilineObjectLiterals = 1024,
  FlagsWriteClassExpressionAsTypeLiteral = 2048, FlagsUseTypeOfFunction = 4096,
  FlagsUseAliasDefinedOutsideCurrentScope = 16384, FlagsNoTypeReduction = 536870912,
  FlagsAllowThisInObjectLiteral = 32768, FlagsAllowQualifiedNameInPlaceOfIdentifier = 65536,
  FlagsAllowAnonymousIdentifier = 131072, FlagsAllowEmptyUnionOrIntersection = 262144, FlagsAllowEmptyTuple = 524288,
  FlagsAllowUniqueESSymbolType = 1048576, FlagsAllowEmptyIndexInfoType = 2097152,
  FlagsAllowNodeModulesRelativePaths = 67108864,
  FlagsIgnoreErrors = (FlagsAllowThisInObjectLiteral | FlagsAllowQualifiedNameInPlaceOfIdentifier) |
      FlagsAllowAnonymousIdentifier | FlagsAllowEmptyUnionOrIntersection | FlagsAllowEmptyTuple |
      FlagsAllowEmptyIndexInfoType | FlagsAllowNodeModulesRelativePaths,
  FlagsInObjectTypeLiteral = 4194304, FlagsInInitialEntityName = 16777216,
};
enum InternalFlags : i32 {
  InternalFlagsNone, InternalFlagsWriteComputedProps, InternalFlagsNoSyntacticPrinter,
  InternalFlagsDoNotIncludeSymbolChain = 4, InternalFlagsAllowUnresolvedNames = 8,
};
struct SymbolTracker;

}
namespace Printer {
enum SymbolAccessibility : i32 {
  SymbolAccessibilityAccessible, SymbolAccessibilityNotAccessible, SymbolAccessibilityCannotBeNamed,
  SymbolAccessibilityNotResolved,
};
struct EmitContext;
struct SymbolAccessibilityResult;
struct TypePrinter;

}
namespace PseudoChecker {
enum PseudoTypeKind : i16 {
  PseudoTypeKindDirect, PseudoTypeKindInferred, PseudoTypeKindNoResult, PseudoTypeKindMaybeConstLocation,
  PseudoTypeKindUnion, PseudoTypeKindUndefined, PseudoTypeKindNull, PseudoTypeKindAny, PseudoTypeKindString,
  PseudoTypeKindNumber, PseudoTypeKindBigInt, PseudoTypeKindBoolean, PseudoTypeKindFalse, PseudoTypeKindTrue,
  PseudoTypeKindSingleCallSignature, PseudoTypeKindTuple, PseudoTypeKindObjectLiteral, PseudoTypeKindStringLiteral,
  PseudoTypeKindNumericLiteral, PseudoTypeKindBigIntLiteral,
};
enum PseudoObjectElementKind : i8 {
  PseudoObjectElementKindMethod, PseudoObjectElementKindPropertyAssignment, PseudoObjectElementKindSetAccessor,
  PseudoObjectElementKindGetAccessor,
};
struct PseudoType; struct PseudoTypeDirect;
struct PseudoTypeInferred; struct PseudoTypeNoResult; struct PseudoTypeMaybeConstLocation; struct PseudoTypeUnion;
struct PseudoParameter; struct PseudoTypeSingleCallSignature; struct PseudoTypeTuple; struct PseudoObjectElement;
 struct PseudoObjectMethod; struct PseudoPropertyAssignment; struct PseudoSetAccessor;
struct PseudoGetAccessor; struct PseudoTypeObjectLiteral; struct PseudoTypeLiteral; struct PseudoChecker;

}
namespace Checker {
enum AssignmentKind : i32 { AssignmentKindNone, AssignmentKindDefinite, AssignmentKindCompound };
enum CheckMode : u32 {
  CheckModeNormal, CheckModeContextual, CheckModeInferential, CheckModeSkipContextSensitive = 4,
  CheckModeSkipGenericFunctions = 8, CheckModeIsForSignatureHelp = 16, CheckModeRestBindingElement = 32,
  CheckModeTypeOnly = 64, CheckModeForceTuple = 128,
};
enum TypeSystemPropertyName : i32 {
  TypeSystemPropertyNameType, TypeSystemPropertyNameResolvedBaseConstructorType, TypeSystemPropertyNameDeclaredType,
  TypeSystemPropertyNameResolvedReturnType, TypeSystemPropertyNameResolvedBaseConstraint,
  TypeSystemPropertyNameResolvedTypeArguments, TypeSystemPropertyNameResolvedBaseTypes, TypeSystemPropertyNameWriteType,
  TypeSystemPropertyNameInitializerIsUndefined, TypeSystemPropertyNameAliasTarget,
};
enum WideningKind : i32 {
  WideningKindNormal, WideningKindFunctionReturn, WideningKindGeneratorNext, WideningKindGeneratorYield
};
enum CachedTypeKind : i32 {
  CachedTypeKindLiteralUnionBaseType, CachedTypeKindIndexType, CachedTypeKindStringIndexType,
  CachedTypeKindEquivalentBaseType, CachedTypeKindApparentType, CachedTypeKindAwaitedType,
  CachedTypeKindEvolvingArrayType, CachedTypeKindArrayLiteralType, CachedTypeKindPermissiveInstantiation,
  CachedTypeKindRestrictiveInstantiation, CachedTypeKindRestrictiveTypeParameter, CachedTypeKindIndexedAccessForReading,
  CachedTypeKindIndexedAccessForWriting, CachedTypeKindWidened, CachedTypeKindRegularObjectLiteral,
  CachedTypeKindPromisedTypeOfPromise, CachedTypeKindDefaultOnlyType, CachedTypeKindSyntheticType,
  CachedTypeKindDecoratorContext, CachedTypeKindDecoratorContextStatic, CachedTypeKindDecoratorContextPrivate,
  CachedTypeKindDecoratorContextPrivateStatic, CachedTypeKindNonDistributedConditionalType,
  CachedTypeKindSimplifiedConditionalTypeForReading, CachedTypeKindSimplifiedConditionalTypeForWriting,
  CachedTypeKindUnionOfItsTypes,
};
enum InferenceFlags : u32 {
  InferenceFlagsNone, InferenceFlagsNoDefault, InferenceFlagsAnyDefault, InferenceFlagsSkippedGenericFunction = 4,
  InferenceFlagsNoConstraintChecks = 8,
};
enum InferencePriority : i32 {
  InferencePriorityNone, InferencePriorityNakedTypeVariable, InferencePrioritySpeculativeTuple,
  InferencePrioritySubstituteSource = 4, InferencePriorityHomomorphicMappedType = 8,
  InferencePriorityPartialHomomorphicMappedType = 16, InferencePriorityMappedTypeConstraint = 32,
  InferencePriorityContravariantConditional = 64, InferencePriorityReturnType = 128,
  InferencePriorityLiteralKeyof = 256, InferencePriorityNoConstraints = 512, InferencePriorityAlwaysStrict = 1024,
  InferencePriorityMaxValue = 2048, InferencePriorityCircularity = -1,
  InferencePriorityPriorityImpliesCombination = (InferencePriorityReturnType | InferencePriorityMappedTypeConstraint) |
      InferencePriorityLiteralKeyof,
};
enum DeclarationMeaning : u32 {
  DeclarationMeaningGetAccessor = 1, DeclarationMeaningSetAccessor, DeclarationMeaningPropertyAssignment = 4,
  DeclarationMeaningMethod = 8,
  DeclarationMeaningGetOrSetAccessor = DeclarationMeaningGetAccessor | DeclarationMeaningSetAccessor,
};
enum DeclarationSpaces : i32 {
  DeclarationSpacesNone, DeclarationSpacesExportValue, DeclarationSpacesExportType,
  DeclarationSpacesExportNamespace = 4,
};
enum IntrinsicTypeKind : i32 {
  IntrinsicTypeKindUnknown, IntrinsicTypeKindUppercase, IntrinsicTypeKindLowercase, IntrinsicTypeKindCapitalize,
  IntrinsicTypeKindUncapitalize, IntrinsicTypeKindNoInfer,
};
enum MappedTypeModifiers : u32 {
  MappedTypeModifiersIncludeReadonly = 1, MappedTypeModifiersExcludeReadonly, MappedTypeModifiersIncludeOptional = 4,
  MappedTypeModifiersExcludeOptional = 8,
};
enum MappedTypeNameTypeKind : i32 {
  MappedTypeNameTypeKindNone, MappedTypeNameTypeKindFiltering, MappedTypeNameTypeKindRemapping
};
enum ReferenceHint : i32 {
  ReferenceHintIdentifier, ReferenceHintProperty, ReferenceHintExportAssignment,
  ReferenceHintExportImportEquals, ReferenceHintExportSpecifier, ReferenceHintDecorator,
};
enum TypeFacts : u32 {
  TypeFactsNone, TypeFactsTypeofEQString, TypeFactsTypeofEQNumber, TypeFactsTypeofEQBigInt = 4,
  TypeFactsTypeofEQBoolean = 8, TypeFactsTypeofEQSymbol = 16, TypeFactsTypeofEQObject = 32,
  TypeFactsTypeofEQFunction = 64, TypeFactsTypeofEQHostObject = 128, TypeFactsTypeofNEString = 256,
  TypeFactsTypeofNENumber = 512, TypeFactsTypeofNEBigInt = 1024, TypeFactsTypeofNEBoolean = 2048,
  TypeFactsTypeofNESymbol = 4096, TypeFactsTypeofNEObject = 8192, TypeFactsTypeofNEFunction = 16384,
  TypeFactsTypeofNEHostObject = 32768, TypeFactsEQUndefined = 65536, TypeFactsEQNull = 131072,
  TypeFactsEQUndefinedOrNull = 262144, TypeFactsNEUndefined = 524288, TypeFactsNENull = 1048576,
  TypeFactsNEUndefinedOrNull = 2097152, TypeFactsTruthy = 4194304, TypeFactsFalsy = 8388608,
  TypeFactsIsUndefined = 16777216, TypeFactsIsNull = 33554432,
  TypeFactsIsUndefinedOrNull = TypeFactsIsUndefined | TypeFactsIsNull, TypeFactsAll = TypeFacts(134217727),
  TypeFactsBaseStringStrictFacts = (TypeFactsTypeofEQString | TypeFactsTypeofNENumber) | TypeFactsTypeofNEBigInt |
      TypeFactsTypeofNEBoolean | TypeFactsTypeofNESymbol | TypeFactsTypeofNEObject | TypeFactsTypeofNEFunction |
      TypeFactsTypeofNEHostObject | TypeFactsNEUndefined | TypeFactsNENull | TypeFactsNEUndefinedOrNull,
  TypeFactsBaseStringFacts = (TypeFactsBaseStringStrictFacts | TypeFactsEQUndefined) | TypeFactsEQNull |
      TypeFactsEQUndefinedOrNull | TypeFactsFalsy,
  TypeFactsStringStrictFacts = (TypeFactsBaseStringStrictFacts | TypeFactsTruthy) | TypeFactsFalsy,
  TypeFactsStringFacts = TypeFactsBaseStringFacts | TypeFactsTruthy,
  TypeFactsEmptyStringStrictFacts = TypeFactsBaseStringStrictFacts | TypeFactsFalsy,
  TypeFactsEmptyStringFacts = TypeFactsBaseStringFacts,
  TypeFactsNonEmptyStringStrictFacts = TypeFactsBaseStringStrictFacts | TypeFactsTruthy,
  TypeFactsNonEmptyStringFacts = TypeFactsBaseStringFacts | TypeFactsTruthy,
  TypeFactsBaseNumberStrictFacts = (TypeFactsTypeofEQNumber | TypeFactsTypeofNEString) | TypeFactsTypeofNEBigInt |
      TypeFactsTypeofNEBoolean | TypeFactsTypeofNESymbol | TypeFactsTypeofNEObject | TypeFactsTypeofNEFunction |
      TypeFactsTypeofNEHostObject | TypeFactsNEUndefined | TypeFactsNENull | TypeFactsNEUndefinedOrNull,
  TypeFactsBaseNumberFacts = (TypeFactsBaseNumberStrictFacts | TypeFactsEQUndefined) | TypeFactsEQNull |
      TypeFactsEQUndefinedOrNull | TypeFactsFalsy,
  TypeFactsNumberStrictFacts = (TypeFactsBaseNumberStrictFacts | TypeFactsTruthy) | TypeFactsFalsy,
  TypeFactsNumberFacts = TypeFactsBaseNumberFacts | TypeFactsTruthy,
  TypeFactsZeroNumberStrictFacts = TypeFactsBaseNumberStrictFacts | TypeFactsFalsy,
  TypeFactsZeroNumberFacts = TypeFactsBaseNumberFacts,
  TypeFactsNonZeroNumberStrictFacts = TypeFactsBaseNumberStrictFacts | TypeFactsTruthy,
  TypeFactsNonZeroNumberFacts = TypeFactsBaseNumberFacts | TypeFactsTruthy,
  TypeFactsBaseBigIntStrictFacts = (TypeFactsTypeofEQBigInt | TypeFactsTypeofNEString) | TypeFactsTypeofNENumber |
      TypeFactsTypeofNEBoolean | TypeFactsTypeofNESymbol | TypeFactsTypeofNEObject | TypeFactsTypeofNEFunction |
      TypeFactsTypeofNEHostObject | TypeFactsNEUndefined | TypeFactsNENull | TypeFactsNEUndefinedOrNull,
  TypeFactsBaseBigIntFacts = (TypeFactsBaseBigIntStrictFacts | TypeFactsEQUndefined) | TypeFactsEQNull |
      TypeFactsEQUndefinedOrNull | TypeFactsFalsy,
  TypeFactsBigIntStrictFacts = (TypeFactsBaseBigIntStrictFacts | TypeFactsTruthy) | TypeFactsFalsy,
  TypeFactsBigIntFacts = TypeFactsBaseBigIntFacts | TypeFactsTruthy,
  TypeFactsZeroBigIntStrictFacts = TypeFactsBaseBigIntStrictFacts | TypeFactsFalsy,
  TypeFactsZeroBigIntFacts = TypeFactsBaseBigIntFacts,
  TypeFactsNonZeroBigIntStrictFacts = TypeFactsBaseBigIntStrictFacts | TypeFactsTruthy,
  TypeFactsNonZeroBigIntFacts = TypeFactsBaseBigIntFacts | TypeFactsTruthy,
  TypeFactsBaseBooleanStrictFacts = (TypeFactsTypeofEQBoolean | TypeFactsTypeofNEString) | TypeFactsTypeofNENumber |
      TypeFactsTypeofNEBigInt | TypeFactsTypeofNESymbol | TypeFactsTypeofNEObject | TypeFactsTypeofNEFunction |
      TypeFactsTypeofNEHostObject | TypeFactsNEUndefined | TypeFactsNENull | TypeFactsNEUndefinedOrNull,
  TypeFactsBaseBooleanFacts = (TypeFactsBaseBooleanStrictFacts | TypeFactsEQUndefined) | TypeFactsEQNull |
      TypeFactsEQUndefinedOrNull | TypeFactsFalsy,
  TypeFactsBooleanStrictFacts = (TypeFactsBaseBooleanStrictFacts | TypeFactsTruthy) | TypeFactsFalsy,
  TypeFactsBooleanFacts = TypeFactsBaseBooleanFacts | TypeFactsTruthy,
  TypeFactsFalseStrictFacts = TypeFactsBaseBooleanStrictFacts | TypeFactsFalsy,
  TypeFactsFalseFacts = TypeFactsBaseBooleanFacts,
  TypeFactsTrueStrictFacts = TypeFactsBaseBooleanStrictFacts | TypeFactsTruthy,
  TypeFactsTrueFacts = TypeFactsBaseBooleanFacts | TypeFactsTruthy,
  TypeFactsSymbolStrictFacts = (TypeFactsTypeofEQSymbol | TypeFactsTypeofNEString) | TypeFactsTypeofNENumber |
      TypeFactsTypeofNEBigInt | TypeFactsTypeofNEBoolean | TypeFactsTypeofNEObject | TypeFactsTypeofNEFunction |
      TypeFactsTypeofNEHostObject | TypeFactsNEUndefined | TypeFactsNENull | TypeFactsNEUndefinedOrNull |
      TypeFactsTruthy,
  TypeFactsSymbolFacts = (TypeFactsSymbolStrictFacts | TypeFactsEQUndefined) | TypeFactsEQNull |
      TypeFactsEQUndefinedOrNull | TypeFactsFalsy,
  TypeFactsObjectStrictFacts = (TypeFactsTypeofEQObject | TypeFactsTypeofEQHostObject) | TypeFactsTypeofNEString |
      TypeFactsTypeofNENumber | TypeFactsTypeofNEBigInt | TypeFactsTypeofNEBoolean | TypeFactsTypeofNESymbol |
      TypeFactsTypeofNEFunction | TypeFactsNEUndefined | TypeFactsNENull | TypeFactsNEUndefinedOrNull | TypeFactsTruthy,
  TypeFactsObjectFacts = (TypeFactsObjectStrictFacts | TypeFactsEQUndefined) | TypeFactsEQNull |
      TypeFactsEQUndefinedOrNull | TypeFactsFalsy,
  TypeFactsFunctionStrictFacts = (TypeFactsTypeofEQFunction | TypeFactsTypeofEQHostObject) | TypeFactsTypeofNEString |
      TypeFactsTypeofNENumber | TypeFactsTypeofNEBigInt | TypeFactsTypeofNEBoolean | TypeFactsTypeofNESymbol |
      TypeFactsTypeofNEObject | TypeFactsNEUndefined | TypeFactsNENull | TypeFactsNEUndefinedOrNull | TypeFactsTruthy,
  TypeFactsFunctionFacts = (TypeFactsFunctionStrictFacts | TypeFactsEQUndefined) | TypeFactsEQNull |
      TypeFactsEQUndefinedOrNull | TypeFactsFalsy,
  TypeFactsVoidFacts = (TypeFactsTypeofNEString | TypeFactsTypeofNENumber) | TypeFactsTypeofNEBigInt |
      TypeFactsTypeofNEBoolean | TypeFactsTypeofNESymbol | TypeFactsTypeofNEObject | TypeFactsTypeofNEFunction |
      TypeFactsTypeofNEHostObject | TypeFactsEQUndefined | TypeFactsEQUndefinedOrNull | TypeFactsNENull |
      TypeFactsFalsy,
  TypeFactsUndefinedFacts = (TypeFactsTypeofNEString | TypeFactsTypeofNENumber) | TypeFactsTypeofNEBigInt |
      TypeFactsTypeofNEBoolean | TypeFactsTypeofNESymbol | TypeFactsTypeofNEObject | TypeFactsTypeofNEFunction |
      TypeFactsTypeofNEHostObject | TypeFactsEQUndefined | TypeFactsEQUndefinedOrNull | TypeFactsNENull |
      TypeFactsFalsy | TypeFactsIsUndefined,
  TypeFactsNullFacts = (TypeFactsTypeofEQObject | TypeFactsTypeofNEString) | TypeFactsTypeofNENumber |
      TypeFactsTypeofNEBigInt | TypeFactsTypeofNEBoolean | TypeFactsTypeofNESymbol | TypeFactsTypeofNEFunction |
      TypeFactsTypeofNEHostObject | TypeFactsEQNull | TypeFactsEQUndefinedOrNull | TypeFactsNEUndefined |
      TypeFactsFalsy | TypeFactsIsNull,
  TypeFactsEmptyObjectStrictFacts = TypeFactsAll & ~((TypeFactsEQUndefined | TypeFactsEQNull) |
      TypeFactsEQUndefinedOrNull | TypeFactsIsUndefinedOrNull),
  TypeFactsEmptyObjectFacts = TypeFactsAll & ~TypeFactsIsUndefinedOrNull,
  TypeFactsUnknownFacts = TypeFactsAll & ~TypeFactsIsUndefinedOrNull,
  TypeFactsAllTypeofNE = (TypeFactsTypeofNEString | TypeFactsTypeofNENumber) | TypeFactsTypeofNEBigInt |
      TypeFactsTypeofNEBoolean | TypeFactsTypeofNESymbol | TypeFactsTypeofNEObject | TypeFactsTypeofNEFunction |
      TypeFactsNEUndefined,
  TypeFactsOrFactsMask = TypeFactsTypeofEQFunction | TypeFactsTypeofNEObject,
  TypeFactsAndFactsMask = TypeFactsAll & ~TypeFactsOrFactsMask,
};
enum IterationUse : u32 {
  IterationUseAllowsSyncIterablesFlag = 1, IterationUseAllowsAsyncIterablesFlag, IterationUseAllowsStringInputFlag = 4,
  IterationUseForOfFlag = 8, IterationUseYieldStarFlag = 16, IterationUseSpreadFlag = 32,
  IterationUseDestructuringFlag = 64, IterationUsePossiblyOutOfBounds = 128,
  IterationUseElement = IterationUseAllowsSyncIterablesFlag,
  IterationUseSpread = IterationUseAllowsSyncIterablesFlag | IterationUseSpreadFlag,
  IterationUseDestructuring = IterationUseAllowsSyncIterablesFlag | IterationUseDestructuringFlag,
  IterationUseForOf = (IterationUseAllowsSyncIterablesFlag | IterationUseAllowsStringInputFlag) | IterationUseForOfFlag,
  IterationUseForAwaitOf = (IterationUseAllowsSyncIterablesFlag | IterationUseAllowsAsyncIterablesFlag) |
      IterationUseAllowsStringInputFlag | IterationUseForOfFlag,
  IterationUseYieldStar = IterationUseAllowsSyncIterablesFlag | IterationUseYieldStarFlag,
  IterationUseAsyncYieldStar = (IterationUseAllowsSyncIterablesFlag | IterationUseAllowsAsyncIterablesFlag) |
      IterationUseYieldStarFlag,
  IterationUseGeneratorReturnType = IterationUseAllowsSyncIterablesFlag, IterationUseAsyncGeneratorReturnType,
  IterationUseCacheFlags = (IterationUseAllowsSyncIterablesFlag | IterationUseAllowsAsyncIterablesFlag) |
      IterationUseForOfFlag,
};
enum IterationTypeKind : i32 { IterationTypeKindYield, IterationTypeKindReturn, IterationTypeKindNext };
enum UnusedKind : i32 { UnusedKindLocal, UnusedKindParameter };
enum PredicateSemantics : u32 {
  PredicateSemanticsNone, PredicateSemanticsAlways, PredicateSemanticsNever, PredicateSemanticsSometimes,
};
enum ThisAssignmentDeclarationKind : i32 {
  ThisAssignmentDeclarationNone, ThisAssignmentDeclarationTyped, ThisAssignmentDeclarationConstructor,
  ThisAssignmentDeclarationMethod,
};
enum UnionReduction : i32 { UnionReductionNone, UnionReductionLiteral, UnionReductionSubtype };
enum IntersectionFlags : u32 {
  IntersectionFlagsNone, IntersectionFlagsNoSupertypeReduction, IntersectionFlagsNoConstraintReduction
};
enum PropertyNameNodeKind : int {
  PropertyNameNodeKindIdentifier, PropertyNameNodeKindNumericLiteral, PropertyNameNodeKindStringLiteral
};
enum JsxFlags : u32 { JsxFlagsNone, JsxFlagsIntrinsicNamedElement, JsxFlagsIntrinsicIndexedElement };
enum JsxReferenceKind : i32 { JsxReferenceKindComponent, JsxReferenceKindFunction, JsxReferenceKindMixed };
enum TypeMapperKind : u8 {
  TypeMapperKindUnknown, TypeMapperKindSimple, TypeMapperKindArray, TypeMapperKindArrayToSingle, TypeMapperKindDeferred,
  TypeMapperKindFunction, TypeMapperKindMerged, TypeMapperKindComposite, TypeMapperKindInference,
};
enum SignatureCheckMode : u32 {
  SignatureCheckModeNone, SignatureCheckModeBivariantCallback, SignatureCheckModeStrictCallback,
  SignatureCheckModeIgnoreReturnTypes = 4, SignatureCheckModeStrictArity = 8, SignatureCheckModeStrictTopSignature = 16,
  SignatureCheckModeCallback = SignatureCheckModeBivariantCallback | SignatureCheckModeStrictCallback,
};
enum MinArgumentCountFlags : u32 {
  MinArgumentCountFlagsNone, MinArgumentCountFlagsStrongArityForUntypedJS, MinArgumentCountFlagsVoidIsNonOptional,
};
enum IntersectionState : u32 { IntersectionStateNone, IntersectionStateSource, IntersectionStateTarget };
enum RecursionFlags : u32 { RecursionFlagsNone, RecursionFlagsSource, RecursionFlagsTarget, RecursionFlagsBoth };
enum ExpandingFlags : u8 { ExpandingFlagsNone, ExpandingFlagsSource, ExpandingFlagsTarget, ExpandingFlagsBoth };
enum RelationComparisonResult : u32 {
  RelationComparisonResultNone, RelationComparisonResultSucceeded, RelationComparisonResultFailed,
  RelationComparisonResultReportsUnmeasurable = 8, RelationComparisonResultReportsUnreliable = 16,
  RelationComparisonResultComplexityOverflow = 32,
  RelationComparisonResultOverflow = RelationComparisonResultComplexityOverflow,
};
enum SymbolTableID : u64 {
  StKindLocals, StKindExports = 2305843009213693952LL, StKindMembers = 4611686018427387904LL,
  StKindGlobals = 6917529027641081856LL, StKindResolvedExports = 0x8000000000000000ULL,
  StKindMask = ~SymbolTableID(SymbolTableID(2305843009213693951LL)),
};
enum SignatureKind : i32 { SignatureKindCall, SignatureKindConstruct };
enum ContextFlags : u32 {
  ContextFlagsNone, ContextFlagsSignature, ContextFlagsNoConstraints, ContextFlagsIgnoreNodeInferences = 4,
  ContextFlagsSkipBindingPatterns = 8,
};
enum ExternalEmitHelpers : u32 {
  ExternalEmitHelpersRest = 1, ExternalEmitHelpersDecorate, ExternalEmitHelpersMetadata = 4,
  ExternalEmitHelpersParam = 8, ExternalEmitHelpersAwaiter = 16, ExternalEmitHelpersAwait = 32,
  ExternalEmitHelpersAsyncGenerator = 64, ExternalEmitHelpersAsyncDelegator = 128, ExternalEmitHelpersAsyncValues = 256,
  ExternalEmitHelpersExportStar = 512, ExternalEmitHelpersImportStar = 1024, ExternalEmitHelpersImportDefault = 2048,
  ExternalEmitHelpersMakeTemplateObject = 4096, ExternalEmitHelpersClassPrivateFieldGet = 8192,
  ExternalEmitHelpersClassPrivateFieldSet = 16384, ExternalEmitHelpersClassPrivateFieldIn = 32768,
  ExternalEmitHelpersSetFunctionName = 65536, ExternalEmitHelpersPropKey = 131072,
  ExternalEmitHelpersAddDisposableResourceAndDisposeResources = 262144,
  ExternalEmitHelpersRewriteRelativeImportExtension = 524288,
  ExternalEmitHelpersESDecorateAndRunInitializers = ExternalEmitHelpersDecorate,
  ExternalEmitHelpersFirstEmitHelper = ExternalEmitHelpersRest,
  ExternalEmitHelpersLastEmitHelper = ExternalEmitHelpersRewriteRelativeImportExtension,
  ExternalEmitHelpersForAwaitOfIncludes = ExternalEmitHelpersAsyncValues,
  ExternalEmitHelpersAsyncGeneratorIncludes = ExternalEmitHelpersAwait | ExternalEmitHelpersAsyncGenerator,
  ExternalEmitHelpersAsyncDelegatorIncludes = (ExternalEmitHelpersAwait | ExternalEmitHelpersAsyncDelegator) |
      ExternalEmitHelpersAsyncValues,
};
enum ExhaustiveState : u8 {
  ExhaustiveStateUnknown, ExhaustiveStateComputing, ExhaustiveStateFalse, ExhaustiveStateTrue
};
enum MembersOrExportsResolutionKind : int {
  MembersOrExportsResolutionKindResolvedExports, MembersOrExportsResolutionKindResolvedMembers,
};
enum VarianceFlags : u32 {
  VarianceFlagsInvariant, VarianceFlagsCovariant, VarianceFlagsContravariant, VarianceFlagsBivariant,
  VarianceFlagsIndependent,
  VarianceFlagsVarianceMask = (VarianceFlagsInvariant | VarianceFlagsCovariant) | VarianceFlagsContravariant |
      VarianceFlagsIndependent,
  VarianceFlagsUnmeasurable, VarianceFlagsUnreliable = 16,
  VarianceFlagsAllowsStructuralFallback = VarianceFlagsUnmeasurable | VarianceFlagsUnreliable,
};
enum AccessFlags : u32 {
  AccessFlagsNone, AccessFlagsIncludeUndefined, AccessFlagsNoIndexSignatures, AccessFlagsWriting = 4,
  AccessFlagsCacheSymbol = 8, AccessFlagsAllowMissing = 16, AccessFlagsExpressionPosition = 32,
  AccessFlagsSuppressNoImplicitAnyError = 128, AccessFlagsContextual = 256,
  AccessFlagsPersistent = AccessFlagsIncludeUndefined,
};
enum NodeCheckFlags : u32 {
  NodeCheckFlagsNone, NodeCheckFlagsTypeChecked, NodeCheckFlagsContextChecked = 64,
  NodeCheckFlagsEnumValuesComputed = 1024, NodeCheckFlagsAssignmentsMarked = 131072,
  NodeCheckFlagsContainsClassWithPrivateIdentifiers = 1048576,
  NodeCheckFlagsContainsSuperPropertyInStaticInitializer = 2097152, NodeCheckFlagsInCheckIdentifier = 4194304,
  NodeCheckFlagsInitializerIsUndefined = 16777216, NodeCheckFlagsInitializerIsUndefinedComputed = 33554432,
};
enum TypeFlags : u32 {
  TypeFlagsNone, TypeFlagsAny, TypeFlagsUnknown, TypeFlagsUndefined = 4, TypeFlagsNull = 8, TypeFlagsVoid = 16,
  TypeFlagsString = 32, TypeFlagsNumber = 64, TypeFlagsBigInt = 128, TypeFlagsBoolean = 256, TypeFlagsESSymbol = 512,
  TypeFlagsStringLiteral = 1024, TypeFlagsNumberLiteral = 2048, TypeFlagsBigIntLiteral = 4096,
  TypeFlagsBooleanLiteral = 8192, TypeFlagsUniqueESSymbol = 16384, TypeFlagsEnumLiteral = 32768, TypeFlagsEnum = 65536,
  TypeFlagsNonPrimitive = 131072, TypeFlagsNever = 262144, TypeFlagsTypeParameter = 524288, TypeFlagsObject = 1048576,
  TypeFlagsIndex = 2097152, TypeFlagsTemplateLiteral = 4194304, TypeFlagsStringMapping = 8388608,
  TypeFlagsSubstitution = 16777216, TypeFlagsIndexedAccess = 33554432, TypeFlagsConditional = 67108864,
  TypeFlagsUnion = 134217728, TypeFlagsIntersection = 268435456, TypeFlagsReserved1 = 536870912,
  TypeFlagsReserved2 = 1073741824, TypeFlagsAnyOrUnknown = TypeFlagsAny | TypeFlagsUnknown,
  TypeFlagsNullable = TypeFlagsUndefined | TypeFlagsNull,
  TypeFlagsLiteral = (TypeFlagsStringLiteral | TypeFlagsNumberLiteral) | TypeFlagsBigIntLiteral |
      TypeFlagsBooleanLiteral,
  TypeFlagsUnit = (TypeFlagsEnum | TypeFlagsLiteral) | TypeFlagsUniqueESSymbol | TypeFlagsNullable,
  TypeFlagsFreshable = TypeFlagsEnum | TypeFlagsLiteral,
  TypeFlagsStringOrNumberLiteral = TypeFlagsStringLiteral | TypeFlagsNumberLiteral,
  TypeFlagsStringOrNumberLiteralOrUnique = (TypeFlagsStringLiteral | TypeFlagsNumberLiteral) | TypeFlagsUniqueESSymbol,
  TypeFlagsStringLike = (TypeFlagsString | TypeFlagsStringLiteral) | TypeFlagsTemplateLiteral | TypeFlagsStringMapping,
  TypeFlagsNumberLike = (TypeFlagsNumber | TypeFlagsNumberLiteral) | TypeFlagsEnum,
  TypeFlagsBigIntLike = TypeFlagsBigInt | TypeFlagsBigIntLiteral,
  TypeFlagsBooleanLike = TypeFlagsBoolean | TypeFlagsBooleanLiteral,
  TypeFlagsEnumLike = TypeFlagsEnum | TypeFlagsEnumLiteral,
  TypeFlagsESSymbolLike = TypeFlagsESSymbol | TypeFlagsUniqueESSymbol,
  TypeFlagsVoidLike = TypeFlagsVoid | TypeFlagsUndefined,
  TypeFlagsPrimitive = (TypeFlagsStringLike | TypeFlagsNumberLike) | TypeFlagsBigIntLike | TypeFlagsBooleanLike |
      TypeFlagsEnumLike | TypeFlagsESSymbolLike | TypeFlagsVoidLike | TypeFlagsNull,
  TypeFlagsDefinitelyNonNullable = (TypeFlagsStringLike | TypeFlagsNumberLike) | TypeFlagsBigIntLike |
      TypeFlagsBooleanLike | TypeFlagsEnumLike | TypeFlagsESSymbolLike | TypeFlagsObject | TypeFlagsNonPrimitive,
  TypeFlagsDisjointDomains = (TypeFlagsNonPrimitive | TypeFlagsStringLike) | TypeFlagsNumberLike | TypeFlagsBigIntLike |
      TypeFlagsBooleanLike | TypeFlagsESSymbolLike | TypeFlagsVoidLike | TypeFlagsNull,
  TypeFlagsUnionOrIntersection = TypeFlagsUnion | TypeFlagsIntersection,
  TypeFlagsStructuredType = (TypeFlagsObject | TypeFlagsUnion) | TypeFlagsIntersection,
  TypeFlagsTypeVariable = TypeFlagsTypeParameter | TypeFlagsIndexedAccess,
  TypeFlagsInstantiableNonPrimitive = (TypeFlagsTypeVariable | TypeFlagsConditional) | TypeFlagsSubstitution,
  TypeFlagsInstantiablePrimitive = (TypeFlagsIndex | TypeFlagsTemplateLiteral) | TypeFlagsStringMapping,
  TypeFlagsInstantiable = TypeFlagsInstantiableNonPrimitive | TypeFlagsInstantiablePrimitive,
  TypeFlagsStructuredOrInstantiable = TypeFlagsStructuredType | TypeFlagsInstantiable,
  TypeFlagsObjectFlagsType = (TypeFlagsAny | TypeFlagsNullable) | TypeFlagsNever | TypeFlagsObject | TypeFlagsUnion |
      TypeFlagsIntersection,
  TypeFlagsSimplifiable = (TypeFlagsIndexedAccess | TypeFlagsConditional) | TypeFlagsIndex,
  TypeFlagsSingleton = (TypeFlagsAny | TypeFlagsUnknown) | TypeFlagsString | TypeFlagsNumber | TypeFlagsBoolean |
      TypeFlagsBigInt | TypeFlagsESSymbol | TypeFlagsVoid | TypeFlagsUndefined | TypeFlagsNull | TypeFlagsNever |
      TypeFlagsNonPrimitive,
  TypeFlagsIncludesMask = (TypeFlagsAny | TypeFlagsUnknown) | TypeFlagsPrimitive | TypeFlagsNever | TypeFlagsObject |
      TypeFlagsUnion | TypeFlagsIntersection | TypeFlagsNonPrimitive | TypeFlagsTemplateLiteral |
      TypeFlagsStringMapping,
  TypeFlagsIncludesMissingType = TypeFlagsTypeParameter, TypeFlagsIncludesNonWideningType = TypeFlagsIndex,
  TypeFlagsIncludesWildcard = TypeFlagsIndexedAccess, TypeFlagsIncludesEmptyObject = TypeFlagsConditional,
  TypeFlagsIncludesInstantiable = TypeFlagsSubstitution, TypeFlagsIncludesConstrainedTypeVariable = TypeFlagsReserved1,
  TypeFlagsIncludesError = TypeFlagsReserved2,
  TypeFlagsNotPrimitiveUnion = (TypeFlagsAny | TypeFlagsUnknown) | TypeFlagsVoid | TypeFlagsNever | TypeFlagsObject |
      TypeFlagsIntersection | TypeFlagsIncludesInstantiable,
};
enum ObjectFlags : u32 {
  ObjectFlagsNone, ObjectFlagsClass, ObjectFlagsInterface, ObjectFlagsReference = 4, ObjectFlagsTuple = 8,
  ObjectFlagsAnonymous = 16, ObjectFlagsMapped = 32, ObjectFlagsInstantiated = 64, ObjectFlagsObjectLiteral = 128,
  ObjectFlagsEvolvingArray = 256, ObjectFlagsObjectLiteralPatternWithComputedProperties = 512,
  ObjectFlagsReverseMapped = 1024, ObjectFlagsJsxAttributes = 2048, ObjectFlagsJSLiteral = 4096,
  ObjectFlagsFreshLiteral = 8192, ObjectFlagsArrayLiteral = 16384, ObjectFlagsPrimitiveUnion = 32768,
  ObjectFlagsContainsWideningType = 65536, ObjectFlagsContainsObjectOrArrayLiteral = 131072,
  ObjectFlagsNonInferrableType = 262144, ObjectFlagsCouldContainTypeVariablesComputed = 524288,
  ObjectFlagsCouldContainTypeVariables = 1048576, ObjectFlagsMembersResolved = 2097152,
  ObjectFlagsClassOrInterface = ObjectFlagsClass | ObjectFlagsInterface,
  ObjectFlagsRequiresWidening = ObjectFlagsContainsWideningType | ObjectFlagsContainsObjectOrArrayLiteral,
  ObjectFlagsPropagatingFlags = (ObjectFlagsContainsWideningType | ObjectFlagsContainsObjectOrArrayLiteral) |
      ObjectFlagsNonInferrableType,
  ObjectFlagsInstantiatedMapped = ObjectFlagsMapped | ObjectFlagsInstantiated, ObjectFlagsObjectTypeKindMask = 50332991,
  ObjectFlagsContainsSpread = 4194304, ObjectFlagsObjectRestType = 8388608,
  ObjectFlagsInstantiationExpressionType = 16777216, ObjectFlagsSingleSignatureType = 33554432,
  ObjectFlagsIsClassInstanceClone = 67108864, ObjectFlagsIdenticalBaseTypeCalculated = 134217728,
  ObjectFlagsIdenticalBaseTypeExists = 268435456, ObjectFlagsFromTypeNode = 536870912,
  ObjectFlagsIsGenericTypeComputed = 4194304, ObjectFlagsIsGenericObjectType = 8388608,
  ObjectFlagsIsGenericIndexType = 16777216,
  ObjectFlagsIsGenericType = ObjectFlagsIsGenericObjectType | ObjectFlagsIsGenericIndexType,
  ObjectFlagsContainsIntersections = 33554432, ObjectFlagsIsUnknownLikeUnionComputed = 67108864,
  ObjectFlagsIsUnknownLikeUnion = 134217728, ObjectFlagsIsUniformEnumComputed = 268435456,
  ObjectFlagsIsUniformEnum = 536870912, ObjectFlagsIsNeverIntersectionComputed = 33554432,
  ObjectFlagsIsNeverIntersection = 67108864, ObjectFlagsIsConstrainedTypeVariable = 134217728,
};
enum TypeKind : u8 {
  TypeKindIntrinsic = 1, TypeKindLiteral, TypeKindUniqueESSymbol, TypeKindTypeParameter, TypeKindIndex,
  TypeKindIndexedAccess, TypeKindTemplateLiteral, TypeKindStringMapping, TypeKindSubstitution, TypeKindConditional,
  TypeKindObject, TypeKindTypeReference, TypeKindInterface, TypeKindTuple, TypeKindInstantiationExpression,
  TypeKindMapped, TypeKindReverseMapped, TypeKindEvolvingArray, TypeKindUnion, TypeKindIntersection,
};
enum ElementFlags : u32 {
  ElementFlagsNone, ElementFlagsRequired, ElementFlagsOptional, ElementFlagsRest = 4, ElementFlagsVariadic = 8,
  ElementFlagsFixed = ElementFlagsRequired | ElementFlagsOptional,
  ElementFlagsVariable = ElementFlagsRest | ElementFlagsVariadic,
  ElementFlagsNonRequired = (ElementFlagsOptional | ElementFlagsRest) | ElementFlagsVariadic,
  ElementFlagsNonRest = (ElementFlagsRequired | ElementFlagsOptional) | ElementFlagsVariadic,
};
enum IndexFlags : u32 {
  IndexFlagsNone, IndexFlagsStringsOnly, IndexFlagsNoIndexSignatures, IndexFlagsNoReducibleCheck = 4
};
enum SignatureFlags : u32 {
  SignatureFlagsNone, SignatureFlagsHasRestParameter, SignatureFlagsHasLiteralTypes, SignatureFlagsConstruct = 4,
  SignatureFlagsAbstract = 8, SignatureFlagsIsInnerCallChain = 16, SignatureFlagsIsOuterCallChain = 32,
  SignatureFlagsIsUntypedSignatureInJSFile = 64, SignatureFlagsIsNonInferrable = 128,
  SignatureFlagsIsSignatureCandidateForOverloadFailure = 256, SignatureFlagsNoTypePredicate = 512,
  SignatureFlagsPropagatingFlags = (SignatureFlagsHasRestParameter | SignatureFlagsHasLiteralTypes) |
      SignatureFlagsConstruct | SignatureFlagsAbstract | SignatureFlagsIsUntypedSignatureInJSFile |
      SignatureFlagsIsSignatureCandidateForOverloadFailure,
  SignatureFlagsCallChainFlags = SignatureFlagsIsInnerCallChain | SignatureFlagsIsOuterCallChain,
};
enum TypePredicateKind : i32 {
  TypePredicateKindThis, TypePredicateKindIdentifier, TypePredicateKindAssertsThis, TypePredicateKindAssertsIdentifier,
};
enum Ternary : i8 { TernaryFalse, TernaryUnknown, TernaryMaybe = 3, TernaryTrue = -1 };
template <class T> struct OrderedSet; struct TemporaryTypeSet; struct TemporaryPropertyCounts; struct PropertyCount;
struct FeatureMapEntry; struct DiagnosticDetails; struct TypeResolution; struct ContextualInfo;
struct InferenceContextInfo; struct EnumLiteralKey; struct EnumRelationKey; struct CachedTypeKey;
struct NarrowedTypeKey; struct UnionOfUnionKey; struct CachedSignatureKey; struct StringMappingKey;
struct AssignmentReducedKey; struct DiscriminatedContextualTypeKey; struct InstantiationExpressionKey;
struct SubstitutionTypeKey; struct ReverseMappedTypeKey; struct IterationTypesKey; struct PropertiesTypesKey;
struct NonExistentPropertyKey; struct FlowLoopKey; struct FlowLoopInfo; struct InferenceContext; struct InferenceInfo;
struct IntraExpressionInferenceSite; struct IterationTypes; struct IterationTypesResolver; struct WideningContext;
struct VarianceStackEntry; struct ResolvingObjectType; struct Program; struct Host; struct Checker;
struct InheritanceInfo; struct ConstructorAccessibilityError; struct CallState; struct ExportCollision;
struct CacheHashKey; struct KeyBuilder; struct TupleNormalizer; struct BaseConstraintFrame;
struct ObjectLiteralDiscriminator; struct DeclarationLinks; struct DeclarationFileLinks; struct EmitResolverLinks;
struct FlowType; struct SharedFlow; struct FlowState; struct InferenceState;
template <class V> struct NodeLinkStore; template <class V> struct SymbolLinkStore; struct CompositeSymbolIdentity;
struct TrackedSymbolArgs; struct SerializedTypeEntry; struct CompositeTypeCacheIdentity; struct NodeBuilderLinks;
struct NodeBuilderSymbolLinks; struct ModuleSpecifierResult; struct NodeBuilderContext; struct NodeBuilderImpl;
struct SortedSymbolNamePair; struct SignatureToSignatureDeclarationOptions; struct JsxElementLinks;
struct JsxElaborationElement; struct NodeBuilder; template <class V> struct ClearableMap;
template <class V> struct ClearableMapEntry; struct LocalsRecord; struct RecoveryBoundary;
struct OriginalRecoveryScopeState; struct WrappingTracker; struct TypeMapper; struct TypeMapperBase;
struct SimpleTypeMapper; struct ArrayTypeMapper; struct ArrayToSingleTypeMapper; struct DeferredTypeMapper;
struct FunctionTypeMapper; struct MergedTypeMapper; struct CompositeTypeMapper; struct InferenceTypeMapper;
struct RecursionId; struct Relation; struct TypeDiscriminator; struct Discriminator; struct ErrorState;
struct ErrorChain; struct Relater; struct ExternalModuleContainerIndex; struct AccessibleSymbolChainContext;
struct SymbolTrackerImpl; struct ValueSymbolLinks; struct ValueSymbolExtra;
struct MappedSymbolLinks; struct DeferredSymbolLinks; struct AliasSymbolLinks; struct ModuleSymbolLinks;
struct ReverseMappedSymbolLinks; struct LateBoundLinks; struct ExportTypeLinks; struct TypeAliasLinks;
struct DeclaredTypeLinks; struct SwitchStatementLinks; struct ArrayLiteralLinks; 
struct VarianceLinks; struct SharedVariances; struct MarkedAssignmentSymbolLinks; struct AccessibleChainCacheKey; struct ContainingSymbolLinks;
struct NodeLinks; struct SymbolNodeLinks; struct TypeNodeLinks; struct ComputedNameNodeLinks; struct EnumMemberLinks;
struct AssertionLinks; struct SourceFileLinks; struct SignatureLinks; struct TypeAlias; struct Type; struct TypeBase;
struct IntrinsicType; struct LiteralType; struct UniqueESSymbolType; struct ConstrainedType; struct StructuredType;
struct StructuredTypeExtra; struct ObjectType; struct TypeReference; struct LazyState; struct MemberLayout;
struct InterfaceType; struct TupleElementInfo; struct TupleType; struct InstantiationExpressionType; struct MappedType;
struct ReverseMappedType; struct EvolvingArrayType; struct UnionOrIntersectionType; struct UnionType;
struct IntersectionType; struct TypeParameter; struct IndexType; struct IndexedAccessType; struct TemplateLiteralType;
struct StringMappingType; struct SubstitutionType; struct ConditionalRoot; struct ConditionalType; struct Signature;
struct SignatureExtra; struct CompositeSignature; struct TypePredicate; struct IndexInfo;
struct LanguageFeatureMinimumTargetMap; struct Anon2; struct Anon3; struct Anon4;
using ErrorReporter = Func<void(Message*, Slice<Any>)>;
using TypeId = u32;
using SignatureId = u32;
using MembersAndExportsLinks = Array<SymbolMap*, 2>;
using TypeComparer = Func<Ternary(Type*, Type*, bool)>;

}
namespace Transformers {}
namespace Declarations {
struct SymbolTrackerImpl;
struct OutputPaths;

}
namespace CachedVfs {
struct FS;
}
namespace Compiler {
enum SyntheticImportKind : u8 { SyntheticImportNone, SyntheticImportHelpers, SyntheticImportJSXRuntime };
struct ProjectReferenceParseTask; struct ProjectReferenceParser; struct CompilerHost; struct DiskHost;
struct IncludeProcessor; struct IncludeReasonDiagnosticKey;   struct CheckerPool;
struct CheckerAssociationPolicy; struct ProcessingDiagnostic; struct ProgramOptions;
struct ProgramConfig; struct ProgramHosts; struct Program;
struct FileIncludeReason; struct ReferencedFileData; struct ReferenceFileLocation;
struct AutomaticTypeDirectiveFileData; struct LibResolution; struct LibFile;
struct FileLoader; struct RedirectsFile; struct ProcessedFiles;
struct JsxRuntimeImportSpecifier; struct ProjectReferenceFileMapper;
struct ParseTask; struct ParseTaskResult; struct ResolvedRef; struct FilesParser; struct ParseTaskData;
using FileIncludeKind = u8;

}
namespace Core {
int thread_count();
int fork_alone();
struct WorkGroup {
  virtual void queue(Func<void()> fn) = 0;
  virtual void run_and_wait() = 0;
  virtual bool run_next() = 0;
};

}
namespace Ast {
struct HasFileName {
  virtual RootedFilePath file_name() = 0;
  virtual PathKey path_key() = 0;
};

}
namespace Vfs {
struct FS {
  virtual bool directory_exists(RootedDirectoryPath path) = 0;
  virtual bool file_exists(RootedFilePath path) = 0;
  virtual void exists(RootedFilePath path);
  virtual Entries get_accessible_entries(RootedDirectoryPath path) = 0;
  virtual Tup2<Str, bool> read_file(RootedFilePath path) = 0;
  virtual void expect(RootedFilePath) {}
  virtual RootedPath realpath(RootedPath path) = 0;
};

}
namespace Glob {
struct Element {};

}
namespace OutputPaths {
struct OutputPathsHost {
  virtual RootedDirectoryPath common_source_directory() = 0;
};

}
namespace TsOptions {
struct ExtendedConfigCache {
  virtual ExtendedConfigCacheEntry* get_extended_config(
      RootedFilePath file_name, PathKey path, Slice<PathKey> resolution_stack, Vfs::FS* fs) = 0;
};

}
namespace Binder {}
namespace ModuleSpecifiers {}
namespace Nodebuilder {
enum Problem : u8 {
  ProblemCyclicStructure,
  ProblemInaccessibleThis,
  ProblemInaccessibleUniqueSymbol,
  ProblemUnsafeImport,
  ProblemNonSerializableProperty,
  ProblemPrivateInClassExpression,
  ProblemTruncation,
};
struct SymbolTracker {
  virtual void report(Problem problem, Str name = "", Str symbol_name = "") = 0;
  virtual void report_inference_fallback(Node* node) = 0;
  virtual bool track_symbol(Symbol* symbol, Node* enclosing_declaration, SymbolFlags meaning) = 0;
};

}
namespace PseudoChecker {}
namespace Checker {
struct Discriminator {
  virtual int len_() = 0;
  virtual bool matches(int index, Type* t) = 0;
  virtual Str name(int index) = 0;
};

}
namespace Declarations {}
namespace Compiler {
struct CompilerHost {
  virtual RootedDirectoryPath default_library_path() = 0;
  virtual Vfs::FS* fs() = 0;
  virtual TsOptions::ParsedCommandLine* get_resolved_project_reference(
      RootedFilePath file_name, PathKey path) = 0;
  virtual SourceFile* get_source_file(SourceFileParseOptions opts) = 0;
  virtual void trace(Message* msg, Slice<Any> args) = 0;
};

}
