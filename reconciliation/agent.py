import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List
from collections import Counter, defaultdict

from reconciliation.models import (
    ReconciliationDecision,
    SourceMetadata,
    SourceRecord,
)
from reconciliation.scoring import score_record


class ReconciliationAgent:
    def __init__(
        self,
        records_path: str,
        source_metadata_path: str,
        reference_time: datetime | None = None,
    ):
        self.records_path = Path(records_path)
        self.source_metadata_path = Path(source_metadata_path)

        self.reference_time = reference_time or datetime.now(timezone.utc)

        self.records = self._load_records()
        self.source_metadata = self._load_source_metadata()

        # This will act as our in-memory canonical store.
        self.canonical_store: Dict[str, Dict[str, str]] = {}

        # Every decision is retained for traceability.
        self.audit_log: List[ReconciliationDecision] = []

    def _load_records(self) -> List[SourceRecord]:
        with open(self.records_path, "r", encoding="utf-8") as file:
            raw_records = json.load(file)

        return [
            SourceRecord.model_validate(record)
            for record in raw_records
        ]

    def _load_source_metadata(self) -> Dict[str, SourceMetadata]:
        with open(self.source_metadata_path, "r", encoding="utf-8") as file:
            raw_metadata = json.load(file)

        return {
            source_name: SourceMetadata.model_validate(metadata)
            for source_name, metadata in raw_metadata.items()
        }

    def detect_conflicts(self) -> Dict[tuple[str, str], List[SourceRecord]]:
        """
        Group records by entity + field and return only groups
        where at least two distinct values exist.
        """
        grouped_records = defaultdict(list)

        for record in self.records:
            key = (record.entity_id, record.field)
            grouped_records[key].append(record)

        conflicts = {}

        for key, records in grouped_records.items():
            unique_values = {
                record.value.strip().lower()
                for record in records
            }

            if len(unique_values) > 1:
                conflicts[key] = records

        return conflicts

    def reconcile_conflict(
        self,
        entity_id: str,
        field: str,
        records: List[SourceRecord],
    ) -> ReconciliationDecision:
        """
        Score every candidate record, rank them, and select
        the highest-scoring candidate.
        """
        scored_candidates = [
            score_record(
                record=record,
                competing_records=records,
                source_metadata=self.source_metadata,
                reference_time=self.reference_time,
            )
            for record in records
        ]

        ranked_candidates = sorted(
            scored_candidates,
            key=lambda candidate: candidate.final_score,
            reverse=True,
        )

        winner = ranked_candidates[0]

        naive_newest_record = self.naive_newest(records)
        naive_majority_value = self.naive_majority(records)

        runner_up = (
            ranked_candidates[1]
            if len(ranked_candidates) > 1
            else None
        )

        confidence_margin = 1.0

        if runner_up:
            confidence_margin = (
                winner.final_score
                - runner_up.final_score
            )

        requires_review = confidence_margin < 0.03

        explanation_parts = [
            (
                f"Selected '{winner.value}' from {winner.source} "
                f"with score {winner.final_score:.4f}."
            )
        ]

        if naive_newest_record.value != winner.value:
            explanation_parts.append(
                (
                    f"Naive newest-record logic would have selected "
                    f"'{naive_newest_record.value}' from "
                    f"{naive_newest_record.source}, but the ranking model "
                    f"rejected that choice after considering reliability, "
                    f"domain authority, and record context."
                )
            )

        if naive_majority_value != winner.value:
            explanation_parts.append(
                (
                    f"Naive majority voting would have selected "
                    f"'{naive_majority_value}', but corroboration is only "
                    f"one signal and did not outweigh stronger evidence."
                )
            )

        if runner_up:
            margin = winner.final_score - runner_up.final_score

            explanation_parts.append(
                (
                    f"It ranked {margin:.4f} above the next candidate "
                    f"from {runner_up.source}."
                )
            )

        strongest_signal = max(
            [
                (
                    "source reliability",
                    winner.source_reliability_score,
                ),
                (
                    "domain authority",
                    winner.domain_authority_score,
                ),
                (
                    "freshness",
                    winner.freshness_score,
                ),
                (
                    "contextual validity",
                    winner.contextual_validity_score,
                ),
                (
                    "corroboration",
                    winner.corroboration_score,
                ),
            ],
            key=lambda item: item[1],
        )

        explanation_parts.append(
            (
                f"The winner's strongest signal was "
                f"{strongest_signal[0]} "
                f"({strongest_signal[1]:.2f})."
            )
        )

        decision = ReconciliationDecision(
            entity_id=entity_id,
            field=field,
            selected_value=winner.value,
            selected_source=winner.source,
            candidates=ranked_candidates,
            explanation=" ".join(explanation_parts),
            requires_review=requires_review,
            confidence_margin=round(confidence_margin, 4),
        )

        self.save_outputs()

        return decision

    def update_canonical_store(
        self,
        decision: ReconciliationDecision,
    ) -> None:
        """
        Persist the winning value into the canonical representation.
        """
        if decision.entity_id not in self.canonical_store:
            self.canonical_store[decision.entity_id] = {}

        self.canonical_store[decision.entity_id][
            decision.field
        ] = decision.selected_value

    def run(self) -> List[ReconciliationDecision]:
        """
        Detect all conflicts, reconcile them, update canonical state,
        and retain an audit trail.
        """
        conflicts = self.detect_conflicts()

        decisions = []

        for (entity_id, field), records in conflicts.items():
            decision = self.reconcile_conflict(
                entity_id=entity_id,
                field=field,
                records=records,
            )

            if not decision.requires_review:
                self.update_canonical_store(decision)

            self.audit_log.append(decision)
            decisions.append(decision)

        return decisions

    def naive_newest(
        self,
        records: List[SourceRecord],
    ) -> SourceRecord:
        """
        Baseline strategy: blindly choose the most recently updated record.
        """
        return max(
            records,
            key=lambda record: datetime.fromisoformat(
                record.updated_at.replace("Z", "+00:00")
            ),
        )

    def naive_majority(
        self,
        records: List[SourceRecord],
    ) -> str:
        """
        Baseline strategy: choose the value appearing most frequently.

        In a tie, the first most-common value is returned.
        This is intentionally simplistic and exists only as a benchmark.
        """
        normalized_to_original = {}

        normalized_values = []

        for record in records:
            normalized = " ".join(
                record.value.strip().lower().split()
            )

            normalized_values.append(normalized)

            normalized_to_original.setdefault(
                normalized,
                record.value,
            )

        counts = Counter(normalized_values)

        most_common_value, _ = counts.most_common(1)[0]

        return normalized_to_original[most_common_value]


    def save_outputs(
        self,
        output_directory: str = "output",
    ) -> None:
        """
        Persist canonical state and reconciliation decisions
        so every automated action is inspectable after execution.
        """
        output_path = Path(output_directory)
        output_path.mkdir(parents=True, exist_ok=True)

        canonical_path = output_path / "canonical_store.json"
        audit_path = output_path / "audit_log.json"

        with open(canonical_path, "w", encoding="utf-8") as file:
            json.dump(
                self.canonical_store,
                file,
                indent=2,
            )

        with open(audit_path, "w", encoding="utf-8") as file:
            json.dump(
                [
                    decision.model_dump()
                    for decision in self.audit_log
                ],
                file,
                indent=2,
            )