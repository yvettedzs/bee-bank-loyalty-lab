"""Tests for the story page and the management memo (synthetic data).

Run from the repo root:  python -m pytest story/tests -q   (after `python -m story.build`)
"""
import html
import json
import re
from pathlib import Path

import pytest

from story import build

ROOT = Path(__file__).resolve().parents[2]
PAGE = ROOT / "story" / "index.html"
MEMO = ROOT / "story" / "management_memo.md"
FACTS = ROOT / "story" / "facts.json"

# Real banks that must never appear (no names, no branding). Includes the two
# institutions behind the calibration benchmarks: they're cited in docs, not here.
REAL_BANKS = ["Erste", "NatWest", "Santander", "HSBC", "Barclays", "BNP", "Deutsche Bank", "Revolut", "Rabobank",
              "Raiffeisen", "OTP", "UniCredit", "Lloyds", "ABN AMRO", "Commerzbank", "KBC", "Nordea", "ING Bank", "Monzo"]


@pytest.fixture(scope="module")
def page():
    if not PAGE.exists():
        pytest.skip("run `python -m story.build` first")
    return PAGE.read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def memo():
    return MEMO.read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def facts():
    return json.loads(FACTS.read_text(encoding="utf-8"))


def visible_text(html: str) -> str:
    html = re.sub(r"<script.*?</script>", " ", html, flags=re.S)
    html = re.sub(r"<style.*?</style>", " ", html, flags=re.S)
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html))


# --- Self-contained, labelled, no real banks ------------------------------------------------

def test_page_is_self_contained(page):
    assert not re.search(r"<script[^>]+src=", page)
    assert not re.search(r"<link[^>]+href=", page)
    assert "url(http" not in page and "@import" not in page
    assert "plotly.js (basic - minified) v4.1.1" in page          # the partial bundle, inlined


def test_synthetic_banner_on_every_screen(page):
    assert re.search(r'<div class="banner"[^>]*>.*?SYNTHETIC DATA', page, flags=re.S)
    assert re.search(r"\.banner\{position:sticky;top:0", page)
    assert "SYNTHETIC DATA" in page.split("<footer>")[1]
    assert page.count("SYNTHETIC DATA") >= 2


def test_footer_links_to_the_repository_docs_and_pdfs(page):
    """The live page links back to GitHub: the repository, the three docs and both PDFs,
    and every linked file exists in the repo (catches a rename)."""
    footer = page.split("<footer>")[1].split("</footer>")[0]
    assert f'<a href="{build.REPO_URL}">GitHub repository</a>' in footer
    files = ["docs/kpi_dictionary.md", "docs/calibration_sources.md", "docs/future_data_needs.md",
             "story/management_memo.pdf", "powerbi/BeeBankLoyalty_report.pdf"]
    for f in files:
        assert f'href="{build.REPO_URL}/blob/main/{f}"' in footer, f
        assert (ROOT / f).exists(), f


def test_no_real_bank_names(page, memo):
    for text in (visible_text(page), memo):
        for bank in REAL_BANKS:
            assert not re.search(rf"\b{re.escape(bank)}\b", text), bank


# --- Five chapters, so-what lines --------------------------------------------

def results_json() -> dict:
    return json.loads((ROOT / "analysis" / "results" / "results.json").read_text(encoding="utf-8"))


def hero_html(page) -> str:
    return page.split('id="ch1"')[0]


def hero_spec(page) -> dict:
    return json.loads(re.search(r'<script type="application/json" data-fig="chart1">(.*?)</script>',
                                hero_html(page), flags=re.S).group(1))


def expected_opening() -> dict:
    """The opening's numbers, straight from the results files (not from facts.json)."""
    import pandas as pd
    res = results_json()
    camp = res["profit"]["campaign"]["all_targeted"]
    pc = pd.read_csv(ROOT / "analysis" / "results" / "profit_partner_cashback.csv").set_index("partner_funded_share")
    opening = res["profit"]["opening"]
    return {
        "partner_share_pct": round(opening["partner_share_of_net_issued"] * 100),
        "partner_range": [pc.loc[0.0, "return_per_be_upper_bound"], pc.loc[0.5, "return_per_be_upper_bound"]],
        "partner_break_even_pct": round(res["profit"]["finding_interchange_vs_cashback"]["partner_funded_share_needed_to_break_even"] * 100),
        "product": opening["product_return_adjusted"],
        "product_range": opening["product_return_adjusted_by_product_range"],
        "top20": res["profit"]["campaign_top_20pct_return_range"],
        "top20_by_model": {m: res["profit"]["campaign"][f"top_20pct_{m}"]["return_per_be"] for m in ["logistic", "gradient_boosting"]},
        "campaign": camp["return_per_be"], "campaign_ci": camp["return_per_be_ci95"],
        "accounts": round(camp["incremental_accounts"]),
        "loss": int(round(-camp["incremental_profit_eur"], -1)),
    }


