from __future__ import annotations

from pathlib import Path
import re

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.platypus import (
    Flowable,
    ListFlowable,
    ListItem,
    PageBreak,
    Paragraph,
    Preformatted,
    SimpleDocTemplate,
    Spacer,
)


ROOT = Path(__file__).resolve().parent
SOURCE = ROOT / "home_manager_full_setup_manual.md"
OUTPUT = ROOT / "home_manager_full_setup_manual.pdf"


class SetupFlowDiagram(Flowable):
    """Compact setup flow diagram drawn directly into the PDF."""

    def __init__(self, width: float, height: float = 410):
        super().__init__()
        self.width = width
        self.height = height

    def draw(self) -> None:
        c = self.canv
        box_w = 150
        box_h = 42
        gap_y = 58
        left_x = 18
        mid_x = self.width / 2 - box_w / 2
        right_x = self.width - box_w - 18
        y0 = self.height - 54

        boxes = [
            ("MariaDB", left_x, y0),
            ("HA Integration", mid_x, y0),
            ("Test HA Actions", right_x, y0),
            ("AppDaemon", left_x, y0 - gap_y),
            ("OpenAI LLM", mid_x, y0 - gap_y),
            ("Bubble Card", right_x, y0 - gap_y),
            ("Cloudflare Tunnel", left_x, y0 - gap_y * 2),
            ("Alexa Skill", mid_x, y0 - gap_y * 2),
            ("Echo / Alexa App", right_x, y0 - gap_y * 2),
            ("Daily Checks", mid_x, y0 - gap_y * 3),
        ]

        c.setStrokeColor(colors.HexColor("#2F5597"))
        c.setFillColor(colors.HexColor("#EAF2FF"))
        c.setLineWidth(1)
        c.setFont("Helvetica-Bold", 9)

        for label, x, y in boxes:
            c.roundRect(x, y, box_w, box_h, 7, stroke=1, fill=1)
            c.setFillColor(colors.HexColor("#1F2937"))
            c.drawCentredString(x + box_w / 2, y + 17, label)
            c.setFillColor(colors.HexColor("#EAF2FF"))

        def arrow(x1: float, y1: float, x2: float, y2: float) -> None:
            c.setStrokeColor(colors.HexColor("#6B7280"))
            c.line(x1, y1, x2, y2)
            c.line(x2, y2, x2 - 5, y2 + 3)
            c.line(x2, y2, x2 - 5, y2 - 3)

        arrow(left_x + box_w, y0 + 21, mid_x, y0 + 21)
        arrow(mid_x + box_w, y0 + 21, right_x, y0 + 21)
        arrow(left_x + box_w / 2, y0 - 8, left_x + box_w / 2, y0 - gap_y + box_h + 4)
        arrow(mid_x + box_w / 2, y0 - 8, mid_x + box_w / 2, y0 - gap_y + box_h + 4)
        arrow(right_x + box_w / 2, y0 - 8, right_x + box_w / 2, y0 - gap_y + box_h + 4)
        arrow(left_x + box_w, y0 - gap_y * 2 + 21, mid_x, y0 - gap_y * 2 + 21)
        arrow(mid_x + box_w, y0 - gap_y * 2 + 21, right_x, y0 - gap_y * 2 + 21)
        arrow(mid_x + box_w / 2, y0 - gap_y * 2 - 8, mid_x + box_w / 2, y0 - gap_y * 3 + box_h + 4)

        c.setFont("Helvetica", 8)
        c.setFillColor(colors.HexColor("#374151"))
        c.drawString(18, 28, "Follow the manual from left to right, top to bottom. Test after each major block.")


