"""All parameters of the synthetic Bee Bank world, in one place.

SYNTHETIC DATA. Bee Bank and BeeEuro (BE€) are fictional; 1 BE€ = €1.
Every number below is an assumption chosen for the portfolio story. The two
public benchmarks used for calibration are listed in docs/calibration_sources.md.
"""
from datetime import date

# --- Reproducibility ---------------------------------------------------------
SEED = 20240701

# --- Time window: 18 months, programme launches on day 1 ----------------------
START = date(2024, 7, 1)
END = date(2025, 12, 31)          # last action date in the data (inclusive)
YEAR_ENDS = [date(2024, 12, 31), date(2025, 12, 31)]  # year-end cash-out days

# --- Population ---------------------------------------------------------------
N_CUSTOMERS = 40_000
SHARE_UNDER_18_AT_START = 0.025   # aged 16-17 on START; may register after turning 18
SHARE_NO_CURRENT_ACCOUNT = 0.03   # customers with other products only: not eligible
SHARE_JOINT_ACCOUNTS = 0.08       # share of current accounts that are joint
REGIONS = ["North", "South", "East", "West", "Central"]  # generic, fictional

# --- Programme registration (opt-in in the app) --------------------------------
REGISTRATION_SHARE = 0.65         # of eligible main holders, by END
LAUNCH_WAVE_SHARE = 0.70          # of registrants who join in the launch wave
LAUNCH_WAVE_MEAN_DAYS = 20        # launch-wave registration day ~ Exponential
OPT_OUT_SHARE_OF_SLEEPERS = 0.05  # never-earning sleepers who opt out (<= 90 days)

# --- Hidden behavioural segments (shares of registered members) ---------------
SEGMENTS = ["cash_out_hoarder", "partner_shopper", "product_collector", "sleeper"]
SEGMENT_SHARES = {
    "cash_out_hoarder": 0.20,
    "partner_shopper": 0.25,
    "product_collector": 0.15,
    "sleeper": 0.40,
}

# --- Funnel: registration -> first earn ----------------------------------------
# Calibration (option C): ~17% of members earn within 120 days of registering
# (Erste Moneyback covers ~4 months); ~60% have ever earned by END.
# Non-sleepers start earning after a Weibull-distributed delay (shape > 1: slow
# start, the "funnel leak"); most sleepers never start.
TARGET_EARN_WITHIN_120D = 0.17
TARGET_EVER_EARN = 0.60
FIRST_EARN_WEIBULL_SHAPE = 2.5
FIRST_EARN_WEIBULL_SCALE_DAYS = {   # tuned so the two targets above are met
    "cash_out_hoarder": 202,
    "partner_shopper": 172,
    "product_collector": 212,
    "sleeper": None,                # sleepers use SLEEPER_ACTIVATION_PROB
}
# Some sleepers do earn now and then. This offsets the non-sleepers who
# registered too late to earn within the window, so the never-earn share
# roughly equals the sleeper share.
SLEEPER_ACTIVATION_PROB = 0.17      # sleepers who ever start earning organically
SLEEPER_ACTIVATION_DELAY_DAYS = (120, 450)  # ...and they wake up late

# --- Behaviour after the first earn (per active month) ------------------------
PARTNER_TXN_PER_MONTH = {           # Poisson mean, times a customer multiplier
    "cash_out_hoarder": 2.5,
    "partner_shopper": 6.0,
    "product_collector": 1.0,
    "sleeper": 0.4,
}
ENGAGEMENT_GAMMA_SHAPE = 2.0        # customer multiplier ~ Gamma(shape, 1/shape)
MONTHLY_LAPSE_PROB = {              # chance per month of going dormant for good
    "cash_out_hoarder": 0.03,
    "partner_shopper": 0.02,
    "product_collector": 0.04,
    "sleeper": 0.25,
}
SECOND_HOLDER_TXN_RATIO = 0.5       # joint accounts: second holder's spend vs main
REFUND_PROB = 0.03                  # partner purchases later refunded
REFUND_LATE_SHARE = 0.10            # of refunds that happen after 30 days (31-60)

# --- Redemption and year-end cash-out ----------------------------------------
MONTHLY_REDEEM_PROB = {
    "cash_out_hoarder": 0.04,
    "partner_shopper": 0.55,
    "product_collector": 0.25,
    "sleeper": 0.10,
}
REDEEM_SHARE_OF_BALANCE = (0.4, 1.0)   # uniform share of available balance
MIN_REDEEM_EUR = 1.00
YEAR_END_CONVERT_PROB = {
    "cash_out_hoarder": 0.85,
    "partner_shopper": 0.15,
    "product_collector": 0.45,
    "sleeper": 0.35,
}

# --- Credits ------------------------------------------------------------------
MAX_CREDIT_LAG_HOURS = 48
SHARE_CREDITED_WITHIN_24H = 0.75
N_GOODWILL_CREDITS = 300
GOODWILL_AMOUNTS = [5, 10, 15]

