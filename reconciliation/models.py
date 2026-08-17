from typing import Any, Dict, Optional
from pydantic import BaseModel


class RecordMetadata(BaseModel):
    verification: str
    temporary: bool = False
    temporary_reason: Optional[str] = None
    expires_at: Optional[str] = None


class SourceRecord(BaseModel):
    entity_id: str
    field: str
    source: str
    value: str
    updated_at: str
    metadata: RecordMetadata


class SourceMetadata(BaseModel):
    base_reliability: float
    description: str
    field_authority: Dict[str, float]


class ScoredCandidate(BaseModel):
    source: str
    value: str

    source_reliability_score: float
    domain_authority_score: float
    freshness_score: float
    contextual_validity_score: float
    corroboration_score: float

    final_score: float
    justification: list[str]


class ReconciliationDecision(BaseModel):
    entity_id: str
    field: str
    selected_value: str
    selected_source: str
    candidates: list[ScoredCandidate]
    explanation: str

    requires_review: bool = False
    confidence_margin: float = 0.0