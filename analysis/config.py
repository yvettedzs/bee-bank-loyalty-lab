"""Settings and labelled assumptions for the Phase 3 analyses (synthetic data)."""
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DB_PATH = ROOT / "data" / "processed" / "bee_bank.duckdb"
RESULTS_DIR = ROOT / "analysis" / "results"                 # small tables, tracked in git
MEMBER_OUTPUT_DIR = ROOT / "data" / "processed" / "analysis"  # per-member files, git-ignored

RANDOM_STATE = 42
DATA_END = date(2025, 12, 31)

# --- Campaign -------------------------------------------------------------------
CAMPAIGN_START = date(2025, 4, 1)     # features for the uplift model stop the day before
CAMPAIGN_REWARD_BE = 50
CV_FOLDS = 5                          # cross-fitting: every score is out-of-sample
TOP_SHARE = 0.20                      # "persuadables" = top 20% by predicted uplift
TARGETING_DEPTHS = [round(0.05 * i, 2) for i in range(1, 21)]   # 5%, 10%, ..., 100%

# Primary uplift model: logistic regression, the simpler baseline. This choice was
# fixed after the first run; gradient boosting is always shown alongside it for
# transparency, not as a competitor to pick from.
PRIMARY_UPLIFT_MODEL = "logistic"
UPLIFT_MODELS = ["logistic", "gradient_boosting"]

# ==================================================================================
# VALUE ASSUMPTIONS: not from data. Labelled placeholders for the profit framework.
# ==================================================================================
# First-year margin to Bee Bank of one NEW product. Conservative: BeeEuro rewards
# are one-off, so only the first year of margin is set against them.
ASSUMED_FIRST_YEAR_MARGIN_EUR = {
    "SAVINGS": 100,
    "CREDIT_CARD": 120,
    "INVESTMENT": 150,
    "HOME_INS": 60,
    "TRAVEL_INS": 15,
}
# Interchange the bank earns on partner card spend
ASSUMED_INTERCHANGE_DEBIT = 0.002     # 0.2%
ASSUMED_INTERCHANGE_CREDIT = 0.003    # 0.3%
# Card mix (the data doesn't record which card paid): members holding a Bee Bank
# credit card on the purchase date pay 50% of partner spend by credit card;
# everyone else pays 100% by debit card.
ASSUMED_CREDIT_SHARE_FOR_CARD_HOLDERS = 0.5
# Share of partner cashback that partners fund (the bank pays the rest)
ASSUMED_PARTNER_FUNDED_SHARE = 0.5            # base case
PARTNER_FUNDED_SCENARIOS = [0.0, 0.5, 1.0]    # also shown
# Sensitivity ranges
SAVINGS_VALUE_SENSITIVITY_EUR = list(range(50, 201, 10))   # 50 to 200 EUR
MARGIN_SENSITIVITY_MULTIPLIERS = [0.5, 0.75, 1.0, 1.5, 2.0]  # x each product's placeholder margin

# Kept for the targeting curve: the value of a new savings account
ASSUMED_VALUE_NEW_SAVINGS_ACCOUNT_EUR = ASSUMED_FIRST_YEAR_MARGIN_EUR["SAVINGS"]

# --- Segmentation ---------------------------------------------------------------------
N_SEGMENTS = 4
K_RANGE = range(2, 9)                 # silhouette check for k = 2..8
SILHOUETTE_SAMPLE = 5000
