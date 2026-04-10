from __future__ import annotations

import os
from pathlib import Path
from typing import List

from fastapi import FastAPI

from .models import ClassifyRequest, ClassifyResponse
from .rules_engine import RuleEngine


def resolve_config_path() -> Path:
    path_from_env = os.getenv("CLASSIFIER_CONFIG")
    if path_from_env:
        return Path(path_from_env)
    return Path(__file__).with_name("rules.yaml")


engine = RuleEngine(resolve_config_path())

app = FastAPI(
    title="Mail Auto Reply Decision Service",
    version="0.1.0",
    description="Rule-based decision service with Groq-backed drafting used by n8n workflows.",
)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/classify", response_model=ClassifyResponse)
def classify(payload: ClassifyRequest) -> ClassifyResponse:
    return engine.classify(payload)


@app.post("/classify/batch", response_model=List[ClassifyResponse])
def classify_batch(payload: List[ClassifyRequest]) -> List[ClassifyResponse]:
    return [engine.classify(item) for item in payload]
