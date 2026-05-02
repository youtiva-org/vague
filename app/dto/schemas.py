from typing import List, Optional

from pydantic import BaseModel, Field


class MessageResponse(BaseModel):
    message: str = Field(..., description="Response message")


class ErrorResponse(BaseModel):
    error: str = Field(..., description="Error message")
    detail: Optional[str] = Field(None, description="Error details")


class ChatTurn(BaseModel):
    role: str
    content: str


class ChatRequest(BaseModel):
    content: str = Field(..., description="Latest user message")
    history: List[ChatTurn] = Field(default_factory=list, description="Prior turns (optional)")
    attached_file_ids: List[str] = Field(default_factory=list)
    user_id: str = "demo-user"
    session_id: Optional[str] = None


class FileSummary(BaseModel):
    file_id: str
    filename: str
    kind: str
    indexed: bool
    size_bytes: int
    rows: Optional[int] = None
    columns: Optional[int] = None
    text_length: Optional[int] = None
    preview: Optional[str] = None
