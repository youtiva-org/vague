from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional


@dataclass
class ServiceContext:
    """Context handed to every service runner."""

    user_id: str
    session_id: str
    user_query: str
    model: str = "gpt-5.4-2026-03-05"
    attached_file_ids: List[str] = field(default_factory=list)


@dataclass
class ServiceResult:
    """Uniform return shape for service runners.

    `content` is fed into the second LLM pass as raw text.
    `metadata` is forwarded to the frontend as a service-specific card event.
    """

    success: bool = False
    content: str = ""
    metadata: Dict[str, Any] = field(default_factory=dict)
    error: Optional[str] = None
