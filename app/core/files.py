"""File extraction (text + dataframe) and chunking utilities."""
from __future__ import annotations

import io
import os
import re
import unicodedata
from datetime import datetime
from typing import Dict, List, Optional, Tuple

import pandas as pd

DOC_EXTS = {".pdf", ".docx", ".pptx", ".md", ".txt", ".tex", ".ts"}
TABULAR_EXTS = {".csv", ".xlsx", ".xls"}


def classify(filename: str) -> str:
    ext = os.path.splitext(filename.lower())[1]
    if ext in TABULAR_EXTS:
        return "tabular"
    if ext in DOC_EXTS:
        return "document"
    return "unknown"


def extract_text(filename: str, data: bytes) -> str:
    ext = os.path.splitext(filename.lower())[1]
    if ext == ".pdf":
        return _extract_pdf(data)
    if ext == ".docx":
        return _extract_docx(data)
    if ext == ".pptx":
        return _extract_pptx(data)
    if ext in {".md", ".txt", ".tex", ".ts"}:
        return data.decode("utf-8", errors="replace")
    return ""


def _extract_pdf(data: bytes) -> str:
    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(data))
    parts: List[str] = []
    for i, page in enumerate(reader.pages):
        try:
            parts.append(f"--- Page {i + 1} ---\n{page.extract_text() or ''}")
        except Exception:
            parts.append(f"--- Page {i + 1} ---\n[unreadable]")
    return "\n\n".join(parts).strip()


def _extract_docx(data: bytes) -> str:
    import docx

    doc = docx.Document(io.BytesIO(data))
    return "\n".join(p.text for p in doc.paragraphs if p.text).strip()


def _extract_pptx(data: bytes) -> str:
    from pptx import Presentation

    prs = Presentation(io.BytesIO(data))
    parts: List[str] = []
    for idx, slide in enumerate(prs.slides):
        chunk = [f"--- Slide {idx + 1} ---"]
        for shape in slide.shapes:
            if hasattr(shape, "text") and shape.text:
                chunk.append(shape.text)
        parts.append("\n".join(chunk))
    return "\n\n".join(parts).strip()


def extract_dataframe(filename: str, data: bytes) -> pd.DataFrame:
    ext = os.path.splitext(filename.lower())[1]
    bio = io.BytesIO(data)
    if ext == ".csv":
        return pd.read_csv(bio)
    if ext in {".xlsx", ".xls"}:
        return pd.read_excel(bio)
    raise ValueError(f"Unsupported tabular extension: {ext}")


def dataframe_to_text(df: pd.DataFrame, head_n: int = 20) -> str:
    """Compact textual representation of a dataframe for LLM consumption."""
    parts: List[str] = []
    parts.append(f"rows={len(df)}, columns={len(df.columns)}")
    parts.append("columns:")
    for col in df.columns:
        parts.append(f"  - {col} ({df[col].dtype})")
    try:
        parts.append("describe:\n" + df.describe(include="all").to_string())
    except Exception as e:
        parts.append(f"describe failed: {e}")
    parts.append(f"head({head_n}):\n" + df.head(head_n).to_string())
    return "\n\n".join(parts)


def slugify(value: str, max_len: int = 60) -> str:
    """ASCII-safe slug, dash-separated, suitable for filenames."""
    if not value:
        return ""
    value = unicodedata.normalize("NFKD", str(value)).encode("ascii", "ignore").decode("ascii")
    value = re.sub(r"[^\w\s-]", "", value).strip().lower()
    value = re.sub(r"[-\s]+", "-", value)
    return value[:max_len].strip("-_")


def safe_output_filename(
    title: Optional[str],
    extension: str,
    fallback_prefix: str = "doc",
) -> str:
    """Build a human-readable filename like `2026-05-01_revenue-report.pdf`."""
    ext = extension.lstrip(".").lower()
    stamp = datetime.now().strftime("%Y-%m-%d_%H%M")
    slug = slugify(title or "")
    if not slug:
        slug = fallback_prefix
    return f"{stamp}_{slug}.{ext}"


def chunk_text(text: str, chunk_chars: int = 1200, overlap: int = 150) -> List[str]:
    """Simple character-window chunking with overlap; good enough for demo RAG."""
    text = (text or "").strip()
    if not text:
        return []
    chunks: List[str] = []
    i = 0
    while i < len(text):
        end = min(i + chunk_chars, len(text))
        snippet = text[i:end]
        chunks.append(snippet)
        if end == len(text):
            break
        i = end - overlap
        if i < 0:
            i = 0
    return chunks
