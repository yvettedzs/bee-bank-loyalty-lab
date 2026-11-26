"""Generate powerbi/measures.tmdl (and tmdl_names.md) from powerbi/measures.dax (synthetic data).

    python -m powerbi.tmdl          # also run by `python -m powerbi.export`

measures.dax stays the readable reference. measures.tmdl holds only measure blocks,
ready to paste into the `table _Measures` block that TMDL view scripts when you drag
the table into the editor. That script wraps the table in `createOrReplace`, so the
table sits at 1 tab and its `column` blocks at 2 tabs. The measure blocks match:

		measure 'Cost per MAE' = ```
				DIVIDE ( [Net issued BE€], [MAE] )
				```
			formatString: 0.00
			displayFolder: Cost

Indentation is tabs only: measure line = column level (BASE_INDENT tabs), properties one
level deeper, the fenced expression two levels deeper. If your `column Column1` line has
a different indent, regenerate with `python -m powerbi.tmdl --base-indent N`.
tmdl_names.md lists every table, column and what-if parameter the measures use.
"""
import argparse
import re
from pathlib import Path

from powerbi import dax_lint

ROOT = Path(__file__).resolve().parent.parent
DAX = ROOT / "powerbi" / "measures.dax"
TMDL = ROOT / "powerbi" / "measures.tmdl"
NAMES = ROOT / "powerbi" / "tmdl_names.md"

# Tabs before `measure`: the level of `column` inside TMDL view's createOrReplace script.
BASE_INDENT = 2

# What-if parameters (Modeling > New parameter > Numeric range): table and column share the name.
WHAT_IF = ["Value per savings account", "Partner-funded share"]

# Display folder for every measure. A measure missing here stops the build.
FOLDERS = {
    "Labels and windows": [
        "Synthetic data label", "In analysis window", "Data end", "MAE published window complete",
        "MAE restated window complete", "MAE status", "Unrecovered refunds window complete", "Is partial year",
        "Activation window complete", "Time to first earn window complete", "Earn to redeem window complete",
        "Evidence label"],
    "North Star": ["MAE", "MAE restated", "Restatement gap", "Registered members", "MAE rate"],
    "Cost": ["Gross issued BE€", "Reversals BE€", "Net issued BE€", "Unrecovered refunds BE€", "Cost per MAE",
             "Gross cost per MAE"],
    "Guardrails": [
        "Redeemed BE€", "Converted BE€", "In-app redemption rate", "Campaign treated", "Campaign holdout",
        "Campaign opening rate treatment", "Campaign opening rate holdout", "Campaign uplift pp",
        "Campaign incremental accounts", "Campaign incremental share", "Campaign gross paid BE€",
        "Campaign net paid BE€", "Cost per incremental account"],
    "Liability": ["Liability closing BE€", "Liability opening BE€", "RF earns BE€", "RF goodwill BE€",
                  "RF redemptions BE€", "RF reversals BE€", "RF conversions BE€", "RF check (must be 0)"],
    "Input KPIs": [
        "Cohort size", "Activation rate (120 days) to date", "Activation rate (120 days)",
        "Activation incomplete (to date)", "Ever earned share to date", "Median days to first earn", "Earners",
        "Earn to redeem (90 days) to date", "Earn to redeem (90 days)", "Earn to redeem incomplete (to date)",
        "Repeat-earn rate"],
    "Profit": [
        "Selected value per savings account", "Campaign margin caused EUR", "Campaign incremental profit EUR",
        "Campaign return per BE€", "Campaign break-even value EUR", "Selected partner-funded share",
        "Interchange EUR", "Partner cashback net BE€", "Partner cashback bank-paid BE€",
        "Partner cashback return per BE€ (upper bound)", "Partner cashback incremental profit EUR (upper bound)",
        "Partner-funded share needed to break even"],
}

COUNT, AMOUNT, RATE, DECIMAL, WHOLE_PCT, DAYS, DATE = "#,0", "#,0.00", "0.0%", "0.00", "0%", "0", "yyyy-mm-dd"

# TRUE/FALSE and text measures get no formatString (a number format does nothing there).
NO_FORMAT = {
    "Synthetic data label", "In analysis window", "MAE published window complete", "MAE restated window complete",
    "MAE status", "Unrecovered refunds window complete", "Is partial year", "Activation window complete",
    "Time to first earn window complete", "Earn to redeem window complete", "Evidence label",
}

