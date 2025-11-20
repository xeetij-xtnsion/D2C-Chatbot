# backend/models.py
from typing import List, Optional, Any
from pydantic import BaseModel


class Message(BaseModel):
    role: str  # "user" or "assistant"
    content: str


class ChatRequest(BaseModel):
    messages: List[Message]
    email: Optional[str] = None
    order_number: Optional[str] = None


class ChatResponse(BaseModel):
    reply: str
    state: dict