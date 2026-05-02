"""generate_docx service — render a styled .docx with python-docx.

Args (LLM-facing):
  title:    str (required)
  content:  str (required) — markdown-lite body (#, ##, ### headings, - / * bullets)
  filename: str (optional)
  author:   str (optional)
"""
from __future__ import annotations

import logging
import os
import uuid
from typing import Any, Dict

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


def _build_docx(filepath: str, title: str, content: str, author: str = "") -> int:
    import docx
    from docx.shared import Pt

    doc = docx.Document()

    if author:
        try:
            doc.core_properties.author = author
        except Exception:
            pass
    try:
        doc.core_properties.title = title or "Document"
    except Exception:
        pass

    style = doc.styles["Normal"]
    try:
        style.font.name = "Calibri"
        style.font.size = Pt(11)
    except Exception:
        pass

    if title:
        doc.add_heading(title, level=0)

    paragraph_buf = []
    bullet_buf = []

    def flush_paragraph():
        if paragraph_buf:
            text = " ".join(paragraph_buf).strip()
            if text:
                doc.add_paragraph(text)
            paragraph_buf.clear()

    def flush_bullets():
        if bullet_buf:
            for b in bullet_buf:
                doc.add_paragraph(b, style="List Bullet")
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
            doc.add_heading(stripped[4:].strip(), level=3)
        elif stripped.startswith("## "):
            flush_paragraph(); flush_bullets()
            doc.add_heading(stripped[3:].strip(), level=2)
        elif stripped.startswith("# "):
            flush_paragraph(); flush_bullets()
            doc.add_heading(stripped[2:].strip(), level=1)
        elif stripped.startswith(("- ", "* ")):
            flush_paragraph()
            bullet_buf.append(stripped[2:].strip())
        else:
            flush_bullets()
            paragraph_buf.append(stripped)

    flush_paragraph()
    flush_bullets()

    doc.save(filepath)
    return os.path.getsize(filepath)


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
        fname = f"{slug}.docx"
    else:
        fname = safe_output_filename(title, ".docx", fallback_prefix="document")

    fpath = os.path.join(_generated_dir(), fname)
    try:
        size_bytes = _build_docx(
            fpath,
            title=title,
            content=content,
            author=args.get("author") or "",
        )
    except Exception as e:
        logger.exception("DOCX render failed")
        return ServiceResult(success=False, error=f"DOCX render failed: {e}")

    download_url = f"/generated/{fname}"
    file_id = "o_" + uuid.uuid4().hex[:10]
    put_file(
        file_id,
        {
            "file_id": file_id,
            "filename": fname,
            "kind": "output",
            "subkind": "docx",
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
            f"A Word document titled {title!r} was generated as {fname} ({size_bytes} bytes). "
            f"It is downloadable at {download_url}. The file is now in the workspace as file_id={file_id}."
        ),
        metadata={
            "file_id": file_id,
            "filename": fname,
            "title": title,
            "size_bytes": size_bytes,
            "download_url": download_url,
            "kind": "docx",
        },
    )
