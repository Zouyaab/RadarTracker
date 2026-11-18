"""Upgrade 3: track quality and plain-language explanations built only from real numbers.

Quality (0-100) = 100 * (0.50 hit score: (hit ratio over the last 10 scans - 0.5) / 0.5, clipped to [0, 1]
                       + 0.20 innovation consistency (mean NIS inside its chi-square 95% bounds)
                       + 0.20 position certainty (1 at sigma <= 25 m, 0 at >= 200 m)
                       + 0.10 age (full after 20 s)).
GOOD >= 70, FAIR >= 40, else POOR.
"""
from __future__ import annotations

import math
from typing import Any

import numpy as np
from scipy.stats import chi2

from .tracking.tracker import Track, TrackerConfig

W_HIT, W_NIS, W_SIGMA, W_AGE = 0.50, 0.20, 0.20, 0.10


def nis_bounds(k: int) -> tuple[float, float]:
    """95% bounds for the mean of k NIS values with 2 degrees of freedom."""
    return float(chi2.ppf(0.025, 2 * k) / k), float(chi2.ppf(0.975, 2 * k) / k)


def quality(trk: Track, t: float) -> dict[str, Any]:
    hit_ratio = sum(trk.hit10) / len(trk.hit10)
    if trk.nis_hist:
        k = len(trk.nis_hist)
        nis_mean = float(np.mean(trk.nis_hist))
        lo, hi = nis_bounds(k)
        if nis_mean > hi:
            nis_score = max(0.0, 1.0 - (nis_mean - hi) / hi)
        elif nis_mean < lo:
            nis_score = 0.8  # conservative filter: less harmful than overconfident
        else:
            nis_score = 1.0
    else:
        nis_mean, lo, hi, nis_score = None, None, None, 0.5
    sigma = math.sqrt(max((trk.P[0, 0] + trk.P[1, 1]) / 2.0, 0.0))
    sigma_score = min(max(1.0 - (sigma - 25.0) / 175.0, 0.0), 1.0)
    age = t - trk.born_t
    age_score = min(age / 20.0, 1.0)
    hit_score = min(max((hit_ratio - 0.5) / 0.5, 0.0), 1.0)  # half the scans missing = no confidence from hits
    score = 100.0 * (W_HIT * hit_score + W_NIS * nis_score + W_SIGMA * sigma_score + W_AGE * age_score)
    level = "GOOD" if score >= 70 else "FAIR" if score >= 40 else "POOR"
    return {
        "score": round(score, 1), "level": level,
        "hit_ratio": round(hit_ratio, 2), "hit_score": round(hit_score, 2), "hits": int(sum(trk.hit10)), "window": len(trk.hit10),
        "nis_mean": None if nis_mean is None else round(nis_mean, 2),
        "nis_bounds": None if lo is None else [round(lo, 2), round(hi, 2)],
        "nis_score": round(nis_score, 2),
        "sigma_m": round(sigma, 1), "sigma_score": round(sigma_score, 2),
        "age_s": round(age, 1), "age_score": round(age_score, 2),
        "weights": {"hit": W_HIT, "nis": W_NIS, "sigma": W_SIGMA, "age": W_AGE},
    }


