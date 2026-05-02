"""SSE streaming orchestrator for the chat endpoint.

Implements the two-pass pattern:
  PASS 1 — stream the model. Forward visible text up to the first `<!--`,
           buffer the rest. Parse the 5-tag tail.
  RUN    — if SERVICE is set, dispatch to registry. Streaming services
           (e.g. browser) forward progress events to the client.
  PASS 2 — feed `[SERVICE RESULT from <id>]\\n<content>` back as a synthetic
           user message and stream the model's natural reply.
  DONE   — emit metrics.
"""
from __future__ import annotations

import asyncio
import json
import logging
import re
import time
import uuid
from typing import Any, AsyncGenerator, Dict, List, Optional

from app.core.llm import stream_llm
from app.core.parser import parse_response_tag
from app.core.prompts import build_pass2_instruction, build_system_prompt
from app.core.store import get_file, list_files
from app.services.registry import is_streaming, run_service, run_streaming_service
from app.services.types import ServiceContext, ServiceResult

logger = logging.getLogger(__name__)

CARD_EVENT_FOR_SERVICE = {
    "web_search": "web_search_card",
    "document_analysis": "document_card",
    "csv_analysis": "csv_card",
    "vector_search": "vector_card",
    "browser": "browser_card",
    "image_generation": "image_card",
    "chart": "chart_card",
    "generate_pdf": "document_offer_card",
    "generate_docx": "document_offer_card",
}

_BRIDGE_RE = re.compile(
    r"\b("
    r"let me (look|search|check|find)|"
    r"i'?ll (look|search|check|find|google)|"
    r"looking (it|that) up|"
    r"on it[—\-, ]+(searching|looking|opening|browsing)|"
    r"searching (the web|for|now)|"
    r"checking now|"
    r"give me a (sec|moment|second)"
    r")\b",
    re.IGNORECASE,
)

_WEB_INTENT_RE = re.compile(
    r"^\s*(who is|what is|what'?s|tell me about|where is|when (did|is|was)|how (do|does|to)|"
    r"google|search (for|the web)|look up|find news|do a (web )?search|web ?search)\b",
    re.IGNORECASE,
)


def _infer_fallback_service(
    user_message: str, visible_pass1: str
) -> Optional[Dict[str, Any]]:
    """If the model wrote a bridge sentence but emitted SERVICE:null, recover.

    Heuristic: the user's message looks like a web query AND the model's visible reply
    sounds like 'let me look that up' — auto-trigger web_search instead of leaving the
    user with a dead bridge sentence.
    """
    if not visible_pass1 or not user_message:
        return None
    if not _BRIDGE_RE.search(visible_pass1):
        return None
    if not _WEB_INTENT_RE.search(user_message):
        return None
    return {
        "service_id": "web_search",
        "args": {"query": user_message.strip()},
    }


def _sse(payload: Dict[str, Any]) -> str:
    return "data: " + json.dumps(payload, ensure_ascii=False, default=str) + "\n\n"


async def _stream_visible(
    messages: List[Dict[str, str]],
    temperature: float = 0.4,
) -> AsyncGenerator[Dict[str, Any], None]:
    """Stream LLM tokens, hiding everything from the first `<!--` onward.

    Yields events:
      {"type": "content", "delta": "..."} for visible text
      {"type": "_full", "text": "..."}    once at end (server-only marker)
    Uses a 4-char tail buffer to avoid leaking a `<!--` split across chunks.
    """
    full = ""
    pending = ""
    in_tag = False

    async for chunk in stream_llm(messages, temperature=temperature):
        full += chunk
        if in_tag:
            continue
        pending += chunk
        idx = pending.find("<!--")
        if idx != -1:
            before = pending[:idx]
            if before:
                yield {"type": "content", "delta": before}
            in_tag = True
            pending = ""
            continue
        if len(pending) > 4:
            safe = pending[:-4]
            pending = pending[-4:]
            if safe:
                yield {"type": "content", "delta": safe}

    if not in_tag and pending:
        yield {"type": "content", "delta": pending}

    yield {"type": "_full", "text": full}


