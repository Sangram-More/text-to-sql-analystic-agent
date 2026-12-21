"""Builds docs/project-walkthrough.pdf from docs/walkthrough.md plus every source file.

Run:  python docs/build_walkthrough.py
"""
from __future__ import annotations

import re
import subprocess
from datetime import date
from pathlib import Path
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    KeepTogether, PageBreak, Paragraph, Preformatted, SimpleDocTemplate, Spacer, Table, TableStyle,
)
from reportlab.platypus.tableofcontents import TableOfContents

ROOT = Path(__file__).resolve().parents[1]
SRC_MD = ROOT / "docs" / "walkthrough.md"
OUT = ROOT / "docs" / "project-walkthrough.pdf"

# ---------------------------------------------------------------- fonts
FONT_DIR = Path("C:/Windows/Fonts")
if (FONT_DIR / "calibri.ttf").exists():
    pdfmetrics.registerFont(TTFont("Body", str(FONT_DIR / "calibri.ttf")))
    pdfmetrics.registerFont(TTFont("Body-Bold", str(FONT_DIR / "calibrib.ttf")))
    pdfmetrics.registerFont(TTFont("Body-Italic", str(FONT_DIR / "calibrii.ttf")))
    pdfmetrics.registerFont(TTFont("Body-BoldItalic", str(FONT_DIR / "calibriz.ttf")))
    pdfmetrics.registerFont(TTFont("Mono", str(FONT_DIR / "consola.ttf")))
    pdfmetrics.registerFont(TTFont("Mono-Bold", str(FONT_DIR / "consolab.ttf")))
    pdfmetrics.registerFontFamily("Body", normal="Body", bold="Body-Bold", italic="Body-Italic", boldItalic="Body-BoldItalic")
    BODY, BOLD, MONO = "Body", "Body-Bold", "Mono"
else:  # non-Windows fallback
    BODY, BOLD, MONO = "Helvetica", "Helvetica-Bold", "Courier"

INK = colors.HexColor("#1f2933")
ACCENT = colors.HexColor("#1d4ed8")
CODE_BG = colors.HexColor("#f3f4f6")

S = {
    "title": ParagraphStyle("title", fontName=BOLD, fontSize=26, leading=31, textColor=INK, spaceAfter=10),
    "subtitle": ParagraphStyle("subtitle", fontName=BODY, fontSize=13, leading=17, textColor=colors.HexColor("#52606d")),
    "h1": ParagraphStyle("h1", keepWithNext=1, fontName=BOLD, fontSize=20, leading=25, textColor=ACCENT, spaceBefore=6, spaceAfter=10),
    "h2": ParagraphStyle("h2", keepWithNext=1, fontName=BOLD, fontSize=14.5, leading=19, textColor=INK, spaceBefore=12, spaceAfter=5),
    "h3": ParagraphStyle("h3", keepWithNext=1, fontName=BOLD, fontSize=12, leading=16, textColor=INK, spaceBefore=9, spaceAfter=3),
    "body": ParagraphStyle("body", fontName=BODY, fontSize=10.5, leading=14.5, textColor=INK, spaceAfter=6, alignment=TA_LEFT),
    "bullet": ParagraphStyle("bullet", fontName=BODY, fontSize=10.5, leading=14.2, textColor=INK, leftIndent=14, bulletIndent=3, spaceAfter=2.5),
    "bullet2": ParagraphStyle("bullet2", fontName=BODY, fontSize=10.5, leading=14.2, textColor=INK, leftIndent=28, bulletIndent=17, spaceAfter=2),
    "code": ParagraphStyle("code", fontName=MONO, fontSize=8.4, leading=10.6, textColor=INK, backColor=CODE_BG,
                           borderPadding=(5, 6, 5, 6), leftIndent=4, rightIndent=4, spaceBefore=4, spaceAfter=9),
    "listing": ParagraphStyle("listing", fontName=MONO, fontSize=6.9, leading=8.4, textColor=INK),
    "file": ParagraphStyle("file", keepWithNext=1, fontName=BOLD, fontSize=11.5, leading=15, textColor=ACCENT, spaceBefore=8, spaceAfter=4),
    "toc1": ParagraphStyle("toc1", fontName=BOLD, fontSize=11, leading=15, leftIndent=0),
    "toc2": ParagraphStyle("toc2", fontName=BODY, fontSize=10, leading=13, leftIndent=14),
}


