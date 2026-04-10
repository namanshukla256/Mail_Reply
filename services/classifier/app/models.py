from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, Field, model_validator

DecisionType = Literal["auto_reply", "review", "ignore"]
LLMStatusType = Literal["not_used", "success", "review", "error"]


class ClassifyRequest(BaseModel):
    message_id: str = Field(..., min_length=1)
    thread_id: Optional[str] = Field(default=None)
    sender_email: str = Field(..., min_length=3)
    sender_name: Optional[str] = Field(default=None)
    subject: str = Field(default="")
    body: str = Field(default="")
    headers: Dict[str, str] = Field(default_factory=dict)
    received_at: Optional[datetime] = Field(default=None)

    @model_validator(mode="after")
    def normalize_input(self) -> "ClassifyRequest":
        self.sender_email = self.sender_email.strip().lower()
        self.subject = self.subject.strip()
        self.body = self.body.strip()
        if self.sender_name:
            self.sender_name = self.sender_name.strip()
        self.headers = {
            str(key).strip().lower(): str(value).strip()
            for key, value in self.headers.items()
        }
        if self.received_at is None:
            self.received_at = datetime.now(timezone.utc)
        return self


class ClassifyResponse(BaseModel):
    message_id: str
    thread_id: Optional[str] = None
    sender_email: str
    category: str
    confidence: float = Field(ge=0.0, le=1.0)
    decision: DecisionType
    reasons: List[str] = Field(default_factory=list)
    reply_subject: Optional[str] = None
    reply_body: Optional[str] = None
    llm_provider: Optional[str] = None
    llm_model: Optional[str] = None
    llm_status: LLMStatusType = "not_used"
    llm_latency_ms: Optional[int] = None
    prompt_version: Optional[str] = None
    normalized_record: Dict[str, Any] = Field(default_factory=dict)
