"""web_search service — Perplexity Sonar."""
from typing import Any, Dict, List

import httpx

from app.config.settings import settings
from app.services.types import ServiceContext, ServiceResult

PERPLEXITY_URL = "https://api.perplexity.ai/chat/completions"
MODEL = "sonar"


async def run(ctx: ServiceContext, args: Dict[str, Any]) -> ServiceResult:
    query = (args.get("query") or ctx.user_query or "").strip()
    if not query:
        return ServiceResult(success=False, error="No query provided")
    if not settings.PERPLEXITY_API_KEY:
        return ServiceResult(success=False, error="PERPLEXITY_API_KEY not configured")

    headers = {
        "Authorization": f"Bearer {settings.PERPLEXITY_API_KEY}",
        "Content-Type": "application/json",
    }
    payload = {
        "model": MODEL,
        "messages": [
            {
                "role": "system",
                "content": "You are a concise web search assistant. Answer in 4-6 bullet points with citations.",
            },
            {"role": "user", "content": query},
        ],
        "temperature": 0.2,
    }

    try:
        async with httpx.AsyncClient(timeout=30.0) as client:
            r = await client.post(PERPLEXITY_URL, headers=headers, json=payload)
        if r.status_code >= 400:
            return ServiceResult(
                success=False,
                error=f"Perplexity returned HTTP {r.status_code}: {r.text[:300]}",
            )
        data = r.json()
    except Exception as e:
        return ServiceResult(success=False, error=f"Network error: {e}")

    answer = ""
    try:
        answer = (data["choices"][0]["message"]["content"] or "").strip()
    except Exception:
        return ServiceResult(success=False, error="Malformed Perplexity response")

    citations: List[str] = []
    for key in ("citations", "search_results"):
        val = data.get(key)
        if isinstance(val, list):
            for c in val:
                if isinstance(c, str):
                    citations.append(c)
                elif isinstance(c, dict):
                    url = c.get("url") or c.get("link")
                    if url:
                        citations.append(url)

    formatted = answer
    if citations:
        formatted += "\n\nSources:\n" + "\n".join(f"- {u}" for u in citations[:8])

    return ServiceResult(
        success=True,
        content=formatted,
        metadata={
            "query": query,
            "answer": answer,
            "citations": citations[:8],
        },
    )