# --- The opening: answer first, one chart, three points, next step -------------------------------

def test_opening_order_answer_chart_points_next_step(page):
    hero = hero_html(page)
    assert re.search(rf"<h1>{re.escape(build.ANSWER_QUESTION)}</h1>", hero)
    assert f'<p class="answer">{build.ANSWER}</p>' in hero
    assert build.ANSWER == "Into product offers and targeted campaigns, not into partner cashback."
    order = [f"<h1>{build.ANSWER_QUESTION}</h1>", build.ANSWER, 'data-fig="chart1"',
             "Partner cashback is where most of the money goes and the least comes back.",
             "Product offers give the best value we can see:",
             "The savings campaign worked, but didn&#x27;t pay.",
             html.escape(build.NEXT_STEP), html.escape(build.EVIDENCE_LEGEND)]
    positions = [hero.index(s) for s in order]
    assert positions == sorted(positions)
    assert page.index('class="banner"') < positions[0]               # synthetic banner stays above
    assert 'class="tiles"' not in page and 'class="tile"' not in page  # old stat tiles removed
    assert "look like better value" not in page                      # old answer paragraph removed


def test_opening_paragraphs_quote_results_json(page):
    e = expected_opening()
    text = visible_text(hero_html(page))
    assert (f"It takes {e['partner_share_pct']}% of all BeeEuros, but the bank gets back only "
            f"{round(e['partner_range'][0] * 100)}–{round(e['partner_range'][1] * 100)} cents per €1 in card fees. "
            f"It pays only if partners cover about {e['partner_break_even_pct']}% of the cost.") in text
    assert f"about €{e['product']:.2f} back per €1, though some products do better than others." in text
    assert (f"It created about {e['accounts']} extra accounts, yet returned €{e['campaign']:.2f} per €1, "
            f"roughly a €{e['loss']:,} loss.") in text
    # the approved wording, as numbers (guards against a silent change in the data)
    assert (e["partner_share_pct"], e["partner_break_even_pct"], e["accounts"], e["loss"]) == (91, 96, 313, 4350)
    assert f"{e['product']:.2f}" == "1.47" and [f"{x:.2f}" for x in e["product_range"]] == ["0.64", "1.70"]


def badges(fragment: str) -> list[tuple[str, str, str]]:
    """(colour class, tooltip, visible word) of every badge in an HTML fragment."""
    return [(k, html.unescape(t), w) for k, t, w in
            re.findall(r'<span class="badge (\w+)"[^>]*?title="([^"]*)">([^<]*)</span>', fragment)]


def test_opening_badges_use_the_chart_tag_words_with_the_long_wording_as_tooltip(page, facts):
    """In the opening, badges say what the chart tags and the legend say (estimate / measured /
    to be tested), in the chapters' colours, with the full wording as a hover tooltip."""
    points = re.findall(r'<div class="hero-points">(.*?)</div>', hero_html(page), flags=re.S)[0]
    partner, product, campaign = re.findall(r"<p>(.*?)</p>", points, flags=re.S)
    assert badges(partner) == [("corr", "correlational upper bound: a 5% programme holdout would make it causal", "estimate")]
    [(kind, tooltip, word)] = badges(product)
    assert (kind, word) == ("corr", "estimate") and 'data-product-figure="adjusted"' in product
    assert tooltip.startswith("correlational:")
    [measured, tested] = badges(campaign)
    assert measured == ("causal", "causal: randomised holdout", "measured")
    assert tested[0] == "causal" and tested[2] == "to be tested" and tested[1].startswith("model-dependent:")
    assert f"{facts['top20_return_low']:.2f}–{facts['top20_return_high']:.2f}" in tested[1]
    # the three words are the chart's tags and the legend's terms
    tags = {"estimate", "measured", "to be tested"}
    assert {b[2] for b in badges(points)} == tags
    assert all(t in json.dumps(hero_spec(page)) for t in tags)
    assert "Measured =" in build.EVIDENCE_LEGEND and "Estimate =" in build.EVIDENCE_LEGEND
    # every badge in the opening carries a tooltip; the chapters keep their full badge text
    assert len(re.findall(r'<span class="badge ', points)) == len(badges(points)) == 4
    chapters = page.split('id="ch1"')[1]
    assert build.CAUSAL in chapters and build.CORR in chapters
    assert not re.search(r'<span class="badge \w+"[^>]*>(estimate|measured|to be tested)</span>', chapters)


