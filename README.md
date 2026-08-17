# Distributed Data Reconciliation Agent

A Python-based reconciliation agent that detects conflicting data across independent systems, ranks competing values using multiple evidence signals, explains its decisions, and safely updates a canonical data store.

The system deliberately avoids simple rules such as **"newest timestamp wins"** or **"majority vote wins."**

Instead, it considers:

- Source reliability
- Field-specific domain authority
- Data freshness
- Context and verification provenance
- Independent corroboration
- Confidence margin

Low-confidence decisions are escalated for human review rather than automatically modifying canonical data.

---

## Problem

Distributed systems frequently store overlapping information about the same entity.

For example, a customer's address might exist independently in:

- CRM
- Billing
- Shipping
- Support

These systems can disagree.

A simple reconciliation strategy can easily produce the wrong result.

For example:

```text
Newest record != necessarily correct record
Majority value != necessarily correct value
Most reliable system != authoritative for every field
```

This project implements a transparent, auditable ranking model instead.

---

## Architecture

```text
CRM --------\
Billing -----\
Shipping -----> ReconciliationAgent
Support -----/          |
                        |
                 Detect conflicts
                        |
                 Score candidates
                        |
                  Rank values
                        |
                Confidence check
                  /          \
          Auto-approve    Human review
                |
         Canonical store

All decisions
      |
      v
  Audit log
```

The agent:

1. Loads records from multiple independent sources.
2. Groups records by entity and field.
3. Detects disagreements.
4. Retrieves metadata about each source.
5. Scores every candidate.
6. Ranks the competing values.
7. Compares the result against naive baselines.
8. Checks the confidence margin.
9. Updates canonical state when confidence is sufficient.
10. Writes every decision to an audit log.

---

## Scoring Model

Each candidate receives a weighted score:

```text
final_score =
    0.30 * source_reliability
  + 0.25 * domain_authority
  + 0.20 * freshness
  + 0.15 * contextual_validity
  + 0.10 * corroboration
```

The weights sum to `1.0`.

### 1. Source Reliability — 30%

Represents the general historical trustworthiness of a source.

Example configuration:

```text
Billing  = 0.94
Shipping = 0.91
Support  = 0.90
CRM      = 0.88
```

A highly reliable source receives more confidence, but reliability alone cannot determine the winner.

---

### 2. Domain Authority — 25%

Authority is evaluated **per field** rather than per system.

For example:

```text
Billing authority for billing_address = 0.98
Billing authority for phone           = 0.55
```

Billing is therefore highly authoritative for a billing address but should not automatically dominate a phone-number disagreement.

This prevents the system from treating one source as globally authoritative.

---

### 3. Freshness — 20%

Freshness gradually decays over a 30-day window.

A recent record receives more weight, but the newest record does not automatically win.

Conceptually:

```text
Today       -> high freshness
15 days old -> medium freshness
30+ days    -> low freshness
```

Freshness is treated as **evidence, not truth**.

A recent record could represent:

- a temporary value
- an import error
- a one-off transaction
- an update from a weak source

---

### 4. Contextual Validity — 15%

The agent evaluates metadata describing how a value entered the system.

Current verification assumptions include:

```text
customer_verified = 1.00
payment_verified  = 0.95
customer_profile  = 0.80
delivery_address  = 0.75
order_checkout    = 0.70
sales_rep_entered = 0.55
imported          = 0.35
```

Temporary values receive a strong penalty when reconciling persistent fields such as:

```text
home_address
billing_address
email
phone
```

This allows the system to distinguish between a value being valid **for a specific transaction** and being appropriate as **canonical customer state**.

---

### 5. Corroboration — 10%

Agreement between independent sources increases confidence.

However, corroboration receives only 10% of the total score.

This is intentional.

Majority agreement is useful evidence, but two weaker systems should not automatically override a highly authoritative and strongly verified source.

---

## Ranking Assumptions

The numeric weights are explicit **policy assumptions**, not claims of objective truth.

They are intentionally visible so that another engineer can audit and challenge them.

The current system assumes:

- customer-verified data is stronger than imported data
- payment verification is strong evidence for billing-related fields
- temporary shipping destinations should not automatically replace persistent addresses
- source authority depends on the field being reconciled
- freshness matters but does not guarantee correctness
- agreement between systems is useful but should not automatically determine the result

In a production system, these values should be calibrated using historical reconciliation outcomes rather than manually selected.

---

# Where Naive Logic Fails

Two scenarios intentionally demonstrate that the ranking system has meaningful behavior beyond simple rules.

