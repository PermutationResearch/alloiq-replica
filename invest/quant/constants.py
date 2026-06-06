"""Quant validation thresholds shared by engine, UI, and research_alpha."""

from __future__ import annotations

# Information coefficient (walk-forward OOS)
MIN_OOS_IC_MONTHS = 12
MIN_PUBLISHABLE_IC = 0.0  # gate requires strictly positive rolling OOS IC
SIGN_FLIP_IC_THRESHOLD = -0.02  # sustained negative IC → invert composite score

# Covariance / risk book
DEFAULT_CORR_WINDOW_DAYS = 250
# RMT-implied aspect ratio q = N/T. Random Matrix Theory shows the sample
# covariance is only well-conditioned when q is small; we cap the book at
# q ≤ 0.25 (N ≤ 0.25 × window) to keep the matrix estimable before MALV.
BOOK_SIZE_FRAC_OF_WINDOW = 0.25  # max risk-book names ≤ RMT q-target × corr window
RMT_Q_TARGET = 0.25
MALV_HEALTHY_MIN = 0.05

# Regime HMM
REGIME_COLLAPSE_PROB = 0.95  # state prob above this = "pinned"
REGIME_COLLAPSE_FRAC = 0.80  # fraction of recent months pinned → collapsed
REGIME_LOOKBACK_MONTHS = 12
TURBULENCE_YEARS = 5

# Multiple-testing haircut (factor stability engine)
DEFLATED_SHARPE_TRIALS = 20  # active factor slots searched
