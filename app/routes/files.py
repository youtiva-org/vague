"""File upload endpoint. Extracts text/dataframe and (optionally) indexes into Pinecone."""
from __future__ import annotations

import logging
import os
import uuid
from typing import Optional

from fastapi import APIRouter, File, Form, HTTPException, UploadFile

from app.config.settings import settings
from app.core import vector
from app.core.embeddings import embed_batch
from app.core.files import chunk_text, classify, extract_dataframe, extract_text
from app.core.store import get_file as store_get_file
from app.core.store import list_files as store_list_files
from app.core.store import put_file
from app.dto.schemas import FileSummary

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/files", tags=["files"])


@router.post("", response_model=FileSummary)
async def upload(
    file: UploadFile = File(...),
    index_for_search: bool = Form(False),
):
    filename = file.filename or "unknown"
    ext = os.path.splitext(filename.lower())[1]
    if ext not in settings.allowed_extensions:
        raise HTTPException(
            status_code=400,
            detail=f"extension '{ext}' not allowed. allowed={settings.allowed_extensions}",
        )

    data = await file.read()
    size_bytes = len(data)
    max_bytes = settings.MAX_FILE_SIZE_MB * 1024 * 1024
    if size_bytes > max_bytes:
        raise HTTPException(
            status_code=400,
            detail=f"file too large ({size_bytes} bytes > {max_bytes} bytes)",
        )

    kind = classify(filename)
    if kind == "unknown":
        raise HTTPException(status_code=400, detail=f"unsupported file kind for '{filename}'")

    file_id = "f_" + uuid.uuid4().hex[:10]

    record = {
        "file_id": file_id,
        "filename": filename,
        "kind": kind,
        "size_bytes": size_bytes,
        "indexed": False,
        "text": "",
        "df": None,
        "rows": None,
        "columns": None,
        "text_length": 0,
    }

    text_for_index = ""

    if kind == "tabular":
        try:
            df = extract_dataframe(filename, data)
        except Exception as e:
            raise HTTPException(status_code=400, detail=f"failed to parse spreadsheet: {e}")
        record["df"] = df
        record["rows"] = int(df.shape[0])
        record["columns"] = int(df.shape[1])
        try:
            text_for_index = df.to_csv(index=False)
        except Exception:
            text_for_index = ""
        record["text"] = text_for_index
        record["text_length"] = len(text_for_index)
        preview = df.head(5).to_string()
    else:
        try:
            text = extract_text(filename, data)
        except Exception as e:
            raise HTTPException(status_code=400, detail=f"failed to parse document: {e}")
        record["text"] = text
        record["text_length"] = len(text)
        text_for_index = text
        preview = text[:600]

    indexed = False
    if index_for_search and text_for_index.strip() and settings.PINECONE_API_KEY:
        try:
            chunks = chunk_text(text_for_index)
            if chunks:
                vectors = await embed_batch(chunks)
                inserted = await vector.upsert_chunks(file_id, filename, chunks, vectors)
                indexed = inserted > 0
        except Exception as e:
            logger.warning("indexing failed for %s: %s", filename, e)
            indexed = False
    record["indexed"] = indexed

    put_file(file_id, record)

    return FileSummary(
        file_id=file_id,
        filename=filename,
        kind=kind,
        indexed=indexed,
        size_bytes=size_bytes,
        rows=record["rows"],
        columns=record["columns"],
        text_length=record["text_length"],
        preview=preview,
    )


@router.get("")
async def list_files():
    return {"files": store_list_files()}


@router.get("/{file_id}")
async def get_file(file_id: str):
    rec = store_get_file(file_id)
    if not rec:
        raise HTTPException(status_code=404, detail="file not found")
    out = {k: v for k, v in rec.items() if k not in {"text", "df"}}
    out["preview"] = (rec.get("text") or "")[:600]
    return out
