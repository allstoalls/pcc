# Proof map

Each Agda symbol of the modules below and the checked Python declaration
that corresponds to it, for ChurchTuring revision `7aaed61`. `f.g` is the
helper `g` in the `where` block of `f`. The test suite checks that every
Python name below is a checked declaration and that no declaration of these
modules is missing from this file.

Statements differ in three ways. Arguments that Agda leaves implicit are
ordinary parameters wherever the proof computes with them. The Agda edition
proves `whnIn-after-β` and `whnIn-after-β*` by mutual recursion; one Python
function covers both, because the checker has no mutual recursion. The record
of `AbstractLob` has its sentences and theorems as parameters where Agda has
them as fields, and the declarations of its module `For`, which Agda opens for
one system, each take the system.


## LambdaDeBruijn: `lambda_de_bruijn`

| Agda | Python |
| --- | --- |
| `Term` | `Term` |
| `Var` | `Var` |
| `Lam` | `Lam` |
| `App` | `App` |
| `lift` | `lift` |
| `subst` | `subst` |
| `Rename` | `Rename` |
| `ext` | `ext` |
| `rename` | `rename` |
| `Subst` | `Subst` |
| `exts` | `exts` |
| `⟪_⟫` | `subst_all` |
| `ids` | `ids` |
| `subst-zero` | `subst_zero` |
| `_[_]` | `subst1` |
| `var-inj` | `var_inj` |
| `lam-inj` | `lam_inj` |
| `app-inj₁` | `app_inj1` |
| `app-inj₂` | `app_inj2` |

## LambdaSubstitution: `lambda_substitution`

| Agda | Python |
| --- | --- |
| `rename-ext-cong` | `rename_ext_cong` |
| `rename-cong` | `rename_cong` |
| `exts-cong` | `exts_cong` |
| `subst-cong` | `subst_cong` |
| `ext-id` | `ext_id` |
| `exts-ids` | `exts_ids` |
| `rename-id` | `rename_id` |
| `sub-id` | `sub_id` |
| `ext-comp` | `ext_comp` |
| `rename-comp` | `rename_comp` |
| `rename-exts` | `rename_exts` |
| `rename-subst-dist` | `rename_subst_dist` |
| `subst-ext` | `subst_ext` |
| `subst-rename-dist` | `subst_rename_dist` |
| `subst-exts` | `subst_exts` |
| `subst-comp` | `subst_comp` |
| `rename-subst-commute` | `rename_subst_commute` |
| `rename-subst-commute.lemma` | `rename_subst_zero` |
| `subst-commute` | `subst_commute` |
| `subst-commute.lemma` | `subst_subst_zero` |

Python only: `SameRename`, `SameSubst`, `cong_app`.

## LambdaUntyped: `lambda_untyped`

| Agda | Python |
| --- | --- |
| `_→β_` | `Step` |
| `beta` | `Beta` |
| `app₁` | `App1` |
| `app₂` | `App2` |
| `lam` | `Under` |
| `_→β*_` | `Steps` |
| `beta-refl` | `BetaRefl` |
| `beta-step` | `BetaStep` |
| `Normal` | `Normal` |
| `trans-β*` | `trans_steps` |
| `cong-appL` | `cong_app_l` |
| `cong-appR` | `cong_app_r` |
| `cong-lam` | `cong_lam` |
| `Confluence` | `Confluence` |

## LambdaParallel: `lambda_parallel`

