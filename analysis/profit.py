"""Profit framework: where should the next BeeEuro go? (synthetic data)

Success measure
    incremental profit = margin from behaviour the programme CAUSED - net BeeEuros paid
    return per BeeEuro = margin caused / net BeeEuros paid        (> 1.0 = profitable)

All margins and the partner-funded share are labelled ASSUMPTIONS in
analysis/config.py, not data.

Two kinds of evidence, labelled on every row:
  * causal: the savings campaign, measured against its randomised holdout
  * correlational: everything at programme level. There is no programme holdout,
    so these rows are upper bounds: they assume ALL the behaviour was caused by
    the programme. Every such row points to the fix: a permanent 5% programme
    holdout (docs/future_data_needs.md, section 1).
"""
import numpy as np
import pandas as pd

from analysis import campaign, config

CAUSAL = "causal (randomised holdout)"
TO_MAKE_CAUSAL = ("to make it causal: a permanent 5% programme-level holdout "
                  "(docs/future_data_needs.md, section 1)")
CORRELATIONAL = f"correlational: upper bound, assumes all behaviour was caused by the programme; {TO_MAKE_CAUSAL}"
BORROWED = f"correlational, using the savings campaign's measured incremental share as a stand-in; {TO_MAKE_CAUSAL}"


def _ratio(num: float, den: float):
    return float(num / den) if den > 0 else None


# --- Campaign (causal) ------------------------------------------------------------

def net_campaign_paid(frames: dict[str, pd.DataFrame]) -> pd.Series:
    """Net BE€ paid per member for the campaign: payout minus payouts reversed (cancelled accounts)."""
    led = frames["ledger"]
    earns = led[led["entry_type"] == "earn_campaign"]
    rev = led[(led["entry_type"] == "reversal") & led["reverses_ledger_id"].isin(set(earns["ledger_id"]))]
    return pd.concat([earns, rev]).groupby("member_id")["amount_be"].sum()


def campaign_profit(df: pd.DataFrame, margin: float) -> dict:
    """Incremental profit and return per BE€ for the members in df (treated + holdout).

    df: treated, opened, payout_be, net_paid_be (per member).
    """
    t, h = df[df["treated"] == 1], df[df["treated"] == 0]
    d, lo, hi = campaign.diff_ci(int(t["opened"].sum()), len(t), int(h["opened"].sum()), len(h))
    n_t = len(t)
    incr, incr_lo, incr_hi = n_t * d, n_t * lo, n_t * hi
    gross = float(t["payout_be"].sum())
    net = float(t["net_paid_be"].sum())
    return {
        "n_treatment": n_t, "n_holdout": len(h),
        "uplift_pp": round(d * 100, 3),
        "incremental_accounts": round(incr, 1),
        "incremental_accounts_ci95": [round(incr_lo, 1), round(incr_hi, 1)],
        "gross_paid_be": gross, "net_paid_be": net,
        "margin_per_account_eur": margin,
        "margin_caused_eur": round(margin * incr, 2),
        "incremental_profit_eur": round(margin * incr - net, 2),
        "incremental_profit_ci95_eur": [round(margin * incr_lo - net, 2), round(margin * incr_hi - net, 2)],
        "return_per_be": round(_ratio(margin * incr, net), 4),
        "return_per_be_ci95": [round(_ratio(margin * incr_lo, net), 4), round(_ratio(margin * incr_hi, net), 4)],
        # The account value at which return = 1.0
        "break_even_value_per_account_eur": round(net / incr, 2) if incr > 0 else None,
        "gross_cost_per_incremental_account_eur": round(gross / incr, 2) if incr > 0 else None,
        "evidence": CAUSAL,
    }


def top_share(df: pd.DataFrame, score: pd.Series, share: float = config.TOP_SHARE) -> pd.DataFrame:
    """The top `share` of campaign members by predicted uplift (out-of-sample scores)."""
    order = score.loc[df.index].sort_values(ascending=False)
    return df.loc[order.index[: int(round(share * len(order)))]]


def campaign_scenarios(df: pd.DataFrame, scores: pd.DataFrame) -> dict[str, pd.DataFrame]:
    """Everyone vs the top 20% (each uplift model)."""
    out = {"all_targeted": df}
    for model in config.UPLIFT_MODELS:
        out[f"top_20pct_{model}"] = top_share(df, scores[model])
    return out


def savings_value_sensitivity(scenarios: dict[str, pd.DataFrame]) -> pd.DataFrame:
    """Return per BE€ and incremental profit for a savings-account value of 50-200 EUR."""
    rows = []
    for name, d in scenarios.items():
        base = campaign_profit(d, 0)
        be = base["break_even_value_per_account_eur"]
        for value in config.SAVINGS_VALUE_SENSITIVITY_EUR:
            r = campaign_profit(d, value)
            rows.append({"scenario": name, "value_per_account_eur": value,
                         "incremental_profit_eur": r["incremental_profit_eur"],
                         "return_per_be": r["return_per_be"],
                         "profitable": r["return_per_be"] > 1.0,
                         "break_even_value_eur": be,
                         "is_break_even_step": be is not None and value - 10 < be <= value,
                         "evidence": CAUSAL})
    return pd.DataFrame(rows)


