// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.
// Based on Microsoft TypeScript, Copyright (c) Microsoft Corporation, licensed under Apache-2.0.
// Translated to C++ and modified by Rysana, Inc. in 2026. See NOTICE.md.

namespace Scanner {
HashMap<rune, RegularExpressionFlags> char_code_to_reg_exp_flag = map_of<rune, RegularExpressionFlags>({
    {'d', RegularExpressionFlagsHasIndices},
    {'g', RegularExpressionFlagsGlobal}, {'i', RegularExpressionFlagsIgnoreCase},
    {'m', RegularExpressionFlagsMultiline}, {'s', RegularExpressionFlagsDotAll}, {'u', RegularExpressionFlagsUnicode},
    {'v', RegularExpressionFlagsUnicodeSets}, {'y', RegularExpressionFlagsSticky}});
HashMap<RegularExpressionFlags, ScriptTarget> reg_exp_flag_to_first_available_language_version =
    map_of<RegularExpressionFlags, ScriptTarget>({{RegularExpressionFlagsHasIndices, ScriptTargetES2022},
                                                  {RegularExpressionFlagsDotAll, ScriptTargetES2018},
                                                  {RegularExpressionFlagsUnicodeSets, ScriptTargetES2024}});
HashMap<Str, Ast::Kind> text_to_keyword = map_of<Str, Ast::Kind>({
    {"abstract", KindAbstractKeyword}, {"accessor", KindAccessorKeyword},
    {"any", KindAnyKeyword}, {"as", KindAsKeyword}, {"asserts", KindAssertsKeyword}, {"assert", KindAssertKeyword},
    {"bigint", KindBigIntKeyword}, {"boolean", KindBooleanKeyword}, {"break", KindBreakKeyword},
    {"case", KindCaseKeyword}, {"catch", KindCatchKeyword}, {"class", KindClassKeyword},
    {"continue", KindContinueKeyword}, {"const", KindConstKeyword}, {"constructor", KindConstructorKeyword},
    {"debugger", KindDebuggerKeyword}, {"declare", KindDeclareKeyword}, {"default", KindDefaultKeyword},
    {"defer", KindDeferKeyword}, {"delete", KindDeleteKeyword}, {"do", KindDoKeyword},
    {"else", KindElseKeyword}, {"enum", KindEnumKeyword}, {"export", KindExportKeyword},
    {"extends", KindExtendsKeyword}, {"false", KindFalseKeyword}, {"finally", KindFinallyKeyword},
    {"for", KindForKeyword}, {"from", KindFromKeyword}, {"function", KindFunctionKeyword},
    {"get", KindGetKeyword}, {"if", KindIfKeyword}, {"implements", KindImplementsKeyword},
    {"import", KindImportKeyword}, {"in", KindInKeyword}, {"infer", KindInferKeyword},
    {"instanceof", KindInstanceOfKeyword}, {"interface", KindInterfaceKeyword}, {"intrinsic", KindIntrinsicKeyword},
    {"is", KindIsKeyword}, {"keyof", KindKeyOfKeyword}, {"let", KindLetKeyword}, {"module", KindModuleKeyword},
    {"namespace", KindNamespaceKeyword}, {"never", KindNeverKeyword}, {"new", KindNewKeyword},
    {"null", KindNullKeyword}, {"number", KindNumberKeyword}, {"object", KindObjectKeyword},
    {"package", KindPackageKeyword}, {"private", KindPrivateKeyword}, {"protected", KindProtectedKeyword},
    {"public", KindPublicKeyword}, {"override", KindOverrideKeyword}, {"out", KindOutKeyword},
    {"readonly", KindReadonlyKeyword}, {"require", KindRequireKeyword}, {"global", KindGlobalKeyword},
    {"return", KindReturnKeyword}, {"satisfies", KindSatisfiesKeyword}, {"set", KindSetKeyword},
    {"source", KindSourceKeyword}, {"static", KindStaticKeyword}, {"string", KindStringKeyword},
    {"super", KindSuperKeyword}, {"switch", KindSwitchKeyword}, {"symbol", KindSymbolKeyword},
    {"this", KindThisKeyword}, {"throw", KindThrowKeyword}, {"true", KindTrueKeyword}, {"try", KindTryKeyword},
    {"type", KindTypeKeyword}, {"typeof", KindTypeOfKeyword}, {"undefined", KindUndefinedKeyword},
    {"unique", KindUniqueKeyword}, {"unknown", KindUnknownKeyword},
    {"using", KindUsingKeyword}, {"var", KindVarKeyword}, {"void", KindVoidKeyword}, {"while", KindWhileKeyword},
    {"with", KindWithKeyword}, {"yield", KindYieldKeyword}, {"async", KindAsyncKeyword}, {"await", KindAwaitKeyword},
    {"of", KindOfKeyword}});
Array<KeywordEntry, 256> keyword_table = []() -> Array<KeywordEntry, 256> {
    Array<KeywordEntry, 256>& table = *create<Array<KeywordEntry, 256>>();
    for (auto [text, kind] : text_to_keyword) {
        if (len(text) < min_keyword_length || len(text) > max_keyword_length || text[0] < 'a' || text[0] > 'z')
            panic(Str("keyword ") + text + " is outside the bounds checked by lookupKeyword");
        auto entry = &table[keyword_hash(text, keyword_hash_multiplier)];
        if (entry->text != "") panic(Str("keywordHashMultiplier collides on ") + entry->text + " and " + text);
        *entry = KeywordEntry{.text = text, .kind = kind};
    }
    return table;
}();
HashMap<Str, Ast::Kind> text_to_token = []() -> HashMap<Str, Ast::Kind> {
    auto m = map_of<Str, Ast::Kind>({
        {"{", KindOpenBraceToken}, {"}", KindCloseBraceToken}, {"(", KindOpenParenToken}, {")", KindCloseParenToken},
        {"[", KindOpenBracketToken}, {"]", KindCloseBracketToken}, {".", KindDotToken},
        {"...", KindDotDotDotToken}, {";", KindSemicolonToken}, {",", KindCommaToken},
        {"<", KindLessThanToken}, {">", KindGreaterThanToken},
        {"<=", KindLessThanEqualsToken}, {">=", KindGreaterThanEqualsToken},
        {"==", KindEqualsEqualsToken}, {"!=", KindExclamationEqualsToken},
        {"===", KindEqualsEqualsEqualsToken}, {"!==", KindExclamationEqualsEqualsToken},
        {"=>", KindEqualsGreaterThanToken}, {"+", KindPlusToken}, {"-", KindMinusToken},
        {"**", KindAsteriskAsteriskToken}, {"*", KindAsteriskToken}, {"/", KindSlashToken},
        {"%", KindPercentToken}, {"++", KindPlusPlusToken}, {"--", KindMinusMinusToken},
        {"<<", KindLessThanLessThanToken}, {"</", KindLessThanSlashToken}, {">>", KindGreaterThanGreaterThanToken},
        {">>>", KindGreaterThanGreaterThanGreaterThanToken}, {"&", KindAmpersandToken},
        {"|", KindBarToken}, {"^", KindCaretToken}, {"!", KindExclamationToken},
        {"~", KindTildeToken}, {"&&", KindAmpersandAmpersandToken}, {"||", KindBarBarToken}, {"?", KindQuestionToken},
        {"?\?", KindQuestionQuestionToken}, {"?.", KindQuestionDotToken},
        {":", KindColonToken}, {"=", KindEqualsToken}, {"+=", KindPlusEqualsToken},
        {"-=", KindMinusEqualsToken}, {"*=", KindAsteriskEqualsToken},
        {"**=", KindAsteriskAsteriskEqualsToken}, {"/=", KindSlashEqualsToken},
        {"%=", KindPercentEqualsToken}, {"<<=", KindLessThanLessThanEqualsToken},
        {">>=", KindGreaterThanGreaterThanEqualsToken}, {">>>=", KindGreaterThanGreaterThanGreaterThanEqualsToken},
        {"&=", KindAmpersandEqualsToken}, {"|=", KindBarEqualsToken},
        {"^=", KindCaretEqualsToken}, {"||=", KindBarBarEqualsToken}, {"&&=", KindAmpersandAmpersandEqualsToken},
        {"?\?=", KindQuestionQuestionEqualsToken}, {"@", KindAtToken}, {"#", KindHashToken}, {"`", KindBacktickToken}});
    Maps::copy(m, text_to_keyword);
    return m;
}();
Array<bool, 256> is_ascii_identifier_part = []() -> Array<bool, 256> {
    Array<bool, 256> table{};
    for (int b = 0; b < len(table); ++b)
        table[b] = b >= 'a' && b <= 'z' || b >= 'A' && b <= 'Z' || b >= '0' && b <= '9' || b == '_' || b == '$';
    return table;
}();
Array<Str, 351> token_to_text = []() -> Array<Str, 351> {
    Array<Str, 351> result{};
    for (auto [text, kind] : text_to_token) result[kind] = text;
    return result;
}();
int merge_conflict_marker_length = 7;
u8 max_ascii_character = 127;
HashMap<Str, Str> non_binary_unicode_properties = map_of<Str, Str>({
    {"General_Category", "General_Category"}, {"gc", "General_Category"}, {"Script", "Script"}, {"sc", "Script"},
    {"Script_Extensions", "Script_Extensions"}, {"scx", "Script_Extensions"}});
Collections::Set<Str>* binary_unicode_properties = Collections::new_set_from_items<Str>(slice_of<Str>(
    "ASCII", "ASCII_Hex_Digit", "AHex", "Alphabetic", "Alpha", "Any", "Assigned", "Bidi_Control", "Bidi_C",
    "Bidi_Mirrored", "Bidi_M", "Case_Ignorable", "CI", "Cased", "Changes_When_Casefolded", "CWCF",
    "Changes_When_Casemapped", "CWCM", "Changes_When_Lowercased", "CWL", "Changes_When_NFKC_Casefolded", "CWKCF",
    "Changes_When_Titlecased", "CWT", "Changes_When_Uppercased", "CWU", "Dash", "Default_Ignorable_Code_Point", "DI",
    "Deprecated", "Dep", "Diacritic", "Dia", "Emoji", "Emoji_Component", "EComp", "Emoji_Modifier", "EMod",
    "Emoji_Modifier_Base", "EBase", "Emoji_Presentation", "EPres", "Extended_Pictographic", "ExtPict", "Extender",
    "Ext", "Grapheme_Base", "Gr_Base", "Grapheme_Extend", "Gr_Ext", "Hex_Digit", "Hex", "IDS_Binary_Operator", "IDSB",
    "IDS_Trinary_Operator", "IDST", "ID_Continue", "IDC", "ID_Start", "IDS", "Ideographic", "Ideo", "Join_Control",
    "Join_C", "Logical_Order_Exception", "LOE", "Lowercase", "Lower", "Math", "Noncharacter_Code_Point", "NChar",
    "Pattern_Syntax", "Pat_Syn", "Pattern_White_Space", "Pat_WS", "Quotation_Mark", "QMark", "Radical",
    "Regional_Indicator", "RI", "Sentence_Terminal", "STerm", "Soft_Dotted", "SD", "Terminal_Punctuation", "Term",
    "Unified_Ideograph", "UIdeo", "Uppercase", "Upper", "Variation_Selector", "VS", "White_Space", "space",
    "XID_Continue", "XIDC", "XID_Start", "XIDS"));
Collections::Set<Str>* binary_unicode_properties_of_strings = Collections::new_set_from_items<Str>(
    slice_of<Str>("Basic_Emoji", "Emoji_Keycap_Sequence", "RGI_Emoji_Modifier_Sequence", "RGI_Emoji_Flag_Sequence",
                  "RGI_Emoji_Tag_Sequence", "RGI_Emoji_ZWJ_Sequence", "RGI_Emoji"));
Collections::Set<Str>* script_values = Collections::new_set_from_items<Str>(slice_of<Str>(
    "Adlm", "Adlam", "Aghb", "Caucasian_Albanian", "Ahom", "Arab", "Arabic", "Armi", "Imperial_Aramaic", "Armn",
    "Armenian", "Avst", "Avestan", "Bali", "Balinese", "Bamu", "Bamum", "Bass", "Bassa_Vah", "Batk", "Batak", "Beng",
    "Bengali", "Bhks", "Bhaiksuki", "Bopo", "Bopomofo", "Brah", "Brahmi", "Brai", "Braille", "Bugi", "Buginese", "Buhd",
    "Buhid", "Cakm", "Chakma", "Cans", "Canadian_Aboriginal", "Cari", "Carian", "Cham", "Cher", "Cherokee", "Chrs",
    "Chorasmian", "Copt", "Coptic", "Qaac", "Cpmn", "Cypro_Minoan", "Cprt", "Cypriot", "Cyrl", "Cyrillic", "Deva",
    "Devanagari", "Diak", "Dives_Akuru", "Dogr", "Dogra", "Dsrt", "Deseret", "Dupl", "Duployan", "Egyp",
    "Egyptian_Hieroglyphs", "Elba", "Elbasan", "Elym", "Elymaic", "Ethi", "Ethiopic", "Geor", "Georgian", "Glag",
    "Glagolitic", "Gong", "Gunjala_Gondi", "Gonm", "Masaram_Gondi", "Goth", "Gothic", "Gran", "Grantha", "Grek",
    "Greek", "Gujr", "Gujarati", "Guru", "Gurmukhi", "Hang", "Hangul", "Hani", "Han", "Hano", "Hanunoo", "Hatr",
    "Hatran", "Hebr", "Hebrew", "Hira", "Hiragana", "Hluw", "Anatolian_Hieroglyphs", "Hmng", "Pahawh_Hmong", "Hmnp",
    "Nyiakeng_Puachue_Hmong", "Hrkt", "Katakana_Or_Hiragana", "Hung", "Old_Hungarian", "Ital", "Old_Italic", "Java",
    "Javanese", "Kali", "Kayah_Li", "Kana", "Katakana", "Kawi", "Khar", "Kharoshthi", "Khmr", "Khmer", "Khoj", "Khojki",
    "Kits", "Khitan_Small_Script", "Knda", "Kannada", "Kthi", "Kaithi", "Lana", "Tai_Tham", "Laoo", "Lao", "Latn",
    "Latin", "Lepc", "Lepcha", "Limb", "Limbu", "Lina", "Linear_A", "Linb", "Linear_B", "Lisu", "Lyci", "Lycian",
    "Lydi", "Lydian", "Mahj", "Mahajani", "Maka", "Makasar", "Mand", "Mandaic", "Mani", "Manichaean", "Marc", "Marchen",
    "Medf", "Medefaidrin", "Mend", "Mende_Kikakui", "Merc", "Meroitic_Cursive", "Mero", "Meroitic_Hieroglyphs", "Mlym",
    "Malayalam", "Modi", "Mong", "Mongolian", "Mroo", "Mro", "Mtei", "Meetei_Mayek", "Mult", "Multani", "Mymr",
    "Myanmar", "Nagm", "Nag_Mundari", "Nand", "Nandinagari", "Narb", "Old_North_Arabian", "Nbat", "Nabataean", "Newa",
    "Nkoo", "Nko", "Nshu", "Nushu", "Ogam", "Ogham", "Olck", "Ol_Chiki", "Orkh", "Old_Turkic", "Orya", "Oriya", "Osge",
    "Osage", "Osma", "Osmanya", "Ougr", "Old_Uyghur", "Palm", "Palmyrene", "Pauc", "Pau_Cin_Hau", "Perm", "Old_Permic",
    "Phag", "Phags_Pa", "Phli", "Inscriptional_Pahlavi", "Phlp", "Psalter_Pahlavi", "Phnx", "Phoenician", "Plrd",
    "Miao", "Prti", "Inscriptional_Parthian", "Rjng", "Rejang", "Rohg", "Hanifi_Rohingya", "Runr", "Runic", "Samr",
    "Samaritan", "Sarb", "Old_South_Arabian", "Saur", "Saurashtra", "Sgnw", "SignWriting", "Shaw", "Shavian", "Shrd",
    "Sharada", "Sidd", "Siddham", "Sind", "Khudawadi", "Sinh", "Sinhala", "Sogd", "Sogdian", "Sogo", "Old_Sogdian",
    "Sora", "Sora_Sompeng", "Soyo", "Soyombo", "Sund", "Sundanese", "Sylo", "Syloti_Nagri", "Syrc", "Syriac", "Tagb",
    "Tagbanwa", "Takr", "Takri", "Tale", "Tai_Le", "Talu", "New_Tai_Lue", "Taml", "Tamil", "Tang", "Tangut", "Tavt",
    "Tai_Viet", "Telu", "Telugu", "Tfng", "Tifinagh", "Tglg", "Tagalog", "Thaa", "Thaana", "Thai", "Tibt", "Tibetan",
    "Tirh", "Tirhuta", "Tnsa", "Tangsa", "Toto", "Ugar", "Ugaritic", "Vaii", "Vai", "Vith", "Vithkuqi", "Wara",
    "Warang_Citi", "Wcho", "Wancho", "Xpeo", "Old_Persian", "Xsux", "Cuneiform", "Yezi", "Yezidi", "Yiii", "Yi", "Zanb",
    "Zanabazar_Square", "Zinh", "Inherited", "Qaai", "Zyyy", "Common", "Zzzz", "Unknown"));
HashMap<Str, Collections::Set<Str>*> values_of_non_binary_unicode_properties = map_of<Str, Collections::Set<Str>*>(
    {{"General_Category",
      Collections::new_set_from_items<Str>(slice_of<Str>(
          "C", "Other", "Cc", "Control", "cntrl", "Cf", "Format", "Cn", "Unassigned", "Co", "Private_Use", "Cs",
          "Surrogate", "L", "Letter", "LC", "Cased_Letter", "Ll", "Lowercase_Letter", "Lm", "Modifier_Letter", "Lo",
          "Other_Letter", "Lt", "Titlecase_Letter", "Lu", "Uppercase_Letter", "M", "Mark", "Combining_Mark", "Mc",
          "Spacing_Mark", "Me", "Enclosing_Mark", "Mn", "Nonspacing_Mark", "N", "Number", "Nd", "Decimal_Number",
          "digit", "Nl", "Letter_Number", "No", "Other_Number", "P", "Punctuation", "punct", "Pc",
          "Connector_Punctuation", "Pd", "Dash_Punctuation", "Pe", "Close_Punctuation", "Pf", "Final_Punctuation", "Pi",
          "Initial_Punctuation", "Po", "Other_Punctuation", "Ps", "Open_Punctuation", "S", "Symbol", "Sc",
          "Currency_Symbol", "Sk", "Modifier_Symbol", "Sm", "Math_Symbol", "So", "Other_Symbol", "Z", "Separator", "Zl",
          "Line_Separator", "Zp", "Paragraph_Separator", "Zs", "Space_Separator"))},
     {"Script", script_values},
     {"Script_Extensions", script_values}});

}
