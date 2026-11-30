"""Print the management memo to PDF (synthetic data).

    python -m story.memo_pdf      # -> story/management_memo.pdf, next to the memo

The memo (story/management_memo.md, written by story.build) is converted to HTML with
the markdown package and printed with Microsoft Edge in headless mode. It isn't part of
`python -m pipeline`: Edge is optional, and every print changes the PDF's bytes. Run it
again after the memo changes.
"""
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

import markdown

ROOT = Path(__file__).resolve().parent.parent
MEMO = ROOT / "story" / "management_memo.md"
OUT = ROOT / "story" / "management_memo.pdf"
EDGE_PATHS = [r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
              r"C:\Program Files\Microsoft\Edge\Application\msedge.exe"]

# A4, 15 mm margins, slightly tight spacing (so the memo fits one page at 10.5 pt), the story page's fonts and colours (light theme)
CSS = """
@page{size:A4;margin:15mm}
body{font:10.5pt/1.45 "Segoe UI",system-ui,sans-serif;color:#0b0b0b;margin:0}
h1{font-size:18pt;line-height:1.2;margin:0 0 8pt}
h2{font-size:13pt;margin:10pt 0 3pt;padding-top:5pt;border-top:1px solid #e1e0d9}
p,li{text-wrap:pretty}p{margin:0 0 5pt}ul,ol{margin:0 0 5pt;padding-left:18pt}li{margin:0 0 3pt}
blockquote{margin:0 0 7pt;padding:5pt 9pt;background:#0b0b0b;color:#fcfcfb;border-radius:4pt}
blockquote p{margin:0}code{font-family:Consolas,monospace;font-size:9.5pt}
"""


def edge() -> str:
    for p in EDGE_PATHS:
        if Path(p).exists():
            return p
    found = shutil.which("msedge")
    if not found:
        raise SystemExit("Microsoft Edge not found: it's needed to print the PDF")
    return found


def memo_html() -> str:
    body = markdown.markdown(MEMO.read_text(encoding="utf-8"))
    return (f'<!DOCTYPE html><html lang="en-GB"><head><meta charset="utf-8">'
            f"<title>Memo: where should the next BeeEuro go? (synthetic data)</title>"
            f"<style>{CSS}</style></head><body>{body}</body></html>")


def main() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        page = Path(tmp) / "memo.html"
        page.write_text(memo_html(), encoding="utf-8")
        subprocess.run([edge(), "--headless=new", "--disable-gpu", "--no-first-run", f"--user-data-dir={Path(tmp) / 'profile'}",
                        "--no-pdf-header-footer", f"--print-to-pdf={OUT}", page.as_uri()],
                       check=True, capture_output=True, timeout=120)
    pages = page_count(OUT)
    print(f"Wrote {OUT} ({OUT.stat().st_size / 1024:.0f} KB, {pages} page{'s' if pages != 1 else ''})")
    if pages > 1:
        print(f"WARNING: the memo should fit on one page but runs to {pages}. Shorten it in story/build.py (memo()).")


def page_count(pdf: Path) -> int:
    """Pages in a PDF: one '/Type /Page' object per page ('/Type /Pages' is the page tree)."""
    return len(re.findall(rb"/Type\s*/Page(?!s)", pdf.read_bytes()))


if __name__ == "__main__":
    main()