def test_opening_chart_rows_values_tags_and_notes(page):
    """Four rows, top to bottom, on one € scale, with a break-even line at 1.00. Every row has
    a value label, its evidence tag as text and a grey note saying what the range means; the
    alt text and the table carry the same notes. Every number comes from the results files."""
    e = expected_opening()
    card = re.search(r'<figure class="chart-card">(.*?)</figure>', hero_html(page), flags=re.S).group(1)
    assert "For every €1 of BeeEuros the bank pays out, how much comes back?" in card
    rows = [("Product offers", f"€{e['product']:.2f} back ({e['product_range'][0]:.2f}–{e['product_range'][1]:.2f})",
             "estimate", "range across products"),
            ("Savings campaign, top 20% targeted", f"€{e['top20'][0]:.2f}–{e['top20'][1]:.2f} back",
             "to be tested", "two models disagree"),
            ("Savings campaign, everyone", f"€{e['campaign']:.2f} back ({e['campaign_ci'][0]:.2f}–{e['campaign_ci'][1]:.2f})",
             "measured", "95% confidence interval"),
            ("Partner cashback", f"€{e['partner_range'][0]:.2f}–{e['partner_range'][1]:.2f} back",
             "estimate", "partners fund 0–50%")]
    spec = hero_spec(page)
    texts = [a["text"] for a in spec["layout"]["annotations"]]
    labels = [t for t in texts if t.startswith("<b>")]
    assert labels == [f"<b>{html.escape(r[0])}</b>" for r in rows]                  # top to bottom
    for label, value, tag, note in rows:
        assert f"{value} · {tag}" in texts, (label, value)
        assert note in texts
        notes = [a for a in spec["layout"]["annotations"] if a["text"] == note]
        assert notes[0]["font"]["color"] == build.MUTED                              # grey
    assert "break-even" in texts
    assert [s["x0"] for s in spec["layout"]["shapes"]] == [1.0]
    # dots at the right values: product point, both models' top 20%, the campaign point
    xs = sorted(round(x, 4) for t in spec["data"] if t["mode"] != "lines+markers" for x in t["x"])
    assert xs == sorted(round(x, 4) for x in [e["product"], e["campaign"], *e["top20_by_model"].values()])
    # alt text and table: every row with its value, tag and note
    alt = html.unescape(re.search(r'aria-label="([^"]*)"', card).group(1))
    table = visible_text(card.split("<table")[1])
    for label, value, tag, note in rows:
        assert f"{label}: {value.replace('–', ' to ')}, {tag} ({note})." in alt
        assert label in table and tag in table and note in table


def test_opening_product_figure_uses_the_incremental_share_adjusted_basis(page, memo, facts):
    """The product-offer figure in the opening must be the ADJUSTED return (the campaign's
    measured incremental share), never the all-caused upper bound."""
    res = results_json()
    import pandas as pd
    bt = pd.read_csv(ROOT / "analysis" / "results" / "profit_by_earn_type.csv").set_index("earn_type")
    adjusted = round(bt.loc["Product offers (borrowed campaign share)", "return_per_be"], 2)
    upper = round(bt.loc["Product offers (upper bound)", "return_per_be"], 2)
    assert facts["product_return_adjusted"] == adjusted == round(res["profit"]["opening"]["product_return_adjusted"], 2) < upper
    assert facts["campaign_incremental_share_pct"] == round(res["campaign"]["campaign_incremental_share"] * 100, 1)

    badge = html.unescape(re.search(r'<span class="badge corr" data-product-figure="adjusted" title="([^"]*)">estimate</span>',
                                    hero_html(page)).group(1))      # the tooltip carries the figures
    assert f"{facts['product_adjusted_low']:.2f}–{facts['product_adjusted_high']:.2f} by product" in badge
    assert f"{facts['campaign_incremental_share_pct']:.1f}% incremental share" in badge
    hero_all = visible_text(hero_html(page)) + json.dumps(hero_spec(page))
    for wrong in [f"{upper:.2f}", "4.00"]:          # pooled and per-product all-caused figures
        assert wrong not in hero_all, wrong

    memo_answer = memo.split("**The answer.**")[1].split("## Recommendations")[0]
    assert f"about €{adjusted:.2f} back per €1" in memo_answer
    assert f"{upper:.2f}" not in memo_answer

    # In the chapter 5 chart and the recommendation, the all-caused figure appears only as the upper bound
    text = visible_text(page)
    assert f"upper bound {upper:.2f}" in text
    assert f"{adjusted:.2f}–{upper:.2f}" not in text and f"{adjusted:.2f} to {upper:.2f}" not in text


