// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
#include "support/common.h"

namespace Ftl {

namespace {

constexpr int warn_count = int(Warn::Count);
constexpr int warn_slots = (warn_count + 7) / 8 * 8;
enum PragmaLevel : u8 { PragmaNone, PragmaIgnored, PragmaWarning, PragmaError };
enum PragmaOpKind : u8 { PragmaPush, PragmaPop, PragmaSet };

using FixEdit = DiagFixEdit;

struct Pending {
    Diagnostic d;
    Vec<String> note;
    String diff_from, diff_to;
    bool help_last = false;
};

bool macro_start_at(SrcLoc loc);
void macro_origin(Diagnostic& g, SrcLoc loc);
void fix_hint(String& out);
bool fix_prepare(Diagnostic& p, SrcLoc loc, bool usable);
void fix_commit(String& out, Diagnostic& p, u32 width);
bool fix_pending_ok();

struct U64PairHash {
    usize operator()(const Pair<u64, u64>& p) const { return p.first * 0x9E3779B97F4A7C15ULL ^ p.second; }
};

struct DiagState {
    const char* src = nullptr;
    usize src_len = 0;
    Vec<u32> line_starts;
    UnorderedMap<u32, String> line_text;
    const Vec<u32>* end_lines = nullptr;
    const Vec<Pair<u32, u32>>* line_alias = nullptr;
    const Vec<Pair<u32, u32>>* line_order = nullptr;
    int errors = 0, warnings = 0, printed = 0, hard_errors = 0, suppressed = 0;
    int warning_errors = 0;
    int error_limit = 20;
    DiagFormat format = DiagFormat::Text;
    Vec<DiagExplainer> explainers;
    int perf_shown = 0, perf_hidden = 0, proven_safe = 0, sign_reported = 0;
    int color = -1;
    ColorMode mode = ColorMode::Auto;
    bool limit_hit = false;
    bool warn_none = false, werror = false;
    Vec<Pair<String, bool>> werror_names;
    bool enabled[warn_slots] = {};
    bool explicit_set[warn_slots] = {};
    bool asked[warn_slots] = {};
    Vec<Pair<String, bool>> groups;
    bool cxx = false;
    UnorderedSet<Pair<u64, u64>, U64PairHash> seen_warnings;
    Pending pend;
    struct Out {
        String text;
        int tag = -1;
        int nth = 0;
        int suppressed = 0;
        int ordinal = 0;
    };
    Vec<Out> out;
    int follow_ons = 0;
    bool holding = false, all_warnings = false, atexit_set = false;
    int kind_count[warn_count] = {};
    Vec<SrcLoc> kind_hidden[warn_count];
    UnorderedMap<u64, int> error_locs;
    const Vec<u32>* unit_lines = nullptr;
    struct PragmaOp {
        SrcLoc at;
        u8 op;
        u8 level;
        u16 w;
        u32 rank = ~u32{0};
    };
    Vec<String> pragma_names;
    Vec<PragmaOp> pragmas;
    bool pragma_enables[warn_slots] = {};
};
constexpr int shown_per_kind = 3, summary_threshold = 20;
constexpr int report_tag = -2;
DiagState& diag_state();

}

}
