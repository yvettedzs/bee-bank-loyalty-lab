"""Render test for story/index.html in a real browser (synthetic data).

Bug this guards against: after a window resize (e.g. when the vertical scrollbar
appears), Plotly's responsive mode set each chart container to height:100%. Our
chart <div>s had no fixed height, so the box collapsed to its min-height while the
SVG kept its full height and spilled over the next card.

The test loads the page in headless Edge (scrollbars visible), changes the page
width the way a scrollbar appearing does, fires a real `resize` event so Plotly's
own handler runs, then checks every chart: <div> height == SVG height.

The page is rendered inside an <iframe srcdoc> exactly `width` px wide: Edge won't
make a window narrower than ~500 px, but an iframe gives the page a true 390 px
viewport (its media queries and scrollbars included). A srcdoc frame shares its
parent's origin, so the probe can write its result into the host page.

Marked `slow` and `browser`; skipped when Edge isn't installed.
Run: python -m pytest story/tests/test_render.py -q
"""
import html as htmllib
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
PAGE = ROOT / "story" / "index.html"
EDGE_PATHS = [
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
]

pytestmark = [pytest.mark.slow, pytest.mark.browser]

PROBE = """
<script>
window.addEventListener("load", () => setTimeout(() => {
  const html = document.documentElement;
  const scrollbar = window.innerWidth - html.clientWidth;
  // Fit, measured on the page as loaded: plot-area width, text sticking out of the chart,
  // and x-axis tick labels that overlap their neighbour.
  const fit = [...document.querySelectorAll(".js-plotly-plot")].map(g => {
    const box = g.getBoundingClientRect();
    const clipped = [...g.querySelectorAll("svg text")].filter(t => t.textContent.trim()).filter(t => {
      const r = t.getBoundingClientRect();
      return r.width > 0 && (r.left < box.left - 1 || r.right > box.right + 1);
    }).map(t => t.textContent);
    const ticks = [...g.querySelectorAll(".xtick text")].map(t => t.getBoundingClientRect())
      .filter(r => r.width > 0).sort((a, b) => a.left - b.left);
    const overlaps = ticks.slice(1).filter((r, i) => r.left < ticks[i].right).length;
    return {id: g.id, plot: Math.round(g._fullLayout._size.w), clipped, overlaps};
  });
  // A real change of the charts' width (as when a scrollbar appears or the window is
  // resized): narrow the content column itself, so it changes at every viewport width,
  // then fire a real resize event so Plotly's own responsive handler runs.
  const main = document.querySelector("main");
  main.style.maxWidth = (main.clientWidth - 40) + "px";
  window.dispatchEvent(new Event("resize"));
  setTimeout(() => {
    const charts = [...document.querySelectorAll(".js-plotly-plot")].map(g => ({
      id: g.id,
      div: Math.round(g.getBoundingClientRect().height),
      svg: Math.round(g.querySelector(".main-svg").getBoundingClientRect().height),
    }));
    const host = window.parent.document;
    const out = host.createElement("pre");
    out.id = "probe-result";
    out.textContent = JSON.stringify({scrollbar, viewport: window.innerWidth, column: main.clientWidth, charts, fit});
    host.body.appendChild(out);
  }, 800);
}, 300));
</script></body>"""

HOST = """<!DOCTYPE html><html><head><meta charset="utf-8"><style>body{{margin:0}}iframe{{border:0;display:block}}</style></head>
<body><iframe width="{width}" height="1300" srcdoc="{srcdoc}"></iframe></body></html>"""


def edge() -> str:
    for p in EDGE_PATHS:
        if Path(p).exists():
            return p
    found = shutil.which("msedge")
    if not found:
        pytest.skip("Microsoft Edge not found")
    return found


def probe(html: str, width: int, tmp: Path) -> dict:
    """Render html in a `width`-px viewport, trigger a resize, return chart heights."""
    page = tmp / f"probe_{width}.html"
    inner = html.replace("</body>", PROBE, 1)
    page.write_text(HOST.format(width=width, srcdoc=htmllib.escape(inner, quote=True)), encoding="utf-8")
    result = subprocess.run(
        [edge(), "--headless=new", "--disable-gpu", "--no-first-run", f"--user-data-dir={tmp / 'profile'}",
         "--virtual-time-budget=15000", f"--window-size={max(width + 40, 800)},1400", "--dump-dom", page.as_uri()],
        capture_output=True, text=True, encoding="utf-8", timeout=120)
    m = re.search(r'<pre id="probe-result">(.*?)</pre>', result.stdout, flags=re.S)
    assert m, f"probe produced no result at width {width}"
    return json.loads(m.group(1).replace("&quot;", '"'))


def mismatched(r: dict) -> list[dict]:
    return [c for c in r["charts"] if abs(c["div"] - c["svg"]) > 2]


@pytest.fixture(scope="module")
def html():
    if not PAGE.exists():
        pytest.skip("run `python -m story.build` first")
    return PAGE.read_text(encoding="utf-8")


@pytest.mark.parametrize("width", [1920, 1280, 390])
def test_chart_boxes_match_their_svg_after_resize(html, width, tmp_path):
    r = probe(html, width, tmp_path)
    expected = len(re.findall(r'data-fig="chart\d+"', html))
    assert len(r["charts"]) == expected == 13          # hero + 12 in the chapters
    assert r["scrollbar"] > 0, "scrollbars must be visible: that's the condition that triggered the bug"
    assert r["viewport"] == width, f"the page must see a {width}px viewport, got {r['viewport']}"
    assert mismatched(r) == [], f"width {width}: {mismatched(r)}"


@pytest.mark.parametrize("width", [390, 1280])
def test_every_chart_fits_its_card(html, width, tmp_path):
    """At phone width the narrow layouts must leave the plot area usable, no text may run
    off the chart and no x-axis tick labels may overlap (the 390 px bug: bars collapsed to
    zero width under wide left margins, labels and notes were clipped)."""
    r = probe(html, width, tmp_path)
    assert len(r["fit"]) == 13
    for c in r["fit"]:
        assert c["plot"] >= 200, c
        assert c["clipped"] == [], c
        assert c["overlaps"] == 0, c


def test_probe_catches_the_bug_when_the_fix_is_removed(html, tmp_path):
    """Without the fixed heights on the chart <div>s, charts must collapse: proves the test works."""
    broken = re.sub(r'(class="chart") style="height:\d+px"', r"\1", html)
    assert broken != html
    r = probe(broken, 1280, tmp_path)
    assert len(mismatched(r)) == 13
