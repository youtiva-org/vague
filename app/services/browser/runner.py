"""browser service — Browser Use cloud SDK with streaming progress.

Yields a sequence of progress dicts followed by a final ServiceResult.

Progress dict shapes:
    {"type": "browser_live_url", "url": "..."}
    {"type": "browser_status",   "message": "..."}
    {"type": "browser_step", "step": 1, "role": "tool", "text": "Navigating to news.ycombinator.com"}
"""
from __future__ import annotations

import asyncio
import logging
from typing import Any, AsyncGenerator, Dict, List, Optional, Union

from app.config.settings import settings
from app.services.types import ServiceContext, ServiceResult

logger = logging.getLogger(__name__)

TERMINAL_STATUSES = {"idle", "stopped", "error", "timed_out", "finished", "completed"}
POLL_INTERVAL_S = 2.0
MAX_DURATION_S = 600.0


def _humanize(msg: Any) -> Optional[str]:
    """Convert a Browser Use message object into a single English line."""
    role = getattr(msg, "role", None) or (msg.get("role") if isinstance(msg, dict) else None)
    summary = getattr(msg, "summary", None) or (msg.get("summary") if isinstance(msg, dict) else None)
    msg_type = getattr(msg, "type", None) or (msg.get("type") if isinstance(msg, dict) else None)

    if summary:
        text = str(summary).strip()
    elif msg_type:
        text = str(msg_type).strip()
    else:
        return None

    if role:
        return f"[{role}] {text}"
    return text


def _msg_id(msg: Any) -> Optional[str]:
    return getattr(msg, "id", None) or (msg.get("id") if isinstance(msg, dict) else None)


def _status_value(session: Any) -> str:
    status = getattr(session, "status", None)
    if status is None and isinstance(session, dict):
        status = session.get("status")
    if status is None:
        return "unknown"
    val = getattr(status, "value", None)
    return str(val if val is not None else status).lower()


async def run_streaming(
    ctx: ServiceContext, args: Dict[str, Any]
) -> AsyncGenerator[Union[Dict[str, Any], ServiceResult], None]:
    task = (args.get("task") or "").strip()
    start_url = (args.get("start_url") or "").strip()
    if not task:
        yield ServiceResult(success=False, error="No task provided")
        return
    if not settings.BROWSER_USE_API_KEY:
        yield ServiceResult(success=False, error="BROWSER_USE_API_KEY not configured")
        return

    full_task = task
    if start_url:
        full_task = f"Start at {start_url}. Then: {task}"

    try:
        try:
            from browser_use_sdk.v3 import AsyncBrowserUse  # type: ignore
        except ImportError:
            from browser_use_sdk import AsyncBrowserUse  # type: ignore
    except Exception as e:
        yield ServiceResult(success=False, error=f"browser-use-sdk not installed: {e}")
        return

    client = AsyncBrowserUse(api_key=settings.BROWSER_USE_API_KEY)

    yield {"type": "browser_status", "message": "Spinning up cloud browser..."}

    session = None
    create_kwargs = {"task": full_task, "model": "bu-mini"}
    try:
        session = await client.sessions.create(**create_kwargs)
    except Exception as e:
        msg = str(e)
        if "validation error" in msg.lower() or "pydantic" in msg.lower():
            try:
                session = await client.sessions.create(task=full_task, model="bu-max")
            except Exception as e2:
                yield ServiceResult(
                    success=False,
                    error=(
                        "sessions.create failed (try `pip install -U browser-use-sdk`): "
                        f"{e2}"
                    ),
                )
                return
        else:
            yield ServiceResult(success=False, error=f"sessions.create failed: {e}")
            return

    session_id = getattr(session, "id", None) or (session.get("id") if isinstance(session, dict) else None)
    live_url = getattr(session, "live_url", None) or (
        session.get("live_url") if isinstance(session, dict) else None
    )

    if live_url:
        yield {"type": "browser_live_url", "url": live_url}
    yield {"type": "browser_status", "message": "Agent is working on the task..."}

    cursor: Optional[str] = None
    step_count = 0
    final_output = ""
    seen_ids = set()
    started_at = asyncio.get_event_loop().time()
    error: Optional[str] = None

    while True:
        elapsed = asyncio.get_event_loop().time() - started_at
        if elapsed > MAX_DURATION_S:
            error = f"timed out after {int(elapsed)}s"
            break

        try:
            msgs_resp = await client.sessions.messages(session_id, after=cursor, limit=100)
        except Exception as e:
            logger.warning("messages() failed: %s", e)
            msgs_resp = None

        messages = []
        if msgs_resp is not None:
            messages = (
                getattr(msgs_resp, "messages", None)
                or (msgs_resp.get("messages") if isinstance(msgs_resp, dict) else None)
                or []
            )

        for m in messages:
            mid = _msg_id(m)
            if mid and mid in seen_ids:
                continue
            if mid:
                seen_ids.add(mid)
                cursor = mid
            text = _humanize(m)
            if not text:
                continue
            step_count += 1
            role = getattr(m, "role", None) or (m.get("role") if isinstance(m, dict) else None) or "agent"
            yield {
                "type": "browser_step",
                "step": step_count,
                "role": str(role),
                "text": text,
            }

        try:
            session_now = await client.sessions.get(session_id)
        except Exception as e:
            logger.warning("sessions.get failed: %s", e)
            session_now = None

        status_val = _status_value(session_now) if session_now else "unknown"
        if status_val in TERMINAL_STATUSES:
            final_output = (
                getattr(session_now, "output", None)
                or (session_now.get("output") if isinstance(session_now, dict) else None)
                or ""
            )
            if status_val in {"error", "timed_out"}:
                error = f"session ended with status={status_val}"
            break

        await asyncio.sleep(POLL_INTERVAL_S)

    try:
        await client.sessions.stop(session_id)
    except Exception:
        pass

    if error and not final_output:
        yield ServiceResult(
            success=False,
            error=error,
            metadata={"session_id": session_id, "live_url": live_url, "steps": step_count},
        )
        return

    summary_text = (final_output or "Task completed.").strip()
    yield ServiceResult(
        success=True,
        content=summary_text,
        metadata={
            "session_id": session_id,
            "live_url": live_url,
            "steps": step_count,
            "task": task,
            "start_url": start_url or None,
        },
    )
