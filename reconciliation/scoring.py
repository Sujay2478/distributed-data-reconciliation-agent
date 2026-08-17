from datetime import datetime, timezone
from typing import Dict, List

from reconciliation.models import (
    SourceMetadata,
    SourceRecord,
    ScoredCandidate,
)


# Weights are intentionally explicit and auditable.
WEIGHTS = {
    "source_reliability": 0.30,
    "domain_authority": 0.25,
    "freshness": 0.20,
    "contextual_validity": 0.15,
    "corroboration": 0.10,
}


# How strongly we trust different verification mechanisms.
VERIFICATION_SCORES = {
    "customer_verified": 1.00,
    "payment_verified": 0.95,
    "customer_profile": 0.80,
    "delivery_address": 0.75,
    "order_checkout": 0.70,
    "sales_rep_entered": 0.55,
    "imported": 0.35,
}


def parse_timestamp(timestamp: str) -> datetime:
    """
    Convert an ISO-8601 timestamp into a timezone-aware datetime.
    """
    return datetime.fromisoformat(timestamp.replace("Z", "+00:00"))


def calculate_freshness(
    updated_at: str,
    reference_time: datetime,
    freshness_window_days: int = 30,
) -> float:
    """
    Freshness decays gradually instead of using a binary 'newest wins' rule.

    A record updated today receives approximately 1.0.
    A record 15 days old receives approximately 0.5.
    A record 30+ days old receives 0.0.
    """
    updated = parse_timestamp(updated_at)

    age = reference_time - updated
    age_days = max(age.total_seconds() / 86400, 0)

    freshness = 1 - (age_days / freshness_window_days)

    return max(0.0, min(1.0, freshness))


def calculate_contextual_validity(record: SourceRecord) -> float:
    """
    Evaluate clues attached to the individual record.

    Verification type increases/decreases confidence.

    Temporary values receive a strong penalty when reconciling
    fields intended to represent persistent customer state.
    """
    verification_score = VERIFICATION_SCORES.get(
        record.metadata.verification,
        0.50,
    )

    persistent_fields = {
        "home_address",
        "billing_address",
        "email",
        "phone",
    }

    if record.metadata.temporary and record.field in persistent_fields:
        return min(verification_score, 0.15)

    return verification_score


def normalize_value(value: str) -> str:
    """
    Normalize values before checking whether independent sources agree.

    This prevents differences in capitalization or surrounding whitespace
    from being treated as completely different values.
    """
    return " ".join(value.strip().lower().split())


def calculate_corroboration(
    record: SourceRecord,
    competing_records: List[SourceRecord],
) -> float:
    """
    Measure how many OTHER independent sources agree with this value.

    Corroboration is deliberately only one component of the final score.
    Therefore a majority cannot automatically override stronger domain
    authority or verification evidence.
    """
    other_records = [
        candidate
        for candidate in competing_records
        if candidate.source != record.source
    ]

    if not other_records:
        return 0.0

    normalized_value = normalize_value(record.value)

    agreeing_sources = sum(
        1
        for candidate in other_records
        if normalize_value(candidate.value) == normalized_value
    )

    return agreeing_sources / len(other_records)


def score_record(
    record: SourceRecord,
    competing_records: List[SourceRecord],
    source_metadata: Dict[str, SourceMetadata],
    reference_time: datetime,
) -> ScoredCandidate:
    """
    Score a single candidate using independent evidence signals.
    """
    metadata = source_metadata[record.source]

    source_reliability = metadata.base_reliability

    domain_authority = metadata.field_authority.get(
        record.field,
        0.50,
    )

    freshness = calculate_freshness(
        record.updated_at,
        reference_time,
    )

    contextual_validity = calculate_contextual_validity(record)

    corroboration = calculate_corroboration(
        record,
        competing_records,
    )

    final_score = (
        source_reliability * WEIGHTS["source_reliability"]
        + domain_authority * WEIGHTS["domain_authority"]
        + freshness * WEIGHTS["freshness"]
        + contextual_validity * WEIGHTS["contextual_validity"]
        + corroboration * WEIGHTS["corroboration"]
    )

    justification = [
        f"Source reliability: {source_reliability:.2f}",
        f"Domain authority for '{record.field}': {domain_authority:.2f}",
        f"Freshness: {freshness:.2f}",
        f"Contextual validity: {contextual_validity:.2f}",
        f"Corroboration: {corroboration:.2f}",
    ]

    if record.metadata.temporary:
        justification.append(
            "Record is marked temporary, reducing confidence for a persistent field."
        )

    if record.metadata.verification in {
        "customer_verified",
        "payment_verified",
    }:
        justification.append(
            f"Strong verification signal: {record.metadata.verification}."
        )

    if record.metadata.verification == "imported":
        justification.append(
            "Imported data has weaker provenance than directly verified data."
        )

    return ScoredCandidate(
        source=record.source,
        value=record.value,
        source_reliability_score=round(source_reliability, 4),
        domain_authority_score=round(domain_authority, 4),
        freshness_score=round(freshness, 4),
        contextual_validity_score=round(contextual_validity, 4),
        corroboration_score=round(corroboration, 4),
        final_score=round(final_score, 4),
        justification=justification,
    )