async def orchestrator_streaming(
    user_message: str,
    history: Optional[List[Dict[str, str]]] = None,
    attached_file_ids: Optional[List[str]] = None,
    user_id: str = "demo-user",
    session_id: Optional[str] = None,
) -> AsyncGenerator[str, None]:
    started_at = time.time()
    session_id = session_id or uuid.uuid4().hex[:12]
    history = history or []
    attached_file_ids = attached_file_ids or []

    attached_records: List[Dict[str, Any]] = []
    for fid in attached_file_ids:
        rec = get_file(fid)
        if rec:
            attached_records.append(
                {
                    "file_id": rec.get("file_id"),
                    "filename": rec.get("filename"),
                    "kind": rec.get("kind"),
                    "subkind": rec.get("subkind"),
                    "indexed": rec.get("indexed"),
                    "size_bytes": rec.get("size_bytes"),
                    "rows": rec.get("rows"),
                    "columns": rec.get("columns"),
                    "text_length": rec.get("text_length"),
                    "download_url": rec.get("download_url"),
                }
            )

    workspace_records = list_files()[-25:]

    user_text = user_message
    if attached_records:
        names = ", ".join(f"{r['filename']} (id={r['file_id']})" for r in attached_records)
        user_text = f"{user_message}\n\n(Attached: {names})"

    messages: List[Dict[str, str]] = [
        {
            "role": "system",
            "content": build_system_prompt(
                attached_files=attached_records,
                workspace_files=workspace_records,
            ),
        }
    ]
    for h in history[-8:]:
        if h.get("role") in {"user", "assistant"} and h.get("content"):
            messages.append({"role": h["role"], "content": h["content"]})
    messages.append({"role": "user", "content": user_text})

    yield _sse(
        {
            "type": "session_info",
            "session_id": session_id,
            "history_count": len(history),
            "attached_files": attached_records,
            "workspace_file_count": len(workspace_records),
        }
    )

    full_pass1 = ""
    first_token_at: Optional[float] = None
    try:
        async for ev in _stream_visible(messages, temperature=0.3):
            if ev["type"] == "_full":
                full_pass1 = ev["text"]
                continue
            if first_token_at is None:
                first_token_at = time.time()
            yield _sse(ev)
    except Exception as e:
        logger.exception("pass-1 stream failed")
        yield _sse({"type": "error", "message": f"Model stream failed: {e}"})
        yield _sse({"type": "done", "metrics": {"path": "error"}})
        return

    parsed = parse_response_tag(full_pass1)
    service_call = parsed.get("service_call")
    visible_pass1 = parsed.get("answer") or parsed.get("visible") or ""

    auto_recovered = False
    if not service_call:
        fallback = _infer_fallback_service(user_message, visible_pass1)
        if fallback:
            service_call = fallback
            auto_recovered = True
            logger.info(
                "auto-recovered web_search from bridge-without-service: %r",
                user_message,
            )

    if not service_call:
        yield _sse(
            {
                "type": "done",
                "metrics": {
                    "path": "direct",
                    "service_called": None,
                    "first_token_ms": int((first_token_at - started_at) * 1000)
                    if first_token_at
                    else None,
                    "total_ms": int((time.time() - started_at) * 1000),
                },
            }
        )
        return

    sid = service_call.get("service_id")
    args = service_call.get("args") or {}

    yield _sse({"type": "status", "message": f"Running {sid}..."})

    ctx = ServiceContext(
        user_id=user_id,
        session_id=session_id,
        user_query=user_message,
        attached_file_ids=[r["file_id"] for r in attached_records if r.get("file_id")],
    )

    svc_result: Optional[ServiceResult] = None

    if is_streaming(sid):
        try:
            async for item in run_streaming_service(sid, ctx, args):
                if isinstance(item, ServiceResult):
                    svc_result = item
                elif isinstance(item, dict):
                    yield _sse(item)
        except Exception as e:
            logger.exception("streaming service failed")
            svc_result = ServiceResult(success=False, error=str(e))
    else:
        try:
            svc_result = await run_service(sid, ctx, args)
        except Exception as e:
            logger.exception("service failed")
            svc_result = ServiceResult(success=False, error=str(e))

    if svc_result is None:
        svc_result = ServiceResult(success=False, error="service produced no result")

    card_event = CARD_EVENT_FOR_SERVICE.get(sid, f"{sid}_card")
    yield _sse(
        {
            "type": card_event,
            "service_id": sid,
            "success": svc_result.success,
            "error": svc_result.error,
            "data": svc_result.metadata or {},
        }
    )

    pass2_template = build_pass2_instruction(sid, svc_result.success, svc_result.error)
    pass2_user = pass2_template.replace("{content}", svc_result.content or "")

    pass2_messages = messages + [
        {"role": "assistant", "content": visible_pass1 or "Working on it..."},
        {"role": "user", "content": pass2_user},
    ]

    yield _sse({"type": "status", "message": "Composing the final answer..."})
    try:
        async for ev in _stream_visible(pass2_messages, temperature=0.6):
            if ev["type"] == "_full":
                continue
            yield _sse(ev)
    except Exception as e:
        logger.exception("pass-2 stream failed")
        yield _sse({"type": "error", "message": f"Pass-2 stream failed: {e}"})

    yield _sse(
        {
            "type": "done",
            "metrics": {
                "path": "service",
                "service_called": sid,
                "service_success": svc_result.success,
                "first_token_ms": int((first_token_at - started_at) * 1000)
                if first_token_at
                else None,
                "total_ms": int((time.time() - started_at) * 1000),
            },
        }
    )