## Case 1 — Newest Timestamp Is Wrong

For `customer_001`, Shipping contains:

```text
55 Hotel Road, Manchester
```

It is the newest record.

A naive timestamp-based strategy therefore selects:

```text
55 Hotel Road, Manchester
```

However, the Shipping metadata identifies the address as:

```text
temporary = true
temporary_reason = "hotel delivery for one order"
```

The agent recognizes that a temporary delivery destination should not automatically become the customer's canonical home address.

It instead ranks:

```text
14 King Street, London
```

above the temporary address.

The top Billing and CRM candidates are still very close, however, so the decision is marked for **human review** rather than automatically changing canonical state.

This demonstrates that:

```text
newest != necessarily correct
```

---

## Case 2 — Majority Vote Is Wrong

For `customer_003`, two systems agree:

```text
CRM      -> 28 Queen Avenue, Bristol
Shipping -> 28 Queen Avenue, Bristol
```

Only Billing disagrees:

```text
Billing -> 91 River Lane, Bristol
```

A majority-vote strategy therefore selects:

```text
28 Queen Avenue, Bristol
```

However, the disputed field is specifically:

```text
billing_address
```

Billing has:

```text
domain authority = 0.98
verification     = payment_verified
```

The agent therefore selects:

```text
91 River Lane, Bristol
```

despite Billing being in the minority.

This demonstrates that:

```text
majority != necessarily correct
```

Corroboration is treated as evidence, but it does not automatically override stronger domain-specific evidence.

---

# Confidence and Human Review

Ranking candidates and deciding whether to modify production data are treated as two separate problems.

The scoring model answers:

```text
Which candidate is best supported by the available evidence?
```

The confidence policy answers:

```text
Is the evidence strong enough to automatically change canonical state?
```

The confidence margin is calculated as:

```text
top_candidate_score - second_candidate_score
```

If the margin is below:

```text
0.03
```

the result is marked:

```text
HUMAN REVIEW REQUIRED
```

The agent still reports its recommended candidate, but it does **not** automatically write the value into canonical state.

Otherwise the decision is:

```text
AUTO-APPROVED
```

This prevents a marginal ranking from becoming an unjustifiably confident data mutation.

---

# Auditability

Every candidate exposes its component scores:

```text
source reliability
domain authority
freshness
contextual validity
corroboration
final score
```

The terminal output shows the ranked candidates and reasoning.

The complete reconciliation decisions are also persisted to:

```text
output/audit_log.json
```

This includes:

- selected source
- selected value
- ranked candidates
- component scores
- final scores
- justifications
- confidence margin
- human-review status

This makes each decision traceable.

---

# Canonical Store

High-confidence decisions are written to:

```text
output/canonical_store.json
```

Low-confidence decisions are deliberately excluded from automatic canonical updates and remain available in the audit log for human review.

This separates:

```text
what the agent recommends
```

from:

```text
what the agent is allowed to change automatically
```

---

# Project Structure

```text
lec-data-reconciliation-agent/
│
├── README.md
├── requirements.txt
├── main.py
│
├── data/
│   ├── records.json
│   └── source_metadata.json
│
├── reconciliation/
│   ├── __init__.py
│   ├── models.py
│   ├── scoring.py
│   └── agent.py
│   
│
├── tests/
│   └── test_reconciliation.py
│
└── output/
    ├── canonical_store.json
    └── audit_log.json
```

---

# Running the Project

## 1. Clone the repository

```bash
git clone <YOUR-GITHUB-REPOSITORY-URL>
cd lec-data-reconciliation-agent
```

Replace `<YOUR-GITHUB-REPOSITORY-URL>` with the repository URL after publishing it.

---

## 2. Create a virtual environment

### Windows

```bash
python -m venv .venv
.venv\Scripts\activate
```

### macOS / Linux

```bash
python3 -m venv .venv
source .venv/bin/activate
```

---

## 3. Install dependencies

```bash
pip install -r requirements.txt
```

---

## 4. Run the reconciliation agent

```bash
python main.py
```

The program displays:

- detected conflicts
- ranked candidate values
- source reliability
- domain authority
- freshness
- contextual validity
- corroboration
- final scores
- naive baseline failures
- confidence margins
- auto-approval / human-review decisions
- resulting canonical state

It also generates:

```text
output/canonical_store.json
output/audit_log.json
```

---

# Tests

Run:

```bash
python -m pytest -v
```

The current test suite contains **9 behavioral tests** covering:

- conflict detection
- candidate ranking
- temporary-address handling
- newest-timestamp failure
- majority-vote failure
- verification provenance
- canonical-store updates
- confidence thresholds
- human-review escalation

