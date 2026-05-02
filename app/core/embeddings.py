from typing import List, Optional

from openai import AsyncOpenAI

from app.config.settings import settings

_client: Optional[AsyncOpenAI] = None


def _get_client() -> AsyncOpenAI:
    global _client
    if _client is None:
        _client = AsyncOpenAI(api_key=settings.OPENAI_API_KEY)
    return _client


async def embed(text: str) -> List[float]:
    if not text:
        return []
    client = _get_client()
    resp = await client.embeddings.create(
        model=settings.EMBEDDING_MODEL,
        input=text,
    )
    return list(resp.data[0].embedding)


async def embed_batch(texts: List[str], batch_size: int = 64) -> List[List[float]]:
    if not texts:
        return []
    client = _get_client()
    out: List[List[float]] = []
    for i in range(0, len(texts), batch_size):
        chunk = texts[i : i + batch_size]
        resp = await client.embeddings.create(
            model=settings.EMBEDDING_MODEL,
            input=chunk,
        )
        out.extend(list(item.embedding) for item in resp.data)
    return out
