"""Build the story page and the management memo (synthetic data).

    python -m story.build      # -> story/index.html (self-contained) + story/management_memo.md

Every number comes from story/facts.py (Phase 3 results and the warehouse), never the
ground truth. Charts follow the dataviz method: reference palette (validated light and
dark), one axis per chart, thin marks, a takeaway as each chart's title, alt text and a
table view for every chart, uncertainty and evidence labels on the page itself.
"""
import html
import json
from pathlib import Path

import plotly.graph_objects as go
import plotly.utils

from analysis import config as acfg
from story import facts as F

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "story" / "index.html"
MEMO = ROOT / "story" / "management_memo.md"
PLOTLY_JS = ROOT / "story" / "vendor" / "plotly-basic.min.js"
LIVE_URL = "https://yvettedzs.github.io/bee-bank-loyalty-lab/story/"   # the story page on GitHub Pages (linked from the memo)
REPO_URL = "https://github.com/yvettedzs/bee-bank-loyalty-lab"        # the repository (linked from the page footer)

# Reference palette (dataviz skill), light mode. JS swaps to the dark steps.
S1, S2, S3 = "#2a78d6", "#eb6834", "#1baf7a"          # blue, orange, aqua (validated light + dark)
MUTED, GRID, AXIS = "#898781", "#e1e0d9", "#c3c2b7"
INK, INK2 = "#0b0b0b", "#52514e"
INCOMPLETE = "#a8a69e"
BAND = "rgba(27,175,122,0.16)"
SURFACE = "#fcfcfb"                                   # card background (text boxes, hollow dots)
DARK = {S1: "#3987e5", S2: "#d95926", S3: "#199e70", MUTED: "#898781", GRID: "#2c2c2a", AXIS: "#383835",
        INK: "#f0efec", INK2: "#c3c2b7", INCOMPLETE: "#6b6a64", BAND: "rgba(25,158,112,0.22)", SURFACE: "#1a1a19"}
SEQ = ["#cde2fb", "#b7d3f6", "#9ec5f4", "#86b6ef", "#6da7ec", "#5598e7", "#3987e5", "#2a78d6",
       "#256abf", "#1c5cab", "#184f95", "#104281", "#0d366b"]
FONT = "system-ui, -apple-system, 'Segoe UI', sans-serif"
SEG_NAMES = {"sleeper": "Sleepers", "partner_shopper": "Partner shoppers",
             "cash_out_hoarder": "Cash-out hoarders", "product_collector": "Product collectors"}
MODEL_NAMES = {"logistic": "Logistic (primary)", "gradient_boosting": "Gradient boosting"}
MODEL_COLOR = {"logistic": S1, "gradient_boosting": S2}

CAUSAL = '<span class="badge causal">causal: randomised holdout</span>'
CORR = ('<span class="badge corr">correlational upper bound: '
        '<a href="../docs/future_data_needs.md">a 5% programme holdout</a> would make it causal</span>')
MODELLED = '<span class="badge model">modelled: descriptive only, not for targeting individuals</span>'


def esc(s) -> str:
    return html.escape(str(s))


def pct(x, d=1) -> str:
    return f"{x * 100:.{d}f}%"


def eur(x, d=0) -> str:
    return f"€{x:,.{d}f}"


# --- Chart helpers --------------------------------------------------------------------

def layout(**kw) -> dict:
    base = dict(
        template="none", font=dict(family=FONT, size=13, color=INK2),
        paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
        margin=dict(l=60, r=24, t=16, b=48), height=340, hovermode="closest",
        hoverlabel=dict(font=dict(family=FONT)),
        xaxis=dict(showgrid=False, linecolor=AXIS, tickcolor=AXIS, zeroline=False),
        yaxis=dict(gridcolor=GRID, linecolor=AXIS, zeroline=False),
        legend=dict(orientation="h", x=0, y=1.02, yanchor="bottom", font=dict(color=INK2)),
        showlegend=False,
    )
    for k, v in kw.items():
        if isinstance(v, dict) and isinstance(base.get(k), dict):
            base[k] = {**base[k], **v}
        else:
            base[k] = v
    return base


def ref_line(axis: str, value: float, label: str, inside_bottom: bool = False) -> tuple[dict, dict]:
    """A solid hairline reference (break-even etc.) with a text label."""
    if axis == "y":
        shape = dict(type="line", xref="paper", x0=0, x1=1, y0=value, y1=value, line=dict(color=MUTED, width=1))
        ann = dict(xref="paper", x=1, y=value, text=label, showarrow=False, xanchor="right", yanchor="bottom",
                   font=dict(color=INK2, size=12))
    else:   # label sits just above the plot area, clear of marks and their labels
        shape = dict(type="line", yref="paper", y0=0, y1=1, x0=value, x1=value, line=dict(color=MUTED, width=1))
        ann = dict(yref="paper", y=1.0, x=value, text=label, showarrow=False, xanchor="center", yanchor="bottom",
                   font=dict(color=INK2, size=12))
        if inside_bottom:      # for charts whose top edge is taken by the legend
            ann.update(y=0.02, xanchor="left", text=" " + label)
    return shape, ann


# --- Narrow screens (<= 640 px) -------------------------------------------------------------
# A chart can carry a "narrow" version: layout changes and per-trace changes that the page's
# script merges in on narrow screens. Charts with one category per row move their labels
# from the left margin to a bold line above each bar or dot, with the value, and a small
# grey note line under it, so the bars get the full width.

NARROW_ROW = 58           # px per category row
NARROW_BAR = 18           # px bar thickness (or space kept around a dot)
NARROW_LABEL = 17         # px height of the bold label + value line
NARROW_NOTE = 15          # px height of the grey note line
NARROW_NOTE_MAX = 44      # characters: a longer note would be clipped at 390 px, so it's hidden