def track_explain(trk: Track, cfg: TrackerConfig, feed_healthy: bool, dark_after_s: float, link_gate_sigma: float) -> dict[str, Any]:
    gate = cfg.gate
    reasons: list[str] = []
    q_hits = sum(trk.hits)
    # Status
    if trk.status == "tentative":
        reasons.append(f"Tentative: {q_hits} of the last {len(trk.hits)} scans had a plot; confirmation needs {cfg.m} of {cfg.n}.")
    elif trk.status == "coasting":
        reasons.append(f"Coasting: no plot for {trk.misses} scan(s); deleted after {cfg.max_misses} misses in a row.")
    else:
        reasons.append(f"Confirmed: {q_hits} of the last {len(trk.hits)} scans had a plot (needs {cfg.m} of {cfg.n}).")
    # Association
    if trk.last_d2 is not None and trk.last_plot_id is not None:
        reasons.append(f"Last plot P{trk.last_plot_id} associated at d² = {round(trk.last_d2, 2):.1f} (gate {gate:.2f}, 99%).")
    elif trk.candidates:
        pid, d2 = trk.candidates[0]
        reasons.append(f"No plot inside the gate this scan: closest was P{pid} at d² = {d2:.1f} > {gate:.2f}.")
    # Classification
    sig = None if trk.adsb_sigma is None else round(trk.adsb_sigma, 2)
    if trk.klass == "cooperative" and trk.icao:
        reasons.append(f"Matched to ADS-B {trk.icao}" + (f", {sig:.1f} σ from the radar track." if sig is not None else "."))
    elif trk.klass == "dark":
        near = f"nearest ADS-B is {sig:.1f} σ away" if sig is not None else "no ADS-B report anywhere"
        reasons.append(f"No ADS-B within {link_gate_sigma:.1f} σ for {trk.silent_s:.0f} s while the feed is healthy ({near}), so DARK.")
    elif trk.klass == "clutter_suspect":
        mean_speed = float(np.mean(trk.speed_hist)) if trk.speed_hist else 0.0
        reasons.append(f"Mean speed {mean_speed:.1f} m/s and wandering heading over {len(trk.speed_hist)} scans, so clutter suspect (bird or turbine).")
    elif trk.is_confirmed:
        if trk.slow:
            reasons.append(f"Slow mover ({trk.speed:.1f} m/s): waiting for the clutter classifier before calling it DARK.")
        elif not feed_healthy:
            reasons.append("ADS-B feed is silent, so DARK and COOPERATIVE cannot be told apart: UNKNOWN.")
        else:
            reasons.append(f"No ADS-B match for {trk.silent_s:.0f} s; DARK after {dark_after_s:.0f} s.")
    # Motion
    mp = trk.filt.mode_probs
    names = ["straight", "turning", "manoeuvring"]
    best = int(np.argmax(mp))
    reasons.append(f"IMM: {mp[best] * 100:.0f}% {names[best]} at {trk.speed:.1f} m/s, heading {trk.heading:.0f}°.")
    if trk.adsb_mismatch:
        reasons.append("ADS-B and radar disagree beyond the chi-square limit for 3 scans: possible spoofing or faulty avionics.")
    if trk.restricted_zone:
        reasons.append("Inside a restricted zone without ADS-B.")

    return {
        "last_plot_id": trk.last_plot_id,
        "d2": None if trk.last_d2 is None else round(trk.last_d2, 2),
        "gate": round(gate, 2),
        "gate_center": None if trk.gate_center is None else [round(float(v), 1) for v in trk.gate_center],
        "gate_cov": None if trk.gate_cov is None else [[round(float(v), 1) for v in row] for row in trk.gate_cov],
        "candidates": [{"plot_id": pid, "d2": round(d2, 2), "inside": d2 <= gate} for pid, d2 in trk.candidates],
        "adsb_sigma": None if sig is None else round(sig, 2),
        "adsb_near": trk.adsb_near,
        "reasons": reasons,
    }


def conflict_explain(cpa_m: float, tcpa_s: float, prob: float, level: str, sep_m: float, n_samples: int,
                     thresholds: tuple[tuple[float, float], ...]) -> dict[str, Any]:
    names = ["advisory", "caution", "warning"]
    t_lim, p_lim = thresholds[names.index(level)]
    cpa_m, tcpa_s, prob = round(cpa_m, 1), round(tcpa_s, 1), round(prob, 3)
    reason = (f"Predicted to pass {cpa_m:.0f} m apart (minimum {sep_m:.0f} m) in {tcpa_s:.0f} s; "
              f"{prob * 100:.0f}% of {n_samples} sampled futures come closer than {sep_m:.0f} m, "
              f"so {level.upper()} (needs < {t_lim:.0f} s and > {p_lim * 100:.0f}%).")
    return {"cpa_m": round(cpa_m, 1), "tcpa_s": round(tcpa_s, 1), "prob": round(prob, 3), "separation_m": sep_m,
            "samples": n_samples, "rule": {"tcpa_below_s": t_lim, "prob_above": p_lim}, "reason": reason}
