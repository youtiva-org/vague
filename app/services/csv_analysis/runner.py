"""csv_analysis service — return schema/stats/head of an uploaded spreadsheet."""
from typing import Any, Dict

from app.core.files import dataframe_to_text
from app.core.store import get_file
from app.services.types import ServiceContext, ServiceResult


async def run(ctx: ServiceContext, args: Dict[str, Any]) -> ServiceResult:
    file_id = args.get("file_id") or "latest"
    if file_id == "latest" and ctx.attached_file_ids:
        file_id = ctx.attached_file_ids[-1]

    record = get_file(file_id)
    if not record:
        return ServiceResult(success=False, error=f"file_id '{file_id}' not found")
    if record.get("kind") != "tabular":
        return ServiceResult(
            success=False,
            error=f"file '{record.get('filename')}' is not tabular",
        )

    df = record.get("df")
    if df is None:
        return ServiceResult(success=False, error="dataframe missing for this file")

    question = (args.get("question") or "").strip()
    summary = dataframe_to_text(df, head_n=20)

    header = [
        f"filename: {record.get('filename')}",
        f"shape: {df.shape[0]} rows x {df.shape[1]} cols",
    ]
    if question:
        header.append(f"user question: {question}")

    content = "\n".join(header) + "\n\n--- TABLE SUMMARY ---\n" + summary

    columns_meta = []
    for col in df.columns:
        columns_meta.append({"name": str(col), "dtype": str(df[col].dtype)})

    return ServiceResult(
        success=True,
        content=content,
        metadata={
            "file_id": record.get("file_id"),
            "filename": record.get("filename"),
            "rows": int(df.shape[0]),
            "columns_count": int(df.shape[1]),
            "columns": columns_meta,
            "question": question or None,
        },
    )
