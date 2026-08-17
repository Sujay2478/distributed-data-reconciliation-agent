from datetime import datetime, timezone

import pytest

from reconciliation.agent import ReconciliationAgent


@pytest.fixture
def agent():
    reference_time = datetime(
        2026,
        8,
        17,
        12,
        0,
        0,
        tzinfo=timezone.utc,
    )

    return ReconciliationAgent(
        records_path="data/records.json",
        source_metadata_path="data/source_metadata.json",
        reference_time=reference_time,
    )


def get_decision(decisions, entity_id, field):
    return next(
        decision
        for decision in decisions
        if decision.entity_id == entity_id
        and decision.field == field
    )


def test_detects_all_conflicts(agent):
    conflicts = agent.detect_conflicts()

    assert len(conflicts) == 4


def test_temporary_newest_address_does_not_win(agent):
    """
    The newest shipping address is temporary.
    A naive timestamp strategy would choose it, but the
    reconciliation agent should not use it as the home address.
    """
    conflicts = agent.detect_conflicts()

    records = conflicts[
        ("customer_001", "home_address")
    ]

    newest = agent.naive_newest(records)

    assert newest.source == "shipping"
    assert newest.value == "55 Hotel Road, Manchester"

    decision = agent.reconcile_conflict(
        "customer_001",
        "home_address",
        records,
    )

    assert decision.selected_value == "14 King Street, London"
    assert decision.selected_source != "shipping"


def test_domain_authority_beats_majority_vote(agent):
    """
    CRM and Shipping agree, but Billing is the domain authority
    for billing addresses and has payment verification.
    """
    conflicts = agent.detect_conflicts()

    records = conflicts[
        ("customer_003", "billing_address")
    ]

    majority = agent.naive_majority(records)

    assert majority == "28 Queen Avenue, Bristol"

    decision = agent.reconcile_conflict(
        "customer_003",
        "billing_address",
        records,
    )

    assert decision.selected_value == "91 River Lane, Bristol"
    assert decision.selected_source == "billing"


def test_verified_email_beats_newer_sales_entry(agent):
    conflicts = agent.detect_conflicts()

    records = conflicts[
        ("customer_002", "email")
    ]

    newest = agent.naive_newest(records)

    assert newest.value == "priya.new@example.com"

    decision = agent.reconcile_conflict(
        "customer_002",
        "email",
        records,
    )

    assert decision.selected_value == "priya@example.com"
    assert decision.selected_source == "support"


def test_imported_phone_does_not_beat_verified_phone(agent):
    conflicts = agent.detect_conflicts()

    records = conflicts[
        ("customer_004", "phone")
    ]

    newest = agent.naive_newest(records)

    assert newest.value == "+44 7700 900999"

    decision = agent.reconcile_conflict(
        "customer_004",
        "phone",
        records,
    )

    assert decision.selected_value == "+44 7700 900111"


def test_high_confidence_decisions_update_canonical_store(agent):
    """
    High-confidence decisions should automatically update
    the canonical store.
    """
    decisions = agent.run()

    assert len(decisions) == 4

    assert (
        agent.canonical_store["customer_002"]["email"]
        == "priya@example.com"
    )

    assert (
        agent.canonical_store["customer_003"]["billing_address"]
        == "91 River Lane, Bristol"
    )


def test_low_confidence_decisions_require_human_review(agent):
    """
    When the top two candidates are too close, the agent
    should rank a winner but avoid automatically changing
    canonical state.
    """
    decisions = agent.run()

    customer_001 = get_decision(
        decisions,
        "customer_001",
        "home_address",
    )

    assert customer_001.selected_value == "14 King Street, London"
    assert customer_001.requires_review is True
    assert customer_001.confidence_margin < 0.03

    assert "customer_001" not in agent.canonical_store


def test_candidates_are_ranked_highest_first(agent):
    decisions = agent.run()

    for decision in decisions:
        scores = [
            candidate.final_score
            for candidate in decision.candidates
        ]

        assert scores == sorted(scores, reverse=True)


def test_close_phone_decision_requires_review(agent):
    decisions = agent.run()

    customer_004 = get_decision(
        decisions,
        "customer_004",
        "phone",
    )

    assert customer_004.selected_value == "+44 7700 900111"
    assert customer_004.requires_review is True
    assert customer_004.confidence_margin < 0.03

    assert "customer_004" not in agent.canonical_store