// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.
// Based on Microsoft TypeScript, Copyright (c) Microsoft Corporation, licensed under Apache-2.0.
// Translated to C++ and modified by Rysana, Inc. in 2026. See NOTICE.md.

namespace Ast {
OperatorPrecedence get_binary_operator_precedence(Kind operator_kind) {
    switch (operator_kind) {
        case KindQuestionQuestionToken: return OperatorPrecedenceCoalesce;
        case KindBarBarToken: return OperatorPrecedenceLogicalOR;
        case KindAmpersandAmpersandToken: return OperatorPrecedenceLogicalAND;
        case KindBarToken: return OperatorPrecedenceBitwiseOR; case KindCaretToken: return OperatorPrecedenceBitwiseXOR;
        case KindAmpersandToken: return OperatorPrecedenceBitwiseAND;
        case KindEqualsEqualsToken: case KindExclamationEqualsToken: case KindEqualsEqualsEqualsToken:
        case KindExclamationEqualsEqualsToken: return OperatorPrecedenceEquality;
        case KindLessThanToken: case KindGreaterThanToken: case KindLessThanEqualsToken:
        case KindGreaterThanEqualsToken: case KindInstanceOfKeyword: case KindInKeyword: case KindAsKeyword:
        case KindSatisfiesKeyword: return OperatorPrecedenceRelational;
        case KindLessThanLessThanToken: case KindGreaterThanGreaterThanToken:
        case KindGreaterThanGreaterThanGreaterThanToken: return OperatorPrecedenceShift;
        case KindPlusToken: case KindMinusToken: return OperatorPrecedenceAdditive;
        case KindAsteriskToken: case KindSlashToken: case KindPercentToken: return OperatorPrecedenceMultiplicative;
        case KindAsteriskAsteriskToken: return OperatorPrecedenceExponentiation;
    }
    return OperatorPrecedenceInvalid;
}

Node* get_leftmost_expression(Node* node, bool stop_at_call_expressions) {
    while (true) {
        switch (node->kind) {
            case KindPostfixUnaryExpression: node = node->as_postfix_unary_expression()->operand; continue;
            case KindBinaryExpression: node = node->as_binary_expression()->left; continue;
            case KindConditionalExpression: node = node->as_conditional_expression()->condition; continue;
            case KindTaggedTemplateExpression: node = node->as_tagged_template_expression()->tag; continue;
            case KindCallExpression:
                if (stop_at_call_expressions) return node;
                [[fallthrough]];
            case KindAsExpression: case KindElementAccessExpression: case KindPropertyAccessExpression:
            case KindNonNullExpression: case KindPartiallyEmittedExpression:
            case KindSatisfiesExpression: node = node->expression(); continue;
        }
        return node;
    }
}

TypePrecedence get_type_node_precedence(Node* n) {
    switch (n->kind) {
        case KindConditionalType: return TypePrecedenceConditional;
        case KindJSDocOptionalType: case KindJSDocVariadicType: return TypePrecedenceJSDoc;
        case KindFunctionType: case KindConstructorType: return TypePrecedenceFunction;
        case KindUnionType: return TypePrecedenceUnion; case KindIntersectionType: return TypePrecedenceIntersection;
        case KindTypeOperator: return TypePrecedenceTypeOperator;
        case KindInferType:
            if (n->as_infer_type_node()->type_parameter->as_type_parameter_declaration()->constraint)
                return TypePrecedenceFunction;
            return TypePrecedenceTypeOperator;
        case KindIndexedAccessType: case KindArrayType: case KindOptionalType: return TypePrecedencePostfix;
        case KindTypeQuery: return TypePrecedenceTypeOperator;
        case KindAnyKeyword: case KindUnknownKeyword: case KindStringKeyword: case KindNumberKeyword:
        case KindBigIntKeyword: case KindSymbolKeyword: case KindBooleanKeyword: case KindUndefinedKeyword:
        case KindNeverKeyword: case KindObjectKeyword: case KindIntrinsicKeyword: case KindVoidKeyword:
        case KindJSDocAllType: case KindJSDocNullableType: case KindJSDocNonNullableType: case KindLiteralType:
        case KindTypePredicate: case KindTypeReference: case KindTypeLiteral: case KindTupleType: case KindRestType:
        case KindParenthesizedType: case KindThisType: case KindMappedType: case KindNamedTupleMember:
        case KindTemplateLiteralType: case KindImportType: return TypePrecedenceNonArray;
        default: panic(Fmt::sprintf("unhandled TypeNode: %v", Args(n->kind)));
    }
}

}