# --- Partners (fictional). Cashback rates average ~6% of spend ----------------
# category: (cashback rate, mean spend in €, share of purchases, number of partners)
PARTNER_CATEGORIES = {
    "groceries":     (0.035, 55, 0.24, 3),
    "fuel":          (0.02, 50, 0.10, 2),
    "fashion":       (0.08, 70, 0.12, 4),
    "electronics":   (0.05, 180, 0.05, 2),
    "travel":        (0.08, 260, 0.04, 3),
    "dining":        (0.09, 35, 0.18, 4),
    "home":          (0.06, 90, 0.08, 2),
    "health_beauty": (0.07, 30, 0.11, 2),
    "entertainment": (0.10, 25, 0.08, 2),
}
SPEND_LOGNORMAL_SIGMA = 0.6
TARGET_AVG_CASHBACK = 0.06          # NatWest MyRewards benchmark

# --- Products and offer periods -------------------------------------------------
# product_code: (name, value tier, share holding it at START, yearly base open rate)
PRODUCTS = {
    "SAVINGS":    ("Savings account", "high", 0.35, 0.04),
    "CREDIT_CARD": ("Credit card", "high", 0.30, 0.03),
    "INVESTMENT": ("Investment account", "high", 0.12, 0.015),
    "HOME_INS":   ("Home insurance", "medium", 0.20, 0.02),
    "TRAVEL_INS": ("Travel insurance", "low", 0.10, 0.03),
}
# offer_id: (product, start, end, reward BE€). Only NEW products opened in the
# period earn. The savings offer is the randomized campaign (treatment only).
OFFERS = {
    "OFF_TRAVEL_24": ("TRAVEL_INS", date(2024, 7, 1), date(2024, 8, 31), 10),
    "OFF_CARD_24":   ("CREDIT_CARD", date(2024, 9, 1), date(2024, 10, 31), 30),
    "OFF_INVEST_24": ("INVESTMENT", date(2024, 11, 1), date(2024, 12, 31), 40),
    "OFF_HOME_25":   ("HOME_INS", date(2025, 1, 15), date(2025, 3, 15), 20),
    "OFF_SAVINGS_25": ("SAVINGS", date(2025, 4, 1), date(2025, 5, 31), 50),
    "OFF_INVEST_25": ("INVESTMENT", date(2025, 6, 1), date(2025, 7, 31), 40),
    "OFF_TRAVEL_25": ("TRAVEL_INS", date(2025, 6, 15), date(2025, 8, 31), 10),
    "OFF_CARD_25":   ("CREDIT_CARD", date(2025, 9, 1), date(2025, 10, 31), 30),
}
OFFER_TAKE_UP_PROB = {              # active members without the product, per offer
    "cash_out_hoarder": 0.08,
    "partner_shopper": 0.05,
    "product_collector": 0.35,
    "sleeper": 0.01,
}
PRODUCT_CANCEL_30D_PROB = 0.04      # offer-driven openings cancelled within 30 days

# --- Savings campaign: "50 BE€ for opening a savings account" -----------------
CAMPAIGN_ID = "CMP_SAVINGS_50"
CAMPAIGN_OFFER_ID = "OFF_SAVINGS_25"
CAMPAIGN_START = date(2025, 4, 1)
CAMPAIGN_END = date(2025, 5, 31)
CAMPAIGN_REWARD = 50
HOLDOUT_SHARE = 0.20
TRUE_AVG_UPLIFT = 0.03              # +3 percentage points on the opening rate
CAMPAIGN_BASELINE_RATE = {          # opening rate without the offer
    "cash_out_hoarder": 0.05,
    "partner_shopper": 0.04,
    "product_collector": 0.12,
    "sleeper": 0.02,
}
CAMPAIGN_UPLIFT_WEIGHT = {          # relative uplift; rescaled so the average = 3pp
    "cash_out_hoarder": 1.0,
    "partner_shopper": 0.8,
    "product_collector": 3.0,
    "sleeper": 0.1,
}
# Observable driver of uplift inside a segment (normalized to mean 1 per segment)
UPLIFT_AGE_MULTIPLIER = {"18-34": 1.4, "35-54": 1.0, "55+": 0.6}

# --- App sessions (per month, Poisson, times the engagement multiplier) --------
BASE_SESSIONS_PER_MONTH = 3.0       # everyday banking, every account holder
EXTRA_SESSIONS_ACTIVE_MEMBER = {
    "cash_out_hoarder": 1.0,
    "partner_shopper": 6.0,
    "product_collector": 3.0,
    "sleeper": 0.0,
}
VIEW_BEEEURO_PROB_ACTIVE = 0.50
VIEW_BEEEURO_PROB_INACTIVE_MEMBER = 0.15

# --- Planted data-quality issues -------------------------------------------------
LEDGER_DUPLICATE_SHARE = 0.015      # earn rows re-sent with a new ledger_id
PARTNER_TXN_DUPLICATE_SHARE = 0.01  # exact duplicate rows (same txn_id)

# --- Expected row counts (full run), used by validate.py -----------------------
EXPECTED_ROWS = {
    "customers": (40_000, 40_000),
    "current_accounts": (35_000, 37_500),
    "programme_registrations": (21_000, 25_000),
    "products": (5, 5),
    "product_offers": (8, 8),
    "product_holdings": (40_000, 60_000),
    "partners": (24, 24),
    "partner_transactions": (400_000, 800_000),
    "beeeuro_ledger": (450_000, 900_000),
    "campaigns": (1, 1),
    "campaign_assignment": (10_000, 18_000),
    "app_sessions": (2_000_000, 3_500_000),
}