def make_styles():
    base = getSampleStyleSheet()
    return {
        "title": ParagraphStyle(
            "ManualTitle",
            parent=base["Title"],
            fontName="Helvetica-Bold",
            fontSize=24,
            leading=29,
            alignment=TA_CENTER,
            textColor=colors.HexColor("#17365D"),
            spaceAfter=12,
        ),
        "subtitle": ParagraphStyle(
            "Subtitle",
            parent=base["Normal"],
            fontSize=11,
            leading=15,
            alignment=TA_CENTER,
            textColor=colors.HexColor("#4B5563"),
            spaceAfter=22,
        ),
        "h1": ParagraphStyle(
            "Heading1Manual",
            parent=base["Heading1"],
            fontName="Helvetica-Bold",
            fontSize=15,
            leading=19,
            textColor=colors.HexColor("#17365D"),
            spaceBefore=12,
            spaceAfter=6,
        ),
        "h2": ParagraphStyle(
            "Heading2Manual",
            parent=base["Heading2"],
            fontName="Helvetica-Bold",
            fontSize=12,
            leading=15,
            textColor=colors.HexColor("#2F5597"),
            spaceBefore=8,
            spaceAfter=4,
        ),
        "body": ParagraphStyle(
            "BodyManual",
            parent=base["BodyText"],
            fontName="Helvetica",
            fontSize=9.5,
            leading=13,
            spaceAfter=5,
            alignment=TA_LEFT,
        ),
        "bullet": ParagraphStyle(
            "BulletManual",
            parent=base["BodyText"],
            fontName="Helvetica",
            fontSize=9.2,
            leading=12.5,
            leftIndent=14,
            firstLineIndent=-8,
            spaceAfter=3,
        ),
        "code": ParagraphStyle(
            "CodeManual",
            parent=base["Code"],
            fontName="Courier",
            fontSize=7.2,
            leading=9,
            textColor=colors.HexColor("#111827"),
            backColor=colors.HexColor("#F3F4F6"),
            borderColor=colors.HexColor("#D1D5DB"),
            borderWidth=0.3,
            borderPadding=5,
            spaceBefore=4,
            spaceAfter=7,
        ),
    }


def esc(text: str) -> str:
    return (
        text.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
    )


def on_page(canvas, doc):
    canvas.saveState()
    canvas.setFont("Helvetica", 8)
    canvas.setFillColor(colors.HexColor("#6B7280"))
    canvas.drawString(inch, 0.5 * inch, "Home Manager Agent Complete Setup Manual")
    canvas.drawRightString(letter[0] - inch, 0.5 * inch, f"Page {doc.page}")
    canvas.restoreState()


def build_story() -> list:
    styles = make_styles()
    story: list = [
        Paragraph("Home Manager Agent Complete Setup Manual", styles["title"]),
        Paragraph("Home Assistant + MariaDB + AppDaemon + OpenAI + Cloudflare + Alexa", styles["subtitle"]),
        SetupFlowDiagram(6.4 * inch),
        PageBreak(),
    ]

    in_code = False
    code_lines: list[str] = []
    in_mermaid = False
    bullet_buffer: list[str] = []

    def flush_bullets():
        nonlocal bullet_buffer
        if not bullet_buffer:
            return
        items = [
            ListItem(Paragraph(esc(item), styles["body"]), leftIndent=12)
            for item in bullet_buffer
        ]
        story.append(ListFlowable(items, bulletType="bullet", leftIndent=16, bulletFontSize=7))
        story.append(Spacer(1, 3))
        bullet_buffer = []

    def flush_code():
        nonlocal code_lines, in_mermaid
        if not code_lines:
            return
        text = "\n".join(code_lines).rstrip()
        if in_mermaid:
            story.append(Paragraph("Mermaid flow diagram source:", styles["body"]))
        story.append(Preformatted(text, styles["code"], maxLineLength=92))
        code_lines = []
        in_mermaid = False

    for raw_line in SOURCE.read_text(encoding="utf-8").splitlines():
        line = raw_line.rstrip()
        if line.startswith("```"):
            if in_code:
                flush_code()
                in_code = False
            else:
                flush_bullets()
                in_code = True
                in_mermaid = line.strip() == "```mermaid"
            continue
        if in_code:
            code_lines.append(raw_line)
            continue

        if not line.strip():
            flush_bullets()
            story.append(Spacer(1, 4))
            continue

        if line.startswith("# "):
            continue
        if line.startswith("## "):
            flush_bullets()
            story.append(Paragraph(esc(line[3:]), styles["h1"]))
            continue
        if line.startswith("### "):
            flush_bullets()
            story.append(Paragraph(esc(line[4:]), styles["h2"]))
            continue
        if re.match(r"^- ", line):
            bullet_buffer.append(line[2:])
            continue

        flush_bullets()
        story.append(Paragraph(esc(line), styles["body"]))

    flush_bullets()
    if in_code:
        flush_code()
    return story


def main() -> None:
    doc = SimpleDocTemplate(
        str(OUTPUT),
        pagesize=letter,
        rightMargin=0.7 * inch,
        leftMargin=0.7 * inch,
        topMargin=0.7 * inch,
        bottomMargin=0.75 * inch,
        title="Home Manager Agent Complete Setup Manual",
        author="Home Manager Agent",
    )
    doc.build(build_story(), onFirstPage=on_page, onLaterPages=on_page)
    print(OUTPUT)


if __name__ == "__main__":
    main()