FORMATS = {
    "Data end": DATE,
    "MAE": COUNT, "MAE restated": COUNT, "Restatement gap": COUNT, "Registered members": COUNT, "MAE rate": RATE,
    "Gross issued BE€": AMOUNT, "Reversals BE€": AMOUNT, "Net issued BE€": AMOUNT, "Unrecovered refunds BE€": AMOUNT,
    "Cost per MAE": DECIMAL, "Gross cost per MAE": DECIMAL,
    "Redeemed BE€": AMOUNT, "Converted BE€": AMOUNT, "In-app redemption rate": RATE,
    "Campaign treated": COUNT, "Campaign holdout": COUNT, "Campaign opening rate treatment": "0.00%",
    "Campaign opening rate holdout": "0.00%", "Campaign uplift pp": DECIMAL, "Campaign incremental accounts": COUNT,
    "Campaign incremental share": RATE, "Campaign gross paid BE€": AMOUNT, "Campaign net paid BE€": AMOUNT,
    "Cost per incremental account": DECIMAL,
    "Liability closing BE€": AMOUNT, "Liability opening BE€": AMOUNT, "RF earns BE€": AMOUNT, "RF goodwill BE€": AMOUNT,
    "RF redemptions BE€": AMOUNT, "RF reversals BE€": AMOUNT, "RF conversions BE€": AMOUNT,
    "RF check (must be 0)": AMOUNT,
    "Cohort size": COUNT, "Activation rate (120 days) to date": RATE, "Activation rate (120 days)": RATE,
    "Ever earned share to date": RATE, "Median days to first earn": DAYS, "Earners": COUNT,
    "Earn to redeem (90 days) to date": RATE, "Earn to redeem (90 days)": RATE, "Repeat-earn rate": RATE,
    "Activation incomplete (to date)": RATE, "Earn to redeem incomplete (to date)": RATE,
    "Selected value per savings account": COUNT, "Campaign margin caused EUR": AMOUNT,
    "Campaign incremental profit EUR": AMOUNT, "Campaign return per BE€": DECIMAL,
    "Campaign break-even value EUR": DECIMAL, "Selected partner-funded share": WHOLE_PCT, "Interchange EUR": AMOUNT,
    "Partner cashback net BE€": AMOUNT, "Partner cashback bank-paid BE€": AMOUNT,
    "Partner cashback return per BE€ (upper bound)": "0.000",
    "Partner cashback incremental profit EUR (upper bound)": AMOUNT,
    "Partner-funded share needed to break even": RATE,
}

MEASURE_START = re.compile(r"^([A-Za-z][^=\n/]*?)\s*=\s?(.*)$")


def parse_dax(text: str) -> list[tuple[str, str]]:
    """(name, expression) for every measure in measures.dax, in file order.

    A measure starts at column 0 with `Name =`; its expression is the rest of that line
    plus the indented lines that follow. Comment lines at column 0 are not part of it.
    """
    measures, name, lines = [], None, []
    for raw in text.splitlines():
        m = MEASURE_START.match(raw) if raw[:1] not in ("", " ", "\t", "/") else None
        if m:
            if name:
                measures.append((name, _clean(lines)))
            name, lines = m.group(1).strip(), [m.group(2)] if m.group(2).strip() else []
        elif name and raw[:1] in (" ", "\t") and raw.strip():
            lines.append(raw)
        elif name:
            measures.append((name, _clean(lines)))
            name, lines = None, []
    if name:
        measures.append((name, _clean(lines)))
    return measures


def _clean(lines: list[str]) -> str:
    """Drop the common indentation of the continuation lines; keep the DAX as written."""
    first, rest = (lines[0], lines[1:]) if lines and not lines[0][:1].isspace() else ("", lines)
    rest = [l.expandtabs(4).rstrip() for l in rest]
    indent = min((len(l) - len(l.lstrip()) for l in rest if l.strip()), default=0)
    body = [first.strip()] if first.strip() else []
    return "\n".join(body + [l[indent:] for l in rest]).strip()


def folder_of(name: str) -> str:
    for folder, names in FOLDERS.items():
        if name in names:
            return folder
    raise KeyError(f"measure {name!r} has no display folder in powerbi/tmdl.py")


