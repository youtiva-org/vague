"""vector_search service — semantic top-k over Pinecone."""
from typing import Any, Dict, List

from app.core import vector
from app.core.embeddings import embed
from app.services.types import ServiceContext, ServiceResult


async def run(ctx: ServiceContext, args: Dict[str, Any]) -> ServiceResult:
    query = (args.get("query") or ctx.user_query or "").strip()
    if not query:
        return ServiceResult(success=False, error="No query provided")

    top_k = int(args.get("top_k") or 6)
    file_id = args.get("file_id") or None

    try:
        emb = await embed(query)
    except Exception as e:
        return ServiceResult(success=False, error=f"Embedding failed: {e}")

    matches = await vector.query(emb, top_k=top_k, file_id=file_id)
    if not matches:
        return ServiceResult(
            success=True,
            content=f"No semantic matches found for: {query}",
            metadata={"query": query, "matches": []},
        )

    lines: List[str] = [f"Top {len(matches)} matches for: {query}"]
    for i, m in enumerate(matches, 1):
        snippet = (m.get("text") or "")[:600].replace("\n", " ")
        lines.append(
            f"\n[{i}] score={m.get('score', 0):.3f} source={m.get('filename')} chunk#{m.get('chunk_index')}\n{snippet}"
        )
    content = "\n".join(lines)

    return ServiceResult(
        success=True,
        content=content,
        metadata={
            "query": query,
            "top_k": top_k,
            "matches": matches,
        },
    )
