from fastapi import APIRouter
from fastapi.responses import StreamingResponse

from app.core.orchestrator import orchestrator_streaming
from app.dto.schemas import ChatRequest

router = APIRouter(prefix="/chat", tags=["chat"])


@router.post("")
async def chat(req: ChatRequest):
    history = [{"role": t.role, "content": t.content} for t in (req.history or [])]
    gen = orchestrator_streaming(
        user_message=req.content,
        history=history,
        attached_file_ids=req.attached_file_ids,
        user_id=req.user_id,
        session_id=req.session_id,
    )
    return StreamingResponse(
        gen,
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache, no-transform",
            "X-Accel-Buffering": "no",
            "Connection": "keep-alive",
        },
    )
