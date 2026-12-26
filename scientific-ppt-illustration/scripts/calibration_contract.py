# SPDX-License-Identifier: MIT
"""Source-bound contract: no inferred weighting, origin constraint, preprocessing or inverse uncertainty."""
import math

# Reader options and visual settings actually consumed by this specific analysis pipeline.
_FIELDS=set("""id mode source x y axes responses delimiter encoding sheet header_row rows columns missing
colors tick_direction minor_ticks max_ticks symbol_pt tick_length_pt text_bold legend_pt major_tick_pt
minor_tick_pt group_curves model weighting fit_intercept through_origin confidence extrapolate""".split())
_GLOBAL=set("""model regression calibration calibration_model weighting weight weights weight_column
sigma sigma_column fit_intercept intercept fixed_intercept through_origin force_origin confidence
confidence_level confidence_interval ci_level fit_range range fit_window responses extrapolate
dilution_factor inverse_prediction_interval""".split())

def settings(job,config=None):
    if config and (_GLOBAL.intersection(config) or any(k.startswith(("calibration_","regression_","fit_options")) for k in config)):
        raise ValueError("Declare the calibration model/interval on each calibration job, not at project scope")
    unknown=sorted(set(job)-_FIELDS)
    if unknown:
        raise ValueError(f"Unsupported calibration fields {unknown}. Only unweighted ordinary least squares with a fitted intercept is implemented; no supplied uncertainty, weight, blank or other operation will be silently discarded")
    if (job.get("model","ols") not in ("ols","linear","unweighted_ols")
            or job.get("weighting","unweighted") not in ("none","unweighted","equal")
            or job.get("fit_intercept",True) is not True or job.get("through_origin",False) is not False):
        raise ValueError("This calibration is unweighted OLS with a freely fitted intercept. Weighted, robust and through-origin calibrations are not substituted with an ordinary line")
    if job.get("extrapolate",False) is not False:
        raise ValueError("Calibration inversion is bounded to the measured standard range; no extrapolation")
    if job.get("missing","reject")!="reject" or ("rows" in job and "columns" not in job):
        raise ValueError("Supply explicit measured standard columns for a row interval; no unbound filtering, gap filling or imputation")
    confidence=job.get("confidence",0.95)
    if (type(confidence) not in (int,float) or not 0<confidence<1 or
            not math.isfinite(confidence) or not 0<(1-confidence)/2<.5):
        raise ValueError("The two-sided slope confidence must be a finite numeric fraction strictly between 0 and 1, e.g. 0.99")
    return {"method":"ordinary_least_squares","weighting":"equal_per_input_row","intercept":"fitted",
            "slope_confidence":confidence,"interval":"two_sided_student_t_slope","extrapolate":False}