def test_memo_opening_matches_the_page(memo):
    e = expected_opening()
    answer = memo.split("**The answer.**")[1].split("## Recommendations")[0]
    assert answer.strip().startswith(build.ANSWER)
    for s in ["**Partner cashback is where most of the money goes and the least comes back.**",
              "**Product offers give the best value we can see:**", "**The savings campaign worked, but didn't pay.**",
              f"**{build.NEXT_STEP}**", build.EVIDENCE_LEGEND,
              f"{e['partner_share_pct']}% of all BeeEuros", f"about {e['accounts']} extra accounts",
              f"roughly a €{e['loss']:,} loss", "*(measured)*", "*(to be tested)*", "*(Estimate.)*"]:
        assert s in answer, s


def test_five_chapters_each_end_with_the_next_beeeuro_line(page):
    titles = re.findall(r'<h2 id="ch(\d)-title">(.*?)</h2>', page)
    assert [t[1] for t in titles] == ["What does success look like?", "Where do customers drop out?",
                                      "Did the campaign work?", "Who are our customers?", "So what should we do?"]
    sections = re.findall(r'<section class="chapter" id="ch\d".*?</section>', page, flags=re.S)
    assert len(sections) == 5
    for s in sections:
        tail = s.rsplit("</figure>", 1)[-1]
        assert "What this means for the next BeeEuro:" in tail


# --- Charts: takeaway titles, alt text, table views, one palette -----------------------------

def test_every_chart_has_a_takeaway_title_alt_text_and_table(page):
    cards = re.findall(r'<figure class="chart-card">(.*?)</figure>', page, flags=re.S)
    assert len(cards) >= 13                                      # hero + 12 in the chapters
    for c in cards:
        title = re.search(r'<h3 class="chart-title">(.*?)</h3>', c).group(1)
        assert len(title.split()) >= 5, title                       # a sentence, not a label
        assert re.search(r'aria-label="[^"]{30,}"', c)               # meaningful alt text
        assert "<table" in c                                         # table view (or the table itself)
    for fid in re.findall(r'data-fig="(chart\d+)"', page):
        assert f'id="{fid}"' in page


def test_every_chart_div_has_a_fixed_height_equal_to_its_figure(page):
    """Plotly's responsive resize sets its container to height:100%: the chart <div>
    needs a fixed height, or the box collapses under the SVG (see test_render.py)."""
    specs = dict(re.findall(r'<script type="application/json" data-fig="(chart\d+)">(.*?)</script>', page, flags=re.S))
    divs = dict(re.findall(r'<div id="(chart\d+)" class="chart" style="height:(\d+)px"', page))
    assert set(divs) == set(specs) and len(divs) == 13        # hero + 12 in the chapters
    for fid, spec in specs.items():
        assert int(divs[fid]) == json.loads(spec)["layout"]["height"], fid


# --- Narrow screens (<= 640 px) ----------------------------------------------------------------

def chart_specs(page, kind: str = "fig") -> dict:
    return {k: json.loads(v) for k, v in
            re.findall(rf'<script type="application/json" data-{kind}="(chart\d+)">(.*?)</script>', page, flags=re.S)}


def table_text(page, fid: str) -> str:
    """The text of the table view in the same card as chart `fid`."""
    card = re.search(rf'<div id="{fid}" class="chart".*?</figure>', page, flags=re.S).group(0)
    return html.unescape(re.sub(r"<[^>]+>", " ", card.split('<details class="table-view">')[1]))


def category_charts(page) -> dict:
    """Charts with one category per row (3 or more text categories on the y axis)."""
    return {fid: s for fid, s in chart_specs(page).items()
            if len({y for t in s["data"] for y in (t.get("y") or []) if isinstance(y, str)}) >= 3}


