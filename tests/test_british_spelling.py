"""All prose in the project uses British English (see CLAUDE.md, Ground rules).

Scans the prose files, Python/SQL comments and docstrings, the generated story page and
memo, and the human-readable text written into exported tables and measures, for common
American forms. Flags -ize / -yze / -ization (never -ise, the British form we want).
Code identifiers, CSS/HTML and library properties, Power BI UI labels and quoted external
names are exempt (code spans are skipped, the rest is on the allowlist below).

Run from the repo root:  python -m pytest tests -q
"""
import ast
import io
import json
import re
import tokenize
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]

# --- The checker ------------------------------------------------------------------------------

AMERICAN = re.compile(
    r"\b(?:"
    r"\w+iz(?:e|es|ed|ing|er|ers)"        # randomize, organize, ... (size family allowed below)
    r"|\w+yz(?:e|es|ed|ing|er|ers)"       # analyze, paralyze
    r"|\w+izations?"                      # organization
    r"|behaviors?|behavioral"
    r"|colors?|colored|coloring"
    r"|centers?|centered"
    r"|modeled|modeling|modeler"
    r"|labeled|labeling"
    r"|favors?|favored|favorite|favorable"
    r"|toward"                            # "towards" is the British form
    r"|programs?"                         # "programme", unless software (allowlisted below)
    r")\b", re.IGNORECASE)

# Not American: size and its family (no -ise form), and words that only end in -ize by accident
NOT_AMERICAN = re.compile(r"^(?:(?:re|down|up|over|under|mid|bite)?siz\w*|prizes?|seiz\w*|capsiz\w*)$", re.IGNORECASE)

# Exempt phrases: quoted external names, Power BI UI labels, and "program" for software
ALLOWED_PHRASES = [
    "Best Customer Loyalty Program",                     # an external award name
    "Program Files",                                     # a Windows folder
    "Modeling → New parameter", "Modeling > New parameter", '"Modeling"',   # Power BI ribbon tab
    "Customize current theme",                           # Power BI menu item
    '"Color"',                                           # Power BI format-pane label
]
SOFTWARE_PROGRAM = re.compile(r"\b(?:computer|software|python|command-line|cli)\s+programs?\b|\bprograms?\s+(?:code|files)\b",
                              re.IGNORECASE)


def american_words(text: str) -> list[str]:
    for phrase in ALLOWED_PHRASES:
        text = text.replace(phrase, " ")
    text = SOFTWARE_PROGRAM.sub(" ", text)
    return [m.group(0) for m in AMERICAN.finditer(text) if not NOT_AMERICAN.match(m.group(0))]


def test_checker_flags_american_and_passes_british():
    for good in ["randomised", "organise", "organisation", "analyse", "behaviour", "towards", "colour",
                 "centre", "modelled", "labelled", "favour", "programme", "size", "resize", "sized",
                 "Program Files", "a computer program", "Best Customer Loyalty Program", "Customize current theme",
                 'the "Modeling" tab', "Modeling → New parameter"]:
        assert american_words(good) == [], good
    for bad in ["randomized", "organize", "organization", "analyze", "behavior", "toward", "color",
                "center", "modeled", "labeled", "favor", "program", "normalized", "realized"]:
        assert american_words(bad) == [bad], bad
    assert american_words("the loyalty program and a computer program") == ["program"]   # programme, not software
    assert american_words("randomised, organise; randomized") == ["randomized"]


# --- What gets scanned ------------------------------------------------------------------------------

PROSE = ["CLAUDE.md", "README.md", "analysis/README.md", "data_gen/README.md", "powerbi/README.md",
         "powerbi/report_spec.md", "powerbi/tmdl_names.md", "analysis/results/truth_gaps.md",
         "story/management_memo.md"] + sorted(p.relative_to(ROOT).as_posix() for p in (ROOT / "docs").glob("*.md"))
CODE_DIRS = ["analysis", "data_gen", "sql", "story", "powerbi", "tests"]
THIS_FILE = Path(__file__).resolve()


def markdown_prose(text: str) -> str:
    text = re.sub(r"```.*?```", " ", text, flags=re.S)       # code blocks
    return re.sub(r"`[^`\n]*`", " ", text)                  # inline code


