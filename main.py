from datetime import datetime, timezone

from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from reconciliation.agent import ReconciliationAgent


console = Console()


def print_candidate_table(decision):
    table = Table(title=f"{decision.entity_id} — {decision.field}")

    table.add_column("Rank", justify="center")
    table.add_column("Source")
    table.add_column("Value")
    table.add_column("Reliability")
    table.add_column("Authority")
    table.add_column("Freshness")
    table.add_column("Context")
    table.add_column("Corroboration")
    table.add_column("Final")

    for index, candidate in enumerate(decision.candidates, start=1):
        table.add_row(
            str(index),
            candidate.source,
            candidate.value,
            f"{candidate.source_reliability_score:.2f}",
            f"{candidate.domain_authority_score:.2f}",
            f"{candidate.freshness_score:.2f}",
            f"{candidate.contextual_validity_score:.2f}",
            f"{candidate.corroboration_score:.2f}",
            f"{candidate.final_score:.3f}",
        )

    console.print(table)


def print_reasoning(decision):
    winner = decision.candidates[0]

    review_status = (
        "[yellow]HUMAN REVIEW REQUIRED[/yellow]"
        if decision.requires_review
        else "[green]AUTO-APPROVED[/green]"
    )

    console.print(
        Panel(
            f"[bold]Selected value:[/bold] {decision.selected_value}\n"
            f"[bold]Selected source:[/bold] {decision.selected_source}\n"
            f"[bold]Final score:[/bold] {winner.final_score:.3f}\n\n"
            f"[bold]Confidence margin:[/bold] {decision.confidence_margin:.3f}\n"
            f"[bold]Decision status:[/bold] {review_status}\n\n"
            f"[bold]Reasoning:[/bold]\n"
            + "\n".join(f"• {reason}" for reason in winner.justification)
            + f"\n\n[bold]Summary:[/bold] {decision.explanation}",
            title="Reconciliation Decision",
        )
    )


def print_canonical_store(agent):
    table = Table(title="Canonical Store")

    table.add_column("Entity")
    table.add_column("Field")
    table.add_column("Canonical Value")

    for entity_id, fields in agent.canonical_store.items():
        for field, value in fields.items():
            table.add_row(entity_id, field, value)

    console.print(table)


def main():
    # Fixed reference time makes the demo reproducible.
    reference_time = datetime(
        2026,
        8,
        17,
        12,
        0,
        0,
        tzinfo=timezone.utc,
    )

    agent = ReconciliationAgent(
        records_path="data/records.json",
        source_metadata_path="data/source_metadata.json",
        reference_time=reference_time,
    )

    decisions = agent.run()

    console.print(
        Panel(
            f"Detected and reconciled [bold]{len(decisions)}[/bold] conflicts.",
            title="Distributed Data Reconciliation Agent",
        )
    )

    conflicts = agent.detect_conflicts()

    for decision in decisions:
        records = conflicts[
            (decision.entity_id, decision.field)
        ]

        newest = agent.naive_newest(records)
        majority = agent.naive_majority(records)

        print_candidate_table(decision)

        if newest.value != decision.selected_value:
            console.print(
                Panel(
                    f"[bold]Naive newest would choose:[/bold]\n"
                    f"{newest.value} ({newest.source})\n\n"
                    f"[bold]Agent chose:[/bold]\n"
                    f"{decision.selected_value} "
                    f"({decision.selected_source})",
                    title="⚠ Newest-Timestamp Baseline Failed",
                )
            )

        if majority != decision.selected_value:
            console.print(
                Panel(
                    f"[bold]Naive majority would choose:[/bold]\n"
                    f"{majority}\n\n"
                    f"[bold]Agent chose:[/bold]\n"
                    f"{decision.selected_value} "
                    f"({decision.selected_source})",
                    title="⚠ Majority-Vote Baseline Failed",
                )
            )

        print_reasoning(decision)


if __name__ == "__main__":
    main()