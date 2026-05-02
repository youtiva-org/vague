"""document_analysis service — return text content of an uploaded document."""
from typing import Any, Dict

from app.core.store import get_file
from app.services.types import ServiceContext, ServiceResult

MAX_CHARS = 80_000


async def run(ctx: ServiceContext, args: Dict[str, Any]) -> ServiceResult:
    file_id = args.get("file_id") or "latest"
    if file_id == "latest" and ctx.attached_file_ids:
        file_id = ctx.attached_file_ids[-1]

    record = get_file(file_id)
    if not record:
        return ServiceResult(success=False, error=f"file_id '{file_id}' not found")
    if record.get("kind") not in {"document", "tabular"}:
        return ServiceResult(success=False, error=f"file '{record.get('filename')}' is not a document")

    text = record.get("text") or ""
    if not text.strip():
        return ServiceResult(
            success=False,
            error=f"file '{record.get('filename')}' has no extracted text",
        )

    truncated = len(text) > MAX_CHARS
    excerpt = text[:MAX_CHARS]
    question = (args.get("question") or "").strip()

    header_lines = [
        f"filename: {record.get('filename')}",
        f"kind: {record.get('kind')}",
        f"length: {len(text)} chars" + (" (truncated)" if truncated else ""),
    ]
    if question:
        header_lines.append(f"user question: {question}")

    content = "\n".join(header_lines) + "\n\n--- DOCUMENT TEXT ---\n" + excerpt

    return ServiceResult(
        success=True,
        content=content,
        metadata={
            "file_id": record.get("file_id"),
            "filename": record.get("filename"),
            "kind": record.get("kind"),
            "length": len(text),
            "truncated": truncated,
            "question": question or None,
        },
    )