# --- Programme level (correlational) --------------------------------------------------

def interchange_per_txn(frames: dict[str, pd.DataFrame], tx: pd.DataFrame) -> pd.Series:
    """Interchange per transaction (EUR, by txn_id), with the assumed debit/credit mix."""
    cards = frames["holdings"][frames["holdings"]["product_code"] == "CREDIT_CARD"][["member_id", "opened_at", "closed_at"]]
    t = tx.merge(cards, on="member_id", how="left")
    holds = t["opened_at"].notna() & (t["opened_at"] <= t["txn_ts"]) & (t["closed_at"].isna() | (t["closed_at"] > t["txn_ts"]))
    t["credit_share"] = np.where(holds, config.ASSUMED_CREDIT_SHARE_FOR_CARD_HOLDERS, 0.0)
    t = t.sort_values("credit_share").drop_duplicates("txn_id", keep="last").set_index("txn_id")
    rate = t["credit_share"] * config.ASSUMED_INTERCHANGE_CREDIT + (1 - t["credit_share"]) * config.ASSUMED_INTERCHANGE_DEBIT
    return (t["amount_eur"] * rate).reindex(tx["txn_id"]).fillna(0.0)


_interchange = interchange_per_txn   # internal alias


def partner_cashback_economics(frames: dict[str, pd.DataFrame]) -> tuple[pd.DataFrame, dict]:
    """Interchange vs cashback, for each partner-funded share scenario."""
    tx = frames["partner_txns"]
    kept = tx[~tx["is_refunded"].astype(bool)]                     # refunded spend earns no interchange
    interchange = float(_interchange(frames, kept).sum())
    spend = float(kept["amount_eur"].sum())

    led = frames["ledger"]
    earns = led[led["entry_type"] == "earn_partner"]
    rev = led[(led["entry_type"] == "reversal") & led["reverses_ledger_id"].isin(set(earns["ledger_id"]))]
    cashback_net = float(earns["amount_be"].sum() + rev["amount_be"].sum())

    rows = []
    for share in config.PARTNER_FUNDED_SCENARIOS:
        bank_paid = cashback_net * (1 - share)
        rows.append({"partner_funded_share": share, "is_base_case": share == config.ASSUMED_PARTNER_FUNDED_SHARE,
                     "partner_spend_eur": round(spend, 2), "interchange_eur": round(interchange, 2),
                     "cashback_net_be": round(cashback_net, 2), "bank_paid_be": round(bank_paid, 2),
                     "incremental_profit_upper_bound_eur": round(interchange - bank_paid, 2),
                     "return_per_be_upper_bound": round(interchange / bank_paid, 4) if bank_paid > 0 else None,
                     "note": "bank pays nothing: return not defined" if bank_paid == 0 else "",
                     "evidence": CORRELATIONAL})
    finding = {
        "name": "Interchange can't pay for partner cashback",
        "average_interchange_rate": round(interchange / spend, 5),
        "average_cashback_rate": round(cashback_net / spend, 5),
        "interchange_covers_share_of_cashback": round(interchange / cashback_net, 4),
        "partner_funded_share_needed_to_break_even": round(1 - interchange / cashback_net, 4),
        "text": (f"Interchange earns about {interchange / spend:.2%} of partner spend, while cashback costs about "
                 f"{cashback_net / spend:.1%}. Even if every euro of partner spend were caused by the programme, "
                 f"interchange would cover only {interchange / cashback_net:.0%} of the cashback. Partner cashback can "
                 f"only be profitable for Bee Bank if partners fund at least "
                 f"{1 - interchange / cashback_net:.0%} of it."),
        "evidence": CORRELATIONAL,
    }
    return pd.DataFrame(rows), finding


