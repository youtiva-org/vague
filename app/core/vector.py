"""Pinecone wrapper. Lazy-init the client and the index, expose upsert + query."""
from __future__ import annotations

import logging
import time
import uuid
from typing import Any, Dict, List, Optional

from app.config.settings import settings

logger = logging.getLogger(__name__)

_pc = None
_index = None


def _get_index():
    global _pc, _index
    if _index is not None:
        return _index
    try:
        from pinecone import Pinecone, ServerlessSpec
    except ImportError:
        logger.warning("pinecone-client not installed; vector_search disabled")
        return None

    if not settings.PINECONE_API_KEY:
        logger.warning("PINECONE_API_KEY not set; vector_search disabled")
        return None

    _pc = Pinecone(api_key=settings.PINECONE_API_KEY)
    name = settings.PINECONE_INDEX_NAME

    try:
        existing = {i.name for i in _pc.list_indexes()}
    except Exception as e:
        logger.warning("Could not list pinecone indexes: %s", e)
        existing = set()

    if name not in existing:
        try:
            _pc.create_index(
                name=name,
                dimension=settings.PINECONE_DIMENSION,
                metric="cosine",
                spec=ServerlessSpec(cloud="aws", region=settings.PINECONE_ENVIRONMENT),
            )
            for _ in range(20):
                desc = _pc.describe_index(name)
                if getattr(desc, "status", {}).get("ready", False) or getattr(
                    desc.status, "ready", False
                ):
                    break
                time.sleep(1.0)
        except Exception as e:
            logger.warning("Failed to create pinecone index '%s': %s", name, e)

    try:
        _index = _pc.Index(name)
    except Exception as e:
        logger.warning("Failed to open pinecone index '%s': %s", name, e)
        _index = None
    return _index


async def upsert_chunks(
    file_id: str,
    filename: str,
    chunks: List[str],
    embeddings: List[List[float]],
) -> int:
    idx = _get_index()
    if idx is None or not chunks or not embeddings:
        return 0
    vectors: List[Dict[str, Any]] = []
    for i, (chunk, vec) in enumerate(zip(chunks, embeddings)):
        vectors.append(
            {
                "id": f"{file_id}::{i}::{uuid.uuid4().hex[:8]}",
                "values": vec,
                "metadata": {
                    "file_id": file_id,
                    "filename": filename,
                    "chunk_index": i,
                    "text": chunk[:8000],
                },
            }
        )
    try:
        idx.upsert(vectors=vectors)
        return len(vectors)
    except Exception as e:
        logger.warning("Pinecone upsert failed: %s", e)
        return 0


async def query(
    embedding: List[float],
    top_k: int = 6,
    file_id: Optional[str] = None,
) -> List[Dict[str, Any]]:
    idx = _get_index()
    if idx is None or not embedding:
        return []
    kwargs: Dict[str, Any] = {
        "vector": embedding,
        "top_k": top_k,
        "include_metadata": True,
    }
    if file_id:
        kwargs["filter"] = {"file_id": {"$eq": file_id}}
    try:
        res = idx.query(**kwargs)
    except Exception as e:
        logger.warning("Pinecone query failed: %s", e)
        return []

    matches = getattr(res, "matches", None)
    if matches is None and isinstance(res, dict):
        matches = res.get("matches", [])
    out: List[Dict[str, Any]] = []
    for m in matches or []:
        meta = getattr(m, "metadata", None) or (m.get("metadata") if isinstance(m, dict) else {}) or {}
        out.append(
            {
                "score": float(getattr(m, "score", None) or (m.get("score") if isinstance(m, dict) else 0.0) or 0.0),
                "file_id": meta.get("file_id"),
                "filename": meta.get("filename"),
                "chunk_index": meta.get("chunk_index"),
                "text": meta.get("text", ""),
            }
        )
    return out