def test_category_charts_have_a_narrow_version_with_full_labels_above_each_row(page):
    """Funnel, the three segment charts and the return-by-earn-type chart: on narrow screens
    the labels move from the left margin to a line above each row, in full, with the value."""
    charts, narrow = category_charts(page), chart_specs(page, "narrow")
    assert len(charts) == 5
    for fid, spec in charts.items():
        n = narrow[fid]["layout"]
        assert n["yaxis"]["showticklabels"] is False and n["margin"]["l"] <= 16, fid
        labels = [a["text"] for a in n["annotations"] if a.get("name") == "row-label"]
        cats = {y for t in spec["data"] for y in (t.get("y") or []) if isinstance(y, str)}
        assert len(labels) == len(cats), fid
        for cat in cats:
            assert any(l.startswith(f"<b>{cat}</b>  ") for l in labels), (fid, cat)


def test_narrow_notes_are_short_and_also_in_the_table_view(page):
    """Each per-row note is a grey line under its label; a note too long for 390 px is left
    out on narrow screens. Every note shown is also in the chart's table view."""
    shown = 0
    for fid in category_charts(page):
        for a in chart_specs(page, "narrow")[fid]["layout"]["annotations"]:
            if a.get("name") == "row-note":
                shown += 1
                assert len(a["text"]) <= build.NARROW_NOTE_MAX, a["text"]
                assert a["text"] in table_text(page, fid), (fid, a["text"])
    assert shown >= 12


def test_narrow_versions_hide_bar_and_dot_text_and_keep_the_figures_height_rule(page):
    figs, narrow = chart_specs(page), chart_specs(page, "narrow")
    assert set(narrow) <= set(figs) and len(narrow) == 10
    for fid in category_charts(page):
        n = narrow[fid]
        assert len(n["data"]) == len(figs[fid]["data"])
        for t, patch in zip(figs[fid]["data"], n["data"]):
            if t["type"] == "bar":
                assert patch == {"textposition": "none"}
            elif "text" in t.get("mode", ""):
                assert "text" not in patch["mode"]
        assert n["layout"]["height"] > 0


# "X €" written the wrong way round: the whole amount (a number or range, optionally with k/M,
# a Plotly %{...} value, or a </strong> before €), with about 20 characters on each side, so a
# failure shows where it is. BE€ amounts ("10 BE€") and unit labels ("(€)") don't match.
X_EURO = re.compile(r".{0,20}(?:(?<![\d.,–])\d(?:[\d,.–]*\d)?[kM]?|%\{[^}]*\}|</strong>) €.{0,20}")


def test_euro_amounts_put_the_symbol_first(page, memo):
    """€X, never X €: page text, chart JSON (titles, labels, hover text, ticks) and the memo.
    BE€ amounts stay "X BE€"; unit labels like "(€)" and "Margin (upper bound) €" stay."""
    # Decoded: Plotly's JSON writes € as \\u20ac, which a plain text search would miss
    charts = " ".join(json.dumps(json.loads(s), ensure_ascii=False) for s in
                      re.findall(r'<script type="application/json"[^>]*>(.*?)</script>', page, flags=re.S))
    for name, text in (("page text", visible_text(page)), ("chart JSON", charts), ("memo", memo)):
        found = [m.group(0) for m in X_EURO.finditer(text)]
        assert not found, f"{name}: euro amounts written as 'X €' instead of '€X': {found}"
    assert '"ticksuffix": " €"' not in charts and '"tickprefix": "€"' in charts


def test_docs_put_the_euro_symbol_first():
    """The same rule for every Markdown file in the repo: the README, docs/, the other
    READMEs, the report spec and CLAUDE.md (hidden folders such as .venv are skipped)."""
    docs = [p for p in ROOT.glob("**/*.md") if not any(part.startswith(".") for part in p.relative_to(ROOT).parts)]
    assert {"README.md", "CLAUDE.md", "docs/kpi_dictionary.md"} <= {p.relative_to(ROOT).as_posix() for p in docs}
    for p in docs:
        found = [m.group(0) for m in X_EURO.finditer(p.read_text(encoding="utf-8"))]
        assert not found, f"{p.relative_to(ROOT).as_posix()}: euro amounts written as 'X €' instead of '€X': {found}"


def test_text_wraps_without_orphans(page):
    css = re.search(r"<style>(.*?)</style>", page, flags=re.S).group(1)
    assert "p,li,.lead,.answer,.chart-note,.so-what{text-wrap:pretty}" in css
    assert "h1,h2,h3,.chart-title{text-wrap:balance}" in css


