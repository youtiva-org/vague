"""generate_pdf service — render a styled PDF with reportlab.

Args (LLM-facing):
  title:    str (required)              — document title (also used to derive filename)
  content:  str (required)              — body text. Markdown-lite supported:
                                          - lines starting with `# `, `## `, `### ` become headings
                                          - lines starting with `- ` or `* ` become bullets
                                          - blank lines separate paragraphs
  filename: str (optional)              — override filename (no extension needed)
  author:   str (optional)              — set in PDF metadata
"""
from __future__ import annotations

import logging
import os
import uuid
from typing import Any, Dict, List

from app.config.settings import settings
from app.core.files import safe_output_filename, slugify
from app.core.store import put_file
from app.services.types import ServiceContext, ServiceResult

logger = logging.getLogger(__name__)

GENERATED_SUBDIR = "generated"


def _generated_dir() -> str:
    base = settings.UPLOAD_FOLDER_PATH or "./uploads"
    path = os.path.join(base, GENERATED_SUBDIR)
    os.makedirs(path, exist_ok=True)
    return path


def _build_pdf(filepath: str, title: str, content: str, author: str = "") -> int:
    from reportlab.lib.enums import TA_LEFT
    from reportlab.lib.pagesizes import LETTER
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.lib.units import inch
    from reportlab.platypus import (
        ListFlowable,
        ListItem,
        PageBreak,
        Paragraph,
        SimpleDocTemplate,
        Spacer,
    )

    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        "TitleX",
        parent=styles["Title"],
        fontSize=22,
        leading=28,
        spaceAfter=14,
    )
    h1 = ParagraphStyle("H1", parent=styles["Heading1"], fontSize=16, leading=20, spaceBefore=12, spaceAfter=6)
    h2 = ParagraphStyle("H2", parent=styles["Heading2"], fontSize=13, leading=17, spaceBefore=10, spaceAfter=4)
    h3 = ParagraphStyle("H3", parent=styles["Heading3"], fontSize=11, leading=14, spaceBefore=8, spaceAfter=3)
    body = ParagraphStyle("Body", parent=styles["BodyText"], fontSize=11, leading=15, alignment=TA_LEFT)
    bullet = ParagraphStyle("Bullet", parent=body, leftIndent=14)

    doc = SimpleDocTemplate(
        filepath,
        pagesize=LETTER,
        leftMargin=0.9 * inch,
        rightMargin=0.9 * inch,
        topMargin=0.9 * inch,
        bottomMargin=0.9 * inch,
        title=title or "Document",
        author=author or "vague",
    )

    flow: List[Any] = []
    flow.append(Paragraph(_escape(title or "Document"), title_style))

    paragraph_buf: List[str] = []
    bullet_buf: List[str] = []

    def flush_paragraph():
        if paragraph_buf:
            text = " ".join(paragraph_buf).strip()
            if text:
                flow.append(Paragraph(_escape(text), body))
                flow.append(Spacer(1, 6))
            paragraph_buf.clear()

    def flush_bullets():
        if bullet_buf:
            items = [ListItem(Paragraph(_escape(b), bullet), leftIndent=10) for b in bullet_buf]
            flow.append(ListFlowable(items, bulletType="bullet", start="•"))
            flow.append(Spacer(1, 6))
            bullet_buf.clear()

    for raw_line in (content or "").splitlines():
        line = raw_line.rstrip()
        if not line.strip():
            flush_paragraph()
            flush_bullets()
            continue
        stripped = line.lstrip()
        if stripped.startswith("### "):
            flush_paragraph(); flush_bullets()
            flow.append(Paragraph(_escape(stripped[4:].strip()), h3))
        elif stripped.startswith("## "):
            flush_paragraph(); flush_bullets()
            flow.append(Paragraph(_escape(stripped[3:].strip()), h2))
        elif stripped.startswith("# "):
            flush_paragraph(); flush_bullets()
            flow.append(Paragraph(_escape(stripped[2:].strip()), h1))
        elif stripped.startswith(("- ", "* ")):
            flush_paragraph()
            bullet_buf.append(stripped[2:].strip())
        else:
            flush_bullets()
            paragraph_buf.append(stripped)

    flush_paragraph()
    flush_bullets()

    if not flow or len(flow) == 1:
        flow.append(Paragraph("(empty document)", body))

    doc.build(flow)
    return os.path.getsize(filepath)


def _escape(text: str) -> str:
    """ReportLab Paragraph parses a tiny HTML; escape the dangerous chars."""
    return (
        (text or "")
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
    )


async def run(ctx: ServiceContext, args: Dict[str, Any]) -> ServiceResult:
    title = (args.get("title") or "").strip()
    content = args.get("content") or ""
    if not title and not content:
        return ServiceResult(success=False, error="title and/or content required")
    if not title:
        title = "Document"

    explicit = (args.get("filename") or "").strip()
    if explicit:
        slug = slugify(explicit) or "document"
        fname = f"{slug}.pdf"
    else:
        fname = safe_output_filename(title, ".pdf", fallback_prefix="document")

    fpath = os.path.join(_generated_dir(), fname)
    try:
        size_bytes = _build_pdf(
            fpath,
            title=title,
            content=content,
            author=args.get("author") or "",
        )
    except Exception as e:
        logger.exception("PDF render failed")
        return ServiceResult(success=False, error=f"PDF render failed: {e}")

    download_url = f"/generated/{fname}"
    file_id = "o_" + uuid.uuid4().hex[:10]
    put_file(
        file_id,
        {
            "file_id": file_id,
            "filename": fname,
            "kind": "output",
            "subkind": "pdf",
            "size_bytes": size_bytes,
            "indexed": False,
            "text": content[:4000],
            "df": None,
            "rows": None,
            "columns": None,
            "text_length": len(content or ""),
            "download_url": download_url,
            "title": title,
        },
    )

    return ServiceResult(
        success=True,
        content=(
            f"A PDF titled {title!r} was generated as {fname} ({size_bytes} bytes). "
            f"It is downloadable at {download_url}. The file is now in the workspace as file_id={file_id}."
        ),
        metadata={
            "file_id": file_id,
            "filename": fname,
            "title": title,
            "size_bytes": size_bytes,
            "download_url": download_url,
            "kind": "pdf",
        },
    )