The tests are designed to validate the behavioral claims of the ranking system rather than simply checking that functions execute.

---

# Why This Is an Agent

The `ReconciliationAgent` autonomously performs a complete reconciliation workflow:

```text
observe
   ↓
detect disagreement
   ↓
collect metadata
   ↓
evaluate evidence
   ↓
rank candidates
   ↓
explain decision
   ↓
evaluate confidence
   ↓
take action or escalate
   ↓
record audit trail
```

Importantly, the dataset does **not** contain an `expected_winner`, `correct`, or similar field.

The selected values are derived from the configured evidence signals.

---

# Design Decisions

## Why not just use an LLM?

The core reconciliation decision is deliberately deterministic and auditable.

For this problem, a transparent scoring model makes it possible to answer:

```text
Why did this value win?
```

with exact evidence and scores.

An LLM could be useful later for interpreting unstructured metadata or generating natural-language explanations, but it should not hide the core reconciliation policy.

---

## Why not newest-wins?

A new value can be temporary, incorrectly imported, or generated by a system with weak authority for the relevant field.

Therefore freshness contributes to confidence but does not determine truth.

---

## Why not majority vote?

Several systems may have copied data from the same incorrect upstream source.

Also, one domain-specific system may have much stronger evidence than several generic systems.

Therefore corroboration is deliberately only one component of the score.

---

## Why use a confidence threshold?

A ranking system will almost always be capable of putting one candidate first.

That does not mean the difference is meaningful enough to justify automatically changing production data.

The confidence threshold allows the system to explicitly represent uncertainty.

---

# Limitations

This implementation intentionally remains small and understandable.

Current limitations include:

- source reliability values are manually configured
- scoring weights are manually configured
- freshness uses a single 30-day decay window
- normalization currently focuses on casing and whitespace
- canonical storage uses JSON rather than a transactional database
- source systems are represented using local data rather than live APIs
- independence between corroborating systems is assumed
- confidence threshold is globally configured rather than field-specific

These are deliberate simplifications for the assessment rather than hidden assumptions.

---

# What I Would Do Next

Given more time, I would extend the system in the following areas.

## 1. Learn Reliability from Historical Outcomes

Instead of manually assigning source reliability, I would calculate it from previously resolved reconciliation decisions.

For example:

```text
historically confirmed decisions
-------------------------------
total reviewed decisions
```

could contribute to a rolling reliability estimate.

Reliability could also be tracked separately per field.

---

## 2. Field-Specific Freshness Models

Different fields change at different rates.

For example:

```text
delivery address -> may change every order
phone number     -> changes infrequently
email            -> changes occasionally
```

Freshness decay should therefore be configurable or learned per field.

---

## 3. Better Value Normalization

Production reconciliation would require domain-specific normalization.

Examples include:

- international phone-number normalization
- email normalization
- structured address parsing
- postcode normalization
- abbreviation handling
- fuzzy matching

This would prevent semantically identical values from being treated as disagreements because of formatting differences.

---

## 4. Provenance Graphs

Corroboration currently assumes systems are independent.

That assumption can be dangerous.

For example:

```text
System A
   |
   +--> System B
   |
   +--> System C
```

If B and C copied their value from A, three matching records are actually only one independent piece of evidence.

A production implementation should track data lineage and provenance.

---

## 5. Human Feedback Loop

Human-reviewed decisions could be fed back into the ranking system.

They could adjust:

- source reliability
- field authority
- verification strength
- confidence thresholds

This would allow the system to improve based on observed reconciliation outcomes.

---

## 6. Risk-Aware Confidence Thresholds

Different fields have different consequences.

For example, automatically modifying:

```text
marketing preference
```

may be lower risk than modifying:

```text
billing address
legal identity
payment information
```

Production thresholds should therefore depend on field sensitivity and business impact.

---

## 7. Persistent and Event-Driven Infrastructure

The local JSON stores could be replaced with:

- independent service APIs
- PostgreSQL
- message queues
- event-driven reconciliation
- idempotent processing
- retries
- dead-letter queues
- monitoring and metrics

The ranking engine itself could remain independent of the infrastructure layer.

---

# Final Principle

The goal of the system is not to pretend that incomplete distributed data always contains a provably correct answer.

Instead, the goal is to make the decision process explicit and defensible.

The agent can say:

```text
"This candidate is best supported by the available evidence."
```

without automatically claiming:

```text
"I am confident enough to overwrite canonical production data."
```

That distinction between **ranking evidence** and **taking action** is central to the design.