def narrow_rows(fig: go.Figure, rows: list[tuple], *, b: int = 52, x_title: str | None = None) -> dict:
    """Narrow version of a chart with one category per row.

    rows: (category, value text, note or None). Notes longer than NARROW_NOTE_MAX are
    left out (they would be clipped); every note is also in the chart's table view.
    The chart's own annotations (break-even etc.) are kept, raised above the first label.
    """
    has_note = any(n and len(n) <= NARROW_NOTE_MAX for _, _, n in rows)
    stack = NARROW_LABEL + (NARROW_NOTE if has_note else 0) + 4
    overflow = max(0, stack + 6 - (NARROW_ROW - NARROW_BAR) // 2)   # how far the top label sticks out
    base = NARROW_BAR // 2 + 2
    anns = []
    for cat, value, note in rows:
        shown = note if note and len(note) <= NARROW_NOTE_MAX else None
        anns.append(dict(name="row-label", text=f"<b>{cat}</b>  {value}", xref="paper", x=0, xanchor="left",
                         yref="y", y=cat, yanchor="bottom", yshift=base + (NARROW_NOTE if shown else 0),
                         showarrow=False, font=dict(color=INK, size=13)))
        if shown:
            anns.append(dict(name="row-note", text=shown, xref="paper", x=0, xanchor="left", yref="y", y=cat,
                             yanchor="bottom", yshift=base, showarrow=False, font=dict(color=INK2, size=12)))
    own = [a.to_plotly_json() for a in fig.layout.annotations]
    for a in own:
        a["yshift"] = overflow + 4
    t = overflow + (24 if own else 6)
    data = []
    for tr in fig.data:
        if tr.type == "bar":
            data.append({"textposition": "none"})
        elif tr.mode and "text" in tr.mode:
            data.append({"mode": tr.mode.replace("+text", "")})
        else:
            data.append({})
    xaxis = dict(nticks=4)
    if x_title:
        xaxis["title"] = dict(text=x_title)
    return {"data": data,
            "layout": dict(height=t + b + len(rows) * NARROW_ROW, margin=dict(l=12, r=16, t=t, b=b),
                           bargap=1 - NARROW_BAR / NARROW_ROW, annotations=own + anns,
                           xaxis=xaxis, yaxis=dict(showticklabels=False))}


class Charts:
    """Collects figures and renders each with a takeaway title, alt text and a table view."""

    def __init__(self):
        self.n = 0

    def block(self, title: str, fig: go.Figure, alt: str, table: list[list], header: list[str], note: str = "",
              narrow: dict | None = None) -> str:
        self.n += 1
        fid = f"chart{self.n}"
        spec = fig.to_json().replace("</", "<\\/")
        narrow_tag = ""
        if narrow:
            narrow_json = json.dumps(narrow, cls=plotly.utils.PlotlyJSONEncoder).replace("</", "<\\/")
            narrow_tag = f'\n  <script type="application/json" data-narrow="{fid}">{narrow_json}</script>'
        # Explicit height = the figure's height. On a window resize, Plotly's responsive
        # mode sets its container to height:100%; without a fixed height on this div that
        # resolves to nothing and the chart box collapses under the (taller) SVG.
        height = int(fig.layout.height)
        rows = "".join("<tr>" + "".join(f"<td>{esc(c)}</td>" for c in r) + "</tr>" for r in table)
        return f"""
<figure class="chart-card">
  <h3 class="chart-title">{esc(title)}</h3>
  {f'<p class="chart-note">{note}</p>' if note else ''}
  <div id="{fid}" class="chart" style="height:{height}px" role="img" aria-label="{esc(alt)}"></div>
  <script type="application/json" data-fig="{fid}">{spec}</script>{narrow_tag}
  <details class="table-view"><summary>Show the data as a table</summary>
    <table><thead><tr>{''.join(f'<th>{esc(h)}</th>' for h in header)}</tr></thead><tbody>{rows}</tbody></table>
  </details>
</figure>"""


# --- Chapter 1 ----------------------------------------------------------------------------

def chapter1(f, ch: Charts) -> str:
    mae = f["mae"]
    done = mae[mae["published_window_complete"]]
    open_ = mae[~mae["published_window_complete"]]
    fig = go.Figure()
    fig.add_scatter(x=done["year_month"], y=done["mae"], mode="lines+markers", line=dict(color=S1, width=2),
                    marker=dict(size=8, color=S1), name="MAE (published)",
                    hovertemplate="%{x}: %{y:,} active earners<extra></extra>")
    fig.add_scatter(x=open_["year_month"], y=open_["mae"], mode="markers+text",
                    marker=dict(size=10, color="rgba(0,0,0,0)", line=dict(color=INCOMPLETE, width=2)),
                    text=["incomplete"], textposition="top center", textfont=dict(color=INK2),
                    name="Dec 2025: incomplete", hovertemplate="%{x}: %{y:,} (incomplete: voids after data end unknown)<extra></extra>")
    fig.update_layout(**layout(yaxis=dict(title="Monthly active earners", rangemode="tozero")))
    peak, last = f["mae_peak"], f["mae_latest_final"]
    c1 = ch.block(
        f"MAE grew to about 8,000 active earners a month by mid-2025 (peak {peak['mae']:,} in {peak['month']}) and has held there",
        fig, f"Line chart of monthly active earners from July 2024 to December 2025, rising to {peak['mae']:,} and then flat; December 2025 is marked incomplete.",
        [[r.year_month, f"{r.mae:,}", f"{r.mae_restated:,}", pct(r.mae_rate), r.status] for r in mae.itertuples()],
        ["Month", "MAE (published)", "MAE (restated)", "MAE rate", "Status"],
        note=f"Published at month end + 3 days; the restated figure (full 30-day void rule) is at most {f['max_restatement_gap']} lower. "
             f"Latest final month: {last['month']}, {last['mae']:,} = {pct(last['rate'])} of members.")

    cost = f["cost"]
    cd, co = cost[cost["published_window_complete"]], cost[~cost["published_window_complete"]]
    fig = go.Figure()
    fig.add_scatter(x=cd["year_month"], y=cd["cost_per_mae_be"], mode="lines+markers", line=dict(color=S1, width=2),
                    marker=dict(size=8, color=S1), hovertemplate="%{x}: %{y:.2f} BE€ per active earner<extra></extra>")
    fig.add_scatter(x=co["year_month"], y=co["cost_per_mae_be"], mode="markers+text", text=["incomplete"],
                    textposition="top center", textfont=dict(color=INK2),
                    marker=dict(size=10, color="rgba(0,0,0,0)", line=dict(color=INCOMPLETE, width=2)),
                    hovertemplate="%{x}: %{y:.2f} (incomplete)<extra></extra>")
    fig.update_layout(**layout(yaxis=dict(title="Net BE€ issued per active earner", rangemode="tozero")))
    lo, hi = f["cost_per_mae_2025_range"]
    c2 = ch.block(
        f"Since late 2024 each active earner has cost {lo:.0f}–{hi:.0f} BE€ a month",
        fig, "Line chart of net BeeEuros issued per monthly active earner, rising in 2024 and flat around 18 to 20 in 2025.",
        [[r.year_month, f"{r.gross_issued_be:,.2f}", f"{r.reversals_be:,.2f}", f"{r.net_issued_be:,.2f}",
          f"{r.of_which_unrecovered_refunds_be:,.2f}", f"{r.cost_per_mae_be:.2f}"] for r in cost.itertuples()],
        ["Month", "Gross issued BE€", "Reversals BE€", "Net issued BE€", "of which unrecovered refunds", "Cost per MAE"],
        note="Cost per MAE says what engagement costs, not whether the BeeEuros caused it. That's what incremental profit is for.")

    red = f["redemption"]
    r25 = red[red["year"] == 2025].iloc[0]
    liab = f["liability"].iloc[-1]
    tree = f"""
<div class="kpi-tree" role="group" aria-label="KPI tree">
  <div class="kt-node kt-top"><span class="kt-label">Success measure</span><strong>Incremental profit · return per BeeEuro</strong>
    <span class="kt-val">Savings campaign: €{f['campaign_profit']['all_targeted']['return_per_be']:.2f} per BE€ (CI {f['campaign_profit']['all_targeted']['return_per_be_ci95'][0]:.2f}–{f['campaign_profit']['all_targeted']['return_per_be_ci95'][1]:.2f}) {CAUSAL}</span></div>
  <div class="kt-node kt-north"><span class="kt-label">North Star (engagement)</span><strong>Monthly Active Earners</strong>
    <span class="kt-val">{f['mae_latest_final']['mae']:,} in {f['mae_latest_final']['month']} · {pct(f['mae_latest_final']['rate'])} of members</span></div>
  <div class="kt-row">
    <div class="kt-node"><span class="kt-label">Guardrail</span><strong>Cost per MAE</strong><span class="kt-val">{lo:.0f}–{hi:.0f} BE€ a month</span></div>
    <div class="kt-node"><span class="kt-label">Guardrail</span><strong>Campaign incremental share</strong><span class="kt-val">{pct(f['campaign']['campaign_incremental_share'])}</span></div>
    <div class="kt-node"><span class="kt-label">Guardrail</span><strong>In-app redemption rate</strong><span class="kt-val">{pct(r25['in_app_redemption_rate'])} (2025)</span></div>
    <div class="kt-node"><span class="kt-label">Guardrail</span><strong>BeeEuro liability</strong><span class="kt-val">{eur(liab['closing_be'])} (Dec 2025)</span></div>
  </div>
  <div class="kt-row">
    <div class="kt-node"><span class="kt-label">Input</span><strong>Earn within 120 days</strong><span class="kt-val">{pct(f['funnel_headline']['earn_within_120d_share'])}</span></div>
    <div class="kt-node"><span class="kt-label">Input</span><strong>Time to first earn</strong><span class="kt-val">median {f['funnel_headline']['median_days_to_first_earn']:.0f} days</span></div>
    <div class="kt-node"><span class="kt-label">Input</span><strong>Earn → redeem (90 days)</strong><span class="kt-val">{pct(f['earn_to_redeem'])}</span></div>
    <div class="kt-node"><span class="kt-label">Input</span><strong>Repeat-earn rate</strong><span class="kt-val">{pct(f['repeat_earn_2025'])} (2025)</span></div>
  </div>
</div>"""
    return section(1, "What does success look like?",
                   "Success is not more active earners at any price: it's BeeEuros that produce behaviour the bank wouldn't otherwise get. "
                   "MAE measures engagement; incremental profit measures whether it pays.",
                   tree + c1 + c2,
                   "Judge every BeeEuro by the extra behaviour it causes, not by how many members it keeps active.")


# --- Chapter 2 ----------------------------------------------------------------------------

def chapter2(f, ch: Charts) -> str:
    fn = f["funnel"].set_index("stage")
    stages = ["Registered by 31 Aug 2025 (120-day window complete)", "First earn within 120 days",
              "First earn by 31 Dec 2025 (members registered by 31 Aug 2025)",
              "Redeemed in the app at least once", "Repeat earner (2+ active months)"]
    labels = ["Registered (by 31 Aug 2025)", "First earn within 120 days", "First earn by 31 Dec 2025",
              "Redeemed in the app", "Repeat earner (2+ months)"]
    counts = [int(fn.loc[s, "count"]) for s in stages]
    rates = [fn.loc[s, "rate"] for s in stages]
    notes = [None if r != r else f"{pct(r)} of {'registered' if i < 3 else 'earners'}" for i, r in enumerate(rates)]
    text = [f"{c:,}" + ("" if n is None else f" · {n}") for c, n in zip(counts, notes)]
    fig = go.Figure(go.Bar(y=labels[::-1], x=counts[::-1], orientation="h", marker=dict(color=S1),
                           text=text[::-1], textposition="outside", textfont=dict(color=INK2), cliponaxis=False,
                           hovertemplate="%{y}: %{x:,}<extra></extra>"))
    fig.update_layout(**layout(height=320, margin=dict(l=210, r=180), bargap=0.35,
                               xaxis=dict(showgrid=True, gridcolor=GRID, title="Members"), yaxis=dict(gridcolor="rgba(0,0,0,0)")))
    w120 = f["funnel_headline"]["earn_within_120d_share"]
    c1 = ch.block(
        f"Only 1 in 6 members ({pct(w120)}) earns within 4 months of joining, the biggest drop in the funnel",
        fig, "Horizontal bar chart of funnel stages: 21,538 registered, 3,644 earn within 120 days, 13,905 earn by the end of 2025, 9,970 redeem in the app, 12,167 repeat earners.",
        [[l, f"{c:,}", n or ""] for l, c, n in zip(labels, counts, notes)],
        ["Stage", "Members", "Rate"],
        narrow=narrow_rows(fig, [(l, f"{c:,}", n) for l, c, n in zip(labels, counts, notes)]),
        note=f"Base: members registered by 31 Aug 2025, so all have a complete 120-day window. Across all members, {pct(f['funnel_headline']['ever_earned_share'])} have ever earned "
             f"(median {f['funnel_headline']['median_days_to_first_earn']:.0f} days to the first earn).")

    co = f["cohorts"]
    months = [c for c in co.columns if c != "cohort_size"]
    head = "".join(f"<th scope='col'>{m}</th>" for m in months)
    body = ""
    for cohort, row in co.iterrows():
        cells = ""
        for m in months:
            v = row[m]
            if v != v:
                cells += "<td class='na' aria-label='not yet observed'>·</td>"
            else:
                i = min(int(v / 0.5 * (len(SEQ) - 1)), len(SEQ) - 1)
                ink = "#ffffff" if i >= 7 else "#0b0b0b"
                cells += f"<td style='background:{SEQ[i]};color:{ink}' title='{cohort}, month {m}: {v:.1%}'>{v * 100:.0f}</td>"
        body += f"<tr><th scope='row'>{cohort}</th><td class='size'>{int(row['cohort_size']):,}</td>{cells}</tr>"
    lo, hi = f["cohort_plateau_range"]
    legend = "".join(f"<span style='background:{c}'></span>" for c in SEQ)
    heat = f"""
<figure class="chart-card">
  <h3 class="chart-title">Cohorts take about 9 months to level off, at {lo * 100:.0f}–{hi * 100:.0f}% of members active each month</h3>
  <p class="chart-note">Share of each registration cohort that earns in a month (%), by months since registering.
  <span class="na-key">·</span> = not observed yet (after Dec 2025), not zero.</p>
  <div class="heat-wrap"><table class="heat" aria-label="Cohort retention: share of members active by months since registration">
    <thead><tr><th scope="col">Cohort</th><th scope="col">Members</th>{head}</tr></thead><tbody>{body}</tbody></table></div>
  <div class="seq-legend" aria-hidden="true">0% {legend} 50%</div>
</figure>"""
    return section(2, "Where do customers drop out?",
                   "The leak is the wait for a first earn. Members who start earning mostly keep going, but most take months to start.",
                   c1 + heat,
                   "The first earn is the bottleneck, but we have no test yet of what speeds it up: any BeeEuro spent there should be tested against a holdout.")


# --- Chapter 3 ----------------------------------------------------------------------------

def chapter3(f, ch: Charts) -> str:
    r = f["campaign_rates"]
    c = f["campaign"]
    groups = ["Treatment (got the offer)", "Holdout (no offer)"]
    vals = [r["treatment"]["rate"] * 100, r["holdout"]["rate"] * 100]
    err_hi = [r[g]["ci"][1] * 100 - r[g]["rate"] * 100 for g in ["treatment", "holdout"]]
    err_lo = [r[g]["rate"] * 100 - r[g]["ci"][0] * 100 for g in ["treatment", "holdout"]]
    fig = go.Figure(go.Bar(x=groups, y=vals, marker=dict(color=[S1, MUTED]),
                           error_y=dict(type="data", array=err_hi, arrayminus=err_lo, color=INK2, thickness=1.5, width=6),
                           text=[f"{v:.2f}%" for v in vals], textposition="inside", insidetextanchor="middle",
                           textfont=dict(color="#ffffff", size=14),
                           hovertemplate="%{x}: %{y:.2f}%<extra></extra>"))
    fig.update_layout(**layout(height=320, bargap=0.55, yaxis=dict(title="Opened a savings account (%)", rangemode="tozero")))
    lo, hi = c["uplift_ci95_pp"]
    c1 = ch.block(
        f"The offer raised savings openings by {c['uplift_pp']:.1f} points (95% CI {lo:.1f} to {hi:.1f})",
        fig, f"Bar chart: {vals[0]:.2f}% of the treatment group and {vals[1]:.2f}% of the holdout opened a savings account, with 95% confidence intervals.",
        [[g, f"{r[k]['n']:,}", f"{r[k]['openers']:,}", f"{r[k]['rate']:.2%}", f"{r[k]['ci'][0]:.2%} to {r[k]['ci'][1]:.2%}"]
         for g, k in zip(groups, ["treatment", "holdout"])],
        ["Group", "Members", "Opened", "Rate", "95% CI (Wilson)"],
        note=f"{CAUSAL} Randomised 80/20; error bars are 95% intervals per group.",
        narrow={"layout": dict(xaxis=dict(tickangle=0, tickvals=groups,
                                          ticktext=[g.replace(" (", "<br>(") for g in groups]),
                               yaxis=dict(title=dict(text="Opened savings (%)")))})

    caused = c["incremental_accounts"]
    anyway = c["openers_treatment"] - caused
    fig = go.Figure()
    fig.add_bar(y=["Payouts"], x=[caused], orientation="h", marker=dict(color=S1), name="Caused by the offer",
                text=[f"{caused:.0f} caused"], textposition="inside", insidetextfont=dict(color="#ffffff"),
                hovertemplate="Caused by the offer: %{x:.0f}<extra></extra>")
    fig.add_bar(y=["Payouts"], x=[anyway], orientation="h", marker=dict(color=INCOMPLETE), name="Would have opened anyway",
                text=[f"{anyway:.0f} would have opened anyway"], textposition="inside", insidetextfont=dict(color="#0b0b0b"),
                hovertemplate="Would have opened anyway: %{x:.0f}<extra></extra>")
    fig.update_layout(**layout(height=210, barmode="stack", showlegend=True, margin=dict(l=70, t=40, b=48),
                               xaxis=dict(showgrid=True, gridcolor=GRID, title="Accounts paid 50 BE€"), yaxis=dict(gridcolor="rgba(0,0,0,0)")))
    ilo, ihi = c["incremental_accounts_ci95"]
    c2 = ch.block(
        f"{pct(c['share_of_payouts_to_people_who_would_have_opened_anyway'])} of the {c['openers_treatment']} payouts went to people who would have opened anyway",
        fig, f"Stacked bar of {c['openers_treatment']} payouts: about {caused:.0f} accounts caused by the offer and {anyway:.0f} that would have opened anyway.",
        [["Caused by the offer (estimate)", f"{caused:.0f}", f"{ilo:.0f} to {ihi:.0f}"],
         ["Would have opened anyway", f"{anyway:.0f}", ""], ["All payouts", f"{c['openers_treatment']}", ""]],
        ["", "Accounts", "95% CI"],
        narrow={"data": [{"text": [f"{caused:.0f}"]}, {"text": [f"{anyway:.0f}"]}]},   # the legend says which is which
        note=f"Naive view: {c['openers_treatment']} accounts at €50 each. Incremental view: ~{caused:.0f} extra accounts (CI {ilo:.0f}–{ihi:.0f}) at "
             f"€{c['cost_per_incremental_account_eur']:.0f} each (CI €{c['cost_per_incremental_account_ci95_eur'][0]:.0f}–{c['cost_per_incremental_account_ci95_eur'][1]:.0f}).")

    rd = f["return_by_depth"]
    fig = go.Figure()
    for m in acfg.UPLIFT_MODELS:
        d = rd[rd["model"] == m]
        fig.add_scatter(x=d["depth"] * 100, y=d["return_per_be"], mode="lines", line=dict(color=MODEL_COLOR[m], width=2),
                        name=MODEL_NAMES[m], hovertemplate=MODEL_NAMES[m] + ": top %{x:.0f}% → €%{y:.2f} per BE€<extra></extra>")
        top = d[d["depth"] == acfg.TOP_SHARE].iloc[0]
        fig.add_scatter(x=[20], y=[top["return_per_be"]], mode="markers+text", marker=dict(size=9, color=MODEL_COLOR[m],
                        line=dict(color="#fcfcfb", width=2)), text=[f"{top['return_per_be']:.2f}"],
                        textposition="middle right", textfont=dict(color=INK2), showlegend=False, hoverinfo="skip")
    shape, ann = ref_line("y", 1.0, "break-even: €1 back per BE€")
    vshape, vann = ref_line("x", 20, "top 20%")
    fig.update_layout(**layout(showlegend=True, shapes=[shape, vshape], annotations=[ann, vann], margin=dict(t=40),
                               legend=dict(x=1, xanchor="right"),
                               xaxis=dict(title="Share of eligible members targeted, by predicted uplift (%)", ticksuffix="%"),
                               yaxis=dict(title="Return per BE€ (at €100 per account)", rangemode="tozero")))
    t_lo, t_hi = f["top20_return_range"]
    allr = f["campaign_profit"]["all_targeted"]
    c3 = ch.block(
        f"Targeting the top 20% returns €{t_lo:.2f}–{t_hi:.2f} per BeeEuro, depending on the model; everyone returns {allr['return_per_be']:.2f}",
        fig, "Line chart of the campaign's return per BeeEuro by targeting depth for two uplift models; the logistic model stays above break-even at the top 20%, gradient boosting does not.",
        [[MODEL_NAMES[r_.model], f"{r_.depth:.0%}", f"{r_.return_per_be:.2f}"] for r_ in rd.itertuples()],
        ["Model", "Top share targeted", "Return per BE€"],
        # narrow: legend under the axis title, clear of the "top 20%" label
        narrow={"layout": dict(height=400, margin=dict(t=28, b=110),
                               legend=dict(x=0, xanchor="left", y=0, yanchor="bottom", yref="container"),
                               xaxis=dict(title=dict(text="Members targeted (%)")))},
        note=f"{CAUSAL} Out-of-sample scores, measured against the holdout inside each slice. The two models disagree, so the gain from targeting is a claim to test, not a fact. "
             f"The curve is noisy: each 5% step adds only ~120 holdout members.")

    vs = f["value_sensitivity"]
    band = f["value_ci_band"]
    fig = go.Figure()
    fig.add_scatter(x=band["value"], y=band["high"], mode="lines", line=dict(width=0), showlegend=False, hoverinfo="skip")
    fig.add_scatter(x=band["value"], y=band["low"], mode="lines", line=dict(width=0), fill="tonexty", fillcolor=BAND,
                    name="Everyone: 95% CI", hoverinfo="skip")
    series = [("all_targeted", "Everyone (as run)", S3)] + [(f"top_20pct_{m}", f"Top 20%, {MODEL_NAMES[m].lower()}", MODEL_COLOR[m])
                                                         for m in acfg.UPLIFT_MODELS]
    for key, name, col in series:
        d = vs[vs["scenario"] == key]
        fig.add_scatter(x=d["value_per_account_eur"], y=d["return_per_be"], mode="lines", line=dict(color=col, width=2),
                        name=name, hovertemplate=name + ": €%{x} per account → %{y:.2f}<extra></extra>")
    shape, ann = ref_line("y", 1.0, "break-even")
    be = allr["break_even_value_per_account_eur"]
    vshape, vann = ref_line("x", be, f"everyone breaks even at €{be:.0f}", inside_bottom=True)
    fig.update_layout(**layout(showlegend=True, shapes=[shape, vshape], annotations=[ann, vann], margin=dict(t=40),
                               xaxis=dict(title="Assumed first-year value of a new savings account (€)", tickprefix="€"),
                               yaxis=dict(title="Return per BE€", rangemode="tozero")))
    c4 = ch.block(
        f"Untargeted, the campaign pays only if a new savings account is worth more than about €{be:.0f} in its first year",
        fig, "Line chart of the campaign's return per BeeEuro against the assumed value of a savings account from 50 to 200 euros, for everyone and for the top 20% under two models, with the break-even at 1.",
        [[n, f"{r_.value_per_account_eur}", f"{r_.return_per_be:.2f}"] for key, n, _ in series
         for r_ in vs[vs["scenario"] == key].itertuples()],
        ["Scenario", "Value per account (€)", "Return per BE€"],
        narrow={"layout": dict(xaxis=dict(title=dict(text="Value of a savings account (€)"), nticks=4))},
        note=f"The value per account is an <strong>assumption</strong> (base case €100; see the assumptions below). "
             f"At €100: {allr['return_per_be']:.2f} for everyone (CI {allr['return_per_be_ci95'][0]:.2f}–{allr['return_per_be_ci95'][1]:.2f}), "
             f"so a loss is likely but not proven. The gradient-boosting top-20% line almost coincides with “Everyone” "
             f"({f['campaign_profit']['top_20pct_gradient_boosting']['return_per_be']:.2f} vs {allr['return_per_be']:.2f} at €100).")
    return section(3, "Did the campaign work?",
                   "Yes, it caused extra savings accounts, but most of the 50 BE€ payouts went to people who would have opened anyway, so it didn't pay for itself.",
                   c1 + c2 + c3 + c4,
                   "Don't repeat the savings offer for everyone. Spend the next round on a targeted test of the top 20%, with a holdout.")


# --- Chapter 4 ----------------------------------------------------------------------------

def chapter4(f, ch: Charts) -> str:
    seg = f["segments"].set_index("segment").reindex(["sleeper", "partner_shopper", "cash_out_hoarder", "product_collector"])
    sign = {"sleeper": f"{seg.loc['sleeper', 'never_earned']:.0%} never earned",
            "partner_shopper": f"{seg.loc['partner_shopper', 'partner_earns_per_active_month']:.1f} partner earns per active month; redeem {seg.loc['partner_shopper', 'redeem_share_of_earned']:.0%} in the app",
            "cash_out_hoarder": f"convert {seg.loc['cash_out_hoarder', 'convert_share_of_earned']:.0%} of BE€ at year end",
            "product_collector": f"{seg.loc['product_collector', 'product_earns']:.1f} product rewards each"}
    names = [SEG_NAMES[s] for s in seg.index]
    fig = go.Figure(go.Bar(y=names[::-1], x=(seg["share"] * 100)[::-1], orientation="h", marker=dict(color=S1),
                           text=[f"{v:.0%}  ·  {sign[s]}" for s, v in zip(seg.index[::-1], seg["share"][::-1])],
                           textposition="outside", textfont=dict(color=INK2), cliponaxis=False,
                           hovertemplate="%{y}: %{x:.1f}% of members<extra></extra>"))
    fig.update_layout(**layout(height=260, bargap=0.35, margin=dict(l=140, r=330),
                               xaxis=dict(title="Share of members (%)", ticksuffix="%", showgrid=True, gridcolor=GRID),
                               yaxis=dict(gridcolor="rgba(0,0,0,0)")))
    c1 = ch.block(
        "4 in 10 members are sleepers, almost none of whom have ever earned; partner shoppers are the largest active group",
        fig, "Horizontal bar chart of segment shares: sleepers 40%, partner shoppers 29%, cash-out hoarders 16%, product collectors 15%.",
        [[SEG_NAMES[s], f"{int(seg.loc[s, 'members']):,}", f"{seg.loc[s, 'share']:.1%}", sign[s]] for s in seg.index],
        ["Segment", "Members", "Share", "Signature"],
        # narrow: the partner shoppers' note is too long for 390 px, so it keeps its first half
        narrow=narrow_rows(fig, [(SEG_NAMES[s], f"{seg.loc[s, 'share']:.0%}",
                                  sign[s].split(";")[0] if len(sign[s]) > NARROW_NOTE_MAX else sign[s])
                                 for s in seg.index]),
        note=f"{MODELLED} KMeans on behaviour; matched accuracy 66.3% on members who have ever earned (an accepted failure against an 80% bar; see the checks below).")

    sp = f["segment_profit"].set_index("segment").reindex(seg.index)
    fig = go.Figure(go.Bar(y=names[::-1], x=sp["return_per_be_upper_bound"][::-1], orientation="h", marker=dict(color=S1),
                           text=[f"€{v:.2f} per BE€  ·  {p:.1f} BE€ per member" for v, p in
                                 zip(sp["return_per_be_upper_bound"][::-1], sp["bank_paid_be_per_member"][::-1])],
                           textposition="outside", textfont=dict(color=INK2), cliponaxis=False,
                           hovertemplate="%{y}: €%{x:.2f} back per BE€ (upper bound)<extra></extra>"))
    shape, ann = ref_line("x", 1.0, "break-even")
    fig.update_layout(**layout(height=280, bargap=0.35, margin=dict(l=140, r=260, t=36), shapes=[shape], annotations=[ann],
                               xaxis=dict(title="Return per BE€ (upper bound)", showgrid=True, gridcolor=GRID),
                               yaxis=dict(gridcolor="rgba(0,0,0,0)")))
    c2 = ch.block(
        f"Partner shoppers get {f['shopper_share_of_bank_paid']:.0%} of the BeeEuros the bank pays, but return only "
        f"€{sp.loc['partner_shopper', 'return_per_be_upper_bound']:.2f} per BeeEuro",
        fig, "Horizontal bar chart of return per BeeEuro by segment: product collectors and sleepers above 1, cash-out hoarders 0.54, partner shoppers 0.07.",
        [[SEG_NAMES[s], f"{sp.loc[s, 'bank_paid_be']:,.0f}", f"{sp.loc[s, 'bank_paid_be_per_member']:.1f} BE€ per member",
          f"{sp.loc[s, 'margin_upper_bound_eur']:,.0f}", f"{sp.loc[s, 'return_per_be_upper_bound']:.2f}"] for s in seg.index],
        ["Segment", "Bank-paid BE€", "Per member", "Margin (upper bound) €", "Return per BE€"],
        narrow=narrow_rows(fig, [(SEG_NAMES[s], f"€{sp.loc[s, 'return_per_be_upper_bound']:.2f} per BE€",
                                  f"{sp.loc[s, 'bank_paid_be_per_member']:.1f} BE€ per member") for s in seg.index]),
        note=f"{CORR} Base case: partners fund 50% of cashback; campaign accounts count at the measured 42.5% incremental share. Sleepers' return rests on tiny amounts (0.3 BE€ per member).")

    su = f["segment_uplift"].set_index("group").reindex(seg.index)
    fig = go.Figure(go.Scatter(x=su["uplift_pp"], y=names, mode="markers", marker=dict(size=10, color=S1),
                               error_x=dict(type="data", array=su["ci_high_pp"] - su["uplift_pp"],
                                            arrayminus=su["uplift_pp"] - su["ci_low_pp"], color=INK2, thickness=1.5, width=6),
                               hovertemplate="%{y}: %{x:.1f} points<extra></extra>"))
    shape, ann = ref_line("x", f["campaign"]["uplift_pp"], f"overall {f['campaign']['uplift_pp']:.1f}")
    fig.update_layout(**layout(height=280, margin=dict(l=140, t=36), shapes=[shape], annotations=[ann],
                               xaxis=dict(title="Uplift in savings openings (percentage points, 95% CI)", showgrid=True, gridcolor=GRID,
                                          zeroline=True, zerolinecolor=AXIS),
                               yaxis=dict(gridcolor="rgba(0,0,0,0)", autorange="reversed")))
    c3 = ch.block(
        "Sleepers barely respond to the savings offer; the other segments respond, with overlapping intervals",
        fig, "Dot plot with 95% intervals of campaign uplift by pre-campaign segment: product collectors highest with a wide interval, sleepers near zero.",
        [[SEG_NAMES[s], f"{su.loc[s, 'uplift_pp']:.2f}", f"{su.loc[s, 'ci_low_pp']:.2f} to {su.loc[s, 'ci_high_pp']:.2f}",
          f"{int(su.loc[s, 'n_treatment']):,} / {int(su.loc[s, 'n_holdout']):,}"] for s in seg.index],
        ["Segment (before 1 Apr 2025)", "Uplift (pp)", "95% CI", "Treatment / holdout"],
        narrow=narrow_rows(fig, [(SEG_NAMES[s], f"{su.loc[s, 'uplift_pp']:.1f} points", None) for s in seg.index],
                           x_title="Uplift (points, 95% CI)"),
        note=f"{CAUSAL} Segments built only from data before the campaign, so the offer can't change who is in which segment.")
    return section(4, "Who are our customers?",
                   "Four behaviour patterns, but the BeeEuros don't follow value: most go to partner shoppers through cashback.",
                   c1 + c2 + c3,
                   "Point BeeEuros at product-led behaviour, and use the segments to describe the base, not as a list for targeting individuals.")


# --- Chapter 5 ----------------------------------------------------------------------------

def chapter5(f, ch: Charts) -> str:
    h = F.headline_numbers(f)
    allr = f["campaign_profit"]["all_targeted"]
    # Product offers: point = pooled return at the campaign's incremental share; bar = the same
    # basis by product. The all-caused figure is drawn separately, as an upper bound only.
    rows = [
        ("Product offers", f["product_return_adjusted"],
         f["product_adjusted_by_product"][0], f["product_adjusted_by_product"][1],
         f"{h['product_return_adjusted']:.2f} at the campaign's incremental share "
         f"({h['product_adjusted_low']:.2f}–{h['product_adjusted_high']:.2f} by product; correlational)"),
        ("Savings campaign (everyone)", allr["return_per_be"], allr["return_per_be_ci95"][0], allr["return_per_be_ci95"][1],
         f"{allr['return_per_be']:.2f} (causal, 95% CI {allr['return_per_be_ci95'][0]:.2f}–{allr['return_per_be_ci95'][1]:.2f})"),
        ("Partner cashback", f["partner_return_range"][1], f["partner_return_range"][0], f["partner_return_range"][1],
         f"{h['partner_return_low']:.2f}–{h['partner_return_high']:.2f} (correlational: partners fund 0–50%)"),
        ("Goodwill credits", 0.0, 0.0, 0.0, "0 (no margin: a service gesture)"),
    ]
    fig = go.Figure(go.Scatter(
        y=[r[0] for r in rows], x=[r[1] for r in rows], mode="markers+text", marker=dict(size=10, color=S1),
        error_x=dict(type="data", array=[r[3] - r[1] for r in rows], arrayminus=[r[1] - r[2] for r in rows],
                     color=S1, thickness=3, width=0),
        text=[r[4] for r in rows], textposition=["top center", "top right", "top right", "top right"],
        textfont=dict(color=INK2, size=12), cliponaxis=False,
        hovertemplate="%{y}: €%{x:.2f} back per BE€<extra></extra>"))
    # Upper bound only: every product opening caused by the offer (hollow marker, labelled)
    fig.add_scatter(y=["Product offers"], x=[f["product_return_upper"]], mode="markers+text",
                    marker=dict(size=10, color="rgba(0,0,0,0)", line=dict(color=S1, width=2)),
                    text=[f"upper bound {h['product_return_upper']:.2f}"], textposition="bottom center",
                    textfont=dict(color=INK2, size=12), cliponaxis=False,
                    hovertemplate="Upper bound (every opening caused): %{x:.2f}<extra></extra>")
    shape, ann = ref_line("x", 1.0, "break-even")
    fig.update_layout(**layout(height=340, margin=dict(l=190, r=40, t=40), shapes=[shape], annotations=[ann],
                               xaxis=dict(title="Return per BE€ (€ of margin per BeeEuro paid)", range=[-0.2, 4.0], showgrid=True, gridcolor=GRID),
                               yaxis=dict(gridcolor="rgba(0,0,0,0)", autorange="reversed")))
    c1 = ch.block(
        "Product offers look like the best value per BeeEuro; partner cashback returns almost nothing",
        fig, f"Dot and range chart of return per BeeEuro by way of earning: product offers {h['product_return_adjusted']:.2f} at the campaign's "
             f"incremental share ({h['product_adjusted_low']:.2f} to {h['product_adjusted_high']:.2f} by product, upper bound {h['product_return_upper']:.2f}), "
             f"savings campaign 0.88 with a confidence interval crossing 1, partner cashback 0.04 to 0.07, goodwill 0.",
        [[r[0], f"{r[2]:.2f}", f"{r[1]:.2f}", f"{r[3]:.2f}", r[4]] for r in rows]
        + [["Product offers: upper bound (every opening caused)", "", f"{h['product_return_upper']:.2f}", "",
            f"by product {f['product_upper_by_product'][0]:.2f}–{f['product_upper_by_product'][1]:.2f}"]],
        ["Earn type", "Low", "Point", "High", "Label"],
        # narrow: the label's first word is the value, the rest is the note
        narrow=narrow_rows(fig, [(r[0], *r[4].split(" ", 1)) for r in rows], x_title="Return per BE€"),
        note=f"{CORR} for product offers and partner cashback; {CAUSAL} for the campaign. "
             f"Product offers are shown at the savings campaign's measured incremental share ({h['campaign_incremental_share_pct']:.1f}% of openings caused): "
             f"€{h['product_return_adjusted']:.2f} per BE€ for all products together, {h['product_adjusted_low']:.2f} (travel insurance) to "
             f"{h['product_adjusted_high']:.2f} (credit card) by product. The hollow marker (upper bound {h['product_return_upper']:.2f}) "
             f"assumes the offers caused every opening, so it is not an estimate.")

    inter, cash = f["interchange_eur"], f["cashback_net_be"]
    shares = [i / 100 for i in range(0, 99)]
    ret = [inter / (cash * (1 - s)) for s in shares]
    need = f["finding"]["partner_funded_share_needed_to_break_even"]
    fig = go.Figure(go.Scatter(x=[s * 100 for s in shares], y=ret, mode="lines", line=dict(color=S1, width=2),
                               hovertemplate="Partners fund %{x:.0f}% → €%{y:.2f} per BE€<extra></extra>"))
    shape, ann = ref_line("y", 1.0, "break-even")
    vshape, vann = ref_line("x", need * 100, f"{need:.0%}")
    fig.update_layout(**layout(shapes=[shape, vshape], annotations=[ann, vann], margin=dict(t=36),
                               xaxis=dict(title="Share of cashback funded by partners (%)", ticksuffix="%", range=[0, 100]),
                               yaxis=dict(title="Return per bank-paid BE€", range=[0, 2])))
    c2 = ch.block(
        f"Partner cashback pays only if partners fund about {need:.0%} of it",
        fig, "Line chart of partner cashback's return per BeeEuro against the share partners fund; it stays near zero and crosses break-even only at about 96 percent.",
        [[f"{s:.0%}", f"{inter / (cash * (1 - s)):.3f}"] for s in [0, 0.25, 0.5, 0.75, 0.9, 0.95, round(need, 2)]],
        ["Partner-funded share", "Return per BE€"],
        narrow={"layout": dict(xaxis=dict(title=dict(text="Partner-funded share (%)")))},
        note=f"{CORR} Interchange (~{f['finding']['average_interchange_rate']:.2%} of spend) covers only {h['interchange_covers_pct']}% of cashback (~{f['finding']['average_cashback_rate']:.1%}). "
             f"<strong>Revenue caveat:</strong> only card fees are counted; main-account, deposit and retention benefits aren't modelled yet.")
    return section(5, "So what should we do?", "Four recommendations, each derived from the results above.",
                   c1 + c2 + recommendations(f),
                   "Move BeeEuros away from bank-funded cashback and towards product offers and tested, targeted campaigns, and build the holdout that proves it.")


def recommendations(f) -> str:
    h = F.headline_numbers(f)
    allr = f["campaign_profit"]["all_targeted"]
    t = f["travel"]
    cards = [
        ("1", "Renegotiate partner funding first; test any rate cut against a holdout",
         f"Partner cashback takes <strong>{h['partner_share_of_net_issued_pct']}%</strong> of net BeeEuros issued ({f['cashback_net_be']:,.0f} of {f['net_issued_total_be']:,.0f} BE€ in 18 months). "
         f"Card fees cover only <strong>{h['interchange_covers_pct']}%</strong> of it, so it returns €{h['partner_return_low']:.2f}–{h['partner_return_high']:.2f} per BeeEuro and pays only if partners fund "
         f"<strong>≥{h['partner_break_even_share_pct']}%</strong>. It also drives most earning, so a blind rate cut could cut MAE.",
         CORR, "Measure: partner-funded share per contract; for any rate change, partner spend and MAE against a holdout."),
        ("2", "Don't repeat the savings campaign untargeted; test the top 20% with a holdout",
         f"As run it returned <strong>€{allr['return_per_be']:.2f}</strong> per BeeEuro (CI {allr['return_per_be_ci95'][0]:.2f}–{allr['return_per_be_ci95'][1]:.2f}) at €100 per account; "
         f"{h['wasted_payout_pct']:.1f}% of payouts went to people who would have opened anyway. The top 20% by predicted uplift gives "
         f"<strong>{h['top20_return_low']:.2f}–{h['top20_return_high']:.2f}</strong> across two models: promising, not proven.",
         CAUSAL, "Measure: return per BeeEuro in the targeted group vs its own holdout; success = above 1.0 with the CI clear of it."),
        ("3", "Set up a permanent 5% programme holdout",
         f"Every programme-level result on this page is correlational. Product offers, for example, return €{h['product_return_adjusted']:.2f} per BE€ "
         f"if they caused as many openings as the savings campaign did, and up to {h['product_return_upper']:.2f} only if they caused every one. "
         f"The gap depends only on how many openings they caused. About <strong>{f['holdout_size']:,}</strong> customers who never receive offers would settle it.",
         "", "Measure: partner spend, product take-up, balances and churn in the programme group vs the holdout."),
        ("4", "Resize the travel insurance reward",
         f"A {t['reward']} BE€ reward against an assumed €{t['margin']} first-year margin returns <strong>{t['return_borrowed']:.2f}</strong> at the campaign's incremental share "
         f"(break-even margin €{t['break_even_margin']:.0f}). Small money: {eur(t['net_paid'])} in 18 months.",
         CORR, "Measure: take-up and return per BeeEuro after the change, against a holdout for the offer."),
    ]
    out = '<div class="recs">'
    for n, title, body, badge, measure in cards:
        out += f"""<article class="rec"><span class="rec-n">{n}</span><div><h3>{esc(title)}</h3>
<p>{body}</p><p class="rec-meta">{badge} {esc(measure)}</p></div></article>"""
    return out + "</div>"


# --- Page --------------------------------------------------------------------------------

def section(n: int, title: str, lead: str, body: str, so_what: str) -> str:
    return f"""
<section class="chapter" id="ch{n}" aria-labelledby="ch{n}-title">
  <p class="eyebrow">Chapter {n}</p>
  <h2 id="ch{n}-title">{esc(title)}</h2>
  <p class="lead">{esc(lead)}</p>
  {body}
  <p class="so-what"><strong>What this means for the next BeeEuro:</strong> {esc(so_what)}</p>
</section>"""


ANSWER_QUESTION = "Where should the next BeeEuro go?"
ANSWER = "Into product offers and targeted campaigns, not into partner cashback."
NEXT_STEP = "Next step: renegotiate partner funding, and test targeted offers with a holdout group."
EVIDENCE_LEGEND = ("Measured = proven by a randomised holdout. "
                   "Estimate = based on patterns in the data; a holdout would make it proof.")


def tag_badge(tag: str, title: str, extra: str = "") -> str:
    """An opening badge: the chart's tag word on the page, the full wording as a tooltip.
    Colours follow the chapters: estimate = correlational, measured / to be tested = causal."""
    kind = "corr" if tag == "estimate" else "causal"
    return f'<span class="badge {kind}"{extra} title="{esc(title)}">{esc(tag)}</span>'


def hero_rows(f) -> list[dict]:
    """The opening chart's rows, top to bottom, every number from results.json / results CSVs."""
    allr = f["campaign_profit"]["all_targeted"]
    tops = {m: f["campaign_profit"][f"top_20pct_{m}"]["return_per_be"] for m in acfg.UPLIFT_MODELS}
    # Product offers on the ADJUSTED basis (the campaign's measured incremental share), never the upper bound
    return [
        dict(label="Product offers", point=f["product_return_adjusted"],
             low=f["product_adjusted_by_product"][0], high=f["product_adjusted_by_product"][1],
             tag="estimate", note="range across products"),
        dict(label="Savings campaign, top 20% targeted", point=None,
             low=min(tops.values()), high=max(tops.values()), dots=tops,
             tag="to be tested", note="two models disagree"),
        dict(label="Savings campaign, everyone", point=allr["return_per_be"],
             low=allr["return_per_be_ci95"][0], high=allr["return_per_be_ci95"][1],
             tag="measured", note="95% confidence interval"),
        dict(label="Partner cashback", point=None,
             low=f["partner_return_range"][0], high=f["partner_return_range"][1],
             tag="estimate", note="partners fund 0–50%"),
    ]


def hero_value(r: dict) -> str:
    """Value label for one row: point (range), or the range alone."""
    if r["point"] is None:
        return f"€{r['low']:.2f}–{r['high']:.2f} back"
    return f"€{r['point']:.2f} back ({r['low']:.2f}–{r['high']:.2f})"


def hero_chart(f, ch: Charts) -> str:
    rows = hero_rows(f)
    fig = go.Figure()
    annotations = []
    for y, r in enumerate(rows):
        # The range: a thick line from low to high, with end caps so a narrow range stays visible
        fig.add_scatter(x=[r["low"], r["high"]], y=[y, y], mode="lines+markers",
                        line=dict(color=S1, width=4), marker=dict(size=6, color=S1, symbol="line-ns-open",
                                                                   line=dict(color=S1, width=2)),
                        hovertemplate=f"{r['label']}: €%{{x:.2f}} back per €1<extra></extra>")
        if r["point"] is not None:
            fig.add_scatter(x=[r["point"]], y=[y], mode="markers", marker=dict(size=13, color=S1),
                            hovertemplate=f"{r['label']}: €%{{x:.2f}} back per €1<extra></extra>")
        for i, (model, value) in enumerate(r.get("dots", {}).items()):
            # One dot per uplift model, named next to it (left one leans left, right one leans right)
            leans_left = value == r["low"]
            fig.add_scatter(x=[value], y=[y], mode="markers+text", text=[MODEL_NAMES[model].split(" (")[0].lower()],
                            textposition="bottom left" if leans_left else "bottom right",
                            textfont=dict(color=INK2, size=11), cliponaxis=False,
                            marker=dict(size=11, color=SURFACE, line=dict(color=S1, width=2.5)),
                            hovertemplate=f"{MODEL_NAMES[model]}: €%{{x:.2f}} back per €1<extra></extra>")
        # Text block above each row: label, value + evidence tag, then what the range means (grey)
        for text, color, size, shift, bold in [(r["note"], MUTED, 12, 10, False),
                                               (f"{hero_value(r)} · {r['tag']}", INK, 13, 27, False),
                                               (r["label"], INK, 14, 45, True)]:
            annotations.append(dict(xref="paper", x=0, y=y, yshift=shift, xanchor="left", yanchor="bottom",
                                    text=f"<b>{esc(text)}</b>" if bold else esc(text), showarrow=False,
                                    font=dict(color=color, size=size), bgcolor=SURFACE, borderpad=1))
    shape, ann = ref_line("x", 1.0, "break-even")
    shape["layer"] = "below"
    xmax = max(2.0, max(r["high"] for r in rows) + 0.2)
    fig.update_layout(**layout(
        height=480, margin=dict(l=12, r=16, t=28, b=52), shapes=[shape], annotations=annotations + [ann],
        xaxis=dict(title="€ back per €1 paid out", range=[-0.06, xmax], tickprefix="€",
                   tickformat=".2f", dtick=0.5, showgrid=True, gridcolor=GRID),
        yaxis=dict(range=[len(rows) - 0.65, -0.95], visible=False)))
    alt = ("Dot and range chart, on one euro scale, of how much comes back for every euro of BeeEuros paid out, "
           "with a break-even line at 1.00. " + " ".join(
               f"{r['label']}: {hero_value(r).replace('–', ' to ')}, {r['tag']} ({r['note']})."
               for r in rows)
           + f" Top 20% by model: " + ", ".join(f"{MODEL_NAMES[m]} {v:.2f}" for m, v in rows[1]["dots"].items()) + ".")
    table = [[r["label"], f"{r['low']:.2f}", "" if r["point"] is None else f"{r['point']:.2f}", f"{r['high']:.2f}",
              r["tag"], r["note"] + ("" if "dots" not in r else ": " + ", ".join(
                  f"{MODEL_NAMES[m]} {v:.2f}" for m, v in r["dots"].items()))] for r in rows]
    return ch.block("For every €1 of BeeEuros the bank pays out, how much comes back?", fig, alt, table,
                    ["Where the BeeEuros go", "Low", "Point", "High", "Evidence", "What the range means"])


def hero(f, ch: Charts) -> str:
    h = F.headline_numbers(f)
    allr = f["campaign_profit"]["all_targeted"]
    cents = f"{h['partner_cents_low']}–{h['partner_cents_high']}"
    accounts, loss = h["campaign_incremental_accounts"], h["campaign_loss_eur_rounded"]
    partner_badge = tag_badge("estimate", "correlational upper bound: a 5% programme holdout would make it causal")
    product_badge = tag_badge(
        "estimate", f"correlational: {h['product_adjusted_low']:.2f}–{h['product_adjusted_high']:.2f} by product, "
                    f"at the campaign's {h['campaign_incremental_share_pct']:.1f}% incremental share",
        extra=' data-product-figure="adjusted"')
    measured_badge = tag_badge("measured", "causal: randomised holdout")
    tested_badge = tag_badge(
        "to be tested", f"model-dependent: the two uplift models give {h['top20_return_low']:.2f}–{h['top20_return_high']:.2f} "
                        f"for the top 20%; a test with a holdout would settle it")
    points = [
        ("Partner cashback is where most of the money goes and the least comes back.",
         f"It takes {h['partner_share_of_net_issued_pct']}% of all BeeEuros, but the bank gets back only {cents} cents "
         f"per €1 in card fees. It pays only if partners cover about {h['partner_break_even_share_pct']}% of the cost.",
         partner_badge),
        ("Product offers give the best value we can see:",
         f"about €{h['product_return_adjusted']:.2f} back per €1, though some products do better than others.",
         product_badge),
        ("The savings campaign worked, but didn't pay.",
         f"It created about {accounts} extra accounts, yet returned €{allr['return_per_be']:.2f} "
         f"per €1, roughly a €{loss:,.0f} loss. Sending it only to the most persuadable 20% might make it pay, "
         f"but the two models disagree, so that needs a test.",
         measured_badge + " " + tested_badge),
    ]
    points_html = "".join(f'<p><strong>{esc(b)}</strong> {esc(t)} {badge}</p>' for b, t, badge in points)
    return f"""
<header class="hero" id="answer">
  <p class="eyebrow">Bee Bank Loyalty Lab · BeeEuro programme review, Jul 2024 – Dec 2025</p>
  <h1>{esc(ANSWER_QUESTION)}</h1>
  <p class="answer">{esc(ANSWER)}</p>
  {hero_chart(f, ch)}
  <div class="hero-points">{points_html}</div>
  <p class="next-step"><strong>{esc(NEXT_STEP)}</strong></p>
  <p class="evidence-legend">{esc(EVIDENCE_LEGEND)}</p>
  <nav class="toc" aria-label="Chapters"><a href="#ch1">1 · Success</a><a href="#ch2">2 · Drop-out</a>
  <a href="#ch3">3 · Campaign</a><a href="#ch4">4 · Customers</a><a href="#ch5">5 · What to do</a><a href="#method">Method</a></nav>
</header>"""


def method(f) -> str:
    a = f["assumptions"]
    rows = "".join(f"<tr><td>{esc(r.assumption)}</td><td>{esc(r.value)}</td><td>{esc(r.unit)}</td></tr>" for r in a.itertuples())
    v = f["validation"]
    acc = v["analysis"]["accepted_failures"]
    return f"""
<section class="chapter method" id="method" aria-labelledby="method-title">
  <p class="eyebrow">Method</p>
  <h2 id="method-title">Assumptions, caveats and checks</h2>
  <div class="cols">
    <div>
      <h3>Caveats</h3>
      <ul>
        <li><strong>Synthetic data.</strong> Bee Bank, BeeEuro and every partner are fictional; benchmarks used for calibration are public (see docs/calibration_sources.md).</li>
        <li><strong>Value assumptions.</strong> Margins, card-fee rates and the partner-funded share are assumptions, not data. Results that depend on them are shown with ranges.</li>
        <li><strong>Causal vs correlational.</strong> Only the savings campaign has a randomised holdout. Every programme-level return is an upper bound until a 5% programme holdout exists.</li>
        <li><strong>Revenue.</strong> Only card fees and first-year product margins are counted; main-account, deposit and retention benefits aren't modelled.</li>
        <li><strong>Segments</strong> are descriptive: 66.3% matched accuracy on members who have ever earned.</li>
        <li><strong>Incomplete windows</strong> (Dec 2025 and recent cohorts) are shown as incomplete, never as poor performance.</li>
      </ul>
    </div>
    <div>
      <h3>Value assumptions</h3>
      <table class="plain"><thead><tr><th>Assumption</th><th>Value</th><th>Unit</th></tr></thead><tbody>{rows}</tbody></table>
    </div>
  </div>
  <div class="checkbox" role="note">
    <h3>How the numbers were checked</h3>
    <p>The data generator planted known effects (a +3pp campaign uplift, four segments, a funnel leak, data-quality issues) and kept the true values aside.
    The analysis never reads them; a separate validation step compares the results with them.</p>
    <ul>
      <li>Raw data: <strong>{v['raw']['passed']}/{v['raw']['checks']}</strong> checks pass (row counts, ranges, business rules, planted effects).</li>
      <li>Warehouse vs truth: <strong>{v['sql']['passed']}/{v['sql']['checks']}</strong> pass (data-quality counts, funnel, campaign).</li>
      <li>Analyses vs truth: <strong>{v['analysis']['passed']}/{v['analysis']['checks']}</strong> pass, with <strong>{len(acc)} accepted failure</strong>: segmentation accuracy on earners (66.3% vs an 80% bar; ceiling 87.2%). The true campaign uplift and cost lie inside the estimated confidence intervals.</li>
    </ul>
  </div>
</section>"""


CSS = """
:root{color-scheme:light;--page:#f9f9f7;--surface:#fcfcfb;--ink:#0b0b0b;--ink2:#52514e;--muted:#898781;--grid:#e1e0d9;
--ring:rgba(11,11,11,.10);--s1:#2a78d6;--banner:#0b0b0b;--banner-ink:#fcfcfb;--corr:#7a4a00;--corr-bg:#fdf1dc;--causal:#0b5a2a;--causal-bg:#e3f3e8;--model-bg:#ebe9fb;--model:#3c2f8f}
@media (prefers-color-scheme:dark){:root:where(:not([data-theme="light"])){color-scheme:dark;--page:#0d0d0d;--surface:#1a1a19;--ink:#f0efec;--ink2:#c3c2b7;
--grid:#2c2c2a;--ring:rgba(255,255,255,.10);--s1:#3987e5;--banner:#f0efec;--banner-ink:#0d0d0d;--corr:#f5c46b;--corr-bg:#3a2a0d;--causal:#7fd49a;--causal-bg:#12301c;--model-bg:#25214a;--model:#c3bdf5}}
:root[data-theme="dark"]{color-scheme:dark;--page:#0d0d0d;--surface:#1a1a19;--ink:#f0efec;--ink2:#c3c2b7;--grid:#2c2c2a;--ring:rgba(255,255,255,.10);
--s1:#3987e5;--banner:#f0efec;--banner-ink:#0d0d0d;--corr:#f5c46b;--corr-bg:#3a2a0d;--causal:#7fd49a;--causal-bg:#12301c;--model-bg:#25214a;--model:#c3bdf5}
*{box-sizing:border-box}body{margin:0;background:var(--page);color:var(--ink);font:16px/1.55 system-ui,-apple-system,"Segoe UI",sans-serif}
a{color:var(--s1)}
.banner{position:sticky;top:0;z-index:10;background:var(--banner);color:var(--banner-ink);font-size:13px;font-weight:600;letter-spacing:.02em;
padding:6px 16px;display:flex;justify-content:space-between;gap:12px;align-items:center}
.banner button{font:inherit;font-weight:500;background:transparent;color:inherit;border:1px solid currentColor;border-radius:6px;padding:2px 10px;cursor:pointer}
main{max-width:1040px;margin:0 auto;padding:0 20px 64px}
.hero{padding:40px 0 16px}.hero h1{font-size:40px;line-height:1.15;margin:4px 0 12px}
.answer{font-size:26px;line-height:1.3;font-weight:600;max-width:860px;margin:0 0 8px}
.eyebrow{color:var(--ink2);font-size:13px;text-transform:uppercase;letter-spacing:.06em;margin:0}
.hero-points{max-width:860px}.hero-points p{font-size:17px;margin:0 0 12px}
.next-step{font-size:18px;max-width:860px;margin:16px 0 6px}
.evidence-legend{font-size:13px;color:var(--ink2);max-width:860px;margin:0 0 20px}
.toc{display:flex;flex-wrap:wrap;gap:8px}.toc a{font-size:14px;text-decoration:none;padding:4px 10px;border-radius:99px;box-shadow:0 0 0 1px var(--ring);color:var(--ink)}
.chapter{padding:32px 0 8px;border-top:1px solid var(--grid);margin-top:24px}.chapter h2{font-size:28px;margin:2px 0 8px}
.lead{font-size:18px;max-width:820px;color:var(--ink)}
.chart-card{background:var(--surface);border-radius:12px;box-shadow:0 0 0 1px var(--ring);padding:18px 18px 10px;margin:18px 0}
.chart-title{font-size:18px;margin:0 0 4px;line-height:1.35}.chart-note{font-size:14px;color:var(--ink2);margin:0 0 6px}
.chart{width:100%;min-height:170px}
.table-view summary{cursor:pointer;font-size:13px;color:var(--ink2);padding:6px 0}
.table-view table,.plain{border-collapse:collapse;font-size:13px;font-variant-numeric:tabular-nums;margin:6px 0 10px;width:100%}
.table-view td,.table-view th,.plain td,.plain th{border-bottom:1px solid var(--grid);padding:4px 8px;text-align:left}
.badge{display:inline-block;font-size:12px;font-weight:600;padding:1px 8px;border-radius:99px;margin-right:4px;vertical-align:1px}
.badge.corr{background:var(--corr-bg);color:var(--corr)}.badge.causal{background:var(--causal-bg);color:var(--causal)}
.badge.model{background:var(--model-bg);color:var(--model)}.badge a{color:inherit}
.so-what{background:var(--surface);border-left:4px solid var(--s1);padding:12px 16px;border-radius:0 10px 10px 0;font-size:17px;margin:22px 0}
.kpi-tree{display:flex;flex-direction:column;gap:10px;margin:18px 0}
.kt-row{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:10px}
.kt-node{background:var(--surface);box-shadow:0 0 0 1px var(--ring);border-radius:10px;padding:10px 14px;display:flex;flex-direction:column;gap:2px}
.kt-top{border-top:4px solid var(--s1)}.kt-north{border-top:4px solid var(--ink2)}
.kt-label{font-size:12px;color:var(--ink2);text-transform:uppercase;letter-spacing:.05em}.kt-val{font-size:14px;color:var(--ink2)}
.heat-wrap{overflow-x:auto}.heat{border-collapse:separate;border-spacing:2px;font-size:11.5px;font-variant-numeric:tabular-nums}
.heat th{font-weight:500;color:var(--ink2);padding:2px 4px;text-align:right;white-space:nowrap}.heat td{width:30px;height:22px;text-align:center;border-radius:3px}
.heat td.size{color:var(--ink2);width:auto;padding:0 6px;text-align:right}
.heat td.na,.na-key{background:repeating-linear-gradient(45deg,transparent 0 3px,var(--grid) 3px 4px);color:var(--muted)}
.na-key{display:inline-block;width:18px;text-align:center;border-radius:3px}
.seq-legend{display:flex;align-items:center;gap:2px;font-size:12px;color:var(--ink2);margin:8px 0}.seq-legend span{width:18px;height:10px;display:inline-block;border-radius:2px}
.recs{display:grid;gap:12px;margin:18px 0}.rec{display:flex;gap:14px;background:var(--surface);box-shadow:0 0 0 1px var(--ring);border-radius:12px;padding:16px}
.rec h3{margin:0 0 6px;font-size:18px}.rec p{margin:0 0 8px}.rec-n{font-size:28px;font-weight:700;color:var(--s1);min-width:28px}
.rec-meta{font-size:13.5px;color:var(--ink2)}
.cols{display:grid;grid-template-columns:repeat(auto-fit,minmax(320px,1fr));gap:24px}
.checkbox{background:var(--surface);box-shadow:0 0 0 1px var(--ring);border-radius:12px;padding:16px 20px;margin:18px 0}
footer{color:var(--ink2);font-size:13px;border-top:1px solid var(--grid);padding:18px 0;margin-top:32px}
p,li,.lead,.answer,.chart-note,.so-what{text-wrap:pretty}
h1,h2,h3,.chart-title{text-wrap:balance}
@media (max-width:640px){.hero h1{font-size:30px}.answer{font-size:21px}.hero-points p{font-size:16px}}
@media print{.banner{position:static}.table-view{display:none}}
"""

JS = """
const DARK = __DARK__;
function isDark(){const t=document.documentElement.dataset.theme;if(t)return t==="dark";return matchMedia("(prefers-color-scheme: dark)").matches;}
function swap(o,m){if(typeof o==="string"){return m[o.toLowerCase()]||o;}if(Array.isArray(o))return o.map(x=>swap(x,m));
 if(o&&typeof o==="object"){const r={};for(const k in o)r[k]=swap(o[k],m);return r;}return o;}
// Narrow screens: merge each chart's narrow version (if any) into its figure.
const NARROW=matchMedia("(max-width: 640px)");
function merge(a,b){if(b&&typeof b==="object"&&!Array.isArray(b)&&a&&typeof a==="object"&&!Array.isArray(a)){
 const r={...a};for(const k in b)r[k]=merge(a[k],b[k]);return r;}return b===undefined?a:b;}
function renderAll(){const dark=isDark();document.querySelectorAll('script[data-fig]').forEach(s=>{
 const id=s.dataset.fig,div=document.getElementById(id);let spec=JSON.parse(s.textContent);
 if(div.dataset.h0===undefined)div.dataset.h0=div.style.height;   // the wide height, as built
 const n=document.querySelector(`script[data-narrow="${id}"]`);
 if(n&&NARROW.matches){const nr=JSON.parse(n.textContent);
  spec={data:spec.data.map((t,i)=>merge(t,(nr.data||[])[i]||{})),layout:merge(spec.layout,nr.layout||{})};}
 div.style.height=(NARROW.matches&&n&&spec.layout.height)?spec.layout.height+"px":div.dataset.h0;
 const f=dark?swap(spec,DARK):spec;
 Plotly.react(id,f.data,f.layout,{displayModeBar:false,responsive:true});});}
document.getElementById("theme").addEventListener("click",()=>{const d=isDark();document.documentElement.dataset.theme=d?"light":"dark";renderAll();});
matchMedia("(prefers-color-scheme: dark)").addEventListener("change",renderAll);
NARROW.addEventListener("change",renderAll);
renderAll();
"""


def page(f) -> str:
    ch = Charts()
    body = hero(f, ch) + chapter1(f, ch) + chapter2(f, ch) + chapter3(f, ch) + chapter4(f, ch) + chapter5(f, ch) + method(f)
    js = JS.replace("__DARK__", json.dumps({k.lower(): v for k, v in DARK.items()}))
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Where should the next BeeEuro go? · Bee Bank Loyalty Lab (synthetic data)</title>
<style>{CSS}</style>
</head>
<body>
<div class="banner" role="note"><span>SYNTHETIC DATA · Bee Bank, BeeEuro and every partner are fictional</span>
<button id="theme" type="button" aria-label="Switch light or dark theme">Light / dark</button></div>
<main>
{body}
<footer>SYNTHETIC DATA. Bee Bank Loyalty Lab, a portfolio project. Built from the repository's analysis results with <code>python -m story.build</code>.
Definitions: <a href="{REPO_URL}/blob/main/docs/kpi_dictionary.md">docs/kpi_dictionary.md</a> · Assumptions: <a href="{REPO_URL}/blob/main/docs/calibration_sources.md">docs/calibration_sources.md</a> · Future data needs: <a href="{REPO_URL}/blob/main/docs/future_data_needs.md">docs/future_data_needs.md</a>.<br>Code, memo and Power BI report: <a href="{REPO_URL}">GitHub repository</a> · <a href="{REPO_URL}/blob/main/story/management_memo.pdf">memo&nbsp;(PDF)</a> · <a href="{REPO_URL}/blob/main/powerbi/BeeBankLoyalty_report.pdf">Power&nbsp;BI&nbsp;report&nbsp;(PDF)</a></footer>
</main>
<script>{PLOTLY_JS.read_text(encoding="utf-8")}</script>
<script>{js}</script>
</body>
</html>"""


def memo(f) -> str:
    h = F.headline_numbers(f)
    allr = f["campaign_profit"]["all_targeted"]
    t = f["travel"]
    names = {"SAVINGS": "savings", "CREDIT_CARD": "credit card", "INVESTMENT": "investment",
             "HOME_INS": "home insurance", "TRAVEL_INS": "travel insurance"}
    margins = ", ".join(f"{names[k]} €{v}" for k, v in acfg.ASSUMED_FIRST_YEAR_MARGIN_EUR.items())
    cents = f"{h['partner_cents_low']}–{h['partner_cents_high']}"
    accounts, loss = h["campaign_incremental_accounts"], h["campaign_loss_eur_rounded"]
    return f"""# Memo: where should the next BeeEuro go?

> **SYNTHETIC DATA.** Bee Bank, BeeEuro (BE€) and every partner are fictional. Period: Jul 2024 – Dec 2025.

**To:** Bee Bank management · **From:** Loyalty analytics · **Re:** BeeEuro budget allocation

**The question.** Bee Bank gives out ~€1.8M a year in BeeEuros. Which customers, actions and offers should that money go to, so that each BeeEuro produces behaviour the bank wouldn't have got without it?

**The answer.** {ANSWER}

- **Partner cashback is where most of the money goes and the least comes back.** It takes {h['partner_share_of_net_issued_pct']}% of all BeeEuros, but the bank gets back only {cents} cents per €1 in card fees. It pays only if partners cover about {h['partner_break_even_share_pct']}% of the cost. *(Estimate.)*
- **Product offers give the best value we can see:** about €{h['product_return_adjusted']:.2f} back per €1, though some products do better than others ({h['product_adjusted_low']:.2f}–{h['product_adjusted_high']:.2f} by product, at the campaign's {h['campaign_incremental_share_pct']:.1f}% incremental share). *(Estimate.)*
- **The savings campaign worked, but didn't pay.** It created about {accounts} extra accounts, yet returned €{allr['return_per_be']:.2f} per €1, roughly a €{loss:,.0f} loss *(measured)*. Sending it only to the most persuadable 20% might make it pay ({h['top20_return_low']:.2f}–{h['top20_return_high']:.2f}), but the two models disagree, so that needs a test *(to be tested)*.

**{NEXT_STEP}**

*{EVIDENCE_LEGEND}*

## Recommendations

1. **Renegotiate partner funding first; test any rate cut against a holdout.** Card fees cover only {h['interchange_covers_pct']}% of partner cashback, so it returns €{h['partner_return_low']:.2f}–{h['partner_return_high']:.2f} per BeeEuro and pays only if partners fund ≥{h['partner_break_even_share_pct']}%. It drives most earning, so a blind cut could reduce engagement. *(Correlational upper bound.)*
2. **Don't repeat the savings campaign untargeted; test the top 20% with a holdout.** As run: €{allr['return_per_be']:.2f} per BeeEuro (95% CI {allr['return_per_be_ci95'][0]:.2f}–{allr['return_per_be_ci95'][1]:.2f}) at €100 per account; {h['wasted_payout_pct']:.1f}% of payouts went to people who would have opened anyway. The top 20% gives {h['top20_return_low']:.2f}–{h['top20_return_high']:.2f} (two models): worth a test, not a rollout. *(Causal.)*
3. **Set up a permanent 5% programme holdout** (~{f['holdout_size']:,} customers who never receive offers). Every programme-level result is correlational today: product offers return €{h['product_return_adjusted']:.2f} per BeeEuro if they caused as many openings as the campaign did, and up to €{h['product_return_upper']:.2f} only if they caused every one.
4. **Resize the travel insurance reward.** {t['reward']} BE€ against an assumed €{t['margin']} first-year margin returns {t['return_borrowed']:.2f} at the campaign's incremental share (break-even margin €{t['break_even_margin']:.0f}). Small money: {t['net_paid']:,.0f} BE€ in 18 months. *(Correlational.)*

## Main assumptions and caveats

- **Assumed values:** first-year margin per new product ({margins}); card fees {acfg.ASSUMED_INTERCHANGE_DEBIT:.1%} debit / {acfg.ASSUMED_INTERCHANGE_CREDIT:.1%} credit (EU caps); partners fund {acfg.ASSUMED_PARTNER_FUNDED_SHARE:.0%} of cashback (0% and 100% also shown).
- **Evidence:** only the savings campaign is causal (randomised 80/20 holdout: +{h['uplift_pp']:.2f}pp, CI {h['uplift_ci'][0]:.2f}–{h['uplift_ci'][1]:.2f}). Programme-level returns are upper bounds until a programme holdout exists.
- **Not modelled:** main-account, deposit and retention benefits of the programme.
- **Engagement:** only {h['earn_within_120d_pct']}% of members earn within 4 months of joining; {h['ever_earned_pct']}% have ever earned. Customer segments are descriptive only (66.3% accuracy on earners).

Full story, charts and checks: <{LIVE_URL}>.
"""


def main() -> None:
    f = F.compute()
    # LF line endings on every platform: index.html is marked -text in .gitattributes,
    # so Git stores it exactly as written.
    OUT.write_text(page(f), encoding="utf-8", newline="\n")
    MEMO.write_text(memo(f), encoding="utf-8")
    (ROOT / "story" / "facts.json").write_text(json.dumps(F.headline_numbers(f), indent=2), encoding="utf-8")
    print(f"Wrote {OUT} ({OUT.stat().st_size / 1e6:.1f} MB), {MEMO.name} and facts.json")


if __name__ == "__main__":
    main()
