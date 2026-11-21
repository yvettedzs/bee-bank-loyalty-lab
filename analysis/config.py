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

# ASSUMPTION (not from data): the value to Bee Bank of one new savings account
# opened because of the campaign. Used only to mark where targeting stops paying off.
ASSUMED_VALUE_NEW_SAVINGS_ACCOUNT_EUR = 100

# --- Segmentation ---------------------------------------------------------------------
N_SEGMENTS = 4
K_RANGE = range(2, 9)                 # silhouette check for k = 2..8
SILHOUETTE_SAMPLE = 5000