def python_comments_and_docstrings(path: Path) -> str:
    src = path.read_text(encoding="utf-8")
    out = [t.string for t in tokenize.generate_tokens(io.StringIO(src).readline) if t.type == tokenize.COMMENT]
    for node in ast.walk(ast.parse(src)):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            out.append(ast.get_docstring(node) or "")
    return markdown_prose("\n".join(out))


def sql_comments(path: Path) -> str:
    return "\n".join(re.findall(r"--(.*)", path.read_text(encoding="utf-8")))


def page_text(html: str) -> str:
    """Visible text, tooltips and alt text, and the text inside the chart specs."""
    specs = re.findall(r'<script type="application/json" data-fig="chart\d+">(.*?)</script>', html, flags=re.S)
    attrs = re.findall(r'(?:title|aria-label)="([^"]*)"', html)
    body = re.sub(r"<(script|style)\b.*?</\1>", " ", html, flags=re.S)
    body = re.sub(r"<code>.*?</code>", " ", body, flags=re.S)
    body = re.sub(r"<[^>]+>", " ", body)

    def strings(o, key=""):
        if isinstance(o, dict):
            return [s for k, v in o.items() for s in strings(v, k)]
        if isinstance(o, list):
            return [s for v in o for s in strings(v, key)]
        return [o] if isinstance(o, str) and key in {"text", "hovertemplate", "name"} else []

    chart_text = [s for spec in specs for s in strings(json.loads(spec))]
    return "\n".join([body, *attrs, *chart_text])


def table_text(path: Path) -> str:
    df = pd.read_csv(path, dtype=str, keep_default_na=False)      # every column as text
    return "\n".join(df.stack().unique())


def json_values(o) -> list[str]:
    if isinstance(o, dict):
        return [s for v in o.values() for s in json_values(v)]           # values only, never keys
    if isinstance(o, list):
        return [s for v in o for s in json_values(v)]
    return [o] if isinstance(o, str) else []


def sources() -> dict[str, str]:
    out = {name: markdown_prose((ROOT / name).read_text(encoding="utf-8")) for name in PROSE if (ROOT / name).exists()}
    for d in CODE_DIRS:
        for p in (ROOT / d).rglob("*.py"):
            if p.resolve() != THIS_FILE:
                out[p.relative_to(ROOT).as_posix()] = python_comments_and_docstrings(p)
        for p in (ROOT / d).rglob("*.sql"):
            out[p.relative_to(ROOT).as_posix()] = sql_comments(p)
    out["pipeline.py"] = python_comments_and_docstrings(ROOT / "pipeline.py")
    page = ROOT / "story" / "index.html"
    if page.exists():
        out["story/index.html"] = page_text(page.read_text(encoding="utf-8"))
    # Human-readable text in exported tables, results and measures
    for p in sorted((ROOT / "analysis" / "results").glob("*.csv")):
        out[p.relative_to(ROOT).as_posix()] = table_text(p)
    for name in ["analysis/results/results.json", "data_gen/ground_truth.json", "story/facts.json"]:
        if (ROOT / name).exists():
            out[name] = "\n".join(json_values(json.loads((ROOT / name).read_text(encoding="utf-8"))))
    dax = (ROOT / "powerbi" / "measures.dax").read_text(encoding="utf-8")
    out["powerbi/measures.dax"] = "\n".join(re.findall(r'"([^"]*)"', dax) + re.findall(r"//(.*)", dax))
    for p in sorted((ROOT / "powerbi" / "data").glob("*.csv")):        # git-ignored: only after powerbi.export
        if p.stem in {"about_this_dataset", "column_labels"} or p.stem.startswith("profit_"):
            out[p.relative_to(ROOT).as_posix()] = table_text(p)
    return out


SOURCES = sources()


def test_scans_every_kind_of_source():
    for expected in ["CLAUDE.md", "docs/kpi_dictionary.md", "story/build.py", "analysis/profit.py",
                     "powerbi/measures.dax", "analysis/results/results.json", "analysis/results/profit_campaign.csv"]:
        assert expected in SOURCES, expected


@pytest.mark.parametrize("name", sorted(SOURCES))
def test_prose_uses_british_spelling(name):
    found = american_words(SOURCES[name])
    assert found == [], f"{name}: American spellings {sorted(set(found))}"