| Agda | Python |
| --- | --- |
| `_⇒_` | `Par` |
| `par-var` | `ParVar` |
| `par-lam` | `ParLam` |
| `par-app` | `ParApp` |
| `par-beta` | `ParBeta` |
| `par-refl` | `par_refl` |
| `beta⊆par` | `beta_to_par` |
| `par⊆β*` | `par_to_steps` |
| `_⇒*_` | `Pars` |
| `par-refl*` | `ParsRefl` |
| `par-step*` | `ParsStep` |
| `β*⊆⇒*` | `steps_to_pars` |
| `⇒*⊆β*` | `pars_to_steps` |
| `par-rename` | `par_rename` |
| `Par-Subst` | `ParSubst` |
| `par-exts` | `par_exts` |
| `par-subst` | `par_subst` |
| `sub-par` | `sub_par` |
| `sub-par.pσ` | `par_subst_zero` |
| `_⁺` | `develop` |
| `par-triangle` | `par_triangle` |
| `par-diamond` | `par_diamond` |
| `strip` | `strip` |
| `par-confluence` | `par_confluence` |
| `confluence` | `CONFLUENCE` |
| `unique-normal` | `unique_normal` |

Python only: `Known`, `step_target`, `par_target`, `pars_target`, `confluence`.

## LambdaWeakHead: `lambda_weak_head`

| Agda | Python |
| --- | --- |
| `_→wh_` | `WhStep` |
| `wh-beta` | `WhBeta` |
| `wh-app` | `WhApp` |
| `IsWhnf` | `IsWhnf` |
| `wh→β` | `wh_to_beta` |
| `wh-deterministic` | `wh_deterministic` |
| `whnf-var` | `whnf_var` |
| `whnf-lam` | `whnf_lam` |
| `normal→whnf` | `normal_to_whnf` |
| `whnf-app-function` | `whnf_app_function` |
| `whnf-app-not-lam` | `whnf_app_not_lam` |
| `whnf-app` | `whnf_app` |
| `not-lam-after-β` | `not_lam_after_step` |
| `whnf-after-β` | `whnf_after_step` |
| `whnf-after-β*` | `whnf_after_steps` |
| `wh-rename` | `wh_rename` |
| `wh-subst` | `wh_subst` |
| `β-subst` | `step_subst` |
| `β*-subst` | `steps_subst` |
| `β*-subst-arg` | `steps_subst_arg` |
| `reduces-subst` | `reduces_subst` |
| `_→int_` | `IntStep` |
| `int-lam` | `IntLam` |
| `int-appL` | `IntAppL` |
| `int-appR` | `IntAppR` |
| `β-dichotomy` | `beta_dichotomy` |
| `wh-after-internal` | `wh_after_internal` |
| `WHNIn` | `WHNIn` |
| `HasWhnfEval` | `HasWhnfEval` |
| `whnIn-from-whnf` | `whn_in_from_whnf` |
| `whnIn-weaken` | `whn_in_weaken` |
| `hasWhnfEval-from-whnf` | `has_whnf_eval_from_whnf` |
| `hasWhnfEval-prepend` | `has_whnf_eval_prepend` |
| `whnIn-after-β` | `whn_in_after_steps` |
| `whnIn-after-β*` | `whn_in_after_steps` |
| `whnf-reduct-from-bound` | `whnf_reduct_from_bound` |
| `whnf-reduct-from-eval` | `whnf_reduct_from_eval` |
| `loop-no-whnf-eval` | `loop_no_whnf_eval` |
| `loop-no-whnf-eval.descend` | `loop_exceeds_bound` |

Python only: `cong_app_function`, `no_step_from_variable`, `no_step_from_abstraction`, `NotLam`, `var_not_lam`, `app_not_lam`, `lam_applied_steps`, `no_step_from_stuck_app`, `Loop`.

## LambdaStandardization: `lambda_standardization`

