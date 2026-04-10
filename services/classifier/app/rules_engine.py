from __future__ import annotations

import json
import os
from dataclasses import dataclass
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from urllib import error, request as urllib_request
from time import perf_counter

import yaml

from .models import ClassifyRequest, ClassifyResponse


class SafeFormatDict(dict):
    def __missing__(self, key: str) -> str:
        return "{" + key + "}"


@dataclass
class LLMConfig:
    provider: str
    model: str
    base_url: str
    api_key: str
    timeout_seconds: float
    prompt_version: str = "groq-email-v1"

    @property
    def enabled(self) -> bool:
        return self.provider.lower() == "groq" and bool(self.api_key.strip())


class RuleEngine:
    def __init__(self, config_path: str | Path):
        self.config_path = Path(config_path)
        self.config = self._load_config(self.config_path)

        self.threshold_auto = float(self.config["thresholds"]["auto_reply"])
        self.threshold_review = float(self.config["thresholds"]["review"])

        self.safety = self.config["safety"]
        self.fallback_template = self.config["templates"]["fallback"]
        self.categories = self.config["categories"]
        self.llm = self._load_llm_config()

    @staticmethod
    def _load_config(config_path: Path) -> Dict[str, Any]:
        with config_path.open("r", encoding="utf-8") as config_file:
            return yaml.safe_load(config_file)

    @staticmethod
    def _load_llm_config() -> LLMConfig:
        return LLMConfig(
            provider=os.getenv("LLM_PROVIDER", "groq").strip().lower(),
            model=os.getenv("LLM_MODEL", "openai/gpt-oss-20b").strip(),
            base_url=os.getenv("LLM_BASE_URL", "https://api.groq.com/openai/v1").strip(),
            api_key=os.getenv("GROQ_API_KEY", "").strip(),
            timeout_seconds=float(os.getenv("LLM_TIMEOUT_SECONDS", "20")),
        )

    @staticmethod
    def _parse_csv_env(name: str) -> List[str]:
        raw_value = os.getenv(name, "")
        if not raw_value.strip():
            return []
        return [
            item.strip().lower()
            for item in raw_value.split(",")
            if item.strip()
        ]

    @staticmethod
    def _sender_domain(sender_email: str) -> str:
        if "@" not in sender_email:
            return ""
        return sender_email.split("@", 1)[1].lower()

    @staticmethod
    def _display_sender_name(request: ClassifyRequest) -> str:
        sender_name = request.sender_name or request.sender_email.split("@", 1)[0]
        return sender_name.replace(".", " ").replace("_", " ").strip().title()

    def _evaluate_safety(self, request: ClassifyRequest) -> List[str]:
        reasons: List[str] = []
        sender = request.sender_email.lower()
        subject = request.subject.lower()

        for pattern in self.safety.get("blocked_sender_patterns", []):
            if pattern.lower() in sender:
                reasons.append(f"blocked sender pattern matched: {pattern}")

        for pattern in self.safety.get("blocked_subject_patterns", []):
            if pattern.lower() in subject:
                reasons.append(f"blocked subject pattern matched: {pattern}")

        allowlist_domains = self._parse_csv_env("MAIL_ALLOWLIST_DOMAINS") or self.safety.get(
            "allowlist_domains", []
        )
        if allowlist_domains:
            sender_domain = self._sender_domain(sender)
            normalized_allowlist = {domain.lower() for domain in allowlist_domains}
            if sender_domain not in normalized_allowlist:
                reasons.append(f"sender domain not in allowlist: {sender_domain}")

        headers = request.headers
        for header_name in self.safety.get("blocked_header_exists", []):
            if header_name.lower() in headers:
                reasons.append(f"blocked header exists: {header_name}")

        blocked_header_values = self.safety.get("blocked_header_values", {})
        for header_name, blocked_values in blocked_header_values.items():
            header_value = headers.get(header_name.lower(), "").lower()
            if not header_value:
                continue
            for blocked_value in blocked_values:
                if blocked_value.lower() in header_value:
                    reasons.append(
                        f"blocked header value matched: {header_name}={blocked_value}"
                    )

        return reasons

    @staticmethod
    def _score_text(text: str, keywords: List[str]) -> float:
        if not keywords:
            return 0.0
        normalized_text = text.lower()
        matched_keywords = {
            keyword.lower()
            for keyword in keywords
            if keyword and keyword.lower() in normalized_text
        }

        # Long keyword lists are richer vocabularies, not stricter match requirements.
        # Cap the number of hits needed for full confidence so practical emails can qualify.
        target_hits = min(max(round(len(keywords) * 0.4), 3), 6)
        return min(1.0, len(matched_keywords) / target_hits)

    def _classify(self, subject: str, body: str) -> Tuple[str, float]:
        content = f"{subject}\n{body}"
        best_category = "unclassified"
        best_score = 0.0

        for category in self.categories:
            score = self._score_text(content, category.get("keywords", []))
            if score > best_score:
                best_score = score
                best_category = category["id"]

        return best_category, round(best_score, 3)

    def _category_config(self, category_id: str) -> Optional[Dict[str, Any]]:
        for category in self.categories:
            if category["id"] == category_id:
                return category
        return None

    def _render_reply(
        self,
        category_id: str,
        request: ClassifyRequest,
    ) -> Tuple[str, str]:
        category = self._category_config(category_id)

        if category:
            subject_template = category["template"]["subject"]
            body_template = category["template"]["body"]
        else:
            subject_template = self.fallback_template["subject"]
            body_template = self.fallback_template["body"]

        sender_name = request.sender_name or request.sender_email.split("@", 1)[0]
        sender_name = sender_name.replace(".", " ").replace("_", " ").strip().title()
        context = SafeFormatDict(
            sender_name=sender_name,
            sender_email=request.sender_email,
            subject=request.subject or "your email",
            date=datetime.now(timezone.utc).strftime("%Y-%m-%d"),
        )

        return subject_template.format_map(context), body_template.format_map(context).strip()

    def _draft_reply_with_llm(
        self,
        category_id: str,
        request: ClassifyRequest,
    ) -> Tuple[Optional[str], Optional[str], str, Optional[int], List[str], bool]:
        reasons: List[str] = []

        if not self.llm.enabled:
            reasons.append("llm not configured; downgraded to review")
            return None, None, "review", None, reasons, True

        sender_name = self._display_sender_name(request)
        subject = request.subject or "your email"
        body = (request.body or "")[:4000]

        system_prompt = (
            "You draft short professional email replies. "
            "Use only facts present in the incoming email. "
            "Do not invent timelines, attachments, actions, or commitments. "
            "If information is missing, acknowledge the message and say a follow-up will happen. "
            "Do not mention AI, automation, policies, or internal systems. "
            "Keep the reply concise and plain text only."
        )
        user_prompt = (
            f"Category: {category_id}\n"
            f"Sender name: {sender_name}\n"
            f"Sender email: {request.sender_email}\n"
            f"Subject: {subject}\n"
            f"Email body:\n{body}\n\n"
            "Write a safe reply for this message."
        )
        response_schema = {
            "type": "json_schema",
            "json_schema": {
                "name": "email_reply",
                "strict": True,
                "schema": {
                    "type": "object",
                    "properties": {
                        "reply_subject": {"type": "string"},
                        "reply_body": {"type": "string"},
                    },
                    "required": ["reply_subject", "reply_body"],
                    "additionalProperties": False,
                },
            },
        }
        payload = {
            "model": self.llm.model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "temperature": 0.2,
            "max_tokens": 220,
            "response_format": response_schema,
        }

        endpoint = self.llm.base_url.rstrip("/") + "/chat/completions"
        http_request = urllib_request.Request(
            endpoint,
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Authorization": f"Bearer {self.llm.api_key}",
                "Accept": "application/json",
                "Content-Type": "application/json",
                "User-Agent": "mail-reply-demo/1.0",
            },
            method="POST",
        )

        started_at = perf_counter()
        try:
            with urllib_request.urlopen(
                http_request, timeout=self.llm.timeout_seconds
            ) as response:
                response_data = json.loads(response.read().decode("utf-8"))
        except error.HTTPError as exc:
            latency_ms = int((perf_counter() - started_at) * 1000)
            body_text = exc.read().decode("utf-8", errors="ignore")
            reasons.append(f"llm http error: {exc.code}")
            if body_text:
                reasons.append(f"llm error body: {body_text[:200]}")
            return None, None, "error", latency_ms, reasons, True
        except error.URLError as exc:
            latency_ms = int((perf_counter() - started_at) * 1000)
            reasons.append(f"llm connection error: {exc.reason}")
            return None, None, "error", latency_ms, reasons, True
        except Exception as exc:  # pragma: no cover - defensive for network/runtime errors
            latency_ms = int((perf_counter() - started_at) * 1000)
            reasons.append(f"llm unexpected error: {exc}")
            return None, None, "error", latency_ms, reasons, True

        latency_ms = int((perf_counter() - started_at) * 1000)
        content = (
            response_data.get("choices", [{}])[0]
            .get("message", {})
            .get("content", "")
        )
        if not content:
            reasons.append("llm returned empty content")
            return None, None, "error", latency_ms, reasons, True

        try:
            draft = json.loads(content)
        except json.JSONDecodeError:
            reasons.append("llm returned invalid json")
            return None, None, "error", latency_ms, reasons, True

        reply_subject = str(draft.get("reply_subject", "")).strip()
        reply_body = str(draft.get("reply_body", "")).strip()

        if not reply_subject:
            reasons.append("llm validation failed: empty reply_subject")
            return None, None, "error", latency_ms, reasons, True

        if not reply_body:
            reasons.append("llm validation failed: empty reply_body")
            return None, None, "error", latency_ms, reasons, True

        if not reply_subject.lower().startswith("re:"):
            reply_subject = f"Re: {subject}"

        word_count = len(reply_body.split())
        if word_count > 120:
            reasons.append(f"llm validation failed: reply body too long ({word_count} words)")
            return None, None, "error", latency_ms, reasons, True

        lowered_body = reply_body.lower()
        blocked_phrases = [
            "as an ai",
            "as an automated system",
            "i am an ai",
            "generated by ai",
        ]
        if any(phrase in lowered_body for phrase in blocked_phrases):
            reasons.append("llm validation failed: reply reveals automation")
            return None, None, "error", latency_ms, reasons, True

        reasons.append("llm draft generated successfully")
        return reply_subject, reply_body, "success", latency_ms, reasons, False

    @staticmethod
    def _fingerprint(request: ClassifyRequest) -> str:
        material = f"{request.message_id}|{request.sender_email}|{request.subject}"
        return sha256(material.encode("utf-8")).hexdigest()

    def classify(self, request: ClassifyRequest) -> ClassifyResponse:
        reasons: List[str] = []

        safety_reasons = self._evaluate_safety(request)
        if safety_reasons:
            reasons.extend(safety_reasons)
            return self._build_response(
                request=request,
                category="blocked",
                confidence=0.0,
                decision="ignore",
                reasons=reasons,
                reply_subject=None,
                reply_body=None,
                llm_status="not_used",
                llm_latency_ms=None,
            )

        category, confidence = self._classify(request.subject, request.body)
        reasons.append(f"best_category={category}")
        reasons.append(f"keyword_score={confidence:.3f}")

        decision = "review"
        if confidence >= self.threshold_auto and category != "unclassified":
            decision = "auto_reply"
        elif confidence < self.threshold_review:
            category = "unclassified"

        reply_subject: Optional[str] = None
        reply_body: Optional[str] = None
        llm_status = "not_used"
        llm_latency_ms: Optional[int] = None
        if decision == "auto_reply":
            (
                reply_subject,
                reply_body,
                llm_status,
                llm_latency_ms,
                llm_reasons,
                downgrade_to_review,
            ) = self._draft_reply_with_llm(category, request)
            reasons.extend(llm_reasons)
            if downgrade_to_review:
                decision = "review"

        return self._build_response(
            request=request,
            category=category,
            confidence=confidence,
            decision=decision,
            reasons=reasons,
            reply_subject=reply_subject,
            reply_body=reply_body,
            llm_status=llm_status,
            llm_latency_ms=llm_latency_ms,
        )

    def _build_response(
        self,
        request: ClassifyRequest,
        category: str,
        confidence: float,
        decision: str,
        reasons: List[str],
        reply_subject: Optional[str],
        reply_body: Optional[str],
        llm_status: str,
        llm_latency_ms: Optional[int],
    ) -> ClassifyResponse:
        normalized_record = {
            "message_id": request.message_id,
            "thread_id": request.thread_id,
            "fingerprint": self._fingerprint(request),
            "sender_email": request.sender_email,
            "sender_name": request.sender_name,
            "subject": request.subject,
            "body_excerpt": request.body[:280],
            "received_at": request.received_at.astimezone(timezone.utc).isoformat(),
            "category": category,
            "confidence": round(confidence, 3),
            "decision": decision,
            "reasons": reasons,
            "reply_subject": reply_subject,
            "reply_body": reply_body,
            "classified_at": datetime.now(timezone.utc).isoformat(),
            "status": "classified",
            "llm_provider": self.llm.provider,
            "llm_model": self.llm.model,
            "llm_status": llm_status,
            "llm_latency_ms": llm_latency_ms,
            "prompt_version": self.llm.prompt_version,
        }

        return ClassifyResponse(
            message_id=request.message_id,
            thread_id=request.thread_id,
            sender_email=request.sender_email,
            category=category,
            confidence=round(confidence, 3),
            decision=decision,
            reasons=reasons,
            reply_subject=reply_subject,
            reply_body=reply_body,
            llm_provider=self.llm.provider,
            llm_model=self.llm.model,
            llm_status=llm_status,
            llm_latency_ms=llm_latency_ms,
            prompt_version=self.llm.prompt_version,
            normalized_record=normalized_record,
        )