# ---------------------------------------------------------------- inline markup
def inline(text: str) -> str:
    """Escape XML, then turn **bold** and `code` into ReportLab markup."""
    parts = re.split(r"(`[^`]+`)", text)
    out = []
    for p in parts:
        if p.startswith("`") and p.endswith("`") and len(p) > 1:
            out.append(f'<font face="{MONO}" size="9.3" color="#9a3412">{escape(p[1:-1])}</font>')
        else:
            e = escape(p)
            e = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", e)
            out.append(e)
    return "".join(out)


class Doc(SimpleDocTemplate):
    def handle_documentBegin(self):
        self._last_level = -1
        super().handle_documentBegin()

    def afterFlowable(self, f):
        if isinstance(f, Paragraph) and getattr(f, "_toc_level", None) is not None:
            text = f.getPlainText()
            key = f"h{id(f)}"
            self.canv.bookmarkPage(key)
            level = min(f._toc_level, getattr(self, "_last_level", -1) + 1)
            self._last_level = level
            self.canv.addOutlineEntry(text, key, level=level, closed=level > 0)
            if f._toc_level <= 1:
                self.notify("TOCEntry", (f._toc_level, text, self.page, key))


def heading(text: str, style: str, level: int) -> Paragraph:
    p = Paragraph(inline(text), S[style])
    p._toc_level = level
    return p


def footer(canvas, doc):
    canvas.saveState()
    canvas.setFont(BODY, 8.5)
    canvas.setFillColor(colors.HexColor("#7b8794"))
    canvas.drawString(18 * mm, 10 * mm, "Verified Text-to-SQL Analytics Agent: project walkthrough")
    canvas.drawRightString(A4[0] - 18 * mm, 10 * mm, f"Page {doc.page}")
    canvas.restoreState()


# ---------------------------------------------------------------- markdown -> flowables
def md_to_story(md: str) -> list:
    story: list = []
    lines = md.splitlines()
    i, para = 0, []

    def flush():
        if para:
            story.append(Paragraph(inline(" ".join(para)), S["body"]))
            para.clear()

    first_h1 = True
    while i < len(lines):
        line = lines[i]
        if line.startswith("```"):
            flush()
            block = []
            i += 1
            while i < len(lines) and not lines[i].startswith("```"):
                block.append(lines[i])
                i += 1
            story.append(Preformatted("\n".join(block), S["code"]))
        elif line.startswith("|"):
            flush()
            rows = []
            while i < len(lines) and lines[i].startswith("|"):
                cells = [c.strip() for c in lines[i].strip().strip("|").split("|")]
                if not all(re.fullmatch(r":?-+:?", c) for c in cells):
                    rows.append(cells)
                i += 1
            i -= 1
            th = ParagraphStyle("th", parent=S["body"], fontName=BOLD, fontSize=9.5, leading=12, spaceAfter=0)
            td = ParagraphStyle("td", parent=S["body"], fontSize=9.5, leading=12, spaceAfter=0)
            data = [[Paragraph(inline(c), th if r == 0 else td) for c in row] for r, row in enumerate(rows)]
            t = Table(data, hAlign="LEFT", repeatRows=1)
            t.setStyle(TableStyle([
                ("BACKGROUND", (0, 0), (-1, 0), CODE_BG),
                ("LINEBELOW", (0, 0), (-1, 0), 0.8, INK),
                ("LINEBELOW", (0, 1), (-1, -1), 0.3, colors.HexColor("#cbd2d9")),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
            ]))
            story += [t, Spacer(1, 6)]
        elif line.startswith("# "):
            flush()
            if first_h1:  # document title
                first_h1 = False
                story += [Spacer(1, 40 * mm), Paragraph(inline(line[2:]), S["title"]),
                          Paragraph(f"Every file and every piece of code, explained for a beginner. Generated {date.today():%d %B %Y}.", S["subtitle"]),
                          Spacer(1, 12 * mm)]
            else:
                story += [PageBreak(), heading(line[2:], "h1", 0)]
        elif line.startswith("## "):
            flush()
            story.append(heading(line[3:], "h2", 1))
        elif line.startswith("### "):
            flush()
            story.append(heading(line[4:], "h3", 2))
        elif re.match(r"^\s{2,}\d+\. ", line):
            flush()
            num, rest = line.strip().split(". ", 1)
            story.append(Paragraph(inline(rest), S["bullet2"], bulletText=f"{num}."))
        elif re.match(r"^\s{2,}- ", line):
            flush()
            story.append(Paragraph(inline(line.strip()[2:]), S["bullet2"], bulletText="–"))
        elif line.startswith("- "):
            flush()
            story.append(Paragraph(inline(line[2:]), S["bullet"], bulletText="•"))
        elif re.match(r"^\d+\. ", line):
            flush()
            num, rest = line.split(". ", 1)
            story.append(Paragraph(inline(rest), S["bullet"], bulletText=f"{num}."))
        elif not line.strip():
            flush()
        else:
            if line.startswith("  ") and story and not para:  # continuation of a list item
                para.append(line.strip())
            else:
                para.append(line.strip())
        i += 1
    flush()
    return story