def product_reward_economics(frames: dict[str, pd.DataFrame], borrowed_incremental_share: float) -> pd.DataFrame:
    """Product offers (not the savings campaign): rewards paid vs first-year margin, with margin sensitivity.

    Two incrementality cases, both correlational:
      upper bound : every rewarded opening was caused by the offer
      borrowed    : the savings campaign's measured incremental share applies
    Cancelled (reversed) openings earn no margin.
    """
    led = frames["ledger"]
    earns = led[led["entry_type"] == "earn_product"]
    rev = led[(led["entry_type"] == "reversal") & led["reverses_ledger_id"].isin(set(earns["ledger_id"]))]
    product = frames["holdings"].set_index("holding_id")["product_code"]
    e = earns.assign(product_code=earns["source_id"].map(product),
                     reversed=earns["ledger_id"].isin(set(rev["reverses_ledger_id"])))
    rev_by_product = rev.assign(product_code=rev["source_id"].map(product)).groupby("product_code")["amount_be"].sum()

    rows = []
    for code, g in e.groupby("product_code"):
        kept = int((~g["reversed"]).sum())
        net_paid = float(g["amount_be"].sum() + rev_by_product.get(code, 0.0))
        base_margin = config.ASSUMED_FIRST_YEAR_MARGIN_EUR[code]
        for mult in config.MARGIN_SENSITIVITY_MULTIPLIERS:
            margin = base_margin * mult
            for case, inc_share, evidence in [("upper_bound", 1.0, CORRELATIONAL),
                                              ("borrowed_campaign_share", borrowed_incremental_share, BORROWED)]:
                caused = margin * kept * inc_share
                rows.append({"product_code": code, "rewarded_openings": len(g), "kept_openings": kept,
                             "net_reward_paid_be": round(net_paid, 2),
                             "margin_multiplier": mult, "first_year_margin_eur": margin,
                             "is_base_margin": mult == 1.0,
                             "incrementality_case": case, "incremental_share": round(inc_share, 4),
                             "margin_caused_eur": round(caused, 2),
                             "incremental_profit_eur": round(caused - net_paid, 2),
                             "return_per_be": round(_ratio(caused, net_paid), 4),
                             "break_even_margin_eur": round(net_paid / (kept * inc_share), 2) if kept else None,
                             "evidence": evidence})
    return pd.DataFrame(rows)


def returns_by_earn_type(frames: dict[str, pd.DataFrame], campaign_all: dict, partner: pd.DataFrame,
                         products: pd.DataFrame) -> pd.DataFrame:
    """One row per way of earning, base-case assumptions, with its evidence label."""
    base_partner = partner[partner["is_base_case"]].iloc[0]
    base_products = products[products["is_base_margin"]]
    led = frames["ledger"]
    goodwill = float(led.loc[led["entry_type"] == "goodwill", "amount_be"].sum())
    rows = [
        {"earn_type": "Savings campaign (50 BE€)", "net_bank_paid_be": campaign_all["net_paid_be"],
         "margin_caused_eur": campaign_all["margin_caused_eur"], "evidence": CAUSAL},
        {"earn_type": "Partner cashback", "net_bank_paid_be": float(base_partner["bank_paid_be"]),
         "margin_caused_eur": float(base_partner["interchange_eur"]), "evidence": CORRELATIONAL},
    ]
    for case, evidence in [("upper_bound", CORRELATIONAL), ("borrowed_campaign_share", BORROWED)]:
        p = base_products[base_products["incrementality_case"] == case]
        rows.append({"earn_type": f"Product offers ({case.replace('_', ' ')})",
                     "net_bank_paid_be": float(p["net_reward_paid_be"].sum()),
                     "margin_caused_eur": float(p["margin_caused_eur"].sum()), "evidence": evidence})
    rows.append({"earn_type": "Goodwill credits", "net_bank_paid_be": goodwill, "margin_caused_eur": 0.0,
                 "evidence": "no margin: service gesture"})
    out = pd.DataFrame(rows)
    out["incremental_profit_eur"] = out["margin_caused_eur"] - out["net_bank_paid_be"]
    out["return_per_be"] = (out["margin_caused_eur"] / out["net_bank_paid_be"]).where(out["net_bank_paid_be"] > 0)
    out["partner_funded_share"] = config.ASSUMED_PARTNER_FUNDED_SHARE
    return out.round(4)


def opening_figures(frames: dict[str, pd.DataFrame], by_earn: pd.DataFrame, products: pd.DataFrame) -> dict:
    """The figures the story's opening quotes that aren't elsewhere in results.json.

    - partner cashback's share of all net BeeEuros issued (earn credits + goodwill - reversals;
      a reversal counts against the type of the earn it reverses)
    - product offers' return per BE€ on the incremental-share-ADJUSTED basis (the savings
      campaign's measured incremental share applied), pooled and by product
    """
    led = frames["ledger"]
    earn_type = led.loc[led["entry_type"].str.startswith("earn_")].set_index("ledger_id")["entry_type"]
    issued = led[led["entry_type"].str.startswith("earn_") | led["entry_type"].isin(["goodwill", "reversal"])]
    category = issued["entry_type"].where(issued["entry_type"] != "reversal", issued["reverses_ledger_id"].map(earn_type))
    net = issued.groupby(category)["amount_be"].sum()
    adjusted = products[products["is_base_margin"] & (products["incrementality_case"] == "borrowed_campaign_share")]
    pooled = by_earn.loc[by_earn["earn_type"] == "Product offers (borrowed campaign share)", "return_per_be"].iloc[0]
    return {
        "partner_share_of_net_issued": round(float(net["earn_partner"] / net.sum()), 4),
        "net_issued_be": round(float(net.sum()), 2),
        "partner_cashback_net_be": round(float(net["earn_partner"]), 2),
        "product_return_adjusted": round(float(pooled), 4),
        "product_return_adjusted_by_product_range": [round(float(adjusted["return_per_be"].min()), 4),
                                                     round(float(adjusted["return_per_be"].max()), 4)],
        "product_basis": "campaign's measured incremental share applied to product openings (correlational)",
    }