def test_every_chart_colour_has_a_dark_mode_step(page):
    dark = {k.lower() for k in build.DARK}
    for spec in re.findall(r'<script type="application/json" data-(?:fig|narrow)="chart\d+">(.*?)</script>', page, flags=re.S):
        colours = set(re.findall(r'"(#[0-9a-fA-F]{6})"', spec)) | set(re.findall(r'"(rgba\([^)]*\))"', spec))
        colours = {c.lower() for c in colours} - {"#ffffff", "#fcfcfb", "rgba(0,0,0,0)"}
        assert colours <= dark, colours - dark


# --- Honest uncertainty on the page itself ---------------------------------------------------

def test_ranges_cis_and_evidence_labels_are_on_the_page(page, facts):
    text = visible_text(page)
    assert f"{facts['top20_return_low']:.2f}–{facts['top20_return_high']:.2f}" in text
    lo, hi = facts["campaign_return_ci"]
    assert f"{lo:.2f}–{hi:.2f}" in text
    assert page.count('class="badge corr"') >= 6
    assert page.count('class="badge causal"') >= 4
    # every chart that shows programme-level profit carries the correlational badge in its card
    for c in re.findall(r'<figure class="chart-card">(.*?)</figure>', page, flags=re.S):
        if "upper bound" in c.lower() and "Partner" in c:
            assert 'class="badge corr"' in c


def test_recommendations(page):
    recs = re.findall(r'<article class="rec">(.*?)</article>', page, flags=re.S)
    assert len(recs) == 4
    assert "Renegotiate partner funding first; test any rate cut against a holdout" in recs[0]
    assert 'badge corr' in recs[0] and 'badge causal' in recs[1] and 'badge corr' in recs[3]


# --- Numbers match the results ---------------------------------------------------------------

def test_answer_numbers_match_the_data(facts):
    assert facts["partner_share_of_net_issued_pct"] == 91
    assert (facts["partner_return_low"], facts["partner_return_high"]) == (0.04, 0.07)
    assert facts["partner_break_even_share_pct"] == 96


def test_key_numbers_appear_in_page_and_memo(page, memo, facts):
    text = visible_text(page)
    for s in [f"{facts['partner_share_of_net_issued_pct']}%", f"{facts['campaign_return']:.2f}",
              f"{facts['wasted_payout_pct']:.1f}%",
              f"95% CI {facts['uplift_ci'][0]:.1f} to {facts['uplift_ci'][1]:.1f}",
              f"{facts['product_return_adjusted']:.2f}", f"upper bound {facts['product_return_upper']:.2f}",
              f"{facts['product_adjusted_low']:.2f} (travel insurance) to {facts['product_adjusted_high']:.2f} (credit card) by product",
              f"{facts['travel_return_borrowed']:.2f}", f"≥{facts['partner_break_even_share_pct']}%"]:
        assert s in text, s
    for s in [f"{facts['partner_share_of_net_issued_pct']}%", f"€{facts['campaign_return']:.2f}",
              f"{facts['top20_return_low']:.2f}–{facts['top20_return_high']:.2f}", f"{facts['wasted_payout_pct']:.1f}%",
              f"≥{facts['partner_break_even_share_pct']}%", f"{facts['travel_return_borrowed']:.2f}"]:
        assert s in memo, s


def test_facts_match_results_json(facts):
    res = json.loads((ROOT / "analysis" / "results" / "results.json").read_text(encoding="utf-8"))
    camp = res["profit"]["campaign"]["all_targeted"]
    assert facts["campaign_return"] == round(camp["return_per_be"], 2)
    assert [facts["top20_return_low"], facts["top20_return_high"]] == [round(x, 2) for x in res["profit"]["campaign_top_20pct_return_range"]]
    assert facts["uplift_pp"] == round(res["campaign"]["uplift_pp"], 2)


def test_validation_box_matches_the_summary(page):
    v = json.loads((ROOT / "analysis" / "results" / "validation_summary.json").read_text(encoding="utf-8"))
    text = visible_text(page)
    for mode in ["raw", "sql", "analysis"]:
        assert f"{v[mode]['passed']}/{v[mode]['checks']}" in text
    assert "1 accepted failure" in text


# --- Memo ----------------------------------------------------------------------------------------

def test_memo_is_one_page_with_question_answer_recs_and_caveats(memo):
    words = len(re.findall(r"\w+", memo))
    assert words <= 600, words
    assert "SYNTHETIC DATA" in memo
    assert "# Memo: where should the next BeeEuro go?" in memo
    assert "**The answer.**" in memo
    assert len(re.findall(r"^\d\. \*\*", memo, flags=re.M)) == 4
    assert "## Main assumptions and caveats" in memo
    assert "(Correlational" in memo and "(Causal.)" in memo
