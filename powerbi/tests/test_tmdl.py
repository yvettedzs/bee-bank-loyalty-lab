"""Tests for powerbi/measures.tmdl, generated from measures.dax (synthetic data).

Run from the repo root:  python -m pytest powerbi/tests -q
"""
import re
from pathlib import Path

import pytest

from powerbi import tmdl

ROOT = Path(__file__).resolve().parents[2]
TMDL_TEXT = (ROOT / "powerbi" / "measures.tmdl").read_text(encoding="utf-8")
MEASURES = tmdl.parse_dax((ROOT / "powerbi" / "measures.dax").read_text(encoding="utf-8"))
B = "\t" * tmdl.BASE_INDENT                     # measure line = column level in TMDL view's script


def blocks(text: str) -> list[dict]:
    """Parse measures.tmdl back into name, expression and properties."""
    out, cur, in_code = [], None, False
    for line in text.splitlines():
        if line.startswith(f"{B}measure '"):
            cur = {"name": re.match(rf"{B}measure '([^']+)' = ```$", line).group(1), "code": [], "props": {}}
            out.append(cur)
            in_code = True
        elif in_code and line == f"{B}\t\t```":
            in_code = False
        elif in_code:
            cur["code"].append(line)
        elif line.startswith(f"{B}\t") and ": " in line:
            key, value = line.strip().split(": ", 1)
            cur["props"][key] = value
        else:
            assert line == "", f"unexpected line outside a measure block: {line!r}"
    assert not in_code, "a ``` fence is not closed"
    return out


def norm(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip()


def test_file_is_current():
    tmdl_text, names_text = tmdl.generate()
    assert TMDL_TEXT == tmdl_text, "measures.tmdl is out of date: run `python -m powerbi.tmdl`"
    assert (ROOT / "powerbi" / "tmdl_names.md").read_text(encoding="utf-8") == names_text


def test_only_measure_blocks_no_header():
    first = TMDL_TEXT.splitlines()[0]
    assert first.startswith(f"{B}measure '"), first          # paste the whole file
    assert "createOrReplace" not in TMDL_TEXT and "table " not in TMDL_TEXT.split("```")[0]


def test_every_dax_measure_is_in_the_tmdl_with_the_same_expression():
    parsed = blocks(TMDL_TEXT)
    assert [b["name"] for b in parsed] == [n for n, _ in MEASURES]
    assert len(parsed) == 65
    for b, (name, expr) in zip(parsed, MEASURES):
        code = "\n".join(l[len(B) + 2:] if l else "" for l in b["code"])
        assert norm(code) == norm(expr), name


def test_tabs_only_and_fenced_expressions_at_the_right_level():
    for line in TMDL_TEXT.splitlines():
        if not line:
            continue
        indent = line[: len(line) - len(line.lstrip("\t"))]
        assert " " not in indent, f"space in indentation: {line!r}"
        assert len(indent) >= len(B), line
    for b in blocks(TMDL_TEXT):
        assert all(l.startswith(f"{B}\t\t") or l == "" for l in b["code"]), b["name"]


def test_display_folders_and_format_strings():
    allowed_folders = {"Labels and windows", "North Star", "Cost", "Guardrails", "Liability", "Input KPIs", "Profit"}
    for b in blocks(TMDL_TEXT):
        assert b["props"]["displayFolder"] in allowed_folders, b["name"]
        if b["name"] in tmdl.NO_FORMAT:                       # TRUE/FALSE and text measures
            assert "formatString" not in b["props"], b["name"]
        else:
            assert b["props"].get("formatString"), b["name"]


def test_measure_references_resolve():
    names = {n for n, _ in MEASURES}
    for name, expr in MEASURES:
        code = "\n".join(l.split("//")[0] for l in expr.splitlines())
        # [Measure] references that are not table[column]
        for ref in re.findall(r"(?<![\w'\]])\[([^\]]+)\]", code):
            assert ref in names, f"{name}: unknown measure [{ref}]"


def test_renamed_selected_measures_and_what_if_names():
    names = {n for n, _ in MEASURES}
    assert {"Selected value per savings account", "Selected partner-funded share"} <= names
    # no measure may share its name with a what-if table or column
    assert not names & set(tmdl.WHAT_IF)
    readme = (ROOT / "powerbi" / "README.md").read_text(encoding="utf-8")
    for p in tmdl.WHAT_IF:
        assert f"**{p}**" in readme                           # the exact parameter names in section 4
        assert f"'{p}'[{p}]" in TMDL_TEXT


def test_table_and_column_names_match_the_export():
    data_dir = ROOT / "powerbi" / "data"
    if not data_dir.exists():
        pytest.skip("run `python -m powerbi.export` first")
    cols = {p.stem: set(p.open(encoding="utf-8").readline().strip().split(",")) for p in data_dir.glob("*.csv")}
    tmdl.generate(cols)                                        # raises if any table or column is missing
    names_md = (ROOT / "powerbi" / "tmdl_names.md").read_text(encoding="utf-8")
    for table in tmdl.column_refs(MEASURES):
        assert f"`{table}`" in names_md