def to_tmdl(measures: list[tuple[str, str]], base: int = BASE_INDENT) -> str:
    m, prop, code = "\t" * base, "\t" * (base + 1), "\t" * (base + 2)
    blocks = []
    for name, expr in measures:
        if "'" in name:
            raise ValueError(f"measure name {name!r} contains a quote")
        lines = [f"{m}measure '{name}' = ```"]
        lines += [f"{code}{l}" if l else "" for l in expr.splitlines()]
        lines.append(f"{code}```")
        if name not in NO_FORMAT:
            lines.append(f"{prop}formatString: {FORMATS[name]}")
        lines.append(f"{prop}displayFolder: {folder_of(name)}")
        blocks.append("\n".join(lines))
    return "\n\n".join(blocks) + "\n"


REF = re.compile(r"(?:'([^']+)'|\b([A-Za-z_][A-Za-z0-9_]*))\[([^\]]+)\]")


def column_refs(measures: list[tuple[str, str]]) -> dict[str, set[str]]:
    """{table: {columns}} referenced by the measures (DAX comments ignored)."""
    refs: dict[str, set[str]] = {}
    for _, expr in measures:
        code = "\n".join(l.split("//")[0] for l in expr.splitlines())
        for quoted, plain, col in REF.findall(code):
            refs.setdefault(quoted or plain, set()).add(col)
    return refs


def names_md(measures: list[tuple[str, str]]) -> str:
    refs = column_refs(measures)
    lines = ["# Names used by powerbi/measures.tmdl (synthetic data)", "",
             "Generated by `python -m powerbi.tmdl`. Check these against your model before clicking **Apply** in TMDL view.", "",
             "## Tables and columns (from the CSV files in `powerbi/data/`)", "",
             "| Table | Columns used |", "|---|---|"]
    for table in sorted(t for t in refs if t not in WHAT_IF):
        lines.append(f"| `{table}` | " + ", ".join(f"`{c}`" for c in sorted(refs[table])) + " |")
    lines += ["", "## What-if parameters (must exist with exactly these names)", "",
              "| Parameter table | Column | Used by |", "|---|---|---|"]
    for p in WHAT_IF:
        users = [n for n, e in measures if f"'{p}'[{p}]" in e]
        lines.append(f"| `{p}` | `{p}` | " + ", ".join(f"`{u}`" for u in users) + " |")
    lines += ["", f"## Measures ({len(measures)}), by display folder", ""]
    for folder, names in FOLDERS.items():
        lines.append(f"- **{folder}** ({len(names)}): " + ", ".join(f"`{n}`" for n in names))
    return "\n".join(lines) + "\n"


def generate(csv_columns: dict[str, set[str]] | None = None, base: int = BASE_INDENT) -> tuple[str, str]:
    """Return (measures.tmdl, tmdl_names.md). With csv_columns, check every reference exists."""
    measures = parse_dax(DAX.read_text(encoding="utf-8"))
    names = [n for n, _ in measures]
    assert len(names) == len(set(names)), "duplicate measure names"
    folders = [n for ns in FOLDERS.values() for n in ns]
    assert sorted(folders) == sorted(names), f"folder table out of date: {set(folders) ^ set(names)}"
    syntax = dax_lint.check_measures(measures)            # never write a .tmdl with broken DAX
    assert not syntax, f"DAX syntax problems in measures.dax: {syntax}"
    if csv_columns is not None:
        for table, cols in column_refs(measures).items():
            if table in WHAT_IF:
                assert cols == {table}, (table, cols)
                continue
            missing = cols - csv_columns.get(table, set())
            assert not missing, f"{table}: columns not in the export: {missing}"
    return to_tmdl(measures, base), names_md(measures)


def write(csv_columns: dict[str, set[str]] | None = None, base: int = BASE_INDENT) -> None:
    tmdl, names = generate(csv_columns, base)
    TMDL.write_text(tmdl, encoding="utf-8", newline="\n")
    NAMES.write_text(names, encoding="utf-8", newline="\n")


def main() -> None:
    p = argparse.ArgumentParser(description="Generate powerbi/measures.tmdl from measures.dax (synthetic data).")
    p.add_argument("--base-indent", type=int, default=BASE_INDENT,
                   help="tabs before `measure`: the indent of `column Column1` in your TMDL view script (default 2)")
    args = p.parse_args()
    data_dir = ROOT / "powerbi" / "data"
    cols = None
    if data_dir.exists():
        cols = {p.stem: set(p.open(encoding="utf-8").readline().strip().split(",")) for p in data_dir.glob("*.csv")}
    write(cols, args.base_indent)
    print(f"Wrote {TMDL.name} (measure blocks at {args.base_indent} tabs) and {NAMES.name}"
          + ("" if cols else " (no CSVs found: column names not checked)"))


if __name__ == "__main__":
    main()