# ---------------------------------------------------------------- source appendix
APPENDIX_ORDER = [
    "pyproject.toml", ".env.example", ".gitignore", "config/", "golden/", "src/t2s/config.py", "src/t2s/db/",
    "src/t2s/guard/", "src/t2s/schema/", "src/t2s/golden/", "src/t2s/llm/", "src/t2s/verify/", "src/t2s/metrics/",
    "src/t2s/agent/", "src/t2s/api/", "src/t2s/mcp_server/", "src/t2s/ui/", "src/t2s/evals_cli.py", "evals/", "tests/",
]
SKIP = {"README.md", "docs/walkthrough.md", "reports/.gitkeep"}
WRAP = 112


def source_files() -> list[str]:
    files = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True, check=True).stdout.split()
    files += [f for f in ("docs/build_walkthrough.py",) if f not in files and (ROOT / f).exists()]
    files = [f for f in files if f not in SKIP and not f.startswith("docs/")]

    def rank(f):
        for n, prefix in enumerate(APPENDIX_ORDER):
            if f == prefix or (prefix.endswith("/") and f.startswith(prefix)):
                return (n, f)
        return (len(APPENDIX_ORDER), f)

    return sorted(files, key=rank)


def listing(path: str) -> list:
    text = (ROOT / path).read_text(encoding="utf-8")
    out_lines = []
    for n, line in enumerate(text.splitlines(), 1):
        line = line.replace("\t", "    ")
        chunks = [line[k:k + WRAP] for k in range(0, max(len(line), 1), WRAP)] or [""]
        out_lines.append(f"{n:>4}  {chunks[0]}")
        out_lines += [f"   ↪  {c}" for c in chunks[1:]]
    flow = []
    if not text.strip():
        out_lines = ["      (empty file: it marks this folder as a Python package)"]
    # Split long files into page-sized blocks so each gets the grey background.
    for k in range(0, len(out_lines), 60):
        t = Table([[Preformatted("\n".join(out_lines[k:k + 60]), S["listing"])]], colWidths=[A4[0] - 36 * mm - 14])
        t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), CODE_BG), ("LEFTPADDING", (0, 0), (-1, -1), 5),
                               ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 4)]))
        flow.append(t)
    return flow


def build():
    md = SRC_MD.read_text(encoding="utf-8")
    story = md_to_story(md)

    # Table of contents right after the title block.
    toc = TableOfContents()
    toc.levelStyles = [S["toc1"], S["toc2"]]
    title_end = next(i for i, f in enumerate(story) if isinstance(f, Spacer) and i > 2) + 1
    story[title_end:title_end] = [Paragraph("Contents", S["h2"]), toc]

    story += [PageBreak(), heading("Appendix. Full source code", "h1", 0),
              Paragraph("Every file in the project, in the order Part 3 explains them. Line numbers match the files on disk; "
                        "a line marked ↪ continues the line above it.", S["body"])]
    for f in source_files():
        story.append(KeepTogether([heading(f, "file", 1), *listing(f)[:1]]))
        story += listing(f)[1:]
        story.append(Spacer(1, 4))

    doc = Doc(str(OUT), pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm, topMargin=16 * mm, bottomMargin=18 * mm,
              title="Verified Text-to-SQL Analytics Agent: Project Walkthrough", author="Claude")
    doc.multiBuild(story, onFirstPage=footer, onLaterPages=footer)
    print(f"Wrote {OUT}")


if __name__ == "__main__":
    build()
