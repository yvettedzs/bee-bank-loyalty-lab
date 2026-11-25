"""DAX syntax checks for powerbi/measures.dax (synthetic data).

This would have caught the bug that broke 5 measures in TMDL view: a comma that
ended up inside a `// comment`, leaving two CALCULATE filter arguments with no
separator ("Unexpected expression USERELATIONSHIP").
"""
from pathlib import Path

import pytest

from powerbi import dax_lint, tmdl

ROOT = Path(__file__).resolve().parents[2]
MEASURES = tmdl.parse_dax((ROOT / "powerbi" / "measures.dax").read_text(encoding="utf-8"))


def test_every_measure_passes_the_syntax_check():
    assert dax_lint.check_measures(MEASURES) == {}


@pytest.mark.parametrize("name,expr", MEASURES, ids=[n for n, _ in MEASURES])
def test_balanced_brackets(name, expr):
    code = dax_lint.strip_comments(expr)
    assert code.count("(") == code.count(")"), name
    assert code.count("{") == code.count("}"), name


# --- The exact regression, and a comma before every CALCULATE filter argument ----------

BROKEN = """IF ( [In analysis window],
    CALCULATE (
        SUM ( fct_beeeuro_ledger[amount_be] ),
        fct_beeeuro_ledger[is_earn] = TRUE (),
        KEEPFILTERS ( dim_date[date] <= DATE ( 2025, 12, 31 ) )   // = [Data end],
        USERELATIONSHIP ( fct_beeeuro_ledger[credited_date_key], dim_date[date_key] )
    ) + 0 )"""


def test_comma_hidden_in_a_comment_is_caught():
    found = dax_lint.problems(BROKEN)
    assert found == ["missing comma or operator between ')' and 'USERELATIONSHIP'"]
    fixed = BROKEN.replace(") )   // = [Data end],", ") ),   // = [Data end]")
    assert dax_lint.problems(fixed) == []


def _calculate_args(code: str) -> list[list[str]]:
    """Top-level arguments of every CALCULATE ( ... ) call, as token lists."""
    toks = [t for _, t in dax_lint.tokens(code)]
    calls = []
    for i, t in enumerate(toks):
        if t.upper() == "CALCULATE" and i + 1 < len(toks) and toks[i + 1] == "(":
            depth, args, cur = 0, [], []
            for tok in toks[i + 1:]:
                if tok in "({":
                    depth += 1
                    if depth == 1:
                        continue
                elif tok in ")}":
                    depth -= 1
                    if depth == 0:
                        args.append(cur)
                        break
                if depth == 1 and tok == ",":
                    args.append(cur)
                    cur = []
                else:
                    cur.append(tok)
            calls.append(args)
    return calls


@pytest.mark.parametrize("name,expr", MEASURES, ids=[n for n, _ in MEASURES])
def test_every_calculate_filter_argument_is_separated_by_a_comma(name, expr):
    """Each CALCULATE argument after the expression must start a new filter or modifier,
    so a second top-level function call inside one argument means a comma is missing."""
    for args in _calculate_args(dax_lint.strip_comments(expr)):
        assert len(args) >= 1 and all(args), f"{name}: empty CALCULATE argument"
        for arg in args[1:]:
            depth, calls_at_top = 0, 0
            for prev, tok in zip([None] + arg, arg):
                if tok == "(":
                    if depth == 0 and prev is not None and prev[:1].isalpha():
                        calls_at_top += 1
                    depth += 1
                elif tok == ")":
                    depth -= 1
            assert calls_at_top <= 1, f"{name}: two filters in one CALCULATE argument: {' '.join(arg)}"


# --- No false alarms on valid DAX ------------------------------------------------------------

@pytest.mark.parametrize("expr", [
    "VAR x = SUM ( t[a] )\nRETURN x",
    "VAR a = 1\nVAR b = ( a + 1 )\nRETURN IF ( a > 0, b )",
    "CALCULATE ( SUM ( t[a] ), t[b] IN { \"x\", \"y\" } )",
    "SELECTEDVALUE ( 'My table'[My column], 100 )",
    "- CALCULATE ( SUM ( t[a] ), t[b] = \"c\" ) + 0",
    "NOT ISBLANK ( t[a] ) && t[a] <= 120",
    "[Measure one] * ( 1 - [Measure two] )   // a comment, with a comma",
])
def test_valid_dax_passes(expr):
    assert dax_lint.problems(expr) == []


@pytest.mark.parametrize("expr,problem", [
    ("SUM ( t[a] ) SUM ( t[b] )", "missing comma"),
    ("DIVIDE ( [a] [b] )", "missing comma"),
    ("CALCULATE ( SUM ( t[a] ), , t[b] = 1 )", "empty argument"),
    ("SUM ( t[a] ", "unclosed"),
    ("SUM ( t[a] ) )", "unbalanced"),
])
def test_broken_dax_is_caught(expr, problem):
    assert any(problem in p for p in dax_lint.problems(expr)), dax_lint.problems(expr)
