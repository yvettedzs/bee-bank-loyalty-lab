"""Tests for the story page and the management memo (synthetic data).

Run from the repo root:  python -m pytest story/tests -q   (after `python -m story.build`)
"""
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


def test_no_real_bank_names(page, memo):
    for text in (visible_text(page), memo):
        for bank in REAL_BANKS:
            assert not re.search(rf"\b{re.escape(bank)}\b", text), bank


# --- Answer first, five chapters, so-what lines --------------------------------------------

def test_answer_comes_before_any_chapter(page):
    q = page.index(build.ANSWER_QUESTION)
    a = page.index("Into product offers and targeted campaigns")
    assert q < a < page.index('id="ch1"')
    # the approved answer text, verbatim; only the correlational badge is inserted after "better value"
    text = visible_text(page.split('id="ch1"')[0])
    before, after = build.ANSWER.split("Product offers look like better value")
    assert before.strip() in text
    assert "Product offers look like better value correlational:" in text
    assert after.strip() in text.replace(" ,", ",")


def test_product_offer_claim_is_marked_correlational(page, memo):
    hero = page.split('id="ch1"')[0]
    assert re.search(r'better value <span class="badge corr" data-product-figure="adjusted">correlational:', hero)
    assert "better value *(correlational:" in memo


def test_answer_product_figure_uses_the_incremental_share_adjusted_basis(page, memo, facts):
    """The product-offer figure next to the answer must be the ADJUSTED return (the campaign's
    measured incremental share), never the all-caused upper bound."""
    res = json.loads((ROOT / "analysis" / "results" / "results.json").read_text(encoding="utf-8"))
    import pandas as pd
    bt = pd.read_csv(ROOT / "analysis" / "results" / "profit_by_earn_type.csv").set_index("earn_type")
    adjusted = round(bt.loc["Product offers (borrowed campaign share)", "return_per_be"], 2)
    upper = round(bt.loc["Product offers (upper bound)", "return_per_be"], 2)
    assert facts["product_return_adjusted"] == adjusted < upper == facts["product_return_upper"]
    assert facts["campaign_incremental_share_pct"] == round(res["campaign"]["campaign_incremental_share"] * 100, 1)

    badge = re.search(r'<span class="badge corr" data-product-figure="adjusted">(.*?)</span>', page.split('id="ch1"')[0]).group(1)
    assert f"{adjusted:.2f} € per BE€" in badge
    assert f"{facts['campaign_incremental_share_pct']:.1f}% incremental share" in badge
    assert f"{facts['product_adjusted_low']:.2f}–{facts['product_adjusted_high']:.2f} by product" in badge
    hero_text = visible_text(page.split('id="ch1"')[0])
    for wrong in [f"{upper:.2f}", "4.00", "1.50"]:          # pooled and per-product all-caused figures
        assert wrong not in hero_text, wrong

    memo_answer = memo.split("**The answer.**")[1].split("## Recommendations")[0]
    assert f"€{adjusted:.2f} per BeeEuro at the campaign's" in memo_answer
    assert f"{upper:.2f}" not in memo_answer

    # In the chart and the recommendation, the all-caused figure appears only as the upper bound
    text = visible_text(page)
    assert f"upper bound {upper:.2f}" in text
    assert f"{adjusted:.2f}–{upper:.2f}" not in text and f"{adjusted:.2f} to {upper:.2f}" not in text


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
    assert len(cards) >= 12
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
    assert set(divs) == set(specs) and len(divs) == 12
    for fid, spec in specs.items():
        assert int(divs[fid]) == json.loads(spec)["layout"]["height"], fid


def test_every_chart_colour_has_a_dark_mode_step(page):
    dark = {k.lower() for k in build.DARK}
    for spec in re.findall(r'<script type="application/json" data-fig="chart\d+">(.*?)</script>', page, flags=re.S):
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
              f"{facts['product_adjusted_low']:.2f}–{facts['product_adjusted_high']:.2f} by product",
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