def assumptions_table() -> pd.DataFrame:
    """All value assumptions, in one table (reasons: docs/calibration_sources.md)."""
    rows = [(f"first_year_margin_{k.lower()}", v, "EUR per new product, first year only")
            for k, v in config.ASSUMED_FIRST_YEAR_MARGIN_EUR.items()]
    rows += [("interchange_debit", config.ASSUMED_INTERCHANGE_DEBIT, "share of spend (EU cap)"),
             ("interchange_credit", config.ASSUMED_INTERCHANGE_CREDIT, "share of spend (EU cap)"),
             ("credit_share_for_card_holders", config.ASSUMED_CREDIT_SHARE_FOR_CARD_HOLDERS, "share of partner spend"),
             ("partner_funded_share_base", config.ASSUMED_PARTNER_FUNDED_SHARE, "share of cashback; scenarios 0 and 1")]
    out = pd.DataFrame(rows, columns=["assumption", "value", "unit"])
    out["status"] = "ASSUMPTION, not data: see docs/calibration_sources.md"
    return out


def programme_by_segment(frames: dict[str, pd.DataFrame], segments: pd.Series,
                         campaign_incremental_share: float) -> pd.DataFrame:
    """Bank-paid BE€ vs margin, by recovered (full-window) segment. Base-case assumptions.

    Campaign savings openings count at the MEASURED campaign incremental share
    (only that share of them was caused by the offer). Other product openings and
    partner spend still count in full: those are upper bounds (correlational).
    """
    led = frames["ledger"]
    share = config.ASSUMED_PARTNER_FUNDED_SHARE
    partner_ids = set(led.loc[led["entry_type"] == "earn_partner", "ledger_id"])
    is_partner = (led["entry_type"] == "earn_partner") | led["reverses_ledger_id"].isin(partner_ids)
    issued = led["entry_type"].str.startswith("earn_") | led["entry_type"].isin(["goodwill", "reversal"])
    paid = led[issued].assign(bank_be=lambda x: np.where(is_partner[issued], x["amount_be"] * (1 - share), x["amount_be"]))
    bank_paid = paid.groupby("member_id")["bank_be"].sum()

    tx = frames["partner_txns"]
    kept_tx = tx[~tx["is_refunded"].astype(bool)]
    interchange = pd.Series(_interchange(frames, kept_tx).to_numpy(), index=kept_tx.index).groupby(kept_tx["member_id"]).sum()

    product = frames["holdings"].set_index("holding_id")["product_code"]
    rewarded = led[led["entry_type"].isin(["earn_product", "earn_campaign"])]
    reversed_ids = set(led.loc[led["entry_type"] == "reversal", "reverses_ledger_id"])
    rewarded = rewarded[~rewarded["ledger_id"].isin(reversed_ids)]
    margin = rewarded["source_id"].map(product).map(config.ASSUMED_FIRST_YEAR_MARGIN_EUR)
    caused_share = np.where(rewarded["entry_type"] == "earn_campaign", campaign_incremental_share, 1.0)
    product_margin = (margin * caused_share).groupby(rewarded["member_id"]).sum()

    m = pd.DataFrame({"segment": segments})
    m["bank_paid_be"] = bank_paid.reindex(m.index).fillna(0.0)
    m["interchange_eur"] = interchange.reindex(m.index).fillna(0.0)
    m["product_margin_eur"] = product_margin.reindex(m.index).fillna(0.0)
    out = m.groupby("segment").agg(members=("bank_paid_be", "size"), bank_paid_be=("bank_paid_be", "sum"),
                                   interchange_eur=("interchange_eur", "sum"),
                                   product_margin_eur=("product_margin_eur", "sum"))
    out["margin_upper_bound_eur"] = out["interchange_eur"] + out["product_margin_eur"]
    out["return_per_be_upper_bound"] = (out["margin_upper_bound_eur"] / out["bank_paid_be"]).where(out["bank_paid_be"] > 0)
    out["bank_paid_be_per_member"] = out["bank_paid_be"] / out["members"]
    out["campaign_incremental_share_applied"] = campaign_incremental_share
    out["evidence"] = CORRELATIONAL
    return out.round(4).reset_index()
