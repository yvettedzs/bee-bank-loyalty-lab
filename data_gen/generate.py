"""Generate the synthetic Bee Bank Loyalty Lab data set.

Usage (from the repo root):
    python -m data_gen.generate                 # full run -> data/raw/, data_gen/ground_truth*
    python -m data_gen.generate --csv           # also write CSV copies
    python -m data_gen.generate --n-customers 2000 --out tmp/raw --truth-dir tmp/truth

SYNTHETIC DATA: Bee Bank and BeeEuro are fictional.
"""
import argparse
import time
from pathlib import Path

import pandas as pd

from data_gen import config, customers, ground_truth, ledger, noise, partners, products, sessions
from data_gen.utils import write_table

ROOT = Path(__file__).resolve().parent.parent
RAW_README = """# data/raw: SYNTHETIC DATA

Every file in this folder is synthetic, produced by `python -m data_gen.generate`
with a fixed seed. Bee Bank, BeeEuro (BE€) and all partners are fictional.
Every Parquet file carries the metadata tag `synthetic_data=true`.
Amounts are DECIMAL(12,2) in EUR / BE€ (1 BE€ = €1).
"""


def build(n_customers: int = config.N_CUSTOMERS) -> dict:
    """Run the whole simulation in memory. Returns public tables and internal truth."""
    people = customers.make_people(n_customers)
    customers.assign_opt_outs(people)

    held = products.initial_holdings(people)
    campaign, campaign_extra = products.run_campaign(people, held)
    new = products.window_holdings(people, held, campaign)
    holdings = products.holdings_table(people, held, new)
    cat = products.catalogue()

    partner_df = partners.partners_table()
    tx = partners.transactions(people, partner_df)

    groups = {"treatment": set(campaign.loc[campaign["group"] == "treatment", "cust_idx"].tolist())}
    rows = ledger.earn_rows(people, tx, holdings, groups, cat["product_offers"])
    spend, waived, _ = ledger.spend_and_cash_out(people, rows)
    rows = rows[~rows["key"].isin(set(waived.tolist()))]
    led = ledger.finalize(people, pd.concat([rows, spend], ignore_index=True))

    sess = sessions.sessions(people, led)

    public = customers.public_tables(people)
    public.update(cat)
    public["product_holdings"] = holdings[["holding_id", "customer_id", "product_code", "opened_at", "closed_at"]]
    public["partners"] = partner_df
    public["campaign_assignment"] = products.campaign_assignment(people, campaign)
    public["app_sessions"] = sess

    # Planted duplicates (on top of the clean data)
    public["beeeuro_ledger"], n_ledger_dups = noise.duplicate_ledger_earns(ledger.public_table(led))
    public["partner_transactions"], n_txn_dups = noise.duplicate_partner_txns(partners.public_table(tx, people))

    return {"public": public, "people": people, "ledger": led, "tx": tx, "campaign": campaign,
            "campaign_extra": campaign_extra, "waived": len(waived),
            "n_ledger_dups": n_ledger_dups, "n_txn_dups": n_txn_dups}


CENTS = {"beeeuro_ledger": {"amount_cents": "amount_be"},
         "partner_transactions": {"amount_cents": "amount_eur"}}


def write(result: dict, out_dir: Path, truth_dir: Path, write_csv: bool = False) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)
    for name, df in result["public"].items():
        write_table(df, name, out_dir, write_csv, CENTS.get(name))
    (out_dir / "README.md").write_text(RAW_README, encoding="utf-8")
    return ground_truth.write(truth_dir, result["people"], result["ledger"], result["tx"],
                              result["public"]["product_holdings"], result["campaign"], result["campaign_extra"],
                              result["waived"], result["n_ledger_dups"], result["n_txn_dups"])


def main() -> None:
    p = argparse.ArgumentParser(description="Generate the synthetic Bee Bank data (synthetic data).")
    p.add_argument("--n-customers", type=int, default=config.N_CUSTOMERS)
    p.add_argument("--out", type=Path, default=ROOT / "data" / "raw")
    p.add_argument("--truth-dir", type=Path, default=ROOT / "data_gen")
    p.add_argument("--csv", action="store_true", help="also write CSV copies")
    args = p.parse_args()

    t0 = time.time()
    result = build(args.n_customers)
    truth = write(result, args.out, args.truth_dir, args.csv)
    print(f"Synthetic data written to {args.out} in {time.time() - t0:.0f}s")
    for name, df in sorted(result["public"].items()):
        print(f"  {name:<26}{len(df):>10,} rows")
    f = truth["funnel"]
    c = truth["campaign"]["overall"]
    print(f"  earn within 120d: {f['earn_within_120d_share']:.1%}  ever earn: {f['ever_earn_share']:.1%}  "
          f"sleepers: {f['sleeper_share']:.1%}")
    print(f"  campaign: observed diff {c['observed_diff_pp']:.2f}pp  (true {c['true_uplift_pp']:.2f}pp, "
          f"CI +/-{c['expected_ci95_half_width_pp']:.2f}pp)")


if __name__ == "__main__":
    main()