| Agda | Python |
| --- | --- |
| `SRed` | `SRed` |
| `sr-head` | `SrHead` |
| `sr-int` | `SrInt` |
| `sr-var` | `SrVar` |
| `sr-lam` | `SrLam` |
| `sr-app` | `SrApp` |
| `internal-refl` | `internal_refl` |
| `standard-refl` | `standard_refl` |
| `standard→β*` | `standard_to_steps` |
| `standard-app` | `standard_app` |
| `standard-rename` | `standard_rename` |
| `StandardSubst` | `StandardSubst` |
| `standard-exts` | `standard_exts` |
| `standard-subst` | `standard_subst` |
| `standard-single-subst` | `standard_single_subst` |
| `standard-single-subst.pointwise` | `standard_subst_zero` |
| `standard-β` | `standard_step` |
| `standard-β*` | `standard_steps` |
| `standardize` | `standardize` |
| `internal-preserves-not-lam` | `internal_preserves_not_lam` |
| `internal-reflects-whnf` | `internal_reflects_whnf` |
| `eval-from-standard` | `eval_from_standard` |
| `eval-from-whnf-reduct` | `eval_from_whnf_reduct` |
| `eval-from-normal-reduct` | `eval_from_normal_reduct` |
| `loop-no-normal-form` | `loop_no_normal_form` |

## LambdaNormalization: `lambda_normalization`

| Agda | Python |
| --- | --- |
| `normal-reduction-identity` | `normal_reduction_identity` |
| `normal-parallel-identity` | `normal_parallel_identity` |
| `development-monotone` | `development_monotone` |
| `developIter` | `develop_iter` |
| `iterate-monotone` | `iterate_monotone` |
| `development-reduces` | `development_reduces` |
| `normal-development-fixed` | `normal_development_fixed` |
| `iterate-reduces` | `iterate_reduces` |
| `parallel-normalization` | `parallel_normalization` |
| `development-normalizes` | `development_normalizes` |
| `normal-lam` | `normal_lam` |
| `normal-lam-body` | `normal_lam_body` |
| `normal-app-function` | `normal_app_function` |
| `normal-app-argument` | `normal_app_argument` |
| `normal-neutral-app` | `normal_neutral_app` |
| `normal?` | `is_normal` |
| `normalFormAt` | `normal_form_at` |
| `normalFormAt-sound` | `normal_form_at_sound` |
| `normalFormAt-success` | `normal_form_at_success` |
| `normalFormAt-reject` | `normal_form_at_reject` |
| `normalFormAt-complete` | `normal_form_at_complete` |

Python only: `no_step_from_var`, `lam_steps`, `lam_body_steps`, `app_function_steps`, `app_argument_steps`, `neutral_app_steps`.

## WeakHeadExamples: `weak_head_examples`

| Agda | Python |
| --- | --- |
| `identity` | `IDENTITY` |
| `selfApp` | `SELF_APP` |
| `omega` | `OMEGA` |
| `omega-no-normal-form` | `omega_no_normal_form` |
| `lambda-omega-terminates-at-head` | `lambda_omega_terminates_at_head` |
| `lambda-omega-not-normal` | `lambda_omega_not_normal` |
| `erasingTerm` | `ERASING_TERM` |
| `erasingTerm-normalizes` | `erasing_term_normalizes` |
| `identity-normal` | `identity_normal` |
| `erasingTerm-head-terminates` | `erasing_term_head_terminates` |

Python only: `omega_pass`, `identity_steps`.

## AbstractLob: `abstract_lob`

| Agda | Python |
| --- | --- |
| `ProvabilitySystem` | `ProvabilitySystem` |
| `For.Consistent` | `Consistent` |
| `For.con` | `con` |
| `For.imp-self` | `imp_self` |
| `For.weaken` | `weaken` |
| `For.mp-under` | `mp_under` |
| `For.trans` | `imp_trans` |
| `For.box-mp` | `box_mp` |
| `For.box-mono` | `box_mono` |
| `For.box-diag-imp-box` | `box_diag_imp_box` |
| `For.lob` | `lob` |
| `For.compose-internal` | `compose_internal` |
| `For.lob-internal` | `lob_internal` |
| `For.not-thm-con` | `not_thm_con` |
| `For.not-thm-reflection` | `not_thm_reflection` |
| `trueBox` | `TRUE_BOX` |
| `trueBox-consistent` | `true_box_consistent` |

Python only: `System`, `true_box_keeps_silent`.
